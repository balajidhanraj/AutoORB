"""Automated Selenium + TOTP OAuth 2.0 login and daily token manager for Shoonya."""

from __future__ import annotations

import gc
import inspect
import json
import threading
import time
from datetime import datetime
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Callable, Dict, Optional, Tuple
from urllib.parse import parse_qs, urlparse

import pyotp

from config.settings import IST, AppSettings
from utils.logger import get_logger
from utils.notifier import TelegramNotifier

logger = get_logger("broker.auth")

# Process-wide locks so at most one OAuth flow and one Headless Chromium browser
# can ever run at a time (prevents 512 MB OOM kills on Render Free tier).
_AUTH_FLOW_LOCK = threading.RLock()
_BROWSER_AUTH_LOCK = threading.Lock()


def _quit_driver_safely(driver: Any) -> None:
    """Force-close Selenium WebDriver + chromedriver child process and trigger GC."""
    if driver is None:
        return
    try:
        driver.quit()
    except Exception:
        pass
    try:
        svc = getattr(driver, "service", None)
        proc = getattr(svc, "process", None) if svc is not None else None
        if proc is not None and proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=3)
            except Exception:
                proc.kill()
    except Exception:
        pass
    gc.collect()


def parse_oauth_code_from_url(url: str) -> Optional[str]:
    """Extract the OAuth authorization `code` query parameter from a redirect URL."""
    if not url:
        return None
    parsed = urlparse(url)
    params = parse_qs(parsed.query)
    codes = params.get("code")
    if not codes:
        return None
    code = codes[0].strip()
    return code or None


def should_wait_for_totp_window(
    current_epoch: Optional[float] = None,
    threshold: float = 26.0,
) -> Tuple[bool, float]:
    """Check if the current time is too close to a 30-second TOTP rollover boundary."""
    now = time.time() if current_epoch is None else current_epoch
    remainder = now % 30.0
    if remainder > threshold:
        wait_seconds = max(5.0, (30.0 - remainder) + 0.5)
        return True, round(wait_seconds, 2)
    return False, 0.0


class _OAuthCallbackServer:
    """Ephemeral local HTTP listener to capture the OAuth redirect code cleanly."""

    def __init__(self, redirect_uri: str) -> None:
        parsed = urlparse(redirect_uri)
        self.host = parsed.hostname or "127.0.0.1"
        self.port = parsed.port or 8080
        self.captured_code: Optional[str] = None
        self._server: Optional[HTTPServer] = None
        self._thread: Optional[threading.Thread] = None

    def start(self) -> bool:
        parent = self

        class _Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                code = parse_oauth_code_from_url(self.path)
                if code:
                    parent.captured_code = code
                body = b"<html><body><h3>Shoonya OAuth code captured. You may close this tab.</h3></body></html>"
                self.send_response(200)
                self.send_header("Content-Type", "text/html")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

        try:
            self._server = HTTPServer((self.host, self.port), _Handler)
            self._server.timeout = 0.5
            self._thread = threading.Thread(
                target=self._serve,
                name="oauth-callback-server",
                daemon=True,
            )
            self._thread.start()
            return True
        except OSError as exc:
            logger.debug("Ephemeral OAuth callback server unavailable on %s:%s (%s)", self.host, self.port, exc)
            return False

    def _serve(self) -> None:
        if self._server is None:
            return
        while self.captured_code is None:
            try:
                self._server.handle_request()
            except Exception:
                break

    def stop(self) -> None:
        if self._server is not None:
            try:
                self._server.server_close()
            except Exception:
                pass
            self._server = None


class ShoonyaAuthenticator:
    """Manages daily Shoonya OAuth 2.0 session caching and headless Selenium + TOTP login."""

    RETRY_BACKOFFS_SEC = (10, 25, 45)

    def __init__(
        self,
        settings: AppSettings,
        api_client: Any,
        notifier: Optional[TelegramNotifier] = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.settings = settings
        self.api = api_client
        self.notifier = notifier
        self._sleep = sleep_fn
        self.last_login_status: str = "UNAUTHENTICATED"
        self.last_token_date: Optional[str] = None
        self.last_synced_backup_ip: str = ""
        self.last_ip_sync_status: str = "MONITORING"
        self.last_ip_sync_time: Optional[str] = None
        self._last_login_monotonic: float = 0.0
        self._token_persist_callback: Optional[Callable[[Dict[str, Any]], None]] = None

    def register_token_persist_callback(
        self,
        callback: Optional[Callable[[Dict[str, Any]], None]],
    ) -> None:
        self._token_persist_callback = callback

    @staticmethod
    def _today_ist_str() -> str:
        return datetime.now(IST).strftime("%Y-%m-%d")

    def export_token_payload(self) -> Optional[Dict[str, Any]]:
        token = str(self.settings.shoonya_access_token or getattr(self.api, "access_token", "") or getattr(self.api, "susertoken", "") or "").strip()
        if not token or not self.last_token_date:
            return None
        raw_q = getattr(self.api, "_quick_susertoken", "")
        ws_tok = raw_q.strip() if isinstance(raw_q, str) else ""
        return {
            "date": self.last_token_date,
            "access_token": token,
            "susertoken": str(getattr(self.api, "susertoken", "") or token).strip(),
            "ws_susertoken": ws_tok or str(getattr(self.api, "susertoken", "") or token).strip(),
            "use_bearer": bool(getattr(self.api, "_use_bearer", True)),
            "user_id": self.settings.shoonya_user_id,
            "created_at": datetime.now(IST).isoformat(),
        }

    def load_cached_token(self, external_payload: Optional[Dict[str, Any]] = None) -> Optional[str]:
        """Load today's cached OAuth access token (disk or external store) and verify with get_limits()."""
        token_path = Path(self.settings.token_file_path)
        today_str = self._today_ist_str()
        candidate_token = ""
        susertoken = ""
        ws_susertoken = ""
        use_bearer = True

        candidates: list[Dict[str, Any]] = []
        if token_path.exists():
            try:
                disk_payload = json.loads(token_path.read_text(encoding="utf-8"))
                if isinstance(disk_payload, dict):
                    candidates.append(disk_payload)
            except Exception as exc:
                logger.warning("Failed reading token cache %s: %s", token_path, exc)
        if isinstance(external_payload, dict) and external_payload.get("access_token"):
            candidates.append(external_payload)

        expected_uid = self.settings.shoonya_user_id.strip().upper()
        for payload in candidates:
            cached_uid = str(payload.get("user_id") or "").strip().upper()
            created_dt_str = str(payload.get("created_at") or "")
            is_recent = False
            if created_dt_str:
                try:
                    created_dt = datetime.fromisoformat(created_dt_str)
                    age_hours = (datetime.now(IST) - created_dt).total_seconds() / 3600.0
                    if 0 <= age_hours < 18:
                        is_recent = True
                except Exception:
                    pass
            if (
                (payload.get("date") == today_str or is_recent)
                and payload.get("access_token")
                and (not cached_uid or not expected_uid or cached_uid == expected_uid)
            ):
                candidate_token = str(payload["access_token"]).strip()
                susertoken = str(payload.get("susertoken") or "").strip()
                ws_susertoken = str(payload.get("ws_susertoken") or "").strip()
                raw_ub = payload.get("use_bearer", True)
                use_bearer = raw_ub if isinstance(raw_ub, bool) else str(raw_ub).lower() not in {"false", "0", "no"}
                break

        if not candidate_token and self.settings.shoonya_access_token:
            candidate_token = self.settings.shoonya_access_token

        if not candidate_token:
            return None

        try:
            ws_tok = ws_susertoken or susertoken or candidate_token
            supports_ws_arg = False
            try:
                supports_ws_arg = "ws_susertoken" in inspect.signature(self.api.injectOAuthHeader).parameters
            except (TypeError, ValueError):
                supports_ws_arg = False
            if not use_bearer:
                kwargs_hd: Dict[str, Any] = {"susertoken": susertoken or candidate_token, "use_bearer": False}
                if supports_ws_arg:
                    kwargs_hd["ws_susertoken"] = ws_tok
                self.api.injectOAuthHeader(
                    candidate_token,
                    self.settings.shoonya_user_id,
                    self.settings.shoonya_account_id,
                    **kwargs_hd,
                )
            elif susertoken and susertoken != candidate_token:
                kwargs_hd = {"susertoken": susertoken}
                if supports_ws_arg:
                    kwargs_hd["ws_susertoken"] = ws_tok
                self.api.injectOAuthHeader(
                    candidate_token,
                    self.settings.shoonya_user_id,
                    self.settings.shoonya_account_id,
                    **kwargs_hd,
                )
            else:
                if supports_ws_arg:
                    self.api.injectOAuthHeader(
                        candidate_token,
                        self.settings.shoonya_user_id,
                        self.settings.shoonya_account_id,
                        ws_susertoken=ws_tok,
                    )
                else:
                    self.api.injectOAuthHeader(
                        candidate_token,
                        self.settings.shoonya_user_id,
                        self.settings.shoonya_account_id,
                    )
            try:
                limits = self.api.get_limits(_retry=False)
            except TypeError:
                limits = self.api.get_limits()
            if isinstance(limits, dict) and limits.get("stat") == "Ok":
                self.settings.shoonya_access_token = candidate_token
                self.last_login_status = "AUTHENTICATED (CACHED)"
                self.last_token_date = today_str
                if not token_path.exists():
                    try:
                        token_path.parent.mkdir(parents=True, exist_ok=True)
                        token_path.write_text(
                            json.dumps(
                                {
                                    "date": today_str,
                                    "access_token": candidate_token,
                                    "susertoken": susertoken or candidate_token,
                                    "ws_susertoken": ws_susertoken or susertoken or candidate_token,
                                    "use_bearer": use_bearer,
                                    "user_id": self.settings.shoonya_user_id,
                                    "created_at": datetime.now(IST).isoformat(),
                                },
                                indent=2,
                            ),
                            encoding="utf-8",
                        )
                    except Exception:
                        pass
                logger.info("Loaded and verified cached Shoonya access token for %s", today_str)
                return candidate_token
        except Exception as exc:
            logger.warning("Cached token validation failed: %s", exc)

        return None

    def save_token(self, access_token: str, use_bearer: bool = True) -> None:
        """Persist today's validated OAuth token to disk and optional remote callback."""
        today_str = self._today_ist_str()
        token_path = Path(self.settings.token_file_path)
        token_path.parent.mkdir(parents=True, exist_ok=True)
        raw_q = getattr(self.api, "_quick_susertoken", "")
        ws_tok = raw_q.strip() if isinstance(raw_q, str) else ""
        payload = {
            "date": today_str,
            "access_token": access_token,
            "susertoken": getattr(self.api, "susertoken", "") or access_token,
            "ws_susertoken": ws_tok or getattr(self.api, "susertoken", "") or access_token,
            "use_bearer": bool(use_bearer),
            "user_id": self.settings.shoonya_user_id,
            "created_at": datetime.now(IST).isoformat(),
        }
        token_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
        self.settings.shoonya_access_token = access_token
        self.last_token_date = today_str
        self.last_login_status = "AUTHENTICATED"
        if self._token_persist_callback is not None:
            try:
                self._token_persist_callback(payload)
            except Exception as exc:
                logger.warning("Token persist callback failed: %s", exc)

    def generate_totp(self, current_epoch: Optional[float] = None) -> str:
        """Generate a valid 6-digit TOTP, sleeping past 30-second boundary rollovers."""
        if not self.settings.shoonya_totp_secret:
            raise ValueError("SHOONYA_TOTP_SECRET is not configured")

        should_wait, wait_sec = should_wait_for_totp_window(current_epoch=current_epoch)
        if should_wait:
            logger.info("Near 30s TOTP boundary; sleeping %.2fs for fresh OTP window", wait_sec)
            self._sleep(wait_sec)

        return pyotp.TOTP(self.settings.shoonya_totp_secret).now()

    def _create_webdriver(self) -> Any:
        """Create a Chromium WebDriver configured for headless Linux VPS or local desktop."""
        from selenium import webdriver
        from selenium.webdriver.chrome.options import Options
        from selenium.webdriver.chrome.service import Service

        options = Options()
        if self.settings.headless_browser:
            options.add_argument("--headless=new")
        options.add_argument("--no-sandbox")
        options.add_argument("--disable-dev-shm-usage")
        options.add_argument("--disable-gpu")
        options.add_argument("--disable-software-rasterizer")
        options.add_argument("--window-size=800,600")
        options.add_argument("--disable-extensions")
        options.add_argument("--disable-background-networking")
        options.add_argument("--disable-default-apps")
        options.add_argument("--disable-sync")
        options.add_argument("--disable-translate")
        options.add_argument("--no-first-run")
        options.add_argument("--mute-audio")
        options.add_argument("--metrics-recording-only")
        options.add_argument("--renderer-process-limit=1")
        options.add_argument("--js-flags=--max-old-space-size=128")
        options.add_argument("--blink-settings=imagesEnabled=false")
        options.page_load_strategy = "eager"

        # Prefer system chromedriver if installed (e.g., Docker / Linux VPS), else webdriver-manager
        for driver_path in ("/usr/bin/chromedriver", "/usr/local/bin/chromedriver"):
            if Path(driver_path).exists():
                return webdriver.Chrome(service=Service(driver_path), options=options)

        try:
            from webdriver_manager.chrome import ChromeDriverManager

            service = Service(ChromeDriverManager().install())
            return webdriver.Chrome(service=service, options=options)
        except Exception:
            return webdriver.Chrome(options=options)

    def _fill_otp_inputs(self, driver: Any, otp_code: str) -> None:
        """Populate either split 6-box OTP inputs or a single OTP input element."""
        from selenium.webdriver.common.by import By

        split_selectors = (
            "input[maxlength='1']",
            "input.otp-input",
            "input[data-testid*='otp']",
        )
        for selector in split_selectors:
            boxes = [el for el in driver.find_elements(By.CSS_SELECTOR, selector) if el.is_displayed()]
            if len(boxes) >= 6:
                for idx, digit in enumerate(otp_code[:6]):
                    boxes[idx].clear()
                    boxes[idx].send_keys(digit)
                return

        single_selectors = (
            "input[name*='otp' i]",
            "input[id*='otp' i]",
            "input[placeholder*='otp' i]",
            "input[placeholder*='totp' i]",
            "input[type='tel']",
            "input[type='number']",
            "input[type='text']",
        )
        for selector in single_selectors:
            elements = [el for el in driver.find_elements(By.CSS_SELECTOR, selector) if el.is_displayed()]
            if elements:
                elements[0].clear()
                elements[0].send_keys(otp_code)
                return

        raise RuntimeError("Could not locate TOTP input element on Shoonya OAuth page")

    def _fetch_code_via_selenium(self) -> str:
        """Use headless Chromium Selenium to authenticate and capture the OAuth redirect code."""
        from selenium.webdriver.common.by import By
        from selenium.webdriver.common.keys import Keys
        from selenium.webdriver.support import expected_conditions as EC
        from selenium.webdriver.support.ui import WebDriverWait

        oauth_url = self.api.getOAuthURL()
        with _BROWSER_AUTH_LOCK:
            callback_server = _OAuthCallbackServer(self.settings.shoonya_redirect_uri)
            callback_server.start()
            driver = None

            try:
                driver = self._create_webdriver()
                wait = WebDriverWait(driver, 20)
                driver.get(oauth_url)

                # Step 1: User ID & Password
                user_input = wait.until(
                    EC.visibility_of_element_located(
                        (By.CSS_SELECTOR, "input[name*='user' i], input[id*='user' i], input[type='text']")
                    )
                )
                pwd_input = wait.until(
                    EC.visibility_of_element_located((By.CSS_SELECTOR, "input[type='password']"))
                )
                user_input.clear()
                user_input.send_keys(self.settings.shoonya_user_id)
                pwd_input.clear()
                pwd_input.send_keys(self.settings.shoonya_password)

                # Shoonya OAuth page places #lgnotp on the same card; handle both single-step & 2-step forms
                inline_otp = [
                    el
                    for el in driver.find_elements(By.CSS_SELECTOR, "input#lgnotp, input[autocomplete='one-time-code']")
                    if el.is_displayed()
                ]
                if inline_otp:
                    otp_code = self.generate_totp()
                    inline_otp[0].clear()
                    inline_otp[0].send_keys(otp_code)

                submit_buttons = driver.find_elements(By.CSS_SELECTOR, "button[type='submit'], button.lgnBtnClss, input[type='submit']")
                if submit_buttons:
                    submit_buttons[0].click()
                else:
                    pwd_input.send_keys(Keys.RETURN)

                if not inline_otp:
                    wait.until(
                        EC.presence_of_element_located(
                            (
                                By.CSS_SELECTOR,
                                "input#lgnotp, input[maxlength='1'], input[name*='otp' i], input[id*='otp' i], input[type='tel']",
                            )
                        )
                    )
                    otp_code = self.generate_totp()
                    self._fill_otp_inputs(driver, otp_code)

                    otp_buttons = driver.find_elements(By.CSS_SELECTOR, "button[type='submit'], button.lgnBtnClss, input[type='submit']")
                    if otp_buttons:
                        otp_buttons[0].click()

                # Step 3: Capture redirect code
                redirect_prefix = self.settings.shoonya_redirect_uri.split("?")[0]
                deadline = time.monotonic() + 25.0
                auth_code: Optional[str] = None
                while time.monotonic() < deadline:
                    if callback_server.captured_code:
                        auth_code = callback_server.captured_code
                        break
                    current_url = driver.current_url or ""
                    if current_url.startswith(redirect_prefix):
                        auth_code = parse_oauth_code_from_url(current_url)
                        if auth_code:
                            break
                    self._sleep(0.25)

                if not auth_code:
                    raise RuntimeError("Timed out waiting for Shoonya OAuth redirect code")
                return auth_code
            finally:
                callback_server.stop()
                _quit_driver_safely(driver)

    def login_via_selenium(self) -> str:
        """Run one OAuth 2.0 + TOTP login flow (fast API handshake with Selenium fallback) and return access_token."""
        if not all([
            self.settings.shoonya_user_id,
            self.settings.shoonya_password,
            self.settings.shoonya_totp_secret,
            self.settings.shoonya_secret_key,
        ]):
            raise ValueError("Missing Shoonya OAuth/TOTP credentials in configuration")

        auth_code: Optional[str] = None
        if hasattr(self.api, "fetch_oauth_code_direct"):
            try:
                otp_code = self.generate_totp()
                auth_code = self.api.fetch_oauth_code_direct(
                    self.settings.shoonya_user_id,
                    self.settings.shoonya_password,
                    otp_code,
                    client_id=self.settings.shoonya_api_key,
                )
                logger.info("Obtained Shoonya OAuth authorization code via direct handshake")
            except Exception as exc:
                logger.warning("Direct OAuth code handshake failed (%s); falling back to Selenium", exc)

        if not auth_code:
            auth_code = self._fetch_code_via_selenium()

        token_resp = self.api.getAccessToken(auth_code)
        if not isinstance(token_resp, dict):
            raise RuntimeError(f"Invalid access token response: {token_resp}")

        if token_resp.get("stat") == "Not_Ok":
            emsg = str(token_resp.get("emsg") or "")
            if "INVALID_IP" in emsg:
                # If QuickAuth already returned a valid susertoken, activate it via jKey (without OAuth Bearer)
                quick_token = str(getattr(self.api, "susertoken", "") or "").strip()
                if quick_token:
                    logger.warning(
                        "GenAcsTok reported INVALID_IP; activating QuickAuth jKey session (without Bearer)..."
                    )
                    try:
                        self.api.injectOAuthHeader(
                            quick_token,
                            self.settings.shoonya_user_id,
                            self.settings.shoonya_account_id,
                            susertoken=quick_token,
                            use_bearer=False,
                        )
                        try:
                            limits = self.api.get_limits(_retry=False)
                        except TypeError:
                            limits = self.api.get_limits()
                        if isinstance(limits, dict) and limits.get("stat") == "Ok":
                            self.save_token(quick_token, use_bearer=False)
                            self.last_login_status = "AUTHENTICATED (DYNAMIC_IP_FALLBACK)"
                            return quick_token
                    except Exception as q_exc:
                        logger.warning("QuickAuth jKey fallback validation failed: %s", q_exc)
                raise RuntimeError(
                    "Shoonya GenAcsTok rejected request: INVALID_IP — this server IP is not mapped to "
                    f"{self.settings.shoonya_user_id} in Shoonya Profile -> API Key"
                )
            raise RuntimeError(f"GenAcsTok error: {token_resp}")

        access_token = str(token_resp.get("access_token") or token_resp.get("susertoken") or "").strip()
        if not access_token:
            raise RuntimeError(f"Invalid access token response: {token_resp}")

        raw_q = getattr(self.api, "_quick_susertoken", "")
        quick_ws_tok = raw_q.strip() if isinstance(raw_q, str) else ""
        gen_susertoken = str(token_resp.get("susertoken") or quick_ws_tok or access_token).strip()
        supports_ws_arg = False
        try:
            supports_ws_arg = "ws_susertoken" in inspect.signature(self.api.injectOAuthHeader).parameters
        except (TypeError, ValueError):
            supports_ws_arg = False
        try:
            kwargs_login: Dict[str, Any] = {"susertoken": gen_susertoken, "use_bearer": True}
            if supports_ws_arg:
                kwargs_login["ws_susertoken"] = quick_ws_tok or gen_susertoken
            self.api.injectOAuthHeader(
                access_token,
                self.settings.shoonya_user_id,
                self.settings.shoonya_account_id,
                **kwargs_login,
            )
        except TypeError:
            self.api.injectOAuthHeader(
                access_token,
                self.settings.shoonya_user_id,
                self.settings.shoonya_account_id,
            )

        try:
            limits = self.api.get_limits(_retry=False)
        except TypeError:
            limits = self.api.get_limits()
        if not isinstance(limits, dict) or limits.get("stat") != "Ok":
            raise RuntimeError(f"get_limits validation failed after OAuth login: {limits}")

        actual_use_bearer = getattr(self.api, "_use_bearer", True)
        if not isinstance(actual_use_bearer, bool):
            actual_use_bearer = True
        self.save_token(access_token, use_bearer=actual_use_bearer)
        return access_token

    def authenticate_once(self) -> Tuple[bool, str]:
        """Run one immediate OAuth login attempt for interactive UI account connection (serialized)."""
        with _AUTH_FLOW_LOCK:
            try:
                self.login_via_selenium()
                self.last_login_status = "AUTHENTICATED"
                logger.info("Shoonya OAuth Login Successful (%s)", self.settings.shoonya_user_id)
                if self.notifier:
                    self.notifier.send_async(
                        f"Shoonya OAuth Login Successful ({self.settings.shoonya_user_id})"
                    )
                return True, f"Authenticated Shoonya account {self.settings.shoonya_user_id}."
            except Exception as exc:
                self.last_login_status = f"LOGIN_FAILED: {exc}"
                logger.error("Interactive OAuth login failed (%s): %s", self.settings.shoonya_user_id, exc)
                return False, str(exc)

    def ensure_authenticated(
        self,
        force_refresh: bool = False,
        notify_on_success: bool = True,
        max_attempts: int = 3,
        notify_on_failure: bool = True,
    ) -> Optional[str]:
        """Ensure a valid OAuth session exists, using cache or single-flight Selenium retry."""
        if not force_refresh:
            cached = self.load_cached_token()
            if cached:
                return cached

        if self.settings.mode == "PAPER" and not self.settings.shoonya_user_id:
            self.last_login_status = "PAPER_SANDBOX (NO BROKER CREDS)"
            logger.info("PAPER mode without Shoonya credentials; skipping browser OAuth login")
            return None

        attempts = max(1, min(3, int(max_attempts)))
        entered_m = time.monotonic()
        with _AUTH_FLOW_LOCK:
            # Double-check whether another thread completed a fresh login while we waited on _AUTH_FLOW_LOCK.
            if self._last_login_monotonic >= entered_m and self.settings.shoonya_access_token:
                logger.info("Reusing fresh Shoonya OAuth token obtained by concurrent login")
                return self.settings.shoonya_access_token
            if not force_refresh:
                cached = self.load_cached_token()
                if cached:
                    logger.info("Reusing fresh Shoonya OAuth token obtained by concurrent login")
                    return cached

            last_error_text = ""
            for attempt in range(1, attempts + 1):
                try:
                    logger.info("Starting Shoonya OAuth 2.0 login attempt %d/%d", attempt, attempts)
                    token = self.login_via_selenium()
                    self._last_login_monotonic = time.monotonic()
                    logger.info("Shoonya OAuth Login Successful")
                    if self.notifier and notify_on_success:
                        self.notifier.send_async("Shoonya OAuth Login Successful")
                    return token
                except Exception as exc:
                    err_txt = str(exc).strip()
                    last_error_text = f"{type(exc).__name__}: {err_txt}" if err_txt else type(exc).__name__
                    logger.error("OAuth login attempt %d/%d failed: %s", attempt, attempts, last_error_text)
                    if "INVALID_IP" in err_txt:
                        break
                    if attempt < attempts:
                        backoff = self.RETRY_BACKOFFS_SEC[attempt - 1]
                        logger.info("Retrying OAuth login in %ds...", backoff)
                        self._sleep(backoff)

            self.last_login_status = f"LOGIN_FAILED: {last_error_text}"
            if notify_on_failure:
                alert_msg = f"CRITICAL: Morning Login Failed after {attempts} attempts: {last_error_text}"
                logger.critical(alert_msg)
                if self.notifier:
                    self.notifier.send_async(alert_msg)
            else:
                logger.warning(
                    "Intraday OAuth re-auth failed after %d attempt(s): %s",
                    attempts,
                    last_error_text,
                )
            return None

    def sync_backup_ip_in_shoonya(self, new_ip: str) -> Tuple[bool, str]:
        """Automatically update Shoonya Backup IP via headless Selenium + TOTP and refresh session."""
        ip_clean = (new_ip or "").strip()
        if not ip_clean or ip_clean in ("unknown", "detecting..."):
            return False, "Outbound public IP not detected yet."

        now_str = datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")
        self.last_ip_sync_time = now_str

        if not all([
            self.settings.shoonya_user_id,
            self.settings.shoonya_password,
            self.settings.shoonya_totp_secret,
        ]):
            self.last_synced_backup_ip = ip_clean
            self.last_ip_sync_status = f"DETECTED ({ip_clean}) — AWAITING BROKER CREDS"
            return False, f"Detected IP {ip_clean}; connect Shoonya credentials first to auto-sync Backup IP."

        portal_updated = False
        portal_detail = ""
        driver = None
        with _BROWSER_AUTH_LOCK:
            try:
                from selenium.webdriver.common.by import By
                from selenium.webdriver.common.keys import Keys
                from selenium.webdriver.support import expected_conditions as EC
                from selenium.webdriver.support.ui import WebDriverWait

                driver = self._create_webdriver()
                wait = WebDriverWait(driver, 18)
                driver.get("https://trade.shoonya.com/")

                user_input = wait.until(
                    EC.visibility_of_element_located(
                        (By.CSS_SELECTOR, "input[name*='user' i], input[id*='user' i], input[type='text']")
                    )
                )
                pwd_input = wait.until(
                    EC.visibility_of_element_located((By.CSS_SELECTOR, "input[type='password']"))
                )
                user_input.clear()
                user_input.send_keys(self.settings.shoonya_user_id)
                pwd_input.clear()
                pwd_input.send_keys(self.settings.shoonya_password)

                inline_otp = [
                    el
                    for el in driver.find_elements(By.CSS_SELECTOR, "input#lgnotp, input[autocomplete='one-time-code']")
                    if el.is_displayed()
                ]
                if inline_otp:
                    inline_otp[0].clear()
                    inline_otp[0].send_keys(self.generate_totp())

                submit_btns = driver.find_elements(
                    By.CSS_SELECTOR, "button[type='submit'], button.lgnBtnClss, input[type='submit']"
                )
                if submit_btns:
                    submit_btns[0].click()
                else:
                    pwd_input.send_keys(Keys.RETURN)

                if not inline_otp:
                    try:
                        wait.until(
                            EC.presence_of_element_located(
                                (
                                    By.CSS_SELECTOR,
                                    "input#lgnotp, input[maxlength='1'], input[name*='otp' i], input[id*='otp' i]",
                                )
                            )
                        )
                        self._fill_otp_inputs(driver, self.generate_totp())
                        otp_btns = driver.find_elements(
                            By.CSS_SELECTOR, "button[type='submit'], button.lgnBtnClss, input[type='submit']"
                        )
                        if otp_btns:
                            otp_btns[0].click()
                    except Exception:
                        pass

                self._sleep(2.5)
                # Locate API Key / Backup IP input if visible in Profile -> API Key
                backup_selectors = (
                    "input[name*='backup' i]",
                    "input[id*='backup' i]",
                    "input[placeholder*='backup' i]",
                    "input[name*='secondary' i]",
                    "input[id*='secondary' i]",
                    "input[name*='ip2' i]",
                    "input[id*='ip2' i]",
                )
                for sel in backup_selectors:
                    fields = [el for el in driver.find_elements(By.CSS_SELECTOR, sel) if el.is_displayed()]
                    if fields:
                        fields[0].clear()
                        fields[0].send_keys(ip_clean)
                        save_btns = [
                            b
                            for b in driver.find_elements(By.CSS_SELECTOR, "button, input[type='submit']")
                            if b.is_displayed()
                            and any(k in (b.text or "").lower() for k in ("save", "update", "submit", "apply"))
                        ]
                        if save_btns:
                            save_btns[0].click()
                        portal_updated = True
                        portal_detail = "Updated Backup IP in Shoonya web portal"
                        break
            except Exception as exc:
                portal_detail = f"Portal headless sync note: {exc}"
                logger.debug("Shoonya portal Backup IP automation note: %s", exc)
            finally:
                _quit_driver_safely(driver)

        # Re-authenticate session on the new IP (using QuickAuth + GenAcsTok / susertoken fallback)
        session_ok = False
        try:
            tok = self.login_via_selenium()
            session_ok = bool(tok)
        except Exception as exc:
            logger.warning("Re-auth during Backup IP sync reported: %s", exc)

        self.last_synced_backup_ip = ip_clean
        if portal_updated and session_ok:
            self.last_ip_sync_status = f"SYNCED ({ip_clean})"
            msg = f"Backup IP {ip_clean} updated in Shoonya & session active."
        elif session_ok:
            self.last_ip_sync_status = f"ACTIVE ON IP {ip_clean}"
            msg = f"Shoonya session active on outbound IP {ip_clean} (QuickAuth/Backup IP verified)."
        else:
            self.last_ip_sync_status = f"PENDING PORTAL CONFIRM ({ip_clean})"
            msg = f"Detected new outbound IP {ip_clean}. ({portal_detail or 'Verify Backup IP in Shoonya API Key settings'})"

        if self.notifier:
            self.notifier.send_async(f"<b>Shoonya Backup IP Sync</b>\nIP: <code>{ip_clean}</code>\nStatus: {msg}")
        return (portal_updated or session_ok), msg
