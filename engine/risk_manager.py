"""Position sizing, SL-LMT bracket lifecycle, partial profit, trailing SL, and MTM kill-switch."""

from __future__ import annotations

import csv
import json
import math
import re
import threading
import time
import uuid
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time as dt_time, timedelta
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from broker.instrument_mapper import InstrumentContract, InstrumentMapper, compute_itm_strike, round_to_strike
from broker.shoonya_client import ShoonyaClient, is_sane_option_ltp
from config.settings import (
    DEFAULT_INDEX_WEEKDAY_BAND_PCT,
    DEFAULT_INDEX_WEEKDAYS,
    INDEX_SPECS,
    IST,
    WEEKDAY_CODES,
    AppSettings,
    IndexSpec,
    compute_combined_profit_lock,
    normalize_weekday_band_pct,
    normalize_weekdays,
    parse_profit_lock_tiers,
    resolve_band_pct,
)
from engine.strategy_orb import ORBSignal
from utils.logger import get_logger
from utils.notifier import TelegramNotifier

logger = get_logger("engine.risk_manager")


SLIPPAGE_BENCHMARKS: Dict[str, Dict[str, float]] = {
    "NIFTY": {"normal_pts": 3.0, "volatile_pts": 4.0},
    "BANKNIFTY": {"normal_pts": 6.0, "volatile_pts": 10.0},
    "SENSEX": {"normal_pts": 6.0, "volatile_pts": 10.0},
}


class PositionState(str, Enum):
    FLAT = "FLAT"
    ENTERING = "ENTERING"
    OPEN_FULL = "OPEN_FULL"
    OPEN_FULL_BREAKEVEN = "OPEN_FULL_BREAKEVEN"
    OPEN_PARTIAL_TRAILING = "OPEN_PARTIAL_TRAILING"
    EXITING = "EXITING"
    HALTED_DAILY_LOSS = "HALTED_DAILY_LOSS"
    COMPLETED_FOR_DAY = "COMPLETED_FOR_DAY"
    # Aliases for backward compatibility
    ENTERED = "OPEN_FULL"
    PARTIAL_EXIT = "OPEN_PARTIAL_TRAILING"


@dataclass
class ActivePosition:
    """Live state of an open or entering option position."""

    trade_id: str
    index_name: str
    contract: InstrumentContract
    signal_type: str
    state: PositionState
    initial_qty: int
    remaining_qty: int
    entry_order_id: str
    entry_limit_price: float
    entry_submitted_monotonic: float
    entry_modified_once: bool = False
    entry_avg_price: float = 0.0
    entry_time: Optional[datetime] = None
    sl_order_id: Optional[str] = None
    sl_trigger_price: float = 0.0
    sl_limit_price: float = 0.0
    target1_order_id: Optional[str] = None
    last_ltp: float = 0.0
    highest_ltp: float = 0.0
    realized_pnl: float = 0.0
    unrealized_pnl: float = 0.0
    trail_steps_applied: int = 0
    product_type: str = "M"
    position_key: str = ""
    strategy_mode: str = "ORB_5GATE"
    spot_sl_price: Optional[float] = None
    opt_sl_cap_pts: Optional[float] = None
    pure_supertrend_trail: bool = False
    st_aligned: bool = True
    highest_mtm: float = 0.0
    be_profit_locked: bool = False
    profit_lock_level_mtm: float = 0.0
    profit_lock_tier_trigger: float = 0.0
    signal_entry_ltp: float = 0.0
    exit_order_id: Optional[str] = None
    exit_pending_reason: Optional[str] = None
    exit_retry_count: int = 0
    last_exit_attempt_monotonic: float = 0.0
    last_exit_error: str = ""
    needs_sl_retry: bool = False
    sl_retry_count: int = 0
    last_sl_retry_monotonic: float = 0.0
    be_sl_modify_retry_needed: bool = False
    last_be_modify_retry_monotonic: float = 0.0
    missing_broker_reconcile_hits: int = 0


@dataclass
class TradeRecord:
    """Completed trade log row for UI display and EOD CSV export."""

    trade_id: str
    date: str
    index_name: str
    tradingsymbol: str
    signal_type: str
    quantity: int
    entry_time: str
    entry_price: float
    exit_time: str
    exit_price: float
    gross_pnl: float
    charges_est: float
    net_pnl: float
    exit_reason: str
    mode: str
    signal_entry_ltp: float = 0.0
    signal_exit_ltp: float = 0.0
    entry_slippage_pts: float = 0.0
    exit_slippage_pts: float = 0.0
    total_slippage_pts: float = 0.0
    total_slippage_rs: float = 0.0


class RiskManager:
    """Manages order execution, bracket SL/Target/Trailing, MTM kill-switch, and reconciliation."""

    def __init__(
        self,
        settings: AppSettings,
        client: ShoonyaClient,
        mapper: InstrumentMapper,
        notifier: Optional[TelegramNotifier] = None,
    ) -> None:
        self.settings = settings
        self.client = client
        self.mapper = mapper
        self.notifier = notifier
        self._lock = threading.RLock()

        self.positions: Dict[str, ActivePosition] = {}
        self.completed_trades: List[TradeRecord] = []
        self.slippage_ledger: List[Dict[str, Any]] = []
        self._slippage_ledger_path: Path = Path(self.settings.data_dir) / "live_slippage_ledger.json"
        self.trades_taken_today: int = 0
        self.trades_taken_by_index: Dict[str, int] = {}
        self.sl_hit_today_by_index: Dict[str, bool] = {}
        self.realized_pnl_today: float = 0.0
        self.realized_pnl_by_index: Dict[str, float] = {}
        self.combined_peak_mtm_today: float = 0.0
        self.combined_profit_lock_trigger: float = 0.0
        self.combined_profit_lock_floor: Optional[float] = None
        self.combined_profit_lock_triggered: bool = False
        self.halted: bool = False
        self.halt_reason: Optional[str] = None
        self.custom_lots: Dict[str, int] = {}
        self.custom_product_types: Dict[str, str] = {}
        self.custom_max_daily_loss: Optional[float] = None
        self._default_max_daily_loss: float = float(settings.max_daily_loss or 10000.0)
        self.weekly_losses: Dict[Tuple[int, int], int] = {}
        self._execution_alerts: Dict[str, Dict[str, Any]] = {}
        self._alert_last_sent_monotonic: Dict[str, float] = {}
        self._last_sl_status_poll_mono: Dict[str, float] = {}
        self._state_change_callback: Optional[Callable[[], None]] = None
        self._load_slippage_ledger_from_disk()

    def _set_execution_alert_locked(
        self,
        key: str,
        code: str,
        severity: str,
        title: str,
        detail: str,
        action: str = "",
        tradingsymbol: str = "",
        order_id: str = "",
    ) -> None:
        self._execution_alerts[str(key)] = {
            "key": str(key),
            "code": str(code),
            "severity": str(severity).upper(),
            "title": str(title),
            "detail": str(detail),
            "action": str(action),
            "tradingsymbol": str(tradingsymbol),
            "order_id": str(order_id),
            "updated_at": datetime.now(IST).strftime("%H:%M:%S IST"),
        }

    def _clear_execution_alert_locked(self, key: str) -> None:
        self._execution_alerts.pop(str(key), None)

    def _send_throttled_alert_locked(
        self,
        key: str,
        message: str,
        min_interval_sec: float = 30.0,
    ) -> None:
        now_m = time.monotonic()
        last_m = self._alert_last_sent_monotonic.get(str(key), 0.0)
        if last_m > 0.0 and (now_m - last_m) < float(min_interval_sec):
            return
        self._alert_last_sent_monotonic[str(key)] = now_m
        if self.notifier:
            self.notifier.send_async(message)

    def get_execution_alerts(self) -> List[Dict[str, Any]]:
        """Return active live-execution/reconciliation alerts (newest first)."""
        with self._lock:
            alerts = [dict(v) for v in self._execution_alerts.values()]
        return sorted(alerts, key=lambda a: str(a.get("updated_at") or ""), reverse=True)

    def get_last_exit_error(self, index_name: str) -> str:
        """Return most recent pending/failed exit error for an index or position key."""
        idx = index_name.strip().upper()
        with self._lock:
            for k, pos in self.positions.items():
                if k == idx or pos.index_name == idx:
                    if pos.last_exit_error:
                        return str(pos.last_exit_error)
        return ""

    def _get_broker_netqty_locked(self, tradingsymbol: str) -> Optional[int]:
        """Query Shoonya PositionBook and return netqty for tradingsymbol (None if query failed)."""
        tsym = str(tradingsymbol or "").strip()
        if not tsym or self.settings.mode != "LIVE":
            return None
        try:
            rows = self.client.get_positions()
        except Exception as exc:
            logger.warning("Failed querying broker PositionBook for %s: %s", tsym, exc)
            return None
        for row in rows or []:
            if not isinstance(row, dict):
                continue
            if str(row.get("tsym") or "").strip() == tsym:
                try:
                    return int(float(row.get("netqty") or 0))
                except (TypeError, ValueError):
                    return None
        return 0

    def register_state_change_callback(self, callback: Callable[[], None]) -> None:
        """Register callback invoked whenever open positions or daily risk state changes."""
        self._state_change_callback = callback

    def _notify_state_changed(self) -> None:
        cb = self._state_change_callback
        if cb is None:
            return
        try:
            cb()
        except Exception as exc:
            logger.warning("RiskManager state change callback failed: %s", exc)

    def load_backtest_trades(self, limit: int = 50) -> None:
        """Load recent Master Alpha 15% backtest trades into completed trades ledger."""
        json_path = Path(__file__).resolve().parent.parent / "data" / "backtest" / "all_trades_180d.json"
        if not json_path.exists():
            return
        try:
            with open(json_path, "r", encoding="utf-8") as f:
                data = json.load(f)
            recent = data[-limit:] if limit > 0 else data
            with self._lock:
                for t in recent:
                    rec = TradeRecord(
                        trade_id=str(t.get("id")),
                        date=str(t.get("date")),
                        index_name=str(t.get("idx")),
                        tradingsymbol=str(t.get("tradingsymbol") or f"{t.get('idx')} {t.get('strike')} {t.get('side')}"),
                        signal_type=str(t.get("side")),
                        quantity=int(t.get("qty", 0)),
                        entry_time=str(t.get("in_t")),
                        entry_price=float(t.get("in_px", 0.0)),
                        exit_time=str(t.get("out_t")),
                        exit_price=float(t.get("out_px", 0.0)),
                        gross_pnl=float(t.get("gross", 0.0)),
                        charges_est=float(t.get("charges", 0.0)),
                        net_pnl=float(t.get("net", 0.0)),
                        exit_reason=str(t.get("reason", "BACKTEST_EXIT")),
                        mode=str(t.get("mode", "BACKTEST")),
                    )
                    if not any(x.trade_id == rec.trade_id for x in self.completed_trades):
                        self.completed_trades.append(rec)
        except Exception as e:
            logger.warning("Could not load backtest trades into risk manager: %s", e)

    def set_index_lots(self, index_name: str, lots: int) -> None:
        self.custom_lots[index_name] = max(1, int(lots))
        self.get_dynamic_max_daily_loss()

    def set_index_product_type(self, index_name: str, product_type: str) -> None:
        norm = product_type.strip().upper()
        self.custom_product_types[index_name] = "M" if norm in {"M", "NRML", "NORMAL"} else "I"

    def get_index_max_daily_loss(
        self, index_name: str, now_dt: Optional[datetime] = None
    ) -> float:
        """Return effective daily loss limit for an index (NIFTY/SENSEX: Rs 5,000/lot, BANKNIFTY: Rs 8,000/lot)."""
        if self.custom_max_daily_loss is not None and self.custom_max_daily_loss > 0:
            return float(self.custom_max_daily_loss)
        now = now_dt or datetime.now(IST)
        idx = str(index_name or "").strip().upper()
        if getattr(self.settings, "strategy_profile", "NIFTY_04011_ST") == "NIFTY_04011_ST":
            idx_lots = int(self.custom_lots.get(idx) or self.calculate_dynamic_lots(idx, trade_time=now))
            per_lot_cap = 8000.0 if idx == "BANKNIFTY" else 5000.0
            return float(max(1, idx_lots) * per_lot_cap)
        return self.get_dynamic_max_daily_loss(now)

    def get_dynamic_max_daily_loss(self, now_dt: Optional[datetime] = None) -> float:
        """Return user-configured Daily Max Loss Guardrail if set, else dynamic lot-based limit:
        - NIFTY_04011_ST: Rs 5,000 per active NIFTY/SENSEX lot (1L = Rs 5,000, 2L = Rs 10,000)
        - Other strategies: max(active_lots) * Rs 2,500 (floor base MAX_DAILY_LOSS)
        """
        if self.custom_max_daily_loss is not None and self.custom_max_daily_loss > 0:
            self.settings.max_daily_loss = float(self.custom_max_daily_loss)
            return float(self.custom_max_daily_loss)
        now = now_dt or datetime.now(IST)
        if getattr(self.settings, "strategy_profile", "NIFTY_04011_ST") == "NIFTY_04011_ST":
            nf_lots = int(self.custom_lots.get("NIFTY") or self.calculate_dynamic_lots("NIFTY", trade_time=now))
            limit = float(max(1, nf_lots) * 5000.0)
            self.settings.max_daily_loss = limit
            return limit
        nf_lots = self.custom_lots.get("NIFTY") or self.calculate_dynamic_lots("NIFTY", trade_time=now)
        bnf_lots = self.custom_lots.get("BANKNIFTY") or self.calculate_dynamic_lots("BANKNIFTY", trade_time=now)
        sx_lots = self.custom_lots.get("SENSEX") or self.calculate_dynamic_lots("SENSEX", trade_time=now)
        active_lots = max(1, int(nf_lots), int(bnf_lots), int(sx_lots))
        base_limit = float(self.settings.max_daily_loss or 10000.0)
        limit = max(base_limit, float(active_lots * 2500.0))
        self.settings.max_daily_loss = limit
        return limit

    def set_max_daily_loss(self, amount: Optional[float]) -> Tuple[bool, str]:
        """Allow user to set a custom Daily Max Loss Guardrail (₹) or pass None/0 to restore AUTO dynamic sizing."""
        with self._lock:
            if amount is None or float(amount) <= 0:
                self.custom_max_daily_loss = None
                self.settings.max_daily_loss = self._default_max_daily_loss
                auto_limit = self.get_dynamic_max_daily_loss()
                msg = f"Daily Max Loss Guardrail restored to AUTO (₹{auto_limit:,.0f})."
                logger.info(msg)
                return True, msg
            val = round(float(amount), 2)
            if val < 500.0:
                return False, "Daily Max Loss Guardrail must be at least ₹500."
            self.custom_max_daily_loss = val
            self.settings.max_daily_loss = val
            msg = f"Daily Max Loss Guardrail updated to ₹{val:,.0f} (CUSTOM)."
            logger.info(msg)
            return True, msg

    def reset_halt_and_limits(self, reset_type: str = "all", now_dt: Optional[datetime] = None) -> Tuple[bool, str]:
        """Reset system halts and/or daily order loss, weekly loss circuit breaker, and daily MTM loss."""
        norm = (reset_type or "all").strip().lower()
        now = now_dt or datetime.now(IST)
        cal_week = (now.year, now.isocalendar()[1])

        with self._lock:
            if norm in {"all", "full"}:
                self.halted = False
                self.halt_reason = None
                self.trades_taken_today = 0
                self.trades_taken_by_index.clear()
                self.sl_hit_today_by_index.clear()
                self.realized_pnl_today = 0.0
                self.realized_pnl_by_index.clear()
                self.combined_peak_mtm_today = 0.0
                self.combined_profit_lock_trigger = 0.0
                self.combined_profit_lock_floor = None
                self.combined_profit_lock_triggered = False
                self.weekly_losses[cal_week] = 0
                msg = "All system halts cleared: Daily orders (0), Weekly loss guard (0), and Daily MTM loss (₹0) reset."
            elif norm in {"daily_orders", "orders", "trades"}:
                self.trades_taken_today = 0
                self.trades_taken_by_index.clear()
                self.sl_hit_today_by_index.clear()
                self.halted = False
                self.halt_reason = None
                msg = "Daily order counter reset to 0 and system halt cleared."
            elif norm in {"weekly_loss", "weekly"}:
                self.weekly_losses[cal_week] = 0
                self.halted = False
                self.halt_reason = None
                msg = f"Weekly loss circuit breaker reset to 0 for {cal_week[0]}-W{cal_week[1]:02d} and halt cleared."
            elif norm in {"daily_mtm", "mtm"}:
                self.realized_pnl_today = 0.0
                self.realized_pnl_by_index.clear()
                self.combined_peak_mtm_today = 0.0
                self.combined_profit_lock_trigger = 0.0
                self.combined_profit_lock_floor = None
                self.combined_profit_lock_triggered = False
                self.halted = False
                self.halt_reason = None
                msg = "Daily MTM realized loss baseline reset to ₹0 and MTM halt cleared."
            elif norm == "halt":
                self.combined_profit_lock_triggered = False
                self.halted = False
                self.halt_reason = None
                msg = "System halt cleared; trading engine resumed."
            else:
                return False, f"Unknown reset_type '{reset_type}'. Use all, daily_orders, weekly_loss, daily_mtm, or halt."

        logger.warning("Risk guardrail reset (%s): %s", norm, msg)
        self._notify_state_changed()
        return True, msg

    def get_available_fund(self) -> float:
        """Return available fund for sizing: live broker terminal net/cash in LIVE mode, or local capital + realized PnL in PAPER mode."""
        if self.settings.mode == "LIVE":
            try:
                try:
                    snap = self.client.get_live_broker_snapshot(force=False, allow_stale_bg=True)
                except TypeError:
                    snap = self.client.get_live_broker_snapshot(force=False)
                if isinstance(snap, dict):
                    net_avail = float(snap.get("net_available") or 0.0)
                    if net_avail > 0:
                        return net_avail
                    cash = float(snap.get("cash") or 0.0)
                    if cash > 0:
                        return cash
            except Exception as exc:
                logger.warning("Error fetching broker snapshot for available funds: %s", exc)
        # In PAPER mode or fallback
        return max(0.0, float(self.settings.capital) + float(self.realized_pnl_today))

    def calculate_dynamic_lots(
        self,
        index_name: str,
        option_ltp: float = 0.0,
        trade_time: Optional[datetime] = None,
    ) -> int:
        """Default lots = spec.default_lots (1 lot); Tuesday boost (4 lots) only when enabled outside NIFTY_04011_ST."""
        spec = INDEX_SPECS.get(index_name)
        if not spec:
            return 1
        now_dt = trade_time or datetime.now(IST)
        is_tuesday = (now_dt.weekday() == 1)
        if (
            is_tuesday
            and bool(getattr(self.settings, "tuesday_expiry_boost", True))
            and getattr(self.settings, "strategy_profile", "NIFTY_04011_ST") != "NIFTY_04011_ST"
        ):
            return 4
        return spec.default_lots

    def get_weekly_guard_status(self, check_time: Optional[datetime] = None) -> Dict[str, Any]:
        """Return current calendar week loss count and circuit breaker status."""
        now_dt = check_time or datetime.now(IST)
        cal_week = (now_dt.year, now_dt.isocalendar()[1])
        w_losses = self.weekly_losses.get(cal_week, 0)
        max_w = int(getattr(self.settings, "max_weekly_losses", 0) or 0)
        if max_w <= 0:
            return {
                "cal_week": f"{cal_week[0]}-W{cal_week[1]:02d}",
                "losses": w_losses,
                "max_losses": 0,
                "is_halted": False,
                "status_text": "Disabled (No weekly cap)",
                "state": "DISABLED",
            }
        is_halted = w_losses >= max_w
        if is_halted:
            status_text = f"{w_losses}/{max_w} Losses (HALTED until Monday)"
            state = "HALTED"
        elif w_losses == 1:
            status_text = f"1/{max_w} Losses (CAUTION)"
            state = "CAUTION"
        else:
            status_text = f"{w_losses}/{max_w} Losses (ARMED)"
            state = "ARMED"
        return {
            "cal_week": f"{cal_week[0]}-W{cal_week[1]:02d}",
            "losses": w_losses,
            "max_losses": max_w,
            "is_halted": is_halted,
            "status_text": status_text,
            "state": state,
        }

    def get_enabled_indices(self) -> Dict[str, bool]:
        with self._lock:
            return {
                "NIFTY": bool(getattr(self.settings, "enable_nifty_trading", True)),
                "BANKNIFTY": bool(getattr(self.settings, "enable_banknifty_trading", True)),
                "SENSEX": bool(getattr(self.settings, "enable_sensex_trading", True)),
            }

    def set_enabled_indices(
        self,
        nifty: Optional[bool] = None,
        banknifty: Optional[bool] = None,
        sensex: Optional[bool] = None,
    ) -> Tuple[bool, str]:
        with self._lock:
            if nifty is not None:
                self.settings.enable_nifty_trading = bool(nifty)
            if banknifty is not None:
                self.settings.enable_banknifty_trading = bool(banknifty)
            if sensex is not None:
                self.settings.enable_sensex_trading = bool(sensex)
            active = [k for k, v in self.get_enabled_indices().items() if v]
            label = " + ".join(active) if active else "NONE (Paused)"
            msg = f"Active strategy indices updated: {label}"
            logger.info(msg)
            return True, msg

    def get_weekday_schedule(self, check_time: Optional[datetime] = None) -> Dict[str, Any]:
        """Return enabled flag, current IST weekday code, and per-index scheduled weekdays."""
        now_dt = check_time or datetime.now(IST)
        wd_idx = now_dt.weekday()
        today_code = WEEKDAY_CODES[wd_idx] if wd_idx < len(WEEKDAY_CODES) else now_dt.strftime("%a")
        with self._lock:
            enabled = bool(getattr(self.settings, "use_weekday_schedule", True))
            raw_map = getattr(self.settings, "index_weekdays", None) or {}
            index_weekdays: Dict[str, List[str]] = {}
            for idx in ("NIFTY", "BANKNIFTY", "SENSEX"):
                if idx in raw_map:
                    index_weekdays[idx] = normalize_weekdays(raw_map[idx])
                else:
                    index_weekdays[idx] = list(DEFAULT_INDEX_WEEKDAYS[idx])
            active_today = {
                idx: (True if not enabled else (today_code in days))
                for idx, days in index_weekdays.items()
            }
            raw_band = getattr(self.settings, "index_weekday_band_pct", None)
            index_weekday_band_pct = (
                normalize_weekday_band_pct(raw_band)
                if isinstance(raw_band, dict)
                else {k: dict(v) for k, v in DEFAULT_INDEX_WEEKDAY_BAND_PCT.items()}
            )
            band_pct_today = {
                idx: resolve_band_pct(self.settings, idx, today_code)
                for idx in ("NIFTY", "BANKNIFTY", "SENSEX")
            }
            return {
                "enabled": enabled,
                "today": today_code,
                "index_weekdays": index_weekdays,
                "active_today": active_today,
                "index_weekday_band_pct": index_weekday_band_pct,
                "band_pct_today": band_pct_today,
            }

    def set_weekday_schedule(
        self,
        enabled: Optional[bool] = None,
        index_weekdays: Optional[Dict[str, Any]] = None,
        index_weekday_band_pct: Optional[Dict[str, Any]] = None,
        notify: bool = True,
    ) -> Tuple[bool, str]:
        """Update per-index weekday trading schedule and optional per-weekday band % overrides."""
        with self._lock:
            if enabled is not None:
                self.settings.use_weekday_schedule = bool(enabled)
            cur_map = dict(getattr(self.settings, "index_weekdays", None) or {})
            for idx in ("NIFTY", "BANKNIFTY", "SENSEX"):
                if idx not in cur_map:
                    cur_map[idx] = list(DEFAULT_INDEX_WEEKDAYS[idx])
            if isinstance(index_weekdays, dict):
                for raw_idx, raw_days in index_weekdays.items():
                    idx = str(raw_idx or "").strip().upper()
                    if idx in INDEX_SPECS:
                        cur_map[idx] = normalize_weekdays(raw_days)
            self.settings.index_weekdays = cur_map
            if isinstance(index_weekday_band_pct, dict):
                cur_band = normalize_weekday_band_pct(
                    getattr(self.settings, "index_weekday_band_pct", None)
                    or DEFAULT_INDEX_WEEKDAY_BAND_PCT
                )
                norm_in = normalize_weekday_band_pct(index_weekday_band_pct)
                for raw_idx in index_weekday_band_pct.keys():
                    idx = str(raw_idx or "").strip().upper()
                    if idx in cur_band:
                        cur_band[idx] = norm_in[idx]
                self.settings.index_weekday_band_pct = cur_band
            sched = self.get_weekday_schedule()
            summary = " | ".join(
                f"{idx}: {','.join(sched['index_weekdays'][idx]) or 'OFF'}"
                for idx in ("NIFTY", "BANKNIFTY", "SENSEX")
            )
            mode_lbl = "ON" if sched["enabled"] else "OFF (Trade All Weekdays)"
            msg = f"Weekday schedule ({mode_lbl}): {summary}"
            logger.info(msg)
        if notify:
            self._notify_state_changed()
        return True, msg

    def is_index_scheduled_today(
        self, index_name: str, check_time: Optional[datetime] = None
    ) -> bool:
        """Return True if index_name is scheduled to trade on check_time's weekday."""
        if not bool(getattr(self.settings, "use_weekday_schedule", True)):
            return True
        now_dt = check_time or datetime.now(IST)
        wd_idx = now_dt.weekday()
        if wd_idx >= len(WEEKDAY_CODES):
            return False
        today_code = WEEKDAY_CODES[wd_idx]
        raw_map = getattr(self.settings, "index_weekdays", None) or {}
        idx = str(index_name or "").strip().upper()
        if idx in raw_map:
            allowed = normalize_weekdays(raw_map[idx])
        else:
            allowed = list(DEFAULT_INDEX_WEEKDAYS.get(idx, WEEKDAY_CODES))
        return today_code in allowed

    def can_take_new_trade(self, index_name: str, check_time: Optional[datetime] = None) -> bool:
        with self._lock:
            if self.halted:
                return False
            if index_name == "NIFTY" and not getattr(self.settings, "enable_nifty_trading", True):
                return False
            if index_name == "BANKNIFTY" and not getattr(self.settings, "enable_banknifty_trading", True):
                return False
            if index_name == "SENSEX" and not getattr(self.settings, "enable_sensex_trading", True):
                return False
            if not self.is_index_scheduled_today(index_name, check_time=check_time):
                return False
            is_04011_profile = (
                getattr(self.settings, "strategy_profile", "NIFTY_04011_ST") == "NIFTY_04011_ST"
            )
            is_gann_profile = (
                getattr(self.settings, "strategy_profile", "NIFTY_04011_ST") == "GANN_BOX_5M"
            )
            is_nifty_hybrid = (
                not is_04011_profile
                and not is_gann_profile
                and index_name == "NIFTY"
                and getattr(self.settings, "nifty_use_htf_swing_hybrid", False)
            )
            if not is_nifty_hybrid and not is_gann_profile and not is_04011_profile and self.sl_hit_today_by_index.get(index_name, False):
                return False
            if is_04011_profile:
                if self.sl_hit_today_by_index.get(index_name, False):
                    return False
                max_04011 = int(getattr(self.settings, "nifty_04011_max_trades_per_day", 1) or 1)
                if self.trades_taken_by_index.get(index_name, 0) >= max_04011:
                    return False
            elif is_nifty_hybrid:
                nf_cap = int(getattr(self.settings, "nifty_htf_max_trades_per_day", 2) or 2)
                if self.trades_taken_by_index.get("NIFTY", 0) >= nf_cap:
                    return False
            allow_bnf_pyramid = (
                index_name == "BANKNIFTY"
                and getattr(self.settings, "banknifty_be_pyramiding", False)
            )
            allow_concurrent = bool(getattr(self.settings, "allow_concurrent_indices", True))
            if not allow_bnf_pyramid:
                # Combined daily trade cap (e.g. 4/day across NIFTY + BANKNIFTY)
                if self.trades_taken_today >= self.settings.max_trades_per_day:
                    return False
                if allow_concurrent:
                    # Allow 1 active order per index concurrently (NIFTY + BANKNIFTY together)
                    if index_name in self.positions:
                        return False
                else:
                    # Strict ₹1L single-order lock across ALL indices
                    if len(self.positions) > 0:
                        return False
            else:
                idx_count = self.trades_taken_by_index.get(index_name, 0)
                if idx_count >= self.settings.max_trades_per_day:
                    return False
                active_for_idx = [p for p in self.positions.values() if p.index_name == index_name]
                if active_for_idx:
                    if len(active_for_idx) >= self.settings.max_trades_per_day:
                        return False
                    if any(
                        leg.state not in {
                            PositionState.OPEN_FULL_BREAKEVEN,
                            PositionState.OPEN_PARTIAL_TRAILING,
                        }
                        for leg in active_for_idx
                    ):
                        return False
            max_w_losses = getattr(self.settings, "max_weekly_losses", 0)
            if max_w_losses > 0:
                now_dt = check_time or datetime.now(IST)
                cal_week = (now_dt.year, now_dt.isocalendar()[1])
                w_losses = self.weekly_losses.get(cal_week, 0)
                if w_losses >= max_w_losses:
                    logger.warning(
                        "Trade rejected for %s: Weekly Circuit Breaker active (%d losses in week %s >= %d)",
                        index_name, w_losses, cal_week, max_w_losses
                    )
                    return False
            return True

    def get_combined_profit_lock_status(self) -> Dict[str, Any]:
        """Return live status and configuration of the Combined Portfolio MTM Profit Lock."""
        with self._lock:
            unrealized = sum(float(p.unrealized_pnl) for p in self.positions.values())
            partial_real = sum(float(p.realized_pnl) for p in self.positions.values())
            cur_mtm = round(float(self.realized_pnl_today) + partial_real + unrealized, 2)
            return {
                "enabled": bool(getattr(self.settings, "combined_profit_lock_enabled", False)),
                "start_mtm": float(getattr(self.settings, "combined_profit_lock_start_mtm", 8000.0) or 8000.0),
                "step_mtm": float(getattr(self.settings, "combined_profit_lock_step_mtm", 4000.0) or 4000.0),
                "ratio": float(getattr(self.settings, "combined_profit_lock_ratio", 0.50) or 0.50),
                "peak_mtm": round(float(self.combined_peak_mtm_today or 0.0), 2),
                "locked_tier_trigger": round(float(self.combined_profit_lock_trigger or 0.0), 2),
                "locked_floor_mtm": (
                    round(float(self.combined_profit_lock_floor), 2)
                    if self.combined_profit_lock_floor is not None
                    else None
                ),
                "triggered": bool(self.combined_profit_lock_triggered),
                "current_mtm": cur_mtm,
            }

    def total_mtm(self) -> float:
        with self._lock:
            unrealized = sum(p.unrealized_pnl for p in self.positions.values())
            partial_realized = sum(p.realized_pnl for p in self.positions.values())
            return round(self.realized_pnl_today + partial_realized + unrealized, 2)

    def execute_entry(
        self,
        signal: ORBSignal,
        option_ltp: Optional[float] = None,
        lots: Optional[int] = None,
    ) -> Optional[ActivePosition]:
        """Select option strike, subscribe WebSocket, and place entry LMT order."""
        with self._lock:
            if not self.can_take_new_trade(signal.index_name, check_time=signal.candle_time):
                logger.info(
                    "Trade rejected for %s (halted=%s, count=%d/%d, open_positions=%s, concurrent=%s, sl_hit=%s)",
                    signal.index_name,
                    self.halted,
                    self.trades_taken_today,
                    self.settings.max_trades_per_day,
                    list(self.positions.keys()),
                    bool(getattr(self.settings, "allow_concurrent_indices", True)),
                    self.sl_hit_today_by_index.get(signal.index_name, False),
                )
                return None
            if signal.strategy_mode == "HTF_SWING_HYBRID":
                nf_cap = int(getattr(self.settings, "nifty_htf_max_trades_per_day", 2) or 2)
                if self.trades_taken_by_index.get(signal.index_name, 0) >= nf_cap:
                    logger.info("Trade rejected for %s: Hybrid daily cap %d/%d reached",
                                signal.index_name, self.trades_taken_by_index.get(signal.index_name, 0), nf_cap)
                    return None

            spec: IndexSpec = INDEX_SPECS[signal.index_name]
            target_prem = (
                self.settings.get_target_premium(signal.index_name)
                if hasattr(self.settings, "get_target_premium")
                else float(getattr(spec, "target_premium", 0.0))
            )
            if signal.strategy_mode == "NIFTY_04011_ST" and target_prem <= 0:
                sig_date = signal.candle_time.date()
                if hasattr(self.mapper, "get_effective_itm_offset"):
                    itm_off = int(self.mapper.get_effective_itm_offset(signal.index_name, ref_date=sig_date))
                elif hasattr(self.settings, "get_itm_offset"):
                    itm_off = int(self.settings.get_itm_offset(signal.index_name))
                else:
                    itm_off = 0
                rolled_0dte = bool(
                    hasattr(self.mapper, "is_rolled_0dte")
                    and self.mapper.is_rolled_0dte(signal.index_name, ref_date=sig_date)
                )
                target_strike = compute_itm_strike(
                    signal.spot_close,
                    spec.strike_step,
                    signal.signal_type,
                    itm_offset_pts=itm_off,
                )
                contract = self.mapper.resolve_contract_by_strike(
                    index_name=signal.index_name,
                    strike=target_strike,
                    option_type=signal.signal_type,
                    ref_date=sig_date,
                    allow_searchscrip=(option_ltp is None),
                )
                if itm_off > 0:
                    logger.info(
                        "[%s] ITM-%d selected %s %d %s (spot=%.2f, expiry=%s, roll_0dte=%s)",
                        signal.index_name,
                        itm_off,
                        contract.tradingsymbol,
                        contract.strike,
                        signal.signal_type,
                        signal.spot_close,
                        contract.expiry.isoformat(),
                        bool(getattr(self.settings, "roll_0dte_to_next_expiry", True)),
                    )
                elif rolled_0dte:
                    logger.info(
                        "[%s] ATM (0-DTE roll) selected %s %d %s (spot=%.2f, expiry=%s, roll_0dte=True)",
                        signal.index_name,
                        contract.tradingsymbol,
                        contract.strike,
                        signal.signal_type,
                        signal.spot_close,
                        contract.expiry.isoformat(),
                    )
            else:
                contract = self.mapper.select_option_contract(
                    index_name=signal.index_name,
                    spot_price=signal.spot_close,
                    option_type=signal.signal_type,
                    vix=signal.india_vix,
                    ref_date=signal.candle_time.date(),
                    target_premium=target_prem,
                    prefer_live_quotes=(option_ltp is None),
                    force_refresh=(option_ltp is None),
                )
            opt_key = f"{contract.exchange}|{contract.tradingsymbol}"
            token_key = f"{contract.exchange}|{contract.token}"
            self.client.register_symbol_token(contract.tradingsymbol, contract.exchange, contract.token)
            self.client.subscribe([token_key])

            if option_ltp is not None:
                if is_sane_option_ltp(option_ltp, contract.strike, contract.option_type, spot_price=signal.spot_close):
                    ltp = float(option_ltp)
                else:
                    logger.warning(
                        "Rejected suspect explicit option_ltp for %s: %.2f vs spot %.2f",
                        contract.tradingsymbol,
                        float(option_ltp),
                        signal.spot_close,
                    )
                    ltp = None
            else:
                cached = self.client.get_ltp(token_key)
                if cached is not None and cached > 0:
                    if is_sane_option_ltp(cached, contract.strike, contract.option_type, spot_price=signal.spot_close):
                        ltp = float(cached)
                    else:
                        logger.warning(
                            "Dropped suspect cached option LTP for %s: %.2f vs spot %.2f",
                            contract.tradingsymbol,
                            float(cached),
                            signal.spot_close,
                        )
                        if hasattr(self.client, "ltp_cache") and isinstance(self.client.ltp_cache, dict):
                            self.client.ltp_cache.pop(token_key, None)
                        ltp = None
                else:
                    ltp = None

            if ltp is None or ltp <= 0:
                try:
                    quote = self.client.get_quotes(
                        contract.exchange,
                        contract.token,
                        expected_tsym=contract.tradingsymbol,
                    )
                    if isinstance(quote, dict):
                        raw_lp = quote.get("lp") or quote.get("sp1") or quote.get("bp1") or quote.get("c")
                        if raw_lp is not None and float(raw_lp) > 0:
                            cand_lp = float(raw_lp)
                            if is_sane_option_ltp(cand_lp, contract.strike, contract.option_type, spot_price=signal.spot_close):
                                ltp = cand_lp
                                self.client.update_ltp(token_key, ltp)
                                logger.info("Fetched live REST quote for %s: %.2f", contract.tradingsymbol, ltp)
                            else:
                                logger.warning(
                                    "Rejected suspect REST option quote for %s: %.2f vs spot %.2f",
                                    contract.tradingsymbol,
                                    cand_lp,
                                    signal.spot_close,
                                )
                except Exception as exc:
                    logger.debug("REST get_quotes failed for %s: %s", contract.tradingsymbol, exc)

            if ltp is None or ltp <= 0:
                deadline = time.monotonic() + 1.5
                while time.monotonic() < deadline:
                    time.sleep(0.1)
                    cand_ws = self.client.get_ltp(token_key)
                    if cand_ws is not None and cand_ws > 0:
                        if is_sane_option_ltp(cand_ws, contract.strike, contract.option_type, spot_price=signal.spot_close):
                            ltp = float(cand_ws)
                            break
                        logger.warning(
                            "Rejected suspect WS option LTP for %s: %.2f vs spot %.2f",
                            contract.tradingsymbol,
                            float(cand_ws),
                            signal.spot_close,
                        )
                        if hasattr(self.client, "ltp_cache") and isinstance(self.client.ltp_cache, dict):
                            self.client.ltp_cache.pop(token_key, None)

            if (ltp is None or ltp <= 0) and hasattr(self.client, "searchscrip"):
                try:
                    logger.info("Attempting live searchscrip resolution for %s %d %s...", signal.index_name, contract.strike, signal.signal_type)
                    resp = self.client.searchscrip(contract.exchange, f"{signal.index_name} {contract.strike}")
                    raw_values = resp.get("values", []) if isinstance(resp, dict) else []
                    target_tsym_upper = str(contract.tradingsymbol or "").strip().upper()
                    values = sorted(
                        raw_values,
                        key=lambda it: 0 if str(it.get("tsym") or "").strip().upper() == target_tsym_upper else 1,
                    )
                    for item in values:
                        if item.get("instname") in {"OPTIDX", "OPTFUT"} and (item.get("optt") or "").strip().upper() == signal.signal_type:
                            if self.mapper._is_excluded_contract_item(signal.index_name, item):
                                continue
                            raw_stk = item.get("strike") or item.get("strprc")
                            item_tsym = str(item.get("tsym") or "").strip()
                            if raw_stk is not None and str(raw_stk).strip() != "":
                                stk_val = int(float(raw_stk))
                            else:
                                m = re.search(r'[CP](\d+)$', item_tsym)
                                stk_val = int(m.group(1)) if m else 0
                            if stk_val == contract.strike:
                                real_token = str(item.get("token") or "")
                                real_tsym = item_tsym
                                if real_token:
                                    cand_token_key = f"{contract.exchange}|{real_token}"
                                    self.client.subscribe([cand_token_key])
                                    q = self.client.get_quotes(
                                        contract.exchange,
                                        real_token,
                                        expected_tsym=real_tsym,
                                    )
                                    raw_lp = q.get("lp") or q.get("sp1") or q.get("bp1") or q.get("c")
                                    if raw_lp is not None and float(raw_lp) > 0:
                                        cand_lp = float(raw_lp)
                                        if is_sane_option_ltp(cand_lp, contract.strike, contract.option_type, spot_price=signal.spot_close):
                                            contract = replace(contract, token=real_token, tradingsymbol=real_tsym)
                                            token_key = cand_token_key
                                            self.client.register_symbol_token(contract.tradingsymbol, contract.exchange, contract.token)
                                            ltp = cand_lp
                                            self.client.update_ltp(token_key, ltp)
                                            logger.info("Resolved real live option LTP via searchscrip for %s: %.2f", real_tsym, ltp)
                                            break
                                        logger.warning(
                                            "Rejected suspect searchscrip quote for %s: %.2f vs spot %.2f",
                                            real_tsym,
                                            cand_lp,
                                            signal.spot_close,
                                        )
                except Exception as exc:
                    logger.warning("Live searchscrip resolution failed: %s", exc)

            if ltp is None or ltp <= 0:
                if self.settings.mode == "PAPER":
                    intrinsic = max(
                        0.0,
                        signal.spot_close - contract.strike
                        if contract.option_type == "CE"
                        else contract.strike - signal.spot_close,
                    )
                    ltp = round(max(30.0, intrinsic + 80.0), 1)
                    self.client.update_ltp(token_key, ltp)
                    logger.info("Synthesized paper option LTP for %s: %.2f", contract.tradingsymbol, ltp)
                else:
                    logger.warning("No option LTP available for %s (%s); skipping entry", contract.tradingsymbol, opt_key)
                    return None

            self.client.update_ltp(token_key, float(ltp))
            if lots is not None:
                active_lots = max(1, int(lots))
            elif signal.index_name in self.custom_lots:
                active_lots = max(1, int(self.custom_lots[signal.index_name]))
            else:
                active_lots = self.calculate_dynamic_lots(
                    signal.index_name,
                    option_ltp=float(ltp),
                    trade_time=signal.candle_time,
                )
            qty = contract.lot_size * active_lots
            limit_px = round(float(ltp) + self.settings.entry_slippage_buffer, 1)

            prd_type = self.custom_product_types.get(signal.index_name) or getattr(spec, "product_type", "M")
            try:
                resp = self.client.place_order(
                    buy_or_sell="B",
                    exchange=contract.exchange,
                    tradingsymbol=contract.tradingsymbol,
                    quantity=qty,
                    price_type="LMT",
                    price=limit_px,
                    product_type=prd_type,
                    retention="DAY",
                    discloseqty=0,
                    remarks=self.settings.sebi_algo_id,
                )
            except Exception as exc:
                logger.error("Entry order placement exception for %s: %s", contract.tradingsymbol, exc)
                return None
            if not isinstance(resp, dict) or resp.get("stat") != "Ok":
                logger.error("Entry order placement failed for %s: %s", contract.tradingsymbol, resp)
                return None

            order_id = str(resp.get("norenordno"))
            desired_dir = 1 if signal.signal_type == "CE" else -1
            st_dir_entry = int(getattr(signal, "st_dir_at_entry", 0) or 0)
            st_aligned_init = (st_dir_entry == desired_dir) if (
                getattr(signal, "strategy_mode", "ORB_5GATE") == "NIFTY_04011_ST" and st_dir_entry != 0
            ) else True
            pos = ActivePosition(
                trade_id=f"TRD-{uuid.uuid4().hex[:8].upper()}",
                index_name=signal.index_name,
                contract=contract,
                signal_type=signal.signal_type,
                state=PositionState.ENTERING,
                initial_qty=qty,
                remaining_qty=qty,
                entry_order_id=order_id,
                entry_limit_price=limit_px,
                entry_submitted_monotonic=time.monotonic(),
                last_ltp=float(ltp),
                highest_ltp=float(ltp),
                product_type=prd_type,
                position_key=self._next_position_key_locked(signal.index_name),
                strategy_mode=getattr(signal, "strategy_mode", "ORB_5GATE"),
                spot_sl_price=getattr(signal, "spot_sl_price", None),
                opt_sl_cap_pts=getattr(signal, "opt_sl_cap_pts", None),
                pure_supertrend_trail=bool(getattr(signal, "pure_supertrend_trail", False)),
                st_aligned=st_aligned_init,
                signal_entry_ltp=round(float(ltp), 2),
            )
            self.positions[pos.position_key] = pos
            logger.info(
                "Entry order submitted: %s %s qty=%d LMT=%.2f (order=%s)",
                pos.position_key,
                contract.tradingsymbol,
                qty,
                limit_px,
                order_id,
            )

            # Check immediate fill (standard in PAPER mode when limit >= LTP)
            self._check_entry_fill_locked(pos)
            entered = self.positions.get(pos.position_key)
        if entered is not None:
            self._notify_state_changed()
        return entered

    def _check_entry_fill_locked(self, pos: ActivePosition) -> None:
        if pos.state != PositionState.ENTERING:
            return
        try:
            order_info = self.client.get_order_status(pos.entry_order_id)
        except Exception as exc:
            logger.warning("Entry status check failed for %s: %s", pos.entry_order_id, exc)
            return
        if not order_info:
            return
        status = str(order_info.get("status", "")).upper()
        if status == "COMPLETE":
            avg_px = float(order_info.get("avgprc") or pos.entry_limit_price)
            pos.entry_avg_price = round(avg_px, 2)
            pos.entry_time = datetime.now(IST)
            pos.highest_ltp = max(pos.last_ltp, pos.entry_avg_price)
            pos.state = PositionState.OPEN_FULL
            self.trades_taken_today += 1
            self.trades_taken_by_index[pos.index_name] = self.trades_taken_by_index.get(pos.index_name, 0) + 1
            self._place_initial_sl_locked(pos)
            sig_in = float(getattr(pos, "signal_entry_ltp", 0.0) or pos.entry_avg_price)
            entry_slip_pts = round(float(pos.entry_avg_price) - sig_in, 2)
            entry_slip_rs = round(entry_slip_pts * int(pos.initial_qty), 2)
            msg = (
                f"[{self.settings.mode}] ENTRY FILLED {pos.contract.tradingsymbol} "
                f"qty={pos.initial_qty} @ ₹{pos.entry_avg_price:.2f} | SL=₹{pos.sl_trigger_price:.2f} "
                f"| Sig: ₹{sig_in:.2f} | Fill: ₹{pos.entry_avg_price:.2f} "
                f"| Slip: {entry_slip_pts:+.2f}pt (₹{entry_slip_rs:+.2f})"
            )
            logger.info(msg)
            if self.notifier:
                self.notifier.send_async(msg)
        elif status in {"REJECTED", "CANCELED"}:
            logger.warning("Entry order %s ended in status %s; resetting FLAT", pos.entry_order_id, status)
            self.positions.pop(pos.position_key or pos.index_name, None)

    def _next_position_key_locked(self, index_name: str) -> str:
        if index_name not in self.positions:
            return index_name
        leg = 2
        while f"{index_name}#{leg}" in self.positions:
            leg += 1
        return f"{index_name}#{leg}"

    def _place_initial_sl_locked(self, pos: ActivePosition) -> None:
        spec = INDEX_SPECS[pos.index_name]
        if getattr(pos, "strategy_mode", "ORB_5GATE") == "NIFTY_04011_ST":
            if pos.index_name == "BANKNIFTY" and self.custom_max_daily_loss is None:
                # BANKNIFTY runs uncapped under 0.4011% + ST(10,4): deep catastrophic exchange floor only
                trig_px = round(max(0.5, pos.entry_avg_price * 0.10), 1)
                limit_px = round(max(0.05, trig_px - spec.sl_buffer_pts), 1)
            else:
                max_loss_cap = max(1000.0, float(self.get_index_max_daily_loss(pos.index_name)))
                qty_div = max(1, int(pos.initial_qty))
                sl_pts = round(max(spec.sl_pts, max_loss_cap / qty_div), 1)
                trig_px = round(max(0.5, pos.entry_avg_price - sl_pts), 1)
                limit_px = round(max(0.05, trig_px - spec.sl_buffer_pts), 1)
        else:
            if getattr(pos, "opt_sl_cap_pts", None) is not None and float(pos.opt_sl_cap_pts) > 0:
                sl_pts = float(pos.opt_sl_cap_pts)
            else:
                dyn_pct = float(getattr(self.settings, "dynamic_sl_pct", 0.0) or 0.0)
                sl_pts = spec.sl_pts
                if dyn_pct > 0 and pos.entry_avg_price > 0:
                    cap_pts = 140.0 if pos.index_name == "BANKNIFTY" else 70.0
                    sl_pts = max(spec.sl_pts, min(cap_pts, pos.entry_avg_price * dyn_pct))
                    max_loss_cap = self.get_dynamic_max_daily_loss()
                    if pos.initial_qty > 0 and max_loss_cap > 0:
                        sl_pts = min(sl_pts, max(spec.sl_pts, (max_loss_cap * 0.90) / pos.initial_qty))
            trig_px = round(max(0.1, pos.entry_avg_price - sl_pts), 1)
            limit_px = round(max(0.05, trig_px - spec.sl_buffer_pts), 1)
        prd_type = getattr(pos, "product_type", getattr(INDEX_SPECS.get(pos.index_name), "product_type", "M"))
        resp: Any = None
        last_err = ""
        attempts = 2 if self.settings.mode == "LIVE" else 1
        for attempt in range(attempts):
            try:
                resp = self.client.place_order(
                    buy_or_sell="S",
                    exchange=pos.contract.exchange,
                    tradingsymbol=pos.contract.tradingsymbol,
                    quantity=pos.remaining_qty,
                    price_type="SL-LMT",
                    price=limit_px,
                    trigger_price=trig_px,
                    product_type=prd_type,
                    retention="DAY",
                    discloseqty=0,
                    remarks=self.settings.sebi_algo_id,
                )
            except Exception as exc:
                resp = None
                last_err = str(exc)
            if isinstance(resp, dict) and resp.get("stat") == "Ok":
                break
            last_err = str(resp) if resp is not None else last_err
            if attempt + 1 < attempts:
                time.sleep(0.35)

        if isinstance(resp, dict) and resp.get("stat") == "Ok":
            pos.sl_order_id = str(resp.get("norenordno"))
            pos.sl_trigger_price = trig_px
            pos.sl_limit_price = limit_px
            pos.needs_sl_retry = False
            pos.sl_retry_count = 0
            self._clear_execution_alert_locked(f"sl:{pos.trade_id}")
            logger.info(
                "Initial SL-LMT placed for %s: order=%s trig=%.2f prc=%.2f",
                pos.contract.tradingsymbol,
                pos.sl_order_id,
                trig_px,
                limit_px,
            )
        elif self.settings.mode == "LIVE":
            pos.needs_sl_retry = True
            pos.sl_retry_count = int(getattr(pos, "sl_retry_count", 0) or 0) + 1
            pos.last_sl_retry_monotonic = time.monotonic()
            detail = (
                f"Initial SL-LMT placement FAILED for {pos.contract.tradingsymbol} "
                f"({pos.remaining_qty} qty, trig=₹{trig_px:.1f}): {last_err}"
            )
            logger.critical("🚨 [LIVE] %s", detail)
            self._set_execution_alert_locked(
                key=f"sl:{pos.trade_id}",
                code="INITIAL_SL_FAILED",
                severity="CRITICAL",
                title=f"NO EXCHANGE SL FOR {pos.contract.tradingsymbol}",
                detail=detail,
                action="AutoORB is retrying SL placement every 5s. Verify/place SL-LMT manually in Shoonya if alert persists.",
                tradingsymbol=pos.contract.tradingsymbol,
            )
            self._send_throttled_alert_locked(
                f"sl:{pos.trade_id}",
                f"🚨 <b>[LIVE] INITIAL SL PLACEMENT FAILED</b>\n{pos.contract.tradingsymbol} ({pos.remaining_qty} qty)\nError: <code>{last_err}</code>\nAuto-retrying every 5s. Check Shoonya terminal if urgent!",
                min_interval_sec=30.0,
            )

    def check_pending_entries(self, now_monotonic: Optional[float] = None) -> None:
        """Modify unfilled entry once after 10s; cancel if still unfilled after 20s."""
        now_m = now_monotonic if now_monotonic is not None else time.monotonic()
        changed = False
        with self._lock:
            for index_name, pos in list(self.positions.items()):
                if pos.state != PositionState.ENTERING:
                    continue
                self._check_entry_fill_locked(pos)
                if index_name not in self.positions or pos.state != PositionState.ENTERING:
                    changed = True
                    continue

                elapsed = now_m - pos.entry_submitted_monotonic
                if elapsed >= self.settings.entry_cancel_timeout_sec:
                    logger.warning("Entry order %s unfilled after %.1fs; canceling", pos.entry_order_id, elapsed)
                    cancel_ok = True
                    cancel_err = ""
                    try:
                        c_resp = self.client.cancel_order(pos.entry_order_id)
                        if self.settings.mode == "LIVE" and isinstance(c_resp, dict) and c_resp.get("stat") not in (None, "Ok"):
                            cancel_ok = False
                            cancel_err = str(c_resp)
                    except Exception as exc:
                        cancel_ok = False
                        cancel_err = str(exc)

                    if self.settings.mode == "LIVE":
                        try:
                            o_info = self.client.get_order_status(pos.entry_order_id)
                        except Exception:
                            o_info = None
                        o_st = str((o_info or {}).get("status") or "").upper()
                        if o_st == "COMPLETE":
                            self._check_entry_fill_locked(pos)
                            changed = True
                            continue
                        if o_st not in {"CANCELED", "REJECTED"} and not cancel_ok:
                            pos.last_exit_error = f"Entry cancel failed ({cancel_err or o_st})"
                            logger.warning(
                                "[LIVE] Pending entry cancel unconfirmed for %s (%s): %s — retaining for retry",
                                pos.contract.tradingsymbol,
                                pos.entry_order_id,
                                pos.last_exit_error,
                            )
                            self._send_throttled_alert_locked(
                                f"entry_cancel:{pos.entry_order_id}",
                                f"⚠️ <b>[LIVE] Entry Cancel Pending</b>\n{pos.contract.tradingsymbol} (order <code>{pos.entry_order_id}</code>)\nError: <code>{pos.last_exit_error}</code>\nRetrying automatically.",
                                min_interval_sec=30.0,
                            )
                            changed = True
                            continue

                    self.positions.pop(index_name, None)
                    changed = True
                elif elapsed >= self.settings.entry_modify_timeout_sec and not pos.entry_modified_once:
                    token_key = f"{pos.contract.exchange}|{pos.contract.token}"
                    latest_ltp = self.client.get_ltp(token_key) or pos.last_ltp
                    new_limit = round(float(latest_ltp) + self.settings.entry_slippage_buffer, 1)
                    resp = self.client.modify_order(
                        orderno=pos.entry_order_id,
                        exchange=pos.contract.exchange,
                        tradingsymbol=pos.contract.tradingsymbol,
                        newquantity=pos.initial_qty,
                        newprice_type="LMT",
                        newprice=new_limit,
                    )
                    pos.entry_modified_once = True
                    changed = True
                    if isinstance(resp, dict) and resp.get("stat") == "Ok":
                        pos.entry_limit_price = new_limit
                        logger.info("Modified unfilled entry order %s once to LMT=%.2f", pos.entry_order_id, new_limit)
        if changed:
            self._notify_state_changed()

    def on_option_tick(
        self,
        index_name: str,
        ltp: float,
        tick_time: Optional[datetime] = None,
    ) -> None:
        """Update live MTM, detect SL fills, and drive Breakeven / Profit Lock -> Target 1 -> Step Trailing."""
        changed = False
        with self._lock:
            matching = [
                p for k, p in list(self.positions.items())
                if k == index_name or p.index_name == index_name
            ]
            if not matching:
                return
            for pos in matching:
                if self._process_position_tick_locked(pos, float(ltp), tick_time=tick_time):
                    changed = True
            if self._evaluate_combined_profit_lock_locked():
                changed = True
        if changed:
            self._notify_state_changed()

    def _process_position_tick_locked(
        self,
        pos: ActivePosition,
        ltp: float,
        tick_time: Optional[datetime] = None,
    ) -> bool:
        index_name = pos.index_name
        spec_for_tick = INDEX_SPECS.get(index_name)
        spot_px = self.client.get_ltp(spec_for_tick.spot_key) if spec_for_tick else None
        if not is_sane_option_ltp(
            float(ltp),
            pos.contract.strike,
            pos.contract.option_type,
            spot_price=spot_px,
        ):
            logger.warning(
                "Ignored suspect option tick for %s: %.2f (spot=%s, entry=%.2f)",
                pos.contract.tradingsymbol,
                float(ltp),
                spot_px,
                pos.entry_avg_price,
            )
            return False

        pos.last_ltp = float(ltp)
        pos.highest_ltp = max(pos.highest_ltp, float(ltp))

        if pos.state == PositionState.ENTERING:
            self._check_entry_fill_locked(pos)
            return (pos.state != PositionState.ENTERING) or ((pos.position_key or index_name) not in self.positions)

        # Check if SL-LMT order executed (throttle REST OrderBook polling in LIVE unless price is near SL)
        if pos.sl_order_id:
            now_mono = time.monotonic()
            sl_trig = float(pos.sl_trigger_price or 0.0)
            near_sl = sl_trig > 0.0 and float(ltp) <= sl_trig * 1.02
            should_poll_sl = (
                self.settings.mode != "LIVE"
                or near_sl
                or (now_mono - self._last_sl_status_poll_mono.get(pos.sl_order_id, 0.0)) >= 5.0
            )
            if should_poll_sl:
                if self.settings.mode == "LIVE":
                    self._last_sl_status_poll_mono[pos.sl_order_id] = now_mono
                try:
                    sl_status = self.client.get_order_status(pos.sl_order_id)
                except Exception as exc:
                    logger.warning("SL order status check failed for %s: %s", pos.sl_order_id, exc)
                    sl_status = None
                if sl_status and str(sl_status.get("status", "")).upper() == "COMPLETE":
                    exit_px = float(sl_status.get("avgprc") or pos.sl_trigger_price)
                    reason = self._resolve_sl_exit_reason_locked(pos)
                    self._close_position_record_locked(
                        pos,
                        exit_px,
                        reason,
                        signal_exit_ltp=float(pos.sl_trigger_price)
                        if float(pos.sl_trigger_price or 0.0) > 0
                        else float(ltp),
                    )
                    return True

        pos.unrealized_pnl = round((ltp - pos.entry_avg_price) * pos.remaining_qty, 2)
        cur_total_mtm = round(float(pos.realized_pnl) + float(pos.unrealized_pnl), 2)
        pos.highest_mtm = max(float(getattr(pos, "highest_mtm", 0.0) or 0.0), cur_total_mtm)

        if pos.state not in {
            PositionState.OPEN_FULL,
            PositionState.OPEN_FULL_BREAKEVEN,
            PositionState.OPEN_PARTIAL_TRAILING,
        }:
            return False

        if getattr(pos, "pure_supertrend_trail", False):
            if getattr(pos, "strategy_mode", "ORB_5GATE") == "NIFTY_04011_ST":
                return self._apply_afternoon_profit_lock_locked(
                    pos, float(ltp), tick_time, INDEX_SPECS[index_name]
                )
            return False

        spec = INDEX_SPECS[index_name]
        gain = ltp - pos.entry_avg_price
        state_changed = False

        # 1. Target 1 (+40 Nifty / +80 BNF): reduce SL-LMT qty to 50%, exit 50% via LMT
        if gain >= spec.target1_pts and pos.state in {
            PositionState.OPEN_FULL,
            PositionState.OPEN_FULL_BREAKEVEN,
        }:
            self._execute_partial_target1_locked(pos, ltp, spec)
            state_changed = True

        # 2. Breakeven (+20 Nifty / +45 BNF): move SL to cost (Entry_Avg_Price)
        elif gain >= spec.breakeven_trigger_pts and pos.state == PositionState.OPEN_FULL:
            self._move_sl_to_breakeven_locked(pos, spec)
            state_changed = True

        # 3. Step Trailing on remaining 50% after Target 1
        if pos.state == PositionState.OPEN_PARTIAL_TRAILING:
            prev_steps = pos.trail_steps_applied
            self._apply_step_trailing_locked(pos, ltp, spec)
            if pos.trail_steps_applied != prev_steps:
                state_changed = True

        return state_changed

    def _resolve_profit_lock_tiers_locked(
        self,
        pos: ActivePosition,
        spec: IndexSpec,
    ) -> List[Tuple[float, float]]:
        """Return lot-scaled ascending (trigger_mtm, lock_mtm) profit-lock tiers."""
        unit_lot = max(1, int(getattr(pos.contract, "lot_size", 0) or spec.lot_size))
        ref_lots = max(1, int(round(pos.initial_qty / unit_lot)))
        parsed = parse_profit_lock_tiers(getattr(self.settings, "nifty_04011_profit_lock_tiers", ""))
        if parsed:
            return [(round(trig * ref_lots, 2), round(lock * ref_lots, 2)) for trig, lock in parsed]
        be_trig = float(getattr(self.settings, "nifty_04011_be_trigger_mtm", 5000.0) or 0.0)
        if be_trig <= 0:
            return []
        scale = ref_lots / 2.0
        be_lock = float(getattr(self.settings, "nifty_04011_be_lock_mtm", 300.0) or 0.0)
        return [(round(be_trig * scale, 2), round(be_lock * scale, 2))]

    def _apply_afternoon_profit_lock_locked(
        self,
        pos: ActivePosition,
        ltp: float,
        tick_time: Optional[datetime],
        spec: IndexSpec,
    ) -> bool:
        """Option 1 stepped profit protection: after 12:00 IST, ratchet exchange SL-LMT through profit tiers."""
        if pos.remaining_qty <= 0 or pos.entry_avg_price <= 0:
            return False
        tiers = self._resolve_profit_lock_tiers_locked(pos, spec)
        if not tiers:
            return False

        be_after = getattr(self.settings, "nifty_04011_be_after_time", dt_time(12, 0, 0))
        if not isinstance(be_after, dt_time):
            be_after = dt_time(12, 0, 0)
        now_dt = tick_time or datetime.now(IST)
        if now_dt.tzinfo is None:
            now_dt = IST.localize(now_dt)
        else:
            now_dt = now_dt.astimezone(IST)
        if now_dt.time() < be_after:
            return False

        peak_mtm = float(getattr(pos, "highest_mtm", 0.0) or 0.0)
        matched_trig = 0.0
        matched_lock = 0.0
        has_match = False
        for trig, lock in tiers:
            if peak_mtm >= trig:
                matched_trig = trig
                matched_lock = lock
                has_match = True
        if not has_match:
            return False

        was_locked = bool(getattr(pos, "be_profit_locked", False))
        prev_locked_mtm = float(getattr(pos, "profit_lock_level_mtm", 0.0) or 0.0)
        needs_lock_or_escalate = (not was_locked) or (matched_lock > prev_locked_mtm)
        be_trig_px = round(pos.entry_avg_price + (matched_lock / max(1, pos.remaining_qty)), 1)

        if needs_lock_or_escalate:
            if ltp <= be_trig_px:
                logger.info(
                    "Option 1 Afternoon BE instant exit for %s: ltp=%.2f <= lock_px=%.2f (peak_mtm=%.0f)",
                    pos.contract.tradingsymbol,
                    ltp,
                    be_trig_px,
                    pos.highest_mtm,
                )
                self._exit_position_locked(pos, "BE_PROFIT_LOCK")
                return True

            be_lim_px = round(max(0.05, be_trig_px - spec.sl_buffer_pts), 1)
            sl_modified = False
            mod_err = ""
            if pos.sl_order_id and be_trig_px > pos.sl_trigger_price:
                try:
                    resp = self.client.modify_order(
                        orderno=pos.sl_order_id,
                        exchange=pos.contract.exchange,
                        tradingsymbol=pos.contract.tradingsymbol,
                        newquantity=pos.remaining_qty,
                        newprice_type="SL-LMT",
                        newprice=be_lim_px,
                        newtrigger_price=be_trig_px,
                    )
                except Exception as exc:
                    resp = None
                    mod_err = str(exc)
                if isinstance(resp, dict) and resp.get("stat") == "Ok":
                    pos.sl_trigger_price = be_trig_px
                    pos.sl_limit_price = be_lim_px
                    pos.be_sl_modify_retry_needed = False
                    sl_modified = True
                else:
                    mod_err = str(resp) if resp is not None else mod_err
                    if self.settings.mode == "LIVE":
                        try:
                            sl_st_info = self.client.get_order_status(pos.sl_order_id)
                        except Exception:
                            sl_st_info = None
                        if sl_st_info and str(sl_st_info.get("status", "")).upper() == "COMPLETE":
                            exit_px = float(sl_st_info.get("avgprc") or pos.sl_trigger_price or ltp)
                            self._close_position_record_locked(
                                pos,
                                exit_px,
                                "INITIAL_SL" if pos.state == PositionState.OPEN_FULL else "BE_PROFIT_LOCK",
                                signal_exit_ltp=float(ltp),
                            )
                            return True
            else:
                sl_modified = True

            pos.be_profit_locked = True
            pos.profit_lock_level_mtm = matched_lock
            pos.profit_lock_tier_trigger = matched_trig
            pos.state = PositionState.OPEN_FULL_BREAKEVEN
            if sl_modified or self.settings.mode != "LIVE":
                self._clear_execution_alert_locked(f"be_mod:{pos.trade_id}")
                action_lbl = "Tier UP SL moved" if was_locked else "SL moved"
                msg = (
                    f"[{self.settings.mode}] {pos.contract.tradingsymbol}: Peak MTM +₹{pos.highest_mtm:,.0f} "
                    f"(Tier +₹{matched_trig:,.0f}, after {be_after.strftime('%H:%M')} IST) -> "
                    f"{action_lbl} to ₹{be_trig_px:.1f} (+₹{matched_lock:,.0f} locked)"
                )
                logger.info(msg)
                if self.notifier:
                    self.notifier.send_async(msg)
            else:
                pos.be_sl_modify_retry_needed = True
                pos.last_be_modify_retry_monotonic = time.monotonic()
                msg = (
                    f"⚠️ [{self.settings.mode}] {pos.contract.tradingsymbol}: Peak MTM +₹{pos.highest_mtm:,.0f} "
                    f"-> Exchange SL modify to Lock ₹{be_trig_px:.1f} (+₹{matched_lock:,.0f}) FAILED ({mod_err}). "
                    f"Software BE guard active, auto-retrying every 10s."
                )
                logger.warning(msg)
                self._set_execution_alert_locked(
                    key=f"be_mod:{pos.trade_id}",
                    code="BE_SL_MODIFY_FAILED",
                    severity="WARNING",
                    title=f"EXCHANGE BE SL MODIFY FAILED ({pos.contract.tradingsymbol})",
                    detail=f"Exchange SL still at ₹{pos.sl_trigger_price:.1f} instead of ₹{be_trig_px:.1f} ({mod_err}).",
                    action="Software BE exit guard is active and AutoORB will retry ModifyOrder every 10s.",
                    tradingsymbol=pos.contract.tradingsymbol,
                    order_id=str(pos.sl_order_id or ""),
                )
                self._send_throttled_alert_locked(f"be_mod:{pos.trade_id}", msg, min_interval_sec=30.0)
            return True

        # Fallback software guard if exchange SL-LMT did not reflect updated trigger or no sl_order_id
        eff_locked = max(matched_lock, prev_locked_mtm)
        guard_trig_px = round(pos.entry_avg_price + (eff_locked / max(1, pos.remaining_qty)), 1)
        if ltp <= guard_trig_px and (not pos.sl_order_id or pos.sl_trigger_price < guard_trig_px):
            self._exit_position_locked(pos, "BE_PROFIT_LOCK")
            return True
        return False

    def _move_sl_to_breakeven_locked(self, pos: ActivePosition, spec: IndexSpec) -> None:
        new_trig = round(pos.entry_avg_price, 1)
        new_lim = round(max(0.05, new_trig - spec.sl_buffer_pts), 1)
        if pos.sl_order_id and new_trig > pos.sl_trigger_price:
            try:
                resp = self.client.modify_order(
                    orderno=pos.sl_order_id,
                    exchange=pos.contract.exchange,
                    tradingsymbol=pos.contract.tradingsymbol,
                    newquantity=pos.remaining_qty,
                    newprice_type="SL-LMT",
                    newprice=new_lim,
                    newtrigger_price=new_trig,
                )
            except Exception as exc:
                resp = {"stat": "Not_Ok", "emsg": str(exc)}
            if isinstance(resp, dict) and resp.get("stat") == "Ok":
                pos.sl_trigger_price = new_trig
                pos.sl_limit_price = new_lim
            elif self.settings.mode == "LIVE":
                logger.warning(
                    "[LIVE] Failed moving SL to BREAKEVEN for %s: %s",
                    pos.contract.tradingsymbol,
                    resp,
                )
                return
        pos.state = PositionState.OPEN_FULL_BREAKEVEN
        logger.info("SL moved to BREAKEVEN for %s: trig=%.2f", pos.contract.tradingsymbol, pos.sl_trigger_price)

    def _execute_partial_target1_locked(self, pos: ActivePosition, ltp: float, spec: IndexSpec) -> None:
        partial_qty = min(pos.remaining_qty, pos.contract.lot_size * max(1, spec.default_lots // 2))
        rem_qty = pos.remaining_qty - partial_qty

        if rem_qty <= 0:
            self._exit_position_locked(pos, "TARGET_1")
            return

        # Step A: Reduce resting SL-LMT quantity FIRST (and lift SL at least to breakeven) to avoid margin lock
        new_trig = round(max(pos.sl_trigger_price, pos.entry_avg_price), 1)
        new_lim = round(max(0.05, new_trig - spec.sl_buffer_pts), 1)
        if pos.sl_order_id and rem_qty > 0:
            try:
                mod_resp = self.client.modify_order(
                    orderno=pos.sl_order_id,
                    exchange=pos.contract.exchange,
                    tradingsymbol=pos.contract.tradingsymbol,
                    newquantity=rem_qty,
                    newprice_type="SL-LMT",
                    newprice=new_lim,
                    newtrigger_price=new_trig,
                )
            except Exception as exc:
                mod_resp = {"stat": "Not_Ok", "emsg": str(exc)}
            if self.settings.mode == "LIVE" and (not isinstance(mod_resp, dict) or mod_resp.get("stat") != "Ok"):
                logger.warning(
                    "[LIVE] Aborting Target 1 partial exit for %s — SL qty modify failed (%s)",
                    pos.contract.tradingsymbol,
                    mod_resp,
                )
                self._send_throttled_alert_locked(
                    f"t1_mod:{pos.trade_id}",
                    f"⚠️ <b>[LIVE] Target 1 Partial Deferred</b>\n{pos.contract.tradingsymbol}: SL modify failed (<code>{mod_resp}</code>)",
                    min_interval_sec=30.0,
                )
                return
            pos.sl_trigger_price = new_trig
            pos.sl_limit_price = new_lim

        # Step B: Book 50% Target 1 via marketable LMT sell order
        exit_lmt = round(max(0.05, ltp - 1.0), 1)
        prd_type = getattr(pos, "product_type", getattr(INDEX_SPECS.get(pos.index_name), "product_type", "M"))
        try:
            resp = self.client.place_order(
                buy_or_sell="S",
                exchange=pos.contract.exchange,
                tradingsymbol=pos.contract.tradingsymbol,
                quantity=partial_qty,
                price_type="LMT",
                price=exit_lmt,
                product_type=prd_type,
                retention="DAY",
                discloseqty=0,
                remarks=self.settings.sebi_algo_id,
            )
        except Exception as exc:
            resp = {"stat": "Not_Ok", "emsg": str(exc)}
        if self.settings.mode == "LIVE" and (not isinstance(resp, dict) or resp.get("stat") != "Ok"):
            logger.error(
                "[LIVE] Target 1 partial sell failed for %s: %s",
                pos.contract.tradingsymbol,
                resp,
            )
            return
        fill_px = ltp
        if isinstance(resp, dict) and resp.get("stat") == "Ok":
            pos.target1_order_id = str(resp.get("norenordno"))
            status_info = self.client.get_order_status(pos.target1_order_id)
            if status_info and float(status_info.get("avgprc") or 0) > 0:
                fill_px = float(status_info["avgprc"])

        booked_pnl = round((fill_px - pos.entry_avg_price) * partial_qty, 2)
        pos.realized_pnl = round(pos.realized_pnl + booked_pnl, 2)
        pos.remaining_qty = rem_qty
        pos.unrealized_pnl = round((ltp - pos.entry_avg_price) * pos.remaining_qty, 2)
        pos.state = PositionState.OPEN_PARTIAL_TRAILING

        msg = (
            f"[{self.settings.mode}] TARGET 1 BOOKED (50%) {pos.contract.tradingsymbol} "
            f"qty={partial_qty} @ ₹{fill_px:.2f} (+₹{booked_pnl:.2f}); trailing {rem_qty} qty"
        )
        logger.info(msg)
        if self.notifier:
            self.notifier.send_async(msg)

    def _apply_step_trailing_locked(self, pos: ActivePosition, ltp: float, spec: IndexSpec) -> None:
        """Trail remaining 50% SL upward by trail_step_pts for every trail_step_pts gain above Target 1."""
        gain_above_t1 = ltp - (pos.entry_avg_price + spec.target1_pts)
        if gain_above_t1 < spec.trail_step_pts:
            return
        steps = int(math.floor(gain_above_t1 / spec.trail_step_pts))
        if steps <= pos.trail_steps_applied:
            return

        new_trig = round(pos.entry_avg_price + (steps * spec.trail_step_pts), 1)
        if new_trig <= pos.sl_trigger_price:
            return

        new_lim = round(max(0.05, new_trig - spec.sl_buffer_pts), 1)
        if pos.sl_order_id:
            try:
                resp = self.client.modify_order(
                    orderno=pos.sl_order_id,
                    exchange=pos.contract.exchange,
                    tradingsymbol=pos.contract.tradingsymbol,
                    newquantity=pos.remaining_qty,
                    newprice_type="SL-LMT",
                    newprice=new_lim,
                    newtrigger_price=new_trig,
                )
            except Exception as exc:
                logger.warning("Step trailing modify failed for %s: %s", pos.contract.tradingsymbol, exc)
                resp = None
            if isinstance(resp, dict) and resp.get("stat") == "Ok":
                pos.sl_trigger_price = new_trig
                pos.sl_limit_price = new_lim
                pos.trail_steps_applied = steps
                logger.info(
                    "Trailed SL step %d for %s -> trig=%.2f prc=%.2f",
                    steps,
                    pos.contract.tradingsymbol,
                    new_trig,
                    new_lim,
                )

    def _close_position_record_locked(
        self,
        pos: ActivePosition,
        exit_price: float,
        exit_reason: str,
        signal_exit_ltp: Optional[float] = None,
    ) -> TradeRecord:
        if exit_reason == "SUPERTREND_AUTO":
            exit_reason = "SUPERTREND_TRAIL" if exit_price > pos.entry_avg_price else "SUPERTREND_SL"
        rem_pnl = (exit_price - pos.entry_avg_price) * pos.remaining_qty
        gross_pnl = round(pos.realized_pnl + rem_pnl, 2)
        charges_est = self._estimate_charges(pos.entry_avg_price, exit_price, pos.initial_qty)
        net_pnl = round(gross_pnl - charges_est, 2)
        self.realized_pnl_today = round(self.realized_pnl_today + gross_pnl, 2)
        self.realized_pnl_by_index[pos.index_name] = round(
            self.realized_pnl_by_index.get(pos.index_name, 0.0) + gross_pnl, 2
        )

        now_ist = datetime.now(IST)
        weighted_exit = round(
            pos.entry_avg_price + (gross_pnl / pos.initial_qty) if pos.initial_qty > 0 else exit_price,
            2,
        )
        sig_in = round(float(getattr(pos, "signal_entry_ltp", 0.0) or pos.entry_avg_price), 2)
        raw_sig_out = (
            float(signal_exit_ltp)
            if (signal_exit_ltp is not None and float(signal_exit_ltp) > 0)
            else (float(pos.last_ltp) if float(pos.last_ltp or 0.0) > 0 else float(weighted_exit))
        )
        sig_out = round(raw_sig_out, 2)
        entry_slip_pts = round(float(pos.entry_avg_price) - sig_in, 2)
        exit_slip_pts = round(sig_out - float(weighted_exit), 2)
        total_slip_pts = round(entry_slip_pts + exit_slip_pts, 2)
        total_slip_rs = round(total_slip_pts * int(pos.initial_qty), 2)
        record = TradeRecord(
            trade_id=pos.trade_id,
            date=now_ist.strftime("%Y-%m-%d"),
            index_name=pos.index_name,
            tradingsymbol=pos.contract.tradingsymbol,
            signal_type=pos.signal_type,
            quantity=pos.initial_qty,
            entry_time=(pos.entry_time or now_ist).strftime("%H:%M:%S"),
            entry_price=pos.entry_avg_price,
            exit_time=now_ist.strftime("%H:%M:%S"),
            exit_price=weighted_exit,
            gross_pnl=gross_pnl,
            charges_est=charges_est,
            net_pnl=net_pnl,
            exit_reason=exit_reason,
            mode=self.settings.mode,
            signal_entry_ltp=sig_in,
            signal_exit_ltp=sig_out,
            entry_slippage_pts=entry_slip_pts,
            exit_slippage_pts=exit_slip_pts,
            total_slippage_pts=total_slip_pts,
            total_slippage_rs=total_slip_rs,
        )
        self.completed_trades.append(record)
        self._append_slippage_ledger_locked(record)
        self.positions.pop(pos.position_key or pos.index_name, None)
        self._clear_execution_alert_locked(f"exit:{pos.trade_id}")
        self._clear_execution_alert_locked(f"sl:{pos.trade_id}")
        self._clear_execution_alert_locked(f"be_mod:{pos.trade_id}")
        self._clear_execution_alert_locked(f"mismatch:{pos.contract.tradingsymbol}")
        self._clear_execution_alert_locked(f"orphan:{pos.contract.tradingsymbol}")
        if exit_reason in {"INITIAL_SL", "STOP_LOSS"}:
            self.sl_hit_today_by_index[pos.index_name] = True

        # Track weekly losses for Weekly Circuit Breaker
        if net_pnl < 0:
            cal_week = (now_ist.year, now_ist.isocalendar()[1])
            self.weekly_losses[cal_week] = self.weekly_losses.get(cal_week, 0) + 1
            max_w = getattr(self.settings, "max_weekly_losses", 0)
            if max_w > 0 and self.weekly_losses[cal_week] >= max_w:
                logger.warning(
                    "WEEKLY CIRCUIT BREAKER REACHED: %d losses in week %s. Halting new entries for the rest of this week.",
                    self.weekly_losses[cal_week],
                    cal_week,
                )

        if pos.sl_order_id:
            self._last_sl_status_poll_mono.pop(pos.sl_order_id, None)

        msg = (
            f"[{self.settings.mode}] CLOSED {pos.contract.tradingsymbol} ({exit_reason}) "
            f"| Gross: ₹{gross_pnl:+.2f} | Net: ₹{net_pnl:+.2f} "
            f"| Slip RT: {total_slip_pts:+.2f}pt (In {entry_slip_pts:+.2f} / Out {exit_slip_pts:+.2f}, ₹{total_slip_rs:+.2f})"
        )
        logger.info(msg)
        if self.notifier:
            self.notifier.send_async(msg)
        return record

    @staticmethod
    def _estimate_charges(entry_px: float, exit_px: float, qty: int) -> float:
        turnover_sell = exit_px * qty
        turnover_total = (entry_px + exit_px) * qty
        stt = turnover_sell * 0.001
        exch_txn = turnover_total * 0.00053
        sebi_stamp = turnover_total * 0.00003
        gst = (exch_txn) * 0.18
        return round(stt + exch_txn + sebi_stamp + gst, 2)

    def _evaluate_combined_profit_lock_locked(self) -> bool:
        """Arm/ratchet stepped combined portfolio MTM floor and exit all open legs if floor is hit."""
        if self.halted or self.combined_profit_lock_triggered:
            return False
        if not bool(getattr(self.settings, "combined_profit_lock_enabled", False)):
            return False
        active_positions = [
            p
            for p in self.positions.values()
            if p.state
            in {
                PositionState.OPEN_FULL,
                PositionState.OPEN_FULL_BREAKEVEN,
                PositionState.OPEN_PARTIAL_TRAILING,
            }
        ]
        if not active_positions:
            return False

        start_mtm = float(getattr(self.settings, "combined_profit_lock_start_mtm", 8000.0) or 0.0)
        step_mtm = float(getattr(self.settings, "combined_profit_lock_step_mtm", 4000.0) or 0.0)
        ratio = float(getattr(self.settings, "combined_profit_lock_ratio", 0.50) or 0.0)
        if start_mtm <= 0.0 or ratio <= 0.0:
            return False

        cur_mtm = round(
            float(self.realized_pnl_today)
            + sum(float(p.realized_pnl) + float(p.unrealized_pnl) for p in self.positions.values()),
            2,
        )
        self.combined_peak_mtm_today = max(float(self.combined_peak_mtm_today or 0.0), cur_mtm)
        tier_trig, new_floor = compute_combined_profit_lock(
            self.combined_peak_mtm_today,
            start_mtm=start_mtm,
            step_mtm=step_mtm,
            ratio=ratio,
        )
        changed = False
        if new_floor is not None and (
            self.combined_profit_lock_floor is None or new_floor > self.combined_profit_lock_floor
        ):
            was_armed = self.combined_profit_lock_floor is not None
            self.combined_profit_lock_trigger = tier_trig
            self.combined_profit_lock_floor = new_floor
            changed = True
            verb = "RAISED" if was_armed else "ARMED"
            msg = (
                f"🔒 [{self.settings.mode}] Combined MTM Lock {verb}: Peak +₹{self.combined_peak_mtm_today:,.0f} "
                f"(Tier +₹{tier_trig:,.0f}) -> Floor locked at +₹{new_floor:,.0f}"
            )
            logger.info(msg)
            if self.notifier:
                self.notifier.send_async(msg)

        if self.combined_profit_lock_floor is not None and cur_mtm <= self.combined_profit_lock_floor:
            floor_val = float(self.combined_profit_lock_floor)
            peak_val = float(self.combined_peak_mtm_today)
            self.combined_profit_lock_triggered = True
            reason = f"COMBINED_PROFIT_LOCK (Peak +₹{peak_val:,.0f} -> Floor +₹{floor_val:,.0f}, MTM ₹{cur_mtm:+,.2f})"
            logger.info("COMBINED PROFIT LOCK TRIGGERED: %s", reason)
            self._liquidate_all_locked(exit_reason="COMBINED_PROFIT_LOCK")
            self.halted = True
            self.halt_reason = reason
            if self.notifier:
                self.notifier.send_async(
                    f"✅ [{self.settings.mode}] COMBINED PROFIT LOCK EXIT: MTM ₹{cur_mtm:+,.2f} <= Floor +₹{floor_val:,.0f} "
                    f"(Peak +₹{peak_val:,.0f}) — Exited all open legs & halted for day."
                )
            return True
        return changed

    def check_mtm_kill_switch(self) -> bool:
        """Monitor live MTM every 1s; enforce Combined Profit Lock and liquidate if daily loss cap breaches."""
        comb_changed = False
        with self._lock:
            if self.halted:
                return True
            comb_changed = self._evaluate_combined_profit_lock_locked()
            if self.combined_profit_lock_triggered:
                self._notify_state_changed()
                return True
            is_04011 = getattr(self.settings, "strategy_profile", "NIFTY_04011_ST") == "NIFTY_04011_ST"
            if is_04011 and self.custom_max_daily_loss is None:
                any_triggered = False
                for capped_idx in ("NIFTY", "BANKNIFTY", "SENSEX"):
                    if self.sl_hit_today_by_index.get(capped_idx, False):
                        continue
                    idx_limit = self.get_index_max_daily_loss(capped_idx)
                    if idx_limit <= 0:
                        continue
                    idx_positions = [p for p in self.positions.values() if p.index_name == capped_idx]
                    if capped_idx in self.realized_pnl_by_index or idx_positions:
                        idx_real = float(self.realized_pnl_by_index.get(capped_idx, 0.0))
                    elif capped_idx == "NIFTY" and not self.realized_pnl_by_index and not self.positions:
                        idx_real = float(self.realized_pnl_today)
                    else:
                        idx_real = 0.0
                    idx_mtm = round(
                        idx_real + sum(float(p.realized_pnl) + float(p.unrealized_pnl) for p in idx_positions),
                        2,
                    )
                    if idx_mtm > -abs(idx_limit):
                        continue

                    reason = f"{capped_idx} DAILY_LOSS_LIMIT_BREACHED (MTM ₹{idx_mtm:.2f} <= -₹{idx_limit:.2f})"
                    other_positions = [p for p in self.positions.values() if p.index_name != capped_idx]
                    other_enabled = any(k != capped_idx and v for k, v in self.get_enabled_indices().items())
                    if other_positions or (idx_positions and other_enabled):
                        logger.critical(
                            "%s KILL SWITCH TRIGGERED (other indices kept active): %s",
                            capped_idx,
                            reason,
                        )
                        for p in idx_positions:
                            self._exit_position_locked(p, "KILL_SWITCH_MTM")
                        self.sl_hit_today_by_index[capped_idx] = True
                        if self.notifier:
                            self.notifier.send_async(f"🚨 {capped_idx} KILL SWITCH: {reason}")
                        any_triggered = True
                    else:
                        logger.critical("KILL SWITCH TRIGGERED: %s", reason)
                        self._liquidate_all_locked(exit_reason="KILL_SWITCH_MTM")
                        self.halted = True
                        self.halt_reason = reason
                        if self.notifier:
                            self.notifier.send_async(f"🚨 CRITICAL KILL SWITCH: {reason}")
                        any_triggered = True
                        break
                if not any_triggered:
                    if comb_changed:
                        self._notify_state_changed()
                    return False
                self._notify_state_changed()
                return True
            else:
                max_limit = self.get_dynamic_max_daily_loss()
                mtm = self.total_mtm()
                if mtm > -abs(max_limit):
                    if comb_changed:
                        self._notify_state_changed()
                    return False

                reason = f"DAILY_LOSS_LIMIT_BREACHED (MTM ₹{mtm:.2f} <= -₹{max_limit:.2f})"
                logger.critical("KILL SWITCH TRIGGERED: %s", reason)
                self._liquidate_all_locked(exit_reason="KILL_SWITCH_MTM")
                self.halted = True
                self.halt_reason = reason
                if self.notifier:
                    self.notifier.send_async(f"🚨 CRITICAL KILL SWITCH: {reason}")
        self._notify_state_changed()
        return True

    def _exit_position_locked(self, pos: ActivePosition, reason: str) -> None:
        """Cancel working SL order and execute market exit for remaining quantity."""
        if pos.state == PositionState.ENTERING:
            self.client.cancel_order(pos.entry_order_id)
            self.positions.pop(pos.position_key or pos.index_name, None)
            return

        if pos.sl_order_id:
            try:
                self.client.cancel_order(pos.sl_order_id)
            except Exception as e:
                logger.warning("Error cancelling SL order %s: %s", pos.sl_order_id, e)

        token_key = f"{pos.contract.exchange}|{pos.contract.token}"
        spec_for_exit = INDEX_SPECS.get(pos.index_name)
        spot_px = self.client.get_ltp(spec_for_exit.spot_key) if spec_for_exit else None
        cached_ltp = self.client.get_ltp(token_key)
        if cached_ltp is not None and is_sane_option_ltp(
            cached_ltp, pos.contract.strike, pos.contract.option_type, spot_price=spot_px
        ):
            ltp = float(cached_ltp)
        elif pos.last_ltp > 0 and is_sane_option_ltp(
            pos.last_ltp, pos.contract.strike, pos.contract.option_type, spot_price=spot_px
        ):
            ltp = float(pos.last_ltp)
        else:
            ltp = float(pos.entry_avg_price)
        aggr_limit = round(max(0.05, float(ltp) - 5.0), 1)
        prd_type = getattr(pos, "product_type", getattr(INDEX_SPECS.get(pos.index_name), "product_type", "M"))
        resp = self.client.place_order(
            buy_or_sell="S",
            exchange=pos.contract.exchange,
            tradingsymbol=pos.contract.tradingsymbol,
            quantity=pos.remaining_qty,
            price_type="LMT",
            price=aggr_limit,
            product_type=prd_type,
            retention="DAY",
            discloseqty=0,
            remarks=self.settings.sebi_algo_id,
        )
        exit_px = float(ltp)
        if isinstance(resp, dict) and resp.get("stat") == "Ok":
            oid = str(resp.get("norenordno"))
            status_info = self.client.get_order_status(oid)
            if status_info and float(status_info.get("avgprc") or 0) > 0:
                exit_px = float(status_info["avgprc"])
    @staticmethod
    def _resolve_sl_exit_reason_locked(pos: ActivePosition) -> str:
        if pos.state == PositionState.OPEN_PARTIAL_TRAILING:
            return "TRAILING_SL"
        if pos.state == PositionState.OPEN_FULL_BREAKEVEN:
            return "BE_PROFIT_LOCK" if getattr(pos, "be_profit_locked", False) else "BREAKEVEN_SL"
        return "INITIAL_SL"

    def _mark_exit_pending_locked(
        self,
        pos: ActivePosition,
        reason: str,
        code: str,
        title: str,
        detail: str,
        action: str,
        order_id: str = "",
    ) -> None:
        pos.state = PositionState.EXITING
        pos.exit_pending_reason = reason
        pos.exit_retry_count = int(getattr(pos, "exit_retry_count", 0) or 0) + 1
        pos.last_exit_error = detail
        logger.critical("🚨 [LIVE] %s: %s | %s", title, detail, action)
        self._set_execution_alert_locked(
            key=f"exit:{pos.trade_id}",
            code=code,
            severity="CRITICAL",
            title=title,
            detail=detail,
            action=action,
            tradingsymbol=pos.contract.tradingsymbol,
            order_id=order_id,
        )
        tg_msg = (
            f"🚨 <b>[LIVE] {title}</b>\n"
            f"Symbol: <code>{pos.contract.tradingsymbol}</code> ({pos.remaining_qty} qty) | Reason: {reason}\n"
            f"Detail: <code>{detail}</code>\n"
            f"<b>Action:</b> {action}"
        )
        self._send_throttled_alert_locked(f"exit:{pos.trade_id}", tg_msg, min_interval_sec=30.0)

    def _exit_position_locked(self, pos: ActivePosition, reason: str) -> bool:
        """Cancel working SL order and execute verified market exit for remaining quantity."""
        is_live = self.settings.mode == "LIVE"

        if pos.state == PositionState.ENTERING:
            cancel_ok = True
            cancel_err = ""
            try:
                c_resp = self.client.cancel_order(pos.entry_order_id)
                if is_live and isinstance(c_resp, dict) and c_resp.get("stat") not in (None, "Ok"):
                    cancel_ok = False
                    cancel_err = str(c_resp)
            except Exception as exc:
                cancel_ok = False
                cancel_err = str(exc)

            if not is_live:
                self.positions.pop(pos.position_key or pos.index_name, None)
                return True

            try:
                entry_info = self.client.get_order_status(pos.entry_order_id)
            except Exception:
                entry_info = None
            est = str((entry_info or {}).get("status") or "").upper()
            if est == "COMPLETE":
                self._check_entry_fill_locked(pos)
                if pos.state == PositionState.ENTERING:
                    pos.state = PositionState.OPEN_FULL
            elif est in {"CANCELED", "REJECTED"} or (cancel_ok and entry_info is None):
                self.positions.pop(pos.position_key or pos.index_name, None)
                self._clear_execution_alert_locked(f"exit:{pos.trade_id}")
                return True
            else:
                self._mark_exit_pending_locked(
                    pos,
                    reason=reason,
                    code="LIVE_ENTRY_CANCEL_FAILED",
                    title=f"ENTRY CANCEL UNCONFIRMED ({pos.contract.tradingsymbol})",
                    detail=f"Entry {pos.entry_order_id} status={est or 'UNKNOWN'} ({cancel_err or 'not canceled'})",
                    action=f"Check Shoonya Order Book for entry {pos.entry_order_id}; AutoORB is retrying every 5s.",
                    order_id=str(pos.entry_order_id),
                )
                return False

        token_key = f"{pos.contract.exchange}|{pos.contract.token}"
        spec_for_exit = INDEX_SPECS.get(pos.index_name)
        spot_px = self.client.get_ltp(spec_for_exit.spot_key) if spec_for_exit else None
        cached_ltp = self.client.get_ltp(token_key)
        if cached_ltp is not None and is_sane_option_ltp(
            cached_ltp, pos.contract.strike, pos.contract.option_type, spot_price=spot_px
        ):
            ltp = float(cached_ltp)
        elif pos.last_ltp > 0 and is_sane_option_ltp(
            pos.last_ltp, pos.contract.strike, pos.contract.option_type, spot_price=spot_px
        ):
            ltp = float(pos.last_ltp)
        else:
            ltp = float(pos.entry_avg_price)

        if not is_live:
            if pos.sl_order_id:
                try:
                    self.client.cancel_order(pos.sl_order_id)
                except Exception as e:
                    logger.warning("Error cancelling SL order %s: %s", pos.sl_order_id, e)
            aggr_limit = round(max(0.05, float(ltp) - 5.0), 1)
            prd_type = getattr(pos, "product_type", getattr(spec_for_exit, "product_type", "M"))
            resp = self.client.place_order(
                buy_or_sell="S",
                exchange=pos.contract.exchange,
                tradingsymbol=pos.contract.tradingsymbol,
                quantity=pos.remaining_qty,
                price_type="LMT",
                price=aggr_limit,
                product_type=prd_type,
                retention="DAY",
                discloseqty=0,
                remarks=self.settings.sebi_algo_id,
            )
            exit_px = float(ltp)
            if isinstance(resp, dict) and resp.get("stat") == "Ok":
                oid = str(resp.get("norenordno"))
                status_info = self.client.get_order_status(oid)
                if status_info and float(status_info.get("avgprc") or 0) > 0:
                    exit_px = float(status_info["avgprc"])
            self._close_position_record_locked(pos, exit_px, reason, signal_exit_ltp=float(ltp))
            return True

        # LIVE mode: verified multi-step exit — never drop an open live position on broker/auth failure
        pos.last_exit_attempt_monotonic = time.monotonic()

        # Step A: If an earlier live SELL exit order was already submitted, check/chase it first
        if pos.exit_order_id:
            try:
                prev_info = self.client.get_order_status(pos.exit_order_id)
            except Exception:
                prev_info = None
            pst = str((prev_info or {}).get("status") or "").upper()
            if pst == "COMPLETE":
                exit_px = float((prev_info or {}).get("avgprc") or ltp)
                self._close_position_record_locked(pos, exit_px, reason, signal_exit_ltp=float(ltp))
                return True
            if pst in {"OPEN", "PENDING", "TRIGGER_PENDING"}:
                chase_buf = max(10.0, min(80.0, round(float(ltp) * 0.10, 1)))
                chase_px = round(max(0.05, float(ltp) - chase_buf), 1)
                try:
                    self.client.modify_order(
                        orderno=pos.exit_order_id,
                        exchange=pos.contract.exchange,
                        tradingsymbol=pos.contract.tradingsymbol,
                        newquantity=pos.remaining_qty,
                        newprice_type="LMT",
                        newprice=chase_px,
                    )
                except Exception as exc:
                    logger.warning("Failed chasing open SELL %s: %s", pos.exit_order_id, exc)
                time.sleep(0.35)
                try:
                    prev_info2 = self.client.get_order_status(pos.exit_order_id)
                except Exception:
                    prev_info2 = None
                pst2 = str((prev_info2 or {}).get("status") or "").upper()
                if pst2 == "COMPLETE":
                    exit_px = float((prev_info2 or {}).get("avgprc") or ltp)
                    self._close_position_record_locked(pos, exit_px, reason, signal_exit_ltp=float(ltp))
                    return True
                if pst2 not in {"REJECTED", "CANCELED"}:
                    self._mark_exit_pending_locked(
                        pos,
                        reason=reason,
                        code="LIVE_EXIT_OPEN",
                        title=f"LIVE EXIT ORDER STILL OPEN ({pos.contract.tradingsymbol})",
                        detail=f"SELL order {pos.exit_order_id} status={pst2 or pst or 'UNKNOWN'} @ LMT ₹{chase_px:.1f}",
                        action="AutoORB is chasing this limit order every 5s. Modify/market-exit in Shoonya if illiquid.",
                        order_id=str(pos.exit_order_id),
                    )
                    return False
                pos.exit_order_id = None
            elif pst in {"REJECTED", "CANCELED"}:
                pos.exit_order_id = None
            else:
                netqty_check = self._get_broker_netqty_locked(pos.contract.tradingsymbol)
                if netqty_check == 0:
                    self._close_position_record_locked(pos, float(ltp), reason, signal_exit_ltp=float(ltp))
                    return True
                pos.exit_order_id = None

        # Step B: Cancel & verify resting SL order BEFORE placing SELL (prevents margin shortfall + double short)
        if pos.sl_order_id:
            cancel_ok = False
            cancel_err = ""
            for attempt in range(2):
                try:
                    c_resp = self.client.cancel_order(pos.sl_order_id)
                    if isinstance(c_resp, dict) and c_resp.get("stat") == "Ok":
                        cancel_ok = True
                        break
                    cancel_err = str(c_resp)
                except Exception as exc:
                    cancel_err = str(exc)
                if attempt == 0:
                    time.sleep(0.3)

            try:
                sl_info = self.client.get_order_status(pos.sl_order_id)
            except Exception:
                sl_info = None
            sl_st = str((sl_info or {}).get("status") or "").upper()

            if sl_st == "COMPLETE":
                exit_px = float((sl_info or {}).get("avgprc") or pos.sl_trigger_price or ltp)
                sl_reason = self._resolve_sl_exit_reason_locked(pos)
                self._close_position_record_locked(
                    pos,
                    exit_px,
                    sl_reason,
                    signal_exit_ltp=float(pos.sl_trigger_price or ltp),
                )
                return True

            if sl_st in {"OPEN", "TRIGGER_PENDING", "PENDING"} or (not cancel_ok and sl_st not in {"CANCELED", "REJECTED"}):
                netqty_now = self._get_broker_netqty_locked(pos.contract.tradingsymbol)
                if netqty_now == 0:
                    self._close_position_record_locked(pos, float(ltp), "BROKER_ALREADY_FLAT", signal_exit_ltp=float(ltp))
                    return True
                sl_oid = str(pos.sl_order_id)
                self._mark_exit_pending_locked(
                    pos,
                    reason=reason,
                    code="LIVE_SL_CANCEL_FAILED",
                    title=f"LIVE EXIT BLOCKED — SL CANCEL FAILED ({pos.contract.tradingsymbol})",
                    detail=f"Resting SL {sl_oid} status={sl_st or 'UNKNOWN'} ({cancel_err or 'cancel failed'})",
                    action=(
                        f"AutoORB retrying every 5s. If urgent in Shoonya: 1) Cancel SL order {sl_oid} in Order Book FIRST, "
                        f"2) Exit {pos.contract.tradingsymbol} in Positions tab."
                    ),
                    order_id=sl_oid,
                )
                return False

            pos.sl_order_id = None

        # Step C: Place marketable SELL LMT order
        mkt_buf = max(5.0, min(50.0, round(float(ltp) * 0.05, 1)))
        aggr_limit = round(max(0.05, float(ltp) - mkt_buf), 1)
        prd_type = getattr(pos, "product_type", getattr(spec_for_exit, "product_type", "M"))
        place_err = ""
        try:
            resp = self.client.place_order(
                buy_or_sell="S",
                exchange=pos.contract.exchange,
                tradingsymbol=pos.contract.tradingsymbol,
                quantity=pos.remaining_qty,
                price_type="LMT",
                price=aggr_limit,
                product_type=prd_type,
                retention="DAY",
                discloseqty=0,
                remarks=self.settings.sebi_algo_id,
            )
        except Exception as exc:
            resp = None
            place_err = str(exc)

        if not isinstance(resp, dict) or resp.get("stat") != "Ok":
            netqty_now = self._get_broker_netqty_locked(pos.contract.tradingsymbol)
            if netqty_now == 0:
                self._close_position_record_locked(pos, float(ltp), "BROKER_ALREADY_FLAT", signal_exit_ltp=float(ltp))
                return True
            err_txt = str(resp) if resp is not None else place_err
            self._mark_exit_pending_locked(
                pos,
                reason=reason,
                code="LIVE_EXIT_PLACE_FAILED",
                title=f"LIVE EXIT FAILED ({pos.contract.tradingsymbol})",
                detail=f"PlaceOrder SELL failed: {err_txt}",
                action=(
                    f"Position STILL OPEN on Shoonya! AutoORB retrying every 5s. "
                    f"If urgent: check Order Book for any open SL and Exit {pos.contract.tradingsymbol} in Shoonya Positions."
                ),
            )
            return False

        # Step D: Verify SELL order fill status before closing internal record
        oid = str(resp.get("norenordno"))
        pos.exit_order_id = oid
        status_info: Optional[Dict[str, Any]] = None
        ost = ""
        for poll_idx in range(3):
            try:
                status_info = self.client.get_order_status(oid)
            except Exception:
                status_info = None
            ost = str((status_info or {}).get("status") or "").upper()
            if ost in {"COMPLETE", "REJECTED", "CANCELED"}:
                break
            if poll_idx < 2:
                time.sleep(0.35)

        if ost == "COMPLETE":
            exit_px = float((status_info or {}).get("avgprc") or ltp)
            self._close_position_record_locked(pos, exit_px, reason, signal_exit_ltp=float(ltp))
            return True

        if ost in {"REJECTED", "CANCELED"}:
            rej_msg = str((status_info or {}).get("rejreason") or ost)
            pos.exit_order_id = None
            netqty_now = self._get_broker_netqty_locked(pos.contract.tradingsymbol)
            if netqty_now == 0:
                self._close_position_record_locked(pos, float(ltp), "BROKER_ALREADY_FLAT", signal_exit_ltp=float(ltp))
                return True
            self._mark_exit_pending_locked(
                pos,
                reason=reason,
                code="LIVE_EXIT_REJECTED",
                title=f"LIVE EXIT REJECTED ({pos.contract.tradingsymbol})",
                detail=f"SELL order {oid} {ost}: {rej_msg}",
                action=(
                    f"AutoORB retrying every 5s. If Margin Shortfall / Urgent: cancel any resting SL in Shoonya Order Book first, "
                    f"then Exit {pos.contract.tradingsymbol} in Positions."
                ),
                order_id=oid,
            )
            return False

        # Order submitted (OPEN / PENDING / NO_STATUS): keep position in EXITING until confirmed COMPLETE
        self._mark_exit_pending_locked(
            pos,
            reason=reason,
            code="LIVE_EXIT_UNCONFIRMED",
            title=f"LIVE EXIT UNCONFIRMED ({pos.contract.tradingsymbol})",
            detail=f"SELL order {oid} status={ost or 'NO_STATUS'} (qty={pos.remaining_qty}, LMT=₹{aggr_limit:.1f})",
            action="AutoORB is monitoring & chasing this exit every 5s. Verify in Shoonya Order Book / Positions.",
            order_id=oid,
        )
        return False

    _exit_position_market = _exit_position_locked

    def check_pending_exits(self, now_monotonic: Optional[float] = None) -> bool:
        """Retry stalled live exits, initial SL placements, and failed BE SL modifies every scheduler tick."""
        now_m = now_monotonic if now_monotonic is not None else time.monotonic()
        changed = False
        with self._lock:
            for pos in list(self.positions.values()):
                if pos.state == PositionState.EXITING:
                    if (now_m - float(getattr(pos, "last_exit_attempt_monotonic", 0.0) or 0.0)) >= 5.0:
                        self._exit_position_locked(pos, pos.exit_pending_reason or "RETRY_EXIT")
                        changed = True
                    continue

                if self.settings.mode != "LIVE":
                    continue

                if (
                    getattr(pos, "needs_sl_retry", False)
                    and not pos.sl_order_id
                    and int(getattr(pos, "sl_retry_count", 0) or 0) < 6
                    and (now_m - float(getattr(pos, "last_sl_retry_monotonic", 0.0) or 0.0)) >= 5.0
                ):
                    self._place_initial_sl_locked(pos)
                    changed = True

                if (
                    getattr(pos, "be_sl_modify_retry_needed", False)
                    and pos.sl_order_id
                    and pos.state in {PositionState.OPEN_FULL_BREAKEVEN, PositionState.OPEN_FULL}
                    and (now_m - float(getattr(pos, "last_be_modify_retry_monotonic", 0.0) or 0.0)) >= 10.0
                ):
                    spec = INDEX_SPECS.get(pos.index_name)
                    if spec and pos.remaining_qty > 0 and pos.entry_avg_price > 0:
                        pos.last_be_modify_retry_monotonic = now_m
                        locked_tier = float(getattr(pos, "profit_lock_level_mtm", 0.0) or 0.0)
                        if locked_tier > 0.0:
                            eff_lock = locked_tier
                        else:
                            be_lock_base = float(getattr(self.settings, "nifty_04011_be_lock_mtm", 300.0) or 0.0)
                            unit_lot = max(1, int(getattr(pos.contract, "lot_size", 0) or spec.lot_size))
                            ref_lots = max(1, int(round(pos.initial_qty / unit_lot)))
                            eff_lock = be_lock_base * (ref_lots / 2.0)
                        be_trig_px = round(pos.entry_avg_price + (eff_lock / max(1, pos.remaining_qty)), 1)
                        be_lim_px = round(max(0.05, be_trig_px - spec.sl_buffer_pts), 1)
                        try:
                            resp = self.client.modify_order(
                                orderno=pos.sl_order_id,
                                exchange=pos.contract.exchange,
                                tradingsymbol=pos.contract.tradingsymbol,
                                newquantity=pos.remaining_qty,
                                newprice_type="SL-LMT",
                                newprice=be_lim_px,
                                newtrigger_price=be_trig_px,
                            )
                        except Exception:
                            resp = None
                        if isinstance(resp, dict) and resp.get("stat") == "Ok":
                            pos.sl_trigger_price = be_trig_px
                            pos.sl_limit_price = be_lim_px
                            pos.be_sl_modify_retry_needed = False
                            self._clear_execution_alert_locked(f"be_mod:{pos.trade_id}")
                            msg = (
                                f"✅ [{self.settings.mode}] {pos.contract.tradingsymbol}: "
                                f"Exchange BE SL Modify Succeeded -> Cost+Lock ₹{be_trig_px:.1f}"
                            )
                            logger.info(msg)
                            if self.notifier:
                                self.notifier.send_async(msg)
                            changed = True
        if changed:
            self._notify_state_changed()
        return changed

    def exit_position(self, index_name: str, reason: str = "MANUAL_EXIT") -> bool:
        """Exit active position(s) for a specific index or position key."""
        all_closed = True
        with self._lock:
            matching = [
                p for k, p in list(self.positions.items())
                if k == index_name or p.index_name == index_name
            ]
            if not matching:
                return False
            for pos in matching:
                if not self._exit_position_locked(pos, reason):
                    all_closed = False
            logger.info(
                "Manual exit processed %d position(s) for %s (%s, all_closed=%s)",
                len(matching),
                index_name,
                reason,
                all_closed,
            )
        self._notify_state_changed()
        return all_closed

    def check_spot_atr_stop_exit(
        self,
        index_name: str,
        spot_low: float,
        spot_high: float,
    ) -> bool:
        """Exit active Hybrid position if closed 5m spot bar breaches its HTF ATR stop level."""
        exited_any = False
        with self._lock:
            matching = [
                p for k, p in list(self.positions.items())
                if (k == index_name or p.index_name == index_name)
                and p.state in {
                    PositionState.OPEN_FULL,
                    PositionState.OPEN_FULL_BREAKEVEN,
                    PositionState.OPEN_PARTIAL_TRAILING,
                }
                and getattr(p, "spot_sl_price", None) is not None
            ]
            if not matching:
                return False
            for pos in matching:
                sl_lv = float(pos.spot_sl_price)
                hit = (
                    (pos.signal_type == "CE" and spot_low <= sl_lv)
                    or (pos.signal_type == "PE" and spot_high >= sl_lv)
                )
                if hit:
                    logger.info(
                        "Spot ATR stop triggered for %s (%s): low=%.2f high=%.2f vs spot_sl=%.2f",
                        pos.contract.tradingsymbol,
                        pos.signal_type,
                        spot_low,
                        spot_high,
                        sl_lv,
                    )
                    self._exit_position_locked(pos, "SPOT_ATR_SL")
                    exited_any = True
        if exited_any:
            self._notify_state_changed()
        return exited_any

    def check_supertrend_trailing_exit(
        self,
        index_name: str,
        spot_close: float,
        supertrend_line: Optional[float],
        supertrend_dir: int,
        is_closed_candle: bool = True,
    ) -> bool:
        """Exit open CE if 5m spot candle closes below Supertrend line, or PE if it closes above."""
        if supertrend_line is None or supertrend_dir == 0:
            return False
        global_st = bool(getattr(self.settings, "use_supertrend_filter", False))
        exited_any = False
        with self._lock:
            matching = [
                p for k, p in list(self.positions.items())
                if (k == index_name or p.index_name == index_name)
                and (global_st or getattr(p, "pure_supertrend_trail", False))
                and p.state in {
                    PositionState.OPEN_FULL,
                    PositionState.OPEN_FULL_BREAKEVEN,
                    PositionState.OPEN_PARTIAL_TRAILING,
                }
            ]
            if not matching:
                return False
            for pos in matching:
                is_04011 = (getattr(pos, "strategy_mode", "ORB_5GATE") == "NIFTY_04011_ST")
                if is_04011:
                    if not is_closed_candle:
                        continue
                    desired_dir = 1 if pos.signal_type == "CE" else -1
                    if supertrend_dir == desired_dir:
                        pos.st_aligned = True
                    if not getattr(pos, "st_aligned", True):
                        continue
                should_exit = (
                    (pos.signal_type == "CE" and (spot_close < supertrend_line or supertrend_dir == -1))
                    or (pos.signal_type == "PE" and (spot_close > supertrend_line or supertrend_dir == 1))
                )
                if should_exit:
                    logger.info(
                        "Supertrend trailing exit triggered for %s (%s): spot=%.2f vs ST=%.2f (dir=%d)",
                        pos.contract.tradingsymbol,
                        pos.signal_type,
                        spot_close,
                        supertrend_line,
                        supertrend_dir,
                    )
                    self._exit_position_locked(pos, "SUPERTREND_AUTO" if is_04011 else "SUPERTREND_TRAIL")
                    exited_any = True
        if exited_any:
            self._notify_state_changed()
        return exited_any

    def modify_position_sl(self, index_name: str, new_sl_price: float) -> Tuple[bool, str]:
        """Manually adjust the active SL-LMT trigger price for an open position."""
        idx = index_name.strip().upper()
        if new_sl_price <= 0:
            return False, "SL trigger price must be greater than zero."

        with self._lock:
            pos = self.positions.get(idx)
            if pos is None:
                return False, f"No active position found for '{idx}'."

            spec = INDEX_SPECS[pos.index_name]
            new_trig = round(float(new_sl_price), 1)
            new_lim = round(max(0.05, new_trig - spec.sl_buffer_pts), 1)

            if pos.sl_order_id:
                resp = self.client.modify_order(
                    orderno=pos.sl_order_id,
                    exchange=pos.contract.exchange,
                    tradingsymbol=pos.contract.tradingsymbol,
                    newquantity=pos.remaining_qty,
                    newprice_type="SL-LMT",
                    newprice=new_lim,
                    newtrigger_price=new_trig,
                )
                if (
                    self.settings.mode == "LIVE"
                    and (not isinstance(resp, dict) or resp.get("stat") != "Ok")
                ):
                    return False, f"Broker SL modify failed: {resp}"

            pos.sl_trigger_price = new_trig
            pos.sl_limit_price = new_lim
            msg = f"Updated SL for {pos.contract.tradingsymbol} to ₹{new_trig:.2f}"
            logger.info(msg)
        self._notify_state_changed()
        return True, msg

    def emergency_kill_switch(self, reason: str = "MANUAL_UI_KILL_SWITCH") -> None:
        """Immediately cancel pending orders, exit all positions, and halt trading."""
        with self._lock:
            self._liquidate_all_locked(exit_reason=reason)
            self.halted = True
            self.halt_reason = reason
            logger.critical("MANUAL KILL SWITCH EXECUTED: %s", reason)
            if self.notifier:
                self.notifier.send_async(f"🛑 EMERGENCY KILL SWITCH: {reason}")
        self._notify_state_changed()

    def auto_square_off_all(self, reason: str = "EOD_1515_SQUAREOFF") -> None:
        """Mandatory square-off of open positions and pending orders at 15:15 IST."""
        with self._lock:
            for index_name, pos in list(self.positions.items()):
                self._exit_position_locked(pos, reason)

            self.halted = True
            self.halt_reason = PositionState.COMPLETED_FOR_DAY.value
            logger.info("Auto square-off completed (%s)", reason)
        self._notify_state_changed()

    def _liquidate_all_locked(self, exit_reason: str) -> None:
        for index_name, pos in list(self.positions.items()):
            self._exit_position_locked(pos, exit_reason)

    def reconcile_positions(self, check_broker_orphans: bool = False) -> List[str]:
        """Two-way reconcile of internal positions against broker PositionBook (handles manual exits & orphans)."""
        discrepancies: List[str] = []
        changed = False
        with self._lock:
            has_live_history = any(
                str(t.mode or "").upper() == "LIVE" for t in self.completed_trades
            )
            should_check = bool(self.positions) or bool(self._execution_alerts) or (
                self.settings.mode == "LIVE" and (check_broker_orphans or has_live_history)
            )
            if not should_check:
                return discrepancies
        if self.settings.mode == "LIVE" and not (
            getattr(self.client.api, "access_token", "")
            or getattr(self.client.api, "susertoken", "")
        ):
            return discrepancies
        try:
            broker_positions = self.client.get_positions()
        except Exception as exc:
            logger.warning("Position reconciliation API call failed: %s", exc)
            return discrepancies

        broker_qty_map: Dict[str, int] = {}
        broker_row_map: Dict[str, Dict[str, Any]] = {}
        for row in broker_positions or []:
            if not isinstance(row, dict):
                continue
            tsym = str(row.get("tsym") or "").strip()
            if not tsym:
                continue
            try:
                broker_qty_map[tsym] = int(float(row.get("netqty") or 0))
                broker_row_map[tsym] = row
            except ValueError:
                continue

        now_ist = datetime.now(IST)
        with self._lock:
            for pos in list(self.positions.values()):
                if pos.state == PositionState.ENTERING:
                    continue
                tsym = pos.contract.tradingsymbol
                actual = broker_qty_map.get(tsym, 0)
                if actual == pos.remaining_qty:
                    pos.missing_broker_reconcile_hits = 0
                    self._clear_execution_alert_locked(f"mismatch:{tsym}")
                    continue

                if actual == 0 and self.settings.mode == "LIVE":
                    if pos.entry_time:
                        entry_dt = pos.entry_time if pos.entry_time.tzinfo else IST.localize(pos.entry_time)
                        if (now_ist - entry_dt).total_seconds() < 15.0:
                            continue

                    # Check if SL or pending EXIT order actually filled first
                    if pos.sl_order_id:
                        try:
                            sl_info = self.client.get_order_status(pos.sl_order_id)
                        except Exception:
                            sl_info = None
                        if sl_info and str(sl_info.get("status") or "").upper() == "COMPLETE":
                            exit_px = float(sl_info.get("avgprc") or pos.sl_trigger_price or pos.last_ltp or pos.entry_avg_price)
                            self._close_position_record_locked(
                                pos,
                                exit_px,
                                self._resolve_sl_exit_reason_locked(pos),
                                signal_exit_ltp=float(pos.sl_trigger_price or pos.last_ltp or exit_px),
                            )
                            changed = True
                            continue

                    if pos.exit_order_id:
                        try:
                            ex_info = self.client.get_order_status(pos.exit_order_id)
                        except Exception:
                            ex_info = None
                        if ex_info and str(ex_info.get("status") or "").upper() == "COMPLETE":
                            exit_px = float(ex_info.get("avgprc") or pos.last_ltp or pos.entry_avg_price)
                            self._close_position_record_locked(
                                pos,
                                exit_px,
                                pos.exit_pending_reason or "LIVE_EXIT_COMPLETE",
                                signal_exit_ltp=float(pos.last_ltp or exit_px),
                            )
                            changed = True
                            continue

                    pos.missing_broker_reconcile_hits = int(getattr(pos, "missing_broker_reconcile_hits", 0) or 0) + 1
                    if pos.missing_broker_reconcile_hits >= 2 or pos.state == PositionState.EXITING:
                        if pos.sl_order_id:
                            try:
                                self.client.cancel_order(pos.sl_order_id)
                            except Exception as exc:
                                logger.warning("Best-effort cancel of dangling SL %s failed: %s", pos.sl_order_id, exc)
                        b_row = broker_row_map.get(tsym) or {}
                        try:
                            row_sell_px = float(b_row.get("daysellavgprc") or b_row.get("sellavgprc") or 0.0)
                        except (TypeError, ValueError):
                            row_sell_px = 0.0
                        exit_px = row_sell_px if row_sell_px > 0 else float(pos.last_ltp or pos.entry_avg_price)
                        close_rsn = pos.exit_pending_reason or "MANUAL_BROKER_EXIT"
                        self._close_position_record_locked(pos, exit_px, close_rsn, signal_exit_ltp=float(pos.last_ltp or exit_px))
                        changed = True
                        continue

                msg = (
                    f"Reconcile mismatch for {tsym}: "
                    f"internal={pos.remaining_qty}, broker={actual}"
                )
                logger.warning(msg)
                discrepancies.append(msg)
                if self.settings.mode == "LIVE":
                    self._set_execution_alert_locked(
                        key=f"mismatch:{tsym}",
                        code="POSITION_QTY_MISMATCH",
                        severity="WARNING",
                        title=f"QTY MISMATCH ({tsym})",
                        detail=msg,
                        action="Verify open qty and orders in Shoonya Positions & Order Book.",
                        tradingsymbol=tsym,
                    )
                    self._send_throttled_alert_locked(
                        f"mismatch:{tsym}",
                        f"⚠️ <b>[LIVE] {msg}</b>",
                        min_interval_sec=60.0,
                    )

            # Check 2: Orphan live broker positions (Shoonya netqty != 0, AutoORB tracks 0)
            if self.settings.mode == "LIVE":
                active_tsyms = {p.contract.tradingsymbol for p in self.positions.values()}
                known_live_syms = {
                    t.tradingsymbol for t in self.completed_trades if str(t.mode or "").upper() == "LIVE"
                }
                for tsym, netqty in broker_qty_map.items():
                    if netqty != 0 and tsym not in active_tsyms:
                        b_row = broker_row_map.get(tsym) or {}
                        exch = str(b_row.get("exch") or "").upper()
                        if tsym in known_live_syms or exch in {"NFO", "BFO"}:
                            urmtom = str(b_row.get("urmtom") or "0")
                            omsg = (
                                f"ORPHAN BROKER POSITION: Shoonya holds {netqty} qty of {tsym} "
                                f"(URMTOM ₹{urmtom}) while AutoORB tracks 0 qty!"
                            )
                            logger.critical("🚨 [LIVE] %s", omsg)
                            discrepancies.append(omsg)
                            self._set_execution_alert_locked(
                                key=f"orphan:{tsym}",
                                code="ORPHAN_BROKER_POSITION",
                                severity="CRITICAL",
                                title=f"ORPHAN BROKER POSITION ({tsym})",
                                detail=omsg,
                                action=(
                                    f"Open Shoonya Mobile/Web → Cancel any open SL for {tsym} in Order Book FIRST → "
                                    f"Exit {tsym} ({netqty} qty) in Positions tab immediately!"
                                ),
                                tradingsymbol=tsym,
                            )
                            self._send_throttled_alert_locked(
                                f"orphan:{tsym}",
                                (
                                    f"🚨 <b>[LIVE] ORPHAN BROKER POSITION DETECTED</b>\n"
                                    f"Symbol: <code>{tsym}</code> | Shoonya NetQty: <b>{netqty}</b> | URMTOM: ₹{urmtom}\n"
                                    f"AutoORB has <b>0</b> tracked position for this symbol!\n"
                                    f"<b>Action:</b> In Shoonya Order Book cancel any open SL first, then Exit in Positions."
                                ),
                                min_interval_sec=60.0,
                            )

                # Clear stale orphan alerts once broker netqty reaches 0 or position is re-tracked
                for akey in list(self._execution_alerts.keys()):
                    if akey.startswith("orphan:"):
                        o_sym = akey.split(":", 1)[1]
                        if broker_qty_map.get(o_sym, 0) == 0 or o_sym in active_tsyms:
                            self._execution_alerts.pop(akey, None)

        if changed:
            self._notify_state_changed()
        return discrepancies

    def export_daily_trades_csv(self, output_dir: Optional[str | Path] = None) -> Path:
        """Export daily completed trades to data/trades_YYYY-MM-DD.csv."""
        target_dir = Path(output_dir or self.settings.data_dir)
        target_dir.mkdir(parents=True, exist_ok=True)
        today_str = datetime.now(IST).strftime("%Y-%m-%d")
        csv_path = target_dir / f"trades_{today_str}.csv"

        with self._lock:
            records = list(self.completed_trades)

        fieldnames = [
            "trade_id",
            "date",
            "index_name",
            "tradingsymbol",
            "signal_type",
            "quantity",
            "entry_time",
            "entry_price",
            "exit_time",
            "exit_price",
            "gross_pnl",
            "charges_est",
            "net_pnl",
            "exit_reason",
            "mode",
            "signal_entry_ltp",
            "signal_exit_ltp",
            "entry_slippage_pts",
            "exit_slippage_pts",
            "total_slippage_pts",
            "total_slippage_rs",
        ]
        with csv_path.open("w", newline="", encoding="utf-8") as fh:
            writer = csv.DictWriter(fh, fieldnames=fieldnames, extrasaction="ignore")
            writer.writeheader()
            for r in records:
                writer.writerow(r.__dict__)

        logger.info("Exported %d trades to %s", len(records), csv_path)
        return csv_path

    def _load_slippage_ledger_from_disk(self) -> None:
        """Load persisted 4-week non-backtest slippage ledger if present."""
        path = getattr(self, "_slippage_ledger_path", None)
        if not path or not path.exists():
            return
        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(raw, list):
                with self._lock:
                    self.slippage_ledger = [dict(r) for r in raw if isinstance(r, dict)][-500:]
        except Exception as exc:
            logger.warning("Failed to load live slippage ledger from %s: %s", path, exc)

    def _save_slippage_ledger_locked(self) -> None:
        """Persist rolling 4-week slippage ledger to data_dir JSON."""
        path = getattr(self, "_slippage_ledger_path", None)
        if not path:
            return
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(self.slippage_ledger[-500:], indent=2), encoding="utf-8")
        except Exception as exc:
            logger.warning("Failed to save live slippage ledger to %s: %s", path, exc)

    def _append_slippage_ledger_locked(self, record: TradeRecord) -> None:
        """Record a non-backtest closed trade into the persistent slippage audit ledger."""
        if str(record.mode or "").upper() == "BACKTEST":
            return
        row = dict(record.__dict__)
        tid = str(row.get("trade_id") or "")
        if tid:
            self.slippage_ledger = [r for r in self.slippage_ledger if str(r.get("trade_id") or "") != tid]
        self.slippage_ledger.append(row)
        if len(self.slippage_ledger) > 500:
            self.slippage_ledger = self.slippage_ledger[-500:]
        self._save_slippage_ledger_locked()

    def merge_slippage_ledger(self, rows: Any) -> int:
        """Merge externally restored ledger rows (e.g., from Neon state store), deduplicated by trade_id."""
        if not isinstance(rows, list):
            return 0
        added = 0
        with self._lock:
            by_id: Dict[str, Dict[str, Any]] = {}
            no_id: List[Dict[str, Any]] = []
            for item in self.slippage_ledger:
                if not isinstance(item, dict):
                    continue
                tid = str(item.get("trade_id") or "")
                if tid:
                    by_id[tid] = dict(item)
                else:
                    no_id.append(dict(item))
            for item in rows:
                if not isinstance(item, dict):
                    continue
                if str(item.get("mode") or "").upper() == "BACKTEST":
                    continue
                tid = str(item.get("trade_id") or "")
                if tid:
                    if tid not in by_id:
                        added += 1
                    by_id[tid] = dict(item)
                else:
                    no_id.append(dict(item))
                    added += 1
            merged = list(by_id.values()) + no_id
            merged.sort(key=lambda r: (str(r.get("date") or ""), str(r.get("entry_time") or "")))
            self.slippage_ledger = merged[-500:]
            self._save_slippage_ledger_locked()
        return added

    def _filter_slippage_ledger(
        self, days: int = 28, mode_filter: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        win_days = max(1, int(days or 28))
        cutoff = (datetime.now(IST) - timedelta(days=win_days - 1)).strftime("%Y-%m-%d")
        mode_norm = str(mode_filter or "").strip().upper()
        with self._lock:
            snapshot = [dict(r) for r in self.slippage_ledger]
        filtered: List[Dict[str, Any]] = []
        for row in snapshot:
            tr_mode = str(row.get("mode") or "").strip().upper()
            if tr_mode == "BACKTEST":
                continue
            if mode_norm and mode_norm != "ALL" and tr_mode != mode_norm:
                continue
            tr_date = str(row.get("date") or "")[:10]
            if tr_date and tr_date < cutoff:
                continue
            filtered.append(row)
        filtered.sort(key=lambda r: (str(r.get("date") or ""), str(r.get("exit_time") or r.get("entry_time") or "")))
        return filtered

    def get_slippage_audit_summary(
        self, days: int = 28, mode_filter: Optional[str] = None
    ) -> Dict[str, Any]:
        """Compute rolling 4-week live/paper slippage audit metrics vs stress-test benchmarks."""
        rows = self._filter_slippage_ledger(days=days, mode_filter=mode_filter)
        total_trades = len(rows)
        unique_dates = {str(r.get("date") or "")[:10] for r in rows if str(r.get("date") or "").strip()}
        live_trades = sum(1 for r in rows if str(r.get("mode") or "").upper() == "LIVE")
        paper_trades = sum(1 for r in rows if str(r.get("mode") or "").upper() == "PAPER")

        def _f(row: Dict[str, Any], key: str) -> float:
            try:
                return float(row.get(key) or 0.0)
            except (TypeError, ValueError):
                return 0.0

        if total_trades > 0:
            avg_in = round(sum(_f(r, "entry_slippage_pts") for r in rows) / total_trades, 2)
            avg_out = round(sum(_f(r, "exit_slippage_pts") for r in rows) / total_trades, 2)
            avg_rt = round(sum(_f(r, "total_slippage_pts") for r in rows) / total_trades, 2)
            worst_rt = round(max(_f(r, "total_slippage_pts") for r in rows), 2)
            total_slip_rs = round(sum(_f(r, "total_slippage_rs") for r in rows), 2)
            total_net = round(sum(_f(r, "net_pnl") for r in rows), 2)
        else:
            avg_in = avg_out = avg_rt = worst_rt = total_slip_rs = total_net = 0.0

        by_index: Dict[str, Dict[str, Any]] = {}
        statuses_with_data: List[str] = []
        for idx_name, bench in SLIPPAGE_BENCHMARKS.items():
            idx_rows = [r for r in rows if str(r.get("index_name") or "").upper() == idx_name]
            cnt = len(idx_rows)
            norm_lim = float(bench["normal_pts"])
            vol_lim = float(bench["volatile_pts"])
            if cnt > 0:
                idx_in = round(sum(_f(r, "entry_slippage_pts") for r in idx_rows) / cnt, 2)
                idx_out = round(sum(_f(r, "exit_slippage_pts") for r in idx_rows) / cnt, 2)
                idx_rt = round(sum(_f(r, "total_slippage_pts") for r in idx_rows) / cnt, 2)
                idx_worst = round(max(_f(r, "total_slippage_pts") for r in idx_rows), 2)
                idx_rs = round(sum(_f(r, "total_slippage_rs") for r in idx_rows), 2)
                idx_net = round(sum(_f(r, "net_pnl") for r in idx_rows), 2)
                if idx_rt <= norm_lim:
                    status = "GREEN"
                elif idx_rt <= vol_lim:
                    status = "AMBER"
                else:
                    status = "RED"
                statuses_with_data.append(status)
            else:
                idx_in = idx_out = idx_rt = idx_worst = idx_rs = idx_net = 0.0
                status = "NO_DATA"
            by_index[idx_name] = {
                "trades": cnt,
                "avg_entry_pts": idx_in,
                "avg_exit_pts": idx_out,
                "avg_rt_pts": idx_rt,
                "worst_rt_pts": idx_worst,
                "total_slippage_rs": idx_rs,
                "total_net_pnl": idx_net,
                "normal_limit_pts": norm_lim,
                "volatile_limit_pts": vol_lim,
                "status": status,
            }

        if total_trades == 0:
            verdict = "NO_DATA"
        elif "RED" in statuses_with_data:
            verdict = "RED"
        elif "AMBER" in statuses_with_data:
            verdict = "AMBER"
        else:
            verdict = "GREEN"

        return {
            "window_days": max(1, int(days or 28)),
            "target_days": 28,
            "mode_filter": str(mode_filter or "ALL").upper(),
            "days_logged": len(unique_dates),
            "total_trades": total_trades,
            "live_trades": live_trades,
            "paper_trades": paper_trades,
            "avg_entry_slippage_pts": avg_in,
            "avg_exit_slippage_pts": avg_out,
            "avg_rt_slippage_pts": avg_rt,
            "worst_rt_slippage_pts": worst_rt,
            "total_slippage_rs": total_slip_rs,
            "total_net_pnl": total_net,
            "verdict": verdict,
            "benchmarks": SLIPPAGE_BENCHMARKS,
            "by_index": by_index,
            "recent_trades": list(reversed(rows[-25:])),
        }

    def export_slippage_ledger_csv(
        self, days: int = 28, mode_filter: Optional[str] = None
    ) -> str:
        """Render the rolling 4-week Signal-LTP vs Actual-Fill slippage ledger as CSV."""
        import io

        rows = self._filter_slippage_ledger(days=days, mode_filter=mode_filter)
        output = io.StringIO()
        fieldnames = [
            "trade_id",
            "date",
            "mode",
            "index_name",
            "tradingsymbol",
            "signal_type",
            "quantity",
            "entry_time",
            "signal_entry_ltp",
            "entry_price",
            "entry_slippage_pts",
            "exit_time",
            "signal_exit_ltp",
            "exit_price",
            "exit_slippage_pts",
            "total_slippage_pts",
            "total_slippage_rs",
            "gross_pnl",
            "charges_est",
            "net_pnl",
            "exit_reason",
        ]
        writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for r in rows:
            writer.writerow(r)
        return output.getvalue()

    def reset_trades_counter(self) -> None:
        """Reset daily trades count and clear halt flag for live trigger testing."""
        with self._lock:
            self.trades_taken_today = 0
            self.trades_taken_by_index.clear()
            self.sl_hit_today_by_index.clear()
            self.combined_profit_lock_triggered = False
            self.halted = False
            self.halt_reason = None
            self._execution_alerts.clear()
            self._alert_last_sent_monotonic.clear()
            logger.info("Risk manager trades counter reset to 0; halt cleared.")
        self._notify_state_changed()

    def reset_daily(self) -> None:
        with self._lock:
            self.positions.clear()
            self.completed_trades.clear()
            self.trades_taken_today = 0
            self.trades_taken_by_index.clear()
            self.sl_hit_today_by_index.clear()
            self.realized_pnl_today = 0.0
            self.realized_pnl_by_index.clear()
            self.combined_peak_mtm_today = 0.0
            self.combined_profit_lock_trigger = 0.0
            self.combined_profit_lock_floor = None
            self.combined_profit_lock_triggered = False
            self.halted = False
            self.halt_reason = None
            self._execution_alerts.clear()
            self._alert_last_sent_monotonic.clear()

    def export_session_state(self) -> Dict[str, Any]:
        """Serialize open positions, today's completed trades, and weekly losses."""
        with self._lock:
            positions_out: Dict[str, Dict[str, Any]] = {}
            for pos_key, pos in self.positions.items():
                c = pos.contract
                positions_out[str(pos_key)] = {
                    "trade_id": pos.trade_id,
                    "index_name": pos.index_name,
                    "position_key": pos.position_key or str(pos_key),
                    "signal_type": pos.signal_type,
                    "state": pos.state.value,
                    "initial_qty": int(pos.initial_qty),
                    "remaining_qty": int(pos.remaining_qty),
                    "entry_order_id": pos.entry_order_id,
                    "entry_limit_price": float(pos.entry_limit_price),
                    "entry_modified_once": bool(pos.entry_modified_once),
                    "entry_avg_price": float(pos.entry_avg_price),
                    "entry_time": pos.entry_time.isoformat() if pos.entry_time else None,
                    "sl_order_id": pos.sl_order_id,
                    "sl_trigger_price": float(pos.sl_trigger_price),
                    "sl_limit_price": float(pos.sl_limit_price),
                    "target1_order_id": pos.target1_order_id,
                    "last_ltp": float(pos.last_ltp),
                    "highest_ltp": float(pos.highest_ltp),
                    "realized_pnl": float(pos.realized_pnl),
                    "unrealized_pnl": float(pos.unrealized_pnl),
                    "trail_steps_applied": int(pos.trail_steps_applied),
                    "product_type": str(pos.product_type),
                    "strategy_mode": str(pos.strategy_mode),
                    "spot_sl_price": pos.spot_sl_price,
                    "opt_sl_cap_pts": pos.opt_sl_cap_pts,
                    "pure_supertrend_trail": bool(pos.pure_supertrend_trail),
                    "st_aligned": bool(getattr(pos, "st_aligned", True)),
                    "highest_mtm": float(getattr(pos, "highest_mtm", 0.0) or 0.0),
                    "be_profit_locked": bool(getattr(pos, "be_profit_locked", False)),
                    "profit_lock_level_mtm": float(getattr(pos, "profit_lock_level_mtm", 0.0) or 0.0),
                    "profit_lock_tier_trigger": float(getattr(pos, "profit_lock_tier_trigger", 0.0) or 0.0),
                    "signal_entry_ltp": float(getattr(pos, "signal_entry_ltp", 0.0) or 0.0),
                    "exit_order_id": pos.exit_order_id,
                    "exit_pending_reason": pos.exit_pending_reason,
                    "exit_retry_count": int(getattr(pos, "exit_retry_count", 0) or 0),
                    "last_exit_error": str(getattr(pos, "last_exit_error", "") or ""),
                    "needs_sl_retry": bool(getattr(pos, "needs_sl_retry", False)),
                    "be_sl_modify_retry_needed": bool(getattr(pos, "be_sl_modify_retry_needed", False)),
                    "contract": {
                        "index_name": c.index_name,
                        "tradingsymbol": c.tradingsymbol,
                        "token": str(c.token),
                        "exchange": str(c.exchange),
                        "lot_size": int(c.lot_size),
                        "strike": int(c.strike),
                        "option_type": str(c.option_type),
                        "expiry": c.expiry.isoformat() if hasattr(c.expiry, "isoformat") else str(c.expiry),
                    },
                }

            trades_out = [
                dict(t.__dict__)
                for t in self.completed_trades
                if str(t.mode or "").upper() != "BACKTEST"
            ]
            weekly_out = {
                f"{int(yr)}-{int(wk)}": int(cnt)
                for (yr, wk), cnt in self.weekly_losses.items()
            }
            return {
                "positions": positions_out,
                "completed_trades": trades_out,
                "weekly_losses": weekly_out,
                "slippage_ledger": list(self.slippage_ledger[-500:]),
                "combined_profit_lock": {
                    "peak_mtm": float(self.combined_peak_mtm_today or 0.0),
                    "trigger": float(self.combined_profit_lock_trigger or 0.0),
                    "floor": self.combined_profit_lock_floor,
                    "triggered": bool(self.combined_profit_lock_triggered),
                },
            }

    def restore_session_state(
        self,
        data: Dict[str, Any],
        session_date: Optional[str] = None,
    ) -> int:
        """Restore active positions, completed trades, and weekly losses after restart."""
        if not isinstance(data, dict):
            return 0

        self.merge_slippage_ledger(data.get("slippage_ledger"))

        restored_positions = 0
        subscribe_keys: List[str] = []
        ltp_seeds: List[Tuple[str, float]] = []
        symbol_regs: List[Tuple[str, str, str]] = []
        paper_sl_specs: List[Tuple[str, str, str, int, float, float]] = []

        with self._lock:
            if not session_date or session_date == datetime.now(IST).strftime("%Y-%m-%d"):
                comb = data.get("combined_profit_lock")
                if isinstance(comb, dict):
                    try:
                        self.combined_peak_mtm_today = float(comb.get("peak_mtm") or 0.0)
                        self.combined_profit_lock_trigger = float(comb.get("trigger") or 0.0)
                        raw_fl = comb.get("floor")
                        self.combined_profit_lock_floor = float(raw_fl) if raw_fl is not None else None
                        self.combined_profit_lock_triggered = bool(comb.get("triggered", False))
                    except (TypeError, ValueError):
                        pass

            wl = data.get("weekly_losses")
            if isinstance(wl, dict):
                for wk_key, cnt in wl.items():
                    try:
                        yr_s, wk_s = str(wk_key).split("-", 1)
                        self.weekly_losses[(int(yr_s), int(wk_s))] = int(cnt)
                    except Exception:
                        continue

            raw_trades = data.get("completed_trades")
            if isinstance(raw_trades, list):
                existing_ids = {t.trade_id for t in self.completed_trades}
                for row in raw_trades:
                    if not isinstance(row, dict):
                        continue
                    tr_date = str(row.get("date") or "")
                    if session_date and tr_date and tr_date != session_date:
                        continue
                    tid = str(row.get("trade_id") or "")
                    if not tid or tid in existing_ids:
                        continue
                    try:
                        rec = TradeRecord(
                            trade_id=tid,
                            date=tr_date or (session_date or datetime.now(IST).strftime("%Y-%m-%d")),
                            index_name=str(row.get("index_name") or ""),
                            tradingsymbol=str(row.get("tradingsymbol") or ""),
                            signal_type=str(row.get("signal_type") or ""),
                            quantity=int(row.get("quantity") or 0),
                            entry_time=str(row.get("entry_time") or ""),
                            entry_price=float(row.get("entry_price") or 0.0),
                            exit_time=str(row.get("exit_time") or ""),
                            exit_price=float(row.get("exit_price") or 0.0),
                            gross_pnl=float(row.get("gross_pnl") or 0.0),
                            charges_est=float(row.get("charges_est") or 0.0),
                            net_pnl=float(row.get("net_pnl") or 0.0),
                            exit_reason=str(row.get("exit_reason") or ""),
                            mode=str(row.get("mode") or self.settings.mode),
                            signal_entry_ltp=float(row.get("signal_entry_ltp") or 0.0),
                            signal_exit_ltp=float(row.get("signal_exit_ltp") or 0.0),
                            entry_slippage_pts=float(row.get("entry_slippage_pts") or 0.0),
                            exit_slippage_pts=float(row.get("exit_slippage_pts") or 0.0),
                            total_slippage_pts=float(row.get("total_slippage_pts") or 0.0),
                            total_slippage_rs=float(row.get("total_slippage_rs") or 0.0),
                        )
                        self.completed_trades.append(rec)
                        existing_ids.add(tid)
                    except Exception as exc:
                        logger.warning("Skipping malformed restored trade %s: %s", tid, exc)

            raw_positions = data.get("positions")
            if isinstance(raw_positions, dict):
                for pos_key, p in raw_positions.items():
                    if not isinstance(p, dict):
                        continue
                    c_raw = p.get("contract")
                    if not isinstance(c_raw, dict):
                        continue
                    try:
                        exp_str = str(c_raw.get("expiry") or "")
                        exp_dt = date.fromisoformat(exp_str) if exp_str else datetime.now(IST).date()
                        contract = InstrumentContract(
                            index_name=str(c_raw.get("index_name") or p.get("index_name") or ""),
                            tradingsymbol=str(c_raw.get("tradingsymbol") or ""),
                            token=str(c_raw.get("token") or ""),
                            exchange=str(c_raw.get("exchange") or "NFO"),
                            lot_size=int(c_raw.get("lot_size") or 1),
                            strike=int(c_raw.get("strike") or 0),
                            option_type=str(c_raw.get("option_type") or p.get("signal_type") or "CE"),
                            expiry=exp_dt,
                        )
                        state_raw = str(p.get("state") or PositionState.OPEN_FULL.value)
                        pos_state = PositionState(state_raw)
                        entry_dt_raw = p.get("entry_time")
                        entry_dt = datetime.fromisoformat(str(entry_dt_raw)) if entry_dt_raw else None
                        key_name = str(p.get("position_key") or pos_key)
                        pos = ActivePosition(
                            trade_id=str(p.get("trade_id") or f"TRD-{uuid.uuid4().hex[:8].upper()}"),
                            index_name=str(p.get("index_name") or contract.index_name),
                            contract=contract,
                            signal_type=str(p.get("signal_type") or contract.option_type),
                            state=pos_state,
                            initial_qty=int(p.get("initial_qty") or contract.lot_size),
                            remaining_qty=int(p.get("remaining_qty") or contract.lot_size),
                            entry_order_id=str(p.get("entry_order_id") or ""),
                            entry_limit_price=float(p.get("entry_limit_price") or 0.0),
                            entry_submitted_monotonic=time.monotonic(),
                            entry_modified_once=bool(p.get("entry_modified_once", False)),
                            entry_avg_price=float(p.get("entry_avg_price") or 0.0),
                            entry_time=entry_dt,
                            sl_order_id=str(p.get("sl_order_id")) if p.get("sl_order_id") else None,
                            sl_trigger_price=float(p.get("sl_trigger_price") or 0.0),
                            sl_limit_price=float(p.get("sl_limit_price") or 0.0),
                            target1_order_id=str(p.get("target1_order_id")) if p.get("target1_order_id") else None,
                            last_ltp=float(p.get("last_ltp") or 0.0),
                            highest_ltp=float(p.get("highest_ltp") or 0.0),
                            realized_pnl=float(p.get("realized_pnl") or 0.0),
                            unrealized_pnl=float(p.get("unrealized_pnl") or 0.0),
                            trail_steps_applied=int(p.get("trail_steps_applied") or 0),
                            product_type=str(p.get("product_type") or "M"),
                            position_key=key_name,
                            strategy_mode=str(p.get("strategy_mode") or "ORB_5GATE"),
                            spot_sl_price=float(p["spot_sl_price"]) if p.get("spot_sl_price") is not None else None,
                            opt_sl_cap_pts=float(p["opt_sl_cap_pts"]) if p.get("opt_sl_cap_pts") is not None else None,
                            pure_supertrend_trail=bool(p.get("pure_supertrend_trail", False)),
                            st_aligned=bool(p.get("st_aligned", True)),
                            highest_mtm=float(p.get("highest_mtm") or 0.0),
                            be_profit_locked=bool(p.get("be_profit_locked", False)),
                            profit_lock_level_mtm=float(p.get("profit_lock_level_mtm", 0.0) or 0.0),
                            profit_lock_tier_trigger=float(p.get("profit_lock_tier_trigger", 0.0) or 0.0),
                            signal_entry_ltp=float(p.get("signal_entry_ltp") or p.get("entry_avg_price") or 0.0),
                            exit_order_id=str(p.get("exit_order_id")) if p.get("exit_order_id") else None,
                            exit_pending_reason=str(p.get("exit_pending_reason")) if p.get("exit_pending_reason") else None,
                            exit_retry_count=int(p.get("exit_retry_count") or 0),
                            last_exit_error=str(p.get("last_exit_error") or ""),
                            needs_sl_retry=bool(p.get("needs_sl_retry", False)),
                            be_sl_modify_retry_needed=bool(p.get("be_sl_modify_retry_needed", False)),
                        )
                        self.positions[key_name] = pos
                        restored_positions += 1
                        if contract.tradingsymbol and contract.token:
                            symbol_regs.append((contract.tradingsymbol, contract.exchange, contract.token))
                            tok_key = f"{contract.exchange}|{contract.token}"
                            subscribe_keys.append(tok_key)
                            if pos.last_ltp > 0:
                                ltp_seeds.append((tok_key, pos.last_ltp))
                        if (
                            self.settings.mode == "PAPER"
                            and pos.sl_order_id
                            and pos.sl_trigger_price > 0
                            and pos.state != PositionState.ENTERING
                            and hasattr(self.client, "ensure_paper_sl_order")
                        ):
                            paper_sl_specs.append((
                                pos.sl_order_id,
                                contract.exchange,
                                contract.tradingsymbol,
                                pos.remaining_qty,
                                pos.sl_trigger_price,
                                pos.sl_limit_price,
                            ))
                    except Exception as exc:
                        logger.warning("Skipping malformed restored position %s: %s", pos_key, exc)

        for tsym, exch, tok in symbol_regs:
            self.client.register_symbol_token(tsym, exch, tok)
        for tok_key, ltp_val in ltp_seeds:
            if (self.client.get_ltp(tok_key) or 0.0) <= 0.0:
                self.client.update_ltp(tok_key, ltp_val)
        for sl_args in paper_sl_specs:
            self.client.ensure_paper_sl_order(*sl_args)
        if subscribe_keys:
            self.client.subscribe(subscribe_keys)

        return restored_positions
