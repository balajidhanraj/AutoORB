"""15-minute Opening Range Breakout (09:15-09:30) + VWAP + Wilder RSI(14) strategy."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Dict, Optional, Sequence, Tuple

from config.settings import INDEX_SPECS, IST, WEEKDAY_CODES, AppSettings, resolve_band_pct
from engine.candle_builder import Candle
from engine.indicators import (
    build_htf_15m_series,
    calculate_ema,
    calculate_intraday_vwap,
    calculate_supertrend,
    calculate_wilder_rsi,
)
from utils.logger import get_logger

logger = get_logger("engine.strategy_orb")


@dataclass
class ORBState:
    """Intraday ORB & indicator state for a single index."""

    index_name: str
    session_date: Optional[date] = None
    orh: Optional[float] = None
    orl: Optional[float] = None
    range_pct: Optional[float] = None
    is_locked: bool = False
    no_trade_reason: Optional[str] = None
    last_spot: Optional[float] = None
    last_vwap: Optional[float] = None
    last_rsi: Optional[float] = None
    last_supertrend: Optional[float] = None
    last_supertrend_dir: int = 0
    strategy_mode: str = "ORB_5GATE"
    htf_swing_high: Optional[float] = None
    htf_swing_low: Optional[float] = None
    htf_atr: Optional[float] = None
    htf_bias: int = 0
    htf_view: int = 0
    gann_vah: Optional[float] = None
    gann_val: Optional[float] = None
    gann_mid: Optional[float] = None
    gann_up_run: int = 0
    gann_dn_run: int = 0
    gann_t1_spot: Optional[float] = None
    gann_t2_spot: Optional[float] = None
    anchor_0915_close: Optional[float] = None
    band_upper: Optional[float] = None
    band_lower: Optional[float] = None
    band_pct: Optional[float] = None
    last_signal: Optional[str] = None
    last_eval_time: Optional[str] = None


@dataclass(frozen=True)
class ORBSignal:
    """Validated breakout signal ready for option selection and execution."""

    index_name: str
    signal_type: str  # "CE" or "PE"
    candle_time: datetime
    spot_close: float
    orh: float
    orl: float
    vwap: float
    rsi: float
    india_vix: float
    strategy_mode: str = "ORB_5GATE"
    spot_sl_price: Optional[float] = None
    opt_sl_cap_pts: Optional[float] = None
    pure_supertrend_trail: bool = False
    st_dir_at_entry: int = 0


class ORBStrategy:
    """Implements configurable-duration Opening Range Breakout (09:15-ORB) + VWAP + RSI + VIX rules."""

    ORB_CANDLE_TIMES = (time(9, 15, 0), time(9, 20, 0), time(9, 25, 0))

    def __init__(self, settings: AppSettings) -> None:
        self.settings = settings
        self.states: Dict[str, ORBState] = {
            name: ORBState(index_name=name) for name in INDEX_SPECS
        }

    def get_orb_candle_times(self) -> Tuple[time, ...]:
        """Return all 5-minute candle start times covering the configured ORB window."""
        mins = getattr(self.settings, "orb_window_minutes", 15)
        start_t = getattr(self.settings, "orb_start_time", time(9, 15, 0))
        candle_count = max(1, mins // 5)
        start_dt = datetime.combine(date(2000, 1, 1), start_t)
        return tuple((start_dt + timedelta(minutes=i * 5)).time() for i in range(candle_count))

    def reset_daily(self, session_date: Optional[date] = None) -> None:
        target = session_date or datetime.now(IST).date()
        self.states = {
            name: ORBState(index_name=name, session_date=target)
            for name in INDEX_SPECS
        }

    def get_state(self, index_name: str) -> ORBState:
        return self.states[index_name]

    def lock_opening_range(
        self,
        index_name: str,
        candles: Sequence[Candle],
        session_date: Optional[date] = None,
    ) -> ORBState:
        """Compute ORH/ORL from opening 5-min candles and enforce <= 0.75% filter."""
        state = self.states[index_name]
        target_date = session_date
        if target_date is None and candles:
            ts = candles[-1].timestamp
            ts_ist = ts.astimezone(IST) if ts.tzinfo else IST.localize(ts)
            target_date = ts_ist.date()
        if target_date is None:
            target_date = datetime.now(IST).date()

        if getattr(self.settings, "strategy_profile", "NIFTY_04011_ST") == "NIFTY_04011_ST":
            self._update_04011_band(state, list(candles), session_date=target_date)
            return state

        target_candle_times = self.get_orb_candle_times()
        expected_count = len(target_candle_times)
        orb_candles = []
        for c in candles:
            ts_ist = c.timestamp.astimezone(IST) if c.timestamp.tzinfo else IST.localize(c.timestamp)
            if ts_ist.date() == target_date and ts_ist.time() in target_candle_times:
                orb_candles.append(c)

        if len(orb_candles) < expected_count:
            logger.debug(
                "Cannot lock ORB for %s yet: only %d/%d opening candles present",
                index_name,
                len(orb_candles),
                expected_count,
            )
            return state

        orh = max(c.high for c in orb_candles)
        orl = min(c.low for c in orb_candles)
        range_pct = ((orh - orl) / orl) * 100.0 if orl > 0 else 999.0

        state.session_date = target_date
        state.orh = round(orh, 2)
        state.orl = round(orl, 2)
        state.range_pct = round(range_pct, 4)
        state.is_locked = True
        state.no_trade_reason = None

        if candles:
            candles_seq = list(candles)
            state.last_spot = candles_seq[-1].close
            state.last_vwap = calculate_intraday_vwap(candles_seq, session_date=target_date)
            state.last_rsi = calculate_wilder_rsi([c.close for c in candles_seq], period=14)

        max_range_limit = self.settings.max_orb_range_pct
        min_range_limit = getattr(self.settings, "min_orb_range_pct", 0.20)
        if range_pct > max_range_limit:
            state.no_trade_reason = (
                f"Range {range_pct:.2f}% > {max_range_limit:.2f}%"
            )
            logger.warning(
                "%s marked NO-TRADE for %s: ORH=%.2f ORL=%.2f (%s)",
                index_name,
                target_date,
                orh,
                orl,
                state.no_trade_reason,
            )
        elif min_range_limit > 0 and range_pct < min_range_limit:
            state.no_trade_reason = (
                f"Range {range_pct:.2f}% < {min_range_limit:.2f}% (Chop filter)"
            )
            logger.warning(
                "%s marked NO-TRADE for %s: ORH=%.2f ORL=%.2f (%s)",
                index_name,
                target_date,
                orh,
                orl,
                state.no_trade_reason,
            )
        else:
            logger.info(
                "%s ORB locked: ORH=%.2f ORL=%.2f Range=%.2f%%",
                index_name,
                orh,
                orl,
                range_pct,
            )
        return state

    @staticmethod
    def _compute_htf_view(
        spot: Optional[float],
        htf_c: Optional[float],
        htf_f: Optional[float],
        htf_b: int,
    ) -> int:
        """Compute directional HTF view (+1 BULLISH, -1 BEARISH, 0 NEUTRAL) matching Pine panel."""
        if spot is not None:
            if htf_c is not None and spot > htf_c:
                return 1
            if htf_f is not None and spot < htf_f:
                return -1
        return int(htf_b or 0)

    def _update_htf_and_gann_box(
        self,
        index_name: str,
        state: ORBState,
        candles_seq: Sequence[Candle],
        session_date: date,
    ) -> Tuple[Optional[datetime], Optional[int], Optional[float], Optional[int], Optional[float]]:
        """Update 15m HTF levels + 1st 5m Gann Box (VAH/VAL/Mid) and return bounce trackers."""
        swing_len = int(getattr(self.settings, "nifty_htf_swing_len", 2) or 2)
        closed_seq = [c for c in candles_seq if c.is_closed] or list(candles_seq)
        series = build_htf_15m_series(closed_seq, swing_len=swing_len, atr_period=14)
        if series:
            htf_c, htf_f, htf_a, htf_b = series[-1]
            state.htf_swing_high = round(htf_c, 2) if htf_c is not None else None
            state.htf_swing_low = round(htf_f, 2) if htf_f is not None else None
            state.htf_atr = round(htf_a, 2) if htf_a is not None else None
            state.htf_bias = int(htf_b)
            state.htf_view = self._compute_htf_view(state.last_spot, htf_c, htf_f, htf_b)

        day_candles = []
        for c in closed_seq:
            ts_ist = c.timestamp.astimezone(IST) if c.timestamp.tzinfo else IST.localize(c.timestamp)
            if ts_ist.date() == session_date:
                day_candles.append((ts_ist, c))
        day_candles.sort(key=lambda pair: pair[0])

        if not day_candles:
            return None, None, None, None, None

        first_ts, first_bar = day_candles[0]
        box_open_dt: Optional[datetime] = None
        if first_ts.time() <= time(9, 25, 0):
            box_open_dt = first_ts
            vah = round(float(first_bar.high), 2)
            val = round(float(first_bar.low), 2)
            state.gann_vah = vah
            state.gann_val = val
            state.gann_mid = round((vah + val) * 0.5, 2)
            up_run = 0
            dn_run = 0
            since_l: Optional[int] = None
            low_at_l: Optional[float] = None
            since_h: Optional[int] = None
            high_at_h: Optional[float] = None
            for ts_ist, c in day_candles[1:]:
                c_close = float(c.close)
                up_run = up_run + 1 if c_close > vah else 0
                dn_run = dn_run + 1 if c_close < val else 0
                if float(c.low) <= val:
                    low_at_l = min(low_at_l, float(c.low)) if (since_l == 0 and low_at_l is not None) else float(c.low)
                    since_l = 0
                elif since_l is not None:
                    since_l += 1
                if float(c.high) >= vah:
                    high_at_h = max(high_at_h, float(c.high)) if (since_h == 0 and high_at_h is not None) else float(c.high)
                    since_h = 0
                elif since_h is not None:
                    since_h += 1
            state.gann_up_run = up_run
            state.gann_dn_run = dn_run
            return box_open_dt, since_l, low_at_l, since_h, high_at_h
        return None, None, None, None, None

    def _update_04011_band(
        self,
        state: ORBState,
        candles_seq: Sequence[Candle],
        session_date: date,
    ) -> Optional[datetime]:
        """Compute 09:15-09:20 close +/- 0.4011% breakout bands for active session_date."""
        closed_seq = [c for c in candles_seq if c.is_closed] or list(candles_seq)
        anchor_ts: Optional[datetime] = None
        anchor_bar: Optional[Candle] = None
        for c in closed_seq:
            ts_ist = c.timestamp.astimezone(IST) if c.timestamp.tzinfo else IST.localize(c.timestamp)
            if ts_ist.date() == session_date and ts_ist.time() == time(9, 15, 0):
                anchor_ts = ts_ist
                anchor_bar = c
                break

        state.session_date = session_date
        if anchor_bar is None or anchor_ts is None:
            state.anchor_0915_close = None
            state.band_upper = None
            state.band_lower = None
            if getattr(self.settings, "strategy_profile", "NIFTY_04011_ST") == "NIFTY_04011_ST":
                state.orh = None
                state.orl = None
                state.range_pct = None
                state.is_locked = False
                state.no_trade_reason = None
            return None

        c0 = round(float(anchor_bar.close), 2)
        wd_code = WEEKDAY_CODES[session_date.weekday()] if session_date.weekday() < 5 else ""
        pct = max(0.05, resolve_band_pct(self.settings, getattr(state, "index_name", ""), wd_code)) / 100.0
        state.band_pct = round(pct * 100.0, 4)
        upper = round(c0 * (1.0 + pct), 2)
        lower = round(c0 * (1.0 - pct), 2)
        state.anchor_0915_close = c0
        state.band_upper = upper
        state.band_lower = lower
        if getattr(self.settings, "strategy_profile", "NIFTY_04011_ST") == "NIFTY_04011_ST":
            state.orh = upper
            state.orl = lower
            state.range_pct = round(2.0 * pct * 100.0, 4)
            state.is_locked = True
            state.no_trade_reason = None
        return anchor_ts

    def warm_indicators_from_candles(
        self,
        index_name: str,
        candles: Sequence[Candle],
    ) -> ORBState:
        """Warm up ORB/Hybrid/Gann/0.4011% levels, VWAP, RSI(14), and Supertrend."""
        state = self.states[index_name]
        candles_seq = [c for c in candles if c.is_closed] or list(candles)
        if not candles_seq:
            return state

        last_c = candles_seq[-1]
        ts_ist = last_c.timestamp.astimezone(IST) if last_c.timestamp.tzinfo else IST.localize(last_c.timestamp)
        profile = getattr(self.settings, "strategy_profile", "NIFTY_04011_ST")
        state.last_spot = float(last_c.close)
        state.last_vwap = calculate_intraday_vwap(candles_seq, session_date=ts_ist.date())
        state.last_rsi = calculate_wilder_rsi([c.close for c in candles_seq], period=14)
        st_period = int(getattr(self.settings, "supertrend_period", 10) or 10)
        st_mult = float(getattr(self.settings, "supertrend_multiplier", 4.0) or 4.0)
        st_tail = candles_seq[-200:] if profile == "NIFTY_04011_ST" else candles_seq[-60:]
        st_val, st_dir = calculate_supertrend(st_tail, period=st_period, multiplier=st_mult)
        state.last_supertrend = st_val
        state.last_supertrend_dir = st_dir

        self._update_htf_and_gann_box(index_name, state, candles_seq, session_date=ts_ist.date())
        self._update_04011_band(state, candles_seq, session_date=ts_ist.date())

        if profile == "NIFTY_04011_ST":
            state.strategy_mode = "NIFTY_04011_ST"
        elif profile == "GANN_BOX_5M":
            state.strategy_mode = "GANN_BOX_5M"
        elif index_name == "NIFTY" and getattr(self.settings, "nifty_use_htf_swing_hybrid", False):
            state.strategy_mode = "HTF_SWING_HYBRID"
        else:
            state.strategy_mode = "ORB_5GATE"
        return state

    def evaluate_candle_close(
        self,
        index_name: str,
        closed_candle: Candle,
        all_candles: Sequence[Candle],
        india_vix: Optional[float] = None,
        current_time_ist: Optional[datetime] = None,
    ) -> Optional[ORBSignal]:
        """Evaluate a closed 5-min spot candle against active strategy rules."""
        state = self.states[index_name]
        candle_ist = (
            closed_candle.timestamp.astimezone(IST)
            if closed_candle.timestamp.tzinfo
            else IST.localize(closed_candle.timestamp)
        )
        eval_dt = current_time_ist or (candle_ist + timedelta(minutes=5))
        eval_time = eval_dt.time()

        # Ensure candle list includes the closed candle chronologically
        candles_seq = list(all_candles)
        if not candles_seq or candles_seq[-1].timestamp < closed_candle.timestamp:
            candles_seq.append(closed_candle)

        profile = getattr(self.settings, "strategy_profile", "NIFTY_04011_ST")
        vwap = calculate_intraday_vwap(candles_seq, session_date=candle_ist.date())
        rsi = calculate_wilder_rsi([c.close for c in candles_seq], period=14)
        st_period = int(getattr(self.settings, "supertrend_period", 10) or 10)
        st_mult = float(getattr(self.settings, "supertrend_multiplier", 4.0) or 4.0)
        st_tail = candles_seq[-200:] if profile == "NIFTY_04011_ST" else candles_seq[-60:]
        st_val, st_dir = calculate_supertrend(st_tail, period=st_period, multiplier=st_mult)

        state.last_spot = closed_candle.close
        state.last_vwap = vwap
        state.last_rsi = rsi
        state.last_supertrend = st_val
        state.last_supertrend_dir = st_dir
        state.last_eval_time = eval_dt.strftime("%H:%M:%S")

        telemetry_seq = [c for c in candles_seq if c.is_closed] if (current_time_ist is not None and not closed_candle.is_closed) else candles_seq
        box_open_dt, since_l, low_at_l, since_h, high_at_h = self._update_htf_and_gann_box(
            index_name=index_name,
            state=state,
            candles_seq=telemetry_seq,
            session_date=candle_ist.date(),
        )
        anchor_dt = self._update_04011_band(
            state=state,
            candles_seq=telemetry_seq,
            session_date=candle_ist.date(),
        )

        if profile != "NIFTY_04011_ST" and not state.is_locked and eval_time >= self.settings.orb_end_time:
            self.lock_opening_range(index_name, candles_seq, session_date=candle_ist.date())

        close_px = float(closed_candle.close)
        vix_val = float(india_vix) if india_vix is not None else 15.0

        # Dedicated Strategy 0 (Default NIFTY Live): 09:15-09:20 Close +/- 0.4011% + 5m ST(10,4)
        if profile == "NIFTY_04011_ST":
            return self._evaluate_nifty_04011_st(
                index_name=index_name,
                state=state,
                closed_candle=closed_candle,
                candle_ist=candle_ist,
                current_time_ist=current_time_ist,
                vwap=vwap,
                rsi=rsi,
                st_val=st_val,
                st_dir=st_dir,
                vix_val=vix_val,
                anchor_dt=anchor_dt,
            )

        # Dedicated Strategy 2: 1st 5-Minute Gann Box + Option/ATM HTF View Protection
        if profile == "GANN_BOX_5M":
            return self._evaluate_gann_box_5m(
                index_name=index_name,
                state=state,
                closed_candle=closed_candle,
                candle_ist=candle_ist,
                eval_dt=eval_dt,
                current_time_ist=current_time_ist,
                vwap=vwap,
                rsi=rsi,
                st_val=st_val,
                st_dir=st_dir,
                vix_val=vix_val,
                box_open_dt=box_open_dt,
                since_l=since_l,
                low_at_l=low_at_l,
                since_h=since_h,
                high_at_h=high_at_h,
            )

        # Dedicated H1 Hybrid NIFTY Engine:
        # 15m HTF Swing Break (swing_len=2, buf=0.1*ATR) + India VIX >= 12 + Supertrend(10,3) Confirm & Pure Trail
        if index_name == "NIFTY" and getattr(self.settings, "nifty_use_htf_swing_hybrid", False):
            return self._evaluate_nifty_htf_hybrid(
                state=state,
                closed_candle=closed_candle,
                candles_seq=candles_seq,
                candle_ist=candle_ist,
                current_time_ist=current_time_ist,
                vwap=vwap,
                rsi=rsi,
                st_val=st_val,
                st_dir=st_dir,
                vix_val=vix_val,
            )

        state.strategy_mode = "ORB_5GATE"
        if not state.is_locked or state.orh is None or state.orl is None:
            return None

        if state.no_trade_reason is not None:
            return None

        # Institutional Entry Window: 10:00 to 13:15 IST
        entry_start = getattr(self.settings, "entry_start_time", time(10, 0, 0))
        entry_end = getattr(self.settings, "entry_cutoff_time", time(13, 15, 0))
        if not (entry_start <= eval_time <= entry_end):
            return None

        # Volatility Filter: Skip if India VIX < 12.0
        if vix_val < self.settings.min_india_vix:
            logger.info(
                "%s signal skipped: India VIX %.2f < %.2f",
                index_name,
                vix_val,
                self.settings.min_india_vix,
            )
            return None

        rsi_bull = float(getattr(self.settings, "rsi_bull_threshold", 60.0) or 60.0)
        rsi_bear = float(getattr(self.settings, "rsi_bear_threshold", 40.0) or 40.0)

        ce_signal = (close_px > state.orh) and (close_px > vwap) and (rsi > rsi_bull)
        pe_signal = (close_px < state.orl) and (close_px < vwap) and (rsi < rsi_bear)

        # 0. Sloping VWAP Filter (skip flat sideways VWAP chop)
        if getattr(self.settings, "require_vwap_slope", False) and (ce_signal or pe_signal):
            day_candles = [
                c for c in candles_seq
                if (c.timestamp.astimezone(IST) if c.timestamp.tzinfo else IST.localize(c.timestamp)).date() == candle_ist.date()
            ]
            if len(day_candles) >= 4:
                prev_vwap = calculate_intraday_vwap(day_candles[:-3], session_date=candle_ist.date())
                min_slope = float(getattr(self.settings, "min_vwap_slope_pct", 0.02) or 0.02)
                if prev_vwap and prev_vwap > 0:
                    slope_pct = ((vwap - prev_vwap) / prev_vwap) * 100.0
                    if ce_signal and slope_pct < min_slope:
                        logger.info("%s CE skipped: flat VWAP slope %.4f%% < %.4f%%", index_name, slope_pct, min_slope)
                        ce_signal = False
                    if pe_signal and slope_pct > -min_slope:
                        logger.info("%s PE skipped: flat VWAP slope %.4f%% > -%.4f%%", index_name, slope_pct, min_slope)
                        pe_signal = False

        # 1. Day Open Bias Filter (CE requires Spot > Today's Open; PE requires Spot < Today's Open)
        if getattr(self.settings, "daily_bias_filter", False) and candles_seq:
            today_candles = [
                c for c in candles_seq
                if (c.timestamp.astimezone(IST) if c.timestamp.tzinfo else IST.localize(c.timestamp)).date() == candle_ist.date()
            ]
            if today_candles:
                day_open = today_candles[0].open
                if ce_signal and close_px <= day_open:
                    logger.info("%s CE skipped: Spot %.2f <= Day Open %.2f", index_name, close_px, day_open)
                    ce_signal = False
                if pe_signal and close_px >= day_open:
                    logger.info("%s PE skipped: Spot %.2f >= Day Open %.2f", index_name, close_px, day_open)
                    pe_signal = False

        # 2. 20 EMA Filter (Option H for BANKNIFTY; optional for NIFTY Option A)
        apply_ema_body = (index_name != "NIFTY") or getattr(self.settings, "nifty_use_ema_body_filter", False)
        if apply_ema_body and getattr(self.settings, "use_ema_filter", False):
            ema20 = calculate_ema([c.close for c in candles_seq], period=20)
            if ema20 is not None:
                if ce_signal and close_px <= ema20:
                    logger.info("%s CE skipped: Spot %.2f <= 20 EMA %.2f", index_name, close_px, ema20)
                    ce_signal = False
                if pe_signal and close_px >= ema20:
                    logger.info("%s PE skipped: Spot %.2f >= 20 EMA %.2f", index_name, close_px, ema20)
                    pe_signal = False

        # 3. Decisive Candle Body Ratio Filter (evaluate on closed candles; do not block mid-bar 1m breakouts)
        min_body_ratio = getattr(self.settings, "min_candle_body_ratio", 0.0)
        is_forming_bar = (current_time_ist is not None and not closed_candle.is_closed)
        if apply_ema_body and min_body_ratio > 0 and not is_forming_bar and (ce_signal or pe_signal):
            c_range = closed_candle.high - closed_candle.low
            c_body = abs(closed_candle.close - closed_candle.open)
            if c_range > 0 and (c_body / c_range) < min_body_ratio:
                logger.info(
                    "%s signal skipped: Candle body ratio %.2f < %.2f",
                    index_name,
                    c_body / c_range,
                    min_body_ratio,
                )
                ce_signal = False
                pe_signal = False

        # 4. Supertrend(10, 3) Confirmation Filter (CE requires Bullish +1; PE requires Bearish -1)
        if getattr(self.settings, "use_supertrend_filter", False) and (ce_signal or pe_signal):
            st_period = int(getattr(self.settings, "supertrend_period", 10) or 10)
            st_mult = float(getattr(self.settings, "supertrend_multiplier", 3.0) or 3.0)
            st_val, st_dir = calculate_supertrend(candles_seq[-60:], period=st_period, multiplier=st_mult)
            state.last_supertrend = st_val
            state.last_supertrend_dir = st_dir
            if st_val is not None and st_dir != 0:
                if ce_signal and (st_dir != 1 or close_px <= st_val):
                    logger.info(
                        "%s CE skipped: Supertrend(%d,%.1f) dir=%d val=%.2f vs spot %.2f",
                        index_name, st_period, st_mult, st_dir, st_val, close_px,
                    )
                    ce_signal = False
                if pe_signal and (st_dir != -1 or close_px >= st_val):
                    logger.info(
                        "%s PE skipped: Supertrend(%d,%.1f) dir=%d val=%.2f vs spot %.2f",
                        index_name, st_period, st_mult, st_dir, st_val, close_px,
                    )
                    pe_signal = False

        if ce_signal:
            state.last_signal = f"CE @ {close_px:.2f} (RSI {rsi:.1f})"
            return ORBSignal(
                index_name=index_name,
                signal_type="CE",
                candle_time=candle_ist,
                spot_close=close_px,
                orh=state.orh,
                orl=state.orl,
                vwap=vwap,
                rsi=rsi,
                india_vix=vix_val,
            )

        if pe_signal:
            state.last_signal = f"PE @ {close_px:.2f} (RSI {rsi:.1f})"
            return ORBSignal(
                index_name=index_name,
                signal_type="PE",
                candle_time=candle_ist,
                spot_close=close_px,
                orh=state.orh,
                orl=state.orl,
                vwap=vwap,
                rsi=rsi,
                india_vix=vix_val,
            )

        return None

    def _evaluate_nifty_04011_st(
        self,
        index_name: str,
        state: ORBState,
        closed_candle: Candle,
        candle_ist: datetime,
        current_time_ist: Optional[datetime],
        vwap: float,
        rsi: float,
        st_val: Optional[float],
        st_dir: int,
        vix_val: float,
        anchor_dt: Optional[datetime],
    ) -> Optional[ORBSignal]:
        """Evaluate 09:15-09:20 Close +/- 0.4011% breakout on closed 5m candles + VIX >= 12."""
        state.strategy_mode = "NIFTY_04011_ST"

        # 1-to-1 backtest parity: entries and exits execute only on closed 5-minute spot candles
        if current_time_ist is not None and not closed_candle.is_closed:
            return None

        if (
            anchor_dt is None
            or state.anchor_0915_close is None
            or state.band_upper is None
            or state.band_lower is None
        ):
            return None

        if candle_ist.weekday() >= 5 or candle_ist.time() <= time(9, 15, 0):
            return None

        entry_start = getattr(self.settings, "entry_start_time", time(9, 20, 0))
        entry_end = getattr(self.settings, "entry_cutoff_time", time(14, 0, 0))
        if not (entry_start <= candle_ist.time() <= entry_end):
            return None

        if vix_val < self.settings.min_india_vix:
            logger.debug(
                "%s 0.4011%% breakout skipped: India VIX %.2f < %.2f",
                index_name,
                vix_val,
                self.settings.min_india_vix,
            )
            return None

        close_px = float(closed_candle.close)
        sig_type: Optional[str] = None
        if close_px > state.band_upper:
            sig_type = "CE"
        elif close_px < state.band_lower:
            sig_type = "PE"

        if sig_type is None:
            return None

        lvl = state.band_upper if sig_type == "CE" else state.band_lower
        cmp_op = ">" if sig_type == "CE" else "<"
        state.last_signal = f"{sig_type} 0.4011% @ {close_px:.2f} ({cmp_op} {lvl:.2f} | ST {st_val or '--'})"
        return ORBSignal(
            index_name=index_name,
            signal_type=sig_type,
            candle_time=candle_ist,
            spot_close=close_px,
            orh=state.band_upper,
            orl=state.band_lower,
            vwap=vwap,
            rsi=rsi,
            india_vix=vix_val,
            strategy_mode="NIFTY_04011_ST",
            spot_sl_price=None,
            opt_sl_cap_pts=None,
            pure_supertrend_trail=True,
            st_dir_at_entry=int(st_dir or 0),
        )

    def _evaluate_nifty_htf_hybrid(
        self,
        state: ORBState,
        closed_candle: Candle,
        candles_seq: Sequence[Candle],
        candle_ist: datetime,
        current_time_ist: Optional[datetime],
        vwap: float,
        rsi: float,
        st_val: Optional[float],
        st_dir: int,
        vix_val: float,
    ) -> Optional[ORBSignal]:
        """H1 Hybrid NIFTY: 15m HTF Swing Break + VIX >= 12 + Supertrend(10,3) Confirm & Pure Trail."""
        state.strategy_mode = "HTF_SWING_HYBRID"
        swing_len = int(getattr(self.settings, "nifty_htf_swing_len", 2) or 2)
        buf_mult = float(getattr(self.settings, "nifty_htf_break_buf_atr", 0.1) or 0.1)
        stop_mult = float(getattr(self.settings, "nifty_htf_stop_atr_mult", 0.5) or 0.5)
        opt_sl_cap = float(getattr(self.settings, "nifty_htf_opt_sl_cap", 35.0) or 35.0)

        series = build_htf_15m_series(candles_seq, swing_len=swing_len, atr_period=14)
        if not series:
            return None

        htf_c, htf_f, htf_a, htf_b = series[-1]
        state.htf_swing_high = round(htf_c, 2) if htf_c is not None else None
        state.htf_swing_low = round(htf_f, 2) if htf_f is not None else None
        state.htf_atr = round(htf_a, 2) if htf_a is not None else None
        state.htf_bias = int(htf_b)

        entry_start = getattr(self.settings, "nifty_htf_entry_start_time", time(10, 0, 0))
        entry_end = getattr(self.settings, "entry_cutoff_time", time(13, 15, 0))
        check_t = current_time_ist.time() if current_time_ist is not None else candle_ist.time()
        if not (entry_start <= check_t <= entry_end):
            return None

        if vix_val < self.settings.min_india_vix:
            logger.info("NIFTY Hybrid skipped: India VIX %.2f < %.2f", vix_val, self.settings.min_india_vix)
            return None

        use_st = bool(getattr(self.settings, "use_supertrend_filter", True))
        if htf_a is None or len(candles_seq) < 2 or len(series) < 2:
            return None
        if use_st and (st_val is None or st_dir == 0):
            return None

        prev_close = float(candles_seq[-2].close)
        prev_c, prev_f, prev_a, _ = series[-2]
        buf_pts = buf_mult * htf_a
        prev_buf = (buf_mult * prev_a) if prev_a is not None else buf_pts
        close_px = float(closed_candle.close)

        ref_c = prev_c if prev_c is not None else htf_c
        ref_bc = prev_buf if prev_c is not None else buf_pts
        brk_up = (
            htf_c is not None
            and close_px > (htf_c + buf_pts)
            and prev_close <= (ref_c + ref_bc)
        )

        ref_f = prev_f if prev_f is not None else htf_f
        ref_bf = prev_buf if prev_f is not None else buf_pts
        brk_dn = (
            htf_f is not None
            and close_px < (htf_f - buf_pts)
            and prev_close >= (ref_f - ref_bf)
        )

        st_bull_ok = (st_dir == 1 and st_val is not None and close_px > st_val) if use_st else True
        st_bear_ok = (st_dir == -1 and st_val is not None and close_px < st_val) if use_st else True
        ce_signal = brk_up and st_bull_ok
        pe_signal = brk_dn and st_bear_ok

        if ce_signal and pe_signal:
            if close_px >= float(closed_candle.open):
                pe_signal = False
            else:
                ce_signal = False

        if ce_signal and htf_c is not None:
            spot_sl = round(max(0.0, min(float(closed_candle.low), htf_c) - stop_mult * htf_a), 2)
            state.last_signal = f"CE HTF @ {close_px:.2f} (> {htf_c:.1f} | ST {st_val:.1f})" if st_val is not None else f"CE HTF @ {close_px:.2f} (> {htf_c:.1f})"
            return ORBSignal(
                index_name="NIFTY",
                signal_type="CE",
                candle_time=candle_ist,
                spot_close=close_px,
                orh=round(htf_c, 2),
                orl=round(htf_f, 2) if htf_f is not None else (state.orl or close_px),
                vwap=vwap,
                rsi=rsi,
                india_vix=vix_val,
                strategy_mode="HTF_SWING_HYBRID",
                spot_sl_price=spot_sl,
                opt_sl_cap_pts=opt_sl_cap,
                pure_supertrend_trail=use_st,
            )

        if pe_signal and htf_f is not None:
            spot_sl = round(max(float(closed_candle.high), htf_f) + stop_mult * htf_a, 2)
            state.last_signal = f"PE HTF @ {close_px:.2f} (< {htf_f:.1f} | ST {st_val:.1f})" if st_val is not None else f"PE HTF @ {close_px:.2f} (< {htf_f:.1f})"
            return ORBSignal(
                index_name="NIFTY",
                signal_type="PE",
                candle_time=candle_ist,
                spot_close=close_px,
                orh=round(htf_c, 2) if htf_c is not None else (state.orh or close_px),
                orl=round(htf_f, 2),
                vwap=vwap,
                rsi=rsi,
                india_vix=vix_val,
                strategy_mode="HTF_SWING_HYBRID",
                spot_sl_price=spot_sl,
                opt_sl_cap_pts=opt_sl_cap,
                pure_supertrend_trail=use_st,
            )

        return None

    def _evaluate_gann_box_5m(
        self,
        index_name: str,
        state: ORBState,
        closed_candle: Candle,
        candle_ist: datetime,
        eval_dt: datetime,
        current_time_ist: Optional[datetime],
        vwap: float,
        rsi: float,
        st_val: Optional[float],
        st_dir: int,
        vix_val: float,
        box_open_dt: Optional[datetime],
        since_l: Optional[int],
        low_at_l: Optional[float],
        since_h: Optional[int],
        high_at_h: Optional[float],
    ) -> Optional[ORBSignal]:
        """Evaluate 1st 5-Minute Gann Box Breakout/Bounce with Option/ATM HTF View Protection."""
        state.strategy_mode = "GANN_BOX_5M"

        if box_open_dt is None or state.gann_vah is None or state.gann_val is None or state.gann_mid is None:
            return None

        box_h = round(state.gann_vah - state.gann_val, 2)
        if box_h <= 0 or candle_ist <= box_open_dt:
            return None

        # Warm-up window from 09:15 (default 15m -> 09:30+) and configured entry window
        warmup_min = int(getattr(self.settings, "gann_warmup_minutes", 15) or 0)
        if warmup_min > 0 and eval_dt < (box_open_dt + timedelta(minutes=warmup_min)):
            return None

        entry_start = getattr(self.settings, "entry_start_time", time(9, 30, 0))
        entry_end = getattr(self.settings, "entry_cutoff_time", time(15, 0, 0))
        if not (entry_start <= eval_dt.time() <= entry_end):
            return None

        if vix_val < self.settings.min_india_vix:
            return None

        box_mode = str(getattr(self.settings, "gann_box_mode", "BREAKOUT") or "BREAKOUT").strip().upper()
        confirm_n = max(0, int(getattr(self.settings, "gann_confirm_candles", 1) or 0))
        hold_n = max(1, int(getattr(self.settings, "gann_hold_candles", 2) or 1))
        stop_mult = float(getattr(self.settings, "gann_stop_atr_mult", 0.5) or 0.5)
        use_prot = bool(getattr(self.settings, "gann_use_htf_view_protection", True))
        use_st = bool(getattr(self.settings, "use_supertrend_filter", True))
        opt_sl_cap = float(getattr(self.settings, "nifty_htf_opt_sl_cap", 35.0) or 35.0)
        close_px = float(closed_candle.close)
        is_forming = (current_time_ist is not None and not closed_candle.is_closed)

        if box_mode == "BOUNCE":
            if is_forming:
                return None
            half_box = box_h * 0.5
            raw_ce = (since_l is not None and since_l == hold_n and close_px < (state.gann_val + half_box))
            raw_pe = (since_h is not None and since_h == hold_n and close_px > (state.gann_vah - half_box))
        else:
            if is_forming:
                # 1-minute live breakout check: prior closed bars confirmed + live price holding beyond level
                eff_up_run = (state.gann_up_run + 1) if close_px > state.gann_vah else 0
                eff_dn_run = (state.gann_dn_run + 1) if close_px < state.gann_val else 0
                raw_ce = (eff_up_run >= (confirm_n + 1))
                raw_pe = (eff_dn_run >= (confirm_n + 1))
            else:
                raw_ce = (state.gann_up_run == (confirm_n + 1))
                raw_pe = (state.gann_dn_run == (confirm_n + 1))

        if not raw_ce and not raw_pe:
            return None

        # ATM / Option Chart Protection: BUY CE requires BULLISH HTF View (+1); BUY PE requires BEARISH (-1)
        if use_prot:
            if raw_ce and state.htf_view != 1:
                logger.info("%s Gann 5m CE blocked by ATM HTF View Protection (view=%d)", index_name, state.htf_view)
                raw_ce = False
            if raw_pe and state.htf_view != -1:
                logger.info("%s Gann 5m PE blocked by ATM HTF View Protection (view=%d)", index_name, state.htf_view)
                raw_pe = False

        if use_st and st_val is not None and st_dir != 0:
            if raw_ce and (st_dir != 1 or close_px <= st_val):
                raw_ce = False
            if raw_pe and (st_dir != -1 or close_px >= st_val):
                raw_pe = False

        if not raw_ce and not raw_pe:
            return None

        atr_buf = stop_mult * float(state.htf_atr or 0.0)
        if raw_ce:
            if box_mode == "BOUNCE":
                spot_sl = round(max(0.0, min(low_at_l or close_px, state.gann_val) - atr_buf), 2)
                t1_spot, t2_spot = round(state.gann_mid, 2), round(state.gann_vah, 2)
            else:
                spot_sl = round(max(0.0, state.gann_mid - atr_buf), 2)
                t1_spot = round(state.gann_vah + 0.5 * box_h, 2)
                t2_spot = round(state.gann_vah + 1.0 * box_h, 2)
            state.gann_t1_spot = t1_spot
            state.gann_t2_spot = t2_spot
            state.last_signal = f"CE 5m Gann {box_mode} @ {close_px:.2f} (VAH {state.gann_vah:.1f})"
            return ORBSignal(
                index_name=index_name,
                signal_type="CE",
                candle_time=candle_ist,
                spot_close=close_px,
                orh=state.gann_vah,
                orl=state.gann_val,
                vwap=vwap,
                rsi=rsi,
                india_vix=vix_val,
                strategy_mode="GANN_BOX_5M",
                spot_sl_price=spot_sl,
                opt_sl_cap_pts=opt_sl_cap if index_name == "NIFTY" else None,
                pure_supertrend_trail=use_st,
            )

        if box_mode == "BOUNCE":
            spot_sl = round(max(high_at_h or close_px, state.gann_vah) + atr_buf, 2)
            t1_spot, t2_spot = round(state.gann_mid, 2), round(state.gann_val, 2)
        else:
            spot_sl = round(state.gann_mid + atr_buf, 2)
            t1_spot = round(state.gann_val - 0.5 * box_h, 2)
            t2_spot = round(state.gann_val - 1.0 * box_h, 2)
        state.gann_t1_spot = t1_spot
        state.gann_t2_spot = t2_spot
        state.last_signal = f"PE 5m Gann {box_mode} @ {close_px:.2f} (VAL {state.gann_val:.1f})"
        return ORBSignal(
            index_name=index_name,
            signal_type="PE",
            candle_time=candle_ist,
            spot_close=close_px,
            orh=state.gann_vah,
            orl=state.gann_val,
            vwap=vwap,
            rsi=rsi,
            india_vix=vix_val,
            strategy_mode="GANN_BOX_5M",
            spot_sl_price=spot_sl,
            opt_sl_cap_pts=opt_sl_cap if index_name == "NIFTY" else None,
            pure_supertrend_trail=use_st,
        )

    def evaluate_live_1m_check(
        self,
        index_name: str,
        candles_with_open: Sequence[Candle],
        india_vix: Optional[float] = None,
        current_time_ist: Optional[datetime] = None,
    ) -> Optional[ORBSignal]:
        """Run 1-minute live signal & indicator evaluation on latest candle (forming or closed)."""
        seq = list(candles_with_open)
        if not seq:
            return None
        latest = seq[-1]
        history = seq[:-1]
        return self.evaluate_candle_close(
            index_name=index_name,
            closed_candle=latest,
            all_candles=history,
            india_vix=india_vix,
            current_time_ist=current_time_ist,
        )


