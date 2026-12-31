"""Application configuration, 2026 NSE contract rules, and risk thresholds."""

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import date, time
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pytz
from dotenv import load_dotenv
from pydantic import BaseModel, Field, field_validator

IST = pytz.timezone("Asia/Kolkata")

WEEKDAY_CODES: tuple[str, ...] = ("Mon", "Tue", "Wed", "Thu", "Fri")
_WEEKDAY_ALIASES: Dict[str, str] = {
    "0": "Mon",
    "MON": "Mon",
    "MONDAY": "Mon",
    "1": "Tue",
    "TUE": "Tue",
    "TUESDAY": "Tue",
    "2": "Wed",
    "WED": "Wed",
    "WEDNESDAY": "Wed",
    "3": "Thu",
    "THU": "Thu",
    "THURSDAY": "Thu",
    "4": "Fri",
    "FRI": "Fri",
    "FRIDAY": "Fri",
}
DEFAULT_INDEX_WEEKDAYS: Dict[str, tuple[str, ...]] = {
    "NIFTY": ("Mon", "Tue", "Wed", "Fri"),
    "BANKNIFTY": ("Tue", "Wed", "Fri"),
    "SENSEX": ("Tue", "Thu", "Fri"),
}
# Per-index weekday overrides of the 09:15 close +/- band % (percent units, e.g. 0.75 = 0.75%).
# Wednesday "Light" mode: NIFTY & BANKNIFTY only take bigger 0.75% breakouts on Wednesdays.
DEFAULT_INDEX_WEEKDAY_BAND_PCT: Dict[str, Dict[str, float]] = {
    "NIFTY": {"Wed": 0.75},
    "BANKNIFTY": {"Wed": 0.75},
    "SENSEX": {},
}
DEFAULT_PROFIT_LOCK_TIERS_STR: str = "4000:300,7500:3000,12000:6000"


def compute_combined_profit_lock(
    peak_mtm: float,
    start_mtm: float = 8000.0,
    step_mtm: float = 4000.0,
    ratio: float = 0.50,
) -> Tuple[float, Optional[float]]:
    """Return (tier_trigger_mtm, locked_floor_mtm) for stepped combined portfolio profit locking."""
    try:
        start = float(start_mtm or 0.0)
        step = float(step_mtm or 0.0)
        eff_ratio = float(ratio or 0.0)
        peak = float(peak_mtm or 0.0)
    except (TypeError, ValueError):
        return (0.0, None)
    if start <= 0.0 or eff_ratio <= 0.0 or peak < start:
        return (0.0, None)
    steps_above = int((peak - start + 1e-6) // step) if step > 0.0 else 0
    tier_trigger = round(start + steps_above * step, 2)
    locked_floor = round(tier_trigger * eff_ratio, 2)
    return (tier_trigger, locked_floor)


def parse_profit_lock_tiers(raw: Any) -> Tuple[Tuple[float, float], ...]:
    """Parse stepped 1-lot MTM profit-lock tiers (e.g. '4000:300,7500:3000,12000:6000')."""
    if raw is None or raw == "" or raw == []:
        return ()
    pairs: List[Tuple[float, float]] = []
    if isinstance(raw, str):
        for chunk in raw.split(","):
            part = chunk.strip()
            if not part:
                continue
            sep = ":" if ":" in part else ("=" if "=" in part else ("->" if "->" in part else ""))
            if not sep:
                continue
            lhs, rhs = part.split(sep, 1)
            try:
                trig = float(lhs.strip())
                lock = float(rhs.strip())
            except (TypeError, ValueError):
                continue
            if trig > 0.0 and lock < trig:
                pairs.append((round(trig, 2), round(lock, 2)))
    elif isinstance(raw, (list, tuple)):
        for item in raw:
            if not isinstance(item, (list, tuple)) or len(item) < 2:
                continue
            try:
                trig = float(item[0])
                lock = float(item[1])
            except (TypeError, ValueError):
                continue
            if trig > 0.0 and lock < trig:
                pairs.append((round(trig, 2), round(lock, 2)))
    if not pairs:
        return ()
    dedup: Dict[float, float] = {}
    for trig, lock in sorted(pairs, key=lambda x: x[0]):
        dedup[trig] = lock
    return tuple(sorted(dedup.items(), key=lambda x: x[0]))


def normalize_weekday_band_pct(raw: Any) -> Dict[str, Dict[str, float]]:
    """Normalize {index: {weekday: pct}} overrides; drops invalid entries (pct must be 0.05..5.0)."""
    out: Dict[str, Dict[str, float]] = {k: {} for k in DEFAULT_INDEX_WEEKDAY_BAND_PCT}
    if not isinstance(raw, dict):
        return out
    for raw_idx, raw_map in raw.items():
        idx = str(raw_idx).strip().upper()
        if idx not in out or not isinstance(raw_map, dict):
            continue
        for raw_wd, raw_pct in raw_map.items():
            wd = normalize_weekdays([raw_wd])
            if not wd:
                continue
            try:
                pct = float(raw_pct)
            except (TypeError, ValueError):
                continue
            if 0.05 <= pct <= 5.0:
                out[idx][wd[0]] = round(pct, 4)
    return out


def resolve_band_pct(settings: Any, index_name: str, weekday_code: str) -> float:
    """Return effective band % (percent units) for index on weekday, falling back to nifty_04011_pct."""
    base = float(getattr(settings, "nifty_04011_pct", 0.4011) or 0.4011)
    if not bool(getattr(settings, "use_weekday_schedule", False)):
        return base
    overrides = getattr(settings, "index_weekday_band_pct", None)
    if overrides is None:
        overrides = DEFAULT_INDEX_WEEKDAY_BAND_PCT
    idx_map = (overrides or {}).get(str(index_name).upper()) or {}
    try:
        val = float(idx_map.get(weekday_code, 0.0) or 0.0)
    except (TypeError, ValueError):
        val = 0.0
    return val if val > 0 else base


def normalize_weekdays(values: Any) -> List[str]:
    """Normalize weekday names or numbers into ordered short codes (Mon..Fri)."""
    if values is None:
        return []
    if isinstance(values, str):
        raw_items = [part.strip() for part in values.split(",") if part.strip()]
    elif isinstance(values, (list, tuple, set)):
        raw_items = list(values)
    else:
        raw_items = [values]
    picked = set()
    for item in raw_items:
        key = str(item).strip().upper()
        norm = _WEEKDAY_ALIASES.get(key)
        if not norm and len(key) >= 3:
            norm = _WEEKDAY_ALIASES.get(key[:3])
        if norm:
            picked.add(norm)
    return [d for d in WEEKDAY_CODES if d in picked]

# Official 2026 NSE Equity/Derivatives Trading Holidays
NSE_HOLIDAYS_2026 = frozenset(
    {
        date(2026, 1, 26),   # Republic Day
        date(2026, 3, 3),    # Holi
        date(2026, 3, 26),   # Shri Ram Navami
        date(2026, 3, 31),   # Shri Mahavir Jayanti
        date(2026, 4, 3),    # Good Friday
        date(2026, 4, 14),   # Dr. Baba Saheb Ambedkar Jayanti
        date(2026, 5, 1),    # Maharashtra Day
        date(2026, 5, 28),   # Bakri Id
        date(2026, 6, 26),   # Muharram
        date(2026, 9, 14),   # Ganesh Chaturthi
        date(2026, 10, 2),   # Mahatma Gandhi Jayanti
        date(2026, 10, 20),  # Dussehra
        date(2026, 11, 10),  # Diwali-Balipratipada
        date(2026, 11, 24),  # Prakash Gurpurb Sri Guru Nanak Dev
        date(2026, 12, 25),  # Christmas
    }
)


def is_nse_trading_day(d: date) -> bool:
    """Return True if date d is a weekday (Mon-Fri) and not an official NSE holiday."""
    return d.weekday() < 5 and d not in NSE_HOLIDAYS_2026


@dataclass(frozen=True)
class IndexSpec:
    """Static NSE 2026 contract & risk parameters for an underlying index."""

    name: str
    spot_exchange: str
    spot_token: str
    opt_exchange: str
    lot_size: int
    default_lots: int
    strike_step: int
    expiry_type: str  # "WEEKLY_TUESDAY" or "MONTHLY_LAST_TUESDAY"
    sl_pts: float
    sl_buffer_pts: float
    breakeven_trigger_pts: float
    target1_pts: float
    trail_step_pts: float
    target_delta_min: float = 0.55
    target_delta_max: float = 0.65
    target_premium: float = 0.0
    product_type: str = "M"

    @property
    def default_quantity(self) -> int:
        """Return total option quantity for the default lot count."""
        return self.lot_size * self.default_lots

    @property
    def partial_exit_quantity(self) -> int:
        """Return 50% quantity rounded to an integer number of lots."""
        half_lots = max(1, self.default_lots // 2)
        return self.lot_size * half_lots

    @property
    def spot_key(self) -> str:
        """Return Shoonya subscription key for the spot index."""
        return f"{self.spot_exchange}|{self.spot_token}"


INDEX_SPECS: Dict[str, IndexSpec] = {
    "NIFTY": IndexSpec(
        name="NIFTY",
        spot_exchange="NSE",
        spot_token="26000",
        opt_exchange="NFO",
        lot_size=65,
        default_lots=2,
        strike_step=50,
        expiry_type="WEEKLY_TUESDAY",
        sl_pts=25.0,
        sl_buffer_pts=3.0,
        breakeven_trigger_pts=20.0,
        target1_pts=40.0,
        trail_step_pts=15.0,
        target_premium=200.0,
        product_type="M",
    ),
    "BANKNIFTY": IndexSpec(
        name="BANKNIFTY",
        spot_exchange="NSE",
        spot_token="26009",
        opt_exchange="NFO",
        lot_size=30,
        default_lots=1,
        strike_step=100,
        expiry_type="MONTHLY_LAST_TUESDAY",
        sl_pts=45.0,
        sl_buffer_pts=5.0,
        breakeven_trigger_pts=45.0,
        target1_pts=80.0,
        trail_step_pts=30.0,
        target_premium=600.0,
        product_type="M",
    ),
    "SENSEX": IndexSpec(
        name="SENSEX",
        spot_exchange="BSE",
        spot_token="1",
        opt_exchange="BFO",
        lot_size=20,
        default_lots=2,
        strike_step=100,
        expiry_type="WEEKLY_THURSDAY",
        sl_pts=45.0,
        sl_buffer_pts=5.0,
        breakeven_trigger_pts=45.0,
        target1_pts=80.0,
        trail_step_pts=30.0,
        target_premium=0.0,
        product_type="M",
    ),
}

# Backward-compatible alias for backtest modules referencing BACKTEST_INDEX_SPECS
BACKTEST_INDEX_SPECS: Dict[str, IndexSpec] = INDEX_SPECS

INDIA_VIX_EXCHANGE = "NSE"
INDIA_VIX_TOKEN = "26017"
INDIA_VIX_KEY = f"{INDIA_VIX_EXCHANGE}|{INDIA_VIX_TOKEN}"


class AppSettings(BaseModel):
    """Runtime settings loaded from environment variables and .env."""

    mode: str = Field(default="LIVE")
    shoonya_host: str = Field(default="https://api.shoonya.com/NorenWClientAPI/")
    shoonya_ws_host: str = Field(default="wss://api.shoonya.com/NorenWSAPI/")
    shoonya_user_id: str = Field(default="")
    shoonya_account_id: str = Field(default="")
    shoonya_password: str = Field(default="")
    shoonya_totp_secret: str = Field(default="")
    shoonya_api_key: str = Field(default="")
    shoonya_secret_key: str = Field(default="")
    shoonya_redirect_uri: str = Field(default="http://127.0.0.1:8080/callback")
    shoonya_access_token: str = Field(default="")
    token_file_path: str = Field(default="data/daily_token.json")
    sebi_algo_id: str = Field(default="ORB_VWAP_RSI_2026")

    headless_browser: bool = Field(default=True)
    capital: float = Field(default=100000.0)
    max_daily_loss: float = Field(default=10000.0)
    max_trades_per_day: int = Field(default=4)
    enable_nifty_trading: bool = Field(default=True)
    enable_banknifty_trading: bool = Field(default=True)
    enable_sensex_trading: bool = Field(default=True)
    use_weekday_schedule: bool = Field(default=True)
    index_weekdays: Dict[str, List[str]] = Field(
        default_factory=lambda: {k: list(v) for k, v in DEFAULT_INDEX_WEEKDAYS.items()}
    )
    index_weekday_band_pct: Dict[str, Dict[str, float]] = Field(
        default_factory=lambda: {k: dict(v) for k, v in DEFAULT_INDEX_WEEKDAY_BAND_PCT.items()}
    )

    min_india_vix: float = Field(default=12.0)
    min_orb_range_pct: float = Field(default=0.20)
    max_orb_range_pct: float = Field(default=0.85)
    daily_bias_filter: bool = Field(default=True)
    use_ema_filter: bool = Field(default=True)
    min_candle_body_ratio: float = Field(default=0.40)
    use_supertrend_filter: bool = Field(default=True)
    supertrend_period: int = Field(default=10)
    supertrend_multiplier: float = Field(default=4.0)
    require_vwap_slope: bool = Field(default=False)
    min_vwap_slope_pct: float = Field(default=0.02)
    dynamic_sl_pct: float = Field(default=0.0)
    nifty_use_ema_body_filter: bool = Field(default=True)
    rsi_bull_threshold: float = Field(default=60.0)
    rsi_bear_threshold: float = Field(default=40.0)
    nifty_use_htf_swing_hybrid: bool = Field(default=True)
    nifty_htf_swing_len: int = Field(default=2)
    nifty_htf_break_buf_atr: float = Field(default=0.1)
    nifty_htf_stop_atr_mult: float = Field(default=0.5)
    nifty_htf_opt_sl_cap: float = Field(default=35.0)
    nifty_htf_entry_start_time: time = Field(default=time(10, 0, 0))
    nifty_htf_max_trades_per_day: int = Field(default=2)
    strategy_profile: str = Field(default="NIFTY_04011_ST")  # NIFTY_04011_ST | DUAL_ORB_HYBRID | GANN_BOX_5M
    nifty_04011_pct: float = Field(default=0.4011)
    nifty_04011_max_trades_per_day: int = Field(default=1)
    nifty_04011_be_after_time: time = Field(default=time(12, 0, 0))
    nifty_04011_be_trigger_mtm: float = Field(default=5000.0)
    nifty_04011_be_lock_mtm: float = Field(default=300.0)
    nifty_04011_profit_lock_tiers: str = Field(default=DEFAULT_PROFIT_LOCK_TIERS_STR)
    combined_profit_lock_enabled: bool = Field(default=False)
    combined_profit_lock_start_mtm: float = Field(default=8000.0)
    combined_profit_lock_step_mtm: float = Field(default=4000.0)
    combined_profit_lock_ratio: float = Field(default=0.50)
    gann_box_mode: str = Field(default="BREAKOUT")            # BREAKOUT | BOUNCE
    gann_confirm_candles: int = Field(default=1)
    gann_hold_candles: int = Field(default=2)
    gann_warmup_minutes: int = Field(default=15)
    gann_use_htf_view_protection: bool = Field(default=True)
    gann_stop_atr_mult: float = Field(default=0.5)
    banknifty_be_pyramiding: bool = Field(default=False)
    allow_concurrent_indices: bool = Field(default=True)
    nifty_target_premium: float = Field(default=0.0)
    banknifty_target_premium: float = Field(default=0.0)
    sensex_target_premium: float = Field(default=0.0)
    nifty_itm_offset: int = Field(default=200)
    banknifty_itm_offset: int = Field(default=300)
    sensex_itm_offset: int = Field(default=300)
    roll_0dte_to_next_expiry: bool = Field(default=True)
    atm_on_0dte_roll: bool = Field(default=True)
    tuesday_expiry_boost: bool = Field(default=False)
    max_weekly_losses: int = Field(default=0)
    entry_slippage_buffer: float = Field(default=2.5)
    paper_slippage_pts: float = Field(default=1.0)
    entry_modify_timeout_sec: float = Field(default=10.0)
    entry_cancel_timeout_sec: float = Field(default=20.0)
    ws_watchdog_timeout_sec: float = Field(default=15.0)
    reconcile_interval_sec: float = Field(default=10.0)
    mtm_check_interval_sec: float = Field(default=1.0)
    signal_check_interval_sec: float = Field(default=60.0)

    telegram_bot_token: str = Field(default="")
    telegram_chat_id: str = Field(default="")

    ui_host: str = Field(default="0.0.0.0")
    ui_port: int = Field(default=8000)
    ui_pin: str = Field(default="1234")

    data_dir: str = Field(default="data")
    log_dir: str = Field(default="logs")

    # Market session timings (IST) — 30-min ORB (09:15-09:45), Institutional Entry Window (10:00-13:15)
    orb_window_minutes: int = Field(default=30)
    orb_start_time: time = Field(default=time(9, 15, 0))
    auth_time: time = Field(default=time(8, 40, 0))
    instrument_cache_time: time = Field(default=time(8, 55, 0))
    ws_connect_time: time = Field(default=time(9, 14, 0))
    market_open_time: time = Field(default=time(9, 15, 0))
    orb_end_time: time = Field(default=time(9, 45, 0))
    entry_start_time: time = Field(default=time(9, 20, 0))
    entry_cutoff_time: time = Field(default=time(14, 0, 0))
    auto_squareoff_time: time = Field(default=time(15, 20, 0))
    market_close_time: time = Field(default=time(15, 30, 0))
    eod_report_time: time = Field(default=time(15, 35, 0))
    option_archive_time: time = Field(default=time(15, 32, 0))

    @field_validator("mode")
    @classmethod
    def validate_mode(cls, value: str) -> str:
        normalized = value.strip().upper()
        if normalized not in {"PAPER", "LIVE"}:
            raise ValueError("MODE must be either 'PAPER' or 'LIVE'")
        return normalized

    def get_target_premium(self, index_name: str) -> float:
        """Return configured target option buying premium for an index (0 = ATM/ITM mode)."""
        key = str(index_name or "").strip().upper()
        if key == "NIFTY":
            return max(0.0, float(self.nifty_target_premium))
        if key == "BANKNIFTY":
            return max(0.0, float(self.banknifty_target_premium))
        if key == "SENSEX":
            return max(0.0, float(self.sensex_target_premium))
        spec = INDEX_SPECS.get(key)
        return max(0.0, float(spec.target_premium)) if spec else 0.0

    def get_itm_offset(self, index_name: str) -> int:
        """Return configured ITM strike offset in index points (0 = ATM/delta mode)."""
        key = str(index_name or "").strip().upper()
        if key == "NIFTY":
            return max(0, int(self.nifty_itm_offset))
        if key == "BANKNIFTY":
            return max(0, int(self.banknifty_itm_offset))
        if key == "SENSEX":
            return max(0, int(self.sensex_itm_offset))
        return 0


def _parse_bool(raw: str | None, default: bool = True) -> bool:
    if raw is None or raw == "":
        return default
    return raw.strip().lower() in {"1", "true", "yes", "y", "on"}


def _parse_hhmm(raw: str | None, default: time) -> time:
    if not raw:
        return default
    try:
        parts = raw.strip().split(":")
        return time(int(parts[0]), int(parts[1]) if len(parts) > 1 else 0, 0)
    except Exception:
        return default


def _load_weekday_band_pct_env() -> Dict[str, Dict[str, float]]:
    """Parse INDEX_WEEKDAY_BAND_PCT JSON env (e.g. {"NIFTY": {"Wed": 0.75}}); defaults to Wednesday 0.75% for NF/BNF."""
    raw = os.getenv("INDEX_WEEKDAY_BAND_PCT")
    if raw is None or not raw.strip():
        return {k: dict(v) for k, v in DEFAULT_INDEX_WEEKDAY_BAND_PCT.items()}
    try:
        import json as _json

        return normalize_weekday_band_pct(_json.loads(raw))
    except Exception:
        return {k: dict(v) for k, v in DEFAULT_INDEX_WEEKDAY_BAND_PCT.items()}


def load_settings(env_path: str | Path | None = None) -> AppSettings:
    """Load settings from optional .env file and OS environment variables."""
    if env_path is not None:
        load_dotenv(dotenv_path=env_path, override=False)
    else:
        load_dotenv(override=False)

    user_id = os.getenv("SHOONYA_USER_ID", "").strip()
    account_id = os.getenv("SHOONYA_ACCOUNT_ID", "").strip() or user_id

    settings = AppSettings(
        mode=os.getenv("MODE", "LIVE"),
        shoonya_host=os.getenv("SHOONYA_HOST", "https://api.shoonya.com/NorenWClientAPI/").strip(),
        shoonya_ws_host=os.getenv("SHOONYA_WS_HOST", "wss://api.shoonya.com/NorenWSAPI/").strip(),
        shoonya_user_id=user_id,
        shoonya_account_id=account_id,
        shoonya_password=os.getenv("SHOONYA_PASSWORD", "").strip(),
        shoonya_totp_secret=os.getenv("SHOONYA_TOTP_SECRET", "").strip(),
        shoonya_api_key=os.getenv("SHOONYA_API_KEY", "").strip(),
        shoonya_secret_key=os.getenv("SHOONYA_SECRET_KEY", "").strip(),
        shoonya_redirect_uri=os.getenv("SHOONYA_REDIRECT_URI", "http://127.0.0.1:8080/callback").strip(),
        shoonya_access_token=os.getenv("SHOONYA_ACCESS_TOKEN", "").strip(),
        token_file_path=os.getenv("TOKEN_FILE_PATH", "data/daily_token.json").strip(),
        sebi_algo_id=os.getenv("SEBI_ALGO_ID", "ORB_VWAP_RSI_2026").strip() or "ORB_VWAP_RSI_2026",
        headless_browser=_parse_bool(os.getenv("HEADLESS_BROWSER"), default=True),
        capital=float(os.getenv("CAPITAL", "100000") or 100000),
        max_daily_loss=float(os.getenv("MAX_DAILY_LOSS", "10000") or 10000),
        max_trades_per_day=int(os.getenv("MAX_TRADES_PER_DAY", "4") or 4),
        enable_nifty_trading=_parse_bool(os.getenv("ENABLE_NIFTY_TRADING"), default=True),
        enable_banknifty_trading=_parse_bool(os.getenv("ENABLE_BANKNIFTY_TRADING"), default=True),
        enable_sensex_trading=_parse_bool(os.getenv("ENABLE_SENSEX_TRADING"), default=True),
        use_weekday_schedule=_parse_bool(os.getenv("USE_WEEKDAY_SCHEDULE"), default=True),
        index_weekdays={
            idx: (
                normalize_weekdays(os.getenv(f"{idx}_WEEKDAYS"))
                if os.getenv(f"{idx}_WEEKDAYS") is not None
                else list(DEFAULT_INDEX_WEEKDAYS[idx])
            )
            for idx in ("NIFTY", "BANKNIFTY", "SENSEX")
        },
        index_weekday_band_pct=_load_weekday_band_pct_env(),
        min_india_vix=float(os.getenv("MIN_INDIA_VIX", "12.0") or 12.0),
        min_orb_range_pct=float(os.getenv("MIN_ORB_RANGE_PCT", "0.20") or 0.20),
        max_orb_range_pct=float(os.getenv("MAX_ORB_RANGE_PCT", "0.85") or 0.85),
        daily_bias_filter=_parse_bool(os.getenv("DAILY_BIAS_FILTER"), default=True),
        use_ema_filter=_parse_bool(os.getenv("USE_EMA_FILTER"), default=True),
        min_candle_body_ratio=float(os.getenv("MIN_CANDLE_BODY_RATIO", "0.40") or 0.40),
        use_supertrend_filter=_parse_bool(os.getenv("USE_SUPERTREND_FILTER"), default=True),
        supertrend_period=int(os.getenv("SUPERTREND_PERIOD", "10") or 10),
        supertrend_multiplier=float(os.getenv("SUPERTREND_MULTIPLIER", "4.0") or 4.0),
        require_vwap_slope=_parse_bool(os.getenv("REQUIRE_VWAP_SLOPE"), default=False),
        min_vwap_slope_pct=float(os.getenv("MIN_VWAP_SLOPE_PCT", "0.02") or 0.02),
        dynamic_sl_pct=float(os.getenv("DYNAMIC_SL_PCT", "0.0") or 0.0),
        nifty_use_ema_body_filter=_parse_bool(os.getenv("NIFTY_USE_EMA_BODY_FILTER"), default=True),
        rsi_bull_threshold=float(os.getenv("RSI_BULL_THRESHOLD", "60.0") or 60.0),
        rsi_bear_threshold=float(os.getenv("RSI_BEAR_THRESHOLD", "40.0") or 40.0),
        nifty_use_htf_swing_hybrid=_parse_bool(os.getenv("NIFTY_USE_HTF_SWING_HYBRID"), default=True),
        nifty_htf_swing_len=int(os.getenv("NIFTY_HTF_SWING_LEN", "2") or 2),
        nifty_htf_break_buf_atr=float(os.getenv("NIFTY_HTF_BREAK_BUF_ATR", "0.1") or 0.1),
        nifty_htf_stop_atr_mult=float(os.getenv("NIFTY_HTF_STOP_ATR_MULT", "0.5") or 0.5),
        nifty_htf_opt_sl_cap=float(os.getenv("NIFTY_HTF_OPT_SL_CAP", "35.0") or 35.0),
        nifty_htf_entry_start_time=_parse_hhmm(os.getenv("NIFTY_HTF_ENTRY_START_TIME"), time(10, 0, 0)),
        nifty_htf_max_trades_per_day=int(os.getenv("NIFTY_HTF_MAX_TRADES_PER_DAY", "2") or 2),
        strategy_profile=(os.getenv("STRATEGY_PROFILE", "NIFTY_04011_ST") or "NIFTY_04011_ST").strip().upper(),
        nifty_04011_pct=float(os.getenv("NIFTY_04011_PCT", "0.4011") or 0.4011),
        nifty_04011_max_trades_per_day=int(os.getenv("NIFTY_04011_MAX_TRADES_PER_DAY", "1") or 1),
        nifty_04011_be_after_time=_parse_hhmm(os.getenv("NIFTY_04011_BE_AFTER_TIME"), time(12, 0, 0)),
        nifty_04011_be_trigger_mtm=float(os.getenv("NIFTY_04011_BE_TRIGGER_MTM", "5000") or 5000.0),
        nifty_04011_be_lock_mtm=float(os.getenv("NIFTY_04011_BE_LOCK_MTM", "300") or 300.0),
        nifty_04011_profit_lock_tiers=os.getenv("NIFTY_04011_PROFIT_LOCK_TIERS", DEFAULT_PROFIT_LOCK_TIERS_STR).strip(),
        combined_profit_lock_enabled=_parse_bool(os.getenv("COMBINED_PROFIT_LOCK_ENABLED"), default=False),
        combined_profit_lock_start_mtm=float(os.getenv("COMBINED_PROFIT_LOCK_START_MTM", "8000") or 8000.0),
        combined_profit_lock_step_mtm=float(os.getenv("COMBINED_PROFIT_LOCK_STEP_MTM", "4000") or 4000.0),
        combined_profit_lock_ratio=float(os.getenv("COMBINED_PROFIT_LOCK_RATIO", "0.50") or 0.50),
        entry_start_time=_parse_hhmm(os.getenv("ENTRY_START_TIME"), time(9, 20, 0)),
        entry_cutoff_time=_parse_hhmm(os.getenv("ENTRY_CUTOFF_TIME"), time(14, 0, 0)),
        auto_squareoff_time=_parse_hhmm(os.getenv("AUTO_SQUAREOFF_TIME"), time(15, 20, 0)),
        option_archive_time=_parse_hhmm(os.getenv("OPTION_ARCHIVE_TIME"), time(15, 32, 0)),
        gann_box_mode=(os.getenv("GANN_BOX_MODE", "BREAKOUT") or "BREAKOUT").strip().upper(),
        gann_confirm_candles=int(os.getenv("GANN_CONFIRM_CANDLES", "1") or 1),
        gann_hold_candles=int(os.getenv("GANN_HOLD_CANDLES", "2") or 2),
        gann_warmup_minutes=int(os.getenv("GANN_WARMUP_MINUTES", "15") or 15),
        gann_use_htf_view_protection=_parse_bool(os.getenv("GANN_USE_HTF_VIEW_PROTECTION"), default=True),
        gann_stop_atr_mult=float(os.getenv("GANN_STOP_ATR_MULT", "0.5") or 0.5),
        banknifty_be_pyramiding=_parse_bool(os.getenv("BANKNIFTY_BE_PYRAMIDING"), default=False),
        allow_concurrent_indices=_parse_bool(os.getenv("ALLOW_CONCURRENT_INDICES"), default=True),
        nifty_target_premium=float(os.getenv("NIFTY_TARGET_PREMIUM", "0.0") or 0.0),
        banknifty_target_premium=float(os.getenv("BANKNIFTY_TARGET_PREMIUM", "0.0") or 0.0),
        sensex_target_premium=float(os.getenv("SENSEX_TARGET_PREMIUM", "0.0") or 0.0),
        nifty_itm_offset=int(os.getenv("NIFTY_ITM_OFFSET", "200") or 200),
        banknifty_itm_offset=int(os.getenv("BANKNIFTY_ITM_OFFSET", "300") or 300),
        sensex_itm_offset=int(os.getenv("SENSEX_ITM_OFFSET", "300") or 300),
        roll_0dte_to_next_expiry=_parse_bool(os.getenv("ROLL_0DTE_TO_NEXT_EXPIRY"), default=True),
        atm_on_0dte_roll=_parse_bool(os.getenv("ATM_ON_0DTE_ROLL"), default=True),
        tuesday_expiry_boost=_parse_bool(os.getenv("TUESDAY_EXPIRY_BOOST"), default=False),
        max_weekly_losses=int(os.getenv("MAX_WEEKLY_LOSSES", "0") or 0),
        signal_check_interval_sec=float(os.getenv("SIGNAL_CHECK_INTERVAL_SEC", "60.0") or 60.0),
        telegram_bot_token=os.getenv("TELEGRAM_BOT_TOKEN", "").strip(),
        telegram_chat_id=os.getenv("TELEGRAM_CHAT_ID", "").strip(),
        ui_host=os.getenv("UI_HOST", "0.0.0.0").strip(),
        ui_port=int(os.getenv("PORT") or os.getenv("UI_PORT") or 8000),
        ui_pin=os.getenv("UI_PIN", "1234").strip(),
    )
    Path(settings.data_dir).mkdir(parents=True, exist_ok=True)
    Path(settings.log_dir).mkdir(parents=True, exist_ok=True)
    Path(settings.token_file_path).parent.mkdir(parents=True, exist_ok=True)
    return settings
