"""Backtest 09:15-09:20 Close +/- 0.4011% Breakout Strategy with Supertrend SL & Trailing SL.

Selected Max-Profit Entry Rules:
  1. At 09:20 IST (close of the 09:15-09:20 5-minute spot candle), record C0 = candle.close.
  2. Calculate band = C0 * 0.004011 (0.4011%):
       Upper Level = C0 + band
       Lower Level = C0 - band
  3. Weekdays only (skip special weekend sessions); Entry window 09:20 - 14:00 IST; India VIX >= 12.0.
  4. On the first 5-minute spot candle close strictly beyond either band:
       - close > Upper Level -> BUY ATM CE
       - close < Lower Level -> BUY ATM PE

Exit / Stop-Loss & Trailing SL Modes Compared (both NIFTY & BANKNIFTY):
  - spot_c0          : Spot close SL at C0 (band center) -> 15:15 EOD (previous baseline)
  - st5_close        : 5m Supertrend(10, 3) close as SL & Trailing SL -> 15:15 EOD
  - st5_wick         : 5m Supertrend(10, 3) intraday touch/wick SL & Trailing SL -> 15:15 EOD
  - st5_and_c0       : Tightest of Spot C0 SL and 5m Supertrend(10, 3) close Trailing SL
  - st5_profit_trail : Initial Spot C0 SL, switching to 5m ST(10, 3) Trailing SL once ST locks past C0
  - st5_10_4         : Wider 5m Supertrend(10, 4) close as SL & Trailing SL
  - st15_close       : Non-repainting 15m Supertrend(10, 3) close as SL & Trailing SL

Outputs:
  - data/backtest/nifty_04011_st_trades.csv
  - data/backtest/banknifty_04011_st_trades.csv
  - data/backtest/nifty_banknifty_04011_st_combined_trades.csv
  - data/backtest/nifty_04011_backtest_trades.csv
  - data/backtest/banknifty_04011_backtest_trades.csv
  - data/backtest/nifty_banknifty_04011_combined_trades.csv
  - data/backtest/nifty_04011_summary.json
"""

from __future__ import annotations

import csv
import json
import sys
from collections import defaultdict
from datetime import date, datetime, time
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

ROOT_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT_DIR))

from broker.instrument_mapper import compute_itm_strike, format_shoonya_option_symbol, get_target_expiry, round_to_strike
from config.settings import (
    BACKTEST_INDEX_SPECS,
    INDEX_SPECS,
    IST,
    NSE_HOLIDAYS_2026,
    compute_combined_profit_lock,
)
from scripts.backtest_orb import Candle, calculate_transaction_charges
from scripts.update_backtest_data import (
    _time_to_expiry_years,
    bs_option_price,
    load_candles_from_cache,
    load_vix_map,
)

PCT_MULT = 0.004011  # 0.4011%
DEFAULT_LOTS = 2
ENTRY_START = time(9, 20, 0)
SQUAREOFF_TIME = time(15, 20, 0)
ENTRY_SLIPPAGE_PTS = 1.0
EXIT_SLIPPAGE_PTS = 1.0


def _build_supertrend_series(
    candles: Sequence[Candle],
    period: int = 10,
    multiplier: float = 3.0,
) -> Dict[datetime, Tuple[Optional[float], int]]:
    """Compute TradingView-compatible Wilder ATR Supertrend over full 5m series in O(N)."""
    out: Dict[datetime, Tuple[Optional[float], int]] = {}
    if len(candles) < period + 1:
        for c in candles:
            out[c.timestamp] = (None, 0)
        return out

    out[candles[0].timestamp] = (None, 0)
    trs: List[float] = []
    for i in range(1, len(candles)):
        h = float(candles[i].high)
        l = float(candles[i].low)
        pc = float(candles[i - 1].close)
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
        if i < period:
            out[candles[i].timestamp] = (None, 0)

    atr = sum(trs[:period]) / period
    final_upper = 0.0
    final_lower = 0.0
    direction = 1

    for idx in range(period - 1, len(trs)):
        c_bar = candles[idx + 1]
        prev_bar = candles[idx]
        if idx > period - 1:
            atr = ((atr * (period - 1)) + trs[idx]) / period

        hl2 = (float(c_bar.high) + float(c_bar.low)) / 2.0
        basic_upper = hl2 + (multiplier * atr)
        basic_lower = hl2 - (multiplier * atr)

        if idx == period - 1:
            final_upper = basic_upper
            final_lower = basic_lower
            direction = 1 if float(c_bar.close) >= final_lower else -1
        else:
            prev_close = float(prev_bar.close)
            if basic_upper < final_upper or prev_close > final_upper:
                final_upper = basic_upper
            if basic_lower > final_lower or prev_close < final_lower:
                final_lower = basic_lower

            cur_close = float(c_bar.close)
            if direction == -1 and cur_close > final_upper:
                direction = 1
            elif direction == 1 and cur_close < final_lower:
                direction = -1

        st_val = round(final_lower if direction == 1 else final_upper, 2)
        out[c_bar.timestamp] = (st_val, direction)

    return out


def _build_15m_supertrend_series(
    candles_5m: Sequence[Candle],
    period: int = 10,
    multiplier: float = 3.0,
) -> Dict[datetime, Tuple[Optional[float], int]]:
    """Build non-repainting 15-minute Supertrend mapped onto each 5m candle timestamp."""
    if not candles_5m:
        return {}

    htf_bars: List[Candle] = []
    bar_to_htf: List[int] = []
    seen_buckets: Dict[Tuple[date, int], int] = {}

    for c in candles_5m:
        ts_ist = c.timestamp.astimezone(IST) if c.timestamp.tzinfo else IST.localize(c.timestamp)
        mins = ts_ist.hour * 60 + ts_ist.minute
        bucket = max(0, (mins - (9 * 60 + 15)) // 15)
        bkey = (ts_ist.date(), bucket)
        h_idx = seen_buckets.get(bkey)
        if h_idx is None:
            h_idx = len(htf_bars)
            seen_buckets[bkey] = h_idx
            htf_bars.append(
                Candle(
                    timestamp=c.timestamp,
                    open=float(c.open),
                    high=float(c.high),
                    low=float(c.low),
                    close=float(c.close),
                    volume=int(c.volume),
                    is_closed=True,
                )
            )
        else:
            hb = htf_bars[h_idx]
            hb.high = max(hb.high, float(c.high))
            hb.low = min(hb.low, float(c.low))
            hb.close = float(c.close)
            hb.volume += int(c.volume)
        bar_to_htf.append(h_idx)

    st_by_htf_ts = _build_supertrend_series(htf_bars, period=period, multiplier=multiplier)
    out: Dict[datetime, Tuple[Optional[float], int]] = {}
    n_5m = len(candles_5m)
    for i, c in enumerate(candles_5m):
        h_idx = bar_to_htf[i]
        bucket_closed = (i == n_5m - 1) or (bar_to_htf[i + 1] != h_idx)
        ref_idx = h_idx if bucket_closed else (h_idx - 1)
        if ref_idx < 0:
            out[c.timestamp] = (None, 0)
        else:
            out[c.timestamp] = st_by_htf_ts.get(htf_bars[ref_idx].timestamp, (None, 0))
    return out


def _pick_strike(
    index_name: str,
    spot: float,
    t_yr: float,
    sigma: float,
    opt_type: str,
    target_premium: float = 0.0,
) -> int:
    step = BACKTEST_INDEX_SPECS[index_name].strike_step
    atm = round_to_strike(spot, step)
    if target_premium <= 0:
        return atm
    best_strike = atm
    best_diff = float("inf")
    for offset in range(-30, 31):
        strike = atm + offset * step
        if strike <= 0:
            continue
        px = bs_option_price(spot, strike, t_yr, sigma, opt_type)
        diff = abs(px - target_premium)
        if diff < best_diff:
            best_diff = diff
            best_strike = strike
    return best_strike


def run_index_04011_backtest(
    index_name: str,
    pct_mult: float = PCT_MULT,
    cutoff: time = time(14, 0, 0),
    min_vix: float = 12.0,
    lots: int = DEFAULT_LOTS,
    target_premium: float = 0.0,
    sl_mode: str = "spot_c0",
    skip_weekends: bool = True,
    preloaded_candles: Optional[List[Candle]] = None,
    preloaded_vix: Optional[Dict[datetime, float]] = None,
    st_maps: Optional[Dict[str, Dict[datetime, Tuple[Optional[float], int]]]] = None,
) -> Tuple[List[Dict[str, Any]], int]:
    """Run the 09:15-09:20 Close +/- pct_mult strategy with selectable SL/Trailing SL mode."""
    spec = BACKTEST_INDEX_SPECS[index_name]
    iv_mult = 1.12 if index_name == "BANKNIFTY" else 1.0
    holidays = set(NSE_HOLIDAYS_2026)
    total_qty = spec.lot_size * lots

    candles = preloaded_candles if preloaded_candles is not None else load_candles_from_cache(index_name)
    vix_map = preloaded_vix if preloaded_vix is not None else load_vix_map()

    if st_maps is None:
        st_maps = {
            "5m_10_3": _build_supertrend_series(candles, period=10, multiplier=3.0),
            "5m_10_4": _build_supertrend_series(candles, period=10, multiplier=4.0),
            "15m_10_3": _build_15m_supertrend_series(candles, period=10, multiplier=3.0),
        }

    if sl_mode == "st5_10_4":
        active_st_map = st_maps["5m_10_4"]
    elif sl_mode == "st15_close":
        active_st_map = st_maps["15m_10_3"]
    else:
        active_st_map = st_maps["5m_10_3"]

    by_day: Dict[date, List[Candle]] = defaultdict(list)
    for c in candles:
        by_day[c.timestamp.date()].append(c)

    days = sorted(by_day.keys())
    trades: List[Dict[str, Any]] = []
    valid_days = 0

    for d in days:
        if skip_weekends and d.weekday() >= 5:
            continue
        dc = sorted(by_day[d], key=lambda x: x.timestamp)
        c0_list = [c for c in dc if c.timestamp.time() == time(9, 15, 0)]
        if not c0_list:
            continue

        valid_days += 1
        c0 = float(c0_list[0].close)
        band = c0 * pct_mult
        upper = round(c0 + band, 2)
        lower = round(c0 - band, 2)

        entry_bar: Optional[Candle] = None
        sig_type: Optional[str] = None
        entry_vix = 14.5
        for bar in dc:
            bt = bar.timestamp.time()
            if bt < ENTRY_START or bt > cutoff:
                continue
            vix_val = vix_map.get(bar.timestamp, 14.5)
            if vix_val < min_vix:
                continue
            if bar.close > upper:
                entry_bar = bar
                sig_type = "CE"
                entry_vix = vix_val
                break
            if bar.close < lower:
                entry_bar = bar
                sig_type = "PE"
                entry_vix = vix_val
                break

        if entry_bar is None or sig_type is None:
            continue

        desired_dir = 1 if sig_type == "CE" else -1
        expiry = get_target_expiry(index_name, ref_date=d, holidays=holidays)
        sigma0 = max(0.09, (entry_vix / 100.0) * iv_mult)
        t0 = _time_to_expiry_years(entry_bar.timestamp, expiry)
        strike = _pick_strike(index_name, entry_bar.close, t0, sigma0, sig_type, target_premium=target_premium)
        p0 = bs_option_price(entry_bar.close, strike, t0, sigma0, sig_type) + ENTRY_SLIPPAGE_PTS
        tsym = format_shoonya_option_symbol(index_name, expiry, sig_type, strike)

        st0_val, st0_dir = active_st_map.get(entry_bar.timestamp, (None, 0))
        st_was_aligned_at_entry = (st0_dir == desired_dir)
        profit_trail_armed = False

        exit_time_str = SQUAREOFF_TIME.strftime("%H:%M")
        exit_px = p0
        spot_out = entry_bar.close
        exit_reason = "EOD_SQUAREOFF"
        last_vix = entry_vix

        subsequent = [b for b in dc if b.timestamp > entry_bar.timestamp]
        for bar in subsequent:
            vix_val = vix_map.get(bar.timestamp, last_vix)
            last_vix = vix_val
            sigma = max(0.09, (vix_val / 100.0) * iv_mult)
            t_yr = _time_to_expiry_years(bar.timestamp, expiry)
            o_close = bs_option_price(bar.close, strike, t_yr, sigma, sig_type)

            st_val, st_dir = active_st_map.get(bar.timestamp, (None, 0))
            if st_dir == desired_dir:
                st_was_aligned_at_entry = True
            if (
                sl_mode == "st5_profit_trail"
                and st_val is not None
                and st_dir == desired_dir
                and ((sig_type == "CE" and st_val > c0) or (sig_type == "PE" and st_val < c0))
            ):
                profit_trail_armed = True

            # Check Spot C0 SL where active
            if sl_mode in {"spot_c0", "st5_and_c0", "st5_profit_trail"}:
                c0_hit = (sig_type == "CE" and bar.close <= c0) or (sig_type == "PE" and bar.close >= c0)
                if c0_hit:
                    exit_px = max(0.5, o_close - EXIT_SLIPPAGE_PTS)
                    exit_time_str = bar.timestamp.strftime("%H:%M")
                    spot_out = bar.close
                    exit_reason = "SPOT_C0_SL"
                    break

            # Check Supertrend SL & Trailing SL where active
            if sl_mode in {"st5_close", "st5_and_c0", "st5_10_4", "st15_close"} or (
                sl_mode == "st5_profit_trail" and profit_trail_armed
            ):
                if st_val is not None and st_dir != 0 and st_was_aligned_at_entry:
                    st_crossed = (
                        (sig_type == "CE" and (bar.close < st_val or st_dir == -1))
                        or (sig_type == "PE" and (bar.close > st_val or st_dir == 1))
                    )
                    if st_crossed:
                        exit_px = max(0.5, o_close - EXIT_SLIPPAGE_PTS)
                        exit_time_str = bar.timestamp.strftime("%H:%M")
                        spot_out = bar.close
                        exit_reason = "SUPERTREND_TRAIL" if exit_px > p0 else "SUPERTREND_SL"
                        break
            elif sl_mode == "st5_wick" and st_val is not None and st_dir != 0 and st_was_aligned_at_entry:
                touched_or_flipped = (
                    (sig_type == "CE" and (bar.low <= st_val or st_dir == -1))
                    or (sig_type == "PE" and (bar.high >= st_val or st_dir == 1))
                )
                if touched_or_flipped:
                    spot_trig = min(max(st_val, bar.low), bar.high)
                    o_trig = bs_option_price(spot_trig, strike, t_yr, sigma, sig_type)
                    exit_px = max(0.5, o_trig - EXIT_SLIPPAGE_PTS)
                    exit_time_str = bar.timestamp.strftime("%H:%M")
                    spot_out = spot_trig
                    exit_reason = "SUPERTREND_TRAIL" if exit_px > p0 else "SUPERTREND_SL"
                    break

            if bar.timestamp.time() >= SQUAREOFF_TIME:
                exit_px = o_close
                exit_time_str = bar.timestamp.strftime("%H:%M")
                spot_out = bar.close
                exit_reason = "EOD_SQUAREOFF"
                break
        else:
            if subsequent:
                last_bar = subsequent[-1]
                vix_val = vix_map.get(last_bar.timestamp, last_vix)
                sigma = max(0.09, (vix_val / 100.0) * iv_mult)
                t_yr = _time_to_expiry_years(last_bar.timestamp, expiry)
                exit_px = bs_option_price(last_bar.close, strike, t_yr, sigma, sig_type)
                exit_time_str = last_bar.timestamp.strftime("%H:%M")
                spot_out = last_bar.close

        pts_gain = exit_px - p0
        gross_pnl = total_qty * pts_gain
        charges = calculate_transaction_charges(total_qty * p0, total_qty * exit_px)
        net_pnl = round(gross_pnl - charges, 2)

        trades.append(
            {
                "index_name": index_name,
                "date": d.isoformat(),
                "weekday": d.strftime("%a"),
                "c0_close": round(c0, 2),
                "upper_level": upper,
                "lower_level": lower,
                "st_entry": st0_val,
                "side": sig_type,
                "strike": strike,
                "tradingsymbol": tsym,
                "qty": total_qty,
                "vix": round(entry_vix, 2),
                "in_t": entry_bar.timestamp.strftime("%H:%M"),
                "out_t": exit_time_str,
                "spot_in": round(entry_bar.close, 2),
                "spot_out": round(spot_out, 2),
                "in_px": round(p0, 2),
                "out_px": round(exit_px, 2),
                "pts": round(pts_gain, 2),
                "gross": round(gross_pnl, 2),
                "charges": round(charges, 2),
                "net": net_pnl,
                "reason": exit_reason,
                "sort_ts": entry_bar.timestamp.isoformat(),
            }
        )

    return trades, valid_days


def _compute_capital_stats(trades: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Compute peak simultaneous margin, worst day, min & safe capital from trade intervals."""
    if not trades:
        return {
            "peak_simultaneous_margin": 0.0,
            "avg_margin": 0.0,
            "worst_day": 0.0,
            "worst_day_date": "",
            "overlap_days": 0,
        }
    margins = [float(t["qty"]) * float(t["in_px"]) for t in trades]
    by_day: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for t in trades:
        by_day[t["date"]].append(t)

    peak_sim = 0.0
    overlap_days = 0
    day_pnl: Dict[str, float] = {}
    for d, dr in by_day.items():
        day_pnl[d] = sum(float(x["net"]) for x in dr)
        if len(dr) > 1:
            events: List[Tuple[str, int, float]] = []
            for x in dr:
                m = float(x["qty"]) * float(x["in_px"])
                events.append((x["in_t"], 1, m))
                events.append((x["out_t"], -1, m))
            events.sort(key=lambda e: (e[0], -e[1]))
            cur = 0.0
            cnt = 0
            had_ov = False
            for _, typ, m in events:
                cur += typ * m
                cnt += typ
                if cnt > 1:
                    had_ov = True
                peak_sim = max(peak_sim, cur)
            if had_ov:
                overlap_days += 1
        else:
            peak_sim = max(peak_sim, float(dr[0]["qty"]) * float(dr[0]["in_px"]))

    worst_d, worst_v = min(day_pnl.items(), key=lambda item: item[1])
    return {
        "peak_simultaneous_margin": round(peak_sim, 2),
        "avg_margin": round(sum(margins) / len(margins), 2),
        "worst_day": round(worst_v, 2),
        "worst_day_date": worst_d,
        "overlap_days": overlap_days,
    }


def _compute_metrics(trades: List[Dict[str, Any]], total_days: int, lots: int = DEFAULT_LOTS) -> Dict[str, Any]:
    count = len(trades)
    wins = [t for t in trades if t["net"] > 0]
    losses = [t for t in trades if t["net"] <= 0]
    gross_pnl = sum(t["gross"] for t in trades)
    charges = sum(t["charges"] for t in trades)
    net_pnl = sum(t["net"] for t in trades)
    win_rate = round((len(wins) / count) * 100.0, 2) if count else 0.0
    sum_win = sum(t["net"] for t in wins)
    sum_loss = abs(sum(t["net"] for t in losses))
    profit_factor = round(sum_win / sum_loss, 2) if sum_loss > 0 else (99.99 if sum_win > 0 else 0.0)
    avg_win = round(sum_win / len(wins), 2) if wins else 0.0
    avg_loss = round(-sum_loss / len(losses), 2) if losses else 0.0

    cum = 0.0
    peak = 0.0
    max_dd = 0.0
    for t in trades:
        cum += t["net"]
        peak = max(peak, cum)
        max_dd = min(max_dd, cum - peak)
    ret_dd = round(net_pnl / abs(max_dd), 2) if max_dd < 0 else (99.99 if net_pnl > 0 else 0.0)
    cap_stats = _compute_capital_stats(trades)
    dd_abs = abs(max_dd)
    min_cap = round(cap_stats["peak_simultaneous_margin"] + dd_abs, 2)
    safe_cap = round(cap_stats["peak_simultaneous_margin"] + 1.5 * dd_abs, 2)
    roi_safe = round((net_pnl / safe_cap) * 100.0, 1) if safe_cap > 0 else 0.0

    h1_net = round(sum(t["net"] for t in trades if t["date"] < "2026-05-15"), 2)
    h2_net = round(sum(t["net"] for t in trades if t["date"] >= "2026-05-15"), 2)

    reasons: Dict[str, int] = defaultdict(int)
    ce_cnt = sum(1 for t in trades if t["side"] == "CE")
    pe_cnt = sum(1 for t in trades if t["side"] == "PE")
    for t in trades:
        reasons[t["reason"]] += 1

    monthly: Dict[str, Dict[str, Any]] = {}
    for t in trades:
        ym = t["date"][:7]
        if ym not in monthly:
            monthly[ym] = {"trades": 0, "wins": 0, "net": 0.0}
        monthly[ym]["trades"] += 1
        if t["net"] > 0:
            monthly[ym]["wins"] += 1
        monthly[ym]["net"] = round(monthly[ym]["net"] + t["net"], 2)

    return {
        "trading_days": total_days,
        "triggered_trades": count,
        "ce_trades": ce_cnt,
        "pe_trades": pe_cnt,
        "wins": len(wins),
        "losses": len(losses),
        "win_rate_pct": win_rate,
        "gross_pnl": round(gross_pnl, 2),
        "charges": round(charges, 2),
        "net_pnl": round(net_pnl, 2),
        "net_pnl_1lot": round(net_pnl / lots, 2),
        "profit_factor": profit_factor,
        "avg_win": avg_win,
        "avg_loss": avg_loss,
        "max_drawdown": round(max_dd, 2),
        "return_to_dd": ret_dd,
        "h1_net": h1_net,
        "h2_net": h2_net,
        "best_trade": max((t["net"] for t in trades), default=0.0),
        "worst_trade": min((t["net"] for t in trades), default=0.0),
        "peak_margin": cap_stats["peak_simultaneous_margin"],
        "avg_margin": cap_stats["avg_margin"],
        "worst_day": cap_stats["worst_day"],
        "worst_day_date": cap_stats["worst_day_date"],
        "min_capital": min_cap,
        "safe_capital": safe_cap,
        "roi_safe_pct": roi_safe,
        "exit_reasons": dict(sorted(reasons.items())),
        "monthly": dict(sorted(monthly.items())),
    }


def run_portfolio_daily_cap_backtest(
    indices: Sequence[str],
    lots: int,
    daily_loss_cap: float,
    candles_by_idx: Dict[str, List[Candle]],
    st10_4_by_idx: Dict[str, Dict[datetime, Tuple[Optional[float], int]]],
    vix_map: Dict[datetime, float],
    pct_mult: float = PCT_MULT,
    cutoff: time = time(14, 0, 0),
    min_vix: float = 12.0,
    be_after_time: Optional[time] = time(12, 0, 0),
    be_trigger_mtm: float = 5000.0,
    be_lock_mtm: float = 300.0,
    index_weekday_band_pct: Optional[Dict[str, Dict[str, float]]] = None,
    squareoff_time: time = SQUAREOFF_TIME,
    profit_lock_tiers: Optional[Sequence[Tuple[float, float]]] = None,
    per_index_loss_caps: Optional[Dict[str, float]] = None,
    allowed_weekdays_by_idx: Optional[Dict[str, set[str]]] = None,
    combined_profit_lock_start: float = 0.0,
    combined_profit_lock_step: float = 4000.0,
    combined_profit_lock_ratio: float = 0.50,
    real_option_bars: Optional[Dict[Tuple[Any, ...], Tuple[float, float, float, float]]] = None,
    itm_offsets_by_idx: Optional[Dict[str, int]] = None,
    roll_0dte_to_next_expiry: bool = False,
    atm_on_0dte_roll: bool = True,
) -> Tuple[List[Dict[str, Any]], int]:
    """Simulate synchronous bar-by-bar 5m ST(10,4) + Option 1 Profit Lock with per-index or portfolio caps."""
    holidays = set(NSE_HOLIDAYS_2026)

    def _lookup_real_bar(
        idx_k: str,
        exp_d: date,
        strike_i: int,
        side_s: str,
        bar_ts: datetime,
    ) -> Optional[Tuple[float, float, float, float]]:
        if not real_option_bars:
            return None
        ts_ist = bar_ts.astimezone(IST) if bar_ts.tzinfo is not None else IST.localize(bar_ts)
        return (
            real_option_bars.get((idx_k, exp_d, strike_i, side_s, ts_ist))
            or real_option_bars.get((idx_k, None, strike_i, side_s, ts_ist))
            or real_option_bars.get((idx_k, exp_d, strike_i, side_s, bar_ts))
            or real_option_bars.get((idx_k, None, strike_i, side_s, bar_ts))
        )
    by_day_idx: Dict[str, Dict[date, Dict[datetime, Candle]]] = {}
    all_days: set[date] = set()
    for idx in indices:
        dmap: Dict[date, Dict[datetime, Candle]] = defaultdict(dict)
        for c in candles_by_idx[idx]:
            d = c.timestamp.date()
            if d.weekday() < 5:
                dmap[d][c.timestamp] = c
                all_days.add(d)
        by_day_idx[idx] = dmap

    trades: List[Dict[str, Any]] = []
    valid_days = 0

    for d in sorted(all_days):
        levels: Dict[str, Tuple[float, float, float, float]] = {}
        day_ts: set[datetime] = set()
        wd_code = d.strftime("%a")
        for idx in indices:
            bars = by_day_idx[idx].get(d, {})
            day_ts.update(bars.keys())
            c0_bars = [b for ts, b in bars.items() if ts.time() == time(9, 15, 0)]
            if c0_bars:
                c0 = float(c0_bars[0].close)
                eff_pct_mult = pct_mult
                if index_weekday_band_pct:
                    ov = (index_weekday_band_pct.get(idx) or {}).get(wd_code)
                    if ov is not None and float(ov) > 0:
                        eff_pct_mult = float(ov) / 100.0
                band = c0 * eff_pct_mult
                levels[idx] = (c0, round(c0 + band, 2), round(c0 - band, 2), round(eff_pct_mult * 100.0, 4))
        if not levels:
            continue
        valid_days += 1

        open_pos: Dict[str, Dict[str, Any]] = {}
        traded_today: set[str] = set()
        last_bar: Dict[str, Candle] = {}
        realized_net_today = 0.0
        realized_gross_today = 0.0
        realized_gross_by_idx: Dict[str, float] = defaultdict(float)
        combined_peak_mtm = 0.0
        halted_today = False
        expiry_by_idx = {
            idx: get_target_expiry(
                idx,
                ref_date=d,
                holidays=holidays,
                roll_0dte_to_next=bool(roll_0dte_to_next_expiry),
            )
            for idx in indices
        }
        rolled_0dte_by_idx = {
            idx: (
                bool(roll_0dte_to_next_expiry)
                and get_target_expiry(idx, ref_date=d, holidays=holidays, roll_0dte_to_next=False) == d
            )
            for idx in indices
        }

        def _append_closed(idx_k: str, pos_d: Dict[str, Any], ts_out: datetime, spot_out: float, exit_px: float, reason_s: str) -> float:
            nonlocal realized_net_today, realized_gross_today
            pts_v = exit_px - pos_d["p0"]
            gross_v = pos_d["qty"] * pts_v
            chg_v = calculate_transaction_charges(pos_d["qty"] * pos_d["p0"], pos_d["qty"] * exit_px)
            net_v = round(gross_v - chg_v, 2)
            realized_net_today += net_v
            realized_gross_today += gross_v
            realized_gross_by_idx[idx_k] += gross_v
            rb_cnt = int(pos_d.get("real_bars", 0))
            bb_cnt = int(pos_d.get("bs_bars", 0))
            px_src = (
                "REAL_OPTION"
                if (rb_cnt > 0 and bb_cnt == 0)
                else ("HYBRID" if rb_cnt > 0 else "BS_MODEL")
            )
            trades.append(
                {
                    **pos_d["base"],
                    "out_t": ts_out.strftime("%H:%M"),
                    "spot_out": round(spot_out, 2),
                    "out_px": round(exit_px, 2),
                    "pts": round(pts_v, 2),
                    "gross": round(gross_v, 2),
                    "charges": round(chg_v, 2),
                    "net": net_v,
                    "reason": reason_s,
                    "price_source": px_src,
                }
            )
            return net_v

        for ts in sorted(day_ts):
            for idx in indices:
                b = by_day_idx[idx].get(d, {}).get(ts)
                if b is not None:
                    last_bar[idx] = b

            # Step A: Evaluate open positions, Combined Stepped Lock, & Daily Loss Cap
            if open_pos:
                quotes: Dict[str, Tuple[float, float, float, Candle]] = {}
                for idx, pos in open_pos.items():
                    bar = last_bar[idx]
                    v_val = vix_map.get(ts, pos["last_vix"])
                    pos["last_vix"] = v_val
                    sig = pos["side"]
                    real_bar = _lookup_real_bar(idx, expiry_by_idx[idx], int(pos["strike"]), sig, ts)
                    if real_bar is not None:
                        _r_op, r_hi, r_lo, r_cl = real_bar
                        o_close = max(0.5, float(r_cl))
                        o_low = max(0.5, float(r_lo))
                        o_high = max(o_low, float(r_hi))
                        pos["real_bars"] = int(pos.get("real_bars", 0)) + 1
                    else:
                        iv_mult = 1.12 if idx == "BANKNIFTY" else 1.0
                        sg = max(0.09, (v_val / 100.0) * iv_mult)
                        ty = _time_to_expiry_years(ts, expiry_by_idx[idx])
                        o_close = bs_option_price(bar.close, pos["strike"], ty, sg, sig)
                        o_low = bs_option_price(bar.low if sig == "CE" else bar.high, pos["strike"], ty, sg, sig)
                        o_high = bs_option_price(bar.high if sig == "CE" else bar.low, pos["strike"], ty, sg, sig)
                        pos["bs_bars"] = int(pos.get("bs_bars", 0)) + 1
                    quotes[idx] = (o_close, o_low, o_high, bar)

                # Step A1: Combined Portfolio MTM Stepped Profit Lock (e.g. 8k->4k, 12k->6k, 16k->8k)
                if combined_profit_lock_start > 0.0:
                    comb_best = realized_gross_today + sum(
                        open_pos[idx]["qty"] * (quotes[idx][2] - open_pos[idx]["p0"])
                        for idx in open_pos
                    )
                    comb_worst = realized_gross_today + sum(
                        open_pos[idx]["qty"] * (quotes[idx][1] - open_pos[idx]["p0"])
                        for idx in open_pos
                    )
                    comb_close = realized_gross_today + sum(
                        open_pos[idx]["qty"] * (quotes[idx][0] - open_pos[idx]["p0"])
                        for idx in open_pos
                    )
                    _, prior_floor = compute_combined_profit_lock(
                        combined_peak_mtm,
                        start_mtm=combined_profit_lock_start,
                        step_mtm=combined_profit_lock_step,
                        ratio=combined_profit_lock_ratio,
                    )
                    combined_peak_mtm = max(combined_peak_mtm, comb_best)
                    _, new_floor = compute_combined_profit_lock(
                        combined_peak_mtm,
                        start_mtm=combined_profit_lock_start,
                        step_mtm=combined_profit_lock_step,
                        ratio=combined_profit_lock_ratio,
                    )
                    hit_prior = prior_floor is not None and comb_worst <= prior_floor
                    hit_midbar = prior_floor is None and new_floor is not None and comb_close <= new_floor
                    if hit_prior or hit_midbar:
                        target_floor = float(prior_floor if hit_prior else new_floor)
                        open_close_pnl = comb_close - realized_gross_today
                        frac = 0.0
                        if hit_prior and (comb_close - comb_worst) > 0:
                            frac = max(0.0, min(1.0, (target_floor - comb_worst) / (comb_best - comb_worst + 1e-9)))
                        for idx in list(open_pos.keys()):
                            pos = open_pos[idx]
                            o_close, o_low, o_high, bar = quotes[idx]
                            if hit_prior:
                                raw_exit = o_low + frac * (o_high - o_low)
                                raw_exit = min(max(raw_exit, max(0.5, o_low)), max(0.5, o_high))
                            else:
                                raw_exit = o_close
                            exit_px = max(0.5, raw_exit - EXIT_SLIPPAGE_PTS)
                            _append_closed(idx, pos, ts, bar.close, exit_px, "COMBINED_PROFIT_LOCK")
                        open_pos.clear()
                        halted_today = True
                        continue

                if per_index_loss_caps is not None:
                    for idx in list(open_pos.keys()):
                        idx_cap = float(per_index_loss_caps.get(idx, 0.0) or 0.0)
                        if idx_cap <= 0.0:
                            continue
                        pos = open_pos[idx]
                        o_close, o_low, o_high, bar = quotes[idx]
                        worst_idx_mtm = realized_gross_by_idx[idx] + pos["qty"] * (o_low - pos["p0"])
                        if worst_idx_mtm <= -idx_cap:
                            target_open = -idx_cap - realized_gross_by_idx[idx]
                            raw_exit = pos["p0"] + (target_open / max(1, pos["qty"]))
                            raw_exit = min(max(raw_exit, max(0.5, o_low)), max(0.5, o_high))
                            exit_px = max(0.5, raw_exit - EXIT_SLIPPAGE_PTS)
                            _append_closed(idx, pos, ts, bar.close, exit_px, "DAILY_LOSS_CAP")
                            del open_pos[idx]
                else:
                    worst_open_pnl = sum(open_pos[idx]["qty"] * (quotes[idx][1] - open_pos[idx]["p0"]) for idx in open_pos)
                    if daily_loss_cap > 0 and (realized_net_today + worst_open_pnl) <= -daily_loss_cap:
                        rem_budget = -daily_loss_cap - realized_net_today
                        frac = (rem_budget / worst_open_pnl) if (worst_open_pnl < 0 and rem_budget <= 0) else 0.0
                        frac = max(0.0, min(1.0, frac))
                        for idx in list(open_pos.keys()):
                            pos = open_pos[idx]
                            o_close, o_low, o_high, bar = quotes[idx]
                            if worst_open_pnl < 0 and rem_budget <= 0:
                                raw_exit = pos["p0"] + frac * (o_low - pos["p0"])
                                raw_exit = min(max(raw_exit, max(0.5, o_low)), max(0.5, o_high))
                            else:
                                raw_exit = o_close
                            exit_px = max(0.5, raw_exit - EXIT_SLIPPAGE_PTS)
                            _append_closed(idx, pos, ts, bar.close, exit_px, "DAILY_LOSS_CAP")
                        open_pos.clear()
                        halted_today = True
                        continue

                scale_lots = lots / 2.0
                eff_tiers: List[Tuple[float, float]] = []
                if profit_lock_tiers:
                    eff_tiers = sorted(
                        [(float(t) * lots, float(l) * lots) for t, l in profit_lock_tiers if float(t) > 0],
                        key=lambda x: x[0],
                    )
                else:
                    eff_be_trig = float(be_trigger_mtm or 0.0) * scale_lots
                    eff_be_lock = float(be_lock_mtm or 0.0) * scale_lots
                    if eff_be_trig > 0:
                        eff_tiers = [(eff_be_trig, eff_be_lock)]

                for idx in list(open_pos.keys()):
                    pos = open_pos[idx]
                    o_close, o_low, o_high, bar = quotes[idx]
                    prev_peak = float(pos.get("peak_mtm", 0.0))
                    best_mtm = pos["qty"] * (o_high - pos["p0"])
                    worst_mtm = pos["qty"] * (o_low - pos["p0"])
                    pos["peak_mtm"] = max(prev_peak, best_mtm)

                    st_val, st_dir = st10_4_by_idx[idx].get(ts, (None, 0))
                    if st_dir == pos["desired_dir"]:
                        pos["st_aligned"] = True

                    exit_reason: Optional[str] = None
                    exit_px = o_close

                    if eff_tiers and be_after_time is not None and ts.time() >= be_after_time:
                        matched_lock: Optional[float] = None
                        for t_trig, t_lock in eff_tiers:
                            if prev_peak >= t_trig:
                                matched_lock = t_lock
                        if matched_lock is not None and worst_mtm <= matched_lock:
                            raw_exit = pos["p0"] + (matched_lock / max(1, pos["qty"]))
                            raw_exit = min(max(raw_exit, max(0.5, o_low)), max(0.5, o_high))
                            exit_px = max(0.5, raw_exit - EXIT_SLIPPAGE_PTS)
                            exit_reason = "BE_PROFIT_LOCK"

                    if exit_reason is None and st_val is not None and st_dir != 0 and pos["st_aligned"]:
                        st_crossed = (
                            (pos["side"] == "CE" and (bar.close < st_val or st_dir == -1))
                            or (pos["side"] == "PE" and (bar.close > st_val or st_dir == 1))
                        )
                        if st_crossed:
                            exit_px = max(0.5, o_close - EXIT_SLIPPAGE_PTS)
                            exit_reason = "SUPERTREND_TRAIL" if exit_px > pos["p0"] else "SUPERTREND_SL"
                    if exit_reason is None and ts.time() >= squareoff_time:
                        exit_px = o_close
                        exit_reason = "EOD_SQUAREOFF"

                    if exit_reason is not None:
                        _append_closed(idx, pos, ts, bar.close, exit_px, exit_reason)
                        del open_pos[idx]

                if per_index_loss_caps is None and daily_loss_cap > 0 and realized_net_today <= -daily_loss_cap:
                    halted_today = True
                    for idx in list(open_pos.keys()):
                        pos = open_pos[idx]
                        o_close, _o_low, _o_high, bar = quotes[idx]
                        exit_px = max(0.5, o_close - EXIT_SLIPPAGE_PTS)
                        _append_closed(idx, pos, ts, bar.close, exit_px, "DAILY_LOSS_CAP")
                    open_pos.clear()
                    continue

            # Step B: Check new entries (09:20 - 14:00 IST, VIX >= 12)
            if not halted_today and ENTRY_START <= ts.time() <= cutoff:
                for idx in indices:
                    if allowed_weekdays_by_idx is not None and wd_code not in allowed_weekdays_by_idx.get(idx, set()):
                        continue
                    if idx in open_pos or idx in traded_today or idx not in levels:
                        continue
                    bar = by_day_idx[idx].get(d, {}).get(ts)
                    if bar is None:
                        continue
                    vix_val = vix_map.get(ts, 14.5)
                    if vix_val < min_vix:
                        continue
                    c0, upper, lower, eff_band_pct = levels[idx]
                    sig = "CE" if bar.close > upper else ("PE" if bar.close < lower else None)
                    if sig is None:
                        continue

                    spec = BACKTEST_INDEX_SPECS[idx]
                    qty = spec.lot_size * lots
                    itm_off = max(0, int((itm_offsets_by_idx or {}).get(idx, 0) or 0))
                    if atm_on_0dte_roll and rolled_0dte_by_idx.get(idx, False):
                        itm_off = 0
                    strike = compute_itm_strike(bar.close, spec.strike_step, sig, itm_offset_pts=itm_off)
                    real_in = _lookup_real_bar(idx, expiry_by_idx[idx], strike, sig, ts)
                    if real_in is not None:
                        p0 = max(0.5, float(real_in[3])) + ENTRY_SLIPPAGE_PTS
                        in_real_cnt, in_bs_cnt = 1, 0
                    else:
                        iv_mult = 1.12 if idx == "BANKNIFTY" else 1.0
                        sigma0 = max(0.09, (vix_val / 100.0) * iv_mult)
                        t0 = _time_to_expiry_years(ts, expiry_by_idx[idx])
                        p0 = bs_option_price(bar.close, strike, t0, sigma0, sig) + ENTRY_SLIPPAGE_PTS
                        in_real_cnt, in_bs_cnt = 0, 1
                    tsym = format_shoonya_option_symbol(idx, expiry_by_idx[idx], sig, strike)
                    st0_val, st0_dir = st10_4_by_idx[idx].get(ts, (None, 0))
                    desired_dir = 1 if sig == "CE" else -1
                    open_pos[idx] = {
                        "side": sig,
                        "desired_dir": desired_dir,
                        "st_aligned": (st0_dir == desired_dir),
                        "strike": strike,
                        "qty": qty,
                        "p0": p0,
                        "peak_mtm": 0.0,
                        "last_vix": vix_val,
                        "real_bars": in_real_cnt,
                        "bs_bars": in_bs_cnt,
                        "base": {
                            "index_name": idx,
                            "date": d.isoformat(),
                            "weekday": d.strftime("%a"),
                            "c0_close": round(c0, 2),
                            "band_pct": eff_band_pct,
                            "upper_level": upper,
                            "lower_level": lower,
                            "st_entry": st0_val,
                            "side": sig,
                            "strike": strike,
                            "tradingsymbol": tsym,
                            "qty": qty,
                            "vix": round(vix_val, 2),
                            "in_t": ts.strftime("%H:%M"),
                            "spot_in": round(bar.close, 2),
                            "in_px": round(p0, 2),
                            "sort_ts": ts.isoformat(),
                        },
                    }
                    traded_today.add(idx)

        # Safety flush at end of day if last bar was earlier than 15:15 (e.g. Muhurat/half day)
        for idx, pos in list(open_pos.items()):
            bar = last_bar[idx]
            ts_last = bar.timestamp
            real_out = _lookup_real_bar(idx, expiry_by_idx[idx], int(pos["strike"]), pos["side"], ts_last)
            if real_out is not None:
                exit_px = max(0.5, float(real_out[3]))
                pos["real_bars"] = int(pos.get("real_bars", 0)) + 1
            else:
                v_val = vix_map.get(ts_last, pos["last_vix"])
                iv_mult = 1.12 if idx == "BANKNIFTY" else 1.0
                sg = max(0.09, (v_val / 100.0) * iv_mult)
                ty = _time_to_expiry_years(ts_last, expiry_by_idx[idx])
                exit_px = bs_option_price(bar.close, pos["strike"], ty, sg, pos["side"])
                pos["bs_bars"] = int(pos.get("bs_bars", 0)) + 1
            pts = exit_px - pos["p0"]
            gross = pos["qty"] * pts
            chg = calculate_transaction_charges(pos["qty"] * pos["p0"], pos["qty"] * exit_px)
            net = round(gross - chg, 2)
            rb_cnt = int(pos.get("real_bars", 0))
            bb_cnt = int(pos.get("bs_bars", 0))
            px_src = "REAL_OPTION" if (rb_cnt > 0 and bb_cnt == 0) else ("HYBRID" if rb_cnt > 0 else "BS_MODEL")
            trades.append(
                {
                    **pos["base"],
                    "out_t": ts_last.strftime("%H:%M"),
                    "spot_out": round(bar.close, 2),
                    "out_px": round(exit_px, 2),
                    "pts": round(pts, 2),
                    "gross": round(gross, 2),
                    "charges": round(chg, 2),
                    "net": net,
                    "reason": "EOD_SQUAREOFF",
                    "price_source": px_src,
                }
            )
        open_pos.clear()

    return sorted(trades, key=lambda r: (r["sort_ts"], r["index_name"])), valid_days


def _write_csv(path: Path, rows: List[Dict[str, Any]]) -> None:
    if not rows:
        return
    cols = [k for k in rows[0].keys() if k != "sort_ts"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=cols)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row[k] for k in cols})


def run_backtest() -> Dict[str, Any]:
    nf_candles = load_candles_from_cache("NIFTY")
    bnf_candles = load_candles_from_cache("BANKNIFTY")
    vix_map = load_vix_map()

    nf_st = {
        "5m_10_3": _build_supertrend_series(nf_candles, period=10, multiplier=3.0),
        "5m_10_4": _build_supertrend_series(nf_candles, period=10, multiplier=4.0),
        "15m_10_3": _build_15m_supertrend_series(nf_candles, period=10, multiplier=3.0),
    }
    bnf_st = {
        "5m_10_3": _build_supertrend_series(bnf_candles, period=10, multiplier=3.0),
        "5m_10_4": _build_supertrend_series(bnf_candles, period=10, multiplier=4.0),
        "15m_10_3": _build_15m_supertrend_series(bnf_candles, period=10, multiplier=3.0),
    }

    modes = (
        ("spot_c0", "Spot C0 SL -> 15:15 EOD"),
        ("st5_close", "5m ST(10,3) Close SL & Trail"),
        ("st5_wick", "5m ST(10,3) Wick SL & Trail"),
        ("st5_and_c0", "Hybrid C0 SL + 5m ST(10,3) Trail"),
        ("st5_profit_trail", "C0 SL -> 5m ST Trail Past C0"),
        ("st5_10_4", "Wider 5m ST(10,4) Close SL & Trail"),
        ("st15_close", "15m ST(10,3) Close SL & Trail"),
    )

    nifty_results: Dict[str, Any] = {}
    banknifty_results: Dict[str, Any] = {}
    combined_results: Dict[str, Any] = {}
    raw_trades: Dict[str, Tuple[List[Dict[str, Any]], List[Dict[str, Any]], List[Dict[str, Any]]]] = {}

    for mode_key, label in modes:
        nf_t, nf_days = run_index_04011_backtest(
            "NIFTY",
            sl_mode=mode_key,
            preloaded_candles=nf_candles,
            preloaded_vix=vix_map,
            st_maps=nf_st,
        )
        bnf_t, bnf_days = run_index_04011_backtest(
            "BANKNIFTY",
            sl_mode=mode_key,
            preloaded_candles=bnf_candles,
            preloaded_vix=vix_map,
            st_maps=bnf_st,
        )
        comb_t = sorted(nf_t + bnf_t, key=lambda r: (r["sort_ts"], r["index_name"]))

        nifty_results[mode_key] = {"label": label, **_compute_metrics(nf_t, nf_days)}
        banknifty_results[mode_key] = {"label": label, **_compute_metrics(bnf_t, bnf_days)}
        combined_results[mode_key] = {"label": label, **_compute_metrics(comb_t, max(nf_days, bnf_days))}
        raw_trades[mode_key] = (nf_t, bnf_t, comb_t)

    out_dir = ROOT_DIR / "data" / "backtest"
    out_dir.mkdir(parents=True, exist_ok=True)
    # Keep baseline CSVs
    _write_csv(out_dir / "nifty_04011_backtest_trades.csv", raw_trades["spot_c0"][0])
    _write_csv(out_dir / "banknifty_04011_backtest_trades.csv", raw_trades["spot_c0"][1])
    _write_csv(out_dir / "nifty_banknifty_04011_combined_trades.csv", raw_trades["spot_c0"][2])
    # Export 5m Supertrend(10,3) close SL & Trail CSVs
    _write_csv(out_dir / "nifty_04011_st_trades.csv", raw_trades["st5_close"][0])
    _write_csv(out_dir / "banknifty_04011_st_trades.csv", raw_trades["st5_close"][1])
    _write_csv(out_dir / "nifty_banknifty_04011_st_combined_trades.csv", raw_trades["st5_close"][2])
    # Export Wider 5m Supertrend(10,4) close SL & Trail CSVs (best overall Profit + Low DD)
    _write_csv(out_dir / "nifty_04011_st10_4_trades.csv", raw_trades["st5_10_4"][0])
    _write_csv(out_dir / "banknifty_04011_st10_4_trades.csv", raw_trades["st5_10_4"][1])
    _write_csv(out_dir / "nifty_banknifty_04011_st10_4_combined_trades.csv", raw_trades["st5_10_4"][2])

    # Run synchronous Daily Loss Cap simulations on 5m ST(10,4) Close SL & Trail
    candles_by_idx = {"NIFTY": nf_candles, "BANKNIFTY": bnf_candles}
    st10_4_by_idx = {"NIFTY": nf_st["5m_10_4"], "BANKNIFTY": bnf_st["5m_10_4"]}
    cap_scenarios = (
        ("1L_NO_CAP_COMBINED", ["NIFTY", "BANKNIFTY"], 1, 0.0, "Combined 1-Lot (Uncapped)"),
        ("1L_5K_CAP_COMBINED", ["NIFTY", "BANKNIFTY"], 1, 5000.0, "Combined 1-Lot (Rs 5k/day Cap)"),
        ("1L_5K_CAP_NIFTY", ["NIFTY"], 1, 5000.0, "NIFTY Only 1-Lot (Rs 5k/day Cap)"),
        ("1L_5K_CAP_BANKNIFTY", ["BANKNIFTY"], 1, 5000.0, "BANKNIFTY Only 1-Lot (Rs 5k/day Cap)"),
        ("2L_NO_CAP_COMBINED", ["NIFTY", "BANKNIFTY"], 2, 0.0, "Combined 2-Lot (Uncapped)"),
        ("2L_10K_CAP_COMBINED", ["NIFTY", "BANKNIFTY"], 2, 10000.0, "Combined 2-Lot (Rs 10k/day Cap)"),
        ("2L_10K_CAP_NIFTY", ["NIFTY"], 2, 10000.0, "NIFTY Only 2-Lot (Rs 10k/day Cap)"),
        ("2L_10K_CAP_BANKNIFTY", ["BANKNIFTY"], 2, 10000.0, "BANKNIFTY Only 2-Lot (Rs 10k/day Cap)"),
    )
    daily_cap_results: Dict[str, Any] = {}
    daily_cap_trades: Dict[str, List[Dict[str, Any]]] = {}
    for c_key, idxs, lots_cnt, d_cap, lbl in cap_scenarios:
        c_trades, c_days = run_portfolio_daily_cap_backtest(
            indices=idxs,
            lots=lots_cnt,
            daily_loss_cap=d_cap,
            candles_by_idx=candles_by_idx,
            st10_4_by_idx=st10_4_by_idx,
            vix_map=vix_map,
        )
        m = _compute_metrics(c_trades, c_days, lots=lots_cnt)
        daily_cap_results[c_key] = {"label": lbl, "lots": lots_cnt, "daily_cap": d_cap, **m}
        daily_cap_trades[c_key] = c_trades

    _write_csv(out_dir / "nifty_banknifty_04011_st10_4_1lot_5kcap.csv", daily_cap_trades["1L_5K_CAP_COMBINED"])
    _write_csv(out_dir / "nifty_banknifty_04011_st10_4_2lot_10kcap.csv", daily_cap_trades["2L_10K_CAP_COMBINED"])
    _write_csv(out_dir / "nifty_04011_st10_4_2lot_10kcap.csv", daily_cap_trades["2L_10K_CAP_NIFTY"])

    nf_range = (
        f"{nf_candles[0].timestamp.date().isoformat()} to {nf_candles[-1].timestamp.date().isoformat()}"
        if nf_candles
        else "unknown"
    )
    bnf_range = (
        f"{bnf_candles[0].timestamp.date().isoformat()} to {bnf_candles[-1].timestamp.date().isoformat()}"
        if bnf_candles
        else "unknown"
    )

    summary = {
        "strategy": "09:15-09:20 Close +/- 0.4011% | Cutoff 14:00 | VIX >= 12 | ATM",
        "date_range": nf_range,
        "banknifty_date_range": bnf_range,
        "lots_simulated": DEFAULT_LOTS,
        "nifty": nifty_results,
        "banknifty": banknifty_results,
        "combined": combined_results,
        "daily_cap_st10_4": daily_cap_results,
    }
    with open(out_dir / "nifty_04011_summary.json", "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=2)
    return summary


def _print_table(title: str, results: Dict[str, Dict[str, Any]]) -> None:
    print(f"\n=== {title} ===")
    print("-" * 116)
    print(
        f"{'Mode':<34} {'Trg':>4} {'Win%':>6} {'PF':>5} {'Net(2L)':>10} {'Net(1L)':>9} "
        f"{'MaxDD':>9} {'R/DD':>5} {'H1':>9} {'H2':>9} | Exit Reasons"
    )
    print("-" * 116)
    for m_key, m in results.items():
        ex = ", ".join(f"{k}:{v}" for k, v in m["exit_reasons"].items())
        print(
            f"{m['label']:<34} {m['triggered_trades']:>4} {m['win_rate_pct']:>5.1f}% "
            f"{m['profit_factor']:>5.2f} {m['net_pnl']:>10,.0f} {m['net_pnl_1lot']:>9,.0f} "
            f"{m['max_drawdown']:>9,.0f} {m['return_to_dd']:>5.2f} "
            f"{m['h1_net']:>9,.0f} {m['h2_net']:>9,.0f} | {ex}"
        )


def main() -> None:
    summary = run_backtest()
    print(f"Strategy : {summary['strategy']}")
    print(f"Window   : {summary['date_range']} | 2 lots each (NIFTY=130 qty, BANKNIFTY=60 qty)")
    _print_table("NIFTY (ATM)", summary["nifty"])
    _print_table("BANKNIFTY (ATM)", summary["banknifty"])
    _print_table("COMBINED PORTFOLIO (NIFTY + BANKNIFTY)", summary["combined"])

    print("\n=== 5m ST(10,4) DAILY LOSS CAP COMPARISON (1-LOT @ 5k CAP vs 2-LOT @ 10k CAP) ===")
    print("-" * 124)
    print(
        f"{'Scenario':<33} {'Trg':>4} {'Win%':>6} {'PF':>5} {'Net PnL':>10} {'MaxDD':>9} "
        f"{'WorstDay':>9} {'R/DD':>5} {'PkMarg':>9} {'SafeCap':>9} {'ROI%':>6} | Exit Reasons"
    )
    print("-" * 124)
    for _k, m in summary["daily_cap_st10_4"].items():
        ex = ", ".join(f"{k}:{v}" for k, v in m["exit_reasons"].items())
        print(
            f"{m['label']:<33} {m['triggered_trades']:>4} {m['win_rate_pct']:>5.1f}% "
            f"{m['profit_factor']:>5.2f} {m['net_pnl']:>10,.0f} {m['max_drawdown']:>9,.0f} "
            f"{m['worst_day']:>9,.0f} {m['return_to_dd']:>5.2f} {m['peak_margin']:>9,.0f} "
            f"{m['safe_capital']:>9,.0f} {m['roi_safe_pct']:>5.1f}% | {ex}"
        )


if __name__ == "__main__":
    main()
