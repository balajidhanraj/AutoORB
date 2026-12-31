"""Option chain lookup, strike rounding, Black-76 delta estimation, and Tuesday expiry resolver."""

from __future__ import annotations

import calendar
import csv
import io
import math
import re
import time
import zipfile
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Set, Tuple

import requests

from broker.shoonya_client import CompatibleNorenApi, ShoonyaClient, is_sane_option_ltp
from config.settings import BACKTEST_INDEX_SPECS, INDEX_SPECS, IST, IndexSpec
from utils.logger import get_logger

logger = get_logger("broker.instrument_mapper")

NFO_MASTER_ZIP_URL = "https://api.shoonya.com/NFO_symbols.txt.zip"
BFO_MASTER_ZIP_URL = "https://api.shoonya.com/BFO_symbols.txt.zip"

_EXCHANGE_MASTER_URLS: Dict[str, str] = {
    "NFO": NFO_MASTER_ZIP_URL,
    "BFO": BFO_MASTER_ZIP_URL,
}
_MASTER_SYMBOL_TO_INDEX: Dict[Tuple[str, str], str] = {
    ("NFO", "NIFTY"): "NIFTY",
    ("NFO", "BANKNIFTY"): "BANKNIFTY",
    ("BFO", "BSXOPT"): "SENSEX",
}


@dataclass(frozen=True)
class InstrumentContract:
    """Cached NFO option contract metadata."""

    index_name: str
    tradingsymbol: str
    token: str
    exchange: str
    lot_size: int
    strike: int
    option_type: str  # "CE" or "PE"
    expiry: date


def round_to_strike(spot_price: float, step: int) -> int:
    """Round an index spot price to the nearest valid option strike step."""
    if step <= 0:
        raise ValueError("Strike step must be positive")
    return int(round(spot_price / step) * step)


def compute_itm_strike(
    spot_price: float,
    strike_step: int,
    option_type: str,
    itm_offset_pts: int = 0,
) -> int:
    """Compute ATM or ITM option strike shifted by itm_offset_pts toward intrinsic value."""
    atm = round_to_strike(spot_price, strike_step)
    raw_off = int(itm_offset_pts or 0)
    if raw_off <= 0:
        return atm
    shift = int(round(float(raw_off) / strike_step)) * strike_step
    if str(option_type or "").strip().upper() == "CE":
        return max(strike_step, atm - shift)
    return atm + shift


def _adjust_for_holiday(target_date: date, min_date: date, holidays: Set[date]) -> date:
    """Shift Tuesday expiry backwards if it lands on an exchange holiday."""
    current = target_date
    while current in holidays and current > min_date:
        current -= timedelta(days=1)
    return current


def get_target_expiry(
    index_name: str,
    ref_date: Optional[date] = None,
    holidays: Optional[Set[date]] = None,
    roll_0dte_to_next: bool = False,
) -> date:
    """Resolve current weekly Tuesday (NIFTY), weekly Thursday (SENSEX), or monthly last-Tuesday (BANKNIFTY) expiry."""
    spec = BACKTEST_INDEX_SPECS[index_name]
    today = ref_date or datetime.now(IST).date()
    holiday_set = holidays or set()

    candidate: Optional[date] = None
    if spec.expiry_type == "WEEKLY_TUESDAY":
        days_ahead = (1 - today.weekday()) % 7  # Tuesday == 1
        candidate = today + timedelta(days=days_ahead)
        candidate = _adjust_for_holiday(candidate, today, holiday_set)
        if candidate < today:
            candidate = today + timedelta(days=((1 - today.weekday()) % 7 or 7))
    elif spec.expiry_type == "WEEKLY_THURSDAY":
        days_ahead = (3 - today.weekday()) % 7  # Thursday == 3
        candidate = today + timedelta(days=days_ahead)
        candidate = _adjust_for_holiday(candidate, today, holiday_set)
        if candidate < today:
            candidate = today + timedelta(days=((3 - today.weekday()) % 7 or 7))
    elif spec.expiry_type == "MCX_EXPIRY":
        # MCX Commodity options nearest active expiry date (typically Tuesday)
        days_ahead = (1 - today.weekday()) % 7
        candidate = today + timedelta(days=days_ahead)
        if candidate < today:
            candidate = today + timedelta(days=1)
    else:
        # MONTHLY_LAST_TUESDAY
        year, month = today.year, today.month
        for _ in range(2):
            last_day = calendar.monthrange(year, month)[1]
            last_dt = date(year, month, last_day)
            offset = (last_dt.weekday() - 1) % 7
            last_tuesday = last_dt - timedelta(days=offset)
            last_tuesday = _adjust_for_holiday(last_tuesday, today, holiday_set)
            if last_tuesday >= today:
                candidate = last_tuesday
                break
            if month == 12:
                year += 1
                month = 1
            else:
                month += 1
        if candidate is None:
            candidate = today

    if roll_0dte_to_next and candidate <= today:
        return get_target_expiry(
            index_name,
            ref_date=today + timedelta(days=1),
            holidays=holiday_set,
            roll_0dte_to_next=False,
        )
    return candidate


def is_0dte_expiry_day(
    index_name: str,
    ref_date: Optional[date] = None,
    holidays: Optional[Set[date]] = None,
) -> bool:
    """Return True if ref_date is the same-day (0-DTE) expiry for index_name."""
    today = ref_date or datetime.now(IST).date()
    same_exp = get_target_expiry(
        index_name,
        ref_date=today,
        holidays=holidays,
        roll_0dte_to_next=False,
    )
    return same_exp == today


def _norm_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def estimate_option_delta(
    spot_price: float,
    strike: float,
    option_type: str,
    vix: float = 15.0,
    days_to_expiry: float = 3.0,
) -> float:
    """Estimate absolute option delta (0.0 to 1.0) using Black-76 with India VIX as IV proxy."""
    if spot_price <= 0 or strike <= 0:
        return 0.5
    sigma = max(0.08, vix / 100.0)
    t_years = max(1.0 / 365.0, days_to_expiry / 365.0)
    vol_sqrt_t = sigma * math.sqrt(t_years)
    d1 = (math.log(spot_price / strike) + 0.5 * (sigma**2) * t_years) / vol_sqrt_t
    call_delta = _norm_cdf(d1)
    if option_type.upper() == "CE":
        return call_delta
    return abs(call_delta - 1.0)


def estimate_option_price(
    spot_price: float,
    strike: float,
    option_type: str,
    vix: float = 15.0,
    days_to_expiry: float = 3.0,
) -> float:
    """Estimate fair option premium using Black-76 with India VIX as IV proxy."""
    if spot_price <= 0 or strike <= 0:
        return 0.05
    sigma = max(0.08, float(vix) / 100.0)
    t_years = max(0.25 / 365.0, float(days_to_expiry) / 365.0)
    vol_sqrt_t = sigma * math.sqrt(t_years)
    d1 = (math.log(spot_price / strike) + 0.5 * (sigma**2) * t_years) / vol_sqrt_t
    d2 = d1 - vol_sqrt_t
    if option_type.upper() == "CE":
        price = spot_price * _norm_cdf(d1) - strike * _norm_cdf(d2)
    else:
        price = strike * _norm_cdf(-d2) - spot_price * _norm_cdf(-d1)
    return max(0.05, float(price))


def format_shoonya_option_symbol(
    index_name: str,
    expiry: date,
    option_type: str,
    strike: int,
) -> str:
    """Build standard Shoonya NFO option tradingsymbol (e.g. NIFTY17NOV26C24500)."""
    opt_char = "C" if option_type.upper() == "CE" else "P"
    exp_str = expiry.strftime("%d%b%y").upper()
    return f"{index_name}{exp_str}{opt_char}{strike}"


class InstrumentMapper:
    """Caches active NFO OPTIDX contracts and resolves premium-targeted or ATM contracts."""

    def __init__(self, client: ShoonyaClient, settings: Optional[Any] = None) -> None:
        self.client = client
        self.settings = settings or getattr(client, "settings", None)
        self._contracts: Dict[Tuple[str, date, str, int], InstrumentContract] = {}
        self._resolved_expiries: Dict[str, date] = {}
        self._available_expiries: Dict[str, List[date]] = {}
        self._quote_cache: Dict[str, Tuple[float, float]] = {}
        self._premium_selection_cache: Dict[
            Tuple[str, str, float], Tuple[InstrumentContract, float, float, float]
        ] = {}

    def clear_premium_cache(self) -> None:
        """Invalidate cached premium-based strike selections after config updates."""
        self._premium_selection_cache.clear()

    def _can_query_live_quotes(self) -> bool:
        """Return True if client has an active broker session or a mocked get_quotes method."""
        if "get_quotes" in getattr(self.client, "__dict__", {}) or (
            type(self.client).get_quotes is not ShoonyaClient.get_quotes
        ):
            return True
        api = getattr(self.client, "api", None)
        if api is None:
            return False
        if "get_quotes" in getattr(api, "__dict__", {}) or type(api) is not CompatibleNorenApi:
            return hasattr(api, "get_quotes")
        return bool(
            getattr(api, "susertoken", "")
            or getattr(api, "access_token", "")
            or getattr(api, "_quick_susertoken", "")
        )

    def get_cached_option_ltp(
        self,
        contract: InstrumentContract,
        spot_price: Optional[float],
        max_age_sec: float = 120.0,
    ) -> Optional[float]:
        """Return a sane cached option LTP from quote cache or WebSocket cache (zero REST calls)."""
        token_key = f"{contract.exchange}|{contract.token}"
        now_m = time.monotonic()
        q_entry = self._quote_cache.get(token_key)
        if q_entry is not None:
            q_lp, q_ts = q_entry
            if (now_m - q_ts) <= max_age_sec and is_sane_option_ltp(
                q_lp, contract.strike, contract.option_type, spot_price=spot_price
            ):
                return float(q_lp)
        ws_lp = self.client.get_ltp(token_key)
        if ws_lp is not None and is_sane_option_ltp(
            ws_lp, contract.strike, contract.option_type, spot_price=spot_price
        ):
            return float(ws_lp)
        return None

    @property
    def cached_count(self) -> int:
        return len(self._contracts)

    def _should_roll_0dte(self) -> bool:
        """Return True if 0-DTE expiry-day orders should automatically roll to the next expiry."""
        return bool(getattr(self.settings, "roll_0dte_to_next_expiry", False))

    def _should_use_atm_on_0dte_roll(self) -> bool:
        """Return True if rolled 0-DTE orders should use ATM (offset=0) instead of ITM offset."""
        return bool(getattr(self.settings, "atm_on_0dte_roll", True))

    def is_rolled_0dte(self, index_name: str, ref_date: Optional[date] = None) -> bool:
        """Return True if ref_date is a 0-DTE expiry day being rolled to the next expiry."""
        if not self._should_roll_0dte():
            return False
        today = ref_date or datetime.now(IST).date()
        cur_today = datetime.now(IST).date()
        if ref_date is None or ref_date == cur_today:
            avail = self._available_expiries.get(index_name) or []
            if avail:
                return today in avail
        return is_0dte_expiry_day(index_name, ref_date=today)

    def get_effective_itm_offset(self, index_name: str, ref_date: Optional[date] = None) -> int:
        """Return configured ITM offset, or 0 (ATM) when a 0-DTE day rolls to next expiry."""
        base_off = (
            max(0, int(self.settings.get_itm_offset(index_name)))
            if self.settings is not None and hasattr(self.settings, "get_itm_offset")
            else 0
        )
        if base_off > 0 and self._should_use_atm_on_0dte_roll() and self.is_rolled_0dte(index_name, ref_date=ref_date):
            return 0
        return base_off

    def _resolve_expiry(self, index_name: str, ref_date: Optional[date] = None) -> date:
        today = datetime.now(IST).date()
        roll = self._should_roll_0dte()
        if ref_date is None or ref_date == today:
            avail = self._available_expiries.get(index_name) or []
            if avail:
                if roll:
                    nxt = [e for e in avail if e > today]
                    if nxt:
                        return nxt[0]
                else:
                    cur = [e for e in avail if e >= today]
                    if cur:
                        return cur[0]
            resolved = self._resolved_expiries.get(index_name)
            if resolved is not None and (not roll or resolved > today):
                return resolved
        elif index_name in self._resolved_expiries and not ref_date:
            resolved = self._resolved_expiries[index_name]
            if not roll or resolved > today:
                return resolved
        return get_target_expiry(index_name, ref_date=ref_date, roll_0dte_to_next=roll)

    def select_strike(
        self,
        index_name: str,
        spot_price: float,
        option_type: str,
        vix: float = 15.0,
        ref_date: Optional[date] = None,
        itm_offset: Optional[int] = None,
    ) -> int:
        """Pick configured ITM strike (when offset > 0) or ATM / 1-step ITM targeting 0.55-0.65 delta."""
        spec = INDEX_SPECS[index_name]
        step = spec.strike_step
        atm = round_to_strike(spot_price, step)
        opt = option_type.upper()

        if itm_offset is not None:
            eff_itm = max(0, int(itm_offset))
        else:
            if self._should_use_atm_on_0dte_roll() and self.is_rolled_0dte(index_name, ref_date=ref_date):
                return atm
            eff_itm = self.get_effective_itm_offset(index_name, ref_date=ref_date)
        if eff_itm > 0:
            return compute_itm_strike(spot_price, step, opt, eff_itm)

        if opt == "CE":
            candidates = [atm, atm - step]
            fallback_itm = atm - step
        else:
            candidates = [atm, atm + step]
            fallback_itm = atm + step

        expiry = self._resolve_expiry(index_name, ref_date=ref_date)
        today = ref_date or datetime.now(IST).date()
        dte = max(0.5, float((expiry - today).days) + 0.5)

        in_band: List[Tuple[float, int]] = []
        for strike in candidates:
            delta = estimate_option_delta(spot_price, float(strike), opt, vix=vix, days_to_expiry=dte)
            if spec.target_delta_min <= delta <= spec.target_delta_max:
                in_band.append((abs(delta - 0.60), strike))

        if in_band:
            in_band.sort(key=lambda item: item[0])
            return in_band[0][1]

        return fallback_itm

    def select_strike_by_theoretical_premium(
        self,
        index_name: str,
        spot_price: float,
        option_type: str,
        target_premium: float,
        vix: float = 15.0,
        ref_date: Optional[date] = None,
    ) -> int:
        """Select strike closest to target_premium using Black-76 theoretical option pricing."""
        spec = INDEX_SPECS[index_name]
        step = spec.strike_step
        atm = round_to_strike(spot_price, step)
        opt = option_type.upper()
        if target_premium <= 0:
            return self.select_strike(index_name, spot_price, opt, vix=vix, ref_date=ref_date)

        expiry = self._resolve_expiry(index_name, ref_date=ref_date)
        today = ref_date or datetime.now(IST).date()
        dte = max(0.5, float((expiry - today).days) + 0.5)
        max_steps = 30 if index_name == "NIFTY" else 40

        best_strike = atm
        best_score = (float("inf"), float("inf"))
        for offset in range(-max_steps, max_steps + 1):
            strike = atm + offset * step
            if strike <= 0:
                continue
            est_px = estimate_option_price(spot_price, float(strike), opt, vix=vix, days_to_expiry=dte)
            score = (abs(est_px - float(target_premium)), abs(strike - atm))
            if score < best_score:
                best_score = score
                best_strike = strike
        return best_strike

    def refresh_instrument_cache(
        self,
        ref_date: Optional[date] = None,
        use_master_zip: bool = True,
    ) -> int:
        """Download & cache active NFO/BFO OPTIDX contracts once before market open."""
        today = ref_date or datetime.now(IST).date()
        roll = self._should_roll_0dte()
        target_expiries = {
            name: get_target_expiry(name, ref_date=today, roll_0dte_to_next=roll)
            for name in INDEX_SPECS
        }
        loaded = 0

        if use_master_zip:
            loaded = self._load_from_master_zip(target_expiries, min_date=today)

        if loaded == 0:
            loaded = self._load_from_searchscrip(target_expiries)
        else:
            missing = {
                name: exp
                for name, exp in target_expiries.items()
                if not any(sym == name for (sym, _exp, _opt, _stk) in self._contracts)
            }
            if missing:
                loaded += self._load_from_searchscrip(missing)

        logger.info("Instrument cache refreshed: %d contracts cached", loaded)
        return loaded

    def _load_from_master_zip(
        self,
        target_expiries: Dict[str, date],
        min_date: Optional[date] = None,
    ) -> int:
        today = min_date or datetime.now(IST).date()
        parsed_rows: List[Tuple[str, str, date, str, int, int, str, str]] = []
        expiries_by_index: Dict[str, Set[date]] = {sym: set() for sym in target_expiries}

        exchanges_needed = []
        for idx_name in target_expiries:
            spec = INDEX_SPECS.get(idx_name)
            if spec and spec.opt_exchange in _EXCHANGE_MASTER_URLS and spec.opt_exchange not in exchanges_needed:
                exchanges_needed.append(spec.opt_exchange)

        for exch in exchanges_needed:
            url = _EXCHANGE_MASTER_URLS[exch]
            try:
                resp = requests.get(url, timeout=20)
                resp.raise_for_status()
                with zipfile.ZipFile(io.BytesIO(resp.content)) as zf:
                    txt_names = [n for n in zf.namelist() if n.endswith(".txt")]
                    if not txt_names:
                        continue
                    raw_text = zf.read(txt_names[0]).decode("utf-8", errors="ignore")
            except Exception as exc:
                logger.warning("%s master zip download failed, falling back to searchscrip: %s", exch, exc)
                continue

            reader = csv.DictReader(io.StringIO(raw_text))
            for row in reader:
                if (row.get("Instrument") or "").strip().upper() != "OPTIDX":
                    continue
                symbol = (row.get("Symbol") or "").strip().upper()
                idx_name = _MASTER_SYMBOL_TO_INDEX.get((exch, symbol))
                if not idx_name or idx_name not in target_expiries:
                    continue
                exp_raw = (row.get("Expiry") or "").strip().upper()
                try:
                    exp_date = self._parse_expiry_str(exp_raw)
                except ValueError:
                    continue
                if exp_date < today:
                    continue
                try:
                    strike = int(float(row["StrikePrice"]))
                    lot_size = int(float(row["LotSize"]))
                except (KeyError, ValueError):
                    continue
                opt_type = (row.get("OptionType") or "").strip().upper()
                tsym = (row.get("TradingSymbol") or "").strip()
                token = str(row.get("Token") or "").strip()
                if not tsym or not token or opt_type not in {"CE", "PE"}:
                    continue
                if idx_name == "SENSEX" and "SENSEX50" in tsym.upper():
                    continue
                expiries_by_index[idx_name].add(exp_date)
                parsed_rows.append((idx_name, exch, exp_date, opt_type, strike, lot_size, tsym, token))

        if not parsed_rows:
            return 0

        # Resolve active expiry per index from live master data and keep 2 nearest expiries cached
        # so 0-DTE -> Next Expiry rolling can switch seamlessly without re-downloading.
        roll = self._should_roll_0dte()
        active_expiries: Dict[str, date] = {}
        keep_expiries: Dict[str, Set[date]] = {}
        for idx_name, fallback_exp in target_expiries.items():
            candidates = sorted(expiries_by_index.get(idx_name, set()))
            self._available_expiries[idx_name] = candidates
            keep_expiries[idx_name] = set(candidates[:2]) if candidates else {fallback_exp}
            if not candidates:
                active_expiries[idx_name] = fallback_exp
            elif roll:
                nxt = [e for e in candidates if e > today]
                active_expiries[idx_name] = (
                    fallback_exp if (fallback_exp in nxt) else (nxt[0] if nxt else candidates[0])
                )
            elif fallback_exp in candidates:
                active_expiries[idx_name] = fallback_exp
            else:
                active_expiries[idx_name] = candidates[0]
            self._resolved_expiries[idx_name] = active_expiries[idx_name]

        loaded = 0
        for idx_name, exch, exp_date, opt_type, strike, lot_size, tsym, token in parsed_rows:
            if exp_date not in keep_expiries[idx_name]:
                continue
            self._contracts[(idx_name, exp_date, opt_type, strike)] = InstrumentContract(
                index_name=idx_name,
                tradingsymbol=tsym,
                token=token,
                exchange=exch,
                lot_size=lot_size,
                strike=strike,
                option_type=opt_type,
                expiry=exp_date,
            )
            loaded += 1
        return loaded

    @staticmethod
    def _is_excluded_contract_item(index_name: str, item: Dict[str, Any]) -> bool:
        """Exclude SENSEX50 / SX50OPT contracts when resolving main SENSEX (BSXOPT) options."""
        if index_name != "SENSEX":
            return False
        tsym = str(item.get("tsym") or "").strip().upper()
        symname = str(item.get("symname") or item.get("symbol") or "").strip().upper()
        return "SENSEX50" in tsym or symname == "SX50OPT"

    def _load_from_searchscrip(self, target_expiries: Dict[str, date]) -> int:
        loaded = 0
        today = datetime.now(IST).date()
        for index_name, target_exp in target_expiries.items():
            spec = INDEX_SPECS[index_name]
            try:
                resp = self.client.searchscrip(exchange=spec.opt_exchange, searchtext=index_name)
            except Exception as exc:
                logger.warning("searchscrip failed for %s: %s", index_name, exc)
                continue
            values = resp.get("values", []) if isinstance(resp, dict) else []
            for item in values:
                if item.get("instname") not in {"OPTIDX", "OPTFUT"}:
                    continue
                if self._is_excluded_contract_item(index_name, item):
                    continue
                tsym = (item.get("tsym") or "").strip()
                token = str(item.get("token") or "").strip()
                opt_type = (item.get("optt") or "").strip().upper()
                if not tsym or not token or opt_type not in {"CE", "PE"}:
                    continue
                try:
                    raw_stk = item.get("strike") or item.get("strprc")
                    if raw_stk is not None and str(raw_stk).strip() != "":
                        strike = int(float(raw_stk))
                    else:
                        m = re.search(r'[CP](\d+)$', tsym)
                        strike = int(m.group(1)) if m else 0
                    lot_size = int(float(item.get("ls") or spec.lot_size))
                    exp_date = self._parse_expiry_str(item.get("exd", ""))
                except ValueError:
                    continue
                if exp_date < today:
                    continue
                if index_name not in self._resolved_expiries:
                    self._resolved_expiries[index_name] = exp_date
                self._contracts[(index_name, exp_date, opt_type, strike)] = InstrumentContract(
                    index_name=index_name,
                    tradingsymbol=tsym,
                    token=token,
                    exchange=spec.opt_exchange,
                    lot_size=lot_size,
                    strike=strike,
                    option_type=opt_type,
                    expiry=exp_date,
                )
                loaded += 1
        return loaded

    @staticmethod
    def _parse_expiry_str(raw: str) -> date:
        cleaned = raw.strip().upper()
        for fmt in ("%d-%b-%Y", "%d-%b-%y", "%d%b%y", "%Y-%m-%d"):
            try:
                return datetime.strptime(cleaned, fmt).date()
            except ValueError:
                continue
        raise ValueError(f"Unsupported expiry format: {raw}")

    def resolve_contract_by_strike(
        self,
        index_name: str,
        strike: int,
        option_type: str,
        ref_date: Optional[date] = None,
        allow_searchscrip: bool = True,
    ) -> InstrumentContract:
        """Resolve an exact strike contract from cache, live searchscrip, or SIM fallback."""
        spec: IndexSpec = INDEX_SPECS[index_name]
        opt = option_type.upper()
        today = ref_date or datetime.now(IST).date()
        roll = self._should_roll_0dte()
        expiry = self._resolve_expiry(index_name, ref_date=ref_date)

        contract = self._contracts.get((index_name, expiry, opt, strike))
        if contract is not None:
            return contract

        # Secondary search across cached expiries (respecting 0-DTE roll rule when enabled)
        cached_matches = sorted(
            [
                (exp, c)
                for (sym, exp, opt_t, stk), c in self._contracts.items()
                if sym == index_name and opt_t == opt and stk == strike
            ],
            key=lambda item: item[0],
        )
        for exp, c in cached_matches:
            if roll and exp <= today:
                continue
            logger.info(
                "Matched contract %s across alternative expiry (%s -> %s)",
                c.tradingsymbol,
                expiry,
                exp,
            )
            return c

        # Live Shoonya SearchScrip fallback if missing from cache (only when session/mock is available)
        if allow_searchscrip and (
            self._can_query_live_quotes() or "searchscrip" in getattr(self.client, "__dict__", {})
        ):
            try:
                logger.info(
                    "Contract (%s, %s, %s, %s) not in cache; querying live searchscrip...",
                    index_name,
                    expiry,
                    opt,
                    strike,
                )
                resp = self.client.searchscrip(exchange=spec.opt_exchange, searchtext=f"{index_name} {strike}")
                values = resp.get("values", []) if isinstance(resp, dict) else []
                discovered: List[Tuple[date, InstrumentContract]] = []
                for item in values:
                    if item.get("instname") in {"OPTIDX", "OPTFUT"} and (item.get("optt") or "").strip().upper() == opt:
                        if self._is_excluded_contract_item(index_name, item):
                            continue
                        raw_stk = item.get("strike") or item.get("strprc")
                        tsym_str = str(item.get("tsym") or "").strip()
                        if raw_stk is not None and str(raw_stk).strip() != "":
                            stk_val = int(float(raw_stk))
                        else:
                            m = re.search(r"[CP](\d+)$", tsym_str)
                            stk_val = int(m.group(1)) if m else 0
                        if stk_val == strike:
                            exp_dt = self._parse_expiry_str(item.get("exd", ""))
                            live_contract = InstrumentContract(
                                index_name=index_name,
                                tradingsymbol=tsym_str,
                                token=str(item.get("token") or "").strip(),
                                exchange=spec.opt_exchange,
                                lot_size=int(float(item.get("ls") or spec.lot_size)),
                                strike=strike,
                                option_type=opt,
                                expiry=exp_dt,
                            )
                            self._contracts[(index_name, exp_dt, opt, strike)] = live_contract
                            discovered.append((exp_dt, live_contract))
                if discovered:
                    discovered.sort(key=lambda item: item[0])
                    picked = next((c for e, c in discovered if e == expiry), None)
                    if picked is None:
                        if roll:
                            picked = next((c for e, c in discovered if e > today), None)
                        else:
                            picked = next((c for e, c in discovered if e >= today), discovered[0][1])
                    if picked is not None:
                        logger.info(
                            "Discovered live contract via searchscrip: %s (token=%s)",
                            picked.tradingsymbol,
                            picked.token,
                        )
                        return picked
            except Exception as exc:
                logger.warning("Live searchscrip fallback error for %s: %s", index_name, exc)

        # Deterministic synthetic fallback for PAPER mode / offline tests
        tsym = format_shoonya_option_symbol(index_name, expiry, opt, strike)
        token = f"SIM_{index_name}_{opt}_{strike}"
        return InstrumentContract(
            index_name=index_name,
            tradingsymbol=tsym,
            token=token,
            exchange=spec.opt_exchange,
            lot_size=spec.lot_size,
            strike=strike,
            option_type=opt,
            expiry=expiry,
        )

    def _select_contract_by_live_premium(
        self,
        index_name: str,
        spot_price: float,
        option_type: str,
        target_premium: float,
        expiry: date,
        vix: float = 15.0,
        ref_date: Optional[date] = None,
        quote_ttl_sec: float = 5.0,
    ) -> Optional[Tuple[InstrumentContract, float]]:
        """Binary-search cached option chain using live Shoonya quotes to match target_premium."""
        spec: IndexSpec = INDEX_SPECS[index_name]
        opt = option_type.upper()

        all_chain = sorted(
            [
                c
                for (sym, exp, opt_t, _stk), c in self._contracts.items()
                if sym == index_name and opt_t == opt and exp == expiry
            ],
            key=lambda item: item.strike,
        )
        if not all_chain:
            cur_today = ref_date or datetime.now(IST).date()
            roll = self._should_roll_0dte()
            alt_exps = sorted(
                {
                    exp
                    for (sym, exp, opt_t, _stk) in self._contracts
                    if sym == index_name and opt_t == opt and (not roll or exp > cur_today)
                }
            )
            if alt_exps:
                pick_exp = alt_exps[0]
                all_chain = sorted(
                    [
                        c
                        for (sym, exp, opt_t, _stk), c in self._contracts.items()
                        if sym == index_name and opt_t == opt and exp == pick_exp
                    ],
                    key=lambda item: item.strike,
                )
        if not all_chain:
            return None

        atm = round_to_strike(spot_price, spec.strike_step)
        max_steps = 30 if index_name == "NIFTY" else 40
        windowed = [
            c
            for c in all_chain
            if (atm - max_steps * spec.strike_step) <= c.strike <= (atm + max_steps * spec.strike_step)
        ]
        chain = windowed if len(windowed) >= 3 else all_chain

        probed: Dict[int, Optional[float]] = {}
        rest_probes = 0
        max_probes = 10

        def probe(idx: int) -> Optional[float]:
            nonlocal rest_probes
            if idx < 0 or idx >= len(chain):
                return None
            if idx in probed:
                return probed[idx]
            c = chain[idx]
            token_key = f"{c.exchange}|{c.token}"
            now_m = time.monotonic()
            q_entry = self._quote_cache.get(token_key)
            if q_entry is not None and (now_m - q_entry[1]) <= quote_ttl_sec:
                cached_lp = float(q_entry[0])
                if is_sane_option_ltp(cached_lp, c.strike, c.option_type, spot_price=spot_price):
                    probed[idx] = cached_lp
                    return cached_lp

            if rest_probes >= max_probes:
                return None
            rest_probes += 1
            try:
                quote = self.client.get_quotes(c.exchange, c.token, expected_tsym=c.tradingsymbol)
            except Exception as exc:
                logger.debug("Live premium probe failed for %s: %s", c.tradingsymbol, exc)
                probed[idx] = None
                return None

            cand_lp: Optional[float] = None
            if isinstance(quote, dict):
                raw_lp = quote.get("lp") or quote.get("sp1") or quote.get("bp1") or quote.get("c")
                if raw_lp is not None:
                    try:
                        val = float(raw_lp)
                        if val > 0 and is_sane_option_ltp(val, c.strike, c.option_type, spot_price=spot_price):
                            cand_lp = val
                    except (TypeError, ValueError):
                        cand_lp = None
            if cand_lp is not None:
                self._quote_cache[token_key] = (cand_lp, time.monotonic())
                self.client.update_ltp(token_key, cand_lp)
            probed[idx] = cand_lp
            return cand_lp

        theo_strike = self.select_strike_by_theoretical_premium(
            index_name, spot_price, opt, target_premium=target_premium, vix=vix, ref_date=ref_date
        )
        start_idx = min(range(len(chain)), key=lambda i: abs(chain[i].strike - theo_strike))
        start_lp = probe(start_idx)
        if start_lp is None:
            atm_idx = min(range(len(chain)), key=lambda i: abs(chain[i].strike - atm))
            if atm_idx != start_idx:
                start_idx = atm_idx
                start_lp = probe(start_idx)
        if start_lp is None:
            return None

        best_idx = start_idx
        best_lp = start_lp
        best_diff = abs(start_lp - target_premium)

        def update_best(idx: int, lp_val: float) -> None:
            nonlocal best_idx, best_lp, best_diff
            diff = abs(lp_val - target_premium)
            if diff < best_diff or (
                abs(diff - best_diff) < 1e-6
                and abs(chain[idx].strike - atm) < abs(chain[best_idx].strike - atm)
            ):
                best_idx = idx
                best_lp = lp_val
                best_diff = diff

        def move_dir(lp_val: float) -> int:
            # CE premium decreases as strike increases; PE premium increases as strike increases
            if opt == "CE":
                return 1 if lp_val > target_premium else (-1 if lp_val < target_premium else 0)
            return 1 if lp_val < target_premium else (-1 if lp_val > target_premium else 0)

        d0 = move_dir(start_lp)
        near_tol = max(3.0, target_premium * 0.02)
        if d0 != 0 and best_diff <= near_tol:
            adj_idx = start_idx + d0
            adj_lp = probe(adj_idx)
            if adj_lp is not None:
                update_best(adj_idx, adj_lp)
            lo, hi = 1, 0
        elif d0 > 0:
            lo, hi = start_idx + 1, len(chain) - 1
        elif d0 < 0:
            lo, hi = 0, start_idx - 1
        else:
            lo, hi = 1, 0

        while lo <= hi and rest_probes < max_probes:
            mid = (lo + hi) // 2
            mid_lp = probe(mid)
            if mid_lp is None:
                # Try moving inward toward start_idx/best_idx if a single strike quote failed
                if mid < best_idx:
                    lo = mid + 1
                elif mid > best_idx:
                    hi = mid - 1
                else:
                    break
                continue
            update_best(mid, mid_lp)
            dm = move_dir(mid_lp)
            if dm > 0:
                lo = mid + 1
            elif dm < 0:
                hi = mid - 1
            else:
                break

        for nb_idx in (best_idx - 1, best_idx + 1):
            if 0 <= nb_idx < len(chain) and nb_idx not in probed and rest_probes < max_probes:
                nb_lp = probe(nb_idx)
                if nb_lp is not None:
                    update_best(nb_idx, nb_lp)

        best_contract = chain[best_idx]
        cache_key = (index_name, opt, round(float(target_premium), 1))
        self._premium_selection_cache[cache_key] = (
            best_contract,
            float(best_lp),
            float(spot_price),
            time.monotonic(),
        )
        logger.info(
            "Selected %s %s strike %d (%s) at live premium ₹%.2f (target ~₹%.0f, spot %.2f)",
            index_name,
            opt,
            best_contract.strike,
            best_contract.tradingsymbol,
            best_lp,
            target_premium,
            spot_price,
        )
        return best_contract, float(best_lp)

    def select_option_contract(
        self,
        index_name: str,
        spot_price: float,
        option_type: str,
        vix: float = 15.0,
        ref_date: Optional[date] = None,
        target_premium: Optional[float] = None,
        prefer_live_quotes: bool = False,
        force_refresh: bool = False,
    ) -> InstrumentContract:
        """Select the option contract matching target premium (or ATM/delta when target <= 0)."""
        spec: IndexSpec = INDEX_SPECS[index_name]
        opt = option_type.upper()
        expiry = self._resolve_expiry(index_name, ref_date=ref_date)

        if target_premium is not None:
            eff_target = max(0.0, float(target_premium))
        elif self.settings is not None and hasattr(self.settings, "get_target_premium"):
            eff_target = max(0.0, float(self.settings.get_target_premium(index_name)))
        else:
            eff_target = max(0.0, float(getattr(spec, "target_premium", 0.0)))

        if eff_target > 0:
            cache_key = (index_name, opt, round(eff_target, 1))
            cached = self._premium_selection_cache.get(cache_key)
            if cached is not None and not force_refresh:
                c_contract, _c_ltp, c_spot, c_ts = cached
                if (
                    (time.monotonic() - c_ts) <= 60.0
                    and abs(float(spot_price) - c_spot) <= spec.strike_step
                    and c_contract.expiry == expiry
                ):
                    return c_contract

            if prefer_live_quotes and self._can_query_live_quotes():
                live_res = self._select_contract_by_live_premium(
                    index_name=index_name,
                    spot_price=spot_price,
                    option_type=opt,
                    target_premium=eff_target,
                    expiry=expiry,
                    vix=vix,
                    ref_date=ref_date,
                    quote_ttl_sec=5.0 if force_refresh else 15.0,
                )
                if live_res is not None:
                    return live_res[0]

            strike = self.select_strike_by_theoretical_premium(
                index_name,
                spot_price,
                opt,
                target_premium=eff_target,
                vix=vix,
                ref_date=ref_date,
            )
            return self.resolve_contract_by_strike(
                index_name, strike, opt, ref_date=ref_date, allow_searchscrip=prefer_live_quotes
            )

        strike = self.select_strike(index_name, spot_price, opt, vix=vix, ref_date=ref_date)
        return self.resolve_contract_by_strike(
            index_name, strike, opt, ref_date=ref_date, allow_searchscrip=prefer_live_quotes
        )
