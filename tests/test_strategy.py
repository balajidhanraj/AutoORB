"""Comprehensive unit tests for OAuth/TOTP, ORB rules, VWAP/RSI, strikes, Risk Manager, and Web UI."""

from __future__ import annotations

import json
import sys
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import MagicMock

import pyotp
from starlette.requests import Request

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from broker.auth import (
    ShoonyaAuthenticator,
    parse_oauth_code_from_url,
    should_wait_for_totp_window,
)
from broker.instrument_mapper import (
    InstrumentMapper,
    get_target_expiry,
    round_to_strike,
)
from broker.shoonya_client import ShoonyaClient
from config.settings import IST, AppSettings, is_nse_trading_day
from engine.candle_builder import Candle, CandleBuilder
from engine.indicators import calculate_intraday_vwap, calculate_wilder_rsi
from engine.risk_manager import PositionState, RiskManager
from engine.strategy_orb import ORBSignal, ORBStrategy
from main import TradingSystemOrchestrator
from ui.dashboard import (
    BrokerConnectRequest,
    BrokerFundsRequest,
    BrokerOrderRequest,
    create_app,
)


def _ist_dt(year: int, month: int, day: int, hour: int, minute: int, second: int = 0) -> datetime:
    return IST.localize(datetime(year, month, day, hour, minute, second))


def _make_settings(tmp_path: Path, **overrides: Any) -> AppSettings:
    defaults: Dict[str, Any] = {
        "mode": "PAPER",
        "strategy_profile": "DUAL_ORB_HYBRID",
        "token_file_path": str(tmp_path / "daily_token.json"),
        "data_dir": str(tmp_path / "data"),
        "log_dir": str(tmp_path / "logs"),
        "sebi_algo_id": "ALGO_TEST_2026",
        "enable_nifty_trading": True,
        "enable_banknifty_trading": True,
        "enable_sensex_trading": True,
        "use_weekday_schedule": False,
        "entry_start_time": time(10, 0, 0),
        "entry_cutoff_time": time(13, 15, 0),
        "supertrend_multiplier": 3.0,
        "tuesday_expiry_boost": True,
        "nifty_target_premium": 200.0,
        "banknifty_target_premium": 600.0,
        "nifty_itm_offset": 0,
        "banknifty_itm_offset": 0,
        "sensex_itm_offset": 0,
        "roll_0dte_to_next_expiry": False,
        "nifty_use_htf_swing_hybrid": False,
        "dynamic_sl_pct": 0.0,
        "require_vwap_slope": False,
        "use_supertrend_filter": False,
    }
    defaults.update(overrides)
    return AppSettings(**defaults)


# ---------------------------------------------------------------------------
# 1. OAuth 2.0 & TOTP Tests
# ---------------------------------------------------------------------------

def test_parse_oauth_code_from_url() -> None:
    url = "http://127.0.0.1:8080/callback?code=AUTH_CODE_98765&state=xyz"
    assert parse_oauth_code_from_url(url) == "AUTH_CODE_98765"
    assert parse_oauth_code_from_url("http://127.0.0.1:8080/callback?error=denied") is None
    assert parse_oauth_code_from_url("") is None


def test_totp_boundary_wait_and_generation(tmp_path: Path) -> None:
    wait_flag, wait_sec = should_wait_for_totp_window(current_epoch=27.5)
    assert wait_flag is True
    assert wait_sec >= 5.0

    no_wait, zero_sec = should_wait_for_totp_window(current_epoch=1700000010.0)
    assert no_wait is False
    assert zero_sec == 0.0

    sleeps: List[float] = []
    secret = pyotp.random_base32()
    settings = _make_settings(tmp_path, shoonya_totp_secret=secret)
    auth = ShoonyaAuthenticator(settings, api_client=MagicMock(), sleep_fn=sleeps.append)

    otp = auth.generate_totp(current_epoch=28.0)  # 28 % 30 = 28 > 26
    assert len(otp) == 6 and otp.isdigit()
    assert len(sleeps) == 1 and sleeps[0] >= 5.0


def test_load_cached_token_and_retry_alert(tmp_path: Path) -> None:
    token_path = tmp_path / "daily_token.json"
    today_str = datetime.now(IST).strftime("%Y-%m-%d")
    token_path.write_text(
        json.dumps({"date": today_str, "access_token": "TOK_123"}),
        encoding="utf-8",
    )

    api = MagicMock()
    api.get_limits.return_value = {"stat": "Ok", "cash": "200000"}
    settings = _make_settings(
        tmp_path,
        shoonya_user_id="USR1",
        shoonya_account_id="ACC1",
        token_file_path=str(token_path),
    )
    auth = ShoonyaAuthenticator(settings, api_client=api)
    token = auth.load_cached_token()
    assert token == "TOK_123"
    api.injectOAuthHeader.assert_called_once_with("TOK_123", "USR1", "ACC1")

    # Verify 3-attempt retry failure notifies Telegram
    notifier = MagicMock()
    sleeps: List[float] = []
    auth_fail = ShoonyaAuthenticator(
        _make_settings(tmp_path, shoonya_user_id="USR1", token_file_path=str(tmp_path / "missing.json")),
        api_client=MagicMock(),
        notifier=notifier,
        sleep_fn=sleeps.append,
    )
    auth_fail.login_via_selenium = MagicMock(side_effect=RuntimeError("Browser failed"))  # type: ignore[method-assign]
    assert auth_fail.ensure_authenticated() is None
    assert auth_fail.login_via_selenium.call_count == 3
    assert sleeps == [10, 25]
    notifier.send_async.assert_called_once()
    assert "CRITICAL: Morning Login Failed" in notifier.send_async.call_args[0][0]


# ---------------------------------------------------------------------------
# 2. Instrument Strike Rounding & Expiry Tests
# ---------------------------------------------------------------------------

def test_strike_rounding_and_delta_selection(tmp_path: Path) -> None:
    assert round_to_strike(24520.0, 50) == 24500
    assert round_to_strike(24530.0, 50) == 24550
    assert round_to_strike(51440.0, 100) == 51400
    assert round_to_strike(51460.0, 100) == 51500

    client = ShoonyaClient(_make_settings(tmp_path))
    mapper = InstrumentMapper(client)
    ce_strike = mapper.select_strike("NIFTY", 24500.0, "CE", vix=15.0, ref_date=date(2026, 11, 16))
    pe_strike = mapper.select_strike("NIFTY", 24500.0, "PE", vix=15.0, ref_date=date(2026, 11, 16))
    assert ce_strike in (24450, 24500)
    assert pe_strike in (24500, 24550)

    bnf_contract = mapper.select_option_contract(
        "BANKNIFTY", 51500.0, "CE", vix=15.0, ref_date=date(2026, 11, 16), target_premium=0.0
    )
    assert bnf_contract.lot_size == 30
    assert bnf_contract.strike in (51400, 51500)


def test_tuesday_weekly_and_monthly_expiry_resolution() -> None:
    # Mon Nov 16, 2026 -> Weekly Tuesday is Nov 17, 2026
    assert get_target_expiry("NIFTY", ref_date=date(2026, 11, 16)) == date(2026, 11, 17)
    # If Nov 17 is an exchange holiday, shifts to Monday Nov 16
    assert get_target_expiry("NIFTY", ref_date=date(2026, 11, 16), holidays={date(2026, 11, 17)}) == date(2026, 11, 16)

    # Nov 2026 last Tuesday: Nov 30 is Mon, so Nov 24 is last Tuesday
    assert get_target_expiry("BANKNIFTY", ref_date=date(2026, 11, 16)) == date(2026, 11, 24)
    # Past Nov 24 -> rolls to Dec 2026 last Tuesday (Dec 29, 2026)
    assert get_target_expiry("BANKNIFTY", ref_date=date(2026, 11, 25)) == date(2026, 12, 29)


# ---------------------------------------------------------------------------
# 3. Candle Builder, VWAP, and Wilder RSI(14) Tests
# ---------------------------------------------------------------------------

def test_candle_builder_tick_aggregation_and_close() -> None:
    builder = CandleBuilder("NIFTY", "NSE", "26000")
    closed_events: List[Candle] = []
    builder.register_close_callback(lambda _sym, c, _all: closed_events.append(c))

    builder.on_tick(24500.0, _ist_dt(2026, 11, 16, 9, 15, 5), volume=100)
    builder.on_tick(24525.0, _ist_dt(2026, 11, 16, 9, 17, 30), volume=150)
    builder.on_tick(24490.0, _ist_dt(2026, 11, 16, 9, 19, 45), volume=50)
    # Next bucket triggers close of 09:15 bar
    closed = builder.on_tick(24510.0, _ist_dt(2026, 11, 16, 9, 20, 1), volume=80)

    assert closed is not None
    assert len(closed_events) == 1
    assert closed.open == 24500.0
    assert closed.high == 24525.0
    assert closed.low == 24490.0
    assert closed.close == 24490.0
    assert closed.volume == 300


def test_vwap_and_wilder_rsi_calculations() -> None:
    # Include a prior day candle that must be ignored by intraday VWAP
    candles = [
        Candle(_ist_dt(2026, 11, 13, 15, 25), 24000, 24010, 23990, 24000, volume=1000, is_closed=True),
        Candle(_ist_dt(2026, 11, 16, 9, 15), 24500, 24530, 24490, 24520, volume=100, is_closed=True),
        Candle(_ist_dt(2026, 11, 16, 9, 20), 24520, 24560, 24510, 24550, volume=300, is_closed=True),
    ]
    vwap = calculate_intraday_vwap(candles, session_date=date(2026, 11, 16))
    tp1 = (24530 + 24490 + 24520) / 3.0
    tp2 = (24560 + 24510 + 24550) / 3.0
    expected_vwap = round((tp1 * 100 + tp2 * 300) / 400, 4)
    assert vwap == expected_vwap

    # Zero-volume spot fallback
    zero_vol_candles = [
        Candle(_ist_dt(2026, 11, 16, 9, 15), 24500, 24530, 24490, 24520, volume=0, is_closed=True),
        Candle(_ist_dt(2026, 11, 16, 9, 20), 24520, 24560, 24510, 24550, volume=0, is_closed=True),
    ]
    assert calculate_intraday_vwap(zero_vol_candles) == round((tp1 + tp2) / 2.0, 4)

    # Wilder RSI
    rising = [100.0 + i * 2.0 for i in range(20)]
    falling = [200.0 - i * 2.0 for i in range(20)]
    assert calculate_wilder_rsi(rising, 14) == 100.0
    assert calculate_wilder_rsi(falling, 14) == 0.0
    assert calculate_wilder_rsi([100.0, 101.0], 14) == 50.0


# ---------------------------------------------------------------------------
# 4. ORB Strategy Signal & Filter Tests
# ---------------------------------------------------------------------------

def _build_warmup_candles(base_price: float, count: int = 20, step: float = 0.5) -> List[Candle]:
    start = _ist_dt(2026, 11, 13, 13, 30)
    out = []
    px = base_price
    for i in range(count):
        ts = start + timedelta(minutes=5 * i)
        out.append(Candle(ts, px, px + 2, px - 2, px + step, volume=0, is_closed=True))
        px += step
    return out


def test_orb_wide_range_rejection(tmp_path: Path) -> None:
    strategy = ORBStrategy(_make_settings(tmp_path))
    orb_candles = [
        Candle(_ist_dt(2026, 11, 16, 9, 15), 24500, 24550, 24480, 24540, is_closed=True),
        Candle(_ist_dt(2026, 11, 16, 9, 20), 24540, 24720, 24530, 24700, is_closed=True),
        Candle(_ist_dt(2026, 11, 16, 9, 25), 24700, 24710, 24500, 24680, is_closed=True),
        Candle(_ist_dt(2026, 11, 16, 9, 30), 24680, 24700, 24650, 24690, is_closed=True),
        Candle(_ist_dt(2026, 11, 16, 9, 35), 24690, 24710, 24670, 24705, is_closed=True),
        Candle(_ist_dt(2026, 11, 16, 9, 40), 24705, 24715, 24685, 24700, is_closed=True),
    ]
    # Range = (24720 - 24480) / 24480 * 100 = 0.98% > 0.85%
    state = strategy.lock_opening_range("NIFTY", orb_candles)
    assert state.is_locked is True
    assert state.orh == 24720.0
    assert state.orl == 24480.0
    assert state.no_trade_reason is not None

    breakout_bar = Candle(_ist_dt(2026, 11, 16, 10, 5), 24680, 24800, 24680, 24790, is_closed=True)
    assert strategy.evaluate_candle_close("NIFTY", breakout_bar, orb_candles + [breakout_bar], india_vix=15.0) is None


def test_ce_and_pe_breakouts_with_vix_and_time_filters(tmp_path: Path) -> None:
    # Bullish CE setup
    strategy = ORBStrategy(_make_settings(tmp_path))
    warmup = _build_warmup_candles(24450.0, count=18, step=1.0)
    orb = [
        Candle(_ist_dt(2026, 11, 16, 9, 15), 24500, 24520, 24495, 24515, is_closed=True),
        Candle(_ist_dt(2026, 11, 16, 9, 20), 24515, 24530, 24505, 24525, is_closed=True),
        Candle(_ist_dt(2026, 11, 16, 9, 25), 24525, 24560, 24510, 24555, is_closed=True),
        Candle(_ist_dt(2026, 11, 16, 9, 30), 24555, 24560, 24520, 24545, is_closed=True),
        Candle(_ist_dt(2026, 11, 16, 9, 35), 24545, 24555, 24515, 24535, is_closed=True),
        Candle(_ist_dt(2026, 11, 16, 9, 40), 24535, 24550, 24515, 24530, is_closed=True),
    ]
    strategy.lock_opening_range("NIFTY", orb, session_date=date(2026, 11, 16))
    breakout_ce = Candle(_ist_dt(2026, 11, 16, 10, 5), 24535, 24595, 24535, 24590, is_closed=True)
    all_bars = warmup + orb + [breakout_ce]

    # VIX < 12 blocks signal
    assert strategy.evaluate_candle_close("NIFTY", breakout_ce, all_bars, india_vix=11.5) is None
    # After 13:15 cutoff blocks signal
    assert strategy.evaluate_candle_close(
        "NIFTY", breakout_ce, all_bars, india_vix=14.0, current_time_ist=_ist_dt(2026, 11, 16, 13, 20)
    ) is None

    sig_ce = strategy.evaluate_candle_close("NIFTY", breakout_ce, all_bars, india_vix=14.0)
    assert sig_ce is not None
    assert sig_ce.signal_type == "CE"
    assert sig_ce.rsi > 60.0
    assert sig_ce.spot_close > sig_ce.vwap

    # Bearish PE setup
    strategy_pe = ORBStrategy(_make_settings(tmp_path))
    warmup_down = _build_warmup_candles(51600.0, count=18, step=-4.0)
    orb_bnf = [
        Candle(_ist_dt(2026, 11, 16, 9, 15), 51520, 51570, 51480, 51500, is_closed=True),
        Candle(_ist_dt(2026, 11, 16, 9, 20), 51500, 51510, 51470, 51485, is_closed=True),
        Candle(_ist_dt(2026, 11, 16, 9, 25), 51485, 51500, 51460, 51475, is_closed=True),
        Candle(_ist_dt(2026, 11, 16, 9, 30), 51475, 51490, 51450, 51465, is_closed=True),
        Candle(_ist_dt(2026, 11, 16, 9, 35), 51465, 51480, 51445, 51460, is_closed=True),
        Candle(_ist_dt(2026, 11, 16, 9, 40), 51460, 51470, 51440, 51455, is_closed=True),
    ]
    strategy_pe.lock_opening_range("BANKNIFTY", orb_bnf, session_date=date(2026, 11, 16))
    breakout_pe = Candle(_ist_dt(2026, 11, 16, 10, 5), 51475, 51475, 51380, 51390, is_closed=True)
    sig_pe = strategy_pe.evaluate_candle_close(
        "BANKNIFTY", breakout_pe, warmup_down + orb_bnf + [breakout_pe], india_vix=15.0
    )
    assert sig_pe is not None
    assert sig_pe.signal_type == "PE"
    assert sig_pe.rsi < 40.0
    assert sig_pe.spot_close < sig_pe.vwap


# ---------------------------------------------------------------------------
# 5. Risk Manager Execution, Partial Target, Breakeven, Trailing & Kill Switch
# ---------------------------------------------------------------------------

def test_bracket_breakeven_target1_and_trailing_sl(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path, mode="PAPER", paper_slippage_pts=1.0)
    client = ShoonyaClient(settings)
    mapper = InstrumentMapper(client)
    rm = RiskManager(settings, client, mapper)

    signal = ORBSignal(
        index_name="NIFTY",
        signal_type="CE",
        candle_time=_ist_dt(2026, 11, 16, 10, 5),
        spot_close=24580.0,
        orh=24540.0,
        orl=24495.0,
        vwap=24530.0,
        rsi=68.0,
        india_vix=15.0,
    )
    pos = rm.execute_entry(signal, option_ltp=200.0, lots=2)
    assert pos is not None
    assert pos.state == PositionState.OPEN_FULL
    assert pos.initial_qty == 130  # 2 lots * 65
    assert pos.entry_avg_price == 201.0  # 200.0 + 1.0 paper slippage
    assert pos.sl_trigger_price == 176.0  # 201 - 25 (optimized SL)
    assert pos.sl_limit_price == 173.0    # 176 - 3

    opt_key = f"{pos.contract.exchange}|{pos.contract.token}"

    # +20 pts gain (221.0) -> move SL to cost (201.0)
    client.update_ltp(opt_key, 221.0)
    rm.on_option_tick("NIFTY", 221.0)
    assert pos.state == PositionState.OPEN_FULL_BREAKEVEN
    assert pos.sl_trigger_price == 201.0
    assert pos.remaining_qty == 130

    # +40 pts gain (241.0) -> Target 1 books 50% (65 qty) & keeps SL on remaining 65 qty
    client.update_ltp(opt_key, 241.0)
    rm.on_option_tick("NIFTY", 241.0)
    assert pos.state == PositionState.OPEN_PARTIAL_TRAILING
    assert pos.remaining_qty == 65
    assert pos.realized_pnl > 0

    # +15 pts above Target 1 (256.0) -> trail SL upward
    client.update_ltp(opt_key, 256.0)
    rm.on_option_tick("NIFTY", 256.0)
    assert pos.sl_trigger_price >= 201.0

    # Another gain -> trail SL higher
    client.update_ltp(opt_key, 271.0)
    rm.on_option_tick("NIFTY", 271.0)
    trail_sl = pos.sl_trigger_price
    assert trail_sl > 201.0

    # Drop below trailing SL -> simulated SL-LMT executes and closes remaining 50%
    client.update_ltp(opt_key, trail_sl - 1.0)
    rm.on_option_tick("NIFTY", trail_sl - 1.0)
    assert "NIFTY" not in rm.positions
    assert len(rm.completed_trades) == 1
    assert rm.completed_trades[0].exit_reason == "TRAILING_SL"


def test_entry_order_timeout_modify_and_cancel(tmp_path: Path) -> None:
    mock_api = MagicMock()
    mock_api.place_order.return_value = {"stat": "Ok", "norenordno": "ORD_100"}
    mock_api.modify_order.return_value = {"stat": "Ok", "result": "ORD_100"}
    mock_api.cancel_order.return_value = {"stat": "Ok", "result": "ORD_100"}
    mock_api.get_order_book.return_value = [{"norenordno": "ORD_100", "status": "OPEN"}]

    settings = _make_settings(tmp_path, mode="LIVE")
    client = ShoonyaClient(settings, raw_api=mock_api)
    mapper = InstrumentMapper(client)
    rm = RiskManager(settings, client, mapper)

    signal = ORBSignal(
        index_name="NIFTY",
        signal_type="CE",
        candle_time=_ist_dt(2026, 11, 16, 9, 35),
        spot_close=24580.0,
        orh=24540.0,
        orl=24495.0,
        vwap=24530.0,
        rsi=68.0,
        india_vix=15.0,
    )
    pos = rm.execute_entry(signal, option_ltp=150.0)
    assert pos is not None and pos.state == PositionState.ENTERING
    t0 = pos.entry_submitted_monotonic

    # After 11 seconds -> modify once
    rm.check_pending_entries(now_monotonic=t0 + 11.0)
    mock_api.modify_order.assert_called_once()
    assert pos.entry_modified_once is True

    # After 21 seconds -> cancel and clear position
    rm.check_pending_entries(now_monotonic=t0 + 21.0)
    mock_api.cancel_order.assert_called_once_with(orderno="ORD_100")
    assert "NIFTY" not in rm.positions
    assert rm.trades_taken_today == 0


def test_mtm_kill_switch_and_csv_export(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path, mode="PAPER", max_daily_loss=5000.0)
    client = ShoonyaClient(settings)
    mapper = InstrumentMapper(client)
    rm = RiskManager(settings, client, mapper)
    rm.set_max_daily_loss(5000.0)

    signal = ORBSignal(
        index_name="NIFTY",
        signal_type="CE",
        candle_time=_ist_dt(2026, 11, 16, 9, 35),
        spot_close=24580.0,
        orh=24540.0,
        orl=24495.0,
        vwap=24530.0,
        rsi=68.0,
        india_vix=15.0,
    )
    pos = rm.execute_entry(signal, option_ltp=250.0)
    assert pos is not None
    # Entry = 251.0 * 130 qty; drop to 210.0 -> unrealized = -5330 <= -5000
    # Wait: SL trigger is 231.0 in paper mode, so simulate sudden gap/realized loss directly on active pos
    pos.unrealized_pnl = -5200.0
    triggered = rm.check_mtm_kill_switch()

    assert triggered is True
    assert rm.halted is True
    assert "NIFTY" not in rm.positions
    assert len(rm.completed_trades) == 1

    csv_path = rm.export_daily_trades_csv()
    assert csv_path.exists()
    content = csv_path.read_text(encoding="utf-8")
    assert "NIFTY" in content and "KILL_SWITCH_MTM" in content


def test_dynamic_max_daily_loss(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path, mode="PAPER")
    client = ShoonyaClient(settings)
    mapper = InstrumentMapper(client)
    rm = RiskManager(settings, client, mapper)

    # Default Hybrid daily risk guardrail is ₹10,000 (Mon-Fri & Tuesday)
    mon_dt = _ist_dt(2026, 11, 16, 10, 30)  # Monday
    assert rm.get_dynamic_max_daily_loss(mon_dt) == 10000.0

    tue_dt = _ist_dt(2026, 11, 17, 10, 30)  # Tuesday
    assert rm.get_dynamic_max_daily_loss(tue_dt) == 10000.0

    # Custom user override via set_max_daily_loss works cleanly
    ok, _ = rm.set_max_daily_loss(6000.0)
    assert ok is True
    assert rm.get_dynamic_max_daily_loss(mon_dt) == 6000.0

    # Restoring AUTO returns to ₹10,000 default floor
    ok, _ = rm.set_max_daily_loss(0)
    assert ok is True
    assert rm.get_dynamic_max_daily_loss(mon_dt) == 10000.0


def test_hybrid_nifty_optA_and_banknifty_optH_pyramiding(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path, mode="PAPER", max_trades_per_day=2, banknifty_be_pyramiding=True)
    client = ShoonyaClient(settings)
    mapper = InstrumentMapper(client)
    rm = RiskManager(settings, client, mapper)

    # 1. NIFTY (Option A): blocks overlapping Leg #2 even when Leg #1 is at Breakeven
    nf_sig = ORBSignal(
        index_name="NIFTY",
        signal_type="CE",
        candle_time=_ist_dt(2026, 11, 16, 10, 15),
        spot_close=24580.0,
        orh=24540.0,
        orl=24495.0,
        vwap=24530.0,
        rsi=68.0,
        india_vix=15.0,
    )
    nf_pos = rm.execute_entry(nf_sig, option_ltp=125.0)
    assert nf_pos is not None
    assert rm.can_take_new_trade("NIFTY") is False
    nf_pos.state = PositionState.OPEN_FULL_BREAKEVEN
    assert rm.can_take_new_trade("NIFTY") is False  # Strict sequential no-overlap on NIFTY

    # 2. BANKNIFTY (Option H): blocks Leg #2 while OPEN_FULL, allows Leg #2 once OPEN_FULL_BREAKEVEN
    bnf_sig = ORBSignal(
        index_name="BANKNIFTY",
        signal_type="CE",
        candle_time=_ist_dt(2026, 11, 16, 10, 20),
        spot_close=52500.0,
        orh=52400.0,
        orl=52200.0,
        vwap=52350.0,
        rsi=68.0,
        india_vix=15.0,
    )
    bnf_pos1 = rm.execute_entry(bnf_sig, option_ltp=260.0)
    assert bnf_pos1 is not None
    assert rm.can_take_new_trade("BANKNIFTY") is False  # Blocked while OPEN_FULL

    bnf_pos1.state = PositionState.OPEN_FULL_BREAKEVEN
    assert rm.can_take_new_trade("BANKNIFTY") is True  # Allowed once risk-free at BE!

    bnf_pos2 = rm.execute_entry(bnf_sig, option_ltp=310.0)
    assert bnf_pos2 is not None
    assert bnf_pos2.position_key == "BANKNIFTY#2"
    assert rm.trades_taken_by_index["BANKNIFTY"] == 2
    assert rm.can_take_new_trade("BANKNIFTY") is False  # Max 2/day reached for BANKNIFTY


def test_nf_bnf_30m_max4_global_single_order_defaults(tmp_path: Path) -> None:
    """Verify production defaults (NIFTY_04011_ST, ₹1L, NIFTY only, 2L ₹10k cap) and legacy Dual-ORB multi-index gates."""
    prod_settings = AppSettings(
        mode="PAPER",
        token_file_path=str(tmp_path / "daily_token.json"),
        data_dir=str(tmp_path / "data"),
        log_dir=str(tmp_path / "logs"),
    )
    assert prod_settings.capital == 100000.0
    assert prod_settings.strategy_profile == "NIFTY_04011_ST"
    assert prod_settings.enable_nifty_trading is True
    assert prod_settings.enable_banknifty_trading is True
    assert prod_settings.enable_sensex_trading is True
    assert prod_settings.use_weekday_schedule is True
    assert prod_settings.nifty_itm_offset == 200
    assert prod_settings.banknifty_itm_offset == 300
    assert prod_settings.sensex_itm_offset == 300
    assert prod_settings.roll_0dte_to_next_expiry is True
    assert prod_settings.combined_profit_lock_enabled is False
    assert prod_settings.use_supertrend_filter is True
    assert prod_settings.supertrend_period == 10
    assert prod_settings.supertrend_multiplier == 4.0
    assert prod_settings.tuesday_expiry_boost is False
    assert prod_settings.nifty_target_premium == 0.0
    assert prod_settings.nifty_04011_pct == 0.4011
    assert prod_settings.nifty_04011_max_trades_per_day == 1
    assert prod_settings.nifty_use_ema_body_filter is True
    assert prod_settings.banknifty_be_pyramiding is False
    assert prod_settings.allow_concurrent_indices is True
    assert prod_settings.max_trades_per_day == 4
    assert prod_settings.orb_window_minutes == 30
    assert prod_settings.entry_start_time == time(9, 20, 0)
    assert prod_settings.nifty_htf_entry_start_time == time(10, 0, 0)
    assert prod_settings.entry_cutoff_time == time(14, 0, 0)
    assert prod_settings.require_vwap_slope is False
    assert prod_settings.dynamic_sl_pct == 0.0
    assert prod_settings.max_daily_loss == 10000.0

    # Switch profile to legacy Dual-ORB + both indices enabled for multi-index assertions below
    prod_settings.strategy_profile = "DUAL_ORB_HYBRID"
    prod_settings.enable_banknifty_trading = True
    prod_settings.use_weekday_schedule = False
    prod_settings.supertrend_multiplier = 3.0
    prod_settings.tuesday_expiry_boost = True
    prod_settings.entry_start_time = time(10, 0, 0)
    prod_settings.entry_cutoff_time = time(13, 15, 0)

    client = ShoonyaClient(prod_settings)
    mapper = InstrumentMapper(client)
    rm = RiskManager(prod_settings, client, mapper)

    # With Dual-ORB + both enabled: both NIFTY and BANKNIFTY gates are open
    assert rm.can_take_new_trade("NIFTY") is True
    assert rm.can_take_new_trade("BANKNIFTY") is True

    # Toggle NIFTY OFF/ON via checkbox API helper
    ok, _ = rm.set_enabled_indices(nifty=False, banknifty=True)
    assert ok is True
    assert rm.can_take_new_trade("NIFTY") is False
    ok, _ = rm.set_enabled_indices(nifty=True, banknifty=True)
    assert ok is True
    assert rm.can_take_new_trade("NIFTY") is True

    bnf_sig = ORBSignal(
        index_name="BANKNIFTY",
        signal_type="CE",
        candle_time=_ist_dt(2026, 11, 16, 10, 15),
        spot_close=52500.0,
        orh=52400.0,
        orl=52200.0,
        vwap=52350.0,
        rsi=68.0,
        india_vix=15.0,
    )
    nf_sig = ORBSignal(
        index_name="NIFTY",
        signal_type="CE",
        candle_time=_ist_dt(2026, 11, 16, 10, 20),
        spot_close=24580.0,
        orh=24540.0,
        orl=24495.0,
        vwap=24530.0,
        rsi=68.0,
        india_vix=15.0,
    )
    # Verify concurrent multi-index default (allow_concurrent_indices=True):
    # Opening BANKNIFTY allows NIFTY to open simultaneously, while blocking a 2nd concurrent BANKNIFTY order.
    pos_bnf = rm.execute_entry(bnf_sig, option_ltp=500.0)
    assert pos_bnf is not None
    assert rm.can_take_new_trade("BANKNIFTY") is False
    assert rm.can_take_new_trade("NIFTY") is True
    pos_nf = rm.execute_entry(nf_sig, option_ltp=150.0)
    assert pos_nf is not None
    assert len(rm.positions) == 2
    rm._close_position_record_locked(pos_bnf, exit_price=pos_bnf.entry_avg_price, exit_reason="BREAKEVEN_SL")
    rm._close_position_record_locked(pos_nf, exit_price=pos_nf.entry_avg_price, exit_reason="BREAKEVEN_SL")
    rm.reset_daily()

    # Verify legacy strict single-order lock when allow_concurrent_indices=False
    prod_settings.allow_concurrent_indices = False
    for leg_idx in range(1, 5):
        sig = bnf_sig if leg_idx % 2 == 1 else nf_sig
        pos = rm.execute_entry(sig, option_ltp=500.0 if sig.index_name == "BANKNIFTY" else 150.0)
        assert pos is not None
        assert rm.trades_taken_today == leg_idx
        # Hold BOTH NIFTY and BANKNIFTY while ANY order is running, WITHOUT halting system
        assert rm.halted is False
        assert rm.can_take_new_trade("BANKNIFTY") is False
        assert rm.can_take_new_trade("NIFTY") is False
        # Once running order completes cleanly, next trade on either index is allowed up to Max 4/day
        rm._close_position_record_locked(pos, exit_price=pos.entry_avg_price, exit_reason="BREAKEVEN_SL")
        if leg_idx < 4:
            assert rm.can_take_new_trade("BANKNIFTY") is True
            assert rm.can_take_new_trade("NIFTY") is True
        else:
            assert rm.can_take_new_trade("BANKNIFTY") is False
            assert rm.can_take_new_trade("NIFTY") is False

    # Verify Supertrend(10, 3) Trailing Exit closes CE when spot closes below Supertrend line
    rm.reset_daily()
    ce_pos = rm.execute_entry(bnf_sig, option_ltp=500.0)
    assert ce_pos is not None
    # Spot above ST line -> stays open
    assert rm.check_supertrend_trailing_exit("BANKNIFTY", spot_close=52600.0, supertrend_line=52300.0, supertrend_dir=1) is False
    assert len(rm.positions) == 1
    # Spot closes below ST line -> exits with SUPERTREND_TRAIL
    assert rm.check_supertrend_trailing_exit("BANKNIFTY", spot_close=52250.0, supertrend_line=52300.0, supertrend_dir=-1) is True
    assert len(rm.positions) == 0
    assert rm.completed_trades[-1].exit_reason == "SUPERTREND_TRAIL"


def test_auto_square_off_all_and_exit_position(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path, mode="PAPER")
    client = ShoonyaClient(settings)
    mapper = InstrumentMapper(client)
    rm = RiskManager(settings, client, mapper)

    signal = ORBSignal(
        index_name="NIFTY",
        signal_type="CE",
        candle_time=_ist_dt(2026, 11, 16, 9, 35),
        spot_close=24580.0,
        orh=24540.0,
        orl=24495.0,
        vwap=24530.0,
        rsi=68.0,
        india_vix=15.0,
    )
    pos = rm.execute_entry(signal, option_ltp=250.0)
    assert pos is not None
    assert "NIFTY" in rm.positions

    # Test auto square off (which runs at 15:15 IST)
    rm.auto_square_off_all(reason="EOD_1515_SQUAREOFF")
    assert "NIFTY" not in rm.positions
    assert rm.halted is True
    assert rm.halt_reason == PositionState.COMPLETED_FOR_DAY.value
    assert len(rm.completed_trades) == 1
    assert rm.completed_trades[0].exit_reason == "EOD_1515_SQUAREOFF"


# ---------------------------------------------------------------------------
# 6. FastAPI Web Dashboard Endpoint Tests
# ---------------------------------------------------------------------------

def test_web_ui_dashboard_endpoints(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path, mode="PAPER")
    orchestrator = TradingSystemOrchestrator(settings=settings)
    app = create_app(orchestrator)

    route_paths = {getattr(r, "path", None) for r in app.routes}
    assert {"/", "/api/status", "/api/toggle-mode", "/api/kill-switch", "/api/trades/csv", "/health"}.issubset(
        route_paths
    )
    handlers = app.state.handlers

    fake_req = Request({"type": "http", "method": "GET", "path": "/", "headers": []})
    home = handlers["index"](fake_req)
    assert home.status_code == 200
    assert "Shoonya Automated ORB Terminal" in home.body.decode("utf-8")

    status_resp = handlers["api_status"]()
    assert status_resp.status_code == 200
    payload = json.loads(status_resp.body.decode("utf-8"))
    assert payload["mode"] == "PAPER"
    assert "NIFTY" in payload["indices"]
    assert "BANKNIFTY" in payload["indices"]
    assert "radar" in payload["indices"]["NIFTY"]
    assert "radar_state" in payload["indices"]["NIFTY"]["radar"]
    assert "schedule" in payload
    assert len(payload["schedule"]["milestones"]) == 6

    toggle_resp = handlers["api_toggle_mode"]()
    assert toggle_resp.status_code == 200
    assert json.loads(toggle_resp.body.decode("utf-8"))["mode"] == "LIVE"

    kill_resp = handlers["api_kill_switch"]()
    assert kill_resp.status_code == 200
    assert json.loads(kill_resp.body.decode("utf-8"))["snapshot"]["halted"] is True

    csv_resp = handlers["api_trades_csv"]()
    assert csv_resp.status_code == 200
    assert "trade_id,date,index_name" in csv_resp.body.decode("utf-8")

    health_resp = handlers["health"]()
    assert health_resp.status_code == 200
    assert json.loads(health_resp.body.decode("utf-8"))["status"] == "ok"


def test_live_broker_ui_endpoints(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path, mode="PAPER", capital=200000.0)
    orchestrator = TradingSystemOrchestrator(settings=settings)

    # Mock raw broker API for sandbox-safe live terminal verification
    mock_api = MagicMock()
    mock_api.access_token = ""
    mock_api.get_limits.return_value = {
        "stat": "Ok",
        "prfname": "SHOONYA",
        "cash": "12500.50",
        "payin": "0.00",
        "payout": "0.00",
        "brkcollamt": "0.00",
        "marginused": "2500.00",
        "request_time": "10:15:00 16-11-2026",
    }
    mock_api.get_user_details.return_value = {
        "stat": "Ok",
        "uid": "DEMO999",
        "actid": "DEMO999",
        "uname": "DEMO USER",
    }
    mock_api.get_order_book.return_value = [
        {
            "norenordno": "26111400043194",
            "norentm": "22:25:09 15-11-2026",
            "exch": "NSE",
            "tsym": "TCS-EQ",
            "trantype": "B",
            "s_prdt_ali": "CNC",
            "prctyp": "LMT",
            "qty": "1",
            "fillshares": "0",
            "prc": "2407.50",
            "status": "REJECTED",
            "ordersource": "WEB",
            "rejreason": "Margin Shortfall",
        }
    ]
    mock_api.get_positions.return_value = []
    mock_api.place_order.return_value = {"stat": "Ok", "norenordno": "26111600000001"}

    orchestrator.client.api = mock_api
    orchestrator.auth.api = mock_api
    orchestrator.auth.login_via_selenium = MagicMock(side_effect=lambda: setattr(mock_api, "access_token", "LIVE_TOK") or "LIVE_TOK")  # type: ignore[method-assign]

    app = create_app(orchestrator)
    handlers = app.state.handlers

    # 1. Connect new Shoonya user account
    conn_resp = handlers["api_broker_connect"](
        BrokerConnectRequest(
            user_id="demo999",
            password="secret",
            totp_secret=pyotp.random_base32(),
            secret_key="a" * 64,
        )
    )
    assert conn_resp.status_code == 200
    conn_data = json.loads(conn_resp.body.decode("utf-8"))
    assert conn_data["ok"] is True
    assert orchestrator.settings.shoonya_user_id == "DEMO999"
    assert orchestrator.settings.shoonya_api_key == "DEMO999_U"
    assert conn_data["snapshot"]["broker"]["connected"] is True
    assert conn_data["snapshot"]["broker"]["cash"] == 12500.5
    assert conn_data["snapshot"]["broker"]["orders"][0]["norenordno"] == "26111400043194"

    # 2. Update strategy capital + sync limits
    funds_resp = handlers["api_broker_funds"](BrokerFundsRequest(amount=50000.0, action="add"))
    assert funds_resp.status_code == 200
    funds_data = json.loads(funds_resp.body.decode("utf-8"))
    assert funds_data["ok"] is True
    assert funds_data["capital"] == 250000.0

    # 3. Place manual live broker order + refresh
    order_resp = handlers["api_broker_order"](
        BrokerOrderRequest(
            exchange="NSE",
            tradingsymbol="TCS-EQ",
            buy_or_sell="B",
            quantity=1,
            price_type="LMT",
            price=2407.50,
            product_type="C",
        )
    )
    assert order_resp.status_code == 200
    order_data = json.loads(order_resp.body.decode("utf-8"))
    assert order_data["ok"] is True
    assert order_data["response"]["norenordno"] == "26111600000001"
    mock_api.place_order.assert_called_once()

    refresh_resp = handlers["api_broker_refresh"]()
    assert refresh_resp.status_code == 200
    assert json.loads(refresh_resp.body.decode("utf-8"))["ok"] is True


def test_dynamic_orb_window_and_option_quote_fallback(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path, mode="PAPER")
    orch = TradingSystemOrchestrator(settings=settings)
    app = create_app(orch)
    handlers = app.state.handlers

    # 1. Test invalid window rejected
    ok, msg = orch.set_orb_window(20)
    assert ok is False

    # 2. Test 30-minute ORB window
    ok, msg = orch.set_orb_window(30)
    assert ok is True
    assert orch.settings.orb_window_minutes == 30
    assert orch.settings.orb_end_time == time(9, 45, 0)
    assert len(orch.strategy.get_orb_candle_times()) == 6

    # 3. Test API endpoint for ORB window selection
    from ui.dashboard import OrbWindowRequest
    res = app.state.handlers.get("api_set_orb_window", None)
    if res is None:
        for route in app.routes:
            if getattr(route, "path", "") == "/api/settings/orb-window":
                res = route.endpoint
                break
    assert res is not None
    endpoint_resp = res(OrbWindowRequest(minutes=5))
    data = json.loads(endpoint_resp.body.decode("utf-8"))
    assert data["ok"] is True
    assert data["orb_window_minutes"] == 5
    assert orch.settings.orb_end_time == time(9, 20, 0)

    # 4. Test REST quote fallback in RiskManager execute_entry
    orch.client.get_quotes = MagicMock(return_value={"stat": "Ok", "lp": "145.50"})
    signal = ORBSignal(
        index_name="NIFTY",
        signal_type="CE",
        candle_time=_ist_dt(2026, 11, 16, 9, 30),
        spot_close=25320.0,
        orh=25310.0,
        orl=25200.0,
        vwap=25270.0,
        rsi=70.0,
        india_vix=15.0,
    )
    pos = orch.risk_manager.execute_entry(signal)
    assert pos is not None
    assert pos.index_name == "NIFTY"
    assert pos.last_ltp == 145.50


def test_afternoon_orb_anchor_and_reauth_resilience(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path, mode="PAPER")
    orch = TradingSystemOrchestrator(settings=settings)
    app = create_app(orch)

    # 1. Test Afternoon 1:00 PM - 1:15 PM ORB Anchor
    ok, msg = orch.set_orb_anchor("13:00", 15)
    assert ok is True
    assert orch.settings.orb_start_time == time(13, 0, 0)
    assert orch.settings.orb_end_time == time(13, 15, 0)
    assert orch.settings.orb_window_minutes == 15
    candle_times = orch.strategy.get_orb_candle_times()
    assert candle_times == (time(13, 0, 0), time(13, 5, 0), time(13, 10, 0))

    # 2. Test Recent / Auto Anchor
    ok, msg = orch.set_orb_anchor("recent", 15)
    assert ok is True
    assert orch.settings.orb_window_minutes == 15

    # 3. Test Reset Trades Counter
    orch.risk_manager.trades_taken_today = 2
    orch.risk_manager.halted = True
    orch.risk_manager.halt_reason = "MAX_TRADES_REACHED"
    ok, msg = orch.reset_daily_trades()
    assert ok is True
    assert orch.risk_manager.trades_taken_today == 0
    assert orch.risk_manager.halted is False
    assert orch.risk_manager.halt_reason is None

    # 4. Test Auto Reauth Hook
    reauth_called = []
    def fake_reauth():
        reauth_called.append(True)
        return True

    orch.client.register_reauth_callback(fake_reauth)
    assert orch.client._reauth_callback is fake_reauth
    assert orch.client.api._reauth_callback is fake_reauth


def test_indices_specs_only_nifty_and_banknifty(tmp_path: Path) -> None:
    from config.settings import INDEX_SPECS
    settings = _make_settings(tmp_path, mode="PAPER")
    orch = TradingSystemOrchestrator(settings=settings)

    # 1. Verify CRUDEOILM is removed and NIFTY, BANKNIFTY, SENSEX are live
    assert "CRUDEOILM" not in INDEX_SPECS
    assert set(INDEX_SPECS.keys()) == {"NIFTY", "BANKNIFTY", "SENSEX"}
    assert INDEX_SPECS["NIFTY"].lot_size == 65
    assert INDEX_SPECS["BANKNIFTY"].lot_size == 30
    assert INDEX_SPECS["SENSEX"].lot_size == 20
    assert INDEX_SPECS["SENSEX"].opt_exchange == "BFO"

    # 2. Verify Option Contract Selection for NIFTY
    contract = orch.mapper.select_option_contract(
        index_name="NIFTY",
        spot_price=24580.0,
        option_type="CE",
        ref_date=date(2026, 11, 17),
    )
    assert contract.index_name == "NIFTY"
    assert contract.exchange == "NFO"
    assert contract.lot_size == 65

    # 3. Verify Auto Order Trigger for BANKNIFTY
    orch.client.update_ltp("NSE|26009", 52100.0)
    ok, msg, data = orch.trigger_auto_order("BANKNIFTY", signal_type="CE")
    assert ok is True
    assert "BANKNIFTY" in msg
    assert "BANKNIFTY" in orch.risk_manager.positions


def test_custom_lots_and_margin_display(tmp_path: Path) -> None:
    from ui.dashboard import SetLotsRequest
    settings = _make_settings(tmp_path, mode="PAPER")
    orch = TradingSystemOrchestrator(settings=settings)
    app = create_app(orch)

    # 1. Test updating lots via orchestrator
    ok, msg = orch.set_index_lots("NIFTY", 3)
    assert ok is True
    assert orch.custom_lots["NIFTY"] == 3
    assert orch.risk_manager.custom_lots["NIFTY"] == 3

    ok, msg = orch.set_index_lots("BANKNIFTY", 4)
    assert ok is True
    assert orch.custom_lots["BANKNIFTY"] == 4
    assert orch.risk_manager.custom_lots["BANKNIFTY"] == 4

    # 2. Test invalid lot rejection
    ok, _ = orch.set_index_lots("NIFTY", 0)
    assert ok is False
    ok, _ = orch.set_index_lots("NIFTY", 55)
    assert ok is False

    # 3. Test API endpoint for setting lots
    set_lots_handler = app.state.handlers["api_set_lots"]
    resp = set_lots_handler(SetLotsRequest(index_name="BANKNIFTY", lots=5))
    assert resp.status_code == 200
    resp_data = json.loads(resp.body.decode("utf-8"))
    assert resp_data["ok"] is True
    assert orch.custom_lots["BANKNIFTY"] == 5

    # 4. Verify radar snapshot contains lots, lot_size, total_qty, and estimated margin
    orch.client.update_ltp("NSE|26000", 24200.0)
    orch.client.update_ltp("NSE|26009", 52100.0)
    snap = orch.get_status_snapshot()
    nifty_radar = snap["indices"]["NIFTY"]["radar"]
    assert nifty_radar["lots"] == 3
    assert nifty_radar["lot_size"] == 65
    assert nifty_radar["total_qty"] == 195
    assert nifty_radar["est_margin"] > 0
    assert nifty_radar["atm_premium"] > 0
    assert nifty_radar["product_type"] == "M"
    assert nifty_radar["product_type_label"] == "NRML"
    assert snap["indices"]["BANKNIFTY"]["radar"]["product_type"] == "M"
    assert snap["indices"]["BANKNIFTY"]["radar"]["product_type_label"] == "NRML"

    # 5. Test API endpoint for setting product type (NRML vs MIS)
    from ui.dashboard import SetProductTypeRequest
    set_prod_handler = app.state.handlers["api_set_product_type"]
    resp = set_prod_handler(SetProductTypeRequest(index_name="BANKNIFTY", product_type="MIS"))
    assert resp.status_code == 200
    assert orch.custom_product_types["BANKNIFTY"] == "I"
    assert orch.risk_manager.custom_product_types["BANKNIFTY"] == "I"

    resp = set_prod_handler(SetProductTypeRequest(index_name="NIFTY", product_type="NRML"))
    assert resp.status_code == 200
    assert orch.custom_product_types["NIFTY"] == "M"


def test_master_alpha_strategy_pillars(tmp_path: Path) -> None:
    settings = _make_settings(
        tmp_path,
        daily_bias_filter=True,
        use_ema_filter=True,
        tuesday_expiry_boost=True,
        max_weekly_losses=2,
    )
    client = ShoonyaClient(settings)
    mapper = InstrumentMapper(client)
    rm = RiskManager(settings, client, mapper)

    # 1. Test Day-based Position Sizing rule:
    # Tuesday: 4 lots (260 qty for NIFTY, 120 qty for BNF)
    # Mon-Fri: 2 lots (130 qty for NIFTY, 60 qty for BNF)
    now_ist = datetime.now(IST)
    cur_week = (now_ist.year, now_ist.isocalendar()[1])
    tue_dt = (now_ist - timedelta(days=(now_ist.weekday() - 1))).replace(
        hour=10, minute=30, second=0, microsecond=0
    )
    mon_dt = tue_dt - timedelta(days=1)
    tuesday_signal = ORBSignal(
        index_name="NIFTY",
        signal_type="CE",
        candle_time=tue_dt,  # Tuesday of current week
        spot_close=24580.0,
        orh=24540.0,
        orl=24495.0,
        vwap=24530.0,
        rsi=68.0,
        india_vix=15.0,
    )
    tue_lots = rm.calculate_dynamic_lots("NIFTY", 200.0, tuesday_signal.candle_time)
    assert tue_lots == 4
    mon_lots = rm.calculate_dynamic_lots("NIFTY", 200.0, mon_dt)
    assert mon_lots == 2

    pos = rm.execute_entry(tuesday_signal, option_ltp=200.0)
    assert pos is not None
    assert pos.initial_qty == 260

    # 2. Test Weekly Circuit Breaker
    # Close first trade with a loss (halts same-day re-entry on NIFTY; next day clears daily SL flag)
    rm._close_position_record_locked(pos, exit_price=170.0, exit_reason="STOP_LOSS")
    assert rm.can_take_new_trade("NIFTY") is False  # Stop-on-SL active for same day
    rm.sl_hit_today_by_index.clear()  # Simulate next trading day within same week
    assert rm.weekly_losses[cur_week] == 1
    guard1 = rm.get_weekly_guard_status(now_ist)
    assert guard1["losses"] == 1
    assert guard1["state"] == "CAUTION"
    assert rm.can_take_new_trade("NIFTY") is True

    # Take second trade and close with a loss
    rm.reset_trades_counter()
    pos2 = rm.execute_entry(tuesday_signal, option_ltp=200.0)
    assert pos2 is not None
    rm._close_position_record_locked(pos2, exit_price=170.0, exit_reason="STOP_LOSS")
    assert rm.weekly_losses[cur_week] == 2
    guard2 = rm.get_weekly_guard_status(now_ist)
    assert guard2["losses"] == 2
    assert guard2["is_halted"] is True
    assert guard2["state"] == "HALTED"

    # Now weekly circuit breaker triggers: new trade blocked
    rm.reset_trades_counter()
    assert rm.can_take_new_trade("NIFTY") is False
    assert rm.execute_entry(tuesday_signal, option_ltp=200.0) is None

    # 3. Test Daily Bias filter in ORBStrategy (CE rejected if spot <= day_open)
    strat = ORBStrategy(settings)
    orb = [
        Candle(_ist_dt(2026, 11, 16, 9, 15), 24600, 24620, 24500, 24550, is_closed=True),
        Candle(_ist_dt(2026, 11, 16, 9, 20), 24550, 24560, 24520, 24530, is_closed=True),
        Candle(_ist_dt(2026, 11, 16, 9, 25), 24530, 24540, 24510, 24525, is_closed=True),
        Candle(_ist_dt(2026, 11, 16, 9, 30), 24525, 24545, 24515, 24530, is_closed=True),
        Candle(_ist_dt(2026, 11, 16, 9, 35), 24530, 24550, 24520, 24535, is_closed=True),
        Candle(_ist_dt(2026, 11, 16, 9, 40), 24535, 24555, 24525, 24540, is_closed=True),
    ]
    strat.lock_opening_range("NIFTY", orb, session_date=date(2026, 11, 16))
    # Breakout close is 24580, which is > ORH (24555), but <= day_open (24600)
    fake_ce = Candle(_ist_dt(2026, 11, 16, 10, 5), 24530, 24590, 24520, 24580, is_closed=True)
    res = strat.evaluate_candle_close("NIFTY", fake_ce, orb + [fake_ce], india_vix=14.0)
    assert res is None  # Blocked by daily bias filter!


def test_nifty_htf_swing_hybrid_strategy_and_spot_sl(tmp_path: Path) -> None:
    """Verify H1 Hybrid NIFTY: 15m HTF Swing Break + VIX >= 12 + ST(10,3) Confirm & Pure Trail + Spot ATR SL."""
    from engine.indicators import build_htf_15m_series

    settings = _make_settings(
        tmp_path,
        mode="PAPER",
        paper_slippage_pts=0.5,
        nifty_use_htf_swing_hybrid=True,
        nifty_htf_swing_len=2,
        nifty_htf_break_buf_atr=0.1,
        nifty_htf_stop_atr_mult=0.5,
        nifty_htf_opt_sl_cap=35.0,
        nifty_htf_max_trades_per_day=2,
        use_supertrend_filter=True,
    )
    strat = ORBStrategy(settings)
    client = ShoonyaClient(settings)
    mapper = InstrumentMapper(client)
    rm = RiskManager(settings, client, mapper)

    # Build 16 completed 15m bars (48 x 5m bars across prior day + current morning) with a clear 15m pivot high at bar 12
    bars: List[Candle] = []
    # Day 1: 09:15 -> 14:45 (66 bars = 22 x 15m bars) to warm ATR(14) & form a 15m swing high around 24540
    t0 = _ist_dt(2026, 11, 13, 9, 15)
    for k in range(66):
        ts = t0 + timedelta(minutes=5 * k)
        # Mild wave with peak 24540 in 15m bucket 18 (k=54..56), then settling near 24480
        if 54 <= k <= 56:
            c = Candle(ts, 24510, 24540, 24505, 24525, is_closed=True)
        elif k > 56:
            c = Candle(ts, 24495, 24505, 24470, 24485, is_closed=True)
        else:
            px = 24480 + (k % 6) * 4
            c = Candle(ts, px, px + 10, px - 10, px + 2, is_closed=True)
        bars.append(c)

    # Day 2: 09:15..09:40 bullish expansion breaking above 24540 on 09:40 bar
    d2 = _ist_dt(2026, 11, 16, 9, 15)
    day2_seq = [
        Candle(d2 + timedelta(minutes=0), 24490, 24515, 24485, 24510, is_closed=True),
        Candle(d2 + timedelta(minutes=5), 24510, 24525, 24505, 24520, is_closed=True),
        Candle(d2 + timedelta(minutes=10), 24520, 24535, 24515, 24530, is_closed=True),
        Candle(d2 + timedelta(minutes=15), 24530, 24542, 24522, 24538, is_closed=True),
        Candle(d2 + timedelta(minutes=20), 24538, 24595, 24535, 24590, is_closed=True),  # 09:35 bar closes well above 24540 + 0.1*ATR
    ]
    all_bars = bars + day2_seq
    htf_series = build_htf_15m_series(all_bars, swing_len=2, atr_period=14)
    assert len(htf_series) == len(all_bars)
    htf_c, _htf_f, htf_a, _htf_b = htf_series[-1]
    assert htf_c == 24540.0
    assert htf_a is not None and htf_a > 0

    # 09:35 bar is blocked by default 10:00 Option 2 entry_start_time
    assert strat.evaluate_candle_close("NIFTY", day2_seq[-1], all_bars, india_vix=14.0, current_time_ist=_ist_dt(2026, 11, 16, 9, 40)) is None

    # After 10:00 IST: VIX < 12 blocks signal, VIX >= 12 fires HTF_SWING_HYBRID CE
    break_1005 = Candle(_ist_dt(2026, 11, 16, 10, 5), 24538, 24595, 24535, 24590, is_closed=True)
    all_bars_1005 = bars + day2_seq[:-1] + [break_1005]
    assert strat.evaluate_candle_close("NIFTY", break_1005, all_bars_1005, india_vix=11.4, current_time_ist=_ist_dt(2026, 11, 16, 10, 10)) is None

    sig = strat.evaluate_candle_close("NIFTY", break_1005, all_bars_1005, india_vix=14.0, current_time_ist=_ist_dt(2026, 11, 16, 10, 10))
    assert sig is not None
    assert sig.strategy_mode == "HTF_SWING_HYBRID"
    assert sig.signal_type == "CE"
    assert sig.opt_sl_cap_pts == 35.0
    assert sig.pure_supertrend_trail is True
    assert sig.spot_sl_price is not None and sig.spot_sl_price < 24540.0

    # Execute into RiskManager -> uses 35pt SL cap & skips early BE/T1 cut
    pos = rm.execute_entry(sig, option_ltp=150.0, lots=2)
    assert pos is not None
    assert pos.strategy_mode == "HTF_SWING_HYBRID"
    assert pos.pure_supertrend_trail is True
    assert pos.sl_trigger_price == round(pos.entry_avg_price - 35.0, 1)

    opt_key = f"{pos.contract.exchange}|{pos.contract.token}"
    # Even at +45 pt gain (above T1=40), pure_supertrend_trail keeps full 130 qty without partial cut or BE lock
    client.update_ltp(opt_key, pos.entry_avg_price + 45.0)
    rm.on_option_tick("NIFTY", pos.entry_avg_price + 45.0)
    assert pos.state == PositionState.OPEN_FULL
    assert pos.remaining_qty == 130

    # Spot ATR stop exits on spot breach
    exited = rm.check_spot_atr_stop_exit("NIFTY", spot_low=pos.spot_sl_price - 2.0, spot_high=24595.0)
    assert exited is True
    assert "NIFTY" not in rm.positions
    assert rm.completed_trades[-1].exit_reason == "SPOT_ATR_SL"

    # Second trade allowed same day (max 2/day), third trade blocked
    rm.reset_daily()
    pos_a = rm.execute_entry(sig, option_ltp=150.0, lots=2)
    assert pos_a is not None
    rm._close_position_record_locked(pos_a, exit_price=115.0, exit_reason="STOP_LOSS")
    pos_b = rm.execute_entry(sig, option_ltp=150.0, lots=2)
    assert pos_b is not None  # Trade #2 allowed even after Trade #1 hit SL
    rm._close_position_record_locked(pos_b, exit_price=190.0, exit_reason="SUPERTREND_TRAIL")
    assert rm.execute_entry(sig, option_ltp=150.0, lots=2) is None  # Trade #3 blocked by max 2/day cap


def test_scheduler_unattended_retry_and_reset_resilience(tmp_path: Path) -> None:
    """Verify unattended scheduler resets after 08:40, retries failed auth/cache/ws, and backfills 7D."""
    settings = _make_settings(
        tmp_path,
        mode="LIVE",
        shoonya_user_id="USR1",
        shoonya_password="pwd",
        shoonya_totp_secret=pyotp.random_base32(),
        shoonya_secret_key="sec",
    )
    orch = TradingSystemOrchestrator(settings=settings)
    mon_day = date(2026, 11, 23)
    fri_day = date(2026, 11, 20)
    orch._milestone_done["auth"] = fri_day

    # 1. At 08:45 IST (after 08:40 auth_time): daily reset must still clear stale milestones and reset for today;
    #    failed login must NOT mark auth DONE and must retry after cooldown.
    orch.run_daily_login = MagicMock(return_value=None)  # type: ignore[method-assign]
    orch.step_scheduler(now_ist=_ist_dt(2026, 11, 23, 8, 45, 0))
    assert orch._milestone_done.get("reset") == mon_day
    assert "auth" not in orch._milestone_done  # failed login did not mark auth DONE
    assert orch.run_daily_login.call_count == 1

    # Retry succeeds once cooldown expires
    orch._last_auth_attempt = 0.0
    orch.run_daily_login = MagicMock(return_value="TOK_MON")  # type: ignore[method-assign]
    orch.step_scheduler(now_ist=_ist_dt(2026, 11, 23, 8, 48, 0))
    assert orch._milestone_done.get("auth") == mon_day

    # 2. At 08:56 IST: cache returning 0 contracts does NOT mark cache DONE; retry > 0 marks DONE
    orch.run_instrument_cache = MagicMock(return_value=0)  # type: ignore[method-assign]
    orch.step_scheduler(now_ist=_ist_dt(2026, 11, 23, 8, 56, 0))
    assert "cache" not in orch._milestone_done
    orch._last_cache_attempt = 0.0
    orch.run_instrument_cache = MagicMock(return_value=1500)  # type: ignore[method-assign]
    orch.step_scheduler(now_ist=_ist_dt(2026, 11, 23, 8, 58, 0))
    assert orch._milestone_done.get("cache") == mon_day

    # 3. At 09:15 IST: WS pending handshake does NOT mark ws DONE; once connected it marks DONE
    orch.run_ws_connect_and_backfill = MagicMock()  # type: ignore[method-assign]
    orch.client.ws_connected = False
    orch.step_scheduler(now_ist=_ist_dt(2026, 11, 23, 9, 15, 0))
    assert "ws" not in orch._milestone_done
    orch.client.ws_connected = True
    orch.step_scheduler(now_ist=_ist_dt(2026, 11, 23, 9, 15, 5))
    assert orch._milestone_done.get("ws") == mon_day
    assert orch.run_ws_connect_and_backfill.call_count == 1

    # 4. Verify _backfill_all_indices uses lookback_days=7 and warms HTF/indicators
    for b in orch.candle_builders.values():
        b.backfill_from_api = MagicMock(return_value=0)  # type: ignore[method-assign]
    orch._backfill_all_indices()
    for b in orch.candle_builders.values():
        assert b.backfill_from_api.call_args.kwargs["lookback_days"] == 7


def test_telegram_startup_and_test_endpoint(tmp_path: Path) -> None:
    """Verify /api/telegram/test and 10:00 scanner_alert single-fire notification."""
    settings = _make_settings(tmp_path, mode="PAPER")
    orch = TradingSystemOrchestrator(settings=settings)
    app = create_app(orch)
    handlers = app.state.handlers

    # 1. Disabled by default without bot token / chat id
    ok, msg = orch.send_test_telegram()
    assert ok is False and "not configured" in msg.lower()
    resp = handlers["api_telegram_test"]()
    data = json.loads(resp.body.decode("utf-8"))
    assert resp.status_code == 200 and data["ok"] is False and data["enabled"] is False

    # 2. Enabled with mocked send_sync -> succeeds
    orch.notifier.bot_token = "123456:TESTTOKEN"
    orch.notifier.chat_id = "987654321"
    orch.notifier.send_sync = MagicMock(return_value=True)  # type: ignore[method-assign]
    resp2 = handlers["api_telegram_test"]()
    data2 = json.loads(resp2.body.decode("utf-8"))
    assert data2["ok"] is True and data2["enabled"] is True
    assert orch.notifier.send_sync.call_count == 1

    # 3. scanner_alert fires once at 10:00 IST and does not duplicate
    sent: List[str] = []
    orch.notifier.send_async = MagicMock(side_effect=lambda m, prefix="": sent.append(m))  # type: ignore[method-assign]
    orch._mark_milestone("reset", date(2026, 11, 23))
    orch._mark_milestone("auth", date(2026, 11, 23))
    orch._mark_milestone("cache", date(2026, 11, 23))
    orch._mark_milestone("ws", date(2026, 11, 23))
    orch._mark_milestone("orb_lock", date(2026, 11, 23))
    orch.step_scheduler(now_ist=_ist_dt(2026, 11, 23, 10, 0, 0))
    orch.step_scheduler(now_ist=_ist_dt(2026, 11, 23, 10, 1, 0))
    scanner_msgs = [m for m in sent if "Scanner LIVE" in m]
    assert len(scanner_msgs) == 1


def test_positionbook_404_no_reauth_and_reconcile_skip(tmp_path: Path) -> None:
    """PositionBook 404 returns [] without triggering reauth; Bearer 401 tries jKey fallback first."""
    settings = _make_settings(tmp_path, mode="LIVE", shoonya_user_id="USR404")
    client = ShoonyaClient(settings)
    reauth_cb = MagicMock(return_value=True)
    client.register_reauth_callback(reauth_cb)

    # 1. HTTP 404 JSON "no data" on PositionBook -> returns [] and no reauth
    resp_404_json = MagicMock(status_code=404)
    resp_404_json.json.return_value = {"stat": "Not_Ok", "emsg": "no data"}
    client.api._session.post = MagicMock(return_value=resp_404_json)  # type: ignore[method-assign]
    assert client.get_positions() == []
    assert reauth_cb.call_count == 0

    # 2. HTTP 404 non-JSON empty body on PositionBook -> returns [] without raise_for_status/reauth
    resp_404_raw = MagicMock(status_code=404)
    resp_404_raw.json.side_effect = ValueError("No JSON")
    resp_404_raw.raise_for_status.side_effect = RuntimeError("Should not raise 404")
    client.api._session.post = MagicMock(return_value=resp_404_raw)  # type: ignore[method-assign]
    assert client.get_positions() == []
    assert reauth_cb.call_count == 0

    # 2b. HTTP 401 with JSON "no data" on OrderBook/PositionBook -> returns [] without reauth
    resp_401_nodata = MagicMock(status_code=401)
    resp_401_nodata.json.return_value = {"stat": "Not_Ok", "emsg": 'Error Occurred : 5 "no data"'}
    client.api._session.post = MagicMock(return_value=resp_401_nodata)  # type: ignore[method-assign]
    assert client.api.get_order_book() == []
    assert client.api.get_positions() == []
    assert reauth_cb.call_count == 0

    # 3. UserDetails 401 must NOT trigger reauth or strip Bearer header
    client.api.injectOAuthHeader("OAUTH_TOK", "USR404", "USR404", susertoken="QUICK_WS_TOK", use_bearer=True)
    resp_401_ud = MagicMock(status_code=401)
    resp_401_ud.json.side_effect = ValueError("No JSON")
    resp_401_ud.raise_for_status.side_effect = RuntimeError("401 on UserDetails")
    client.api._session.post = MagicMock(return_value=resp_401_ud)  # type: ignore[method-assign]
    try:
        client.api.get_user_details()
    except RuntimeError:
        pass
    assert reauth_cb.call_count == 0
    assert client.api._use_bearer is True
    assert client.api._session.headers.get("Authorization") == "Bearer OAUTH_TOK"

    # 4. Bearer 401 on Limits falls back cleanly to jKey before re-auth & preserves _quick_susertoken for WS
    client.api._quick_susertoken = "QUICK_WS_TOK"
    client.api.injectOAuthHeader("OAUTH_TOK", "USR404", "USR404", susertoken="QUICK_WS_TOK", use_bearer=True)
    assert client.api._quick_susertoken == "QUICK_WS_TOK"
    resp_401 = MagicMock(status_code=401)
    resp_ok = MagicMock(status_code=200)
    resp_ok.json.return_value = {"stat": "Ok", "cash": "50000"}
    client.api._session.post = MagicMock(side_effect=[resp_401, resp_ok])  # type: ignore[method-assign]
    lim = client.api.get_limits()
    assert lim["stat"] == "Ok"
    assert client.api._use_bearer is False
    assert client.api._quick_susertoken == "QUICK_WS_TOK"
    assert reauth_cb.call_count == 0

    # 5. RiskManager.reconcile_positions skips PositionBook API call when no internal positions exist
    rm = RiskManager(settings, client, InstrumentMapper(client))
    client.get_positions = MagicMock()  # type: ignore[method-assign]
    assert rm.reconcile_positions() == []
    assert client.get_positions.call_count == 0

    # 6. NSE holiday check (Nov 24, 2026 Guru Nanak Jayanti) & WS watchdog grace period
    assert is_nse_trading_day(date(2026, 11, 24)) is False
    assert is_nse_trading_day(date(2026, 11, 25)) is True
    client.subscribe(["NSE|26000"])
    client.ws_connected = True
    client.last_tick_monotonic = 0.0
    assert client.check_ws_watchdog(now_ist=_ist_dt(2026, 11, 24, 9, 15, 0)) is False
    assert client.check_ws_watchdog(now_ist=_ist_dt(2026, 11, 25, 9, 15, 0)) is False


def test_runtime_state_persistence_across_restart(tmp_path: Path) -> None:
    """Mode, capital, lots, enabled indices, loss limits, timings & token persist across restarts."""
    s1 = _make_settings(tmp_path, mode="LIVE", capital=100000.0, shoonya_user_id="USR_P")
    orch1 = TradingSystemOrchestrator(settings=s1)
    assert orch1.toggle_mode()[0] is True  # LIVE -> PAPER
    assert orch1.add_or_update_funds(250000.0, action="set")[0] is True
    assert orch1.set_index_lots("NIFTY", 4)[0] is True
    assert orch1.set_index_product_type("BANKNIFTY", "I")[0] is True
    assert orch1.set_max_daily_loss(7500.0)[0] is True
    assert orch1.set_enabled_indices(nifty=True, banknifty=False)[0] is True
    assert orch1.set_orb_anchor("09:15", 15)[0] is True
    assert orch1.set_entry_cutoff_time("14:30")[0] is True
    orch1.auth.save_token("PERSIST_TOK_99", use_bearer=False)

    state_file = Path(s1.data_dir) / "runtime_state.json"
    assert state_file.exists()
    # Delete local disk token file to verify external runtime_state token restoration works too
    token_file = Path(s1.token_file_path)
    if token_file.exists():
        token_file.unlink()

    s2 = _make_settings(tmp_path, mode="LIVE", capital=100000.0, shoonya_user_id="USR_P")
    orch2 = TradingSystemOrchestrator(settings=s2)
    assert orch2.settings.mode == "PAPER"
    assert orch2.settings.capital == 250000.0
    assert orch2.custom_lots["NIFTY"] == 4
    assert orch2.custom_product_types["BANKNIFTY"] == "I"
    assert orch2.risk_manager.custom_max_daily_loss == 7500.0
    assert orch2.risk_manager.get_enabled_indices() == {
        "NIFTY": True,
        "BANKNIFTY": False,
        "SENSEX": True,
    }
    assert orch2.settings.orb_window_minutes == 15
    assert orch2.settings.entry_cutoff_time == time(14, 30, 0)

    loaded_state = orch2.state_store.load()
    assert loaded_state["shoonya_token"]["access_token"] == "PERSIST_TOK_99"
    orch2.auth.api.get_limits = MagicMock(return_value={"stat": "Ok"})  # type: ignore[method-assign]
    assert orch2.auth.load_cached_token(external_payload=loaded_state["shoonya_token"]) == "PERSIST_TOK_99"


def test_one_minute_signal_check_and_no_double_entry(tmp_path: Path) -> None:
    """1-minute signal check evaluates live forming candle and avoids double entry on 5m close."""
    settings = _make_settings(
        tmp_path,
        mode="PAPER",
        orb_window_minutes=15,
        orb_end_time=time(9, 30, 0),
        daily_bias_filter=False,
        use_ema_filter=False,
        min_candle_body_ratio=0.0,
        use_supertrend_filter=False,
        enable_nifty_trading=False,
        enable_banknifty_trading=True,
    )
    orch = TradingSystemOrchestrator(settings=settings)
    orch.client.ws_connected = True
    orch.client.last_tick_monotonic = 9999999999.0
    orch.client.update_ltp("NSE|26017", 15.0)

    # Seed 16 prior closed candles (5m + warmup from previous day) + today's rising candles -> Wilder RSI(14) > 60 & 15m ORB 51400..51550
    bnf_builder = orch.candle_builders["BANKNIFTY"]
    base_candles: List[Candle] = []
    prev_day = _ist_dt(2026, 11, 23, 14, 30, 0)
    for k in range(10):
        c_ts = prev_day + timedelta(minutes=k * 5)
        px = 51200.0 + (k * 10.0)
        base_candles.append(
            Candle(timestamp=c_ts, open=px - 4.0, high=px + 8.0, low=px - 8.0, close=px + 4.0, volume=1000, is_closed=True)
        )
    start_dt = _ist_dt(2026, 11, 25, 9, 15, 0)
    for i in range(10):
        c_ts = start_dt + timedelta(minutes=i * 5)
        px = 51400.0 + (i * 15.0)
        hi = 51550.0 if i < 3 else (px + 10.0)
        lo = 51400.0 if i < 3 else (px - 10.0)
        base_candles.append(
            Candle(timestamp=c_ts, open=px - 5.0, high=hi, low=lo, close=px + 5.0, volume=1000, is_closed=True)
        )
    bnf_builder.seed_candles(base_candles)
    orch.strategy.lock_opening_range("BANKNIFTY", bnf_builder.get_candles(), session_date=date(2026, 11, 25))
    assert orch.strategy.get_state("BANKNIFTY").is_locked is True

    # Inject forming 1m breakout tick at 10:06:00 above ORH=51550 & VWAP
    bnf_builder.on_tick(51680.0, tick_time=_ist_dt(2026, 11, 25, 10, 6, 0), volume=1500)
    orch.client.update_ltp("NSE|26009", 51680.0)

    res = orch.run_minute_signal_check(now_ist=_ist_dt(2026, 11, 25, 10, 6, 0))
    assert "BANKNIFTY" in res["triggered"]
    assert orch.last_signal_check_time == "10:06:00"
    assert orch.risk_manager.trades_taken_today == 1

    # Second 1m check inside same 10:05 bucket & subsequent 10:10 close must NOT double-enter
    res2 = orch.run_minute_signal_check(now_ist=_ist_dt(2026, 11, 25, 10, 7, 0))
    assert res2["triggered"] == []
    bnf_builder.flush_due_candles(now_ist=_ist_dt(2026, 11, 25, 10, 10, 0))
    assert orch.risk_manager.trades_taken_today == 1

    snap = orch.get_status_snapshot()
    assert snap["schedule"]["signal_check_interval_sec"] == 60
    assert snap["schedule"]["last_signal_check_time"] == "10:07:00"


def test_paper_position_and_completed_trades_persist_across_restart(tmp_path: Path) -> None:
    """Active PAPER position, resting SL-LMT order, and completed trades survive restarts."""
    s1 = _make_settings(tmp_path, mode="PAPER", shoonya_user_id="USR_PAPER")
    orch1 = TradingSystemOrchestrator(settings=s1)
    orch1.client.update_ltp("NSE|26000", 25300.0)
    ok, msg, _ = orch1.trigger_auto_order("NIFTY", signal_type="CE")
    assert ok is True, msg
    assert "NIFTY" in orch1.risk_manager.positions

    pos1 = orch1.risk_manager.positions["NIFTY"]
    custom_sl = round(max(1.0, pos1.entry_avg_price - 15.0), 1)
    ok_sl, msg_sl = orch1.modify_position_sl("NIFTY", custom_sl)
    assert ok_sl is True, msg_sl

    # Restart orchestrator (defaulting to LIVE) sharing the same data_dir
    s2 = _make_settings(tmp_path, mode="LIVE", shoonya_user_id="USR_PAPER")
    orch2 = TradingSystemOrchestrator(settings=s2)
    assert orch2.settings.mode == "PAPER"
    assert "NIFTY" in orch2.risk_manager.positions
    pos2 = orch2.risk_manager.positions["NIFTY"]
    assert pos2.trade_id == pos1.trade_id
    assert pos2.contract.tradingsymbol == pos1.contract.tradingsymbol
    assert pos2.entry_avg_price == pos1.entry_avg_price
    assert pos2.sl_trigger_price == custom_sl
    assert pos2.sl_order_id == pos1.sl_order_id
    assert pos2.sl_order_id in orch2.client._paper_orders
    opt_key = f"{pos2.contract.exchange}|{pos2.contract.token}"
    assert opt_key in orch2.client.subscribed_tokens

    # Simulate option drop hitting SL after restart -> SL fills & closes cleanly
    orch2.client.update_ltp(opt_key, max(0.1, custom_sl - 2.0))
    orch2.risk_manager.on_option_tick("NIFTY", max(0.1, custom_sl - 2.0))
    assert "NIFTY" not in orch2.risk_manager.positions
    assert len(orch2.risk_manager.completed_trades) == 1
    assert orch2.risk_manager.completed_trades[0].trade_id == pos1.trade_id

    # Restart a third time -> completed trade stays intact and scheduler reset does not wipe it
    s3 = _make_settings(tmp_path, mode="PAPER", shoonya_user_id="USR_PAPER")
    orch3 = TradingSystemOrchestrator(settings=s3)
    assert len(orch3.risk_manager.completed_trades) == 1
    today_dt = IST.localize(datetime.combine(datetime.now(IST).date(), time(10, 15, 0)))
    orch3.step_scheduler(now_ist=today_dt)
    assert len(orch3.risk_manager.completed_trades) == 1


def test_cold_start_remote_load_failure_does_not_clobber_state(tmp_path: Path) -> None:
    """Failed Neon cold-start load must block background overwrites until explicit/synced save."""
    from unittest.mock import patch
    from services.runtime_state_store import RuntimeStateStore

    store = RuntimeStateStore(tmp_path / "data", enable_remote_db=False)
    store._write_local(json.dumps({"mode": "PAPER", "capital": 500000.0}))

    store._remote_enabled = True
    store._loop = MagicMock()
    store._retry_delay_sec = 0.0
    store._load_remote_async = MagicMock(return_value="CORO")  # type: ignore[method-assign]
    store._save_remote_async = MagicMock(return_value="CORO")  # type: ignore[method-assign]

    failing_fut = MagicMock()
    failing_fut.result.side_effect = TimeoutError()
    ok_fut = MagicMock()
    ok_fut.result.return_value = None

    with patch("services.runtime_state_store.asyncio.run_coroutine_threadsafe", return_value=failing_fut) as mock_rcts:
        loaded = store.load()
        assert loaded["mode"] == "PAPER"
        assert store.remote_load_ok is False
        assert store._remote_writes_blocked is True
        assert mock_rcts.call_count == 2  # Retried twice before falling back

    with patch("services.runtime_state_store.asyncio.run_coroutine_threadsafe", return_value=ok_fut) as mock_rcts_save:
        # Automatic non-forced saves must NOT overwrite remote DB while blocked
        store.save({"mode": "LIVE", "capital": 100000.0}, force_remote=False)
        assert store.save_sync({"mode": "LIVE", "capital": 100000.0}, force_remote=False) is False
        assert mock_rcts_save.call_count == 0

        # Explicit user action (force_remote=True) unblocks & commits remotely
        assert store.save_sync({"mode": "PAPER", "capital": 600000.0}, force_remote=True) is True
        assert mock_rcts_save.call_count == 1
        assert store._remote_writes_blocked is False


def test_0840_auth_milestone_sends_telegram_on_cached_token(tmp_path: Path) -> None:
    """08:40 IST scheduler emits Telegram alert even when reusing a cached daily token."""
    from unittest.mock import patch

    sent_msgs: List[str] = []
    settings = _make_settings(
        tmp_path,
        mode="LIVE",
        shoonya_user_id="FA_TEST",
        telegram_bot_token="123456:TESTTOKEN",
        telegram_chat_id="999888777",
    )
    # Prevent Telegram worker from making real HTTP calls
    with patch("utils.notifier.requests.post") as mock_post:
        mock_post.return_value = MagicMock(status_code=200, text="ok")
        orch = TradingSystemOrchestrator(settings=settings)
        orch.notifier.send_async = lambda m, prefix="": sent_msgs.append(f"{prefix}{m}")  # type: ignore[method-assign]

        trading_day = date(2026, 11, 26)
        assert is_nse_trading_day(trading_day) is True
        orch.auth.last_token_date = trading_day.strftime("%Y-%m-%d")
        orch.auth.last_login_status = "CACHED_TOKEN_ACTIVE"
        orch.auth.load_cached_token = MagicMock(return_value="CACHED_TOK_OK")  # type: ignore[method-assign]
        orch.client.get_live_broker_snapshot = MagicMock(return_value={"connected": True})  # type: ignore[method-assign]
        orch._milestone_done["reset"] = trading_day

        orch.step_scheduler(now_ist=_ist_dt(2026, 11, 26, 8, 40, 5))
        assert orch._milestone_done.get("auth") == trading_day
        assert any("08:40 IST Auto OAuth Ready" in m for m in sent_msgs)
        assert orch.get_status_snapshot()["telegram_enabled"] is True


def test_live_broker_data_archived_to_db_for_analysis(tmp_path: Path) -> None:
    """LIVE mode captures limits, orders, trades, positions, and holdings into DB without duplicates."""
    settings = _make_settings(tmp_path, mode="LIVE", shoonya_user_id="FA53975", shoonya_account_id="FA53975")
    orch = TradingSystemOrchestrator(settings=settings)
    app = create_app(orch)

    orch.client.api.access_token = "LIVE_TOK"
    orch.client.api.get_limits = MagicMock(  # type: ignore[method-assign]
        return_value={
            "stat": "Ok",
            "prfname": "SHOONYA",
            "cash": "125000.00",
            "payin": "0.00",
            "payout": "0.00",
            "brkcollamt": "25000.00",
            "marginused": "30000.00",
            "request_time": "10:30:00 26-11-2026",
        }
    )
    orch.client.api.get_user_details = MagicMock(  # type: ignore[method-assign]
        return_value={"stat": "Ok", "uid": "FA53975", "actid": "FA53975", "uname": "BALAJI TEST"}
    )
    orch.client.api.get_order_book = MagicMock(  # type: ignore[method-assign]
        return_value=[
            {
                "norenordno": "ORD1001",
                "exchordid": "EX9001",
                "norentm": "10:15:02",
                "exch": "NFO",
                "tsym": "NIFTY01DEC26C25750",
                "trantype": "B",
                "s_prdt_ali": "NRML",
                "prctyp": "LMT",
                "qty": "65",
                "fillshares": "0",
                "prc": "210.50",
                "trgprc": "0",
                "status": "OPEN",
                "ordersource": "API",
                "remarks": "ALGO_TEST_2026",
            }
        ]
    )
    orch.client.api.get_trade_book = MagicMock(  # type: ignore[method-assign]
        return_value=[
            {
                "flid": "FL5001",
                "norenordno": "ORD1001",
                "exchordid": "EX9001",
                "fltm": "10:15:03",
                "exch": "NFO",
                "tsym": "NIFTY01DEC26C25750",
                "trantype": "B",
                "s_prdt_ali": "NRML",
                "flqty": "65",
                "flprc": "210.00",
                "ordersource": "API",
                "remarks": "ALGO_TEST_2026",
            }
        ]
    )
    orch.client.api.get_positions = MagicMock(  # type: ignore[method-assign]
        return_value=[
            {
                "exch": "NFO",
                "tsym": "NIFTY01DEC26C25750",
                "s_prdt_ali": "NRML",
                "netqty": "65",
                "daybuyqty": "65",
                "daysellqty": "0",
                "netavgprc": "210.00",
                "daybuyavgprc": "210.00",
                "daysellavgprc": "0.00",
                "lp": "225.00",
                "rpnl": "0.00",
                "urmtom": "975.00",
            }
        ]
    )
    orch.client.api.get_holdings = MagicMock(  # type: ignore[method-assign]
        return_value=[{"exch_tsym": [{"exch": "NSE", "tsym": "INFY-EQ"}], "holdqty": "10", "upldprc": "1500.00"}]
    )

    res1 = orch.sync_live_broker_archive(trigger_event="TEST_SYNC_1", force_refresh=True, sync=True)
    assert res1["stored"] is True
    assert res1["orders"] == 1
    assert res1["trades"] == 1
    assert res1["positions"] == 1
    assert res1["holdings"] == 1

    # Second sync with updated order status -> upserts without creating duplicate order row
    orch.client.api.get_order_book.return_value[0]["status"] = "COMPLETE"
    orch.client.api.get_order_book.return_value[0]["fillshares"] = "65"
    res2 = orch.sync_live_broker_archive(trigger_event="TEST_SYNC_2", force_refresh=True, sync=True)
    assert res2["stored"] is True

    archive = orch.broker_archive.query_archive()
    assert archive["ok"] is True
    assert archive["summary"]["total_snapshots"] == 2
    assert archive["summary"]["total_orders"] == 1
    assert archive["summary"]["total_trades"] == 1
    assert archive["summary"]["total_positions"] == 1
    assert archive["summary"]["total_unrealized_pnl"] == 975.0
    assert archive["orders"][0]["status"] == "COMPLETE"
    assert archive["orders"][0]["fillshares"] == 65
    assert "NIFTY01DEC26C25750" in archive["summary"]["distinct_symbols"]
    assert "125000.00" in archive["snapshots"][0]["raw_limits_json"]

    # Query via HTTP route handler
    api_archive_resp = app.state.handlers["api_broker_archive"]()
    assert api_archive_resp.status_code == 200
    api_data = json.loads(api_archive_resp.body.decode("utf-8"))
    assert api_data["summary"]["total_orders"] == 1

    # Verify PAPER mode does NOT trigger LIVE broker archival
    assert orch.toggle_mode(force_clear_paper=True)[0] is True
    res_paper = orch.sync_live_broker_archive(trigger_event="SHOULD_SKIP", force_refresh=False, sync=True)
    assert res_paper["stored"] is False
    assert res_paper["reason"] == "not_live_mode"







def test_strategy_gates_and_timings_update_and_persist(tmp_path: Path) -> None:
    import json as _json
    from ui.dashboard import StrategyConfigRequest

    s1 = _make_settings(tmp_path, use_supertrend_filter=True)
    orch1 = TradingSystemOrchestrator(settings=s1)
    app = create_app(orch1)
    handlers = app.state.handlers

    res_get = handlers["api_get_strategy_config"]()
    cfg0 = _json.loads(res_get.body.decode("utf-8"))["strategy_config"]
    assert cfg0["orb_window_minutes"] == 30
    assert cfg0["rsi_bull_threshold"] == 60.0
    assert cfg0["use_supertrend_filter"] is True

    # Invalid orb_window_minutes must still be rejected cleanly
    bad_res = handlers["api_set_strategy_config"](StrategyConfigRequest(orb_window_minutes=20))
    bad_body = _json.loads(bad_res.body.decode("utf-8"))
    assert bad_body["ok"] is False

    # Update full set of strategy gates and timings
    req = StrategyConfigRequest(
        orb_start_time="09:15",
        orb_window_minutes=15,
        entry_start_time="09:30",
        entry_cutoff_time="15:00",
        nifty_htf_entry_start_time="09:30",
        auto_squareoff_time="15:20",
        min_india_vix=11.0,
        min_orb_range_pct=0.15,
        max_orb_range_pct=1.10,
        rsi_bull_threshold=55.0,
        rsi_bear_threshold=45.0,
        daily_bias_filter=True,
        use_ema_filter=False,
        min_candle_body_ratio=0.30,
        require_vwap_slope=True,
        min_vwap_slope_pct=0.02,
        use_supertrend_filter=False,
        supertrend_period=7,
        supertrend_multiplier=2.5,
        nifty_use_htf_swing_hybrid=True,
        nifty_use_ema_body_filter=True,
        nifty_htf_swing_len=3,
        nifty_htf_break_buf_atr=0.15,
        nifty_htf_stop_atr_mult=0.6,
        nifty_htf_opt_sl_cap=40.0,
        nifty_htf_max_trades_per_day=3,
        max_trades_per_day=6,
        max_weekly_losses=3,
        tuesday_expiry_boost=False,
        banknifty_be_pyramiding=False,
    )
    res_set = handlers["api_set_strategy_config"](req)
    body = _json.loads(res_set.body.decode("utf-8"))
    assert body["ok"] is True
    cfg1 = body["strategy_config"]
    assert cfg1["orb_window_minutes"] == 15
    assert cfg1["entry_start_time"] == "09:30"
    assert cfg1["entry_cutoff_time"] == "15:00"
    assert cfg1["rsi_bull_threshold"] == 55.0
    assert cfg1["rsi_bear_threshold"] == 45.0
    assert cfg1["use_supertrend_filter"] is False
    assert cfg1["supertrend_period"] == 7
    assert cfg1["supertrend_multiplier"] == 2.5
    assert cfg1["max_trades_per_day"] == 6
    assert body["snapshot"]["strategy_config"]["entry_cutoff_time"] == "15:00"

    # Restart orchestrator on same data dir and verify strategy gates & timings persisted
    s2 = _make_settings(tmp_path, use_supertrend_filter=True)
    orch2 = TradingSystemOrchestrator(settings=s2)
    restored = orch2.get_strategy_config()
    assert restored["orb_window_minutes"] == 15
    assert restored["entry_start_time"] == "09:30"
    assert restored["entry_cutoff_time"] == "15:00"
    assert restored["rsi_bull_threshold"] == 55.0
    assert restored["use_supertrend_filter"] is False
    assert restored["supertrend_period"] == 7
    assert restored["max_trades_per_day"] == 6
    assert restored["tuesday_expiry_boost"] is False


def test_backtest_0930_to_1500_runner_and_api(tmp_path: Path, monkeypatch: Any) -> None:
    import json as _json
    from engine.candle_builder import Candle
    from scripts.update_backtest_data import run_nf_bnf_sequential_backtest
    from ui.dashboard import BacktestRunRequest

    # Build deterministic 2-day 5m synthetic candles (Day 1 warmup + Day 2 breakout in 09:30..15:00)
    nf_candles: list[Candle] = []
    bnf_candles: list[Candle] = []
    d1 = date(2026, 6, 15)
    d2 = date(2026, 6, 16)
    for day_idx, d in enumerate((d1, d2)):
        t_cur = _ist_dt(d.year, d.month, d.day, 9, 15)
        t_end = _ist_dt(d.year, d.month, d.day, 15, 25)
        bar_n = 0
        while t_cur <= t_end:
            nf_px = 25000.0 + bar_n * (0.5 if day_idx == 0 else (3.5 if bar_n >= 3 else 0.5))
            bnf_px = 60000.0 + bar_n * (1.5 if day_idx == 0 else (18.0 if bar_n >= 3 else 2.0))
            nf_candles.append(
                Candle(
                    timestamp=t_cur,
                    open=nf_px - 4.0,
                    high=nf_px + 25.0,
                    low=nf_px - 25.0,
                    close=nf_px + (12.0 if (day_idx == 1 and bar_n >= 3) else 0.0),
                    volume=100000.0,
                    is_closed=True,
                )
            )
            bnf_candles.append(
                Candle(
                    timestamp=t_cur,
                    open=bnf_px - 10.0,
                    high=bnf_px + 80.0,
                    low=bnf_px - 80.0,
                    close=bnf_px + (35.0 if (day_idx == 1 and bar_n >= 3) else 0.0),
                    volume=100000.0,
                    is_closed=True,
                )
            )
            t_cur += timedelta(minutes=5)
            bar_n += 1

    # Engine defaults to 09:30 - 15:00 IST with 15m ORB
    trades = run_nf_bnf_sequential_backtest(
        {"NIFTY": nf_candles, "BANKNIFTY": bnf_candles},
        entry_start_time="09:30",
        entry_cutoff_time="15:00",
        orb_window_minutes=15,
        min_orb_range_pct=0.05,
        max_orb_range_pct=2.0,
        rsi_bull_threshold=45.0,
        use_supertrend_filter=False,
        use_ema_filter=False,
        min_candle_body_ratio=0.0,
    )
    assert isinstance(trades, list)
    for t in trades:
        assert "09:30" <= t["in_t"] <= "15:00"

    # API runner + trades endpoint + synced mobile UI checks
    orch = TradingSystemOrchestrator(settings=_make_settings(tmp_path))
    app = create_app(orch)
    handlers = app.state.handlers

    import scripts.update_backtest_data as ubd
    monkeypatch.setattr(ubd, "load_candles_from_cache", lambda idx: nf_candles if idx == "NIFTY" else bnf_candles)
    monkeypatch.setattr(ubd, "load_vix_map", lambda: {})

    run_resp = handlers["api_run_backtest"](
        BacktestRunRequest(
            entry_start_time="09:30",
            entry_cutoff_time="15:00",
            orb_window_minutes=15,
            use_live_gates=False,
            save=False,
            min_orb_range_pct=0.05,
            max_orb_range_pct=2.0,
            rsi_bull_threshold=45.0,
            use_supertrend_filter=False,
            use_ema_filter=False,
            min_candle_body_ratio=0.0,
        )
    )
    run_body = _json.loads(run_resp.body.decode("utf-8"))
    assert run_body["ok"] is True
    assert run_body["meta"]["entry_start_time"] == "09:30"
    assert run_body["meta"]["entry_cutoff_time"] == "15:00"
    assert run_body["meta"]["orb_window_minutes"] == 15

    bt_get = _json.loads(handlers["api_backtest_trades"]().body.decode("utf-8"))
    assert bt_get["ok"] is True
    assert bt_get["meta"].get("entry_start_time") == "09:30"
    assert bt_get["meta"].get("entry_cutoff_time") == "15:00"

    mob_html = (Path(__file__).resolve().parent.parent / "mobile" / "www" / "index.html").read_text(encoding="utf-8")
    assert "sheet-backtest" in mob_html
    assert "m-pill-backtest" in mob_html
    assert "ms-rsi-bull" in mob_html


def test_gann_box_5m_strategy_atm_protection_and_persist(tmp_path: Path) -> None:
    import json as _json
    from engine.candle_builder import Candle
    from ui.dashboard import StrategyConfigRequest

    s1 = _make_settings(
        tmp_path,
        strategy_profile="GANN_BOX_5M",
        gann_box_mode="BREAKOUT",
        gann_confirm_candles=1,
        gann_warmup_minutes=15,
        gann_use_htf_view_protection=True,
        use_supertrend_filter=False,
        entry_start_time=time(9, 30, 0),
        entry_cutoff_time=time(15, 0, 0),
    )
    orch1 = TradingSystemOrchestrator(settings=s1)
    app = create_app(orch1)
    handlers = app.state.handlers

    # Build Day 1 bars forming a 15m swing high near 25080 and swing low near 24920
    d1 = date(2026, 6, 15)
    d2 = date(2026, 6, 16)
    history: list[Candle] = []
    # 21 bars (5 x 15m bars -> clearly establishes a 15m pivot high > 25080 and pivot low ~24920)
    pattern = [
        25000, 25010, 25020,   # 09:15 15m: C=25020
        24990, 24950, 24930,   # 09:30 15m: low 24920
        25010, 25050, 25080,   # 09:45 15m: high 25090 (swing high)
        25040, 25010, 24990,   # 10:00 15m
        24980, 24960, 24940,   # 10:15 15m: C=24940 (< 24990, keeps bearish/neutral bias)
        24970, 24965, 24950,   # 10:30 15m
        24990, 25000, 25005,   # 10:45 15m: inside range [24920, 25090]
    ]
    t_cur = _ist_dt(d1.year, d1.month, d1.day, 9, 15)
    for px in pattern:
        history.append(
            Candle(
                timestamp=t_cur,
                open=px - 5.0,
                high=px + 10.0,
                low=px - 10.0,
                close=float(px),
                volume=100000,
                is_closed=True,
            )
        )
        t_cur += timedelta(minutes=5)

    # Day 2 1st 5-minute candle (09:15): VAH=25020, VAL=24980, MID=25000
    c_open = Candle(timestamp=_ist_dt(2026, 6, 16, 9, 15), open=24995.0, high=25020.0, low=24980.0, close=25005.0, volume=120000, is_closed=True)
    sig0 = orch1.strategy.evaluate_candle_close("NIFTY", c_open, history, india_vix=15.0)
    assert sig0 is None
    st_nf = orch1.strategy.get_state("NIFTY")
    assert st_nf.gann_vah == 25020.0
    assert st_nf.gann_val == 24980.0
    assert st_nf.gann_mid == 25000.0
    history.append(c_open)

    # Warmup (< 09:30): 09:20 and 09:25 closes above VAH are still skipped during warm-up (< 09:30)
    c_920 = Candle(timestamp=_ist_dt(2026, 6, 16, 9, 20), open=25005.0, high=25030.0, low=25000.0, close=25025.0, volume=100000, is_closed=True)
    assert orch1.strategy.evaluate_candle_close("NIFTY", c_920, history, india_vix=15.0) is None
    history.append(c_920)

    # Pull back inside box at 09:25 so run resets
    c_925 = Candle(timestamp=_ist_dt(2026, 6, 16, 9, 25), open=25015.0, high=25020.0, low=25000.0, close=25010.0, volume=100000, is_closed=True)
    assert orch1.strategy.evaluate_candle_close("NIFTY", c_925, history, india_vix=15.0) is None
    history.append(c_925)

    # 09:30 bar closes above VAH (25035) AND below HTF red (25090), so 1st close does not fire (confirmN=1)
    c_930 = Candle(timestamp=_ist_dt(2026, 6, 16, 9, 30), open=25010.0, high=25040.0, low=25010.0, close=25035.0, volume=100000, is_closed=True)
    assert orch1.strategy.evaluate_candle_close("NIFTY", c_930, history, india_vix=15.0) is None
    assert orch1.strategy.get_state("NIFTY").gann_up_run == 1
    history.append(c_930)

    # 09:35 bar closes at 25045 (> VAH 25020 -> up_run == 2, EXCEPT still < HTF red 25090) -> BLOCKED by ATM HTF View Protection!
    c_935 = Candle(timestamp=_ist_dt(2026, 6, 16, 9, 35), open=25035.0, high=25050.0, low=25030.0, close=25045.0, volume=100000, is_closed=True)
    sig_blocked = orch1.strategy.evaluate_candle_close("NIFTY", c_935, history, india_vix=15.0)
    assert sig_blocked is None
    history.append(c_935)

    # Pull back inside box at 09:40, then break cleanly above BOTH VAH (25020) and HTF Red (25090) on 2 consecutive bars (09:45 & 09:50)
    c_940 = Candle(timestamp=_ist_dt(2026, 6, 16, 9, 40), open=25020.0, high=25022.0, low=25005.0, close=25012.0, volume=100000, is_closed=True)
    orch1.strategy.evaluate_candle_close("NIFTY", c_940, history, india_vix=15.0)
    history.append(c_940)

    c_945 = Candle(timestamp=_ist_dt(2026, 6, 16, 9, 45), open=25015.0, high=25105.0, low=25015.0, close=25100.0, volume=120000, is_closed=True)
    assert orch1.strategy.evaluate_candle_close("NIFTY", c_945, history, india_vix=15.0) is None  # 1st close (confirmN=1 awaits 2nd)
    history.append(c_945)

    c_950 = Candle(timestamp=_ist_dt(2026, 6, 16, 9, 50), open=25100.0, high=25120.0, low=25095.0, close=25115.0, volume=130000, is_closed=True)
    sig_ok = orch1.strategy.evaluate_candle_close("NIFTY", c_950, history, india_vix=15.0)
    assert sig_ok is not None
    assert sig_ok.strategy_mode == "GANN_BOX_5M"
    assert sig_ok.signal_type == "CE"
    assert sig_ok.spot_sl_price is not None and sig_ok.spot_sl_price <= 25000.0

    # Verify ATM Protection Panel in snapshot
    orch1.client.update_ltp("NSE|26000", 25115.0)
    orch1.client.update_ltp("NSE|26009", 60120.0)
    snap = _json.loads(handlers["api_status"]().body.decode("utf-8"))
    assert snap["strategy_profile"] == "GANN_BOX_5M"
    ap = snap["atm_protection_panel"]
    assert ap["protection_enabled"] is True
    assert ap["indices"]["NIFTY"]["atm_strike"] == 25100
    assert ap["indices"]["NIFTY"]["htf_view"] == 1
    assert ap["indices"]["NIFTY"]["recommended_side"] == "CE"
    assert "BUY " in ap["indices"]["NIFTY"]["recommended_label"] and "CE (~₹200)" in ap["indices"]["NIFTY"]["recommended_label"]
    assert ap["indices"]["BANKNIFTY"]["atm_strike"] == 60100

    # Switch profile & persist across restart
    set_res = handlers["api_set_strategy_config"](
        StrategyConfigRequest(
            strategy_profile="GANN_BOX_5M",
            gann_box_mode="BOUNCE",
            gann_confirm_candles=2,
            gann_hold_candles=3,
            gann_warmup_minutes=20,
            gann_use_htf_view_protection=False,
            gann_stop_atr_mult=0.75,
        )
    )
    set_body = _json.loads(set_res.body.decode("utf-8"))
    assert set_body["ok"] is True
    assert set_body["strategy_config"]["gann_box_mode"] == "BOUNCE"
    assert set_body["strategy_config"]["gann_use_htf_view_protection"] is False

    orch2 = TradingSystemOrchestrator(settings=_make_settings(tmp_path))
    restored = orch2.get_strategy_config()
    assert restored["strategy_profile"] == "GANN_BOX_5M"
    assert restored["gann_box_mode"] == "BOUNCE"
    assert restored["gann_confirm_candles"] == 2
    assert restored["gann_hold_candles"] == 3
    assert restored["gann_warmup_minutes"] == 20
    assert restored["gann_use_htf_view_protection"] is False
    assert restored["gann_stop_atr_mult"] == 0.75


def test_gann_box_5m_backtest_runner_and_pine_script(tmp_path: Path, monkeypatch: Any) -> None:
    import json as _json
    from engine.candle_builder import Candle
    from scripts.update_backtest_data import run_nf_bnf_sequential_backtest
    from ui.dashboard import BacktestRunRequest

    nf_candles: list[Candle] = []
    bnf_candles: list[Candle] = []
    for day_idx, d in enumerate((date(2026, 6, 15), date(2026, 6, 16))):
        t_cur = _ist_dt(d.year, d.month, d.day, 9, 15)
        t_end = _ist_dt(d.year, d.month, d.day, 15, 25)
        bar_n = 0
        while t_cur <= t_end:
            nf_px = 25000.0 + bar_n * (0.2 if day_idx == 0 else (3.0 if bar_n >= 3 else 0.2))
            bnf_px = 60000.0 + bar_n * (0.5 if day_idx == 0 else (12.0 if bar_n >= 3 else 0.5))
            nf_candles.append(Candle(timestamp=t_cur, open=nf_px - 3.0, high=nf_px + 12.0, low=nf_px - 12.0, close=nf_px + 4.0, volume=100000, is_closed=True))
            bnf_candles.append(Candle(timestamp=t_cur, open=bnf_px - 6.0, high=bnf_px + 30.0, low=bnf_px - 30.0, close=bnf_px + 10.0, volume=100000, is_closed=True))
            t_cur += timedelta(minutes=5)
            bar_n += 1

    trades = run_nf_bnf_sequential_backtest(
        {"NIFTY": nf_candles, "BANKNIFTY": bnf_candles},
        entry_start_time="09:30",
        entry_cutoff_time="15:00",
        strategy_profile="GANN_BOX_5M",
        gann_box_mode="BREAKOUT",
        gann_confirm_candles=1,
        gann_warmup_minutes=15,
        gann_use_htf_view_protection=True,
        use_supertrend_filter=False,
    )
    assert isinstance(trades, list)
    for t in trades:
        assert "09:30" <= t["in_t"] <= "15:00"

    orch = TradingSystemOrchestrator(settings=_make_settings(tmp_path))
    app = create_app(orch)
    import scripts.update_backtest_data as ubd
    monkeypatch.setattr(ubd, "load_candles_from_cache", lambda idx: nf_candles if idx == "NIFTY" else bnf_candles)
    monkeypatch.setattr(ubd, "load_vix_map", lambda: {})

    resp = app.state.handlers["api_run_backtest"](
        BacktestRunRequest(
            strategy_profile="GANN_BOX_5M",
            entry_start_time="09:30",
            entry_cutoff_time="15:00",
            orb_window_minutes=5,
            use_live_gates=False,
            save=False,
        )
    )
    body = _json.loads(resp.body.decode("utf-8"))
    assert body["ok"] is True
    assert body["meta"]["strategy_profile"] == "GANN_BOX_5M"

    root = Path(__file__).resolve().parent.parent
    pine_src = (root / "scripts" / "nifty_banknifty_gann_box_v6.pine").read_text(encoding="utf-8")
    assert "//@version=6" in pine_src
    assert "NSE:NIFTY" in pine_src and "NSE:BANKNIFTY" in pine_src
    assert "idxAgree" in pine_src and "useViewProtect" in pine_src and "ATM PROTECTION" in pine_src

    mob_html = (root / "mobile" / "www" / "index.html").read_text(encoding="utf-8")
    assert "m-atm-panel" in mob_html
    assert "ms-strat-profile" in mob_html
    assert "m-bt-strategy" in mob_html


def test_banknifty_enters_on_1m_check_while_nifty_active_and_day_open_today(tmp_path: Path) -> None:
    """Verify BANKNIFTY enters immediately on 1-minute check while NIFTY has an active order,
    and daily_bias_filter compares against TODAY's 09:15 open rather than 7-day-old backfill."""
    from engine.candle_builder import Candle

    settings = _make_settings(
        tmp_path,
        mode="PAPER",
        orb_window_minutes=15,
        orb_end_time=time(9, 30, 0),
        daily_bias_filter=True,
        use_ema_filter=False,
        min_candle_body_ratio=0.40,
        use_supertrend_filter=False,
        allow_concurrent_indices=True,
        enable_nifty_trading=True,
        enable_banknifty_trading=True,
    )
    orch = TradingSystemOrchestrator(settings=settings)
    orch.client.ws_connected = True
    orch.client.last_tick_monotonic = 9999999999.0
    orch.client.update_ltp("NSE|26017", 15.0)
    orch.client.update_ltp("NSE|26000", 25300.0)

    # 1. Open an active NIFTY order first
    ok_nf, _, _ = orch.trigger_auto_order("NIFTY", signal_type="CE")
    assert ok_nf is True
    assert "NIFTY" in orch.risk_manager.positions

    # 2. Seed 7-day-old BANKNIFTY bars with a HIGHER open (55000) than today's breakout (51700),
    # plus today's 09:15 open at 51400 -> ORH 51550
    bnf_builder = orch.candle_builders["BANKNIFTY"]
    candles: List[Candle] = []
    old_day = _ist_dt(2026, 11, 18, 9, 15, 0)
    candles.append(Candle(timestamp=old_day, open=52500.0, high=52550.0, low=51180.0, close=51200.0, volume=1000, is_closed=True))
    prev_day = _ist_dt(2026, 11, 24, 14, 25, 0)
    for k in range(12):
        ts = prev_day + timedelta(minutes=k * 5)
        px = 51200.0 + (k * 10.0)
        candles.append(Candle(timestamp=ts, open=px - 4.0, high=px + 8.0, low=px - 8.0, close=px + 4.0, volume=1000, is_closed=True))

    start_today = _ist_dt(2026, 11, 25, 9, 15, 0)
    for i in range(9):
        ts = start_today + timedelta(minutes=i * 5)
        px = 51400.0 + (i * 15.0)
        hi = 51550.0 if i < 3 else (px + 10.0)
        lo = 51400.0 if i < 3 else (px - 10.0)
        candles.append(Candle(timestamp=ts, open=px, high=hi, low=lo, close=px + 5.0, volume=1000, is_closed=True))
    bnf_builder.seed_candles(candles)
    orch.strategy.lock_opening_range("BANKNIFTY", bnf_builder.get_candles(), session_date=date(2026, 11, 25))
    assert orch.strategy.get_state("BANKNIFTY").is_locked is True

    # 3. Inject 1-minute live breakout tick via client LTP (simulating live spot above ORH, VWAP, RSI > 60)
    #    with a low body-ratio wick on forming bar so only 1m live check catches it before 5m close.
    bnf_builder.on_tick(51680.0, tick_time=_ist_dt(2026, 11, 25, 10, 5, 10), volume=500)
    bnf_builder.on_tick(51620.0, tick_time=_ist_dt(2026, 11, 25, 10, 5, 25), volume=200)
    orch.client.update_ltp("NSE|26009", 51695.0)

    res = orch.run_minute_signal_check(now_ist=_ist_dt(2026, 11, 25, 10, 6, 0))
    assert "BANKNIFTY" in res["triggered"]
    assert "BANKNIFTY" in orch.risk_manager.positions
    assert len(orch.risk_manager.positions) == 2

    # 4. Also verify GANN_BOX_5M fires immediately on 1-minute live check when confirmN=1 has 1 prior closed bar > VAH
    s_gann = _make_settings(
        tmp_path / "gann",
        mode="PAPER",
        strategy_profile="GANN_BOX_5M",
        gann_box_mode="BREAKOUT",
        gann_confirm_candles=1,
        gann_warmup_minutes=15,
        gann_use_htf_view_protection=False,
        use_supertrend_filter=False,
        entry_start_time=time(9, 30, 0),
        entry_cutoff_time=time(15, 0, 0),
    )
    orch_g = TradingSystemOrchestrator(settings=s_gann)
    hist_g = [
        Candle(timestamp=_ist_dt(2026, 11, 25, 9, 15), open=25000.0, high=25020.0, low=24980.0, close=25005.0, volume=1000, is_closed=True),
        Candle(timestamp=_ist_dt(2026, 11, 25, 9, 25), open=25005.0, high=25018.0, low=24995.0, close=25010.0, volume=1000, is_closed=True),
        Candle(timestamp=_ist_dt(2026, 11, 25, 9, 30), open=25015.0, high=25040.0, low=25010.0, close=25035.0, volume=1000, is_closed=True),
    ]
    forming_g = Candle(timestamp=_ist_dt(2026, 11, 25, 9, 35), open=25035.0, high=25048.0, low=25032.0, close=25046.0, volume=500, is_closed=False)
    sig_g = orch_g.strategy.evaluate_live_1m_check(
        "NIFTY",
        hist_g + [forming_g],
        india_vix=15.0,
        current_time_ist=_ist_dt(2026, 11, 25, 9, 36, 0),
    )
    assert sig_g is not None
    assert sig_g.strategy_mode == "GANN_BOX_5M"
    assert sig_g.signal_type == "CE"


def test_eod_report_sends_csv_document_to_telegram(tmp_path: Path, monkeypatch) -> None:
    """Verify TelegramNotifier uploads EOD trades CSV via sendDocument (with text fallback),
    run_eod_report dispatches the CSV attachment, and POST /api/telegram/send-eod-csv works."""
    from fastapi.testclient import TestClient

    from database.connection import get_db
    from engine.risk_manager import TradeRecord
    from utils.notifier import TelegramNotifier

    calls: List[Dict[str, Any]] = []

    class _FakeResp:
        def __init__(self, status_code: int, text: str = '{"ok":true}') -> None:
            self.status_code = status_code
            self.text = text

    doc_status = {"code": 200}

    def _fake_post(url: str, data=None, json=None, files=None, timeout=None):
        uploaded = None
        if files and "document" in files:
            doc_name, fh, mime = files["document"]
            uploaded = (doc_name, fh.read(), mime)
        calls.append({"url": url, "data": data, "json": json, "uploaded": uploaded, "timeout": timeout})
        if url.endswith("/sendDocument"):
            return _FakeResp(doc_status["code"], '{"ok":false}' if doc_status["code"] != 200 else '{"ok":true}')
        return _FakeResp(200)

    monkeypatch.setattr("utils.notifier.requests.post", _fake_post)

    # 1. Direct send_document_sync uploads multipart CSV document + caption
    sample_csv = tmp_path / "sample_trades.csv"
    sample_csv.write_text("trade_id,net_pnl\nT1,2500.0\n", encoding="utf-8")
    notifier = TelegramNotifier(bot_token="12345:TESTTOKEN", chat_id="987654")
    try:
        ok = notifier.send_document_sync(sample_csv, caption="<b>Daily CSV</b>")
        assert ok is True
        assert len(calls) == 1
        assert calls[0]["url"] == "https://api.telegram.org/bot12345:TESTTOKEN/sendDocument"
        assert calls[0]["data"]["chat_id"] == "987654"
        assert calls[0]["data"]["parse_mode"] == "HTML"
        assert calls[0]["data"]["caption"] == "<b>Daily CSV</b>"
        assert calls[0]["uploaded"][0] == "sample_trades.csv"
        assert b"T1,2500.0" in calls[0]["uploaded"][1]
        assert "csv" in calls[0]["uploaded"][2]

        # 2. HTTP 500 on sendDocument with fallback_to_text=True falls back to sendMessage
        calls.clear()
        doc_status["code"] = 500
        ok_fail = notifier.send_document_sync(sample_csv, caption="<b>Fallback Caption</b>", fallback_to_text=True)
        assert ok_fail is False
        assert len(calls) == 2
        assert calls[0]["url"].endswith("/sendDocument")
        assert calls[1]["url"].endswith("/sendMessage")
        assert calls[1]["json"]["text"] == "<b>Fallback Caption</b>"
    finally:
        notifier.stop()

    # 3. Orchestrator.run_eod_report exports trades CSV and enqueues send_document_async
    doc_status["code"] = 200
    calls.clear()
    settings = _make_settings(
        tmp_path / "orch",
        mode="PAPER",
        telegram_bot_token="99999:ORCHTOKEN",
        telegram_chat_id="555111",
    )
    orch = TradingSystemOrchestrator(settings=settings)
    try:
        orch.risk_manager.completed_trades.append(
            TradeRecord(
                trade_id="T-EOD-1",
                date=datetime.now(IST).strftime("%Y-%m-%d"),
                index_name="NIFTY",
                tradingsymbol="NIFTY01DEC26C25300",
                signal_type="CE",
                quantity=130,
                entry_time="10:05:00",
                entry_price=120.0,
                exit_time="11:30:00",
                exit_price=145.0,
                gross_pnl=3250.0,
                charges_est=0.0,
                net_pnl=3250.0,
                exit_reason="SUPERTREND_TRAIL",
                mode="PAPER",
            )
        )
        queued_docs: List[Dict[str, Any]] = []
        monkeypatch.setattr(
            orch.notifier,
            "send_document_async",
            lambda file_path, caption="", filename=None: queued_docs.append(
                {"path": Path(file_path), "caption": caption, "filename": filename}
            ),
        )
        exported_path = orch.run_eod_report()
        assert exported_path.exists()
        assert exported_path.name.startswith("trades_") and exported_path.suffix == ".csv"
        assert len(queued_docs) == 1
        assert queued_docs[0]["path"] == exported_path
        assert queued_docs[0]["filename"] == exported_path.name
        assert "1W / 0L" in queued_docs[0]["caption"]
        assert "NIFTY01DEC26C25300" in exported_path.read_text(encoding="utf-8")

        # 4. POST /api/telegram/send-eod-csv uploads the CSV document synchronously via endpoint
        calls.clear()
        app = create_app(orch)
        app.dependency_overrides[get_db] = lambda: None
        with TestClient(app) as client:
            resp = client.post("/api/telegram/send-eod-csv")
        assert resp.status_code == 200
        body = resp.json()
        assert body["ok"] is True
        assert exported_path.name in body["message"]
        assert len(calls) == 1
        assert calls[0]["url"] == "https://api.telegram.org/bot99999:ORCHTOKEN/sendDocument"
        assert calls[0]["uploaded"][0] == exported_path.name
        assert b"NIFTY01DEC26C25300" in calls[0]["uploaded"][1]
    finally:
        orch.notifier.stop()


def test_option_quote_rejects_spot_price_leak_and_dashboard_refresh(tmp_path: Path, monkeypatch) -> None:
    """Verify option quotes/ticks reject underlying spot-price leaks, 1-lot T1 closes cleanly,
    POST /api/dashboard/refresh works, and Desktop/Mobile UIs expose Refresh buttons."""
    from fastapi.testclient import TestClient

    from broker.instrument_mapper import InstrumentContract
    from broker.shoonya_client import is_sane_option_ltp
    from database.connection import get_db

    # 1. Option LTP sanity bounds
    assert is_sane_option_ltp(1411.0, strike=63800, option_type="CE", spot_price=63920.7) is True
    assert is_sane_option_ltp(130.0, strike=25250, option_type="CE", spot_price=25300.0) is True
    assert is_sane_option_ltp(63973.7, strike=63800, option_type="CE", spot_price=63973.7) is False
    assert is_sane_option_ltp(64019.4, strike=63900, option_type="CE", spot_price=64013.25) is False
    assert is_sane_option_ltp(25850.0, strike=25800, option_type="CE", spot_price=25850.0) is False

    # 2. ShoonyaClient.get_quotes rejects mismatched identity and succeeds on retry
    raw_api = MagicMock()
    raw_api.get_quotes.side_effect = [
        {"stat": "Ok", "exch": "NSE", "token": "26009", "tsym": "NIFTY BANK", "lp": "64019.40"},
        {"stat": "Ok", "exch": "NFO", "token": "59953", "tsym": "BANKNIFTY29DEC26C63900", "lp": "1368.85"},
    ]
    client = ShoonyaClient(_make_settings(tmp_path / "qtest", mode="PAPER"), raw_api=raw_api)
    q_ok = client.get_quotes("NFO", "59953", expected_tsym="BANKNIFTY29DEC26C63900")
    assert q_ok.get("lp") == "1368.85"
    assert raw_api.get_quotes.call_count == 2

    raw_api.get_quotes.reset_mock()
    raw_api.get_quotes.side_effect = [
        {"stat": "Ok", "exch": "NSE", "token": "26009", "tsym": "NIFTY BANK", "lp": "64019.40"},
        {"stat": "Ok", "exch": "NSE", "token": "26009", "tsym": "NIFTY BANK", "lp": "64019.40"},
    ]
    q_bad = client.get_quotes("NFO", "59953", expected_tsym="BANKNIFTY29DEC26C63900")
    assert q_bad == {}

    # 3. execute_entry rejects spot-leaked REST quote in LIVE mode (does not enter at 64020.40)
    live_raw = MagicMock()
    live_raw.get_quotes.return_value = {
        "stat": "Ok",
        "exch": "NFO",
        "token": "59953",
        "tsym": "BANKNIFTY29DEC26C63900",
        "lp": "64019.40",
    }
    live_settings = _make_settings(tmp_path / "live", mode="LIVE")
    live_client = ShoonyaClient(live_settings, raw_api=live_raw)
    live_client.update_ltp("NSE|26009", 64013.25)
    live_mapper = InstrumentMapper(live_client)
    exp = get_target_expiry("BANKNIFTY", ref_date=date(2026, 11, 30))
    live_mapper._resolved_expiries["BANKNIFTY"] = exp
    live_mapper._contracts[("BANKNIFTY", exp, "CE", 63900)] = InstrumentContract(
        index_name="BANKNIFTY",
        tradingsymbol="BANKNIFTY29DEC26C63900",
        token="59953",
        exchange="NFO",
        lot_size=30,
        strike=63900,
        option_type="CE",
        expiry=exp,
    )
    live_rm = RiskManager(live_settings, live_client, live_mapper)
    sig_bad = ORBSignal(
        index_name="BANKNIFTY",
        signal_type="CE",
        candle_time=_ist_dt(2026, 11, 30, 9, 36, 0),
        spot_close=64013.25,
        orh=63900.80,
        orl=63528.05,
        vwap=63864.09,
        rsi=80.2,
        india_vix=15.89,
    )
    assert live_rm.execute_entry(sig_bad, lots=1) is None
    live_raw.place_order.assert_not_called()

    # 4. on_option_tick ignores spot-leaked tick (63973.70) and 1-lot Target 1 closes cleanly
    p_settings = _make_settings(tmp_path / "paper", mode="PAPER")
    p_client = ShoonyaClient(p_settings)
    p_client.update_ltp("NSE|26009", 63973.70)
    p_mapper = InstrumentMapper(p_client)
    p_mapper._resolved_expiries["BANKNIFTY"] = exp
    p_mapper._contracts[("BANKNIFTY", exp, "CE", 63800)] = InstrumentContract(
        index_name="BANKNIFTY",
        tradingsymbol="BANKNIFTY29DEC26C63800",
        token="59951",
        exchange="NFO",
        lot_size=30,
        strike=63800,
        option_type="CE",
        expiry=exp,
    )
    p_rm = RiskManager(p_settings, p_client, p_mapper)
    sig_good = ORBSignal(
        index_name="BANKNIFTY",
        signal_type="CE",
        candle_time=_ist_dt(2026, 11, 30, 9, 31, 0),
        spot_close=63920.70,
        orh=63900.80,
        orl=63528.05,
        vwap=63821.13,
        rsi=78.5,
        india_vix=15.89,
    )
    pos = p_rm.execute_entry(sig_good, option_ltp=1410.0, lots=1)
    assert pos is not None
    sl_oid = pos.sl_order_id
    entry_px = pos.entry_avg_price
    assert 1400.0 <= entry_px <= 1420.0

    # Spot-leaked tick must be ignored completely (no false Target 1 or Trailing SL)
    p_rm.on_option_tick("BANKNIFTY", 63973.70)
    assert "BANKNIFTY" in p_rm.positions
    assert len(p_rm.completed_trades) == 0
    assert p_rm.positions["BANKNIFTY"].last_ltp == 1410.0

    # Real Target 1 on 1-lot (30 qty) closes full position cleanly and cancels SL order
    t1_ltp = round(entry_px + 85.0, 2)
    p_client.update_ltp("NFO|59951", t1_ltp)
    p_rm.on_option_tick("BANKNIFTY", t1_ltp)
    assert "BANKNIFTY" not in p_rm.positions
    assert len(p_rm.completed_trades) == 1
    assert p_rm.completed_trades[0].exit_reason == "TARGET_1"
    assert p_rm.completed_trades[0].quantity == 30
    assert p_rm.completed_trades[0].exit_price < 2000.0
    if sl_oid:
        sl_state = p_client.get_order_status(sl_oid)
        assert sl_state and sl_state.get("status") == "CANCELED"

    # 5. POST /api/dashboard/refresh + Desktop & Mobile Refresh UI markers
    orch = TradingSystemOrchestrator(settings=_make_settings(tmp_path / "ui", mode="PAPER"))
    orch.client.update_ltp("NSE|26000", 25850.0)
    orch.client.update_ltp("NSE|26009", 63955.0)
    orch.client.update_ltp("NSE|26017", 15.8)
    app = create_app(orch)
    app.dependency_overrides[get_db] = lambda: None
    with TestClient(app) as client_api:
        resp = client_api.post("/api/dashboard/refresh")
    assert resp.status_code == 200
    body = resp.json()
    assert body["ok"] is True
    assert "snapshot" in body and "indices" in body["snapshot"]

    root = Path(__file__).resolve().parent.parent
    desk_html = (root / "ui" / "templates" / "index.html").read_text(encoding="utf-8")
    mob_html = (root / "ui" / "templates" / "mobile_app.html").read_text(encoding="utf-8")
    www_html = (root / "mobile" / "www" / "index.html").read_text(encoding="utf-8")
    assert "btn-hdr-refresh" in desk_html and "btn-rad-refresh" in desk_html
    assert "m-btn-refresh" in mob_html and "m-pill-refresh" in mob_html
    assert "m-btn-refresh" in www_html and "m-pill-refresh" in www_html


def test_premium_targeted_strike_selection_nifty_200_banknifty_600(tmp_path: Path) -> None:
    """Verify NIFTY targets ~₹200 and BANKNIFTY targets ~₹600 via live chain search & offline fallback."""
    from fastapi.testclient import TestClient
    from broker.instrument_mapper import InstrumentContract
    from database.connection import get_db

    # 1. Default target premiums in AppSettings
    default_settings = _make_settings(tmp_path / "def", mode="PAPER")
    assert default_settings.nifty_target_premium == 200.0
    assert default_settings.banknifty_target_premium == 600.0
    assert default_settings.get_target_premium("NIFTY") == 200.0
    assert default_settings.get_target_premium("BANKNIFTY") == 600.0

    # 2. Populate synthetic NFO option chains and monotonic live prices
    quote_book: Dict[str, Dict[str, Any]] = {}
    quote_calls = 0

    def fake_get_quotes(exchange: str, token: str, expected_tsym: str = "") -> Dict[str, Any]:
        nonlocal quote_calls
        quote_calls += 1
        return dict(quote_book.get(token, {}))

    client = ShoonyaClient(default_settings)
    client.get_quotes = fake_get_quotes  # type: ignore[method-assign]
    mapper = InstrumentMapper(client, settings=default_settings)

    nf_exp = get_target_expiry("NIFTY", ref_date=date(2026, 11, 30))
    bnf_exp = get_target_expiry("BANKNIFTY", ref_date=date(2026, 11, 30))
    mapper._resolved_expiries["NIFTY"] = nf_exp
    mapper._resolved_expiries["BANKNIFTY"] = bnf_exp

    def register_contract(idx: str, exp: date, opt: str, strike: int, lot_size: int, lp: float) -> None:
        tok = f"TOK_{idx}_{opt}_{strike}"
        tsym = f"{idx}{exp.strftime('%d%b%y').upper()}{'C' if opt == 'CE' else 'P'}{strike}"
        mapper._contracts[(idx, exp, opt, strike)] = InstrumentContract(
            index_name=idx,
            tradingsymbol=tsym,
            token=tok,
            exchange="NFO",
            lot_size=lot_size,
            strike=strike,
            option_type=opt,
            expiry=exp,
        )
        quote_book[tok] = {
            "stat": "Ok",
            "exch": "NFO",
            "token": tok,
            "tsym": tsym,
            "lp": f"{lp:.2f}",
        }

    for stk in range(25000, 26650, 50):
        ce_lp = max(5.0, round(135.0 + 0.67 * (25800 - stk) if stk <= 25800 else 135.0 * (0.88 ** ((stk - 25800) / 50.0)), 2))
        pe_lp = max(5.0, round(140.0 + 0.64 * (stk - 25800) if stk >= 25800 else 140.0 * (0.88 ** ((25800 - stk) / 50.0)), 2))
        register_contract("NIFTY", nf_exp, "CE", stk, 65, ce_lp)
        register_contract("NIFTY", nf_exp, "PE", stk, 65, pe_lp)

    for stk in range(62300, 65700, 100):
        ce_lp = max(
            10.0,
            round(
                1410.0 + 0.65 * (63900 - stk)
                if stk <= 63900
                else (
                    1410.0 - 80.5 * ((stk - 63900) / 100.0)
                    if stk <= 65400
                    else 200.0 * (0.85 ** ((stk - 65400) / 100.0))
                ),
                2,
            ),
        )
        pe_lp = max(
            10.0,
            round(
                1395.0 + 0.65 * (stk - 63900)
                if stk >= 63900
                else (
                    1395.0 - 80.0 * ((63900 - stk) / 100.0)
                    if stk >= 62300
                    else 115.0 * (0.85 ** ((62300 - stk) / 100.0))
                ),
                2,
            ),
        )
        register_contract("BANKNIFTY", bnf_exp, "CE", stk, 30, ce_lp)
        register_contract("BANKNIFTY", bnf_exp, "PE", stk, 30, pe_lp)

    # 3. Binary search picks ~₹200 NIFTY and ~₹600 BANKNIFTY using <= 10 REST probes each
    quote_calls = 0
    nf_ce = mapper.select_option_contract("NIFTY", 25800.0, "CE", vix=15.0, ref_date=date(2026, 11, 30), prefer_live_quotes=True, force_refresh=True)
    assert quote_calls <= 10
    assert nf_ce.strike == 25700  # ₹202.00 vs 25650=₹235.50 / 25750=₹168.50

    quote_calls = 0
    nf_pe = mapper.select_option_contract("NIFTY", 25800.0, "PE", vix=15.0, ref_date=date(2026, 11, 30), prefer_live_quotes=True, force_refresh=True)
    assert quote_calls <= 10
    assert nf_pe.strike == 25900  # ₹204.00

    quote_calls = 0
    bnf_ce = mapper.select_option_contract("BANKNIFTY", 63900.0, "CE", vix=15.8, ref_date=date(2026, 11, 30), prefer_live_quotes=True, force_refresh=True)
    assert quote_calls <= 10
    assert bnf_ce.strike == 64900  # ₹605.00 (skips ₹1410 ATM 63900 CE!)

    quote_calls = 0
    bnf_pe = mapper.select_option_contract("BANKNIFTY", 63900.0, "PE", vix=15.8, ref_date=date(2026, 11, 30), prefer_live_quotes=True, force_refresh=True)
    assert quote_calls <= 10
    assert bnf_pe.strike == 62900  # ₹595.00

    # 4. End-to-end RiskManager.execute_entry uses the ~₹200 NIFTY and ~₹600 BANKNIFTY contracts
    rm = RiskManager(default_settings, client, mapper)
    client.update_ltp("NSE|26000", 25805.0)
    client.update_ltp("NSE|26009", 63920.0)

    sig_bnf = ORBSignal(
        index_name="BANKNIFTY",
        signal_type="CE",
        candle_time=_ist_dt(2026, 11, 30, 10, 5, 0),
        spot_close=63920.0,
        orh=63900.0,
        orl=63600.0,
        vwap=63820.0,
        rsi=72.0,
        india_vix=15.8,
    )
    pos_bnf = rm.execute_entry(sig_bnf, lots=1)
    assert pos_bnf is not None
    assert pos_bnf.contract.strike == 64900
    assert 600.0 <= pos_bnf.entry_avg_price <= 615.0

    sig_nf = ORBSignal(
        index_name="NIFTY",
        signal_type="CE",
        candle_time=_ist_dt(2026, 11, 30, 10, 6, 0),
        spot_close=25805.0,
        orh=25790.0,
        orl=25650.0,
        vwap=25740.0,
        rsi=71.0,
        india_vix=15.0,
    )
    pos_nf = rm.execute_entry(sig_nf, lots=1)
    assert pos_nf is not None
    assert pos_nf.contract.strike == 25700
    assert 195.0 <= pos_nf.entry_avg_price <= 210.0

    # 5. Offline unauthenticated fallback uses Black-76 theoretical selection cleanly
    offline_client = ShoonyaClient(_make_settings(tmp_path / "off", mode="PAPER"))
    offline_mapper = InstrumentMapper(offline_client, settings=default_settings)
    assert offline_mapper._can_query_live_quotes() is False
    off_bnf = offline_mapper.select_option_contract("BANKNIFTY", 63900.0, "CE", vix=15.8, ref_date=date(2026, 11, 25))
    assert off_bnf.strike > 63900  # ~34 DTE monthly option ~₹600 target picks OTM strike > 63900
    off_bnf_near = offline_mapper.select_option_contract("BANKNIFTY", 63900.0, "CE", vix=15.8, ref_date=date(2026, 11, 23))
    assert off_bnf_near.strike < 63900  # 1 DTE expiry (~₹250 ATM) picks ITM strike < 63900 to reach ~₹600
    off_nf = offline_mapper.select_option_contract("NIFTY", 25800.0, "CE", vix=15.0, ref_date=date(2026, 11, 30))
    assert 25000 <= off_nf.strike <= 26500

    # 6. Strategy config API persists updates & setting 0 reverts to ATM/delta mode, plus UI inputs exist
    orch = TradingSystemOrchestrator(settings=_make_settings(tmp_path / "api", mode="PAPER"))
    app = create_app(orch)
    app.dependency_overrides[get_db] = lambda: None
    with TestClient(app) as api_c:
        get_r = api_c.get("/api/settings/strategy")
        assert get_r.status_code == 200
        assert get_r.json()["strategy_config"]["nifty_target_premium"] == 200.0
        assert get_r.json()["strategy_config"]["banknifty_target_premium"] == 600.0

        post_r = api_c.post(
            "/api/settings/strategy",
            json={"nifty_target_premium": 0.0, "banknifty_target_premium": 0.0},
        )
        assert post_r.status_code == 200
        assert post_r.json()["ok"] is True
        assert orch.settings.nifty_target_premium == 0.0
        assert orch.settings.banknifty_target_premium == 0.0

    atm_bnf = orch.mapper.select_option_contract("BANKNIFTY", 51500.0, "CE", vix=15.0, ref_date=date(2026, 11, 16))
    assert atm_bnf.strike in (51400, 51500)

    root = Path(__file__).resolve().parent.parent
    desk_html = (root / "ui" / "templates" / "index.html").read_text(encoding="utf-8")
    mob_html = (root / "ui" / "templates" / "mobile_app.html").read_text(encoding="utf-8")
    www_html = (root / "mobile" / "www" / "index.html").read_text(encoding="utf-8")
    assert "cfg-nf-prem" in desk_html and "cfg-bnf-prem" in desk_html
    assert "ms-nf-prem" in mob_html and "ms-bnf-prem" in mob_html
    assert "ms-nf-prem" in www_html and "ms-bnf-prem" in www_html


def test_nifty_04011_st_default_live_parity(tmp_path: Path) -> None:
    """Verify default NIFTY_04011_ST profile: NIFTY-only, ₹1L/2L, ₹10k cap, ATM strike, closed-bar gates & UI."""
    prod_settings = AppSettings(
        mode="PAPER",
        token_file_path=str(tmp_path / "daily_token.json"),
        data_dir=str(tmp_path / "data"),
        log_dir=str(tmp_path / "logs"),
    )
    assert prod_settings.strategy_profile == "NIFTY_04011_ST"
    assert prod_settings.enable_nifty_trading is True
    assert prod_settings.enable_banknifty_trading is True
    assert prod_settings.enable_sensex_trading is True
    assert prod_settings.use_weekday_schedule is True
    assert prod_settings.nifty_itm_offset == 200
    assert prod_settings.banknifty_itm_offset == 300
    assert prod_settings.sensex_itm_offset == 300
    assert prod_settings.roll_0dte_to_next_expiry is True
    assert prod_settings.combined_profit_lock_enabled is False
    assert prod_settings.capital == 100000.0
    assert prod_settings.max_daily_loss == 10000.0
    assert prod_settings.supertrend_period == 10
    assert prod_settings.supertrend_multiplier == 4.0
    assert prod_settings.tuesday_expiry_boost is False
    assert prod_settings.nifty_target_premium == 0.0
    assert prod_settings.banknifty_target_premium == 0.0
    assert prod_settings.sensex_target_premium == 0.0
    assert prod_settings.entry_start_time == time(9, 20, 0)
    assert prod_settings.entry_cutoff_time == time(14, 0, 0)
    assert prod_settings.auto_squareoff_time == time(15, 20, 0)
    assert prod_settings.nifty_04011_pct == 0.4011
    assert prod_settings.nifty_04011_max_trades_per_day == 1

    client = ShoonyaClient(prod_settings)
    mapper = InstrumentMapper(client, settings=prod_settings)
    rm = RiskManager(prod_settings, client, mapper)

    mon_dt = _ist_dt(2026, 11, 16, 9, 30)
    tue_dt = _ist_dt(2026, 11, 17, 9, 30)
    assert rm.calculate_dynamic_lots("NIFTY", trade_time=mon_dt) == 2
    assert rm.calculate_dynamic_lots("NIFTY", trade_time=tue_dt) == 2  # No Tuesday 4-lot boost
    assert rm.get_dynamic_max_daily_loss(now_dt=mon_dt) == 10000.0
    rm.custom_lots["NIFTY"] = 1
    assert rm.get_dynamic_max_daily_loss(now_dt=mon_dt) == 5000.0
    rm.custom_lots.clear()
    assert rm.get_dynamic_max_daily_loss(now_dt=mon_dt) == 10000.0
    assert rm.can_take_new_trade("NIFTY", check_time=mon_dt) is True
    assert rm.can_take_new_trade("BANKNIFTY", check_time=mon_dt) is False  # Plan B: BNF Mon OFF
    assert rm.can_take_new_trade("SENSEX", check_time=mon_dt) is False  # Plan B: SX Mon OFF
    assert rm.can_take_new_trade("BANKNIFTY", check_time=tue_dt) is True
    assert rm.can_take_new_trade("SENSEX", check_time=tue_dt) is True

    strat = ORBStrategy(prod_settings)
    warmup = [
        Candle(
            timestamp=_ist_dt(2026, 11, 13, 13 + ((15 + 5 * i) // 60), (15 + 5 * i) % 60),
            open=23950.0 + i,
            high=23970.0 + i,
            low=23940.0 + i,
            close=23960.0 + i,
            volume=1000,
            is_closed=True,
        )
        for i in range(18)
    ]
    strat.warm_indicators_from_candles("NIFTY", warmup)

    c_0915 = Candle(
        timestamp=_ist_dt(2026, 11, 16, 9, 15),
        open=23980.0,
        high=24010.0,
        low=23970.0,
        close=24000.0,
        volume=1200,
        is_closed=True,
    )
    candles = warmup + [c_0915]
    assert strat.evaluate_candle_close("NIFTY", c_0915, candles, india_vix=14.0, current_time_ist=_ist_dt(2026, 11, 16, 9, 20)) is None
    st = strat.states["NIFTY"]
    assert st.anchor_0915_close == 24000.0
    assert round(st.band_upper or 0.0, 2) == 24096.26
    assert round(st.band_lower or 0.0, 2) == 23903.74

    # Forming bar cannot trigger entry
    c_0930_forming = Candle(
        timestamp=_ist_dt(2026, 11, 16, 9, 30),
        open=24060.0,
        high=24115.0,
        low=24055.0,
        close=24105.0,
        volume=800,
        is_closed=False,
    )
    assert strat.evaluate_candle_close(
        "NIFTY",
        c_0930_forming,
        candles + [c_0930_forming],
        india_vix=14.0,
        current_time_ist=_ist_dt(2026, 11, 16, 9, 32),
    ) is None

    # Closed bar with VIX < 12 is skipped
    c_0925_vix_low = Candle(
        timestamp=_ist_dt(2026, 11, 16, 9, 25),
        open=24050.0,
        high=24115.0,
        low=24045.0,
        close=24105.0,
        volume=1000,
        is_closed=True,
    )
    assert strat.evaluate_candle_close(
        "NIFTY",
        c_0925_vix_low,
        candles + [c_0925_vix_low],
        india_vix=11.5,
        current_time_ist=_ist_dt(2026, 11, 16, 9, 30),
    ) is None

    # Closed breakout bar with VIX >= 12 enters exact ATM 24100 CE (2L = 130 qty) + catastrophic SL
    c_0930_closed = Candle(
        timestamp=_ist_dt(2026, 11, 16, 9, 30),
        open=24060.0,
        high=24115.0,
        low=24055.0,
        close=24105.0,
        volume=1400,
        is_closed=True,
    )
    candles_closed = candles + [c_0930_closed]
    sig = strat.evaluate_candle_close(
        "NIFTY",
        c_0930_closed,
        candles_closed,
        india_vix=14.0,
        current_time_ist=_ist_dt(2026, 11, 16, 9, 35),
    )
    assert sig is not None
    assert sig.signal_type == "CE"
    assert sig.strategy_mode == "NIFTY_04011_ST"
    assert sig.pure_supertrend_trail is True

    pos = rm.execute_entry(sig, option_ltp=150.0)
    assert pos is not None
    assert pos.contract.strike == 23900  # spot 24105 -> ATM 24100 -> ITM-200 = 23900 CE
    assert pos.initial_qty == 130
    assert pos.entry_avg_price == 151.0
    assert pos.sl_trigger_price == round(151.0 - round(10000.0 / 130, 1), 1)

    # Pure ST ride: +59 pt gain during morning must NOT trigger partial or early BE exit
    opt_key = f"{pos.contract.exchange}|{pos.contract.token}"
    client.update_ltp(opt_key, 210.0)
    rm.on_option_tick("NIFTY", 210.0, tick_time=_ist_dt(2026, 11, 16, 10, 0))
    assert pos.remaining_qty == 130
    assert pos.state == PositionState.OPEN_FULL

    # Forming-bar ST cross must NOT exit; closed-bar ST cross MUST exit with SUPERTREND_TRAIL
    pos.st_aligned = True
    assert rm.check_supertrend_trailing_exit(
        "NIFTY", spot_close=24020.0, supertrend_line=24050.0, supertrend_dir=-1, is_closed_candle=False
    ) is False
    assert "NIFTY" in rm.positions

    client.update_ltp(opt_key, 205.0)
    assert rm.check_supertrend_trailing_exit(
        "NIFTY", spot_close=24020.0, supertrend_line=24050.0, supertrend_dir=-1, is_closed_candle=True
    ) is True
    assert "NIFTY" not in rm.positions
    assert rm.completed_trades[-1].exit_reason == "SUPERTREND_TRAIL"
    assert rm.can_take_new_trade("NIFTY", check_time=mon_dt) is False  # Max 1/day

    # MTM kill switch halts at -₹10,000 cap for default 2-lot NIFTY_04011_ST
    rm_halt = RiskManager(prod_settings, ShoonyaClient(prod_settings), mapper)
    rm_halt.realized_pnl_today = -10000.0
    assert rm_halt.check_mtm_kill_switch() is True
    assert rm_halt.halted is True
    assert "DAILY_LOSS_LIMIT_BREACHED" in (rm_halt.halt_reason or "")

    root = Path(__file__).resolve().parent.parent
    desk_html = (root / "ui" / "templates" / "index.html").read_text(encoding="utf-8")
    mob_html = (root / "ui" / "templates" / "mobile_app.html").read_text(encoding="utf-8")
    www_html = (root / "mobile" / "www" / "index.html").read_text(encoding="utf-8")
    assert "NIFTY_04011_ST" in desk_html and "cfg-04011-pct" in desk_html and "cfg-04011-max" in desk_html
    assert "NIFTY_04011_ST" in mob_html and "ms-04011-pct" in mob_html and "ms-04011-max" in mob_html
    assert "NIFTY_04011_ST" in www_html and "ms-04011-pct" in www_html and "ms-04011-max" in www_html


def test_on_the_fly_finvasia_backtest_and_insights(tmp_path: Path) -> None:
    """Verify on-the-fly Finvasia TPSeries fetch (no local disk), memory TTL caching, and full Insights API/UI."""
    from fastapi.testclient import TestClient
    from database.connection import get_db
    from engine.backtest_insights import clear_in_memory_cache, compute_backtest_insights
    from main import TradingSystemOrchestrator
    from ui.dashboard import create_app

    clear_in_memory_cache()
    prod_settings = AppSettings(
        mode="PAPER",
        token_file_path=str(tmp_path / "daily_token.json"),
        data_dir=str(tmp_path / "data"),
        log_dir=str(tmp_path / "logs"),
    )
    orch = TradingSystemOrchestrator(settings=prod_settings)

    # Synthesize 3 trading days (Mon Nov 16, Tue Nov 17, Wed Nov 18, 2026) directly as Finvasia TPSeries rows
    nf_rows: list[dict[str, Any]] = []
    vix_rows: list[dict[str, Any]] = []
    days = [date(2026, 11, 16), date(2026, 11, 17), date(2026, 11, 18)]
    for day_idx, d in enumerate(days):
        t_cur = _ist_dt(d.year, d.month, d.day, 9, 15)
        t_end = _ist_dt(d.year, d.month, d.day, 15, 25)
        bar_n = 0
        while t_cur <= t_end:
            if day_idx == 0:
                # Day 1: C0=24000 -> breaks above 24096.26 at 09:30 -> strong CE rally (win)
                px = 24000.0 if bar_n == 0 else (24050.0 if bar_n < 3 else 24115.0 + (bar_n - 3) * 6.0)
            elif day_idx == 1:
                # Day 2: C0=24300 -> breaks below 24202.53 at 09:30 -> snaps back sharply (loss)
                px = 24300.0 if bar_n == 0 else (24250.0 if bar_n < 3 else (24160.0 if bar_n < 6 else 24360.0 + (bar_n - 6) * 4.0))
            else:
                # Day 3: C0=24400 -> breaks above 24497.87 at 09:30 -> steady CE rally (win)
                px = 24400.0 if bar_n == 0 else (24440.0 if bar_n < 3 else 24520.0 + (bar_n - 3) * 5.0)
            ssboe = str(int(t_cur.timestamp()))
            nf_rows.append(
                {
                    "ssboe": ssboe,
                    "into": f"{px - 3:.2f}",
                    "inth": f"{px + 12:.2f}",
                    "intl": f"{px - 12:.2f}",
                    "intc": f"{px:.2f}",
                    "intv": "100000",
                }
            )
            vix_rows.append(
                {
                    "ssboe": ssboe,
                    "into": "15.2",
                    "inth": "15.5",
                    "intl": "15.0",
                    "intc": "15.3",
                    "intv": "0",
                }
            )
            t_cur += timedelta(minutes=5)
            bar_n += 1

    fetch_calls = {"26000": 0, "26017": 0}

    def fake_tpseries(exchange: str, token: str, starttime: int, endtime: int | None = None, intrv: str = "5") -> list[dict[str, Any]]:
        fetch_calls[token] = fetch_calls.get(token, 0) + 1
        src = vix_rows if token == "26017" else nf_rows
        return [
            r for r in src
            if starttime <= int(r["ssboe"]) <= (endtime or 9999999999)
        ]

    orch.client.get_time_price_series = fake_tpseries  # type: ignore[method-assign]

    app = create_app(orch)
    app.dependency_overrides[get_db] = lambda: None
    with TestClient(app) as api_c:
        # 1. Run NIFTY_04011_ST directly on Finvasia stream (weekday filter disabled for 3-day synthetic fixture)
        r1 = api_c.post(
            "/api/backtest/run",
            json={
                "strategy_profile": "NIFTY_04011_ST",
                "data_source": "FINVASIA",
                "start_date": "2026-11-16",
                "end_date": "2026-11-18",
                "indices": ["NIFTY"],
                "use_weekday_schedule": False,
                "use_live_gates": True,
                "save": False,
            },
        )
        assert r1.status_code == 200
        j1 = r1.json()
        assert j1["ok"] is True
        assert j1["data_source"] == "FINVASIA_LIVE"
        assert j1["count"] == 3
        assert fetch_calls["26000"] == 1
        assert fetch_calls["26017"] == 1

        ins = j1["insights"]
        k = ins["kpis"]
        assert k["total_trades"] == 3
        assert k["wins"] == 2 and k["losses"] == 1
        assert k["win_loss_ratio"] == "2:1"
        assert k["winning_probability"] == 66.67
        assert k["risk_per_trade_pct"] > 0
        assert k["max_drawdown"] > 0
        assert k["drawdown_days"] >= 1
        assert k["win_streak"] == 1 and k["loss_streak"] == 1
        assert len(ins["equity_curve"]) == 3
        assert ins["by_year"][0]["year"] == "2026"
        assert ins["monthly_heatmap"]["2026"]["11"]["trades"] == 3
        assert ins["by_instrument"][0]["name"] == "NIFTY"
        assert {t["name"] for t in ins["by_trade_type"]} == {"Call Option Long", "Put Option Long"}
        assert [d["name"] for d in ins["by_day_of_week"]] == ["Monday", "Tuesday", "Wednesday"]

        # 2. Second identical call reuses in-memory cache (no new Finvasia API hits)
        r2 = api_c.post(
            "/api/backtest/run",
            json={
                "strategy_profile": "NIFTY_04011_ST",
                "data_source": "FINVASIA",
                "start_date": "2026-11-16",
                "end_date": "2026-11-18",
                "indices": ["NIFTY"],
                "use_weekday_schedule": False,
                "use_live_gates": True,
                "save": False,
            },
        )
        assert r2.status_code == 200 and fetch_calls["26000"] == 1

        # 2b. Custom weekday schedule skipping Wednesday leaves 2 trades (Mon & Tue)
        r_wd = api_c.post(
            "/api/backtest/run",
            json={
                "strategy_profile": "NIFTY_04011_ST",
                "data_source": "FINVASIA",
                "start_date": "2026-11-16",
                "end_date": "2026-11-18",
                "indices": ["NIFTY"],
                "use_weekday_schedule": True,
                "index_weekdays": {"NIFTY": ["Mon", "Tue", "Fri"]},
                "use_live_gates": True,
                "save": False,
            },
        )
        assert r_wd.status_code == 200
        assert r_wd.json()["count"] == 2
        assert [d["name"] for d in r_wd.json()["insights"]["by_day_of_week"]] == ["Monday", "Tuesday"]

        # 3. force_refresh=True bypasses in-memory cache cleanly
        r3 = api_c.post(
            "/api/backtest/run",
            json={
                "strategy_profile": "NIFTY_04011_ST",
                "data_source": "FINVASIA",
                "force_refresh": True,
                "start_date": "2026-11-16",
                "end_date": "2026-11-18",
                "indices": ["NIFTY"],
                "use_weekday_schedule": False,
                "use_live_gates": True,
                "save": False,
            },
        )
        assert r3.status_code == 200 and fetch_calls["26000"] == 2

        # 4. GET /api/backtest/trades & /api/backtest/csv serve the in-memory run directly
        get_tr = api_c.get("/api/backtest/trades")
        assert get_tr.status_code == 200
        gj = get_tr.json()
        assert gj["count"] == 3
        assert gj["data_source"] == "FINVASIA_LIVE"
        assert gj["insights"]["kpis"]["win_loss_ratio"] == "2:1"

        csv_r = api_c.get("/api/backtest/csv")
        assert csv_r.status_code == 200
        assert "NIFTY17NOV26C" in csv_r.text

    # Direct compute_backtest_insights sanity on empty input
    empty_ins = compute_backtest_insights([], capital=100000.0)
    assert empty_ins["kpis"]["total_trades"] == 0

    root = Path(__file__).resolve().parent.parent
    api_js = (root / "ui" / "static" / "api_client.js").read_text(encoding="utf-8")
    bt_html = (root / "ui" / "templates" / "backtest.html").read_text(encoding="utf-8")
    desk_html = (root / "ui" / "templates" / "index.html").read_text(encoding="utf-8")
    mob_html = (root / "ui" / "templates" / "mobile_app.html").read_text(encoding="utf-8")
    www_html = (root / "mobile" / "www" / "index.html").read_text(encoding="utf-8")
    www_js = (root / "mobile" / "www" / "static" / "api_client.js").read_text(encoding="utf-8")

    assert "renderBacktestInsights" in api_js and "computeBacktestInsights" in api_js
    assert "renderBacktestInsights" in www_js and "computeBacktestInsights" in www_js
    assert "bt-insights-root" in bt_html and "bt-run-source" in bt_html and "NIFTY_04011_ST" in bt_html
    assert "bt-insights-root" in desk_html and "bt-run-source" in desk_html
    assert "m-bt-insights-root" in mob_html and "m-bt-source" in mob_html
    assert "m-bt-insights-root" in www_html and "m-bt-source" in www_html


def test_option1_afternoon_be_quote_retry_halt_banner_and_no_weekly_cap(
    tmp_path: Path, monkeypatch: Any
) -> None:
    """Verify Option 1 Afternoon BE lock, quote retry + searchscrip fallback, disabled weekly cap, and halt UI."""
    from broker.instrument_mapper import InstrumentContract
    import broker.shoonya_client as sc_mod

    # 1. Verify production AppSettings defaults
    default_cfg = AppSettings()
    assert default_cfg.max_weekly_losses == 0
    assert default_cfg.nifty_04011_be_after_time == time(12, 0, 0)
    assert default_cfg.nifty_04011_be_trigger_mtm == 5000.0
    assert default_cfg.nifty_04011_be_lock_mtm == 300.0

    # 2. Verify weekly loss circuit breaker is disabled when max_weekly_losses=0
    paper_settings = _make_settings(
        tmp_path,
        mode="PAPER",
        strategy_profile="NIFTY_04011_ST",
        max_weekly_losses=0,
        paper_slippage_pts=0.0,
        nifty_04011_be_after_time=time(12, 0, 0),
        nifty_04011_be_trigger_mtm=5000.0,
        nifty_04011_be_lock_mtm=300.0,
        nifty_04011_profit_lock_tiers="",
    )
    paper_client = ShoonyaClient(paper_settings)
    paper_mapper = InstrumentMapper(paper_client)
    paper_rm = RiskManager(paper_settings, paper_client, paper_mapper)

    now_ist = _ist_dt(2026, 12, 3, 10, 0, 0)
    cur_week = (now_ist.year, now_ist.isocalendar()[1])
    paper_rm.weekly_losses[cur_week] = 5
    guard = paper_rm.get_weekly_guard_status(now_ist)
    assert guard["state"] == "DISABLED"
    assert guard["max_losses"] == 0
    assert guard["is_halted"] is False
    assert guard["status_text"] == "Disabled (No weekly cap)"
    assert paper_rm.can_take_new_trade("NIFTY") is True

    # 3. Verify ShoonyaClient.get_quotes retry on blank response + non-SIM searchscrip fallback
    monkeypatch.setattr(sc_mod.time, "sleep", lambda _sec: None)
    raw_api = MagicMock()
    raw_api.get_quotes.side_effect = [{}, {"stat": "Ok", "lp": "151.60"}]
    retry_settings = _make_settings(tmp_path, mode="PAPER", max_weekly_losses=0)
    retry_client = ShoonyaClient(retry_settings, raw_api=raw_api)
    q = retry_client.get_quotes("NFO", "45201")
    assert q.get("lp") == "151.60"
    assert raw_api.get_quotes.call_count == 2

    # Non-SIM token blank quote -> searchscrip picks exact tradingsymbol token 55123
    fb_api = MagicMock()
    def _fb_get_quotes(exchange: str, token: str) -> Dict[str, Any]:
        if token == "55123":
            return {"stat": "Ok", "lp": "151.60"}
        return {}

    fb_api.get_quotes.side_effect = _fb_get_quotes
    fb_api.searchscrip.return_value = {
        "stat": "Ok",
        "values": [
            {"tsym": "NIFTY15DEC26P25650", "token": "99999", "instname": "OPTIDX", "optt": "PE", "strike": "25650", "ls": "65"},
            {"tsym": "NIFTY08DEC26P25650", "token": "55123", "instname": "OPTIDX", "optt": "PE", "strike": "25650", "ls": "65"},
        ],
    }
    fb_client = ShoonyaClient(paper_settings, raw_api=fb_api)
    fb_mapper = InstrumentMapper(fb_client)
    stale_contract = InstrumentContract(
        index_name="NIFTY",
        tradingsymbol="NIFTY08DEC26P25650",
        token="45201",
        exchange="NFO",
        lot_size=65,
        strike=25650,
        option_type="PE",
        expiry=date(2026, 12, 8),
    )
    fb_mapper.select_option_contract = MagicMock(return_value=stale_contract)
    fb_rm = RiskManager(paper_settings, fb_client, fb_mapper)
    sig_fb = ORBSignal(
        index_name="NIFTY",
        signal_type="PE",
        candle_time=_ist_dt(2026, 12, 3, 9, 50, 0),
        spot_close=25655.25,
        orh=25879.94,
        orl=25673.16,
        vwap=25735.0,
        rsi=49.0,
        india_vix=15.15,
        strategy_mode="NIFTY_04011_ST",
        spot_sl_price=None,
        opt_sl_cap_pts=None,
        pure_supertrend_trail=True,
        st_dir_at_entry=-1,
    )
    pos_fb = fb_rm.execute_entry(sig_fb)
    assert pos_fb is not None
    assert pos_fb.contract.token == "55123"
    assert round(pos_fb.last_ltp, 2) == 151.60
    assert fb_api.searchscrip.called

    # 4. Option 1 Afternoon BE lifecycle (peak >= +8k in morning, hold shakeout, lock @ 12:00+, exit BE_PROFIT_LOCK)
    be_client = ShoonyaClient(paper_settings)
    be_mapper = InstrumentMapper(be_client)
    be_contract = InstrumentContract(
        index_name="NIFTY",
        tradingsymbol="NIFTY08DEC26P25650",
        token="SIM_NIFTY08DEC26P25650",
        exchange="NFO",
        lot_size=65,
        strike=25650,
        option_type="PE",
        expiry=date(2026, 12, 8),
    )
    be_mapper.select_option_contract = MagicMock(return_value=be_contract)
    be_rm = RiskManager(paper_settings, be_client, be_mapper)
    sig_be = ORBSignal(
        index_name="NIFTY",
        signal_type="PE",
        candle_time=_ist_dt(2026, 12, 3, 9, 55, 0),
        spot_close=25655.25,
        orh=25879.94,
        orl=25673.16,
        vwap=25735.0,
        rsi=49.0,
        india_vix=15.15,
        strategy_mode="NIFTY_04011_ST",
        spot_sl_price=None,
        opt_sl_cap_pts=None,
        pure_supertrend_trail=True,
        st_dir_at_entry=-1,
    )
    pos = be_rm.execute_entry(sig_be, option_ltp=151.0, lots=2)
    assert pos is not None
    be_rm.check_pending_entries()
    assert pos.state == PositionState.OPEN_FULL
    assert pos.initial_qty == 130
    assert pos.entry_avg_price == 151.0

    tok_key = f"{pos.contract.exchange}|{pos.contract.token}"
    # 11:30 peak -> +5720 MTM (>= +5k 2-lot trigger, still morning so no BE lock yet)
    be_client.update_ltp(tok_key, 195.0)
    be_rm.on_option_tick("NIFTY", 195.0, tick_time=_ist_dt(2026, 12, 3, 11, 30, 0))
    assert round(pos.highest_mtm, 2) == 5720.0
    assert pos.be_profit_locked is False
    assert pos.state == PositionState.OPEN_FULL

    # 11:45 morning dip -> still OPEN_FULL without early BE exit
    be_client.update_ltp(tok_key, 150.0)
    be_rm.on_option_tick("NIFTY", 150.0, tick_time=_ist_dt(2026, 12, 3, 11, 45, 0))
    assert pos.be_profit_locked is False
    assert pos.state == PositionState.OPEN_FULL

    # 12:05 afternoon -> moves exchange SL-LMT to 153.3 (151.0 + 300/130)
    be_client.update_ltp(tok_key, 185.0)
    be_rm.on_option_tick("NIFTY", 185.0, tick_time=_ist_dt(2026, 12, 3, 12, 5, 0))
    assert pos.be_profit_locked is True
    assert pos.state == PositionState.OPEN_FULL_BREAKEVEN
    assert pos.sl_trigger_price == 153.3

    # 12:10 drop <= 153.3 -> closes as BE_PROFIT_LOCK
    be_client.update_ltp(tok_key, 153.0)
    be_rm.on_option_tick("NIFTY", 153.0, tick_time=_ist_dt(2026, 12, 3, 12, 10, 0))
    assert "NIFTY" not in be_rm.positions
    assert len(be_rm.completed_trades) == 1
    assert be_rm.completed_trades[0].exit_reason == "BE_PROFIT_LOCK"

    # Instant exit path: peak >= 5k in morning, then first tick at 12:00 is already <= 153.3
    be_rm.reset_trades_counter()
    be_rm.sl_hit_today_by_index.clear()
    be_rm.daily_realized_pnl = 0.0
    be_rm.daily_halt = False
    be_rm.daily_halt_reason = ""
    pos2 = be_rm.execute_entry(sig_be, option_ltp=151.0, lots=2)
    assert pos2 is not None
    be_rm.check_pending_entries()
    assert pos2.state == PositionState.OPEN_FULL
    tok_key2 = f"{pos2.contract.exchange}|{pos2.contract.token}"
    be_client.update_ltp(tok_key2, 195.0)
    be_rm.on_option_tick("NIFTY", 195.0, tick_time=_ist_dt(2026, 12, 3, 11, 40, 0))
    assert pos2.highest_mtm >= 5000.0
    be_client.update_ltp(tok_key2, 152.0)
    be_rm.on_option_tick("NIFTY", 152.0, tick_time=_ist_dt(2026, 12, 3, 12, 0, 0))
    assert "NIFTY" not in be_rm.positions
    assert len(be_rm.completed_trades) == 2
    assert be_rm.completed_trades[1].exit_reason == "BE_PROFIT_LOCK"

    # 1-lot dynamic scaling: 5000 (2L) -> 2500 (1L) and 300 (2L) -> 150 (1L)
    be_rm.reset_trades_counter()
    be_rm.sl_hit_today_by_index.clear()
    be_rm.daily_realized_pnl = 0.0
    be_rm.daily_halt = False
    be_rm.daily_halt_reason = ""
    pos3 = be_rm.execute_entry(sig_be, option_ltp=151.0, lots=1)
    assert pos3 is not None
    be_rm.check_pending_entries()
    assert pos3.initial_qty == 65
    tok_key3 = f"{pos3.contract.exchange}|{pos3.contract.token}"
    be_client.update_ltp(tok_key3, 181.0)  # +1950 MTM (< 2500 -> should NOT trigger at 12:05)
    be_rm.on_option_tick("NIFTY", 181.0, tick_time=_ist_dt(2026, 12, 3, 11, 30, 0))
    be_client.update_ltp(tok_key3, 160.0)
    be_rm.on_option_tick("NIFTY", 160.0, tick_time=_ist_dt(2026, 12, 3, 12, 5, 0))
    assert pos3.be_profit_locked is False
    be_client.update_ltp(tok_key3, 192.0)  # +2665 MTM (>= 2500 1-lot threshold)
    be_rm.on_option_tick("NIFTY", 192.0, tick_time=_ist_dt(2026, 12, 3, 12, 10, 0))
    assert pos3.be_profit_locked is True
    assert pos3.sl_trigger_price == 153.3  # round(151.0 + 150.0 / 65, 1)
    be_client.update_ltp(tok_key3, 153.0)
    be_rm.on_option_tick("NIFTY", 153.0, tick_time=_ist_dt(2026, 12, 3, 12, 15, 0))
    assert len(be_rm.completed_trades) == 3
    assert be_rm.completed_trades[2].exit_reason == "BE_PROFIT_LOCK"

    # Radar dynamic lot-scaled BE trigger/lock across POST /api/settings/lots (2L -> 5000, 1L -> 2500)
    from fastapi.testclient import TestClient
    from database.connection import get_db
    from main import TradingSystemOrchestrator
    from ui.dashboard import create_app

    orch = TradingSystemOrchestrator(settings=_make_settings(
        tmp_path / "radar_test",
        strategy_profile="NIFTY_04011_ST",
        nifty_04011_be_trigger_mtm=5000.0,
        nifty_04011_be_lock_mtm=300.0,
        nifty_04011_profit_lock_tiers="",
    ))
    app = create_app(orch)
    app.dependency_overrides[get_db] = lambda: None
    with TestClient(app) as api_c:
        r_2l = api_c.post("/api/settings/lots", json={"index_name": "NIFTY", "lots": 2})
        assert r_2l.status_code == 200
        rad2 = r_2l.json()["snapshot"]["indices"]["NIFTY"]["radar"]
        assert rad2["effective_be_trigger_mtm"] == 5000.0
        assert rad2["effective_be_lock_mtm"] == 300.0

        r_1l = api_c.post("/api/settings/lots", json={"index_name": "NIFTY", "lots": 1})
        assert r_1l.status_code == 200
        rad1 = r_1l.json()["snapshot"]["indices"]["NIFTY"]["radar"]
        assert rad1["effective_be_trigger_mtm"] == 2500.0
        assert rad1["effective_be_lock_mtm"] == 150.0

    # BANKNIFTY under NIFTY_04011_ST enforces ₹8,000/lot daily loss cap
    bnf_settings = _make_settings(
        tmp_path / "bnf_capped_8k",
        mode="PAPER",
        strategy_profile="NIFTY_04011_ST",
        enable_banknifty_trading=True,
        max_weekly_losses=0,
        paper_slippage_pts=0.0,
        nifty_04011_be_after_time=time(12, 0, 0),
        nifty_04011_be_trigger_mtm=5000.0,
        nifty_04011_be_lock_mtm=300.0,
        nifty_04011_profit_lock_tiers="",
    )
    bnf_client = ShoonyaClient(bnf_settings)
    bnf_mapper = InstrumentMapper(bnf_client)
    bnf_contract = InstrumentContract(
        index_name="BANKNIFTY",
        tradingsymbol="BANKNIFTY29DEC26C63000",
        token="SIM_BNF63000CE",
        exchange="NFO",
        lot_size=30,
        strike=63000,
        option_type="CE",
        expiry=date(2026, 12, 29),
    )
    bnf_mapper.select_option_contract = MagicMock(return_value=bnf_contract)
    bnf_rm = RiskManager(bnf_settings, bnf_client, bnf_mapper)
    assert bnf_rm.get_index_max_daily_loss("BANKNIFTY") == 8000.0
    sig_bnf = ORBSignal(
        index_name="BANKNIFTY",
        signal_type="CE",
        candle_time=_ist_dt(2026, 12, 4, 9, 30, 0),
        spot_close=63150.0,
        orh=63100.0,
        orl=62600.0,
        vwap=63050.0,
        rsi=65.0,
        india_vix=15.5,
        strategy_mode="NIFTY_04011_ST",
        spot_sl_price=None,
        opt_sl_cap_pts=None,
        pure_supertrend_trail=True,
        st_dir_at_entry=1,
    )
    pos_bnf = bnf_rm.execute_entry(sig_bnf, option_ltp=600.0)
    assert pos_bnf is not None
    assert pos_bnf.initial_qty == 30  # default 1 lot for BANKNIFTY
    assert pos_bnf.sl_trigger_price == 60.0  # deep catastrophic exchange floor (10% of 600)
    bnf_key = f"{pos_bnf.contract.exchange}|{pos_bnf.contract.token}"
    bnf_client.update_ltp(bnf_key, 100.0)
    bnf_rm.on_option_tick("BANKNIFTY", 100.0, tick_time=_ist_dt(2026, 12, 4, 10, 0, 0))
    assert pos_bnf.unrealized_pnl == -15000.0
    assert bnf_rm.check_mtm_kill_switch() is True  # BANKNIFTY breaches ₹8,000/lot daily loss cap
    assert "BANKNIFTY" not in bnf_rm.positions

    # 5. Global Halt Banner, Disabled Weekly Guard, and Option 1 BE fields across all UI templates
    root = Path(__file__).resolve().parent.parent
    desk_html = (root / "ui" / "templates" / "index.html").read_text(encoding="utf-8")
    mob_html = (root / "ui" / "templates" / "mobile_app.html").read_text(encoding="utf-8")
    www_html = (root / "mobile" / "www" / "index.html").read_text(encoding="utf-8")
    bt_html = (root / "ui" / "templates" / "backtest.html").read_text(encoding="utf-8")

    assert "desk-halt-banner" in desk_html and "desk-halt-banner-reason" in desk_html
    assert "cfg-04011-be-after" in desk_html and "cfg-04011-be-trig" in desk_html and "cfg-04011-be-lock" in desk_html
    assert "m-global-halt-banner" in mob_html and "m-global-halt-reason" in mob_html
    assert "ms-04011-be-after" in mob_html and "ms-04011-be-trig" in mob_html and "ms-04011-be-lock" in mob_html
    assert "m-global-halt-banner" in www_html and "m-global-halt-reason" in www_html
    assert "ms-04011-be-after" in www_html and "ms-04011-be-trig" in www_html and "ms-04011-be-lock" in www_html
    assert "bt-halt-banner" in bt_html and "bt-halt-reason" in bt_html
    assert "OFF (DISABLED)" in bt_html


def test_option1_1y_primary_dataset_and_ui_defaults(tmp_path: Path) -> None:
    """Verify Option 1 Plan B 1Y 1-lot primary dataset (Wed OFF), live SENSEX specs, and UIs."""
    from fastapi.testclient import TestClient
    from broker.instrument_mapper import get_target_expiry
    from config.settings import BACKTEST_INDEX_SPECS, INDEX_SPECS
    from database.connection import get_db
    from main import TradingSystemOrchestrator
    from ui.dashboard import create_app

    assert set(INDEX_SPECS.keys()) == {"NIFTY", "BANKNIFTY", "SENSEX"}
    assert BACKTEST_INDEX_SPECS["SENSEX"].lot_size == 20
    assert BACKTEST_INDEX_SPECS["SENSEX"].opt_exchange == "BFO"
    assert get_target_expiry("SENSEX", ref_date=date(2026, 12, 4)) == date(2026, 12, 10)

    root = Path(__file__).resolve().parent.parent
    trades = json.loads((root / "data" / "backtest" / "all_trades_180d.json").read_text(encoding="utf-8"))
    meta = json.loads((root / "data" / "backtest" / "backtest_meta.json").read_text(encoding="utf-8"))

    assert meta["strategy_profile"] == "NIFTY_04011_ST"
    assert meta["start_date"] == "2026-03-10"
    assert meta["end_date"] == "2026-12-15"
    assert meta["lookback_days"] == 365
    assert int(meta["lots"]) == 1
    assert meta["indices"] == ["NIFTY", "BANKNIFTY", "SENSEX"]
    assert float(meta["nifty_daily_loss_limit"]) == 5000.0
    assert float(meta["banknifty_daily_loss_limit"]) == 0.0
    assert float(meta["sensex_daily_loss_limit"]) == 5000.0
    assert meta["use_weekday_schedule"] is False
    assert meta["combined_profit_lock_enabled"] is False
    assert meta["index_weekdays"] == {
        "NIFTY": ["Mon", "Tue", "Wed", "Thu", "Fri"],
        "BANKNIFTY": ["Mon", "Tue", "Wed", "Thu", "Fri"],
        "SENSEX": ["Mon", "Tue", "Wed", "Thu", "Fri"],
    }
    assert meta["index_weekday_band_pct"] == {
        "NIFTY": {},
        "BANKNIFTY": {},
        "SENSEX": {},
    }
    assert float(meta["capital"]) == 100000.0
    assert meta["nifty_04011_be_after_time"] == "12:00"
    assert float(meta["nifty_04011_be_trigger_mtm"]) == 5000.0
    assert float(meta["nifty_04011_be_lock_mtm"]) == 300.0
    assert len(trades) == 387
    wed_tr = [t for t in trades if date.fromisoformat(t["date"]).weekday() == 2]
    assert len(wed_tr) > 0
    assert all(float(t.get("band_pct", 0.0)) == 0.4011 for t in wed_tr)
    assert any(t.get("idx") == "SENSEX" for t in wed_tr)  # SENSEX active on Wednesday in All-Day mode
    assert all(int(t["lots"]) == 1 for t in trades)
    nf_tr = [t for t in trades if t.get("idx") == "NIFTY"]
    bnf_tr = [t for t in trades if t.get("idx") == "BANKNIFTY"]
    sx_tr = [t for t in trades if t.get("idx") == "SENSEX"]
    assert len(nf_tr) == 123 and round(sum(float(t["net"]) for t in nf_tr), 2) == 120831.73
    assert len(bnf_tr) == 143 and round(sum(float(t["net"]) for t in bnf_tr), 2) == 219390.27
    assert len(sx_tr) == 121 and round(sum(float(t["net"]) for t in sx_tr), 2) == 178435.66
    assert all("2026-03-10" <= t["date"] <= "2026-12-15" for t in trades)
    assert any(t.get("reason") == "BE_PROFIT_LOCK" for t in nf_tr)
    assert any(t.get("reason") == "BE_PROFIT_LOCK" for t in bnf_tr)
    assert any(t.get("reason") == "BE_PROFIT_LOCK" for t in sx_tr)
    assert trades[-1]["date"] == "2026-12-15"

    # API serves primary dataset with strategy capital (100k) even when paper account balance differs
    settings = _make_settings(
        tmp_path,
        capital=900000.0,
        strategy_profile="NIFTY_04011_ST",
    )
    orch = TradingSystemOrchestrator(settings=settings)
    app = create_app(orch)
    app.dependency_overrides[get_db] = lambda: None
    with TestClient(app) as client:
        resp = client.get("/api/backtest/trades")
        assert resp.status_code == 200
        body = resp.json()
        assert body["ok"] is True
        assert body["count"] == 387
        assert body["meta"]["strategy_profile"] == "NIFTY_04011_ST"
        assert float(body["insights"]["kpis"]["capital"]) == 100000.0
        assert round(float(body["insights"]["kpis"]["net_pnl"]), 2) == 518657.66
        assert float(body["insights"]["kpis"]["profit_factor"]) == 2.01
        by_inst = {r["name"]: r for r in body["insights"]["by_instrument"]}
        assert by_inst["NIFTY"]["hits"] + by_inst["NIFTY"]["misses"] == 123
        assert by_inst["BANKNIFTY"]["hits"] + by_inst["BANKNIFTY"]["misses"] == 143
        assert by_inst["SENSEX"]["hits"] + by_inst["SENSEX"]["misses"] == 121

    desk_html = (root / "ui" / "templates" / "index.html").read_text(encoding="utf-8")
    mob_html = (root / "ui" / "templates" / "mobile_app.html").read_text(encoding="utf-8")
    www_html = (root / "mobile" / "www" / "index.html").read_text(encoding="utf-8")
    bt_html = (root / "ui" / "templates" / "backtest.html").read_text(encoding="utf-8")
    api_js = (root / "ui" / "static" / "api_client.js").read_text(encoding="utf-8")
    mob_api_js = (root / "mobile" / "www" / "static" / "api_client.js").read_text(encoding="utf-8")

    for js_txt in (api_js, mob_api_js):
        assert "function buildDayWiseSummary(" in js_txt
        assert "function renderDayWiseTable(" in js_txt
        assert "function scaleTradesByIndexLots(" in js_txt
        assert "function computeRequiredCapital(" in js_txt
        assert "function renderLotCapitalPanel(" in js_txt
        assert "setWeekdaySchedule:" in js_txt
        assert "buildDayWiseSummary," in js_txt
        assert "renderDayWiseTable," in js_txt
        assert "renderDailyEodSummaryCard," in js_txt
        assert "FONT_THEMES" in js_txt and "data-v2-font-select" in js_txt and "var(--font-ui)" in js_txt
        assert 'data-dw-col-sort="pnl"' in js_txt
        assert "pnl_desc" in js_txt and "pnl_asc" in js_txt
        assert 'preserveAspectRatio="xMidYMid meet"' in js_txt
        assert "renderLotCapitalPanel," in js_txt
        assert "sx_trades" in js_txt

    for html in (desk_html, mob_html, www_html, bt_html):
        assert '<option value="365" selected>' in html
        assert "api_client.js?v=39" in html
        assert "theme.css?v=25" in html
    assert "Number(t.net ?? t.net_pnl ?? t.pnl ?? 0)" in desk_html
    assert "NIFTY + BNF + SENSEX OPTION 1" in desk_html and "desk-bt-idx" in desk_html
    assert 'data-idx="SENSEX"' in desk_html and 'data-idx="SENSEX"' in bt_html
    assert 'data-mbt-i="SENSEX"' in mob_html and 'data-mbt-i="SENSEX"' in www_html
    assert "desk-bt-daywise-root" in desk_html and "renderDayWiseTable" in desk_html
    assert "desk-bt-lot-capital-root" in desk_html and "renderLotCapitalPanel" in desk_html
    assert "bt-lot-capital-root" in bt_html and "renderLotCapitalPanel" in bt_html
    assert "m-bt-lot-capital-root" in mob_html and "renderLotCapitalPanel" in mob_html
    assert "m-bt-lot-capital-root" in www_html and "renderLotCapitalPanel" in www_html
    assert "desk-weekday-sched-bar" in desk_html and "tt-chk-sensex" in desk_html
    assert "mc-weekday-sched-box" in mob_html and "mc-chk-sensex" in mob_html
    assert "mc-weekday-sched-box" in www_html and "mc-chk-sensex" in www_html
    assert "bt-daywise-root" in bt_html and "renderDayWiseTable" in bt_html
    assert "m-bt-daywise-root" in mob_html and "renderDayWiseTable" in mob_html
    assert "m-bt-daywise-root" in www_html and "renderDayWiseTable" in www_html
    assert "effective_be_trigger_mtm" in desk_html
    assert "effective_be_trigger_mtm" in mob_html
    assert "effective_be_trigger_mtm" in www_html
    assert 'id="ml-bt-pnl"' in mob_html and 'id="ml-bt-pf"' in mob_html
    assert "loadMobileLandingBacktestStrip" in mob_html
    assert 'id="ml-bt-pnl"' in www_html and 'id="ml-bt-pf"' in www_html
    assert "loadMobileLandingBacktestStrip" in www_html
    assert "rawBt.length > 0 && maxBtDate" in bt_html


def test_live_sensex_bfo_and_plan_b_weekday_schedule(tmp_path: Path, monkeypatch) -> None:
    """Verify BFO BSXOPT zip parsing, Plan B weekday gating, API persistence, and SENSEX independent SL cap."""
    import io
    import zipfile
    from fastapi.testclient import TestClient
    import broker.instrument_mapper as im_mod
    from config.settings import INDEX_SPECS
    from database.connection import get_db
    from main import TradingSystemOrchestrator
    from ui.dashboard import create_app

    # 1. Master zip loader parses NFO + BFO (BSXOPT -> SENSEX), ignores SX50OPT, and uses BFO LotSize
    nfo_csv = "\n".join([
        "Exchange,Token,LotSize,Symbol,TradingSymbol,Expiry,Instrument,OptionType,StrikePrice,TickSize",
        "NFO,1001,65,NIFTY,NIFTY10DEC26C24500,10-DEC-2026,OPTIDX,CE,24500,0.05",
        "NFO,1002,30,BANKNIFTY,BANKNIFTY29DEC26C52500,29-DEC-2026,OPTIDX,CE,52500,0.05",
    ])
    bfo_csv = "\n".join([
        "Exchange,Token,LotSize,Symbol,TradingSymbol,Expiry,Instrument,OptionType,StrikePrice,TickSize",
        "BFO,2001,20,BSXOPT,SENSEX26D1080500CE,10-DEC-2026,OPTIDX,CE,80500,0.05",
        "BFO,2002,15,SX50OPT,SENSEX5026D1025500CE,10-DEC-2026,OPTIDX,CE,25500,0.05",
    ])

    def _zip_bytes(csv_txt: str) -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr("symbols.txt", csv_txt)
        return buf.getvalue()

    class _FakeResp:
        def __init__(self, content: bytes) -> None:
            self.content = content

        def raise_for_status(self) -> None:
            return None

    def _fake_get(url: str, timeout: int = 20):
        return _FakeResp(_zip_bytes(bfo_csv if "BFO_symbols" in url else nfo_csv))

    monkeypatch.setattr(im_mod.requests, "get", _fake_get)
    s_zip = AppSettings(
        mode="PAPER",
        token_file_path=str(tmp_path / "tok.json"),
        data_dir=str(tmp_path / "d1"),
        log_dir=str(tmp_path / "l1"),
    )
    mapper = InstrumentMapper(ShoonyaClient(s_zip), settings=s_zip)
    count = mapper.refresh_instrument_cache(ref_date=date(2026, 12, 4), use_master_zip=True)
    assert count == 3
    sx_c = mapper.resolve_contract_by_strike("SENSEX", 80500, "CE", ref_date=date(2026, 12, 4))
    assert sx_c.tradingsymbol == "SENSEX26D1080500CE"
    assert sx_c.exchange == "BFO"
    assert sx_c.lot_size == 20
    assert sx_c.token == "2001"
    assert all("SENSEX50" not in c.tradingsymbol for c in mapper._contracts.values())

    # 2. Plan B weekday schedule gating & API endpoints (Mon/Tue/Wed/Thu/Fri)
    s_live = AppSettings(
        mode="PAPER",
        use_weekday_schedule=True,
        token_file_path=str(tmp_path / "tok2.json"),
        data_dir=str(tmp_path / "d2"),
        log_dir=str(tmp_path / "l2"),
    )
    orch = TradingSystemOrchestrator(settings=s_live)
    rm = orch.risk_manager

    # Fixed IST weekdays (Nov 30..Dec 4, 2026: Mon..Fri)
    mon = _ist_dt(2026, 11, 30, 10, 0)
    tue = _ist_dt(2026, 12, 1, 10, 0)
    wed = _ist_dt(2026, 12, 2, 10, 0)
    thu = _ist_dt(2026, 12, 3, 10, 0)
    fri = _ist_dt(2026, 12, 4, 10, 0)

    assert rm.can_take_new_trade("NIFTY", check_time=mon) is True
    assert rm.can_take_new_trade("BANKNIFTY", check_time=mon) is False
    assert rm.can_take_new_trade("SENSEX", check_time=mon) is False

    assert rm.can_take_new_trade("NIFTY", check_time=tue) is True
    assert rm.can_take_new_trade("BANKNIFTY", check_time=tue) is True
    assert rm.can_take_new_trade("SENSEX", check_time=tue) is True

    # Wednesday Light: NIFTY & BANKNIFTY active with 0.75% band; SENSEX stays OFF
    assert rm.can_take_new_trade("NIFTY", check_time=wed) is True
    assert rm.can_take_new_trade("BANKNIFTY", check_time=wed) is True
    assert rm.can_take_new_trade("SENSEX", check_time=wed) is False
    wed_sched = rm.get_weekday_schedule(check_time=wed)
    assert wed_sched["band_pct_today"]["NIFTY"] == 0.75
    assert wed_sched["band_pct_today"]["BANKNIFTY"] == 0.75
    assert wed_sched["band_pct_today"]["SENSEX"] == 0.4011

    # Verify live ORBStrategy._update_04011_band uses 0.75% on Wed vs 0.4011% on Tue
    tue_0915 = Candle(timestamp=_ist_dt(2026, 12, 1, 9, 15), open=25000.0, high=25020.0, low=24980.0, close=25000.0, volume=100, is_closed=True)
    wed_0915 = Candle(timestamp=_ist_dt(2026, 12, 2, 9, 15), open=25000.0, high=25020.0, low=24980.0, close=25000.0, volume=100, is_closed=True)
    st_tue = orch.strategy.warm_indicators_from_candles("NIFTY", [tue_0915])
    assert st_tue.band_pct == 0.4011 and st_tue.band_upper == round(25000.0 * 1.004011, 2)
    st_wed = orch.strategy.warm_indicators_from_candles("NIFTY", [wed_0915])
    assert st_wed.band_pct == 0.75 and st_wed.band_upper == round(25000.0 * 1.0075, 2)

    assert rm.can_take_new_trade("NIFTY", check_time=thu) is False
    assert rm.can_take_new_trade("BANKNIFTY", check_time=thu) is False
    assert rm.can_take_new_trade("SENSEX", check_time=thu) is True

    assert rm.can_take_new_trade("NIFTY", check_time=fri) is True
    assert rm.can_take_new_trade("BANKNIFTY", check_time=fri) is True
    assert rm.can_take_new_trade("SENSEX", check_time=fri) is True

    # 3. SENSEX has independent ₹5k/lot cap and isolates from open BANKNIFTY uncapped position
    sx_sig = ORBSignal(
        index_name="SENSEX",
        signal_type="CE",
        candle_time=fri,
        spot_close=80520.0,
        orh=80500.0,
        orl=80200.0,
        vwap=80400.0,
        rsi=65.0,
        india_vix=15.0,
        strategy_mode="NIFTY_04011_ST",
        pure_supertrend_trail=True,
    )
    bnf_sig = ORBSignal(
        index_name="BANKNIFTY",
        signal_type="CE",
        candle_time=fri,
        spot_close=52550.0,
        orh=52500.0,
        orl=52200.0,
        vwap=52400.0,
        rsi=65.0,
        india_vix=15.0,
        strategy_mode="NIFTY_04011_ST",
        pure_supertrend_trail=True,
    )
    rm.custom_lots["SENSEX"] = 1
    pos_sx = rm.execute_entry(sx_sig, option_ltp=500.0, lots=1)
    pos_bnf = rm.execute_entry(bnf_sig, option_ltp=600.0, lots=1)
    assert pos_sx is not None and pos_bnf is not None
    # Paper fill adds +1.0 slippage (501.0 / 601.0): SENSEX 1L SL cap = 5000/20 = 250 -> trig 251.0; BNF uncapped 10% floor -> 60.1
    assert pos_sx.sl_trigger_price == 251.0
    assert pos_bnf.sl_trigger_price == 60.1

    # Breach SENSEX ₹5,000 cap -> closes ONLY SENSEX, keeps BANKNIFTY active & system unhalted
    pos_sx.unrealized_pnl = -5200.0
    assert rm.check_mtm_kill_switch() is True
    assert "SENSEX" not in rm.positions
    assert "BANKNIFTY" in rm.positions
    assert rm.halted is False
    assert rm.sl_hit_today_by_index.get("SENSEX") is True
    assert rm.can_take_new_trade("SENSEX", check_time=fri) is False
    assert rm.can_take_new_trade("NIFTY", check_time=fri) is True

    # 4. REST API endpoints for weekday schedule & enabled-indices (including SENSEX) + runtime persistence
    app = create_app(orch)
    app.dependency_overrides[get_db] = lambda: None
    with TestClient(app) as client:
        r_en = client.post("/api/settings/enabled-indices", json={"nifty": True, "banknifty": True, "sensex": False})
        assert r_en.status_code == 200 and r_en.json()["enabled_indices"]["SENSEX"] is False
        assert r_en.json()["snapshot"]["weekday_schedule"]["today"] in {"Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"}

        r_wd = client.post(
            "/api/settings/weekday-schedule",
            json={
                "enabled": False,
                "index_weekdays": {"SENSEX": ["Mon", "Wed"]},
                "index_weekday_band_pct": {"NIFTY": {"Wed": 0.80}},
            },
        )
        assert r_wd.status_code == 200 and r_wd.json()["ok"] is True
        assert r_wd.json()["weekday_schedule"]["enabled"] is False
        assert r_wd.json()["weekday_schedule"]["index_weekdays"]["SENSEX"] == ["Mon", "Wed"]
        assert r_wd.json()["weekday_schedule"]["index_weekday_band_pct"]["NIFTY"] == {"Wed": 0.8}
        assert rm.can_take_new_trade("NIFTY", check_time=thu) is True  # Schedule disabled -> Thu allowed for NIFTY

    # Restart restores SENSEX toggle, weekday schedule, & per-weekday band overrides
    orch_restarted = TradingSystemOrchestrator(settings=AppSettings(
        mode="PAPER",
        token_file_path=str(tmp_path / "tok2.json"),
        data_dir=str(tmp_path / "d2"),
        log_dir=str(tmp_path / "l2"),
    ))
    assert orch_restarted.risk_manager.get_enabled_indices()["SENSEX"] is False
    re_ws = orch_restarted.risk_manager.get_weekday_schedule()
    assert re_ws["enabled"] is False
    assert re_ws["index_weekdays"]["SENSEX"] == ["Mon", "Wed"]
    assert re_ws["index_weekday_band_pct"]["NIFTY"] == {"Wed": 0.8}
    assert "SENSEX" in INDEX_SPECS


def test_oauth_single_flight_lock_and_low_ram_chromium_flags(tmp_path: Path, monkeypatch) -> None:
    """Verify concurrent OAuth logins serialize to a single browser and use low-RAM Chromium flags."""
    import threading
    import time as _t
    import broker.auth as auth_mod
    from broker.auth import ShoonyaAuthenticator, _quit_driver_safely

    s = AppSettings(
        mode="LIVE",
        shoonya_user_id="FA_TEST",
        shoonya_account_id="FA_TEST",
        shoonya_password="pwd",
        shoonya_totp_secret="JBSWY3DPEHPK3PXP",
        shoonya_api_key="FA_TEST_U",
        shoonya_secret_key="sec",
        token_file_path=str(tmp_path / "tok.json"),
        data_dir=str(tmp_path / "d"),
        log_dir=str(tmp_path / "l"),
    )

    class _DummyApi:
        def injectOAuthHeader(self, *args, **kwargs):
            return None

        def get_limits(self, *args, **kwargs):
            return {"stat": "Ok"}

    auth = ShoonyaAuthenticator(s, _DummyApi(), sleep_fn=lambda _: None)

    calls = {"login": 0}
    in_flight = {"active": 0, "max_active": 0}

    def _fake_login() -> str:
        in_flight["active"] += 1
        in_flight["max_active"] = max(in_flight["max_active"], in_flight["active"])
        calls["login"] += 1
        _t.sleep(0.15)
        auth.save_token("FRESH_TOK_123", use_bearer=True)
        in_flight["active"] -= 1
        return "FRESH_TOK_123"

    monkeypatch.setattr(auth, "login_via_selenium", _fake_login)

    results = []
    threads = [threading.Thread(target=lambda: results.append(auth.ensure_authenticated())) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=5)

    # All 3 concurrent callers get the token, max 1 login in-flight, and only 1 browser run
    assert results == ["FRESH_TOK_123", "FRESH_TOK_123", "FRESH_TOK_123"]
    assert in_flight["max_active"] == 1
    assert calls["login"] == 1

    # Verify _quit_driver_safely terminates lingering chromedriver service process
    proc_state = {"quit": False, "terminated": False}

    class _FakeProc:
        def poll(self):
            return None

        def terminate(self):
            proc_state["terminated"] = True

        def wait(self, timeout=3):
            return 0

    class _FakeDriver:
        service = type("Svc", (), {"process": _FakeProc()})()

        def quit(self):
            proc_state["quit"] = True

    _quit_driver_safely(_FakeDriver())
    assert proc_state["quit"] is True and proc_state["terminated"] is True

    # Verify low-RAM Chromium flags are present in broker/auth.py
    src = Path(auth_mod.__file__).read_text(encoding="utf-8")
    for flag in (
        "--window-size=800,600",
        "--renderer-process-limit=1",
        "--js-flags=--max-old-space-size=128",
        "--blink-settings=imagesEnabled=false",
    ):
        assert flag in src


def test_live_slippage_audit_tracking_and_api(tmp_path: Path) -> None:
    """Verify signal-LTP vs fill slippage math, cross-day persistence, benchmark verdicts, and CSV/JSON API."""
    from fastapi.testclient import TestClient
    from broker.instrument_mapper import InstrumentContract
    from engine.risk_manager import ActivePosition, PositionState
    from main import TradingSystemOrchestrator
    from ui.dashboard import create_app

    d_dir = tmp_path / "data"
    l_dir = tmp_path / "logs"
    settings = AppSettings(
        mode="PAPER",
        token_file_path=str(tmp_path / "tok.json"),
        data_dir=str(d_dir),
        log_dir=str(l_dir),
    )
    orch = TradingSystemOrchestrator(settings=settings)
    rm = orch.risk_manager
    contract = InstrumentContract(
        index_name="NIFTY",
        tradingsymbol="NIFTY10DEC26C24500",
        token="1001",
        exchange="NFO",
        lot_size=65,
        strike=24500,
        option_type="CE",
        expiry=date(2026, 12, 10),
    )

    # 1. Simulate active position with signal_entry_ltp=200.0, filled at 201.5 (+1.5pt entry slip)
    #    and exit trigger/LTP=240.0, filled at 239.0 (+1.0pt exit slip) -> +2.5pt RT total (Rs 162.50)
    pos = ActivePosition(
        trade_id="TRD-SLIP0001",
        index_name="NIFTY",
        contract=contract,
        signal_type="CE",
        state=PositionState.OPEN_FULL,
        initial_qty=65,
        remaining_qty=65,
        entry_order_id="ORD-E1",
        entry_limit_price=203.0,
        entry_submitted_monotonic=0.0,
        entry_avg_price=201.5,
        entry_time=datetime.now(IST),
        last_ltp=240.0,
        highest_ltp=240.0,
        signal_entry_ltp=200.0,
    )
    with rm._lock:
        rm.positions[pos.index_name] = pos
        rec = rm._close_position_record_locked(
            pos, exit_price=239.0, exit_reason="MANUAL_EXIT", signal_exit_ltp=240.0
        )

    assert rec.signal_entry_ltp == 200.0
    assert rec.signal_exit_ltp == 240.0
    assert rec.entry_slippage_pts == 1.5
    assert rec.exit_slippage_pts == 1.0
    assert rec.total_slippage_pts == 2.5
    assert rec.total_slippage_rs == 162.5

    # Daily CSV export includes the new slippage columns without DictWriter error
    daily_csv = rm.export_daily_trades_csv().read_text(encoding="utf-8")
    assert "signal_entry_ltp" in daily_csv and "total_slippage_rs" in daily_csv
    assert "162.5" in daily_csv

    # Ledger file saved on disk & summary returns GREEN for NIFTY (2.5 <= 3.0)
    assert (d_dir / "live_slippage_ledger.json").exists()
    summary = rm.get_slippage_audit_summary(days=28)
    assert summary["total_trades"] == 1
    assert summary["verdict"] == "GREEN"
    assert summary["by_index"]["NIFTY"]["status"] == "GREEN"
    assert summary["by_index"]["NIFTY"]["avg_rt_pts"] == 2.5
    assert summary["by_index"]["NIFTY"]["total_slippage_rs"] == 162.5

    # 2. Verify persistence across fresh restart AND across rolled session_date
    exported_session = rm.export_session_state()
    assert len(exported_session["slippage_ledger"]) == 1

    # Fresh RiskManager with empty disk dir restores ledger even when session_date differs (new day)
    settings_fresh = AppSettings(
        mode="PAPER",
        token_file_path=str(tmp_path / "tok2.json"),
        data_dir=str(tmp_path / "data_fresh"),
        log_dir=str(tmp_path / "logs_fresh"),
    )
    orch_fresh = TradingSystemOrchestrator(settings=settings_fresh)
    orch_fresh._restore_runtime_state(
        {
            "session_date": "1999-01-01",
            "mode": "PAPER",
            "risk_session": exported_session,
        }
    )
    restored_sum = orch_fresh.risk_manager.get_slippage_audit_summary(days=28)
    assert restored_sum["total_trades"] == 1
    assert restored_sum["recent_trades"][0]["trade_id"] == "TRD-SLIP0001"

    # 3. Verify AMBER/RED benchmark classification when adding a BANKNIFTY volatile-exceeding trade
    bnf_contract = InstrumentContract(
        index_name="BANKNIFTY",
        tradingsymbol="BANKNIFTY29DEC26C52500",
        token="1002",
        exchange="NFO",
        lot_size=30,
        strike=52500,
        option_type="CE",
        expiry=date(2026, 12, 29),
    )
    pos_bnf = ActivePosition(
        trade_id="TRD-SLIP0002",
        index_name="BANKNIFTY",
        contract=bnf_contract,
        signal_type="CE",
        state=PositionState.OPEN_FULL,
        initial_qty=30,
        remaining_qty=30,
        entry_order_id="ORD-E2",
        entry_limit_price=310.0,
        entry_submitted_monotonic=0.0,
        entry_avg_price=308.0,
        entry_time=datetime.now(IST),
        last_ltp=320.0,
        highest_ltp=320.0,
        signal_entry_ltp=300.0,
    )
    with rm._lock:
        rm.positions[pos_bnf.index_name] = pos_bnf
        rm._close_position_record_locked(
            pos_bnf, exit_price=316.0, exit_reason="MANUAL_EXIT", signal_exit_ltp=320.0
        )
    # BANKNIFTY RT = (308 - 300) + (320 - 316) = 12.0 > 10.0 -> RED
    sum_red = rm.get_slippage_audit_summary(days=28)
    assert sum_red["by_index"]["BANKNIFTY"]["status"] == "RED"
    assert sum_red["verdict"] == "RED"

    # 4. FastAPI TestClient endpoints: /api/status, /api/slippage/summary, /api/slippage/csv
    app = create_app(orch)
    with TestClient(app) as client:
        st_r = client.get("/api/status")
        assert st_r.status_code == 200
        assert st_r.json()["slippage_audit"]["total_trades"] == 2

        sum_r = client.get("/api/slippage/summary?days=28")
        assert sum_r.status_code == 200
        sj = sum_r.json()
        assert sj["ok"] is True
        assert sj["total_trades"] == 2
        assert sj["by_index"]["NIFTY"]["status"] == "GREEN"
        assert sj["by_index"]["BANKNIFTY"]["status"] == "RED"

        csv_r = client.get("/api/slippage/csv?days=28")
        assert csv_r.status_code == 200
        assert "text/csv" in csv_r.headers.get("content-type", "")
        for col in (
            "signal_entry_ltp",
            "entry_price",
            "signal_exit_ltp",
            "exit_price",
            "total_slippage_pts",
            "total_slippage_rs",
            "TRD-SLIP0001",
            "TRD-SLIP0002",
        ):
            assert col in csv_r.text


def test_daily_eod_summary_good_bad_and_api(tmp_path: Path, monkeypatch) -> None:
    """Verify post-close EOD trade summary + Good/Bad review builder, Telegram formatter, and REST API."""
    from fastapi.testclient import TestClient
    from engine.risk_manager import TradeRecord
    from main import TradingSystemOrchestrator
    from ui.dashboard import create_app

    settings = AppSettings(
        mode="PAPER",
        token_file_path=str(tmp_path / "tok.json"),
        data_dir=str(tmp_path / "data"),
        log_dir=str(tmp_path / "logs"),
        telegram_bot_token="123:ABC",
        telegram_chat_id="999",
    )
    orch = TradingSystemOrchestrator(settings=settings)
    today_str = datetime.now(IST).strftime("%Y-%m-%d")
    orch.risk_manager.completed_trades.extend(
        [
            TradeRecord(
                trade_id="T-EOD-WIN",
                date=today_str,
                index_name="NIFTY",
                tradingsymbol="NIFTY08DEC26C25700",
                signal_type="CE",
                quantity=65,
                entry_time="09:40:00",
                entry_price=121.0,
                exit_time="13:15:00",
                exit_price=195.0,
                gross_pnl=4810.0,
                charges_est=95.0,
                net_pnl=4715.0,
                exit_reason="SUPERTREND_TRAIL",
                mode="PAPER",
                signal_entry_ltp=120.0,
                signal_exit_ltp=195.5,
                entry_slippage_pts=1.0,
                exit_slippage_pts=0.5,
                total_slippage_pts=1.5,
                total_slippage_rs=97.5,
            ),
            TradeRecord(
                trade_id="T-EOD-LOSS",
                date=today_str,
                index_name="SENSEX",
                tradingsymbol="SENSEX10DEC26P83800",
                signal_type="PE",
                quantity=20,
                entry_time="10:15:00",
                entry_price=255.0,
                exit_time="11:05:00",
                exit_price=190.0,
                gross_pnl=-1300.0,
                charges_est=55.0,
                net_pnl=-1355.0,
                exit_reason="INITIAL_SL",
                mode="PAPER",
                signal_entry_ltp=250.0,
                signal_exit_ltp=192.5,
                entry_slippage_pts=5.0,
                exit_slippage_pts=2.5,
                total_slippage_pts=7.5,
                total_slippage_rs=150.0,
            ),
        ]
    )

    summary = orch.build_daily_eod_summary()
    assert summary["verdict"] == "GREEN_DAY"
    assert summary["total_trades"] == 2
    assert summary["wins"] == 1
    assert summary["losses"] == 1
    assert summary["net_pnl"] == 3360.0
    assert any("NIFTY08DEC26C25700" in g for g in summary["good"])
    assert any("SENSEX10DEC26P83800" in b for b in summary["bad"])
    assert any("High slippage" in b for b in summary["bad"])

    tg_text = orch.format_eod_review_telegram(summary)
    assert "Good of the Day" in tg_text and "Bad / Watch-outs" in tg_text
    assert "NIFTY08DEC26C25700" in tg_text and "SENSEX10DEC26P83800" in tg_text

    sent_msgs = []
    monkeypatch.setattr(orch.notifier, "send_sync", lambda msg: sent_msgs.append(msg) or True)

    app = create_app(orch)
    with TestClient(app) as client:
        st_r = client.get("/api/status")
        assert st_r.status_code == 200
        assert st_r.json()["eod_summary"]["verdict"] == "GREEN_DAY"

        eod_r = client.get("/api/eod/summary")
        assert eod_r.status_code == 200
        assert eod_r.json()["ok"] is True
        assert len(eod_r.json()["good"]) >= 1 and len(eod_r.json()["bad"]) >= 1

        send_r = client.post("/api/eod/send-telegram")
        assert send_r.status_code == 200
        assert send_r.json()["ok"] is True
        assert len(sent_msgs) == 1


def test_itm_strike_offset_and_0dte_next_expiry_roll(tmp_path: Path, monkeypatch) -> None:
    """Verify compute_itm_strike (-200 NF / -300 BNF / -300 SX), 0-DTE roll, master-zip 2-expiry cache, RiskManager, backtest & API."""
    import io
    import zipfile
    from fastapi.testclient import TestClient
    from broker.instrument_mapper import compute_itm_strike
    from database.connection import get_db
    from engine.indicators import Candle
    from engine.strategy_orb import ORBSignal
    from main import TradingSystemOrchestrator
    from scripts.backtest_nifty_04011 import _build_supertrend_series, run_portfolio_daily_cap_backtest
    from ui.dashboard import create_app

    # 1. Pure ITM strike helper across indices
    assert compute_itm_strike(25810.0, 50, "CE", 200) == 25600
    assert compute_itm_strike(25810.0, 50, "PE", 200) == 26000
    assert compute_itm_strike(64420.0, 100, "CE", 300) == 64100
    assert compute_itm_strike(64420.0, 100, "PE", 300) == 64700
    assert compute_itm_strike(84530.0, 100, "CE", 300) == 84200
    assert compute_itm_strike(84530.0, 100, "PE", 300) == 84800
    assert compute_itm_strike(25810.0, 50, "CE", 0) == 25800

    # 2. 0-DTE expiry rolling (NIFTY Tuesday, SENSEX Thursday, BANKNIFTY monthly last-Tuesday)
    assert get_target_expiry("NIFTY", ref_date=date(2026, 12, 15), roll_0dte_to_next=False) == date(2026, 12, 15)
    assert get_target_expiry("NIFTY", ref_date=date(2026, 12, 15), roll_0dte_to_next=True) == date(2026, 12, 22)
    assert get_target_expiry("NIFTY", ref_date=date(2026, 12, 14), roll_0dte_to_next=True) == date(2026, 12, 15)
    assert get_target_expiry("SENSEX", ref_date=date(2026, 12, 17), roll_0dte_to_next=False) == date(2026, 12, 17)
    assert get_target_expiry("SENSEX", ref_date=date(2026, 12, 17), roll_0dte_to_next=True) == date(2026, 12, 24)
    assert get_target_expiry("BANKNIFTY", ref_date=date(2026, 11, 24), roll_0dte_to_next=False) == date(2026, 11, 24)
    assert get_target_expiry("BANKNIFTY", ref_date=date(2026, 11, 24), roll_0dte_to_next=True) == date(2026, 12, 29)

    # 3. Master-zip loads 2 expiries so runtime toggle on 0-DTE day switches immediately
    prod_settings = AppSettings(
        mode="PAPER",
        token_file_path=str(tmp_path / "tok.json"),
        data_dir=str(tmp_path / "d"),
        log_dir=str(tmp_path / "l"),
    )
    client = ShoonyaClient(prod_settings)
    mapper = InstrumentMapper(client, settings=prod_settings)

    nfo_csv = "\n".join([
        "Exchange,Token,LotSize,Symbol,TradingSymbol,Expiry,Instrument,OptionType,StrikePrice",
        "NFO,1001,65,NIFTY,NIFTY15DEC26C25600,15-DEC-2026,OPTIDX,CE,25600",
        "NFO,1002,65,NIFTY,NIFTY22DEC26C25600,22-DEC-2026,OPTIDX,CE,25600",
        "NFO,1003,65,NIFTY,NIFTY29DEC26C25600,29-DEC-2026,OPTIDX,CE,25600",
        "NFO,2001,30,BANKNIFTY,BANKNIFTY29DEC26P64700,29-DEC-2026,OPTIDX,PE,64700",
    ])
    bfo_csv = "\n".join([
        "Exchange,Token,LotSize,Symbol,TradingSymbol,Expiry,Instrument,OptionType,StrikePrice",
        "BFO,3001,20,BSXOPT,SENSEX26D1784200CE,17-DEC-2026,OPTIDX,CE,84200",
        "BFO,3002,20,BSXOPT,SENSEX26D2484200CE,24-DEC-2026,OPTIDX,CE,84200",
    ])

    def _zip_bytes(fname: str, txt: str) -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr(fname, txt)
        return buf.getvalue()

    class _Resp:
        def __init__(self, payload: bytes) -> None:
            self.content = payload
        def raise_for_status(self) -> None:
            return None

    import requests
    monkeypatch.setattr(
        requests,
        "get",
        lambda url, timeout=20: _Resp(_zip_bytes("BFO.txt", bfo_csv) if "BFO" in url else _zip_bytes("NFO.txt", nfo_csv)),
    )
    loaded = mapper.refresh_instrument_cache(ref_date=date(2026, 12, 15), use_master_zip=True)
    assert loaded >= 4
    c_roll = mapper.resolve_contract_by_strike("NIFTY", 25600, "CE", ref_date=date(2026, 12, 15), allow_searchscrip=False)
    assert c_roll.expiry == date(2026, 12, 22) and c_roll.tradingsymbol == "NIFTY22DEC26C25600"
    prod_settings.roll_0dte_to_next_expiry = False
    c_same = mapper.resolve_contract_by_strike("NIFTY", 25600, "CE", ref_date=date(2026, 12, 15), allow_searchscrip=False)
    assert c_same.expiry == date(2026, 12, 15) and c_same.tradingsymbol == "NIFTY15DEC26C25600"
    prod_settings.roll_0dte_to_next_expiry = True

    # 4. Live RiskManager NIFTY_04011_ST entry picks ATM on 0-DTE roll (Dec 15 -> Dec 22), ITM-200 on non-0-DTE (Dec 16)
    rm = RiskManager(prod_settings, client, mapper)
    sig_nf = ORBSignal(
        index_name="NIFTY",
        signal_type="CE",
        candle_time=_ist_dt(2026, 12, 15, 9, 30, 0),
        spot_close=25805.0,
        orh=25800.0,
        orl=25650.0,
        vwap=25740.0,
        rsi=65.0,
        india_vix=14.5,
        strategy_mode="NIFTY_04011_ST",
    )
    # Default atm_on_0dte_roll=True -> ATM 25800 on 0-DTE Dec 15 roll to Dec 22
    assert prod_settings.atm_on_0dte_roll is True
    pos = rm.execute_entry(sig_nf, lots=1, option_ltp=195.0)
    assert pos is not None
    assert pos.contract.strike == 25800
    assert pos.contract.expiry == date(2026, 12, 22)

    # Disabling atm_on_0dte_roll restores ITM-200 (25600) on 0-DTE Dec 15 roll
    prod_settings.atm_on_0dte_roll = False
    rm_itm = RiskManager(prod_settings, client, mapper)
    pos_itm_0dte = rm_itm.execute_entry(sig_nf, lots=1, option_ltp=275.0)
    assert pos_itm_0dte is not None
    assert pos_itm_0dte.contract.strike == 25600
    assert pos_itm_0dte.contract.expiry == date(2026, 12, 22)
    prod_settings.atm_on_0dte_roll = True

    # Non-0-DTE day (Wed Dec 16) still uses ITM-200 (25600) even with atm_on_0dte_roll=True
    sig_nf_non0 = ORBSignal(
        index_name="NIFTY",
        signal_type="CE",
        candle_time=_ist_dt(2026, 12, 16, 9, 30, 0),
        spot_close=25805.0,
        orh=25800.0,
        orl=25650.0,
        vwap=25740.0,
        rsi=65.0,
        india_vix=14.5,
        strategy_mode="NIFTY_04011_ST",
    )
    assert mapper.get_effective_itm_offset("NIFTY", ref_date=date(2026, 12, 16)) == 200
    rm_non0 = RiskManager(prod_settings, client, mapper)
    pos_non0 = rm_non0.execute_entry(sig_nf_non0, lots=1, option_ltp=275.0)
    assert pos_non0 is not None
    assert pos_non0.contract.strike == 25600
    assert pos_non0.contract.expiry == date(2026, 12, 22)

    assert rm.is_index_scheduled_today("NIFTY", check_time=_ist_dt(2026, 12, 15, 9, 30, 0)) is True
    assert rm.is_index_scheduled_today("NIFTY", check_time=_ist_dt(2026, 12, 17, 9, 30, 0)) is False
    assert rm.is_index_scheduled_today("BANKNIFTY", check_time=_ist_dt(2026, 12, 17, 9, 30, 0)) is False
    assert rm.is_index_scheduled_today("SENSEX", check_time=_ist_dt(2026, 12, 17, 9, 30, 0)) is True

    # 5. Backtest engine uses ATM on 0-DTE roll by default, ITM-200 when atm_on_0dte_roll=False
    candles = []
    for i in range(20):
        ts = _ist_dt(2026, 12, 15, 9, 15, 0) + timedelta(minutes=5 * i)
        px = 25800.0 if i == 0 else (25920.0 + i * 5.0)
        candles.append(Candle(timestamp=ts, open=px - 5.0, high=px + 10.0, low=px - 10.0, close=px, volume=1000))
    st_map = _build_supertrend_series(candles, period=10, multiplier=4.0)
    vix_map = {c.timestamp: 14.5 for c in candles}
    bt_trades_atm, _ = run_portfolio_daily_cap_backtest(
        indices=("NIFTY",),
        lots=1,
        daily_loss_cap=5000.0,
        candles_by_idx={"NIFTY": candles},
        st10_4_by_idx={"NIFTY": st_map},
        vix_map=vix_map,
        itm_offsets_by_idx={"NIFTY": 200},
        roll_0dte_to_next_expiry=True,
        atm_on_0dte_roll=True,
    )
    assert len(bt_trades_atm) == 1
    assert bt_trades_atm[0]["strike"] == 25900  # spot_in=25925 -> ATM = 25900 CE on 0-DTE roll
    assert bt_trades_atm[0]["tradingsymbol"] == "NIFTY22DEC26C25900"

    bt_trades, _ = run_portfolio_daily_cap_backtest(
        indices=("NIFTY",),
        lots=1,
        daily_loss_cap=5000.0,
        candles_by_idx={"NIFTY": candles},
        st10_4_by_idx={"NIFTY": st_map},
        vix_map=vix_map,
        itm_offsets_by_idx={"NIFTY": 200},
        roll_0dte_to_next_expiry=True,
        atm_on_0dte_roll=False,
    )
    assert len(bt_trades) == 1
    assert bt_trades[0]["strike"] == 25700  # spot_in=25925 -> atm=25900 -> ITM-200 = 25700 CE
    assert bt_trades[0]["tradingsymbol"] == "NIFTY22DEC26C25700"  # Rolled past 0-DTE Dec 15

    # 6. Strategy config API reads & updates ITM offsets, 0-DTE roll, atm_on_0dte_roll, and Plan B flag
    orch = TradingSystemOrchestrator(settings=prod_settings)
    app = create_app(orch)
    app.dependency_overrides[get_db] = lambda: None
    with TestClient(app) as api_c:
        g = api_c.get("/api/settings/strategy")
        assert g.status_code == 200
        cfg = g.json()["strategy_config"]
        assert cfg["use_weekday_schedule"] is True
        assert cfg["nifty_itm_offset"] == 200
        assert cfg["banknifty_itm_offset"] == 300
        assert cfg["sensex_itm_offset"] == 300
        assert cfg["roll_0dte_to_next_expiry"] is True
        assert cfg["atm_on_0dte_roll"] is True

        p = api_c.post("/api/settings/strategy", json={"nifty_itm_offset": 150, "roll_0dte_to_next_expiry": False, "atm_on_0dte_roll": False})
        assert p.status_code == 200 and p.json()["ok"] is True
        assert orch.settings.nifty_itm_offset == 150
        assert orch.settings.roll_0dte_to_next_expiry is False
        assert orch.settings.atm_on_0dte_roll is False


def test_inject_oauth_header_clears_stale_quick_susertoken(tmp_path: Path) -> None:
    """Verify injectOAuthHeader preserves _quick_susertoken when ws_susertoken is omitted, and clears when ws_susertoken='' or empty update_credentials."""
    from broker.shoonya_client import CompatibleNorenApi, ShoonyaClient

    api = CompatibleNorenApi(user_id="FA53975")
    api._quick_susertoken = "STALE_0840_QUICK_TOK"
    api.injectOAuthHeader(
        "NEW_BEARER_TOK",
        "FA53975",
        "FA53975",
        susertoken="NEW_SUSER_TOK",
        use_bearer=True,
        ws_susertoken="NEW_QUICK_TOK",
    )
    assert api._quick_susertoken == "NEW_QUICK_TOK"
    assert api.susertoken == "NEW_SUSER_TOK"
    assert api.access_token == "NEW_BEARER_TOK"

    # Calling injectOAuthHeader without ws_susertoken preserves the QuickAuth WS token
    api.injectOAuthHeader(
        "NEW_BEARER_2",
        "FA53975",
        "FA53975",
        susertoken="OAUTH_SUSER_2",
        use_bearer=True,
    )
    assert api._quick_susertoken == "NEW_QUICK_TOK"
    assert api.susertoken == "OAUTH_SUSER_2"

    # Passing ws_susertoken="" explicitly clears it
    api.injectOAuthHeader("NEW_BEARER_3", "FA53975", "FA53975", use_bearer=True, ws_susertoken="")
    assert api._quick_susertoken == ""
    assert api.susertoken == "NEW_BEARER_3"

    settings = _make_settings(tmp_path, mode="LIVE", shoonya_user_id="FA53975", shoonya_access_token="")
    client = ShoonyaClient(settings, raw_api=api)
    api._quick_susertoken = "LEAKED"
    client.update_credentials(settings)
    assert api._quick_susertoken == ""


def test_ws_auth_rejection_retries_alternate_token_before_urgent_reauth(
    tmp_path: Path, monkeypatch
) -> None:
    """Verify WS ck=NOT_OK retries alternate token first, ignores stale sockets, and passes urgent=True only after retry fails."""
    import json as _json
    import time as _time
    import websocket
    from broker.shoonya_client import CompatibleNorenApi, ShoonyaClient

    created_ws: List[Any] = []
    sent_connects: List[Dict[str, Any]] = []
    reauth_calls: List[Tuple[bool, str]] = []

    class _FakeWsApp:
        def __init__(self, url: str, on_open=None, on_message=None, on_error=None, on_close=None) -> None:
            self.url = url
            self.on_open = on_open
            self.on_message = on_message
            self.on_error = on_error
            self.on_close = on_close
            self.closed = False
            created_ws.append(self)

        def send(self, raw: str) -> None:
            sent_connects.append(_json.loads(raw))

        def close(self) -> None:
            self.closed = True

        def run_forever(self, **_kwargs: Any) -> None:
            if self.on_open:
                self.on_open(self)

    monkeypatch.setattr(websocket, "WebSocketApp", _FakeWsApp)

    api = CompatibleNorenApi(user_id="FA53975")
    api.injectOAuthHeader(
        "ACCESS_TOK_B",
        "FA53975",
        "FA53975",
        susertoken="SUSER_TOK_A",
        use_bearer=True,
        ws_susertoken="SUSER_TOK_A",
    )
    api._reauth_callback = lambda urgent=False, failed_token="": (
        reauth_calls.append((urgent, failed_token)) or False
    )

    client = ShoonyaClient(_make_settings(tmp_path, mode="LIVE", shoonya_user_id="FA53975"), raw_api=api)
    client.start_websocket()
    _time.sleep(0.08)
    assert len(created_ws) == 1
    assert sent_connects[0]["susertoken"] == "SUSER_TOK_A"

    # First ck=NOT_OK should retry attempt 2 with ACCESS_TOK_B WITHOUT invoking reauth
    first_ws = created_ws[0]
    first_ws.on_message(first_ws, _json.dumps({"t": "ck", "s": "NOT_OK"}))
    _time.sleep(0.15)
    assert len(created_ws) == 2
    assert sent_connects[1]["susertoken"] == "ACCESS_TOK_B"
    assert reauth_calls == []

    # Second socket succeeds (ck=OK), then late _on_close from stale first_ws must NOT flip ws_connected
    second_ws = created_ws[1]
    second_ws.on_message(second_ws, _json.dumps({"t": "ck", "s": "OK"}))
    assert client.ws_connected is True
    first_ws.on_close(first_ws)
    assert client.ws_connected is True

    # New WS cycle where both attempts get ck=NOT_OK -> triggers _reauth_callback(urgent=True, failed_token=...)
    reauth_calls.clear()
    created_ws.clear()
    sent_connects.clear()
    client.start_websocket()
    _time.sleep(0.08)
    created_ws[0].on_message(created_ws[0], _json.dumps({"t": "ck", "s": "NOT_OK"}))
    _time.sleep(0.15)
    assert len(created_ws) == 2
    created_ws[1].on_message(created_ws[1], _json.dumps({"t": "ck", "s": "NOT_OK"}))
    _time.sleep(0.10)
    assert len(reauth_calls) == 1
    assert reauth_calls[0][0] is True
    assert reauth_calls[0][1] == "ACCESS_TOK_B"


def test_multi_instance_session_transfer_and_reclaim(tmp_path: Path) -> None:
    """When another AutoORB instance starts for the same user_id, old instance yields cleanly and can reclaim via UI API."""
    from fastapi.testclient import TestClient
    from database.connection import get_db
    from ui.dashboard import create_app

    shared_dir = tmp_path / "shared_state"
    s_a = _make_settings(shared_dir, mode="LIVE", shoonya_user_id="FA53975")
    s_b = _make_settings(shared_dir, mode="LIVE", shoonya_user_id="FA53975")

    orch_a = TradingSystemOrchestrator(settings=s_a, enable_session_lease=True)
    assert orch_a.check_session_ownership(force=True) is True
    assert orch_a.session_transferred is False

    # Simulate Instance A having active auth + WS + counting calls
    reauth_a_calls = {"n": 0}
    limits_a_calls = {"n": 0}
    orch_a.auth.ensure_authenticated = lambda **_kw: (reauth_a_calls.__setitem__("n", reauth_a_calls["n"] + 1) or "TOK")
    orch_a.client.ws_connected = True
    orig_get_limits = orch_a.client.api.get_limits
    orch_a.client.api.get_limits = lambda *_a, **_kw: (limits_a_calls.__setitem__("n", limits_a_calls["n"] + 1) or {"stat": "Ok"})

    # Instance B starts against same shared store -> claims lease
    orch_b = TradingSystemOrchestrator(settings=s_b, enable_session_lease=True)
    assert orch_b.instance_id != orch_a.instance_id
    assert orch_b.check_session_ownership(force=True) is True

    # Instance A detects transfer on ownership check AND skips _handle_reauth & REST snapshots
    assert orch_a.check_session_ownership(force=True) is False
    assert orch_a.session_transferred is True
    assert orch_a.client.session_paused is True
    assert orch_a.client.ws_connected is False
    assert orch_a._handle_reauth(urgent=True, failed_token="OLD") is False
    assert reauth_a_calls["n"] == 0
    snap_paused = orch_a.client.get_live_broker_snapshot(force=True)
    assert snap_paused["connected"] is False
    assert "transferred" in snap_paused["error"].lower()
    assert limits_a_calls["n"] == 0

    status_a = orch_a.get_status_snapshot()
    assert status_a["session_ownership"]["transferred"] is True
    assert status_a["session_ownership"]["is_owner"] is False
    assert status_a["session_ownership"]["active_owner"]["instance_id"] == orch_b.instance_id

    # Restore mock get_limits and stub reclaim login/ws so unit test never touches external network
    orch_a.client.api.get_limits = orig_get_limits
    reclaim_calls = {"login": 0, "ws": 0}
    orch_a.run_daily_login = lambda force_refresh=False, claim_if_transferred=False: (
        reclaim_calls.__setitem__("login", reclaim_calls["login"] + 1) or "TOK_RECLAIMED"
    )
    orch_a.run_ws_connect_and_backfill = lambda: reclaim_calls.__setitem__("ws", reclaim_calls["ws"] + 1)
    app_a = create_app(orch_a)
    app_a.dependency_overrides[get_db] = lambda: None
    with TestClient(app_a) as client_a:
        res = client_a.post("/api/session/reclaim")
        assert res.status_code == 200
        body = res.json()
        assert body["ok"] is True
        assert body["snapshot"]["session_ownership"]["is_owner"] is True
        assert body["snapshot"]["session_ownership"]["transferred"] is False
    assert reclaim_calls["login"] == 1 and reclaim_calls["ws"] == 1

    assert orch_a.session_transferred is False
    assert orch_a.client.session_paused is False
    assert orch_b.check_session_ownership(force=True) is False
    assert orch_b.session_transferred is True
    assert orch_b.client.session_paused is True











