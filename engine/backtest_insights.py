"""On-the-fly Finvasia market data loader, strategy backtest dispatcher, and insights analytics."""

from __future__ import annotations

import json
import os
import threading
import time as time_mod
import urllib.request
from collections import defaultdict
from datetime import date, datetime, time, timedelta
from typing import Any, Dict, List, Optional, Sequence, Tuple

from broker.shoonya_client import CompatibleNorenApi, ShoonyaClient
from config.settings import (
    BACKTEST_INDEX_SPECS,
    DEFAULT_INDEX_WEEKDAY_BAND_PCT,
    DEFAULT_INDEX_WEEKDAYS,
    DEFAULT_PROFIT_LOCK_TIERS_STR,
    INDIA_VIX_EXCHANGE,
    INDIA_VIX_TOKEN,
    INDEX_SPECS,
    IST,
    WEEKDAY_CODES,
    normalize_weekday_band_pct,
    normalize_weekdays,
    parse_profit_lock_tiers,
)
from scripts.backtest_orb import Candle, parse_shoonya_candle_row

_MEMORY_CACHE_LOCK = threading.Lock()
_MEMORY_CANDLE_CACHE: Dict[Tuple[Any, ...], Tuple[float, Any]] = {}
_CACHE_TTL_SECONDS = 900.0

_WEEKDAY_NAMES = (
    "Monday",
    "Tuesday",
    "Wednesday",
    "Thursday",
    "Friday",
    "Saturday",
    "Sunday",
)

_YAHOO_SYMBOLS = {
    "NIFTY": "%5ENSEI",
    "BANKNIFTY": "%5ENSEBANK",
    "SENSEX": "%5EBSESN",
    "INDIAVIX": "%5EINDIAVIX",
}


def _resolve_bse_sensex_token(client: Any) -> str:
    """Resolve BSE SENSEX spot index token via Shoonya GetIndexList."""
    api = getattr(client, "api", None)
    post_fn = getattr(api, "_post", None)
    if not callable(post_fn):
        return ""
    try:
        uid = getattr(api, "username", "") or getattr(getattr(client, "settings", None), "shoonya_user_id", "")
        resp = post_fn("GetIndexList", {"uid": uid, "exch": "BSE"})
        if isinstance(resp, dict):
            vals = resp.get("values") or []
            for exact in (True, False):
                for row in vals:
                    name = str(row.get("idxname", "")).strip().upper()
                    matched = (name == "SENSEX") if exact else ("SENSEX" in name and "50" not in name)
                    if matched:
                        tok = str(row.get("token", "")).strip()
                        if tok:
                            return tok
    except Exception:
        return ""
    return ""


def clear_in_memory_cache() -> None:
    """Clear the in-memory on-the-fly market candle cache."""
    with _MEMORY_CACHE_LOCK:
        _MEMORY_CANDLE_CACHE.clear()


def _parse_hhmm(value: Any, fallback: time) -> time:
    if isinstance(value, time):
        return value
    raw = str(value or "").strip()
    if not raw:
        return fallback
    parts = raw.split(":")
    try:
        return time(int(parts[0]), int(parts[1]), int(parts[2]) if len(parts) > 2 else 0)
    except Exception:
        return fallback


def _can_query_finvasia_tpseries(client: Optional[Any]) -> bool:
    """Return True if client can fetch historical candles from Finvasia Shoonya TPSeries."""
    if client is None:
        return False
    if "get_time_price_series" in getattr(client, "__dict__", {}) or (
        type(client).get_time_price_series is not ShoonyaClient.get_time_price_series
    ):
        return True
    api = getattr(client, "api", None)
    if api is None:
        return False
    if "get_time_price_series" in getattr(api, "__dict__", {}) or type(api) is not CompatibleNorenApi:
        return hasattr(api, "get_time_price_series")
    return bool(
        getattr(api, "susertoken", "")
        or getattr(api, "access_token", "")
        or getattr(api, "_quick_susertoken", "")
    )


def _fetch_finvasia_5m(
    client: Any,
    exchange: str,
    token: str,
    start_date: date,
    end_date: date,
    warmup_days: int = 14,
    chunk_days: int = 25,
) -> List[Candle]:
    """Fetch 5-minute candles in memory directly from Finvasia Shoonya TPSeries."""
    fetch_start = start_date - timedelta(days=warmup_days)
    all_by_ts: Dict[datetime, Candle] = {}
    cur = fetch_start
    while cur <= end_date:
        chunk_end = min(end_date, cur + timedelta(days=chunk_days - 1))
        st_dt = IST.localize(datetime.combine(cur, time(9, 0, 0)))
        et_dt = IST.localize(datetime.combine(chunk_end, time(15, 35, 0)))
        rows = client.get_time_price_series(
            exchange=exchange,
            token=token,
            starttime=int(st_dt.timestamp()),
            endtime=int(et_dt.timestamp()),
            intrv="5",
        )
        if not rows:
            time_mod.sleep(0.25)
            rows = client.get_time_price_series(
                exchange=exchange,
                token=token,
                starttime=int(st_dt.timestamp()),
                endtime=int(et_dt.timestamp()),
                intrv="5",
            )
        for row in rows or []:
            bar = parse_shoonya_candle_row(row)
            if bar is None:
                continue
            if time(9, 15) <= bar.timestamp.time() <= time(15, 30):
                all_by_ts[bar.timestamp] = bar
        cur = chunk_end + timedelta(days=1)
        if cur <= end_date:
            time_mod.sleep(0.1)
    return sorted(all_by_ts.values(), key=lambda x: x.timestamp)


def _fetch_yahoo_5m(symbol_key: str, start_date: date, end_date: date) -> List[Candle]:
    """Fallback public 5-minute loader (max ~60 calendar days) when offline from Finvasia."""
    sym = _YAHOO_SYMBOLS.get(symbol_key)
    if not sym:
        return []
    span_days = max(1, (end_date - start_date).days)
    y_range = "1mo" if span_days <= 28 else "60d"
    url = f"https://query1.finance.yahoo.com/v8/finance/chart/{sym}?interval=5m&range={y_range}"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    payload = json.loads(urllib.request.urlopen(req, timeout=20).read())
    res = (payload.get("chart", {}).get("result") or [None])[0]
    if not res:
        return []
    timestamps = res.get("timestamp") or []
    quote = (res.get("indicators", {}).get("quote") or [{}])[0]
    opens = quote.get("open") or []
    highs = quote.get("high") or []
    lows = quote.get("low") or []
    closes = quote.get("close") or []
    vols = quote.get("volume") or [0] * len(timestamps)
    out: Dict[datetime, Candle] = {}
    for ts_u, o, h, l, c, v in zip(timestamps, opens, highs, lows, closes, vols):
        if None in (o, h, l, c):
            continue
        dt_ist = datetime.fromtimestamp(int(ts_u), tz=IST)
        if time(9, 15) <= dt_ist.time() <= time(15, 25):
            out[dt_ist] = Candle(
                timestamp=dt_ist,
                open=round(float(o), 2),
                high=round(float(h), 2),
                low=round(float(l), 2),
                close=round(float(c), 2),
                volume=int(v or 0),
                is_closed=True,
            )
    return sorted(out.values(), key=lambda x: x.timestamp)


def _get_cached_or_fetch(
    key: Tuple[Any, ...],
    force_refresh: bool,
    loader: Any,
) -> Any:
    now_mono = time_mod.monotonic()
    if not force_refresh:
        with _MEMORY_CACHE_LOCK:
            hit = _MEMORY_CANDLE_CACHE.get(key)
            if hit and (now_mono - hit[0]) < _CACHE_TTL_SECONDS:
                return hit[1]
    val = loader()
    with _MEMORY_CACHE_LOCK:
        _MEMORY_CANDLE_CACHE[key] = (time_mod.monotonic(), val)
    return val


def _coverage_metadata(
    source: str,
    candles_by_index: Dict[str, List[Candle]],
    vix_map: Dict[datetime, float],
) -> Dict[str, Any]:
    all_starts: List[str] = []
    all_ends: List[str] = []
    bars_by_index: Dict[str, int] = {}
    for idx, c_list in candles_by_index.items():
        bars_by_index[idx] = len(c_list)
        if c_list:
            all_starts.append(c_list[0].timestamp.date().isoformat())
            all_ends.append(c_list[-1].timestamp.date().isoformat())
    return {
        "source": source,
        "bars_by_index": bars_by_index,
        "vix_bars": len(vix_map),
        "coverage_start": min(all_starts) if all_starts else "",
        "coverage_end": max(all_ends) if all_ends else "",
        "fetched_at": datetime.now(IST).isoformat(),
    }


def fetch_market_data_on_the_fly(
    client: Optional[Any],
    indices: Sequence[str],
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    lookback_days: Optional[int] = None,
    data_source: str = "AUTO",
    force_refresh: bool = False,
) -> Tuple[Dict[str, List[Candle]], Dict[datetime, float], Dict[str, Any]]:
    """Fetch 5-minute spot and India VIX candles on the fly without writing local files.

    Source priority under ``AUTO``:
    1. Live Finvasia Shoonya TPSeries when authenticated (or mocked in tests), cached in memory.
    2. Local historical cache via ``scripts.update_backtest_data`` (when present/monkeypatched).
    3. Yahoo Finance 5-minute feed (up to ~60d), cached in memory.
    """
    import scripts.update_backtest_data as ubd

    src_pref = str(data_source or "AUTO").strip().upper()
    if src_pref not in {"AUTO", "FINVASIA", "CACHE", "YAHOO"}:
        src_pref = "AUTO"

    eff_end = end_date or datetime.now(IST).date()
    eff_days = max(5, int(lookback_days or 365))
    eff_start = start_date or (eff_end - timedelta(days=eff_days))

    # 1. On-the-fly Finvasia Shoonya TPSeries
    if src_pref in {"AUTO", "FINVASIA"}:
        can_query = _can_query_finvasia_tpseries(client)
        if src_pref == "FINVASIA" and not can_query:
            raise RuntimeError("Finvasia Shoonya session is not authenticated for historical fetch.")
        if can_query:
            candles_by_idx: Dict[str, List[Candle]] = {}
            for idx in indices:
                spec = BACKTEST_INDEX_SPECS.get(idx)
                if not spec:
                    continue
                cache_key = ("FINVASIA", idx, eff_start.isoformat(), eff_end.isoformat())

                def _load_finvasia_idx(i_name: str = idx, s: Any = spec) -> List[Candle]:
                    rows = _fetch_finvasia_5m(client, s.spot_exchange, s.spot_token, eff_start, eff_end)
                    if not rows and i_name == "SENSEX":
                        alt_tok = _resolve_bse_sensex_token(client)
                        if alt_tok and alt_tok != str(s.spot_token):
                            rows = _fetch_finvasia_5m(client, s.spot_exchange, alt_tok, eff_start, eff_end)
                    return rows

                candles_by_idx[idx] = _get_cached_or_fetch(
                    cache_key,
                    force_refresh,
                    _load_finvasia_idx,
                )
            if any(candles_by_idx.values()):
                for miss_idx in list(candles_by_idx.keys()):
                    if not candles_by_idx[miss_idx] and src_pref == "AUTO":
                        try:
                            candles_by_idx[miss_idx] = ubd.load_candles_from_cache(miss_idx)
                        except FileNotFoundError:
                            candles_by_idx[miss_idx] = _get_cached_or_fetch(
                                ("YAHOO", miss_idx, eff_start.isoformat(), eff_end.isoformat()),
                                force_refresh,
                                lambda m=miss_idx: _fetch_yahoo_5m(m, eff_start, eff_end),
                            )
                vix_key = ("FINVASIA", "INDIAVIX", eff_start.isoformat(), eff_end.isoformat())
                vix_candles = _get_cached_or_fetch(
                    vix_key,
                    force_refresh,
                    lambda: _fetch_finvasia_5m(
                        client, INDIA_VIX_EXCHANGE, INDIA_VIX_TOKEN, eff_start, eff_end
                    ),
                )
                vix_map = {c.timestamp: float(c.close) for c in vix_candles if c.close > 0}
                return candles_by_idx, vix_map, _coverage_metadata("FINVASIA_LIVE", candles_by_idx, vix_map)
            if src_pref == "FINVASIA":
                raise RuntimeError("Finvasia Shoonya returned no 5m candles; verify broker login session.")

    # 2. Local cache / monkeypatched loader fallback (+ recent Yahoo top-up when eff_end is newer)
    if src_pref in {"AUTO", "CACHE"}:
        try:
            candles_by_idx = {idx: ubd.load_candles_from_cache(idx) for idx in indices}
            vix_map = ubd.load_vix_map()
            if any(candles_by_idx.values()):
                source_lbl = "LOCAL_CACHE"
                today_ist = datetime.now(IST).date()
                allow_topup = src_pref == "AUTO" and (
                    not os.getenv("PYTEST_CURRENT_TEST") or force_refresh or end_date is not None
                )
                if allow_topup and (today_ist - eff_end).days <= 58:
                    appended_any = False
                    earliest_topup: Optional[date] = None
                    for idx, bars in list(candles_by_idx.items()):
                        if not bars:
                            continue
                        last_cached = bars[-1].timestamp.date()
                        target_end = min(eff_end, today_ist)
                        if target_end > last_cached and (today_ist - last_cached).days <= 58:
                            topup_start = max(last_cached - timedelta(days=5), eff_start - timedelta(days=10))
                            earliest_topup = topup_start if earliest_topup is None else min(earliest_topup, topup_start)
                            try:
                                extra = _get_cached_or_fetch(
                                    ("YAHOO", idx, topup_start.isoformat(), target_end.isoformat()),
                                    force_refresh,
                                    lambda i=idx, s=topup_start, e=target_end: _fetch_yahoo_5m(i, s, e),
                                )
                                if extra:
                                    merged = {b.timestamp: b for b in bars}
                                    prev_len = len(merged)
                                    for b in extra:
                                        merged[b.timestamp] = b
                                    if len(merged) > prev_len:
                                        appended_any = True
                                    candles_by_idx[idx] = sorted(merged.values(), key=lambda x: x.timestamp)
                            except Exception:
                                pass
                    if appended_any and earliest_topup is not None:
                        source_lbl = "LOCAL_CACHE+YAHOO_LIVE"
                        try:
                            vix_extra = _get_cached_or_fetch(
                                ("YAHOO", "INDIAVIX", earliest_topup.isoformat(), eff_end.isoformat()),
                                force_refresh,
                                lambda s=earliest_topup, e=eff_end: _fetch_yahoo_5m("INDIAVIX", s, e),
                            )
                            for vb in vix_extra or []:
                                if vb.close > 0:
                                    vix_map[vb.timestamp] = float(vb.close)
                        except Exception:
                            pass
                return candles_by_idx, vix_map, _coverage_metadata(source_lbl, candles_by_idx, vix_map)
        except FileNotFoundError:
            if src_pref == "CACHE":
                raise

    # 3. Public Yahoo Finance on-the-fly fallback
    if src_pref in {"AUTO", "YAHOO"}:
        candles_by_idx = {}
        for idx in indices:
            y_key = ("YAHOO", idx, eff_start.isoformat(), eff_end.isoformat())
            candles_by_idx[idx] = _get_cached_or_fetch(
                y_key,
                force_refresh,
                lambda i=idx: _fetch_yahoo_5m(i, eff_start, eff_end),
            )
        vix_y_key = ("YAHOO", "INDIAVIX", eff_start.isoformat(), eff_end.isoformat())
        vix_bars = _get_cached_or_fetch(
            vix_y_key,
            force_refresh,
            lambda: _fetch_yahoo_5m("INDIAVIX", eff_start, eff_end),
        )
        vix_map = {c.timestamp: float(c.close) for c in vix_bars if c.close > 0}
        return candles_by_idx, vix_map, _coverage_metadata("YAHOO_LIVE", candles_by_idx, vix_map)

    return {idx: [] for idx in indices}, {}, _coverage_metadata(src_pref, {}, {})


def _calc_duration_minutes(in_t: str, out_t: str) -> int:
    try:
        t0 = _parse_hhmm(in_t, time(9, 15))
        t1 = _parse_hhmm(out_t, t0)
        m0 = t0.hour * 60 + t0.minute
        m1 = t1.hour * 60 + t1.minute
        return max(0, m1 - m0)
    except Exception:
        return 0


def _normalize_04011_trade(row: Dict[str, Any], lots: int) -> Dict[str, Any]:
    idx = str(row.get("idx") or row.get("index_name") or "NIFTY").upper()
    in_t = str(row.get("in_t") or "09:20")
    out_t = str(row.get("out_t") or "15:15")
    d_str = str(row.get("date") or "")
    return {
        **row,
        "id": str(row.get("id") or f"{idx}_{d_str}_{in_t.replace(':', '')}"),
        "idx": idx,
        "lots": int(row.get("lots") or lots),
        "duration_minutes": int(row.get("duration_minutes") or _calc_duration_minutes(in_t, out_t)),
    }


def run_strategy_backtest(
    candles_by_index: Dict[str, List[Candle]],
    vix_map: Optional[Dict[datetime, float]] = None,
    *,
    strategy_profile: str = "NIFTY_04011_ST",
    active_indices: Tuple[str, ...] = ("NIFTY",),
    start_date: Optional[date] = None,
    end_date: Optional[date] = None,
    lots: Optional[int] = None,
    daily_loss_limit: float = 10000.0,
    supertrend_period: int = 10,
    supertrend_multiplier: float = 4.0,
    min_india_vix: float = 12.0,
    entry_cutoff_time: Any = time(14, 0, 0),
    nifty_04011_pct: float = 0.4011,
    nifty_04011_be_after_time: Any = time(12, 0, 0),
    nifty_04011_be_trigger_mtm: float = 5000.0,
    nifty_04011_be_lock_mtm: float = 300.0,
    nifty_04011_profit_lock_tiers: Any = DEFAULT_PROFIT_LOCK_TIERS_STR,
    combined_profit_lock_enabled: bool = False,
    combined_profit_lock_start_mtm: float = 8000.0,
    combined_profit_lock_step_mtm: float = 4000.0,
    combined_profit_lock_ratio: float = 0.50,
    banknifty_uncapped: bool = False,
    banknifty_daily_loss_cap: Optional[float] = None,
    sensex_uncapped: bool = False,
    use_weekday_schedule: bool = False,
    index_weekdays: Optional[Dict[str, Sequence[str]]] = None,
    index_weekday_band_pct: Optional[Dict[str, Dict[str, float]]] = None,
    real_option_bars: Optional[Dict[Tuple[Any, ...], Tuple[float, float, float, float]]] = None,
    option_candle_store: Any = None,
    use_real_options: bool = True,
    nifty_itm_offset: int = 200,
    banknifty_itm_offset: int = 300,
    sensex_itm_offset: int = 300,
    roll_0dte_to_next_expiry: bool = True,
    atm_on_0dte_roll: bool = True,
    **dual_kwargs: Any,
) -> List[Dict[str, Any]]:
    """Run strategy-specific backtest across NIFTY_04011_ST, DUAL_ORB_HYBRID, or GANN_BOX_5M."""
    import scripts.update_backtest_data as ubd

    prof = str(strategy_profile or "NIFTY_04011_ST").strip().upper()
    if prof == "NIFTY_04011_ST":
        from scripts.backtest_nifty_04011 import (
            _build_supertrend_series,
            run_portfolio_daily_cap_backtest,
        )

        valid_indices = [idx for idx in active_indices if candles_by_index.get(idx)]
        if not valid_indices:
            return []

        eff_lots = max(1, int(lots or 1))
        st_by_idx = {
            idx: _build_supertrend_series(
                candles_by_index[idx],
                period=max(2, int(supertrend_period)),
                multiplier=float(supertrend_multiplier),
            )
            for idx in valid_indices
        }
        cutoff_t = _parse_hhmm(entry_cutoff_time, time(14, 0, 0))
        sqoff_t = _parse_hhmm(dual_kwargs.get("auto_squareoff_time"), time(15, 20, 0))
        be_after_t = _parse_hhmm(nifty_04011_be_after_time, time(12, 0, 0)) if nifty_04011_be_after_time else None
        pct_mult = max(0.0005, float(nifty_04011_pct or 0.4011) / 100.0)
        parsed_tiers = parse_profit_lock_tiers(nifty_04011_profit_lock_tiers)
        eff_profit_tiers = parsed_tiers if parsed_tiers else None
        eff_band_overrides = (
            normalize_weekday_band_pct(index_weekday_band_pct)
            if index_weekday_band_pct is not None
            else (
                {k: dict(v) for k, v in DEFAULT_INDEX_WEEKDAY_BAND_PCT.items()}
                if use_weekday_schedule
                else {}
            )
        )
        uncapped_map = {
            "BANKNIFTY": bool(banknifty_uncapped),
            "SENSEX": bool(sensex_uncapped),
        }
        allowed_wd_map: Optional[Dict[str, set[str]]] = None
        if use_weekday_schedule:
            raw_wd = index_weekdays or {}
            allowed_wd_map = {}
            for idx in valid_indices:
                if idx in raw_wd:
                    allowed_wd_map[idx] = set(normalize_weekdays(raw_wd[idx]))
                else:
                    allowed_wd_map[idx] = set(DEFAULT_INDEX_WEEKDAYS.get(idx, WEEKDAY_CODES))

        comb_start = (
            float(combined_profit_lock_start_mtm or 0.0)
            if combined_profit_lock_enabled
            else 0.0
        )
        comb_step = float(combined_profit_lock_step_mtm or 4000.0)
        comb_ratio = float(combined_profit_lock_ratio or 0.50)

        eff_real_bars = real_option_bars
        if use_real_options and eff_real_bars is None and option_candle_store is not None:
            try:
                if hasattr(option_candle_store, "create_lazy_lookup"):
                    eff_real_bars = option_candle_store.create_lazy_lookup(
                        start_date=start_date,
                        end_date=end_date,
                        indices=valid_indices,
                        interval="5m",
                    )
                else:
                    eff_real_bars = option_candle_store.load_candles_lookup(
                        start_date=start_date,
                        end_date=end_date,
                        indices=valid_indices,
                        interval="5m",
                    )
            except Exception:
                eff_real_bars = None

        if (banknifty_uncapped or sensex_uncapped or banknifty_daily_loss_cap is not None) and len(valid_indices) > 1:
            per_idx_caps = {
                idx: (
                    0.0
                    if uncapped_map.get(idx, False)
                    else (
                        float(banknifty_daily_loss_cap)
                        if (idx == "BANKNIFTY" and banknifty_daily_loss_cap is not None)
                        else float(daily_loss_limit or 0.0)
                    )
                )
                for idx in valid_indices
            }
            raw_trades, _ = run_portfolio_daily_cap_backtest(
                indices=valid_indices,
                lots=eff_lots,
                daily_loss_cap=float(daily_loss_limit or 0.0),
                candles_by_idx=candles_by_index,
                st10_4_by_idx=st_by_idx,
                vix_map=vix_map or {},
                pct_mult=pct_mult,
                cutoff=cutoff_t,
                min_vix=float(min_india_vix),
                be_after_time=be_after_t,
                be_trigger_mtm=float(nifty_04011_be_trigger_mtm or 0.0),
                be_lock_mtm=float(nifty_04011_be_lock_mtm or 0.0),
                index_weekday_band_pct=eff_band_overrides,
                squareoff_time=sqoff_t,
                profit_lock_tiers=eff_profit_tiers,
                per_index_loss_caps=per_idx_caps,
                allowed_weekdays_by_idx=allowed_wd_map,
                combined_profit_lock_start=comb_start,
                combined_profit_lock_step=comb_step,
                combined_profit_lock_ratio=comb_ratio,
                real_option_bars=eff_real_bars,
                itm_offsets_by_idx={
                    "NIFTY": max(0, int(nifty_itm_offset or 0)),
                    "BANKNIFTY": max(0, int(banknifty_itm_offset or 0)),
                    "SENSEX": max(0, int(sensex_itm_offset or 0)),
                },
                roll_0dte_to_next_expiry=bool(roll_0dte_to_next_expiry),
                atm_on_0dte_roll=bool(atm_on_0dte_roll),
            )
            raw_trades = sorted(raw_trades, key=lambda r: (r["sort_ts"], r["index_name"]))
        else:
            eff_cap = (
                0.0
                if (len(valid_indices) == 1 and uncapped_map.get(valid_indices[0], False))
                else float(daily_loss_limit or 0.0)
            )
            raw_trades, _ = run_portfolio_daily_cap_backtest(
                indices=valid_indices,
                lots=eff_lots,
                daily_loss_cap=eff_cap,
                candles_by_idx=candles_by_index,
                st10_4_by_idx=st_by_idx,
                vix_map=vix_map or {},
                pct_mult=pct_mult,
                cutoff=cutoff_t,
                min_vix=float(min_india_vix),
                be_after_time=be_after_t,
                be_trigger_mtm=float(nifty_04011_be_trigger_mtm or 0.0),
                be_lock_mtm=float(nifty_04011_be_lock_mtm or 0.0),
                index_weekday_band_pct=eff_band_overrides,
                squareoff_time=sqoff_t,
                profit_lock_tiers=eff_profit_tiers,
                allowed_weekdays_by_idx=allowed_wd_map,
                combined_profit_lock_start=comb_start,
                combined_profit_lock_step=comb_step,
                combined_profit_lock_ratio=comb_ratio,
                real_option_bars=eff_real_bars,
                itm_offsets_by_idx={
                    "NIFTY": max(0, int(nifty_itm_offset or 0)),
                    "BANKNIFTY": max(0, int(banknifty_itm_offset or 0)),
                    "SENSEX": max(0, int(sensex_itm_offset or 0)),
                },
                roll_0dte_to_next_expiry=bool(roll_0dte_to_next_expiry),
                atm_on_0dte_roll=bool(atm_on_0dte_roll),
            )

        out: List[Dict[str, Any]] = []
        for row in raw_trades:
            d_val = date.fromisoformat(row["date"])
            if start_date and d_val < start_date:
                continue
            if end_date and d_val > end_date:
                continue
            if allowed_wd_map is not None:
                row_idx = str(row.get("index_name") or row.get("idx") or "").strip().upper()
                wd_code = WEEKDAY_CODES[d_val.weekday()] if d_val.weekday() < len(WEEKDAY_CODES) else ""
                if wd_code not in allowed_wd_map.get(row_idx, set()):
                    continue
            out.append(_normalize_04011_trade(row, eff_lots))
        return out

    return ubd.run_nf_bnf_sequential_backtest(
        candles_by_index,
        vix_map=vix_map,
        start_date=start_date,
        end_date=end_date,
        daily_loss_limit=daily_loss_limit,
        active_indices=active_indices,
        min_india_vix=min_india_vix,
        entry_cutoff_time=entry_cutoff_time,
        supertrend_period=supertrend_period,
        supertrend_multiplier=supertrend_multiplier,
        strategy_profile=prof,
        **dual_kwargs,
    )


def _new_bucket(name: str = "") -> Dict[str, Any]:
    return {
        "name": name,
        "hits": 0,
        "misses": 0,
        "gross_profit": 0.0,
        "gross_loss": 0.0,
        "net_pnl": 0.0,
    }


def _update_bucket(bucket: Dict[str, Any], net: float) -> None:
    if net > 0:
        bucket["hits"] += 1
        bucket["gross_profit"] += net
    elif net < 0:
        bucket["misses"] += 1
        bucket["gross_loss"] += abs(net)
    bucket["net_pnl"] += net


def _finalize_bucket(bucket: Dict[str, Any]) -> Dict[str, Any]:
    total = bucket["hits"] + bucket["misses"]
    return {
        **bucket,
        "gross_profit": round(bucket["gross_profit"], 2),
        "gross_loss": round(bucket["gross_loss"], 2),
        "net_pnl": round(bucket["net_pnl"], 2),
        "win_rate": round((bucket["hits"] / total) * 100.0, 2) if total else 0.0,
    }


def _compute_drawdown_stats(sorted_trades: Sequence[Dict[str, Any]]) -> Tuple[float, int, float, List[Dict[str, Any]]]:
    """Return (max_drawdown, max_drawdown_days, peak_equity, daily_equity_curve)."""
    cum_trade = 0.0
    peak_trade = 0.0
    max_dd = 0.0
    daily_pnl: Dict[str, float] = defaultdict(float)

    for tr in sorted_trades:
        net = float(tr.get("net", tr.get("net_pnl", tr.get("pnl", 0.0))) or 0.0)
        cum_trade += net
        if cum_trade > peak_trade:
            peak_trade = cum_trade
        max_dd = max(max_dd, peak_trade - cum_trade)
        d_str = str(tr.get("date") or "")
        if d_str:
            daily_pnl[d_str] += net

    cum_day = 0.0
    peak_day = 0.0
    cur_uw_days = 0
    max_uw_days = 0
    equity_curve: List[Dict[str, Any]] = []

    for d_str in sorted(daily_pnl.keys()):
        day_net = daily_pnl[d_str]
        cum_day += day_net
        if cum_day >= peak_day:
            peak_day = cum_day
            cur_uw_days = 0
        else:
            cur_uw_days += 1
            max_uw_days = max(max_uw_days, cur_uw_days)
        dd_here = max(0.0, peak_day - cum_day)
        max_dd = max(max_dd, dd_here)
        equity_curve.append(
            {
                "date": d_str,
                "pnl": round(day_net, 2),
                "equity": round(cum_day, 2),
                "drawdown": round(dd_here, 2),
            }
        )

    return round(max_dd, 2), int(max_uw_days), round(max(peak_trade, peak_day), 2), equity_curve


def compute_backtest_insights(
    trades: Sequence[Dict[str, Any]],
    capital: float = 100000.0,
) -> Dict[str, Any]:
    """Compute portfolio insights (KPIs, drawdown days, streaks, year/month heatmap, transactions breakdown)."""
    eff_cap = max(1.0, float(capital or 100000.0))
    ordered = sorted(
        list(trades),
        key=lambda t: (
            str(t.get("date") or ""),
            str(t.get("in_t") or t.get("entry_time") or ""),
        ),
    )

    wins = 0
    losses = 0
    breakeven = 0
    gross_profit = 0.0
    gross_loss = 0.0
    net_total = 0.0
    max_profit = 0.0
    max_loss = 0.0
    cur_win_streak = 0
    max_win_streak = 0
    cur_loss_streak = 0
    max_loss_streak = 0

    year_map: Dict[str, Dict[str, Any]] = {}
    month_raw: Dict[Tuple[str, int], Dict[str, Any]] = {}
    inst_map: Dict[str, Dict[str, Any]] = {}
    type_map: Dict[str, Dict[str, Any]] = {}
    dow_map: Dict[str, Dict[str, Any]] = {}
    reason_map: Dict[str, Dict[str, Any]] = {}

    for tr in ordered:
        net = float(tr.get("net", tr.get("net_pnl", tr.get("pnl", 0.0))) or 0.0)
        net_total += net
        if net > 0:
            wins += 1
            gross_profit += net
            max_profit = max(max_profit, net)
            cur_win_streak += 1
            max_win_streak = max(max_win_streak, cur_win_streak)
            cur_loss_streak = 0
        elif net < 0:
            losses += 1
            abs_l = abs(net)
            gross_loss += abs_l
            max_loss = max(max_loss, abs_l)
            cur_loss_streak += 1
            max_loss_streak = max(max_loss_streak, cur_loss_streak)
            cur_win_streak = 0
        else:
            breakeven += 1
            cur_win_streak = 0
            cur_loss_streak = 0

        d_str = str(tr.get("date") or "")
        if len(d_str) >= 7:
            yr = d_str[:4]
            mo = int(d_str[5:7])
            _update_bucket(year_map.setdefault(yr, _new_bucket(yr)), net)
            m_cell = month_raw.setdefault((yr, mo), {"net": 0.0, "trades": 0, "wins": 0, "losses": 0})
            m_cell["net"] += net
            m_cell["trades"] += 1
            if net > 0:
                m_cell["wins"] += 1
            elif net < 0:
                m_cell["losses"] += 1
            try:
                dow_name = _WEEKDAY_NAMES[date.fromisoformat(d_str).weekday()]
                _update_bucket(dow_map.setdefault(dow_name, _new_bucket(dow_name)), net)
            except ValueError:
                pass

        idx = str(tr.get("idx") or tr.get("index_name") or "OTHER").upper()
        _update_bucket(inst_map.setdefault(idx, _new_bucket(idx)), net)

        side = str(tr.get("side") or tr.get("signal_type") or "").upper()
        side_label = "Call Option Long" if side == "CE" else ("Put Option Long" if side == "PE" else (side or "Other"))
        t_bucket = type_map.setdefault(side_label, {**_new_bucket(side_label), "code": side})
        _update_bucket(t_bucket, net)

        reason = str(tr.get("reason") or tr.get("exit_reason") or "OTHER")
        r_bucket = reason_map.setdefault(reason, {**_new_bucket(reason), "count": 0})
        r_bucket["count"] += 1
        _update_bucket(r_bucket, net)

    total = len(ordered)
    win_prob = round((wins / total) * 100.0, 2) if total else 0.0
    avg_profit = round(gross_profit / wins, 2) if wins else 0.0
    avg_loss = round(gross_loss / losses, 2) if losses else 0.0
    risk_per_trade_pct = round((avg_loss / eff_cap) * 100.0, 2) if avg_loss else 0.0
    pf = round(gross_profit / gross_loss, 2) if gross_loss > 0 else (9.99 if gross_profit > 0 else 0.0)

    max_dd, dd_days, peak_eq, equity_curve = _compute_drawdown_stats(ordered)
    ret_dd = round(net_total / max_dd, 2) if max_dd > 0 else (9.99 if net_total > 0 else 0.0)

    years_sorted = sorted(year_map.keys())
    by_year = [{**_finalize_bucket(year_map[y]), "year": y} for y in years_sorted]
    monthly_heatmap: Dict[str, Dict[str, Optional[Dict[str, Any]]]] = {}
    for y in years_sorted:
        row_cells: Dict[str, Optional[Dict[str, Any]]] = {}
        for m in range(1, 13):
            cell = month_raw.get((y, m))
            row_cells[str(m)] = (
                {
                    "net": round(cell["net"], 2),
                    "trades": cell["trades"],
                    "wins": cell["wins"],
                    "losses": cell["losses"],
                }
                if cell
                else None
            )
        monthly_heatmap[y] = row_cells

    by_instrument = [_finalize_bucket(inst_map[k]) for k in sorted(inst_map.keys())]
    type_order = ("Call Option Long", "Put Option Long")
    by_trade_type = [_finalize_bucket(type_map[k]) for k in type_order if k in type_map] + [
        _finalize_bucket(type_map[k]) for k in sorted(type_map.keys()) if k not in type_order
    ]
    by_day_of_week = [_finalize_bucket(dow_map[d]) for d in _WEEKDAY_NAMES[:5] if d in dow_map]
    by_exit_reason = [
        _finalize_bucket(reason_map[k])
        for k in sorted(reason_map.keys(), key=lambda x: -reason_map[x]["count"])
    ]

    return {
        "kpis": {
            "total_trades": total,
            "wins": wins,
            "losses": losses,
            "breakeven": breakeven,
            "winning_probability": win_prob,
            "win_loss_ratio": f"{wins}:{losses}",
            "risk_per_trade_pct": risk_per_trade_pct,
            "max_drawdown": max_dd,
            "drawdown_days": dd_days,
            "avg_profit": avg_profit,
            "avg_loss": avg_loss,
            "win_streak": max_win_streak,
            "loss_streak": max_loss_streak,
            "max_profit": round(max_profit, 2),
            "max_loss": round(max_loss, 2),
            "net_pnl": round(net_total, 2),
            "gross_profit": round(gross_profit, 2),
            "gross_loss": round(gross_loss, 2),
            "profit_factor": pf,
            "return_to_dd": ret_dd,
            "roi_pct": round((net_total / eff_cap) * 100.0, 2),
            "peak_equity": peak_eq,
            "capital": round(eff_cap, 2),
        },
        "equity_curve": equity_curve,
        "by_year": by_year,
        "monthly_heatmap": monthly_heatmap,
        "by_instrument": by_instrument,
        "by_trade_type": by_trade_type,
        "by_day_of_week": by_day_of_week,
        "by_exit_reason": by_exit_reason,
    }
