"""Unit tests verifying live-broker order safety, 401 re-auth urgency, SL retry, and two-way reconciliation."""

from __future__ import annotations

import sys
import threading
import time
from datetime import date, datetime, time as dt_time, timedelta
from pathlib import Path
from typing import Any, Dict, List
from unittest.mock import MagicMock

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from broker.instrument_mapper import InstrumentContract, InstrumentMapper
from broker.shoonya_client import CompatibleNorenApi, ShoonyaClient
from config.settings import IST, AppSettings
from engine.risk_manager import ActivePosition, PositionState, RiskManager
from engine.strategy_orb import ORBSignal
from main import TradingSystemOrchestrator
from services.broker_archive_store import BrokerArchiveStore


def _ist_dt(year: int, month: int, day: int, hour: int, minute: int, second: int = 0) -> datetime:
    return IST.localize(datetime(year, month, day, hour, minute, second))


def _make_settings(tmp_path: Path, **overrides: Any) -> AppSettings:
    defaults: Dict[str, Any] = {
        "mode": "LIVE",
        "strategy_profile": "NIFTY_04011_ST",
        "token_file_path": str(tmp_path / "daily_token.json"),
        "data_dir": str(tmp_path / "data"),
        "log_dir": str(tmp_path / "logs"),
        "sebi_algo_id": "ALGO_TEST_2026",
        "shoonya_user_id": "TESTUSER",
        "shoonya_account_id": "TESTUSER",
        "enable_nifty_trading": True,
        "enable_banknifty_trading": True,
        "enable_sensex_trading": True,
        "use_weekday_schedule": False,
        "capital": 100000.0,
        "max_daily_loss": 5000.0,
        "nifty_04011_be_trigger_mtm": 5000.0,
        "nifty_04011_be_lock_mtm": 300.0,
        "nifty_04011_be_after_time": dt_time(12, 0, 0),
        "entry_cancel_timeout_sec": 20.0,
        "entry_modify_timeout_sec": 10.0,
    }
    defaults.update(overrides)
    return AppSettings(**defaults)


def _sample_contract(index_name: str = "NIFTY", tsym: str = "NIFTY08DEC26C26050", qty: int = 65) -> InstrumentContract:
    unit_lot = {"NIFTY": 65, "BANKNIFTY": 30, "SENSEX": 25}.get(index_name, qty)
    return InstrumentContract(
        index_name=index_name,
        tradingsymbol=tsym,
        token="42458",
        exchange="BFO" if index_name == "SENSEX" else "NFO",
        lot_size=unit_lot,
        strike=26050,
        option_type="CE",
        expiry=date(2026, 12, 8),
    )


def _sample_live_pos(
    index_name: str = "NIFTY",
    tsym: str = "NIFTY08DEC26C26050",
    qty: int = 65,
    entry_px: float = 64.10,
    sl_oid: str | None = "SL_100",
    sl_trig: float = 0.5,
) -> ActivePosition:
    c = _sample_contract(index_name=index_name, tsym=tsym, qty=qty)
    return ActivePosition(
        trade_id="TRD-TEST0001",
        index_name=index_name,
        contract=c,
        signal_type="CE",
        state=PositionState.OPEN_FULL,
        initial_qty=qty,
        remaining_qty=qty,
        entry_order_id="ENT_100",
        entry_limit_price=entry_px + 2.0,
        entry_submitted_monotonic=time.monotonic() - 120.0,
        entry_avg_price=entry_px,
        entry_time=datetime.now(IST) - timedelta(minutes=10),
        sl_order_id=sl_oid,
        sl_trigger_price=sl_trig,
        sl_limit_price=max(0.05, sl_trig - 5.0),
        last_ltp=entry_px + 2.0,
        highest_ltp=entry_px + 65.0,
        product_type="M",
        position_key=index_name,
        strategy_mode="NIFTY_04011_ST",
        pure_supertrend_trail=True,
        highest_mtm=4186.0,
        signal_entry_ltp=entry_px - 1.0,
    )


def test_live_exit_failure_keeps_position_exiting_and_retries_to_close(tmp_path: Path) -> None:
    """LIVE exit on 401/failed place_order MUST keep position open in EXITING, raise alert, and retry cleanly."""
    mock_api = MagicMock()
    mock_api.access_token = "LIVE_TOK"
    mock_api.cancel_order.return_value = {"stat": "Ok", "result": "SL_100"}
    mock_api.place_order.return_value = None  # Simulate 401/None failure
    mock_api.get_order_book.return_value = [{"norenordno": "SL_100", "status": "CANCELED"}]
    mock_api.get_positions.return_value = [{"tsym": "NIFTY08DEC26C26050", "netqty": "65"}]

    settings = _make_settings(tmp_path)
    client = ShoonyaClient(settings, raw_api=mock_api)
    notifier = MagicMock()
    rm = RiskManager(settings, client, InstrumentMapper(client), notifier=notifier)
    pos = _sample_live_pos()
    rm.positions["NIFTY"] = pos

    closed = rm.exit_position("NIFTY", reason="BE_PROFIT_LOCK")
    assert closed is False
    assert "NIFTY" in rm.positions
    assert rm.positions["NIFTY"].state == PositionState.EXITING
    assert len(rm.completed_trades) == 0
    alerts = rm.get_execution_alerts()
    assert len(alerts) == 1
    assert alerts[0]["code"] == "LIVE_EXIT_PLACE_FAILED"
    assert notifier.send_async.called

    # Session recovers -> pending exit retry succeeds and closes cleanly
    mock_api.place_order.return_value = {"stat": "Ok", "norenordno": "SELL_200"}
    mock_api.get_order_book.return_value = [
        {"norenordno": "SL_100", "status": "CANCELED"},
        {"norenordno": "SELL_200", "status": "COMPLETE", "avgprc": "65.50"},
    ]
    retried = rm.check_pending_exits(now_monotonic=pos.last_exit_attempt_monotonic + 6.0)
    assert retried is True
    assert "NIFTY" not in rm.positions
    assert len(rm.completed_trades) == 1
    assert rm.completed_trades[0].exit_price == 65.50
    assert rm.completed_trades[0].exit_reason == "BE_PROFIT_LOCK"
    assert rm.get_execution_alerts() == []


def test_live_exit_does_not_sell_twice_when_sl_already_complete(tmp_path: Path) -> None:
    """If resting SL already filled COMPLETE right before manual/BE exit, do NOT place duplicate SELL."""
    mock_api = MagicMock()
    mock_api.access_token = "LIVE_TOK"
    mock_api.cancel_order.return_value = {"stat": "Not_Ok", "emsg": "Cannot cancel completed order"}
    mock_api.get_order_book.return_value = [
        {"norenordno": "SL_100", "status": "COMPLETE", "avgprc": "66.00"},
    ]

    settings = _make_settings(tmp_path)
    client = ShoonyaClient(settings, raw_api=mock_api)
    rm = RiskManager(settings, client, InstrumentMapper(client))
    pos = _sample_live_pos()
    pos.state = PositionState.OPEN_FULL_BREAKEVEN
    pos.be_profit_locked = True
    rm.positions["NIFTY"] = pos

    closed = rm.exit_position("NIFTY", reason="UI_MANUAL_EXIT")
    assert closed is True
    assert mock_api.place_order.call_count == 0
    assert "NIFTY" not in rm.positions
    assert len(rm.completed_trades) == 1
    assert rm.completed_trades[0].exit_price == 66.00
    assert rm.completed_trades[0].exit_reason == "BE_PROFIT_LOCK"


def test_live_exit_blocks_sell_when_sl_still_open_preventing_margin_shortfall(tmp_path: Path) -> None:
    """If CancelOrder fails (401) and SL-LMT stays OPEN on Shoonya, do NOT send SELL (prevents short margin rej)."""
    mock_api = MagicMock()
    mock_api.access_token = "LIVE_TOK"
    mock_api.cancel_order.side_effect = RuntimeError("401 Unauthorized")
    mock_api.get_order_book.return_value = [
        {"norenordno": "SL_100", "status": "TRIGGER_PENDING"},
    ]
    mock_api.get_positions.return_value = [{"tsym": "NIFTY08DEC26C26050", "netqty": "65"}]

    settings = _make_settings(tmp_path)
    client = ShoonyaClient(settings, raw_api=mock_api)
    rm = RiskManager(settings, client, InstrumentMapper(client))
    rm.positions["NIFTY"] = _sample_live_pos()

    closed = rm.exit_position("NIFTY", reason="BE_PROFIT_LOCK")
    assert closed is False
    assert mock_api.place_order.call_count == 0
    assert "NIFTY" in rm.positions
    assert rm.positions["NIFTY"].state == PositionState.EXITING
    alerts = rm.get_execution_alerts()
    assert alerts[0]["code"] == "LIVE_SL_CANCEL_FAILED"
    assert "SL_100" in alerts[0]["action"]


def test_live_exit_rejected_sell_order_keeps_position_open(tmp_path: Path) -> None:
    """Even when place_order returns Ok, if Shoonya immediately marks SELL REJECTED, do NOT mark closed."""
    mock_api = MagicMock()
    mock_api.access_token = "LIVE_TOK"
    mock_api.cancel_order.return_value = {"stat": "Ok", "result": "SL_100"}
    mock_api.place_order.return_value = {"stat": "Ok", "norenordno": "SELL_REJ"}
    mock_api.get_order_book.return_value = [
        {"norenordno": "SL_100", "status": "CANCELED"},
        {"norenordno": "SELL_REJ", "status": "REJECTED", "rejreason": "RMS:Margin Shortfall"},
    ]
    mock_api.get_positions.return_value = [{"tsym": "NIFTY08DEC26C26050", "netqty": "65"}]

    settings = _make_settings(tmp_path)
    client = ShoonyaClient(settings, raw_api=mock_api)
    rm = RiskManager(settings, client, InstrumentMapper(client))
    rm.positions["NIFTY"] = _sample_live_pos()

    closed = rm.exit_position("NIFTY", reason="EOD_1515_SQUAREOFF")
    assert closed is False
    assert "NIFTY" in rm.positions
    assert rm.positions["NIFTY"].state == PositionState.EXITING
    assert len(rm.completed_trades) == 0
    alerts = rm.get_execution_alerts()
    assert alerts[0]["code"] == "LIVE_EXIT_REJECTED"
    assert "Margin Shortfall" in alerts[0]["detail"]


def test_live_be_modify_failure_does_not_claim_success_and_retries(tmp_path: Path) -> None:
    """Failed 12:00 BE SL modify keeps original exchange sl_trigger_price, sends warning, and retries."""
    mock_api = MagicMock()
    mock_api.access_token = "LIVE_TOK"
    mock_api.modify_order.return_value = None  # 401 failure
    mock_api.get_order_book.return_value = [{"norenordno": "SL_100", "status": "TRIGGER_PENDING"}]

    settings = _make_settings(tmp_path, nifty_04011_profit_lock_tiers="")
    client = ShoonyaClient(settings, raw_api=mock_api)
    notifier = MagicMock()
    rm = RiskManager(settings, client, InstrumentMapper(client), notifier=notifier)
    pos = _sample_live_pos()
    rm.positions["NIFTY"] = pos

    client.update_ltp("NFO|42458", 75.0)
    rm.on_option_tick("NIFTY", 75.0, tick_time=_ist_dt(2026, 12, 8, 12, 0, 2))

    assert pos.be_profit_locked is True
    assert pos.be_sl_modify_retry_needed is True
    assert pos.sl_trigger_price == 0.5  # NOT falsely updated to 66.4!
    sent_text = notifier.send_async.call_args[0][0]
    assert "FAILED" in sent_text
    assert "SL moved" not in sent_text

    # Auth recovers -> check_pending_exits retries ModifyOrder after 10s
    mock_api.modify_order.return_value = {"stat": "Ok", "result": "SL_100"}
    retried = rm.check_pending_exits(now_monotonic=pos.last_be_modify_retry_monotonic + 11.0)
    assert retried is True
    assert pos.be_sl_modify_retry_needed is False
    assert pos.sl_trigger_price == 66.4
    assert rm.get_execution_alerts() == []


def test_live_initial_sl_failure_sets_retry_flag_and_attaches_on_retry(tmp_path: Path) -> None:
    """Failed initial SL placement sets needs_sl_retry + critical alert, then attaches on check_pending_exits."""
    mock_api = MagicMock()
    mock_api.access_token = "LIVE_TOK"
    mock_api.place_order.return_value = None  # SL placement fails

    settings = _make_settings(tmp_path)
    client = ShoonyaClient(settings, raw_api=mock_api)
    rm = RiskManager(settings, client, InstrumentMapper(client))
    pos = _sample_live_pos(sl_oid=None, sl_trig=0.0)
    rm.positions["NIFTY"] = pos

    rm._place_initial_sl_locked(pos)
    assert pos.sl_order_id is None
    assert pos.needs_sl_retry is True
    alerts = rm.get_execution_alerts()
    assert len(alerts) == 1 and alerts[0]["code"] == "INITIAL_SL_FAILED"

    mock_api.place_order.return_value = {"stat": "Ok", "norenordno": "SL_NEW_99"}
    retried = rm.check_pending_exits(now_monotonic=pos.last_sl_retry_monotonic + 6.0)
    assert retried is True
    assert pos.sl_order_id == "SL_NEW_99"
    assert pos.needs_sl_retry is False
    assert rm.get_execution_alerts() == []


def test_live_pending_entry_timeout_transitions_if_filled_before_cancel(tmp_path: Path) -> None:
    """If an entry filled on Shoonya right as cancel timeout fired, promote to OPEN_FULL + place SL."""
    mock_api = MagicMock()
    mock_api.access_token = "LIVE_TOK"
    mock_api.place_order.return_value = {"stat": "Ok", "norenordno": "SL_AFTER_FILL"}
    mock_api.cancel_order.return_value = {"stat": "Not_Ok", "emsg": "Order already filled"}
    mock_api.get_order_book.return_value = [
        {"norenordno": "ENT_100", "status": "COMPLETE", "avgprc": "64.10"},
    ]

    settings = _make_settings(tmp_path)
    client = ShoonyaClient(settings, raw_api=mock_api)
    rm = RiskManager(settings, client, InstrumentMapper(client))
    pos = _sample_live_pos(sl_oid=None, sl_trig=0.0)
    pos.state = PositionState.ENTERING
    pos.entry_submitted_monotonic = 1000.0
    rm.positions["NIFTY"] = pos

    # First mock get_order_book returning COMPLETE only when checking after cancel
    mock_api.get_order_book.side_effect = [
        [{"norenordno": "ENT_100", "status": "OPEN"}],  # _check_entry_fill_locked initial poll
        [{"norenordno": "ENT_100", "status": "COMPLETE", "avgprc": "64.10"}],  # post-cancel check
        [{"norenordno": "ENT_100", "status": "COMPLETE", "avgprc": "64.10"}],  # _check_entry_fill_locked promote
    ]
    rm.check_pending_entries(now_monotonic=1025.0)
    assert "NIFTY" in rm.positions
    assert rm.positions["NIFTY"].state == PositionState.OPEN_FULL
    assert rm.positions["NIFTY"].sl_order_id == "SL_AFTER_FILL"


def test_reconcile_detects_orphan_position_and_manual_broker_exit(tmp_path: Path) -> None:
    """Two-way reconciliation detects both Shoonya orphan netqty and manual broker closes."""
    mock_api = MagicMock()
    mock_api.access_token = "LIVE_TOK"
    mock_api.cancel_order.return_value = {"stat": "Ok"}
    mock_api.get_order_book.return_value = []
    # Part A: Internal is empty, broker holds orphan 65 qty NIFTY option
    mock_api.get_positions.return_value = [
        {"tsym": "NIFTY08DEC26C26050", "exch": "NFO", "netqty": "65", "urmtom": "-1200.0"}
    ]

    settings = _make_settings(tmp_path)
    client = ShoonyaClient(settings, raw_api=mock_api)
    rm = RiskManager(settings, client, InstrumentMapper(client))

    disc = rm.reconcile_positions(check_broker_orphans=True)
    assert len(disc) == 1
    assert "ORPHAN BROKER POSITION" in disc[0]
    assert rm.get_execution_alerts()[0]["code"] == "ORPHAN_BROKER_POSITION"

    # Once user exits manually on Shoonya terminal -> alert auto-clears
    mock_api.get_positions.return_value = []
    disc2 = rm.reconcile_positions(check_broker_orphans=True)
    assert disc2 == []
    assert rm.get_execution_alerts() == []

    # Part B: Internal has open BNF pos, user closes manually on Shoonya -> 2 misses close cleanly & cancel SL
    bnf_pos = _sample_live_pos("BANKNIFTY", "BANKNIFTY29DEC26P64200", qty=30, entry_px=861.6, sl_oid="SL_BNF")
    rm.positions["BANKNIFTY"] = bnf_pos
    mock_api.get_positions.return_value = [{"tsym": "BANKNIFTY29DEC26P64200", "netqty": "0", "daysellavgprc": "834.75"}]
    rm.reconcile_positions()
    assert "BANKNIFTY" in rm.positions  # First miss waits for confirmation
    rm.reconcile_positions()
    assert "BANKNIFTY" not in rm.positions  # Confirmed closed, dangling SL cancelled
    mock_api.cancel_order.assert_called_with(orderno="SL_BNF")
    assert rm.completed_trades[-1].exit_reason == "MANUAL_BROKER_EXIT"
    assert rm.completed_trades[-1].exit_price == 834.75


def test_toggle_mode_blocks_live_positions_without_liquidating(tmp_path: Path) -> None:
    """Switching LIVE -> PAPER when an open LIVE position exists must fail instead of exiting."""
    s = _make_settings(tmp_path, mode="LIVE", shoonya_user_id="")
    orch = TradingSystemOrchestrator(settings=s)
    orch.risk_manager.positions["NIFTY"] = _sample_live_pos()
    orch.risk_manager.exit_position = MagicMock()  # type: ignore[method-assign]

    ok, msg = orch.toggle_mode()
    assert ok is False
    assert "LIVE" in msg
    assert s.mode == "LIVE"
    assert orch.risk_manager.exit_position.call_count == 0


def test_reauth_urgent_bypasses_cooldown_and_never_returns_true_on_same_dead_token(tmp_path: Path) -> None:
    """Urgent 401 re-auth on PlaceOrder/CancelOrder works immediately, reuses concurrent refresh, and avoids stale True."""
    s = _make_settings(tmp_path, mode="LIVE", shoonya_user_id="")
    orch = TradingSystemOrchestrator(settings=s)
    orch.client.api.access_token = "OLD_DEAD_TOK"

    # Simulate failed auth -> _last_reauth_ok = False
    orch.auth.ensure_authenticated = MagicMock(return_value=None)  # type: ignore[method-assign]
    assert orch._handle_reauth(urgent=False, failed_token="OLD_DEAD_TOK") is False

    # Within normal cooldown, urgent=True (>5s or after backoff) still attempts, never waits 120s
    orch._last_reauth_time = time.monotonic() - 6.0
    def _succeed_refresh(force_refresh: bool = True) -> str:
        s.shoonya_access_token = "FRESH_TOK"
        orch.client.api.access_token = "FRESH_TOK"
        return "FRESH_TOK"

    orch.auth.ensure_authenticated = MagicMock(side_effect=_succeed_refresh)  # type: ignore[method-assign]
    assert orch._handle_reauth(urgent=True, failed_token="OLD_DEAD_TOK") is True
    assert orch._token_generation == 1

    # Concurrent second caller arriving with failed_token="OLD_DEAD_TOK" reuses FRESH_TOK without re-logging in
    orch.auth.ensure_authenticated.reset_mock()
    assert orch._handle_reauth(urgent=True, failed_token="OLD_DEAD_TOK") is True
    assert orch.auth.ensure_authenticated.call_count == 0

    # Caller with same current live token within 5s cooldown must NOT falsely return True (prevents retry loop confusion)
    orch._last_reauth_time = time.monotonic()
    assert orch._handle_reauth(urgent=True, failed_token="FRESH_TOK") is False


def test_reauth_cooldown_skip_never_resets_timer_or_deadlocks(tmp_path: Path) -> None:
    """Skipped 15s cooldown calls must NEVER bump _last_reauth_time or starve later urgent/normal re-auth."""
    s = _make_settings(tmp_path, mode="LIVE", shoonya_user_id="")
    orch = TradingSystemOrchestrator(settings=s)
    orch.client.api.access_token = "TOK1"
    orch._last_reauth_ok = True
    original_ts = time.monotonic() - 10.0
    orch._last_reauth_time = original_ts

    def _succeed_refresh(force_refresh: bool = True, notify_on_success: bool = True) -> str:
        assert notify_on_success is False
        s.shoonya_access_token = "TOK2"
        orch.client.api.access_token = "TOK2"
        return "TOK2"

    orch.auth.ensure_authenticated = MagicMock(side_effect=_succeed_refresh)  # type: ignore[method-assign]

    # Within 15s cooldown -> skipped, MUST NOT bump _last_reauth_time
    assert orch._handle_reauth(urgent=False, failed_token="TOK1") is False
    assert orch._last_reauth_time == original_ts
    assert orch.auth.ensure_authenticated.call_count == 0

    # Urgent PlaceOrder arrives while >5s has already elapsed since original attempt -> MUST NOT be starved!
    assert orch._handle_reauth(urgent=True, failed_token="TOK1") is True
    assert orch.auth.ensure_authenticated.call_count == 1
    assert orch._token_generation == 1

    # Reset back to simulate normal non-urgent polling passing 16s total after a skip at 10s
    orch.auth.ensure_authenticated.reset_mock()
    orch.client.api.access_token = "TOK2"
    prev_ts = time.monotonic() - 16.0
    orch._last_reauth_time = prev_ts
    assert orch._handle_reauth(urgent=False, failed_token="TOK2") is True
    assert orch.auth.ensure_authenticated.call_count == 1
    assert orch._last_reauth_time > prev_ts


def test_post_401_json_triggers_reauth_only_once() -> None:
    """A single HTTP 401 JSON response whose reauth returns False must invoke _reauth_callback only once."""
    api = CompatibleNorenApi(user_id="FA53975")
    api.injectOAuthHeader("DEAD_TOK", "FA53975", "FA53975", use_bearer=True)

    reauth_mock = MagicMock(return_value=False)
    api._reauth_callback = reauth_mock

    resp = MagicMock()
    resp.status_code = 401
    resp.text = '{"stat":"Not_Ok","emsg":"Session Expired :  Invalid Session Key"}'
    resp.json.return_value = {"stat": "Not_Ok", "emsg": "Session Expired :  Invalid Session Key"}
    api._session.post = MagicMock(return_value=resp)  # type: ignore[method-assign]

    res = api._post("PositionBook", {"uid": "FA53975", "actid": "FA53975"}, _allow_jkey_fallback=False)
    assert res == {"stat": "Not_Ok", "emsg": "Session Expired :  Invalid Session Key"}
    assert reauth_mock.call_count == 1


def test_fetch_oauth_code_and_genacstok_strip_stale_bearer_header() -> None:
    """QuickAuth and GenAcsTok must clear any stale Authorization: Bearer header before posting."""
    api = CompatibleNorenApi(user_id="FA53975", api_key="FA53975_U", secret_key="S" * 64)
    api.injectOAuthHeader("OLD_EXPIRED_TOK", "FA53975", "FA53975", use_bearer=True)
    assert api._session.headers.get("Authorization") == "Bearer OLD_EXPIRED_TOK"

    seen_auth_headers: List[Any] = []

    def _mock_post(url: str, data: str = "", timeout: int = 15) -> MagicMock:
        seen_auth_headers.append(api._session.headers.get("Authorization"))
        r = MagicMock()
        if url.endswith("QuickAuth"):
            r.json.return_value = {"stat": "Ok", "code": "AUTH_CODE_123", "susertoken": "WS_TOK"}
        else:
            r.json.return_value = {"stat": "Ok", "access_token": "NEW_BEARER_TOK", "susertoken": "WS_TOK"}
        return r

    api._session.post = MagicMock(side_effect=_mock_post)  # type: ignore[method-assign]

    code = api.fetch_oauth_code_direct("FA53975", "pwd", "123456")
    assert code == "AUTH_CODE_123"
    tok_resp = api.getAccessToken(code)
    assert tok_resp["access_token"] == "NEW_BEARER_TOK"
    assert seen_auth_headers == [None, None]


def test_stepped_profit_lock_tiers_escalate_live_and_backtest(tmp_path: Path) -> None:
    """Per-index 12:00+ stepped profit-lock tiers (4k->300, 7.5k->3k, 12k->6k) ratchet SL, scale by lots, and persist."""
    default_cfg = AppSettings()
    assert default_cfg.nifty_04011_profit_lock_tiers == "4000:300,7500:3000,12000:6000"

    mock_api = MagicMock()
    mock_api.access_token = "LIVE_TOK"
    mock_api.modify_order.return_value = {"stat": "Ok", "result": "SL_100"}

    settings = _make_settings(tmp_path)
    client = ShoonyaClient(settings, raw_api=mock_api)
    rm = RiskManager(settings, client, InstrumentMapper(client), notifier=MagicMock())
    # 1 lot NIFTY (65 qty) @ entry 100.0 -> SL starts at 0.50
    pos = _sample_live_pos(index_name="NIFTY", tsym="NIFTY10DEC26C25800", qty=65, entry_px=100.0, sl_oid="SL_100", sl_trig=0.5)
    pos.highest_mtm = 0.0
    pos.last_ltp = 100.0
    pos.highest_ltp = 100.0
    rm.positions["NIFTY"] = pos

    # Before 12:00 with +5,200 MTM -> stays unlocked
    client.update_ltp("NFO|42458", 180.0)
    rm.on_option_tick("NIFTY", 180.0, tick_time=_ist_dt(2026, 12, 10, 11, 30, 0))
    assert pos.be_profit_locked is False

    # Reset peak to < 4,000 (+3,575) after 12:00 -> stays unlocked
    pos.highest_mtm = 0.0
    pos.highest_ltp = 100.0
    client.update_ltp("NFO|42458", 155.0)
    rm.on_option_tick("NIFTY", 155.0, tick_time=_ist_dt(2026, 12, 10, 12, 1, 0))
    assert pos.be_profit_locked is False
    assert mock_api.modify_order.call_count == 0

    # Cross Tier 1 (>= +4,000): 100 + 62 = 162 (+4,030 MTM) -> locks +300 (SL = round(100 + 300/65, 1) = 104.6)
    client.update_ltp("NFO|42458", 162.0)
    rm.on_option_tick("NIFTY", 162.0, tick_time=_ist_dt(2026, 12, 10, 12, 5, 0))
    assert pos.be_profit_locked is True
    assert pos.profit_lock_level_mtm == 300.0
    assert pos.profit_lock_tier_trigger == 4000.0
    assert pos.sl_trigger_price == 104.6

    # Cross Tier 2 (>= +7,500): 100 + 116 = 216 (+7,540 MTM) -> ratchets UP to +3,000 (SL = round(100 + 3000/65, 1) = 146.2)
    client.update_ltp("NFO|42458", 216.0)
    rm.on_option_tick("NIFTY", 216.0, tick_time=_ist_dt(2026, 12, 10, 12, 30, 0))
    assert pos.profit_lock_level_mtm == 3000.0
    assert pos.profit_lock_tier_trigger == 7500.0
    assert pos.sl_trigger_price == 146.2

    # Cross Tier 3 (>= +12,000): 100 + 185 = 285 (+12,025 MTM) -> ratchets UP to +6,000 (SL = round(100 + 6000/65, 1) = 192.3)
    client.update_ltp("NFO|42458", 285.0)
    rm.on_option_tick("NIFTY", 285.0, tick_time=_ist_dt(2026, 12, 10, 13, 0, 0))
    assert pos.profit_lock_level_mtm == 6000.0
    assert pos.profit_lock_tier_trigger == 12000.0
    assert pos.sl_trigger_price == 192.3
    assert mock_api.modify_order.call_count == 3

    # Persist & restore preserves locked tier fields across restart
    saved = rm.export_session_state()
    rm2 = RiskManager(settings, ShoonyaClient(settings, raw_api=mock_api), InstrumentMapper(client))
    assert rm2.restore_session_state(saved) == 1
    restored = rm2.positions["NIFTY"]
    assert restored.profit_lock_level_mtm == 6000.0
    assert restored.profit_lock_tier_trigger == 12000.0

    # In LIVE mode, exchange SL-LMT SL_100 is sitting at 192.3 -> once exchange fills SL_100, reconcile closes as BE_PROFIT_LOCK!
    mock_api.get_positions.return_value = [{"tsym": "NIFTY10DEC26C25800", "netqty": "0"}]
    mock_api.get_order_book.return_value = [
        {"norenordno": "SL_100", "status": "COMPLETE", "avgprc": "192.1"},
    ]
    client.update_ltp("NFO|42458", 192.0)
    rm.on_option_tick("NIFTY", 192.0, tick_time=_ist_dt(2026, 12, 10, 13, 15, 0))
    rm.reconcile_positions()
    assert "NIFTY" not in rm.positions
    assert rm.completed_trades[-1].exit_reason == "BE_PROFIT_LOCK"
    assert rm.completed_trades[-1].exit_price == 192.1

    # 2-lot scaling in RiskManager + Radar
    pos_2l = _sample_live_pos(index_name="NIFTY", tsym="NIFTY10DEC26C25800", qty=130, entry_px=100.0, sl_oid="SL_2L", sl_trig=0.5)
    pos_2l.initial_qty = 130
    pos_2l.highest_mtm = 8100.0  # >= 8,000 (2-lot Tier 1)
    mock_api.modify_order.reset_mock()
    rm.positions["NIFTY"] = pos_2l
    client.update_ltp("NFO|42458", 160.0)
    rm.on_option_tick("NIFTY", 160.0, tick_time=_ist_dt(2026, 12, 10, 13, 20, 0))
    assert pos_2l.profit_lock_level_mtm == 600.0
    assert pos_2l.profit_lock_tier_trigger == 8000.0
    assert pos_2l.sl_trigger_price == 104.6

    orch = TradingSystemOrchestrator(settings=_make_settings(tmp_path / "orch_tiers", mode="PAPER", shoonya_user_id=""))
    orch.set_index_lots("NIFTY", 2)
    snap2 = orch.get_status_snapshot()
    assert snap2["indices"]["NIFTY"]["radar"]["effective_profit_lock_tiers"] == [
        [8000.0, 600.0],
        [15000.0, 6000.0],
        [24000.0, 12000.0],
    ]
    assert snap2["strategy_config"]["nifty_04011_profit_lock_tiers"] == "4000:300,7500:3000,12000:6000"

    # Backtest engine honors stepped profit_lock_tiers ((4000,300), (7500,3000), (12000,6000))
    from scripts.backtest_nifty_04011 import _build_supertrend_series, run_portfolio_daily_cap_backtest
    from scripts.backtest_orb import Candle

    # Strong CE breakout day: 09:15 c0=25000, 09:20 rally, 12:00+ hits >=7.5k MTM then pulls back to Tier 2 floor (+3k)
    bars: List[Candle] = []
    spot_vals = [
        (dt_time(9, 15), 25000.0, 25010.0, 24990.0),
        (dt_time(9, 20), 25120.0, 25130.0, 25005.0),
        (dt_time(10, 0), 25200.0, 25220.0, 25115.0),
        (dt_time(11, 0), 25280.0, 25300.0, 25200.0),
        (dt_time(12, 0), 25420.0, 25460.0, 25320.0),  # peak >= 7,500
        (dt_time(12, 5), 25110.0, 25200.0, 25080.0),  # pulls back through +3,000 floor -> BE_PROFIT_LOCK!
    ]
    d_bt = date(2026, 12, 10)
    for t_bar, cls, hi, lo in spot_vals:
        bars.append(Candle(timestamp=IST.localize(datetime.combine(d_bt, t_bar)), open=cls, high=hi, low=lo, close=cls, volume=100, is_closed=True))
    st_map = _build_supertrend_series(bars, period=10, multiplier=4.0)
    bt_trades, _ = run_portfolio_daily_cap_backtest(
        indices=["NIFTY"],
        lots=1,
        daily_loss_cap=5000.0,
        candles_by_idx={"NIFTY": bars},
        st10_4_by_idx={"NIFTY": st_map},
        vix_map={},
        profit_lock_tiers=((4000.0, 300.0), (7500.0, 3000.0), (12000.0, 6000.0)),
    )
    assert len(bt_trades) == 1
    assert bt_trades[0]["reason"] == "BE_PROFIT_LOCK"
    assert bt_trades[0]["gross"] >= 2500.0  # locked Tier 2 (+3,000 minus 1pt exit slippage = ~2,935), NOT +150!


def test_book_401_raises_and_reconcile_preserves_live_position_and_skips_partial_archive(tmp_path: Path) -> None:
    """401/Not_Ok on book endpoints raises instead of returning [], protecting live reconciliation & archives."""
    import pytest

    api = CompatibleNorenApi(user_id="FA53975")
    api.injectOAuthHeader("TOK_LIVE", "FA53975", "FA53975", susertoken="WS_TOK", use_bearer=True)
    reauth_cb = MagicMock(return_value=False)
    api._reauth_callback = reauth_cb

    resp_401 = MagicMock(status_code=401, text='{"stat":"Not_Ok","emsg":"Session Expired :  Invalid Session Key"}')
    resp_401.json.return_value = {"stat": "Not_Ok", "emsg": "Session Expired :  Invalid Session Key"}
    api._session.post = MagicMock(return_value=resp_401)  # type: ignore[method-assign]

    with pytest.raises(RuntimeError, match="PositionBook"):
        api.get_positions()
    with pytest.raises(RuntimeError, match="OrderBook"):
        api.get_order_book()

    # Genuine "no data" must still return [] without raising
    resp_nodata = MagicMock(status_code=200, text='{"stat":"Not_Ok","emsg":"no data"}')
    resp_nodata.json.return_value = {"stat": "Not_Ok", "emsg": "no data"}
    api._session.post = MagicMock(return_value=resp_nodata)  # type: ignore[method-assign]
    assert api.get_positions() == []
    assert api.get_order_book() == []

    # ShoonyaClient.get_order_status handles book error gracefully (returns None)
    settings = _make_settings(tmp_path, mode="LIVE", shoonya_user_id="FA53975", shoonya_account_id="FA53975")
    client = ShoonyaClient(settings, raw_api=api)
    api._session.post = MagicMock(return_value=resp_401)  # type: ignore[method-assign]
    assert client.get_order_status("SL_BNF") is None

    # RiskManager.reconcile_positions keeps live open position intact across consecutive 401 failures
    rm = RiskManager(settings, client, InstrumentMapper(client))
    bnf_pos = _sample_live_pos(
        index_name="BANKNIFTY",
        tsym="BANKNIFTY29DEC26P63600",
        qty=30,
        entry_px=848.1,
        sl_oid="SL_BNF",
        sl_trig=84.8,
    )
    rm.positions["BANKNIFTY"] = bnf_pos
    api.cancel_order = MagicMock()  # type: ignore[method-assign]
    for _ in range(3):
        assert rm.reconcile_positions(check_broker_orphans=True) == []
    assert "BANKNIFTY" in rm.positions
    assert bnf_pos.missing_broker_reconcile_hits == 0
    assert rm.get_execution_alerts() == []
    api.cancel_order.assert_not_called()
    assert rm._get_broker_netqty_locked("BANKNIFTY29DEC26P63600") is None

    # Broker snapshot marks books_complete=False when books fail with 401 after Limits Ok, and archive skips it
    api.get_limits = MagicMock(return_value={"stat": "Ok", "cash": "80000", "request_time": "15:00:00"})  # type: ignore[method-assign]
    snap = client.get_live_broker_snapshot(force=True)
    assert snap["connected"] is True
    assert snap["books_complete"] is False

    store = BrokerArchiveStore(tmp_path / "archive_data", db_url=f"sqlite+aiosqlite:///{(tmp_path / 'archive.db').as_posix()}")
    arch_res = store.archive_live_snapshot(snap, sync=True)
    assert arch_res == {"stored": False, "reason": "incomplete_books"}


def test_live_tick_throttles_sl_orderbook_polling_away_from_sl(tmp_path: Path) -> None:
    """LIVE option ticks away from SL trigger throttle OrderBook polling, but poll immediately near SL."""
    mock_api = MagicMock()
    mock_api.access_token = "TOK_LIVE"
    mock_api.susertoken = "TOK_LIVE"
    mock_api.get_order_book.return_value = [{"norenordno": "SL_100", "status": "TRIGGER_PENDING"}]

    settings = _make_settings(tmp_path, mode="LIVE", shoonya_user_id="FA53975")
    client = ShoonyaClient(settings, raw_api=mock_api)
    rm = RiskManager(settings, client, InstrumentMapper(client))

    pos = _sample_live_pos(
        index_name="NIFTY",
        tsym="NIFTY08DEC26C26050",
        qty=65,
        entry_px=100.0,
        sl_oid="SL_100",
        sl_trig=80.0,
    )
    rm.positions["NIFTY"] = pos

    for tick_px in (150.0, 151.0, 152.0, 153.0, 154.0):
        client.update_ltp("NFO|42458", tick_px)
        rm.on_option_tick("NIFTY", tick_px, tick_time=_ist_dt(2026, 12, 11, 10, 30, 0))
    assert mock_api.get_order_book.call_count == 1
    assert "NIFTY" in rm.positions

    mock_api.get_order_book.return_value = [{"norenordno": "SL_100", "status": "COMPLETE", "avgprc": "79.5"}]
    client.update_ltp("NFO|42458", 81.0)
    rm.on_option_tick("NIFTY", 81.0, tick_time=_ist_dt(2026, 12, 11, 10, 30, 1))
    assert mock_api.get_order_book.call_count == 2
    assert "NIFTY" not in rm.positions
    assert rm.completed_trades[-1].exit_price == 79.5


def test_quickauth_failure_restores_bearer_header() -> None:
    """Failed QuickAuth handshake must restore existing Bearer header on shared requests.Session."""
    import pytest

    api = CompatibleNorenApi(user_id="FA53975", api_key="FA53975_U", secret_key="S" * 64)
    api.injectOAuthHeader("ACTIVE_BEARER_TOK", "FA53975", "FA53975", use_bearer=True)
    assert api._session.headers.get("Authorization") == "Bearer ACTIVE_BEARER_TOK"

    fail_resp = MagicMock()
    fail_resp.json.return_value = {"stat": "Not_Ok", "emsg": 'Error Occurred : 1 "unknown request"'}
    api._session.post = MagicMock(return_value=fail_resp)  # type: ignore[method-assign]

    with pytest.raises(RuntimeError, match="QuickAuth OAuth code request failed"):
        api.fetch_oauth_code_direct("FA53975", "pwd", "123456")

    # Session still retains its previous Bearer header instead of causing Invalid Acct Id
    assert api._session.headers.get("Authorization") == "Bearer ACTIVE_BEARER_TOK"


def test_snapshot_retries_orderbook_skips_cascade_preserves_books_and_throttles_401(tmp_path: Path) -> None:
    """When Limits succeeds but OrderBook returns 401 Session Expired, retry OrderBook once, cache 10s, preserve good books."""
    api = CompatibleNorenApi(user_id="FA53975")
    api.injectOAuthHeader("TOK_LIVE", "FA53975", "FA53975", susertoken="WS_TOK", use_bearer=True)
    settings = _make_settings(tmp_path, mode="LIVE", shoonya_user_id="FA53975", shoonya_account_id="FA53975")
    client = ShoonyaClient(settings, raw_api=api)

    # First populate a healthy snapshot with one completed order
    api.get_limits = MagicMock(return_value={"stat": "Ok", "cash": "80000", "request_time": "10:00:00"})  # type: ignore[method-assign]
    api.get_user_details = MagicMock(return_value={"stat": "Ok", "uname": "BALAJI"})  # type: ignore[method-assign]
    api.get_order_book = MagicMock(return_value=[{"norenordno": "ORD1", "status": "COMPLETE", "tsym": "NIFTY"}])  # type: ignore[method-assign]
    api.get_trade_book = MagicMock(return_value=[{"flid": "FL1", "norenordno": "ORD1", "tsym": "NIFTY"}])  # type: ignore[method-assign]
    api.get_positions = MagicMock(return_value=[])  # type: ignore[method-assign]
    api.get_holdings = MagicMock(return_value=[])  # type: ignore[method-assign]

    good_snap = client.get_live_broker_snapshot(force=True)
    assert good_snap["books_complete"] is True
    assert len(good_snap["orders"]) == 1

    # Now simulate session invalidation on books while Limits still returns cached 200 Ok
    api.get_order_book = MagicMock(side_effect=RuntimeError("Shoonya OrderBook failed: Session Expired : Invalid Session Key"))  # type: ignore[method-assign]
    api.get_trade_book = MagicMock()  # type: ignore[method-assign]
    api.get_positions = MagicMock()  # type: ignore[method-assign]
    api.get_holdings = MagicMock()  # type: ignore[method-assign]

    degraded = client.get_live_broker_snapshot(force=True)
    assert degraded["connected"] is True
    assert degraded["books_complete"] is False
    assert "Session Expired" in degraded["error"]
    assert len(degraded["orders"]) == 1  # preserved previous healthy book for UI stability
    # Verify OrderBook requested _retry=True & _allow_jkey_fallback=True, and remaining books were skipped
    api.get_order_book.assert_called_once_with(_retry=True, _allow_jkey_fallback=True)
    api.get_trade_book.assert_not_called()
    api.get_positions.assert_not_called()
    api.get_holdings.assert_not_called()

    # Subsequent non-forced UI /api/status polls within 10s must hit cache (no Shoonya API stampede)
    api.get_limits.reset_mock()
    api.get_order_book.reset_mock()
    for _ in range(5):
        cached = client.get_live_broker_snapshot(force=False)
        assert cached["books_complete"] is False
    api.get_limits.assert_not_called()
    api.get_order_book.assert_not_called()


def test_intraday_reauth_uses_single_attempt_and_suppresses_critical_alert(tmp_path: Path) -> None:
    """_handle_reauth passes max_attempts=1 & notify_on_failure=False so scheduler never stalls 4m or spams CRITICAL."""
    from broker.auth import ShoonyaAuthenticator

    settings = _make_settings(tmp_path, mode="LIVE", shoonya_user_id="FA53975")
    client = ShoonyaClient(settings)
    notifier = MagicMock()
    auth = ShoonyaAuthenticator(settings, client.api, notifier=notifier, sleep_fn=lambda _: None)
    auth.login_via_selenium = MagicMock(side_effect=TimeoutError(""))  # type: ignore[method-assign]

    tok = auth.ensure_authenticated(
        force_refresh=True,
        notify_on_success=False,
        max_attempts=1,
        notify_on_failure=False,
    )
    assert tok is None
    assert auth.login_via_selenium.call_count == 1
    assert "TimeoutError" in auth.last_login_status
    notifier.send_async.assert_not_called()

    # Orchestrator _handle_reauth wires max_attempts=1 and notify_on_failure=False
    orch = TradingSystemOrchestrator(settings=_make_settings(tmp_path / "orch_reauth", mode="LIVE", shoonya_user_id=""))
    orch.client.api.access_token = "DEAD_TOK"
    orch.auth.ensure_authenticated = MagicMock(return_value=None)  # type: ignore[method-assign]
    assert orch._handle_reauth(urgent=False, failed_token="DEAD_TOK") is False
    orch.auth.ensure_authenticated.assert_called_once_with(
        force_refresh=True,
        notify_on_success=False,
        max_attempts=1,
        notify_on_failure=False,
    )


def test_telegram_notifier_retries_transient_connection_reset(tmp_path: Path, monkeypatch: Any) -> None:
    """TelegramNotifier retries transient ConnectionResetError(104) on both send_sync and send_document_sync."""
    import requests
    from utils.notifier import TelegramNotifier

    sleeps: List[float] = []
    attempts = {"msg": 0, "doc": 0}
    uploaded_bytes: List[bytes] = []

    class _OkResp:
        status_code = 200
        text = '{"ok":true}'

    def _fake_post(url: str, data=None, json=None, files=None, timeout=None):  # type: ignore[no-untyped-def]
        if url.endswith("/sendMessage"):
            attempts["msg"] += 1
            if attempts["msg"] < 3:
                raise requests.exceptions.ConnectionError(
                    "Connection aborted.",
                    ConnectionResetError(104, "Connection reset by peer"),
                )
            return _OkResp()
        attempts["doc"] += 1
        _name, fh, _mime = files["document"]
        body = fh.read()
        if attempts["doc"] == 1:
            raise ConnectionResetError(104, "Connection reset by peer")
        uploaded_bytes.append(body)
        return _OkResp()

    monkeypatch.setattr("utils.notifier.requests.post", _fake_post)

    notifier = TelegramNotifier(
        bot_token="12345:TESTTOKEN",
        chat_id="987654",
        sleep_fn=lambda sec: sleeps.append(sec),
    )
    try:
        assert notifier.send_sync("<b>EOD Square-Off</b>") is True
        assert attempts["msg"] == 3
        assert sleeps == [0.5, 1.5]

        sleeps.clear()
        csv_file = tmp_path / "eod.csv"
        csv_file.write_bytes(b"trade_id,pnl\nT1,-2506.51\n")
        assert notifier.send_document_sync(csv_file, caption="<b>Daily CSV</b>") is True
        assert attempts["doc"] == 2
        assert sleeps == [0.5]
        assert uploaded_bytes == [b"trade_id,pnl\nT1,-2506.51\n"]
    finally:
        notifier.stop()


def test_combined_profit_lock_stepped_live_persistence_and_backtest(tmp_path: Path) -> None:
    """Combined Portfolio MTM Stepped Profit Lock (8k->4k, 12k->6k, 16k->8k, +4k->+2k) works in config, live, and backtest."""
    from config.settings import compute_combined_profit_lock
    from scripts.backtest_nifty_04011 import _build_supertrend_series, run_portfolio_daily_cap_backtest
    from scripts.backtest_orb import Candle

    # 1. Exact stepped formula checks
    assert compute_combined_profit_lock(7999.0) == (0.0, None)
    assert compute_combined_profit_lock(8000.0) == (8000.0, 4000.0)
    assert compute_combined_profit_lock(11999.0) == (8000.0, 4000.0)
    assert compute_combined_profit_lock(12000.0) == (12000.0, 6000.0)
    assert compute_combined_profit_lock(15999.0) == (12000.0, 6000.0)
    assert compute_combined_profit_lock(16000.0) == (16000.0, 8000.0)
    assert compute_combined_profit_lock(20000.0) == (20000.0, 10000.0)
    assert compute_combined_profit_lock(24500.0) == (24000.0, 12000.0)

    # 2. Live RiskManager: multi-index arms 4k -> raises 6k -> raises 8k -> exits all legs on pullback + persists
    mock_api = MagicMock()
    mock_api.access_token = "LIVE_TOK"
    mock_api.cancel_order.return_value = {"stat": "Ok"}
    mock_api.place_order.side_effect = [
        {"stat": "Ok", "norenordno": "EX_NF"},
        {"stat": "Ok", "norenordno": "EX_BNF"},
    ]
    mock_api.get_order_book.return_value = [
        {"norenordno": "SL_NF", "status": "CANCELED"},
        {"norenordno": "SL_BNF", "status": "CANCELED"},
        {"norenordno": "EX_NF", "status": "COMPLETE", "avgprc": "160.0"},
        {"norenordno": "EX_BNF", "status": "COMPLETE", "avgprc": "635.0"},
    ]

    settings = _make_settings(
        tmp_path,
        combined_profit_lock_enabled=True,
        combined_profit_lock_start_mtm=8000.0,
        combined_profit_lock_step_mtm=4000.0,
        combined_profit_lock_ratio=0.50,
    )
    client = ShoonyaClient(settings, raw_api=mock_api)
    notifier = MagicMock()
    rm = RiskManager(settings, client, InstrumentMapper(client), notifier=notifier)

    pos_nf = _sample_live_pos(index_name="NIFTY", tsym="NIFTY15DEC26P25900", qty=65, entry_px=100.0, sl_oid="SL_NF", sl_trig=0.5)
    pos_bnf = _sample_live_pos(index_name="BANKNIFTY", tsym="BANKNIFTY29DEC26P64500", qty=30, entry_px=500.0, sl_oid="SL_BNF", sl_trig=50.0)
    pos_bnf.trade_id = "TRD-TEST0002"
    pos_bnf.contract = InstrumentContract(
        index_name="BANKNIFTY",
        tradingsymbol="BANKNIFTY29DEC26P64500",
        token="55555",
        exchange="NFO",
        lot_size=30,
        strike=64500,
        option_type="PE",
        expiry=date(2026, 12, 29),
    )
    rm.positions["NIFTY"] = pos_nf
    rm.positions["BANKNIFTY"] = pos_bnf

    # Morning 10:30 IST (before 12:00 per-index lock): NF +65*100=+6500, BNF +30*200=+6000 => Combined +12,500 -> arms 6,000 floor!
    client.update_ltp("NFO|42458", 200.0)
    client.update_ltp("NFO|55555", 700.0)
    t_morning = _ist_dt(2026, 12, 15, 10, 30, 0)
    rm.on_option_tick("NIFTY", 200.0, tick_time=t_morning)
    rm.on_option_tick("BANKNIFTY", 700.0, tick_time=t_morning)
    status1 = rm.get_combined_profit_lock_status()
    assert status1["peak_mtm"] == 12500.0
    assert status1["locked_tier_trigger"] == 12000.0
    assert status1["locked_floor_mtm"] == 6000.0
    assert rm.halted is False

    # Surge to +16,100 (NF +7800, BNF +8300 -> 100+120=220, 500+276.67=776.67) => ratchets to 8,000 floor!
    client.update_ltp("NFO|42458", 220.0)
    client.update_ltp("NFO|55555", 777.0)
    rm.on_option_tick("NIFTY", 220.0, tick_time=_ist_dt(2026, 12, 15, 10, 45, 0))
    rm.on_option_tick("BANKNIFTY", 777.0, tick_time=_ist_dt(2026, 12, 15, 10, 45, 0))
    status2 = rm.get_combined_profit_lock_status()
    assert status2["peak_mtm"] >= 16000.0
    assert status2["locked_tier_trigger"] == 16000.0
    assert status2["locked_floor_mtm"] == 8000.0

    # Persist & restore before trigger preserves peak + 8k floor
    saved_state = rm.export_session_state()
    rm_restored = RiskManager(settings, ShoonyaClient(settings, raw_api=mock_api), InstrumentMapper(client))
    rm_restored.restore_session_state(saved_state, session_date=datetime.now(IST).strftime("%Y-%m-%d"))
    assert rm_restored.get_combined_profit_lock_status()["locked_floor_mtm"] == 8000.0
    assert rm_restored.get_combined_profit_lock_status()["peak_mtm"] >= 16000.0

    # Pullback to +7,950 (NF 160 -> +3,900; BNF 635 -> +4,050) <= 8,000 -> liquidates BOTH & halts!
    client.update_ltp("NFO|42458", 160.0)
    client.update_ltp("NFO|55555", 635.0)
    rm.on_option_tick("NIFTY", 160.0, tick_time=_ist_dt(2026, 12, 15, 11, 15, 0))
    rm.on_option_tick("BANKNIFTY", 635.0, tick_time=_ist_dt(2026, 12, 15, 11, 15, 0))
    assert rm.halted is True
    assert rm.positions == {}
    assert len(rm.completed_trades) == 2
    assert all(t.exit_reason == "COMBINED_PROFIT_LOCK" for t in rm.completed_trades)
    assert rm.get_combined_profit_lock_status()["triggered"] is True

    # 3. Backtest engine enforces combined_profit_lock_start=8000 across NIFTY + BANKNIFTY
    d_bt = date(2026, 12, 15)
    nf_bars: List[Candle] = []
    bnf_bars: List[Candle] = []
    # 09:15 c0, 09:20 breakout up on both, 10:00 peak > 12k, 10:15 pullback below 6k floor -> COMBINED_PROFIT_LOCK
    nf_pts = [
        (dt_time(9, 15), 25000.0, 25010.0, 24990.0),
        (dt_time(9, 20), 25120.0, 25130.0, 25010.0),
        (dt_time(10, 0), 25360.0, 25420.0, 25280.0),
        (dt_time(10, 15), 25110.0, 25200.0, 25080.0),
    ]
    bnf_pts = [
        (dt_time(9, 15), 60000.0, 60020.0, 59980.0),
        (dt_time(9, 20), 60300.0, 60320.0, 60050.0),
        (dt_time(10, 0), 60900.0, 61050.0, 60700.0),
        (dt_time(10, 15), 60280.0, 60500.0, 60200.0),
    ]
    for (t_b, cls, hi, lo) in nf_pts:
        nf_bars.append(Candle(timestamp=IST.localize(datetime.combine(d_bt, t_b)), open=cls, high=hi, low=lo, close=cls, volume=100, is_closed=True))
    for (t_b, cls, hi, lo) in bnf_pts:
        bnf_bars.append(Candle(timestamp=IST.localize(datetime.combine(d_bt, t_b)), open=cls, high=hi, low=lo, close=cls, volume=100, is_closed=True))

    bt_trades, _ = run_portfolio_daily_cap_backtest(
        indices=["NIFTY", "BANKNIFTY"],
        lots=1,
        daily_loss_cap=5000.0,
        candles_by_idx={"NIFTY": nf_bars, "BANKNIFTY": bnf_bars},
        st10_4_by_idx={"NIFTY": _build_supertrend_series(nf_bars, 10, 4.0), "BANKNIFTY": _build_supertrend_series(bnf_bars, 10, 4.0)},
        vix_map={},
        combined_profit_lock_start=8000.0,
        combined_profit_lock_step=4000.0,
        combined_profit_lock_ratio=0.50,
    )
    assert len(bt_trades) == 2
    assert all(tr["reason"] == "COMBINED_PROFIT_LOCK" for tr in bt_trades)
    assert sum(tr["gross"] for tr in bt_trades) >= 3500.0
