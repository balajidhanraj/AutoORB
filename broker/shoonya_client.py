"""Thread-safe wrapper around Shoonya NorenRestApiOAuth REST, WebSocket, and PAPER simulator."""

from __future__ import annotations

import hashlib
import json
import os
import threading
import time
import uuid
from datetime import datetime, time as dt_time
from typing import Any, Callable, Dict, List, Optional

import requests
from requests.adapters import HTTPAdapter
import websocket

from config.settings import IST, AppSettings, is_nse_trading_day
from utils.logger import get_logger

logger = get_logger("broker.client")

try:
    from NorenRestApiPy.NorenApi import NorenApi as _UpstreamNorenApi  # type: ignore
except ImportError:
    _UpstreamNorenApi = None


def is_sane_option_ltp(
    ltp: Optional[float],
    strike: int,
    option_type: str,
    spot_price: Optional[float] = None,
) -> bool:
    """Validate an option LTP so underlying index spot/futures quotes never leak into option legs."""
    try:
        val = float(ltp)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return False
    if not (val > 0.0) or val != val:
        return False
    if spot_price is not None:
        try:
            sp = float(spot_price)
        except (TypeError, ValueError):
            sp = 0.0
        if sp > 0.0:
            opt = str(option_type or "").strip().upper()
            intrinsic = max(0.0, sp - float(strike)) if opt == "CE" else max(0.0, float(strike) - sp)
            if val >= sp * 0.50:
                return False
            if abs(val - sp) <= sp * 0.05:
                return False
            if val > intrinsic + max(1500.0, sp * 0.25):
                return False
    return True


class CompatibleNorenApi:
    """Lightweight REST + WebSocket compatible Shoonya OAuth API client fallback."""

    ORDER_CRITICAL_ENDPOINTS = frozenset({"PlaceOrder", "ModifyOrder", "CancelOrder"})

    def __init__(
        self,
        host: str = "https://api.shoonya.com/NorenWClientAPI/",
        websocket_url: str = "wss://api.shoonya.com/NorenWSAPI/",
        api_key: str = "",
        secret_key: str = "",
        redirect_uri: str = "http://127.0.0.1:8080/callback",
        user_id: str = "",
    ) -> None:
        self.host = host.rstrip("/") + "/"
        self.websocket_url = websocket_url
        self.api_key = api_key
        self.secret_key = secret_key
        self.redirect_uri = redirect_uri
        self.access_token: str = ""
        self.susertoken: str = ""
        self._quick_susertoken: str = ""
        self._use_bearer: bool = False
        self.username: str = user_id.strip().upper()
        self.account_id: str = user_id.strip().upper()
        self._session = requests.Session()
        adapter = HTTPAdapter(pool_connections=1, pool_maxsize=1)
        self._session.mount("https://", adapter)
        self._session.mount("http://", adapter)
        self._http_lock = threading.RLock()
        self._ws_app: Optional[websocket.WebSocketApp] = None
        self._ws_thread: Optional[threading.Thread] = None
        self._ws_connected = False
        self._ws_gen: int = 0
        self._reauth_callback: Optional[Callable[..., bool]] = None

    def _invoke_reauth(self, urgent: bool = False, failed_token: str = "") -> bool:
        """Invoke the registered re-auth callback, passing urgency & failed token safely."""
        cb = self._reauth_callback
        if cb is None:
            return False
        try:
            return bool(cb(urgent=urgent, failed_token=failed_token))
        except TypeError:
            try:
                return bool(cb(urgent=urgent))
            except TypeError:
                return bool(cb())

    def _resolve_client_id(self) -> str:
        """Resolve Shoonya OAuth client_id (typically <USER_ID>_U, not the 64-char secret)."""
        if self.api_key and self.api_key != self.secret_key and len(self.api_key) != 64:
            if not self.api_key.endswith("_U") and self.username and self.api_key == self.username:
                return f"{self.api_key}_U"
            return self.api_key
        if self.username:
            return f"{self.username}_U"
        return self.api_key

    def getOAuthURL(self) -> str:  # noqa: N802
        client_id = self._resolve_client_id()
        return f"https://api.shoonya.com/OAuthlogin/authorize/oauth?client_id={client_id}"

    def fetch_oauth_code_direct(
        self,
        user_id: str,
        password: str,
        totp_code: str,
        client_id: Optional[str] = None,
    ) -> str:
        """Obtain the OAuth authorization code via Shoonya's QuickAuth NOREN_API handshake."""
        uid = user_id.strip().upper()
        self.username = uid
        self.account_id = self.account_id or uid
        self._quick_susertoken = ""
        if client_id and client_id != self.secret_key and len(client_id) != 64:
            cid = client_id
        else:
            cid = self._resolve_client_id() or f"{uid}_U"

        pwd_hash = hashlib.sha256(password.encode("utf-8")).hexdigest()
        app_hash = hashlib.sha256(f"{uid}|S3cur3!d".encode("utf-8")).hexdigest()
        payload = {
            "apkversion": "W2_20260827",
            "uid": uid,
            "pwd": pwd_hash,
            "factor2": totp_code,
            "appkey": app_hash,
            "imei": str(uuid.uuid4()),
            "addldivinf": "Mozilla/5.0",
            "app_key": cid,
            "source": "API",
            "vc": "NOREN_API",
        }
        with self._http_lock:
            orig_auth = self._session.headers.pop("Authorization", None)
            try:
                resp = self._session.post(
                    f"{self.host}QuickAuth",
                    data=f"jData={json.dumps(payload)}",
                    timeout=15,
                )
            finally:
                if (
                    orig_auth
                    and getattr(self, "_use_bearer", False)
                    and "Authorization" not in self._session.headers
                ):
                    self._session.headers["Authorization"] = orig_auth
        data = resp.json()
        if data.get("stat") == "Ok":
            if data.get("susertoken"):
                self._quick_susertoken = str(data["susertoken"]).strip()
                self.susertoken = self._quick_susertoken
            if data.get("code"):
                return str(data["code"]).strip()
        raise RuntimeError(f"QuickAuth OAuth code request failed: {data}")

    def getAccessToken(self, code: str) -> Dict[str, Any]:  # noqa: N802
        cid = self._resolve_client_id()
        uid = self.username
        checksum = hashlib.sha256((cid + self.secret_key + code).encode("utf-8")).hexdigest()
        payload = {
            "code": code,
            "checksum": checksum,
            "uid": uid,
        }
        with self._http_lock:
            orig_auth = self._session.headers.pop("Authorization", None)
            try:
                resp = self._session.post(
                    f"{self.host}GenAcsTok",
                    data=f"jData={json.dumps(payload)}",
                    timeout=15,
                )
            finally:
                if (
                    orig_auth
                    and getattr(self, "_use_bearer", False)
                    and "Authorization" not in self._session.headers
                ):
                    self._session.headers["Authorization"] = orig_auth
        data = resp.json()
        if isinstance(data, dict) and data.get("susertoken") and not data.get("access_token"):
            data["access_token"] = data["susertoken"]
        return data

    def injectOAuthHeader(
        self,
        access_token: str,
        user_id: str,
        account_id: str,
        susertoken: str = "",
        use_bearer: bool = True,
        ws_susertoken: Optional[str] = None,
    ) -> None:  # noqa: N802
        with self._http_lock:
            self._use_bearer = bool(use_bearer and access_token)
            self.access_token = access_token if use_bearer else ""
            if susertoken:
                self.susertoken = susertoken
            else:
                self.susertoken = access_token
            if ws_susertoken is not None:
                self._quick_susertoken = str(ws_susertoken).strip()
            self.username = user_id
            self.account_id = account_id or user_id
            if use_bearer and access_token:
                self._session.headers.update({"Authorization": f"Bearer {access_token}"})
            else:
                self._session.headers.pop("Authorization", None)

    def _post(
        self,
        endpoint: str,
        body: Dict[str, Any],
        _retry: bool = True,
        _allow_jkey_fallback: bool = True,
    ) -> Any:
        res: Any = None
        is_order_critical = endpoint in self.ORDER_CRITICAL_ENDPOINTS
        used_token = ""
        reauth_attempted = False
        try:
            with self._http_lock:
                use_bearer = bool(getattr(self, "_use_bearer", False) and getattr(self, "access_token", ""))
                token_to_send = getattr(self, "susertoken", "") or getattr(self, "access_token", "")
                used_token = str(getattr(self, "access_token", "") or getattr(self, "susertoken", "") or "")
                if use_bearer:
                    data = f"jData={json.dumps(body)}"
                elif token_to_send:
                    data = f"jData={json.dumps(body)}&jKey={token_to_send}"
                else:
                    data = f"jData={json.dumps(body)}"

                resp = self._session.post(f"{self.host}{endpoint}", data=data, timeout=15)

                # Parse JSON before status checks so empty/holiday book responses ("no data")
                # never trigger false 401 re-authentication loops.
                try:
                    res = resp.json()
                except ValueError:
                    res = None

                if endpoint in ("PositionBook", "OrderBook", "TradeBook"):
                    if isinstance(res, dict) and res.get("stat") == "Not_Ok":
                        if "no data" in str(res.get("emsg") or "").lower():
                            return []
                    if res is None and resp.status_code == 404:
                        logger.debug("Shoonya %s returned HTTP 404 without JSON; treating as empty book []", endpoint)
                        return []

                if resp.status_code == 401:
                    raw_txt = getattr(resp, "text", "")
                    resp_snippet = raw_txt.strip()[:140] if isinstance(raw_txt, str) else ""
                    if _allow_jkey_fallback and use_bearer:
                        alt_tok = (
                            getattr(self, "_quick_susertoken", "")
                            or getattr(self, "susertoken", "")
                            or getattr(self, "access_token", "")
                        )
                        if alt_tok:
                            logger.warning(
                                "Shoonya API returned 401 on %s (Bearer, body=%s); trying jKey session fallback...",
                                endpoint,
                                resp_snippet or "<empty>",
                            )
                            orig_auth = self._session.headers.pop("Authorization", None)
                            try:
                                fb_resp = self._session.post(
                                    f"{self.host}{endpoint}",
                                    data=f"jData={json.dumps(body)}&jKey={alt_tok}",
                                    timeout=15,
                                )
                            except Exception:
                                if orig_auth:
                                    self._session.headers["Authorization"] = orig_auth
                                raise
                            fb_res: Any = None
                            try:
                                fb_res = fb_resp.json()
                            except ValueError:
                                fb_res = None
                            if endpoint in ("PositionBook", "OrderBook", "TradeBook") and isinstance(fb_res, dict):
                                if fb_res.get("stat") == "Not_Ok" and "no data" in str(fb_res.get("emsg") or "").lower():
                                    self._use_bearer = False
                                    self.access_token = ""
                                    self.susertoken = alt_tok
                                    return []
                            if fb_resp.status_code != 401:
                                self._use_bearer = False
                                self.access_token = ""
                                self.susertoken = alt_tok
                                resp = fb_resp
                                res = fb_res
                            elif orig_auth and getattr(self, "_use_bearer", False) and getattr(self, "access_token", "") == used_token:
                                self._session.headers["Authorization"] = orig_auth
                else:
                    resp_snippet = ""

            if resp.status_code == 401 and _retry and self._reauth_callback:
                logger.warning(
                    "Shoonya API returned 401 on %s (body=%s, urgent=%s); attempting automatic re-auth...",
                    endpoint,
                    resp_snippet or "<empty>",
                    is_order_critical,
                )
                reauth_attempted = True
                if self._invoke_reauth(urgent=is_order_critical, failed_token=used_token):
                    if not os.getenv("PYTEST_CURRENT_TEST"):
                        time.sleep(0.4)
                    return self._post(endpoint, body, _retry=False, _allow_jkey_fallback=True)

            if res is None:
                if resp.status_code == 404 and endpoint in ("PositionBook", "OrderBook", "TradeBook", "Holdings"):
                    return []
                resp.raise_for_status()
                return {}

            if isinstance(res, dict) and res.get("stat") == "Not_Ok":
                emsg = str(res.get("emsg") or "").lower()
                if endpoint in ("PositionBook", "OrderBook", "TradeBook", "Holdings") and "no data" in emsg:
                    return []
                if _retry and not reauth_attempted and self._reauth_callback:
                    if any(err in emsg for err in ("session", "invalid session", "not logged in", "expired")):
                        logger.warning(
                            "Shoonya API session invalid on %s (%s, urgent=%s); triggering re-auth...",
                            endpoint,
                            emsg,
                            is_order_critical,
                        )
                        reauth_attempted = True
                        if self._invoke_reauth(urgent=is_order_critical, failed_token=used_token):
                            if not os.getenv("PYTEST_CURRENT_TEST"):
                                time.sleep(0.4)
                            return self._post(endpoint, body, _retry=False, _allow_jkey_fallback=True)
            return res
        except requests.HTTPError as exc:
            if (
                exc.response is not None
                and exc.response.status_code == 401
                and _retry
                and not reauth_attempted
                and self._reauth_callback
            ):
                logger.warning(
                    "Shoonya API 401 HTTPError on %s (urgent=%s); triggering re-auth...",
                    endpoint,
                    is_order_critical,
                )
                if self._invoke_reauth(urgent=is_order_critical, failed_token=used_token):
                    if not os.getenv("PYTEST_CURRENT_TEST"):
                        time.sleep(0.4)
                    return self._post(endpoint, body, _retry=False, _allow_jkey_fallback=True)
            raise

    def get_limits(self, _retry: bool = True) -> Dict[str, Any]:
        return self._post("Limits", {"uid": self.username, "actid": self.account_id}, _retry=_retry)

    def get_user_details(self) -> Dict[str, Any]:
        resp = self._post(
            "UserDetails",
            {"uid": self.username},
            _retry=False,
            _allow_jkey_fallback=False,
        )
        return resp if isinstance(resp, dict) else {}

    def searchscrip(self, exchange: str, searchtext: str) -> Dict[str, Any]:
        return self._post("SearchScrip", {"uid": self.username, "exch": exchange, "stext": searchtext})

    def get_quotes(self, exchange: str, token: str) -> Dict[str, Any]:
        resp = self._post("GetQuotes", {"uid": self.username, "exch": exchange, "token": str(token)})
        return resp if isinstance(resp, dict) else {}

    def get_time_price_series(
        self,
        exchange: str,
        token: str,
        starttime: Optional[int] = None,
        endtime: Optional[int] = None,
        interval: Optional[str] = None,
        intrv: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        payload: Dict[str, Any] = {
            "uid": self.username,
            "exch": exchange,
            "token": str(token),
            "intrv": str(intrv or interval or "5"),
        }
        if starttime is not None:
            payload["st"] = str(int(starttime))
        if endtime is not None:
            payload["et"] = str(int(endtime))
        resp = self._post("TPSeries", payload)
        return resp if isinstance(resp, list) else []

    def place_order(self, **kwargs: Any) -> Dict[str, Any]:
        payload = {
            "ordersource": "API",
            "uid": self.username,
            "actid": self.account_id,
            "exch": kwargs["exchange"],
            "tsym": kwargs["tradingsymbol"],
            "qty": str(kwargs["quantity"]),
            "prc": str(kwargs.get("price", 0)),
            "trgprc": str(kwargs.get("trigger_price", 0)),
            "dscqty": str(kwargs.get("discloseqty", 0)),
            "prd": kwargs.get("product_type", "M"),
            "trantype": kwargs["buy_or_sell"],
            "prctyp": kwargs.get("price_type", "LMT"),
            "ret": kwargs.get("retention", "DAY"),
            "remarks": kwargs.get("remarks", "ORB_UI"),
            "amo": kwargs.get("amo", "NO"),
        }
        return self._post("PlaceOrder", payload)

    def modify_order(self, **kwargs: Any) -> Dict[str, Any]:
        payload = {
            "ordersource": "API",
            "uid": self.username,
            "norenordno": str(kwargs["orderno"]),
            "exch": kwargs["exchange"],
            "tsym": kwargs["tradingsymbol"],
            "qty": str(kwargs["newquantity"]),
            "prctyp": kwargs.get("newprice_type", "SL-LMT"),
            "prc": str(kwargs.get("newprice", 0)),
            "trgprc": str(kwargs.get("newtrigger_price", 0)),
        }
        return self._post("ModifyOrder", payload)

    def cancel_order(self, orderno: str) -> Dict[str, Any]:
        return self._post("CancelOrder", {"ordersource": "API", "uid": self.username, "norenordno": str(orderno)})

    @staticmethod
    def _ensure_book_list(endpoint: str, resp: Any) -> List[Dict[str, Any]]:
        """Validate book endpoints so auth/session failures raise instead of masquerading as []."""
        if isinstance(resp, list):
            return resp
        if isinstance(resp, dict) and resp.get("stat") == "Not_Ok":
            emsg = str(resp.get("emsg") or "")
            if "no data" in emsg.lower():
                return []
            raise RuntimeError(f"Shoonya {endpoint} failed: {emsg or resp}")
        raise RuntimeError(f"Shoonya {endpoint} returned unexpected payload: {type(resp).__name__}")

    def get_positions(self, _retry: bool = True, _allow_jkey_fallback: bool = True) -> List[Dict[str, Any]]:
        resp = self._post(
            "PositionBook",
            {"uid": self.username, "actid": self.account_id},
            _retry=_retry,
            _allow_jkey_fallback=_allow_jkey_fallback,
        )
        return self._ensure_book_list("PositionBook", resp)

    def get_order_book(self, _retry: bool = True, _allow_jkey_fallback: bool = True) -> List[Dict[str, Any]]:
        resp = self._post(
            "OrderBook",
            {"uid": self.username},
            _retry=_retry,
            _allow_jkey_fallback=_allow_jkey_fallback,
        )
        return self._ensure_book_list("OrderBook", resp)

    def get_trade_book(self, _retry: bool = True, _allow_jkey_fallback: bool = True) -> List[Dict[str, Any]]:
        resp = self._post(
            "TradeBook",
            {"uid": self.username, "actid": self.account_id},
            _retry=_retry,
            _allow_jkey_fallback=_allow_jkey_fallback,
        )
        return self._ensure_book_list("TradeBook", resp)

    def get_holdings(
        self,
        product_type: str = "C",
        _retry: bool = True,
        _allow_jkey_fallback: bool = True,
    ) -> List[Dict[str, Any]]:
        resp = self._post(
            "Holdings",
            {"uid": self.username, "actid": self.account_id, "prd": product_type},
            _retry=_retry,
            _allow_jkey_fallback=_allow_jkey_fallback,
        )
        return self._ensure_book_list("Holdings", resp)

    def start_websocket(
        self,
        order_update_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        subscribe_callback: Optional[Callable[[Dict[str, Any]], None]] = None,
        socket_open_callback: Optional[Callable[[], None]] = None,
        socket_close_callback: Optional[Callable[[], None]] = None,
        socket_error_callback: Optional[Callable[[Any], None]] = None,
    ) -> None:
        self._ws_gen += 1
        my_gen = self._ws_gen

        def _get_candidate_tokens() -> List[str]:
            seen: List[str] = []
            for raw in (
                getattr(self, "_quick_susertoken", ""),
                getattr(self, "susertoken", ""),
                getattr(self, "access_token", ""),
            ):
                tok = str(raw or "").strip()
                if tok and tok not in seen:
                    seen.append(tok)
            return seen

        def _connect_with_candidates(attempt_idx: int = 0) -> None:
            if my_gen != self._ws_gen:
                return
            candidates = _get_candidate_tokens()
            sent_token = candidates[min(attempt_idx, len(candidates) - 1)] if candidates else ""

            def _on_open(ws: Any) -> None:
                if my_gen != self._ws_gen or (self._ws_app is not None and ws is not self._ws_app):
                    try:
                        ws.close()
                    except Exception:
                        pass
                    return
                connect_msg = {
                    "t": "c",
                    "uid": self.username,
                    "actid": self.account_id,
                    "susertoken": sent_token,
                    "source": "API",
                }
                ws.send(json.dumps(connect_msg))

            def _on_message(_ws: Any, message: str) -> None:
                if my_gen != self._ws_gen or (self._ws_app is not None and _ws is not self._ws_app):
                    return
                try:
                    data = json.loads(message)
                except Exception:
                    return
                msg_type = data.get("t")
                if msg_type in {"ck", "ak"}:
                    if data.get("s") in ("OK", "Ok"):
                        self._ws_connected = True
                        logger.info("Shoonya WebSocket handshake confirmed (%s=OK)", msg_type)
                        if socket_open_callback:
                            socket_open_callback()
                    else:
                        if my_gen != self._ws_gen or (self._ws_app is not None and _ws is not self._ws_app):
                            return
                        if attempt_idx == 0:
                            logger.info(
                                "Shoonya WebSocket handshake returned %s (attempt 1); retrying in 1.5s...",
                                data,
                            )
                            self._ws_app = None
                            try:
                                _ws.close()
                            except Exception:
                                pass

                            def _delayed_retry() -> None:
                                time.sleep(0.05 if os.getenv("PYTEST_CURRENT_TEST") else 1.5)
                                _connect_with_candidates(attempt_idx=1)

                            threading.Thread(
                                target=_delayed_retry,
                                name="ws-handshake-retry",
                                daemon=True,
                            ).start()
                            return
                        try:
                            _ws.close()
                        except Exception:
                            pass
                        logger.warning(
                            "Shoonya WebSocket auth rejected after retry: %s; triggering urgent re-auth...",
                            data,
                        )
                        if self._reauth_callback:
                            threading.Thread(
                                target=self._invoke_reauth,
                                kwargs={"urgent": True, "failed_token": sent_token},
                                name="ws-auth-refresh",
                                daemon=True,
                            ).start()
                        if socket_error_callback:
                            socket_error_callback(data)
                elif msg_type in {"tk", "tf", "dk", "df"} and subscribe_callback:
                    subscribe_callback(data)
                elif msg_type in {"om"} and order_update_callback:
                    order_update_callback(data)

            def _on_error(_ws: Any, error: Any) -> None:
                if my_gen != self._ws_gen or self._ws_app is None or _ws is not self._ws_app:
                    return
                if socket_error_callback:
                    socket_error_callback(error)

            def _on_close(_ws: Any, *_args: Any) -> None:
                if my_gen != self._ws_gen or self._ws_app is None or _ws is not self._ws_app:
                    return
                self._ws_connected = False
                if socket_close_callback:
                    socket_close_callback()

            self._ws_app = websocket.WebSocketApp(
                self.websocket_url,
                on_open=_on_open,
                on_message=_on_message,
                on_error=_on_error,
                on_close=_on_close,
            )
            self._ws_thread = threading.Thread(
                target=self._ws_app.run_forever,
                kwargs={"ping_interval": 20, "ping_timeout": 10},
                name="shoonya-ws",
                daemon=True,
            )
            self._ws_thread.start()

        _connect_with_candidates(attempt_idx=0)

    def close_websocket(self) -> None:
        self._ws_gen += 1
        self._ws_connected = False
        if self._ws_app is not None:
            try:
                self._ws_app.close()
            except Exception:
                pass
            self._ws_app = None

    def subscribe(self, instrument: Any) -> None:
        if self._ws_app is None or not self._ws_connected:
            return
        keys = instrument if isinstance(instrument, list) else [instrument]
        payload = {"t": "t", "k": "#".join(str(k) for k in keys)}
        self._ws_app.send(json.dumps(payload))


class ShoonyaClient:
    """Thread-safe Shoonya broker client supporting LIVE and PAPER modes with WS watchdog."""

    def __init__(self, settings: AppSettings, raw_api: Optional[Any] = None) -> None:
        self.settings = settings
        self._lock = threading.RLock()
        self.ltp_cache: Dict[str, float] = {}
        self.volume_cache: Dict[str, int] = {}
        self.subscribed_tokens: set[str] = set()
        self.last_tick_monotonic: float = 0.0
        self.last_tick_by_key: Dict[str, float] = {}
        self.ws_connected: bool = False
        self.session_paused: bool = False
        self.session_pause_reason: str = ""
        self._ws_gen: int = 0

        # Paper simulator state
        self._paper_orders: Dict[str, Dict[str, Any]] = {}
        self._paper_positions: Dict[str, Dict[str, Any]] = {}
        self._token_by_tsym: Dict[str, str] = {}
        self._broker_snapshot_cache: Optional[Dict[str, Any]] = None
        self._broker_snapshot_ts: float = 0.0
        self._broker_snapshot_fetch_lock = threading.Lock()
        self._broker_bg_refreshing: bool = False
        self._cached_user_details: Optional[Dict[str, str]] = None
        self._last_raw_broker_payload: Dict[str, Any] = {}

        # External callback hooks
        self._tick_listeners: List[Callable[[Dict[str, Any]], None]] = []
        self._order_listeners: List[Callable[[Dict[str, Any]], None]] = []
        self._reconnect_callbacks: List[Callable[[], None]] = []
        self._reauth_callback: Optional[Callable[[], bool]] = None
        self._last_reconnect_monotonic: float = 0.0

        if raw_api is not None:
            self.api = raw_api
        else:
            self.api = CompatibleNorenApi(
                host=settings.shoonya_host,
                websocket_url=settings.shoonya_ws_host,
                api_key=settings.shoonya_api_key,
                secret_key=settings.shoonya_secret_key,
                redirect_uri=settings.shoonya_redirect_uri,
                user_id=settings.shoonya_user_id,
            )

    def register_tick_listener(self, callback: Callable[[Dict[str, Any]], None]) -> None:
        with self._lock:
            self._tick_listeners.append(callback)

    def register_order_listener(self, callback: Callable[[Dict[str, Any]], None]) -> None:
        with self._lock:
            self._order_listeners.append(callback)

    def register_reconnect_callback(self, callback: Callable[[], None]) -> None:
        with self._lock:
            self._reconnect_callbacks.append(callback)

    def register_reauth_callback(self, callback: Callable[[], bool]) -> None:
        with self._lock:
            self._reauth_callback = callback
            if hasattr(self.api, "_reauth_callback"):
                self.api._reauth_callback = callback

    def close_websocket(self) -> None:
        """Close any open WebSocket connection cleanly and invalidate stale callbacks."""
        with self._lock:
            self._ws_gen += 1
            self.ws_connected = False
        try:
            if hasattr(self.api, "close_websocket"):
                self.api.close_websocket()
        except Exception:
            pass

    def pause_session(self, reason: str = "Session transferred to another instance") -> None:
        """Pause broker WebSocket and REST activity cleanly when another instance owns the session."""
        with self._lock:
            self.session_paused = True
            self.session_pause_reason = str(reason or "Session transferred to another instance")
            self._broker_snapshot_cache = None
            self._broker_snapshot_ts = 0.0
        self.close_websocket()

    def resume_session(self) -> None:
        """Resume broker WebSocket and REST activity when this instance owns the session."""
        with self._lock:
            self.session_paused = False
            self.session_pause_reason = ""
            self._broker_snapshot_cache = None
            self._broker_snapshot_ts = 0.0

    def reconnect_websocket(self) -> None:
        """Close existing WebSocket and restart connection with fresh session credentials."""
        if self.session_paused:
            return
        logger.info("Restarting Shoonya WebSocket connection with fresh credentials...")
        self.close_websocket()
        self.start_websocket()

    def register_symbol_token(self, tradingsymbol: str, exchange: str, token: str) -> None:
        """Map tradingsymbol to exchange|token for paper order fill simulation."""
        with self._lock:
            self._token_by_tsym[tradingsymbol] = f"{exchange}|{token}"

    def update_ltp(self, key: str, ltp: float, volume: Optional[int] = None) -> None:
        """Update cached LTP & volume for a token key (e.g., NSE|26000) and evaluate paper fills."""
        now_m = time.monotonic()
        with self._lock:
            self.ltp_cache[key] = float(ltp)
            if volume is not None:
                self.volume_cache[key] = int(volume)
            self.last_tick_monotonic = now_m
            self.last_tick_by_key[key] = now_m

        if self.settings.mode == "PAPER":
            self._evaluate_paper_orders_for_key(key, float(ltp))

    def get_ltp(self, key: str) -> Optional[float]:
        with self._lock:
            return self.ltp_cache.get(key)

    def get_ltp_age_sec(self, key: str) -> float:
        with self._lock:
            ts = self.last_tick_by_key.get(key)
        if ts is None or ts <= 0:
            return 9999.0
        return max(0.0, time.monotonic() - ts)

    def get_volume(self, key: str) -> int:
        with self._lock:
            return self.volume_cache.get(key, 0)

    def start_websocket(self) -> None:
        """Connect to Shoonya WebSocket and begin streaming subscribed tokens."""
        if self.session_paused:
            return
        with self._lock:
            self._ws_gen += 1
            my_gen = self._ws_gen

        def _on_tick(tick: Dict[str, Any]) -> None:
            if self.session_paused or my_gen != self._ws_gen:
                return
            exch = tick.get("e", "")
            tok = tick.get("tk", "")
            key = f"{exch}|{tok}" if exch and tok else ""
            raw_lp = tick.get("lp")
            if key and raw_lp is not None:
                try:
                    lp = float(raw_lp)
                    vol = int(float(tick["v"])) if tick.get("v") is not None else None
                    self.update_ltp(key, lp, vol)
                except (ValueError, TypeError):
                    pass

            for listener in list(self._tick_listeners):
                try:
                    listener(tick)
                except Exception as exc:
                    logger.error("Tick listener error: %s", exc)

        def _on_order_update(order_msg: Dict[str, Any]) -> None:
            if self.session_paused or my_gen != self._ws_gen:
                return
            for listener in list(self._order_listeners):
                try:
                    listener(order_msg)
                except Exception as exc:
                    logger.error("Order listener error: %s", exc)

        def _on_open() -> None:
            if self.session_paused or my_gen != self._ws_gen:
                return
            with self._lock:
                self.ws_connected = True
                self.last_tick_monotonic = time.monotonic()
                tokens = list(self.subscribed_tokens)
            logger.info("Shoonya WebSocket connected; subscribing to %d tokens", len(tokens))
            if tokens:
                try:
                    self.api.subscribe(tokens)
                except Exception as exc:
                    logger.error("Failed re-subscribing tokens on WS open: %s", exc)

        def _on_close() -> None:
            with self._lock:
                if my_gen != self._ws_gen:
                    return
                self.ws_connected = False
            logger.warning("Shoonya WebSocket closed")

        def _on_error(err: Any) -> None:
            if my_gen != self._ws_gen:
                return
            logger.error("Shoonya WebSocket error: %s", err)

        self.api.start_websocket(
            order_update_callback=_on_order_update,
            subscribe_callback=_on_tick,
            socket_open_callback=_on_open,
            socket_close_callback=_on_close,
            socket_error_callback=_on_error,
        )

    def subscribe(self, keys: List[str]) -> None:
        with self._lock:
            new_keys = [k for k in keys if k]
            self.subscribed_tokens.update(new_keys)
        if new_keys and self.ws_connected:
            try:
                self.api.subscribe(new_keys)
            except Exception as exc:
                logger.error("WebSocket subscribe error: %s", exc)

    def check_ws_watchdog(self, now_ist: Optional[datetime] = None) -> bool:
        """Reconnect WebSocket if disconnected or truly stalled during an active NSE trading day."""
        if self.session_paused:
            return False
        dt = now_ist or datetime.now(IST)
        if not is_nse_trading_day(dt.date()):
            return False
        in_market = self.settings.market_open_time <= dt.time() <= self.settings.market_close_time
        if not in_market or not self.subscribed_tokens:
            return False

        now_m = time.monotonic()
        if not self.ws_connected:
            if (now_m - self._last_reconnect_monotonic) < max(60.0, self.settings.ws_watchdog_timeout_sec):
                return False
            elapsed = now_m - self.last_tick_monotonic if self.last_tick_monotonic > 0 else 999.0
        else:
            # Allow a 90s opening grace period from 09:15 before tearing down an open socket
            if dt.time() < dt_time(9, 16, 30):
                return False
            elapsed = now_m - self.last_tick_monotonic if self.last_tick_monotonic > 0 else 999.0
            silent_limit = max(90.0, self.settings.ws_watchdog_timeout_sec)
            if elapsed <= silent_limit or (now_m - self._last_reconnect_monotonic) < 120.0:
                return False

        self._last_reconnect_monotonic = now_m
        logger.warning("WebSocket watchdog triggered (connected=%s, silent=%.1fs); reconnecting...", self.ws_connected, elapsed)
        try:
            if hasattr(self.api, "close_websocket"):
                self.api.close_websocket()
        except Exception:
            pass
        self.start_websocket()
        for cb in list(self._reconnect_callbacks):
            try:
                cb()
            except Exception as exc:
                logger.error("Reconnect callback failed: %s", exc)
        return True

    def searchscrip(self, exchange: str, searchtext: str) -> Dict[str, Any]:
        return self.api.searchscrip(exchange=exchange, searchtext=searchtext)

    def get_quotes(self, exchange: str, token: str, expected_tsym: str = "") -> Dict[str, Any]:
        """Fetch quotes and validate response identity against requested exchange, token, and symbol."""
        if not hasattr(self.api, "get_quotes"):
            return {}
        req_exch = str(exchange or "").strip().upper()
        req_tok = str(token or "").strip()
        req_tsym = str(expected_tsym or "").strip().upper()
        for attempt in range(1, 3):
            resp = self.api.get_quotes(exchange=exchange, token=token)
            if not isinstance(resp, dict) or not resp:
                if attempt == 1:
                    time.sleep(0.15)
                    continue
                return {}
            resp_tok = str(resp.get("token") or "").strip()
            resp_exch = str(resp.get("exch") or "").strip().upper()
            resp_tsym = str(resp.get("tsym") or "").strip().upper()
            mismatch = (
                (bool(resp_tok) and resp_tok != req_tok)
                or (bool(resp_exch) and resp_exch != req_exch)
                or (bool(req_tsym) and bool(resp_tsym) and resp_tsym != req_tsym)
            )
            if not mismatch:
                return resp
            logger.warning(
                "Shoonya GetQuotes identity mismatch (attempt %d/2): requested %s|%s (%s), got %s|%s (%s)",
                attempt,
                req_exch,
                req_tok,
                req_tsym or "--",
                resp_exch or "--",
                resp_tok or "--",
                resp_tsym or "--",
            )
        return {}

    def get_time_price_series(
        self,
        exchange: str,
        token: str,
        starttime: int,
        endtime: Optional[int] = None,
        intrv: str = "5",
    ) -> List[Dict[str, Any]]:
        return self.api.get_time_price_series(
            exchange=exchange,
            token=token,
            starttime=starttime,
            endtime=endtime,
            intrv=intrv,
        )

    def place_order(
        self,
        buy_or_sell: str,
        exchange: str,
        tradingsymbol: str,
        quantity: int,
        price_type: str = "LMT",
        price: float = 0.0,
        trigger_price: float = 0.0,
        product_type: str = "I",
        retention: str = "DAY",
        discloseqty: int = 0,
        remarks: str = "",
    ) -> Dict[str, Any]:
        """Place an order in LIVE mode or simulate fill/resting order in PAPER mode."""
        if self.settings.mode == "LIVE":
            return self.api.place_order(
                buy_or_sell=buy_or_sell,
                product_type=product_type,
                exchange=exchange,
                tradingsymbol=tradingsymbol,
                quantity=quantity,
                discloseqty=discloseqty,
                price_type=price_type,
                price=price,
                trigger_price=trigger_price,
                retention=retention,
                remarks=remarks or self.settings.sebi_algo_id,
            )

        return self._paper_place_order(
            buy_or_sell=buy_or_sell,
            exchange=exchange,
            tradingsymbol=tradingsymbol,
            quantity=quantity,
            price_type=price_type,
            price=price,
            trigger_price=trigger_price,
            remarks=remarks or self.settings.sebi_algo_id,
        )

    def modify_order(
        self,
        orderno: str,
        exchange: str,
        tradingsymbol: str,
        newquantity: int,
        newprice_type: str = "SL-LMT",
        newprice: float = 0.0,
        newtrigger_price: float = 0.0,
    ) -> Dict[str, Any]:
        if self.settings.mode == "LIVE":
            return self.api.modify_order(
                orderno=orderno,
                exchange=exchange,
                tradingsymbol=tradingsymbol,
                newquantity=newquantity,
                newprice_type=newprice_type,
                newprice=newprice,
                newtrigger_price=newtrigger_price,
            )

        with self._lock:
            order = self._paper_orders.get(orderno)
            if not order:
                return {"stat": "Not_Ok", "emsg": "Paper order not found"}
            if order["status"] in {"COMPLETE", "CANCELED", "REJECTED"}:
                return {"stat": "Not_Ok", "emsg": f"Cannot modify order in status {order['status']}"}
            order["qty"] = int(newquantity)
            order["prctyp"] = newprice_type
            order["prc"] = float(newprice)
            order["trgprc"] = float(newtrigger_price)
            logger.info(
                "[PAPER] Modified order %s (%s): qty=%s type=%s prc=%.2f trg=%.2f",
                orderno,
                tradingsymbol,
                newquantity,
                newprice_type,
                newprice,
                newtrigger_price,
            )
            return {"stat": "Ok", "result": orderno}

    def cancel_order(self, orderno: str) -> Dict[str, Any]:
        if self.settings.mode == "LIVE":
            return self.api.cancel_order(orderno=orderno)

        with self._lock:
            order = self._paper_orders.get(orderno)
            if not order:
                return {"stat": "Not_Ok", "emsg": "Paper order not found"}
            if order["status"] in {"COMPLETE", "CANCELED"}:
                return {"stat": "Ok", "result": orderno}
            order["status"] = "CANCELED"
            logger.info("[PAPER] Canceled order %s", orderno)
            return {"stat": "Ok", "result": orderno}

    def get_order_book(self) -> List[Dict[str, Any]]:
        if self.settings.mode == "LIVE":
            return self.api.get_order_book()
        with self._lock:
            return [dict(o) for o in self._paper_orders.values()]

    def get_order_status(self, orderno: str) -> Optional[Dict[str, Any]]:
        try:
            orders = self.get_order_book()
        except Exception as exc:
            logger.warning("OrderBook status lookup failed for %s: %s", orderno, exc)
            return None
        for order in orders:
            if str(order.get("norenordno")) == str(orderno):
                return order
        return None

    def get_positions(self) -> List[Dict[str, Any]]:
        if self.settings.mode == "LIVE":
            return self.api.get_positions()
        with self._lock:
            return [dict(pos) for pos in self._paper_positions.values()]

    def get_trade_book(self) -> List[Dict[str, Any]]:
        if self.settings.mode == "LIVE":
            return self.api.get_trade_book() if hasattr(self.api, "get_trade_book") else []
        with self._lock:
            return [
                dict(o)
                for o in self._paper_orders.values()
                if str(o.get("status") or "").upper() == "COMPLETE"
            ]

    def get_holdings(self) -> List[Dict[str, Any]]:
        if self.settings.mode == "LIVE" and hasattr(self.api, "get_holdings"):
            return self.api.get_holdings()
        return []

    def get_last_raw_broker_payload(self) -> Dict[str, Any]:
        """Return thread-safe copy of raw Shoonya API payloads from the latest live snapshot."""
        with self._lock:
            return {
                k: (dict(v) if isinstance(v, dict) else list(v) if isinstance(v, list) else v)
                for k, v in self._last_raw_broker_payload.items()
            }

    @staticmethod
    def _to_float(val: Any, default: float = 0.0) -> float:
        try:
            return float(val)
        except (TypeError, ValueError):
            return default

    def update_credentials(self, settings: AppSettings) -> None:
        """Apply updated Shoonya credentials and clear cached session state."""
        with self._lock:
            self.settings = settings
            self._broker_snapshot_cache = None
            self._broker_snapshot_ts = 0.0
            self._cached_user_details = None
            uid = settings.shoonya_user_id.strip().upper()
            actid = (settings.shoonya_account_id or uid).strip().upper()
            if hasattr(self.api, "username"):
                self.api.username = uid
            if hasattr(self.api, "account_id"):
                self.api.account_id = actid
            if hasattr(self.api, "api_key"):
                self.api.api_key = settings.shoonya_api_key.strip()
            if hasattr(self.api, "secret_key"):
                self.api.secret_key = settings.shoonya_secret_key.strip()
            if settings.shoonya_access_token:
                raw_ub = getattr(self.api, "_use_bearer", True)
                use_bearer = raw_ub if isinstance(raw_ub, bool) else True
                susertoken = getattr(self.api, "susertoken", "") or settings.shoonya_access_token
                if hasattr(self.api, "access_token"):
                    self.api.access_token = settings.shoonya_access_token if use_bearer else ""
                if hasattr(self.api, "injectOAuthHeader"):
                    try:
                        self.api.injectOAuthHeader(
                            settings.shoonya_access_token,
                            uid,
                            actid,
                            susertoken=susertoken,
                            use_bearer=use_bearer,
                        )
                    except TypeError:
                        self.api.injectOAuthHeader(
                            settings.shoonya_access_token,
                            uid,
                            actid,
                            susertoken=susertoken,
                        )
            else:
                if hasattr(self.api, "access_token"):
                    self.api.access_token = ""
                if hasattr(self.api, "susertoken"):
                    self.api.susertoken = ""
                if hasattr(self.api, "_quick_susertoken"):
                    self.api._quick_susertoken = ""
                if hasattr(self.api, "_use_bearer"):
                    self.api._use_bearer = False
                sess = getattr(self.api, "_session", None)
                if sess is not None and hasattr(sess, "headers"):
                    sess.headers.pop("Authorization", None)

    def get_live_broker_snapshot(
        self,
        force: bool = False,
        allow_stale_bg: bool = False,
    ) -> Dict[str, Any]:
        """Fetch live Shoonya account limits, order book, and positions (cached to avoid API stampedes)."""
        empty_snapshot: Dict[str, Any] = {
            "connected": False,
            "user_id": self.settings.shoonya_user_id,
            "account_id": self.settings.shoonya_account_id or self.settings.shoonya_user_id,
            "profile_name": "",
            "account_name": "",
            "cash": 0.0,
            "payin": 0.0,
            "payout": 0.0,
            "collateral": 0.0,
            "margin_used": 0.0,
            "net_available": 0.0,
            "realized_pnl": 0.0,
            "unrealized_pnl": 0.0,
            "request_time": "",
            "orders": [],
            "trades": [],
            "positions": [],
            "holdings": [],
            "books_complete": True,
            "error": "",
        }
        if self.session_paused:
            empty_snapshot["error"] = self.session_pause_reason or "Session transferred to another instance"
            return empty_snapshot
        if not (getattr(self.api, "access_token", "") or getattr(self.api, "susertoken", "")):
            return empty_snapshot

        now_ist = datetime.now(IST)
        in_market = (
            now_ist.weekday() < 5
            and self.settings.market_open_time <= now_ist.time() <= self.settings.market_close_time
        )
        ok_ttl = 25.0 if in_market else 60.0

        def _fresh_cached() -> Optional[Dict[str, Any]]:
            if force or self._broker_snapshot_cache is None:
                return None
            is_healthy = bool(self._broker_snapshot_cache.get("connected")) and bool(
                self._broker_snapshot_cache.get("books_complete", True)
            )
            ttl = ok_ttl if is_healthy else 10.0
            if (time.monotonic() - self._broker_snapshot_ts) < ttl:
                return dict(self._broker_snapshot_cache)
            return None

        with self._lock:
            cached = _fresh_cached()
            if cached is not None:
                return cached

        if allow_stale_bg and not force:
            with self._lock:
                stale_copy = (
                    dict(self._broker_snapshot_cache)
                    if isinstance(self._broker_snapshot_cache, dict)
                    else None
                )
                should_spawn = not self._broker_bg_refreshing
                if stale_copy is not None or not os.getenv("PYTEST_CURRENT_TEST"):
                    if should_spawn:
                        self._broker_bg_refreshing = True
                    result_snap: Optional[Dict[str, Any]] = (
                        stale_copy if stale_copy is not None else dict(empty_snapshot)
                    )
                else:
                    should_spawn = False
                    result_snap = None
            if result_snap is not None:
                if should_spawn:
                    def _bg_refresh() -> None:
                        try:
                            self.get_live_broker_snapshot(force=True, allow_stale_bg=False)
                        except Exception as exc:
                            logger.debug("Background broker snapshot refresh skipped: %s", exc)
                        finally:
                            with self._lock:
                                self._broker_bg_refreshing = False

                    threading.Thread(
                        target=_bg_refresh,
                        name="broker-snapshot-bg",
                        daemon=True,
                    ).start()
                return result_snap

        with self._broker_snapshot_fetch_lock:
            with self._lock:
                cached = _fresh_cached()
                if cached is not None:
                    return cached
                prev_cache = (
                    dict(self._broker_snapshot_cache)
                    if isinstance(self._broker_snapshot_cache, dict)
                    else None
                )

            snapshot = dict(empty_snapshot)
            books_failed = False
            session_expired_books = False
            last_book_err = ""
            raw_payload: Dict[str, Any] = {
                "limits": {},
                "user_details": {},
                "orders": [],
                "trades": [],
                "positions": [],
                "holdings": [],
            }
            try:
                limits = self.api.get_limits()
                if isinstance(limits, dict):
                    raw_payload["limits"] = dict(limits)
                if isinstance(limits, dict) and limits.get("stat") == "Ok":
                    cash = self._to_float(limits.get("cash"))
                    payin = self._to_float(limits.get("payin"))
                    payout = self._to_float(limits.get("payout"))
                    collateral = self._to_float(limits.get("brkcollamt"))
                    margin_used = self._to_float(limits.get("marginused"))
                    net_avail = round(cash + payin + collateral - margin_used, 2)
                    snapshot.update(
                        {
                            "connected": True,
                            "profile_name": str(limits.get("prfname") or "SHOONYA"),
                            "cash": cash,
                            "payin": payin,
                            "payout": payout,
                            "collateral": collateral,
                            "margin_used": margin_used,
                            "net_available": net_avail,
                            "request_time": str(limits.get("request_time") or ""),
                        }
                    )
                elif isinstance(limits, dict):
                    snapshot["error"] = str(limits.get("emsg") or "Unable to fetch Limits")
            except Exception as exc:
                snapshot["error"] = str(exc)

            if not snapshot["connected"]:
                with self._lock:
                    self._broker_snapshot_cache = dict(snapshot)
                    self._broker_snapshot_ts = time.monotonic()
                    self._last_raw_broker_payload = raw_payload
                return snapshot

            if self._cached_user_details is not None:
                snapshot.update(self._cached_user_details)
                raw_payload["user_details"] = dict(self._cached_user_details)
            elif hasattr(self.api, "get_user_details"):
                try:
                    user_info = self.api.get_user_details()
                    if isinstance(user_info, dict):
                        raw_payload["user_details"] = dict(user_info)
                    if isinstance(user_info, dict) and user_info.get("stat") == "Ok":
                        details_patch: Dict[str, str] = {
                            "account_name": str(
                                user_info.get("uname") or user_info.get("cliname") or ""
                            )
                        }
                        if user_info.get("actid"):
                            details_patch["account_id"] = str(user_info["actid"])
                        if user_info.get("uid"):
                            details_patch["user_id"] = str(user_info["uid"])
                        snapshot.update(details_patch)
                        with self._lock:
                            self._cached_user_details = details_patch
                except Exception:
                    pass

            try:
                try:
                    raw_orders_res = self.api.get_order_book(_retry=True, _allow_jkey_fallback=True) or []
                except TypeError:
                    raw_orders_res = self.api.get_order_book() or []
                raw_orders = [dict(o) for o in raw_orders_res if isinstance(o, dict)] if isinstance(raw_orders_res, list) else []
                raw_payload["orders"] = raw_orders
                norm_orders = []
                for o in raw_orders:
                    norm_orders.append(
                        {
                            "norenordno": str(o.get("norenordno") or ""),
                            "exchordid": str(o.get("exchordid") or ""),
                            "norentm": str(o.get("norentm") or ""),
                            "exch": str(o.get("exch") or ""),
                            "tsym": str(o.get("tsym") or ""),
                            "trantype": str(o.get("trantype") or ""),
                            "prd": str(o.get("s_prdt_ali") or o.get("prd") or ""),
                            "prctyp": str(o.get("prctyp") or ""),
                            "qty": str(o.get("qty") or "0"),
                            "fillshares": str(o.get("fillshares") or "0"),
                            "prc": str(o.get("avgprc") or o.get("prc") or "0"),
                            "trgprc": str(o.get("trgprc") or "0"),
                            "status": str(o.get("status") or ""),
                            "ordersource": str(o.get("ordersource") or ""),
                            "reason": str(o.get("rejreason") or o.get("remarks") or ""),
                        }
                    )
                snapshot["orders"] = norm_orders
            except Exception as exc:
                books_failed = True
                last_book_err = str(exc)
                if any(
                    tok in last_book_err.lower()
                    for tok in ("session", "invalid session", "expired", "not logged in", "401")
                ):
                    session_expired_books = True
                logger.warning("Live OrderBook fetch failed during broker snapshot: %s", exc)

            if not session_expired_books:
                try:
                    if hasattr(self.api, "get_trade_book"):
                        try:
                            raw_trades_res = self.api.get_trade_book(_retry=False, _allow_jkey_fallback=False) or []
                        except TypeError:
                            raw_trades_res = self.api.get_trade_book() or []
                        raw_trades = [dict(t) for t in raw_trades_res if isinstance(t, dict)] if isinstance(raw_trades_res, list) else []
                        raw_payload["trades"] = raw_trades
                        norm_trades = []
                        for t in raw_trades:
                            norm_trades.append(
                                {
                                    "flid": str(t.get("flid") or ""),
                                    "norenordno": str(t.get("norenordno") or ""),
                                    "exchordid": str(t.get("exchordid") or ""),
                                    "fltm": str(t.get("fltm") or t.get("norentm") or ""),
                                    "exch": str(t.get("exch") or ""),
                                    "tsym": str(t.get("tsym") or ""),
                                    "trantype": str(t.get("trantype") or ""),
                                    "prd": str(t.get("s_prdt_ali") or t.get("prd") or ""),
                                    "flqty": str(t.get("flqty") or t.get("fillshares") or "0"),
                                    "flprc": str(t.get("flprc") or t.get("prc") or "0"),
                                    "ordersource": str(t.get("ordersource") or ""),
                                    "remarks": str(t.get("remarks") or ""),
                                }
                            )
                        snapshot["trades"] = norm_trades
                except Exception as exc:
                    books_failed = True
                    last_book_err = last_book_err or str(exc)
                    if any(
                        tok in str(exc).lower()
                        for tok in ("session", "invalid session", "expired", "not logged in", "401")
                    ):
                        session_expired_books = True
                    logger.warning("Live TradeBook fetch failed during broker snapshot: %s", exc)

            if not session_expired_books:
                try:
                    try:
                        raw_positions_res = self.api.get_positions(_retry=False, _allow_jkey_fallback=False) or []
                    except TypeError:
                        raw_positions_res = self.api.get_positions() or []
                    raw_positions = [dict(p) for p in raw_positions_res if isinstance(p, dict)] if isinstance(raw_positions_res, list) else []
                    raw_payload["positions"] = raw_positions
                    norm_positions = []
                    total_rpnl = 0.0
                    total_urmtom = 0.0
                    for p in raw_positions:
                        rp = self._to_float(p.get("rpnl"))
                        ur = self._to_float(p.get("urmtom"))
                        total_rpnl += rp
                        total_urmtom += ur
                        norm_positions.append(
                            {
                                "exch": str(p.get("exch") or ""),
                                "tsym": str(p.get("tsym") or ""),
                                "prd": str(p.get("s_prdt_ali") or p.get("prd") or ""),
                                "netqty": str(p.get("netqty") or "0"),
                                "netavgprc": str(p.get("netavgprc") or "0.00"),
                                "lp": str(p.get("lp") or "0.00"),
                                "rpnl": str(p.get("rpnl") or "0.00"),
                                "urmtom": str(p.get("urmtom") or "0.00"),
                            }
                        )
                    snapshot["positions"] = norm_positions
                    snapshot["realized_pnl"] = round(total_rpnl, 2)
                    snapshot["unrealized_pnl"] = round(total_urmtom, 2)
                except Exception as exc:
                    books_failed = True
                    last_book_err = last_book_err or str(exc)
                    if any(
                        tok in str(exc).lower()
                        for tok in ("session", "invalid session", "expired", "not logged in", "401")
                    ):
                        session_expired_books = True
                    logger.warning("Live PositionBook fetch failed during broker snapshot: %s", exc)

            if not session_expired_books:
                try:
                    if hasattr(self.api, "get_holdings"):
                        try:
                            raw_holdings_res = self.api.get_holdings("C", _retry=False, _allow_jkey_fallback=False) or []
                        except TypeError:
                            raw_holdings_res = self.api.get_holdings() or []
                        raw_holdings = [dict(h) for h in raw_holdings_res if isinstance(h, dict)] if isinstance(raw_holdings_res, list) else []
                        raw_payload["holdings"] = raw_holdings
                        norm_holdings = []
                        for h in raw_holdings:
                            exch_tsym = h.get("exch_tsym")
                            tsym = ""
                            exch = str(h.get("exch") or "")
                            if isinstance(exch_tsym, list) and exch_tsym and isinstance(exch_tsym[0], dict):
                                tsym = str(exch_tsym[0].get("tsym") or "")
                                exch = exch or str(exch_tsym[0].get("exch") or "")
                            tsym = tsym or str(h.get("tsym") or "")
                            norm_holdings.append(
                                {
                                    "exch": exch,
                                    "tsym": tsym,
                                    "holdqty": str(h.get("holdqty") or h.get("npoadqty") or "0"),
                                    "btstqty": str(h.get("btstqty") or "0"),
                                    "upldprc": str(h.get("upldprc") or "0.00"),
                                }
                            )
                        snapshot["holdings"] = norm_holdings
                except Exception as exc:
                    logger.debug("Live Holdings fetch failed: %s", exc)

            snapshot["books_complete"] = not books_failed
            if books_failed:
                snapshot["error"] = snapshot.get("error") or last_book_err
                if (
                    prev_cache is not None
                    and prev_cache.get("connected")
                    and prev_cache.get("books_complete", True)
                ):
                    for key in (
                        "orders",
                        "trades",
                        "positions",
                        "holdings",
                        "realized_pnl",
                        "unrealized_pnl",
                    ):
                        snapshot[key] = prev_cache[key]
                with self._lock:
                    self._broker_snapshot_cache = dict(snapshot)
                    self._broker_snapshot_ts = time.monotonic()
            else:
                with self._lock:
                    self._broker_snapshot_cache = dict(snapshot)
                    self._broker_snapshot_ts = time.monotonic()
                    self._last_raw_broker_payload = raw_payload
            return snapshot

    def place_live_broker_order(
        self,
        exchange: str,
        tradingsymbol: str,
        buy_or_sell: str,
        quantity: int,
        price_type: str = "LMT",
        price: float = 0.0,
        product_type: str = "M",
    ) -> Dict[str, Any]:
        """Place a manual/test order directly on the live Shoonya broker API."""
        if not (getattr(self.api, "access_token", "") or getattr(self.api, "susertoken", "")):
            return {"stat": "Not_Ok", "emsg": "Shoonya session is not authenticated. Connect account first."}

        prd = str(product_type).strip().upper()
        if prd in ("NRML", "NORMAL", "C", "CNC"):
            prd = "M"
        elif prd in ("MIS", "INTRADAY"):
            prd = "I"

        now_ist = datetime.now(IST)
        mkt_open = now_ist.replace(hour=9, minute=15, second=0, microsecond=0)
        mkt_close = now_ist.replace(hour=15, minute=30, second=0, microsecond=0)
        is_market_hours = (now_ist.weekday() < 5) and (mkt_open <= now_ist <= mkt_close)
        amo_flag = "NO" if is_market_hours else "YES"

        norm_prctyp = price_type.strip().upper()
        norm_price = float(price)
        norm_side = buy_or_sell.strip().upper()
        norm_exch = exchange.strip().upper()
        norm_tsym = tradingsymbol.strip().upper()

        # SEBI ALGO_CHK rule on Shoonya rejects MKT orders via API ("MKT Order type not allowed for API order").
        # Convert MKT to a marketable LMT order using live LTP +/- protective buffer.
        if norm_prctyp == "MKT":
            norm_prctyp = "LMT"
            if norm_price <= 0:
                ref_ltp = 0.0
                key = self._token_by_tsym.get(norm_tsym, "")
                if key:
                    ref_ltp = float(self.ltp_cache.get(key) or 0.0)
                if ref_ltp <= 0:
                    try:
                        sc = self.api.searchscrip(norm_exch, norm_tsym)
                        vals = sc.get("values") if isinstance(sc, dict) else None
                        if isinstance(vals, list) and vals:
                            tok = str(vals[0].get("token") or "")
                            if tok:
                                q = self.api.get_quotes(norm_exch, tok)
                                if isinstance(q, dict):
                                    ref_ltp = float(q.get("lp") or q.get("c") or 0.0)
                    except Exception:
                        pass
                if ref_ltp > 0:
                    norm_price = round(ref_ltp + 5.0, 1) if norm_side == "B" else round(max(0.05, ref_ltp - 5.0), 1)
                else:
                    return {
                        "stat": "Not_Ok",
                        "emsg": "Shoonya SEBI ALGO_CHK disallows MKT API orders. Switch to LMT and enter a Limit Price.",
                    }

        try:
            resp = self.api.place_order(
                buy_or_sell=norm_side,
                product_type=prd,
                exchange=norm_exch,
                tradingsymbol=norm_tsym,
                quantity=int(quantity),
                discloseqty=0,
                price_type=norm_prctyp,
                price=norm_price,
                trigger_price=0.0,
                retention="DAY",
                remarks=self.settings.sebi_algo_id or "UI_MANUAL",
                amo=amo_flag,
            )
        except Exception as exc:
            resp = {"stat": "Not_Ok", "emsg": str(exc)}
        self.get_live_broker_snapshot(force=True)
        return resp if isinstance(resp, dict) else {"stat": "Not_Ok", "emsg": str(resp)}

    def _paper_place_order(
        self,
        buy_or_sell: str,
        exchange: str,
        tradingsymbol: str,
        quantity: int,
        price_type: str,
        price: float,
        trigger_price: float,
        remarks: str,
    ) -> Dict[str, Any]:
        with self._lock:
            orderno = f"PAPER-{uuid.uuid4().hex[:10].upper()}"
            key = self._token_by_tsym.get(tradingsymbol, "")
            ltp = self.ltp_cache.get(key) if key else None
            order = {
                "norenordno": orderno,
                "exch": exchange,
                "tsym": tradingsymbol,
                "trantype": buy_or_sell,
                "qty": int(quantity),
                "fillshares": 0,
                "prctyp": price_type,
                "prc": float(price),
                "trgprc": float(trigger_price),
                "avgprc": 0.0,
                "status": "OPEN" if price_type == "LMT" else "TRIGGER_PENDING",
                "remarks": remarks,
            }
            self._paper_orders[orderno] = order

            # Immediate realistic paper fill if market or marketable limit
            slip = self.settings.paper_slippage_pts
            if price_type == "MKT":
                ref_px = ltp if ltp is not None else float(price)
                fill_px = round((ref_px + slip) if buy_or_sell == "B" else max(0.05, ref_px - slip), 2)
                self._fill_paper_order(order, fill_px)
            elif price_type == "LMT" and ltp is not None:
                if buy_or_sell == "B" and price >= ltp:
                    fill_px = round(min(price, ltp + slip), 2)
                    self._fill_paper_order(order, fill_px)
                elif buy_or_sell == "S" and price <= ltp:
                    fill_px = round(max(price, max(0.05, ltp - slip)), 2)
                    self._fill_paper_order(order, fill_px)

            logger.info(
                "[PAPER] Placed %s %s %s qty=%d type=%s prc=%.2f trg=%.2f -> status=%s avg=%.2f",
                orderno,
                buy_or_sell,
                tradingsymbol,
                quantity,
                price_type,
                price,
                trigger_price,
                order["status"],
                order["avgprc"],
            )
            return {"stat": "Ok", "norenordno": orderno}

    def _fill_paper_order(self, order: Dict[str, Any], fill_price: float) -> None:
        order["status"] = "COMPLETE"
        order["fillshares"] = order["qty"]
        order["avgprc"] = float(fill_price)
        tsym = order["tsym"]
        qty = int(order["qty"])
        signed_qty = qty if order["trantype"] == "B" else -qty

        pos = self._paper_positions.setdefault(
            tsym,
            {"tsym": tsym, "exch": order["exch"], "netqty": "0", "netavgprc": "0.0"},
        )
        prev_qty = int(pos["netqty"])
        new_qty = prev_qty + signed_qty
        pos["netqty"] = str(new_qty)
        if new_qty != 0:
            pos["netavgprc"] = f"{fill_price:.2f}"

        for listener in list(self._order_listeners):
            try:
                listener(dict(order))
            except Exception as exc:
                logger.error("Paper order listener error: %s", exc)

    def _evaluate_paper_orders_for_key(self, key: str, ltp: float) -> None:
        with self._lock:
            for order in list(self._paper_orders.values()):
                if order["status"] not in {"OPEN", "TRIGGER_PENDING"}:
                    continue
                tsym_key = self._token_by_tsym.get(order["tsym"])
                if tsym_key != key:
                    continue

                slip = self.settings.paper_slippage_pts
                if order["prctyp"] == "SL-LMT" and order["trantype"] == "S" and ltp <= order["trgprc"]:
                    fill_px = round(max(order["prc"], max(0.05, ltp - slip)), 2)
                    self._fill_paper_order(order, fill_px)
                elif order["prctyp"] == "LMT":
                    if order["trantype"] == "B" and ltp <= order["prc"]:
                        self._fill_paper_order(order, round(min(order["prc"], ltp + slip), 2))
                    elif order["trantype"] == "S" and ltp >= order["prc"]:
                        self._fill_paper_order(order, round(max(order["prc"], ltp - slip), 2))

    def export_paper_state(self) -> Dict[str, Any]:
        """Return thread-safe snapshot of PAPER mode simulated orders and positions."""
        with self._lock:
            return {
                "orders": {str(k): dict(v) for k, v in self._paper_orders.items()},
                "positions": {str(k): dict(v) for k, v in self._paper_positions.items()},
            }

    def restore_paper_state(self, data: Dict[str, Any]) -> None:
        """Restore simulated PAPER mode orders and positions from persisted session state."""
        if not isinstance(data, dict):
            return
        orders = data.get("orders")
        positions = data.get("positions")
        with self._lock:
            if isinstance(orders, dict):
                for k, v in orders.items():
                    if isinstance(v, dict):
                        self._paper_orders[str(k)] = dict(v)
            if isinstance(positions, dict):
                for k, v in positions.items():
                    if isinstance(v, dict):
                        self._paper_positions[str(k)] = dict(v)

    def ensure_paper_sl_order(
        self,
        order_id: str,
        exchange: str,
        tradingsymbol: str,
        quantity: int,
        trigger_price: float,
        limit_price: float,
        remarks: str = "",
    ) -> str:
        """Ensure a resting PAPER SL-LMT sell order exists after session restore."""
        oid = str(order_id or "").strip() or f"PAPER-{uuid.uuid4().hex[:10].upper()}"
        with self._lock:
            existing = self._paper_orders.get(oid)
            if existing and str(existing.get("status") or "").upper() in {"OPEN", "TRIGGER_PENDING"}:
                return oid
            self._paper_orders[oid] = {
                "norenordno": oid,
                "exch": exchange,
                "tsym": tradingsymbol,
                "trantype": "S",
                "qty": int(quantity),
                "fillshares": 0,
                "prctyp": "SL-LMT",
                "prc": float(limit_price),
                "trgprc": float(trigger_price),
                "avgprc": 0.0,
                "status": "TRIGGER_PENDING",
                "remarks": remarks or self.settings.sebi_algo_id,
            }
            if tradingsymbol not in self._paper_positions and int(quantity) > 0:
                self._paper_positions[tradingsymbol] = {
                    "tsym": tradingsymbol,
                    "exch": exchange,
                    "netqty": str(int(quantity)),
                    "netavgprc": f"{float(trigger_price):.2f}",
                }
        return oid
