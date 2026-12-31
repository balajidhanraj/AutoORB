"""Persistent real historical option OHLCV+OI recorder & CSV/Parquet archive store."""

from __future__ import annotations

import asyncio
import csv
import gzip
import io
import os
import re
import threading
import time as time_mod
import zipfile
from collections import OrderedDict, defaultdict
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from broker.instrument_mapper import get_target_expiry, round_to_strike
from config.settings import BACKTEST_INDEX_SPECS, INDEX_SPECS, IST
from scripts.backtest_orb import parse_shoonya_candle_row
from utils.logger import get_logger

logger = get_logger("services.option_candle_store")

_MONTH_MAP = {
    "JAN": 1,
    "FEB": 2,
    "MAR": 3,
    "APR": 4,
    "MAY": 5,
    "JUN": 6,
    "JUL": 7,
    "AUG": 8,
    "SEP": 9,
    "OCT": 10,
    "NOV": 11,
    "DEC": 12,
}

# Patterns:
# 1) Shoonya NFO: NIFTY22DEC26P25700 / BANKNIFTY29DEC26C63400
_RE_SHOONYA_NFO = re.compile(
    r"^(NIFTY|BANKNIFTY|SENSEX)(\d{2})([A-Z]{3})(\d{2})([CP])(\d+(?:\.\d+)?)$"
)
# 2) Shoonya BFO SENSEX: SENSEX26D1783800PE / SENSEX26O0183800CE (YY + month code + DD)
_RE_SHOONYA_BFO = re.compile(
    r"^(SENSEX)(\d{2})([1-9OND])(\d{2})(\d+(?:\.\d+)?)(CE|PE)$"
)
# 3) Standard NSE / Kaggle symbol: NIFTY24DEC2625650CE / NIFTY26DEC25650CE / BANKNIFTY29DEC2663500PE
_RE_NSE_OPT = re.compile(
    r"^(NIFTY|BANKNIFTY|SENSEX)(\d{2})([A-Z]{3})(\d{2})(\d+(?:\.\d+)?)(CE|PE)$"
)
_RE_NSE_MONTHLY_SHORT = re.compile(
    r"^(NIFTY|BANKNIFTY|SENSEX)(\d{2})([A-Z]{3})(\d+(?:\.\d+)?)(CE|PE)$"
)
# 4) Weekly compact NSE: NIFTY26N1725650CE / BANKNIFTY2611763500PE
_RE_NSE_WEEKLY_COMPACT = re.compile(
    r"^(NIFTY|BANKNIFTY|SENSEX)(\d{2})([1-9OND])(\d{2})(\d+(?:\.\d+)?)(CE|PE)$"
)

_BFO_MONTH_CODES = {
    "1": 1,
    "2": 2,
    "3": 3,
    "4": 4,
    "5": 5,
    "6": 6,
    "7": 7,
    "8": 8,
    "9": 9,
    "O": 10,
    "N": 11,
    "D": 12,
}


def make_candle_key(
    index_name: str,
    expiry: str,
    strike: int,
    option_type: str,
    interval: str,
    bar_ts: str,
) -> str:
    """Build deterministic primary key for option_candles table."""
    return f"{index_name}|{expiry or ''}|{int(strike)}|{option_type}|{interval}|{bar_ts}"


def _parse_date_str(raw: Any) -> str:
    txt = str(raw or "").strip()
    if not txt:
        return ""
    txt_clean = txt[:10]
    for fmt in ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%d-%b-%Y", "%d-%b-%y", "%d%b%Y", "%d%b%y"):
        try:
            target = txt_clean if fmt in {"%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d"} else txt
            return datetime.strptime(target.upper() if "b" in fmt else target, fmt).date().isoformat()
        except ValueError:
            continue
    return ""


def parse_option_symbol_fields(symbol: str, default_index: Optional[str] = None) -> Dict[str, Any]:
    """Extract {index_name, expiry, strike, option_type} from NSE/BSE/Shoonya option symbols."""
    raw = re.sub(r"[\s_\-]+", "", str(symbol or "").strip().upper())
    if not raw:
        return {}

    m = _RE_SHOONYA_NFO.match(raw)
    if m:
        idx, dd_s, mon_s, yy_s, cp, stk_s = m.groups()
        mon = _MONTH_MAP.get(mon_s)
        exp_str = ""
        if mon:
            try:
                exp_str = date(2000 + int(yy_s), mon, int(dd_s)).isoformat()
            except ValueError:
                exp_str = ""
        return {
            "index_name": idx,
            "expiry": exp_str,
            "strike": int(round(float(stk_s))),
            "option_type": "CE" if cp == "C" else "PE",
        }

    m = _RE_SHOONYA_BFO.match(raw)
    if m:
        idx, yy_s, mc_s, dd_s, stk_s, opt = m.groups()
        mon = _BFO_MONTH_CODES.get(mc_s)
        exp_str = ""
        if mon:
            try:
                exp_str = date(2000 + int(yy_s), mon, int(dd_s)).isoformat()
            except ValueError:
                exp_str = ""
        return {
            "index_name": idx,
            "expiry": exp_str,
            "strike": int(round(float(stk_s))),
            "option_type": opt,
        }

    m = _RE_NSE_OPT.match(raw)
    if m:
        idx, dd_s, mon_s, yy_s, stk_s, opt = m.groups()
        mon = _MONTH_MAP.get(mon_s)
        exp_str = ""
        if mon:
            try:
                exp_str = date(2000 + int(yy_s), mon, int(dd_s)).isoformat()
            except ValueError:
                exp_str = ""
        return {
            "index_name": idx,
            "expiry": exp_str,
            "strike": int(round(float(stk_s))),
            "option_type": opt,
        }

    m = _RE_NSE_WEEKLY_COMPACT.match(raw)
    if m:
        idx, yy_s, mc_s, dd_s, stk_s, opt = m.groups()
        mon = _BFO_MONTH_CODES.get(mc_s)
        exp_str = ""
        if mon:
            try:
                exp_str = date(2000 + int(yy_s), mon, int(dd_s)).isoformat()
            except ValueError:
                exp_str = ""
        return {
            "index_name": idx,
            "expiry": exp_str,
            "strike": int(round(float(stk_s))),
            "option_type": opt,
        }

    m = _RE_NSE_MONTHLY_SHORT.match(raw)
    if m:
        idx, _yy_s, _mon_s, stk_s, opt = m.groups()
        return {
            "index_name": idx,
            "expiry": "",
            "strike": int(round(float(stk_s))),
            "option_type": opt,
        }

    # Fuzzy fallback (e.g. "NIFTY 25700 PE")
    idx_guess = default_index
    for cand in ("BANKNIFTY", "SENSEX", "NIFTY"):
        if cand in raw:
            idx_guess = cand
            break
    opt_guess = "CE" if raw.endswith(("CE", "CALL")) else ("PE" if raw.endswith(("PE", "PUT")) else "")
    nums = re.findall(r"(\d{4,6})(?:CE|PE|CALL|PUT)$", raw)
    if idx_guess and opt_guess and nums:
        return {
            "index_name": idx_guess,
            "expiry": "",
            "strike": int(nums[-1]),
            "option_type": opt_guess,
        }
    return {}


def _parse_ist_timestamp(raw_ts: Any, raw_date: Any = None, raw_time: Any = None) -> Optional[datetime]:
    """Parse flexible date/time inputs into timezone-aware IST datetime."""
    if raw_ts is not None and str(raw_ts).strip() != "":
        txt = str(raw_ts).strip()
        try:
            dt = datetime.fromisoformat(txt.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                return IST.localize(dt)
            return dt.astimezone(IST)
        except ValueError:
            pass
        for fmt in (
            "%Y-%m-%d %H:%M:%S",
            "%Y-%m-%d %H:%M",
            "%d-%m-%Y %H:%M:%S",
            "%d-%m-%Y %H:%M",
            "%d/%m/%Y %H:%M:%S",
            "%d/%m/%Y %H:%M",
            "%Y/%m/%d %H:%M:%S",
            "%Y/%m/%d %H:%M",
            "%d-%b-%Y %H:%M:%S",
            "%d-%b-%Y %H:%M",
        ):
            try:
                return IST.localize(datetime.strptime(txt, fmt))
            except ValueError:
                continue

    d_s = _parse_date_str(raw_date)
    t_s = str(raw_time or "").strip()
    if d_s and t_s:
        parts = t_s.split(":")
        try:
            hh = int(parts[0])
            mm = int(parts[1]) if len(parts) > 1 else 0
            ss = int(parts[2]) if len(parts) > 2 else 0
            return IST.localize(datetime.combine(date.fromisoformat(d_s), time(hh, mm, ss)))
        except (ValueError, IndexError):
            return None
    return None


def _floor_5m_ist(dt: datetime) -> datetime:
    ist_dt = dt.astimezone(IST) if dt.tzinfo is not None else IST.localize(dt)
    minute = (ist_dt.minute // 5) * 5
    return ist_dt.replace(minute=minute, second=0, microsecond=0)


class LazyOptionCandleLookup:
    """Memory-bounded on-demand lookup over option_candles for backtests.

    Loads only DISTINCT (index_name, session_date) upfront, then fetches one
    (index, session_date, strike, side) contract-day slice at a time into a
    fixed-size LRU cache (avoiding loading 300k+ rows into 512 MiB RAM).
    """

    def __init__(
        self,
        store: "OptionCandleStore",
        available_days: set[tuple[str, date]],
        interval: str = "5m",
        max_contracts: int = 256,
    ) -> None:
        self._store = store
        self._available_days = available_days
        self._interval = str(interval or "5m")
        self._max_contracts = max(1, int(max_contracts))
        self._cache: OrderedDict[
            Tuple[str, date, int, str],
            Dict[Tuple[Optional[date], datetime], Tuple[float, float, float, float]],
        ] = OrderedDict()

    def __bool__(self) -> bool:
        return bool(self._available_days)

    def get(self, key: Any, default: Any = None) -> Any:
        if not isinstance(key, tuple) or len(key) != 5:
            return default
        idx_k, exp_d, strike_i, side_s, bar_ts = key
        if bar_ts is None or not isinstance(bar_ts, datetime):
            return default
        idx = str(idx_k or "").strip().upper()
        side = str(side_s or "").strip().upper()
        try:
            stk = int(strike_i)
        except (TypeError, ValueError):
            return default
        ts_ist = bar_ts.astimezone(IST) if bar_ts.tzinfo is not None else IST.localize(bar_ts)
        sess_d = ts_ist.date()
        if (idx, sess_d) not in self._available_days:
            return default

        ckey = (idx, sess_d, stk, side)
        cmap = self._cache.get(ckey)
        if cmap is not None:
            self._cache.move_to_end(ckey)
        else:
            cmap = self._store.load_contract_day(idx, sess_d, stk, side, interval=self._interval)
            self._cache[ckey] = cmap
            if len(self._cache) > self._max_contracts:
                self._cache.popitem(last=False)

        norm_exp = exp_d if isinstance(exp_d, date) else None
        return cmap.get((norm_exp, ts_ist), default)


class OptionCandleStore:
    """Thread-safe Postgres / SQLite recorder & loader for real historical option 5m bars."""

    def __init__(self, data_dir: str | Path, db_url: Optional[str] = None) -> None:
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._loop: Optional[asyncio.AbstractEventLoop] = None
        self._loop_thread: Optional[threading.Thread] = None
        self._loop_ready = threading.Event()
        self._engine: Any = None
        self._tables_ready = False

        self.last_record_time_ist: Optional[str] = None
        self.last_record_summary: Dict[str, Any] = {}

        if db_url:
            self._db_url = db_url.strip()
        else:
            raw_env_url = (os.getenv("DATABASE_URL") or "").strip()
            is_pytest = bool(os.getenv("PYTEST_CURRENT_TEST"))
            is_pg = ("postgresql" in raw_env_url) and ("sqlite" not in raw_env_url)
            if is_pg and not is_pytest:
                self._db_url = raw_env_url
            else:
                sqlite_path = (self.data_dir / "option_candles.db").resolve().as_posix()
                self._db_url = f"sqlite+aiosqlite:///{sqlite_path}"

        self._is_postgres = ("postgresql" in self._db_url) and ("sqlite" not in self._db_url)
        self._start_bg_loop()

    def _start_bg_loop(self) -> None:
        if self._loop_thread is not None and self._loop_thread.is_alive():
            return

        def _runner() -> None:
            loop = asyncio.new_event_loop()
            asyncio.set_event_loop(loop)
            self._loop = loop
            self._loop_ready.set()
            loop.run_forever()

        self._loop_thread = threading.Thread(
            target=_runner,
            name="option-candle-db-loop",
            daemon=True,
        )
        self._loop_thread.start()
        self._loop_ready.wait(timeout=3.0)

    def _ensure_engine(self) -> Any:
        if self._engine is None:
            from database.connection import _build_engine_kwargs, normalize_database_url

            norm_url = normalize_database_url(self._db_url)
            kwargs = _build_engine_kwargs(norm_url)
            if self._is_postgres:
                if "pool_size" in kwargs:
                    kwargs["pool_size"] = 2
                    kwargs["max_overflow"] = 2
                conn_args = dict(kwargs.get("connect_args") or {})
                conn_args.setdefault("timeout", 20)
                kwargs["connect_args"] = conn_args
            self._engine = create_async_engine(norm_url, **kwargs)
        return self._engine

    async def _ensure_tables_async(self) -> None:
        if self._tables_ready:
            return
        from database.models import OptionCandleRecord

        eng = self._ensure_engine()
        async with eng.begin() as conn:
            await conn.run_sync(
                lambda sync_conn: OptionCandleRecord.__table__.create(sync_conn, checkfirst=True)
            )
        self._tables_ready = True

    def close(self) -> None:
        """Close async engine & stop background loop cleanly (used by shutdown/tests)."""
        if self._loop is not None and self._loop.is_running():
            if self._engine is not None:
                try:
                    fut = asyncio.run_coroutine_threadsafe(self._engine.dispose(), self._loop)
                    fut.result(timeout=5.0)
                except Exception:
                    pass
                self._engine = None
            try:
                self._loop.call_soon_threadsafe(self._loop.stop)
            except Exception:
                pass
        if self._loop_thread is not None and self._loop_thread.is_alive():
            self._loop_thread.join(timeout=2.0)

    async def _upsert_async(self, rows: List[Dict[str, Any]], chunk_size: int = 500) -> int:
        if not rows:
            return 0
        await self._ensure_tables_async()
        eng = self._ensure_engine()
        stmt = text(
            """
            INSERT INTO option_candles (
                candle_key, session_date, bar_ts, index_name, expiry, strike, option_type,
                interval, exch, tsym, open, high, low, close, volume, oi, source, updated_at
            ) VALUES (
                :candle_key, :session_date, :bar_ts, :index_name, :expiry, :strike, :option_type,
                :interval, :exch, :tsym, :open, :high, :low, :close, :volume, :oi, :source, CURRENT_TIMESTAMP
            )
            ON CONFLICT (candle_key) DO UPDATE SET
                exch = CASE WHEN EXCLUDED.exch <> '' THEN EXCLUDED.exch ELSE option_candles.exch END,
                tsym = CASE WHEN EXCLUDED.tsym <> '' THEN EXCLUDED.tsym ELSE option_candles.tsym END,
                open = EXCLUDED.open,
                high = EXCLUDED.high,
                low = EXCLUDED.low,
                close = EXCLUDED.close,
                volume = EXCLUDED.volume,
                oi = EXCLUDED.oi,
                source = EXCLUDED.source,
                updated_at = CURRENT_TIMESTAMP
            """
        )
        total = 0
        async with eng.begin() as conn:
            for i in range(0, len(rows), max(1, chunk_size)):
                chunk = rows[i : i + max(1, chunk_size)]
                await conn.execute(stmt, chunk)
                total += len(chunk)
        return total

    def upsert_candles(self, rows: List[Dict[str, Any]], chunk_size: int = 500) -> int:
        """Upsert normalized option candle dicts into option_candles."""
        if not rows:
            return 0
        if self._loop is None:
            raise RuntimeError("OptionCandleStore DB loop is not running")
        # Deduplicate by candle_key within batch (Postgres ON CONFLICT rejects duplicate keys in single statement)
        dedup: Dict[str, Dict[str, Any]] = {}
        for r in rows:
            k = str(r.get("candle_key") or "").strip()
            if k:
                dedup[k] = r
        clean_rows = list(dedup.values())
        if not clean_rows:
            return 0
        fut = asyncio.run_coroutine_threadsafe(
            self._upsert_async(clean_rows, chunk_size=chunk_size),
            self._loop,
        )
        return int(fut.result(timeout=60.0))

    async def _load_available_days_async(
        self,
        start_date: Optional[date],
        end_date: Optional[date],
        indices: Sequence[str],
        interval: str = "5m",
    ) -> set[tuple[str, date]]:
        await self._ensure_tables_async()
        eng = self._ensure_engine()
        norm_indices = [str(i).strip().upper() for i in indices if str(i).strip()]
        if not norm_indices:
            return set()
        where_parts = ["interval = :interval", "close > 0"]
        params: Dict[str, Any] = {"interval": str(interval or "5m")}
        idx_placeholders = []
        for pos_i, idx_name in enumerate(norm_indices):
            pname = f"idx_{pos_i}"
            params[pname] = idx_name
            idx_placeholders.append(f":{pname}")
        where_parts.append(f"index_name IN ({', '.join(idx_placeholders)})")
        where_parts.append("option_type IN ('CE', 'PE')")
        if start_date is not None:
            where_parts.append("session_date >= :sdate")
            params["sdate"] = start_date.isoformat()
        if end_date is not None:
            where_parts.append("session_date <= :edate")
            params["edate"] = end_date.isoformat()

        sql = text(
            f"""
            SELECT DISTINCT index_name, session_date
            FROM option_candles
            WHERE {' AND '.join(where_parts)}
            """
        )
        async with eng.connect() as conn:
            res = await conn.execute(sql, params)
            rows = res.all()

        available: set[tuple[str, date]] = set()
        for raw_idx, raw_sd in rows:
            idx = str(raw_idx or "").strip().upper()
            if isinstance(raw_sd, date):
                sd_val = raw_sd
            else:
                sd_s = _parse_date_str(raw_sd)
                if not sd_s:
                    continue
                try:
                    sd_val = date.fromisoformat(sd_s)
                except ValueError:
                    continue
            if idx:
                available.add((idx, sd_val))
        return available

    async def _load_contract_day_async(
        self,
        index_name: str,
        session_date: date,
        strike: int,
        option_type: str,
        interval: str = "5m",
    ) -> Dict[Tuple[Optional[date], datetime], Tuple[float, float, float, float]]:
        await self._ensure_tables_async()
        eng = self._ensure_engine()
        sql = text(
            """
            SELECT expiry, bar_ts, open, high, low, close, source
            FROM option_candles
            WHERE index_name = :idx
              AND session_date = :sdate
              AND strike = :stk
              AND option_type = :opt
              AND interval = :interval
              AND close > 0
            ORDER BY bar_ts ASC
            """
        )
        params = {
            "idx": str(index_name or "").strip().upper(),
            "sdate": session_date.isoformat(),
            "stk": int(strike),
            "opt": str(option_type or "").strip().upper(),
            "interval": str(interval or "5m"),
        }
        async with eng.connect() as conn:
            res = await conn.execute(sql, params)
            rows = res.all()

        cmap: Dict[Tuple[Optional[date], datetime], Tuple[float, float, float, float]] = {}
        for raw_exp, raw_ts, raw_o, raw_h, raw_l, raw_c, raw_src in rows:
            try:
                op = float(raw_o)
                hi = float(raw_h)
                lo = float(raw_l)
                cl = float(raw_c)
            except (TypeError, ValueError):
                continue
            if cl <= 0 or hi <= 0 or lo <= 0:
                continue
            dt = _parse_ist_timestamp(raw_ts)
            if dt is None:
                continue
            exp_s = str(raw_exp or "").strip()[:10]
            exp_d: Optional[date] = None
            if exp_s:
                try:
                    exp_d = date.fromisoformat(exp_s)
                except ValueError:
                    exp_d = None
            ohlc = (op, hi, lo, cl)
            if exp_d is not None:
                cmap[(exp_d, dt)] = ohlc
            fb_key = (None, dt)
            if fb_key not in cmap or str(raw_src or "") == "SHOONYA_TPSERIES":
                cmap[fb_key] = ohlc
        return cmap

    def load_contract_day(
        self,
        index_name: str,
        session_date: date,
        strike: int,
        option_type: str,
        interval: str = "5m",
    ) -> Dict[Tuple[Optional[date], datetime], Tuple[float, float, float, float]]:
        """Load one (index, session_date, strike, side) 5m slice from DB."""
        if self._loop is None:
            return {}
        fut = asyncio.run_coroutine_threadsafe(
            self._load_contract_day_async(index_name, session_date, strike, option_type, interval=interval),
            self._loop,
        )
        try:
            return fut.result(timeout=15.0)
        except Exception as exc:
            fut.cancel()
            logger.warning("Failed loading contract-day option candles: %s", exc)
            return {}

    def create_lazy_lookup(
        self,
        start_date: Optional[date],
        end_date: Optional[date],
        indices: Sequence[str],
        interval: str = "5m",
        max_contracts: int = 256,
    ) -> LazyOptionCandleLookup:
        """Create a memory-bounded lazy lookup for backtests."""
        if self._loop is None:
            return LazyOptionCandleLookup(self, set(), interval=interval, max_contracts=max_contracts)
        fut = asyncio.run_coroutine_threadsafe(
            self._load_available_days_async(start_date, end_date, indices, interval=interval),
            self._loop,
        )
        try:
            available_days = fut.result(timeout=15.0)
        except Exception as exc:
            fut.cancel()
            logger.warning("Failed loading available option candle days: %s", exc)
            available_days = set()
        return LazyOptionCandleLookup(
            self,
            available_days,
            interval=interval,
            max_contracts=max_contracts,
        )

    async def _load_lookup_async(
        self,
        start_date: Optional[date],
        end_date: Optional[date],
        indices: Sequence[str],
        interval: str = "5m",
        max_rows: int = 80000,
    ) -> Dict[Tuple[Any, ...], Tuple[float, float, float, float]]:
        await self._ensure_tables_async()
        eng = self._ensure_engine()
        norm_indices = [str(i).strip().upper() for i in indices if str(i).strip()]
        if not norm_indices:
            return {}
        where_parts = ["interval = :interval", "close > 0"]
        params: Dict[str, Any] = {"interval": str(interval or "5m"), "max_rows": max(1, int(max_rows))}
        idx_placeholders = []
        for pos_i, idx_name in enumerate(norm_indices):
            pname = f"idx_{pos_i}"
            params[pname] = idx_name
            idx_placeholders.append(f":{pname}")
        where_parts.append(f"index_name IN ({', '.join(idx_placeholders)})")
        where_parts.append("option_type IN ('CE', 'PE')")
        if start_date is not None:
            where_parts.append("session_date >= :sdate")
            params["sdate"] = start_date.isoformat()
        if end_date is not None:
            where_parts.append("session_date <= :edate")
            params["edate"] = end_date.isoformat()

        sql = text(
            f"""
            SELECT index_name, expiry, strike, option_type, bar_ts, open, high, low, close, source
            FROM option_candles
            WHERE {' AND '.join(where_parts)}
            ORDER BY session_date ASC, bar_ts ASC
            LIMIT :max_rows
            """
        )
        async with eng.connect() as conn:
            res = await conn.execute(sql, params)
            rows = res.all()

        lookup: Dict[Tuple[Any, ...], Tuple[float, float, float, float]] = {}
        for raw_idx, raw_exp, raw_stk, raw_opt, raw_ts, raw_o, raw_h, raw_l, raw_c, raw_src in rows:
            idx = str(raw_idx or "").strip().upper()
            opt_t = str(raw_opt or "").strip().upper()
            try:
                stk = int(raw_stk)
                op = float(raw_o)
                hi = float(raw_h)
                lo = float(raw_l)
                cl = float(raw_c)
            except (TypeError, ValueError):
                continue
            if cl <= 0 or hi <= 0 or lo <= 0:
                continue
            dt = _parse_ist_timestamp(raw_ts)
            if dt is None:
                continue
            exp_s = str(raw_exp or "").strip()[:10]
            exp_d: Optional[date] = None
            if exp_s:
                try:
                    exp_d = date.fromisoformat(exp_s)
                except ValueError:
                    exp_d = None
            ohlc = (op, hi, lo, cl)
            if exp_d is not None:
                lookup[(idx, exp_d, stk, opt_t, dt)] = ohlc
            # Nearest/fallback match when CSV source lacked explicit expiry
            fb_key = (idx, None, stk, opt_t, dt)
            if fb_key not in lookup or str(raw_src or "") == "SHOONYA_TPSERIES":
                lookup[fb_key] = ohlc
        return lookup

    def load_candles_lookup(
        self,
        start_date: Optional[date],
        end_date: Optional[date],
        indices: Sequence[str],
        interval: str = "5m",
        max_rows: int = 80000,
    ) -> Dict[Tuple[Any, ...], Tuple[float, float, float, float]]:
        """Load {(idx, expiry_or_None, strike, side, bar_ts_ist): (o, h, l, c)} from DB."""
        if self._loop is None:
            return {}
        fut = asyncio.run_coroutine_threadsafe(
            self._load_lookup_async(start_date, end_date, indices, interval=interval, max_rows=max_rows),
            self._loop,
        )
        try:
            return fut.result(timeout=30.0)
        except Exception as exc:
            fut.cancel()
            logger.warning("Failed loading real option candles lookup: %s", exc)
            return {}

    async def _stats_async(self) -> Dict[str, Any]:
        await self._ensure_tables_async()
        eng = self._ensure_engine()
        q_total = text(
            """
            SELECT COUNT(*) AS total_bars,
                   COUNT(DISTINCT session_date) AS distinct_days,
                   COUNT(DISTINCT index_name || '|' || expiry || '|' || strike || '|' || option_type) AS distinct_contracts,
                   MIN(session_date) AS date_start,
                   MAX(session_date) AS date_end
            FROM option_candles
            """
        )
        q_by_idx = text(
            """
            SELECT index_name,
                   COUNT(*) AS bars,
                   COUNT(DISTINCT session_date) AS days,
                   MIN(session_date) AS date_start,
                   MAX(session_date) AS date_end
            FROM option_candles
            GROUP BY index_name
            ORDER BY index_name
            """
        )
        q_by_src = text(
            """
            SELECT source, COUNT(*) AS bars
            FROM option_candles
            GROUP BY source
            ORDER BY bars DESC
            """
        )
        async with eng.connect() as conn:
            tot_row = (await conn.execute(q_total)).mappings().first() or {}
            idx_rows = (await conn.execute(q_by_idx)).mappings().all()
            src_rows = (await conn.execute(q_by_src)).mappings().all()
        return {
            "ok": True,
            "db_backend": "postgres" if self._is_postgres else "sqlite",
            "total_bars": int(tot_row.get("total_bars") or 0),
            "distinct_days": int(tot_row.get("distinct_days") or 0),
            "distinct_contracts": int(tot_row.get("distinct_contracts") or 0),
            "date_start": tot_row.get("date_start") or None,
            "date_end": tot_row.get("date_end") or None,
            "by_index": {
                str(r["index_name"]): {
                    "bars": int(r["bars"] or 0),
                    "days": int(r["days"] or 0),
                    "date_start": r["date_start"],
                    "date_end": r["date_end"],
                }
                for r in idx_rows
            },
            "by_source": {str(r["source"]): int(r["bars"] or 0) for r in src_rows},
            "last_record_time_ist": self.last_record_time_ist,
            "last_record_summary": dict(self.last_record_summary),
        }

    def get_archive_stats(self) -> Dict[str, Any]:
        """Return DB storage statistics for archived real option bars."""
        if self._loop is None:
            return {"ok": False, "error": "DB loop unavailable"}
        try:
            fut = asyncio.run_coroutine_threadsafe(self._stats_async(), self._loop)
            return fut.result(timeout=15.0)
        except Exception as exc:
            logger.warning("Failed fetching option archive stats: %s", exc)
            return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}

    @staticmethod
    def _extract_oi(row: Dict[str, Any]) -> int:
        for k in ("intoi", "oi", "v_oi", "open_interest"):
            val = row.get(k)
            if val is not None and str(val).strip() != "":
                try:
                    return int(float(val))
                except (TypeError, ValueError):
                    pass
        return 0

    def record_active_contracts_from_shoonya(
        self,
        client: Any,
        mapper: Any,
        *,
        indices: Sequence[str] = ("NIFTY", "BANKNIFTY", "SENSEX"),
        lookback_days: int = 1,
        strike_radius: int = 8,
        interval: str = "5",
        spot_hints: Optional[Dict[str, float]] = None,
    ) -> Dict[str, Any]:
        """Download real 5m OHLCV+OI bars from Shoonya TPSeries for active ATM+-N contracts & persist."""
        if client is None or mapper is None:
            return {"ok": False, "error": "Broker client or instrument mapper unavailable", "bars_upserted": 0}

        if int(getattr(mapper, "cached_count", 0) or 0) <= 0 and hasattr(mapper, "refresh_contracts"):
            try:
                mapper.refresh_contracts()
            except Exception as exc:
                logger.warning("Contract refresh before option recording failed: %s", exc)

        contracts_map = getattr(mapper, "_contracts", None) or {}
        if not contracts_map:
            return {"ok": False, "error": "No cached active contracts in InstrumentMapper", "bars_upserted": 0}

        end_dt = datetime.now(IST)
        eff_days = max(1, min(35, int(lookback_days or 1)))
        start_d = end_dt.date() - timedelta(days=eff_days - 1)
        start_dt = IST.localize(datetime.combine(start_d, time(9, 15, 0)))
        start_epoch = int(start_dt.timestamp())
        end_epoch = int(end_dt.timestamp())
        eff_interval = str(interval or "5")
        interval_lbl = f"{eff_interval}m" if eff_interval.isdigit() else eff_interval

        # Cap strike band per index during multi-day backfills so runtime stays within ~20-35s
        pad_steps = max(4, int(strike_radius or 8))
        if eff_days >= 10:
            pad_steps = min(pad_steps, 5)

        all_rows: List[Dict[str, Any]] = []
        by_index_stats: Dict[str, Dict[str, Any]] = {}
        errors: List[str] = []
        contracts_checked = 0
        contracts_with_data = 0

        for idx in indices:
            idx_name = str(idx or "").strip().upper()
            spec = BACKTEST_INDEX_SPECS.get(idx_name) or INDEX_SPECS.get(idx_name)
            if spec is None:
                continue

            spot_vals: List[float] = []
            try:
                spot_rows = client.get_time_price_series(
                    exchange=spec.spot_exchange,
                    token=spec.spot_token,
                    starttime=start_epoch,
                    endtime=end_epoch,
                    intrv=eff_interval,
                )
                for sr in spot_rows or []:
                    c_bar = parse_shoonya_candle_row(sr)
                    if c_bar is not None and c_bar.close > 0:
                        spot_vals.append(float(c_bar.high))
                        spot_vals.append(float(c_bar.low))
                        ts_ist = (
                            c_bar.timestamp.astimezone(IST)
                            if c_bar.timestamp.tzinfo
                            else IST.localize(c_bar.timestamp)
                        )
                        bar_ts = ts_ist.isoformat()
                        all_rows.append(
                            {
                                "candle_key": make_candle_key(
                                    idx_name, "", 0, "SPOT", interval_lbl, bar_ts
                                ),
                                "session_date": ts_ist.date().isoformat(),
                                "bar_ts": bar_ts,
                                "index_name": idx_name,
                                "expiry": "",
                                "strike": 0,
                                "option_type": "SPOT",
                                "interval": interval_lbl,
                                "exch": spec.spot_exchange,
                                "tsym": f"{idx_name}_SPOT",
                                "open": float(c_bar.open),
                                "high": float(c_bar.high),
                                "low": float(c_bar.low),
                                "close": float(c_bar.close),
                                "volume": int(getattr(c_bar, "volume", 0) or 0),
                                "oi": 0,
                                "source": "SHOONYA_TPSERIES",
                            }
                        )
            except Exception as exc:
                errors.append(f"{idx_name} spot TPSeries error: {exc}")

            if not spot_vals and spot_hints and spot_hints.get(idx_name):
                spot_vals.append(float(spot_hints[idx_name]))
            if not spot_vals and hasattr(client, "get_ltp"):
                try:
                    ltp = client.get_ltp(f"{spec.spot_exchange}|{spec.spot_token}")
                    if ltp and float(ltp) > 0:
                        spot_vals.append(float(ltp))
                except Exception:
                    pass

            if not spot_vals:
                by_index_stats[idx_name] = {
                    "contracts_checked": 0,
                    "contracts_with_data": 0,
                    "bars": 0,
                    "note": "No spot reference available",
                }
                continue

            lo_spot = min(spot_vals)
            hi_spot = max(spot_vals)
            step = int(spec.strike_step)
            lo_stk = round_to_strike(lo_spot, step) - pad_steps * step
            hi_stk = round_to_strike(hi_spot, step) + pad_steps * step
            target_strikes = list(range(lo_stk, hi_stk + 1, step))
            if len(target_strikes) > 35:
                mid_stk = round_to_strike((lo_spot + hi_spot) / 2.0, step)
                target_strikes = sorted(target_strikes, key=lambda s: abs(s - mid_stk))[:35]
                target_strikes.sort()
            target_strike_set = set(target_strikes)

            resolved_map = getattr(mapper, "_resolved_expiries", None) or {}
            exp_candidates = sorted(
                {
                    exp_d
                    for (sym_k, exp_d, _ot, _sk) in contracts_map.keys()
                    if sym_k == idx_name and exp_d >= end_dt.date()
                }
            )[:2]
            if not exp_candidates:
                fallback_exp = resolved_map.get(idx_name) or get_target_expiry(idx_name, ref_date=end_dt.date())
                exp_candidates = [fallback_exp]

            matching_contracts = [
                c
                for (sym_k, exp_d, _ot, sk), c in contracts_map.items()
                if sym_k == idx_name and exp_d in exp_candidates and int(sk) in target_strike_set
            ]
            matching_contracts.sort(key=lambda c: (c.expiry, int(c.strike), c.option_type))

            idx_bars = 0
            idx_with_data = 0
            for c in matching_contracts:
                contracts_checked += 1
                try:
                    raw_bars = client.get_time_price_series(
                        exchange=c.exchange,
                        token=c.token,
                        starttime=start_epoch,
                        endtime=end_epoch,
                        intrv=eff_interval,
                    )
                except Exception as exc:
                    errors.append(f"{c.tradingsymbol}: {exc}")
                    continue

                if raw_bars:
                    got_valid = False
                    exp_iso = c.expiry.isoformat() if isinstance(c.expiry, date) else str(c.expiry)[:10]
                    for rb in raw_bars:
                        candle = parse_shoonya_candle_row(rb)
                        if candle is None or candle.close <= 0:
                            continue
                        ts_ist = candle.timestamp.astimezone(IST) if candle.timestamp.tzinfo else IST.localize(candle.timestamp)
                        ts_floor = _floor_5m_ist(ts_ist) if interval_lbl == "5m" else ts_ist
                        if not (time(9, 15) <= ts_floor.time() <= time(15, 25)):
                            continue
                        bar_iso = ts_floor.isoformat()
                        sess_d = ts_floor.date().isoformat()
                        oi_v = self._extract_oi(rb)
                        all_rows.append(
                            {
                                "candle_key": make_candle_key(
                                    idx_name, exp_iso, int(c.strike), c.option_type, interval_lbl, bar_iso
                                ),
                                "session_date": sess_d,
                                "bar_ts": bar_iso,
                                "index_name": idx_name,
                                "expiry": exp_iso,
                                "strike": int(c.strike),
                                "option_type": c.option_type,
                                "interval": interval_lbl,
                                "exch": c.exchange,
                                "tsym": c.tradingsymbol,
                                "open": round(float(candle.open), 4),
                                "high": round(float(candle.high), 4),
                                "low": round(float(candle.low), 4),
                                "close": round(float(candle.close), 4),
                                "volume": max(0, int(candle.volume)),
                                "oi": max(0, int(oi_v)),
                                "source": "SHOONYA_TPSERIES",
                            }
                        )
                        idx_bars += 1
                        got_valid = True
                    if got_valid:
                        contracts_with_data += 1
                        idx_with_data += 1
                time_mod.sleep(0.03)

            by_index_stats[idx_name] = {
                "spot_range": [round(lo_spot, 2), round(hi_spot, 2)],
                "expiries": [e.isoformat() for e in exp_candidates],
                "contracts_checked": len(matching_contracts),
                "contracts_with_data": idx_with_data,
                "bars": idx_bars,
            }

        upserted = self.upsert_candles(all_rows) if all_rows else 0
        summary = {
            "ok": True,
            "start_date": start_d.isoformat(),
            "end_date": end_dt.date().isoformat(),
            "lookback_days": eff_days,
            "contracts_checked": contracts_checked,
            "contracts_with_data": contracts_with_data,
            "bars_upserted": upserted,
            "by_index": by_index_stats,
            "errors": errors[:20],
        }
        with self._lock:
            self.last_record_time_ist = end_dt.strftime("%Y-%m-%d %H:%M:%S")
            self.last_record_summary = summary
        logger.info(
            "Recorded real Shoonya option candles (%s..%s): contracts=%d/%d bars=%d",
            start_d.isoformat(),
            end_dt.date().isoformat(),
            contracts_with_data,
            contracts_checked,
            upserted,
        )
        return summary

    def _normalize_import_rows(
        self,
        raw_dicts: Iterable[Dict[str, Any]],
        *,
        source: str,
        default_index: Optional[str] = None,
        resample_to_5m: bool = True,
    ) -> Tuple[List[Dict[str, Any]], int, int]:
        """Parse arbitrary option CSV/Parquet row dicts into normalized 5m DB rows."""
        buckets: Dict[Tuple[str, str, int, str, datetime], Dict[str, Any]] = {}
        rows_read = 0
        skipped = 0

        for raw in raw_dicts:
            rows_read += 1
            lc = {str(k).strip().lower(): v for k, v in raw.items() if k is not None}

            ts_raw = (
                lc.get("timestamp")
                or lc.get("datetime")
                or lc.get("date_time")
                or lc.get("bar_ts")
                or lc.get("time_stamp")
            )
            dt = _parse_ist_timestamp(
                ts_raw,
                raw_date=lc.get("date") or lc.get("trade_date") or lc.get("session_date"),
                raw_time=lc.get("time") or lc.get("bar_time"),
            )
            if dt is None:
                skipped += 1
                continue
            if not (time(9, 15) <= dt.time() <= time(15, 30)):
                skipped += 1
                continue

            tsym = str(
                lc.get("tradingsymbol")
                or lc.get("tsym")
                or lc.get("ticker")
                or lc.get("contract")
                or lc.get("option_symbol")
                or ""
            ).strip()
            parsed = parse_option_symbol_fields(tsym, default_index=default_index) if tsym else {}

            idx_name = str(
                lc.get("index_name")
                or lc.get("index")
                or lc.get("underlying")
                or lc.get("symbol")
                or parsed.get("index_name")
                or default_index
                or ""
            ).strip().upper()
            if idx_name not in {"NIFTY", "BANKNIFTY", "SENSEX"}:
                p_idx = parse_option_symbol_fields(idx_name, default_index=default_index)
                idx_name = str(p_idx.get("index_name") or "")
                if not parsed and p_idx:
                    parsed = p_idx
            if idx_name not in {"NIFTY", "BANKNIFTY", "SENSEX"}:
                skipped += 1
                continue

            opt_raw = str(
                lc.get("option_type") or lc.get("opt_type") or lc.get("instrument_type") or lc.get("type") or lc.get("right") or parsed.get("option_type") or ""
            ).strip().upper()
            if opt_raw in {"C", "CALL", "CE"}:
                opt_t = "CE"
            elif opt_raw in {"P", "PUT", "PE"}:
                opt_t = "PE"
            else:
                skipped += 1
                continue

            stk_raw = lc.get("strike") or lc.get("strike_price") or lc.get("stk") or parsed.get("strike")
            try:
                strike = int(round(float(stk_raw)))
            except (TypeError, ValueError):
                skipped += 1
                continue
            if strike <= 0:
                skipped += 1
                continue

            exp_s = _parse_date_str(lc.get("expiry") or lc.get("expiry_date") or parsed.get("expiry") or "")

            try:
                cl = float(lc.get("close") or lc.get("c") or lc.get("ltp") or 0.0)
                if cl <= 0:
                    skipped += 1
                    continue
                op = float(lc.get("open") or lc.get("o") or cl)
                hi = float(lc.get("high") or lc.get("h") or max(op, cl))
                lo = float(lc.get("low") or lc.get("l") or min(op, cl))
                vol = int(float(lc.get("volume") or lc.get("vol") or lc.get("v") or 0))
                oi = int(float(lc.get("oi") or lc.get("open_interest") or lc.get("openinterest") or 0))
            except (TypeError, ValueError):
                skipped += 1
                continue

            b_dt = _floor_5m_ist(dt) if resample_to_5m else dt.replace(second=0, microsecond=0)
            b_key = (idx_name, exp_s, strike, opt_t, b_dt)
            cur = buckets.get(b_key)
            if cur is None:
                buckets[b_key] = {
                    "first_dt": dt,
                    "last_dt": dt,
                    "open": op,
                    "high": max(op, hi, lo, cl),
                    "low": min(op, hi, lo, cl),
                    "close": cl,
                    "volume": max(0, vol),
                    "oi": max(0, oi),
                    "exch": str(lc.get("exch") or lc.get("exchange") or BACKTEST_INDEX_SPECS[idx_name].opt_exchange).upper(),
                    "tsym": tsym,
                }
            else:
                if dt < cur["first_dt"]:
                    cur["first_dt"] = dt
                    cur["open"] = op
                if dt >= cur["last_dt"]:
                    cur["last_dt"] = dt
                    cur["close"] = cl
                    if oi > 0:
                        cur["oi"] = oi
                cur["high"] = max(cur["high"], op, hi, lo, cl)
                cur["low"] = min(cur["low"], op, hi, lo, cl)
                cur["volume"] += max(0, vol)
                if not cur["tsym"] and tsym:
                    cur["tsym"] = tsym

        out_rows: List[Dict[str, Any]] = []
        for (idx_name, exp_s, strike, opt_t, b_dt), agg in sorted(buckets.items(), key=lambda x: x[0][4]):
            bar_iso = b_dt.isoformat()
            out_rows.append(
                {
                    "candle_key": make_candle_key(idx_name, exp_s, strike, opt_t, "5m", bar_iso),
                    "session_date": b_dt.date().isoformat(),
                    "bar_ts": bar_iso,
                    "index_name": idx_name,
                    "expiry": exp_s,
                    "strike": strike,
                    "option_type": opt_t,
                    "interval": "5m",
                    "exch": agg["exch"],
                    "tsym": agg["tsym"],
                    "open": round(float(agg["open"]), 4),
                    "high": round(float(agg["high"]), 4),
                    "low": round(float(agg["low"]), 4),
                    "close": round(float(agg["close"]), 4),
                    "volume": int(agg["volume"]),
                    "oi": int(agg["oi"]),
                    "source": source,
                }
            )
        return out_rows, rows_read, skipped

    def import_option_file(
        self,
        file_path: str | Path,
        *,
        source: str = "KAGGLE_CSV",
        default_index: Optional[str] = None,
        resample_to_5m: bool = True,
    ) -> Dict[str, Any]:
        """Import a CSV, .csv.gz, ZIP (of CSVs), or Parquet option dataset into option_candles."""
        path = Path(file_path)
        if not path.exists():
            raise FileNotFoundError(f"Option archive file not found: {path}")

        suffix = "".join(path.suffixes).lower()
        total_read = 0
        total_skipped = 0
        total_upserted = 0
        files_done = 0

        def _ingest_csv_stream(text_stream: Iterable[str]) -> None:
            nonlocal total_read, total_skipped, total_upserted, files_done
            reader = csv.DictReader(text_stream)
            rows, n_read, n_skip = self._normalize_import_rows(
                reader,
                source=source,
                default_index=default_index,
                resample_to_5m=resample_to_5m,
            )
            total_read += n_read
            total_skipped += n_skip
            if rows:
                total_upserted += self.upsert_candles(rows)
            files_done += 1

        if suffix.endswith(".zip"):
            with zipfile.ZipFile(path, "r") as zf:
                for member in zf.namelist():
                    if not member.lower().endswith(".csv"):
                        continue
                    with zf.open(member, "r") as raw_f:
                        with io.TextIOWrapper(raw_f, encoding="utf-8", errors="ignore", newline="") as tf:
                            _ingest_csv_stream(tf)
        elif suffix.endswith(".csv.gz") or suffix.endswith(".gz"):
            with gzip.open(path, "rt", encoding="utf-8", errors="ignore", newline="") as tf:
                _ingest_csv_stream(tf)
        elif suffix.endswith(".parquet"):
            import pandas as pd  # Lazy import (optional engine dependency)

            df = pd.read_parquet(path)
            rows, n_read, n_skip = self._normalize_import_rows(
                df.to_dict(orient="records"),
                source=source,
                default_index=default_index,
                resample_to_5m=resample_to_5m,
            )
            total_read += n_read
            total_skipped += n_skip
            if rows:
                total_upserted += self.upsert_candles(rows)
            files_done += 1
        else:
            with open(path, "r", encoding="utf-8", errors="ignore", newline="") as tf:
                _ingest_csv_stream(tf)

        return {
            "ok": True,
            "file": str(path),
            "files_processed": files_done,
            "rows_read": total_read,
            "bars_upserted": total_upserted,
            "skipped_rows": total_skipped,
        }
