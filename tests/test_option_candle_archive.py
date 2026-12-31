"""Tests for the daily Shoonya real-option recorder, CSV importer, and real-price backtest lookup."""

from __future__ import annotations

import zipfile
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Dict, List

from fastapi.testclient import TestClient

from broker.instrument_mapper import InstrumentContract
from config.settings import IST, AppSettings
from database.connection import get_db
from main import TradingSystemOrchestrator
from scripts.backtest_nifty_04011 import (
    _build_supertrend_series,
    run_portfolio_daily_cap_backtest,
)
from scripts.backtest_orb import Candle
from services.option_candle_store import (
    OptionCandleStore,
    make_candle_key,
    parse_option_symbol_fields,
)
from ui.dashboard import create_app


def _ist(d: date, hh: int, mm: int) -> datetime:
    return IST.localize(datetime.combine(d, time(hh, mm, 0)))


def _make_spot_day_bars(d: date, anchor_close: float = 25000.0, breakout_idx: int = 3, step_pts: float = 40.0) -> List[Candle]:
    bars: List[Candle] = []
    # Warmup bars (prev day) so ST(10,4) initializes cleanly
    prev_d = d - timedelta(days=1)
    while prev_d.weekday() >= 5:
        prev_d -= timedelta(days=1)
    for k in range(25):
        tot_m = 13 * 60 + 15 + 5 * k
        hh, mm = tot_m // 60, tot_m % 60
        if hh > 15 or (hh == 15 and mm > 25):
            break
        px = anchor_close - 200.0
        bars.append(
            Candle(
                timestamp=_ist(prev_d, hh, mm),
                open=px,
                high=px + 10.0,
                low=px - 10.0,
                close=px,
                volume=1000,
                is_closed=True,
            )
        )

    cur_m = 9 * 60 + 15
    idx = 0
    while cur_m <= 15 * 60 + 20:
        hh, mm = cur_m // 60, cur_m % 60
        if idx == 0:
            cl = anchor_close
            op, hi, lo = anchor_close, anchor_close + 15.0, anchor_close - 15.0
        elif idx < breakout_idx:
            cl = anchor_close + 10.0
            op, hi, lo = anchor_close, cl + 10.0, anchor_close - 10.0
        else:
            cl = anchor_close + 140.0 + (idx - breakout_idx) * step_pts
            op, hi, lo = cl - 10.0, cl + 15.0, cl - 20.0
        bars.append(
            Candle(
                timestamp=_ist(d, hh, mm),
                open=op,
                high=hi,
                low=lo,
                close=cl,
                volume=1500,
                is_closed=True,
            )
        )
        cur_m += 5
        idx += 1
    return bars


def test_parse_option_symbol_and_upsert_lookup(tmp_path: Path) -> None:
    p1 = parse_option_symbol_fields("NIFTY22DEC26P25700")
    assert p1 == {"index_name": "NIFTY", "expiry": "2026-12-22", "strike": 25700, "option_type": "PE"}

    p2 = parse_option_symbol_fields("BANKNIFTY29DEC26C63400")
    assert p2 == {"index_name": "BANKNIFTY", "expiry": "2026-12-29", "strike": 63400, "option_type": "CE"}

    p3 = parse_option_symbol_fields("SENSEX26D1783800PE")
    assert p3 == {"index_name": "SENSEX", "expiry": "2026-12-17", "strike": 83800, "option_type": "PE"}

    p4 = parse_option_symbol_fields("NIFTY24DEC2625650CE")
    assert p4 == {"index_name": "NIFTY", "expiry": "2026-12-24", "strike": 25650, "option_type": "CE"}

    store = OptionCandleStore(tmp_path / "opt_data")
    try:
        d = date(2026, 12, 16)
        exp = date(2026, 12, 22)
        ts = _ist(d, 9, 30)
        row = {
            "candle_key": make_candle_key("NIFTY", exp.isoformat(), 25150, "CE", "5m", ts.isoformat()),
            "session_date": d.isoformat(),
            "bar_ts": ts.isoformat(),
            "index_name": "NIFTY",
            "expiry": exp.isoformat(),
            "strike": 25150,
            "option_type": "CE",
            "interval": "5m",
            "exch": "NFO",
            "tsym": "NIFTY22DEC26C25150",
            "open": 150.0,
            "high": 155.0,
            "low": 148.0,
            "close": 152.5,
            "volume": 5000,
            "oi": 120000,
            "source": "SHOONYA_TPSERIES",
        }
        assert store.upsert_candles([row, {**row, "close": 154.0}]) == 1
        stats = store.get_archive_stats()
        assert stats["ok"] is True
        assert stats["total_bars"] == 1
        assert stats["distinct_days"] == 1
        assert stats["by_index"]["NIFTY"]["bars"] == 1

        lookup = store.load_candles_lookup(d, d, ["NIFTY"])
        assert lookup[("NIFTY", exp, 25150, "CE", ts)] == (150.0, 155.0, 148.0, 154.0)
        assert lookup[("NIFTY", None, 25150, "CE", ts)] == (150.0, 155.0, 148.0, 154.0)
    finally:
        store.close()


def test_record_active_contracts_and_csv_zip_import(tmp_path: Path) -> None:
    store = OptionCandleStore(tmp_path / "rec_data")
    try:
        today_d = datetime.now(IST).date()
        exp_nf = today_d + timedelta(days=2)
        exp_sx = today_d + timedelta(days=1)

        class _FakeClient:
            def get_ltp(self, key: str) -> float:
                return 84000.0 if "841" in key else 25800.0

            def get_time_price_series(
                self,
                exchange: str,
                token: str,
                starttime: int | None = None,
                endtime: int | None = None,
                intrv: str = "5",
                **kwargs: Any,
            ) -> List[Dict[str, Any]]:
                d_str = today_d.strftime("%d-%m-%Y")
                if token in {"26000", "26009"}:
                    return [
                        {"time": f"{d_str} 09:15:00", "into": "25800", "inth": "25820", "intl": "25790", "intc": "25800", "intv": "100"},
                    ]
                if token == "OPT-NF-25800CE":
                    return [
                        {"time": f"{d_str} 09:20:00", "into": "180.0", "inth": "195.0", "intl": "175.0", "intc": "190.0", "intv": "2500", "intoi": "54000"},
                        {"time": f"{d_str} 09:25:00", "into": "190.0", "inth": "205.0", "intl": "188.0", "intc": "202.0", "intv": "3100", "intoi": "56000"},
                    ]
                if token == "OPT-SX-84000PE":
                    return [
                        {"time": f"{d_str} 09:20:00", "into": "310.0", "inth": "325.0", "intl": "305.0", "intc": "320.0", "intv": "900", "intoi": "18000"},
                    ]
                return []

        class _FakeMapper:
            cached_count = 2
            _resolved_expiries = {"NIFTY": exp_nf, "SENSEX": exp_sx}
            _contracts = {
                ("NIFTY", exp_nf, "CE", 25800): InstrumentContract(
                    index_name="NIFTY",
                    tradingsymbol="NIFTY22DEC26C25800",
                    token="OPT-NF-25800CE",
                    exchange="NFO",
                    lot_size=65,
                    strike=25800,
                    option_type="CE",
                    expiry=exp_nf,
                ),
                ("SENSEX", exp_sx, "PE", 84000): InstrumentContract(
                    index_name="SENSEX",
                    tradingsymbol="SENSEX26D1784000PE",
                    token="OPT-SX-84000PE",
                    exchange="BFO",
                    lot_size=20,
                    strike=84000,
                    option_type="PE",
                    expiry=exp_sx,
                ),
            }

        res = store.record_active_contracts_from_shoonya(
            _FakeClient(),
            _FakeMapper(),
            indices=("NIFTY", "SENSEX"),
            lookback_days=1,
            strike_radius=2,
            spot_hints={"NIFTY": 25800.0, "SENSEX": 84000.0},
        )
        assert res["ok"] is True
        assert res["bars_upserted"] == 4  # 3 option bars + 1 real NIFTY_SPOT bar
        assert res["contracts_checked"] == 2
        assert res["contracts_with_data"] == 2

        # Import zipped 1m CSV and confirm 1m->5m aggregation + tradingsymbol parsing
        zip_path = tmp_path / "kaggle_options.zip"
        csv_body = (
            "timestamp,tradingsymbol,open,high,low,close,volume,oi\n"
            "2026-12-10 09:20:00,NIFTY15DEC2625500CE,110.0,115.0,109.0,114.0,100,5000\n"
            "2026-12-10 09:21:00,NIFTY15DEC2625500CE,114.0,122.0,113.0,118.0,150,5100\n"
            "2026-12-10 09:24:00,NIFTY15DEC2625500CE,118.0,120.0,107.0,119.5,200,5200\n"
        )
        with zipfile.ZipFile(zip_path, "w") as zf:
            zf.writestr("nifty_dec.csv", csv_body)

        imp = store.import_option_file(zip_path, source="KAGGLE_CSV")
        assert imp["ok"] is True
        assert imp["bars_upserted"] == 1
        lu = store.load_candles_lookup(date(2026, 12, 10), date(2026, 12, 10), ["NIFTY"])
        bar_ts = IST.localize(datetime(2026, 12, 10, 9, 20))
        assert lu[("NIFTY", date(2026, 12, 15), 25500, "CE", bar_ts)] == (110.0, 122.0, 107.0, 119.5)
    finally:
        store.close()


def test_real_option_bars_override_bs_and_orchestrator_api(tmp_path: Path) -> None:
    d_real = date(2026, 12, 16)  # Wednesday
    d_bs = date(2026, 12, 18)    # Friday (same week, unrecorded -> fallback BS_MODEL)
    nf_bars = _make_spot_day_bars(d_real, anchor_close=25000.0, breakout_idx=2, step_pts=40.0) + _make_spot_day_bars(
        d_bs, anchor_close=25000.0, breakout_idx=2, step_pts=40.0
    )[18:]
    st_map = _build_supertrend_series(nf_bars, period=10, multiplier=4.0)
    vix_map = {b.timestamp: 14.5 for b in nf_bars}

    # Entry bar on d_real is 09:25 (idx 2, spot=25140 -> strike 25150 CE), exit EOD at 15:20
    real_bars: Dict[Any, Any] = {}
    for b in nf_bars:
        if b.timestamp.date() != d_real:
            continue
        if b.timestamp.time() == time(9, 25):
            real_bars[("NIFTY", None, 25150, "CE", b.timestamp)] = (200.0, 208.0, 198.0, 205.0)
        elif b.timestamp.time() == time(15, 20):
            real_bars[("NIFTY", None, 25150, "CE", b.timestamp)] = (310.0, 325.0, 305.0, 320.0)
        else:
            real_bars[("NIFTY", None, 25150, "CE", b.timestamp)] = (210.0, 230.0, 205.0, 225.0)

    trades, _ = run_portfolio_daily_cap_backtest(
        indices=("NIFTY",),
        lots=1,
        daily_loss_cap=5000.0,
        candles_by_idx={"NIFTY": nf_bars},
        st10_4_by_idx={"NIFTY": st_map},
        vix_map=vix_map,
        per_index_loss_caps={"NIFTY": 5000.0},
        combined_profit_lock_start=0.0,
        real_option_bars=real_bars,
    )
    t_real = [t for t in trades if t["date"] == d_real.isoformat()]
    assert len(t_real) == 1
    assert t_real[0]["price_source"] == "REAL_OPTION"
    assert round(float(t_real[0]["in_px"]), 2) == 206.0  # 205.0 + 1.0 ENTRY_SLIPPAGE_PTS
    assert round(float(t_real[0]["out_px"]), 2) == 320.0

    t_bs = [t for t in trades if t["date"] == d_bs.isoformat()]
    assert len(t_bs) == 1
    assert t_bs[0]["price_source"] == "BS_MODEL"

    # Verify orchestrator schedule milestone & FastAPI endpoints
    settings = AppSettings(
        mode="PAPER",
        token_file_path=str(tmp_path / "tok.json"),
        data_dir=str(tmp_path / "data"),
        log_dir=str(tmp_path / "logs"),
    )
    orch = TradingSystemOrchestrator(settings=settings)
    try:
        assert orch._milestone_scheduled_time("option_archive") == time(15, 32, 0)
        app = create_app(orch)
        app.dependency_overrides[get_db] = lambda: None
        with TestClient(app) as client:
            r_stats = client.get("/api/options/archive/stats")
            assert r_stats.status_code == 200
            assert r_stats.json()["ok"] is True
    finally:
        orch.stop()


def test_lazy_option_candle_lookup_bounded_memory(tmp_path: Path) -> None:
    store = OptionCandleStore(tmp_path / "lazy_data")
    try:
        d1 = date(2026, 12, 16)
        d_miss = date(2026, 12, 17)
        exp = date(2026, 12, 22)
        ts = IST.localize(datetime(2026, 12, 16, 9, 25))

        # Empty store returns falsy lookup
        empty_lu = store.create_lazy_lookup(d1, d_miss, ["NIFTY"], interval="5m", max_contracts=1)
        assert not empty_lu
        assert empty_lu.get(("NIFTY", exp, 25150, "CE", ts)) is None

        rows = [
            {
                "candle_key": make_candle_key("NIFTY", exp.isoformat(), 25150, "CE", "5m", ts.isoformat()),
                "index_name": "NIFTY",
                "expiry": exp.isoformat(),
                "strike": 25150,
                "option_type": "CE",
                "exch": "NFO",
                "tsym": "NIFTY22DEC26C25150",
                "interval": "5m",
                "session_date": d1.isoformat(),
                "bar_ts": ts.isoformat(),
                "open": 150.0,
                "high": 158.0,
                "low": 149.0,
                "close": 156.0,
                "volume": 1000,
                "oi": 50000,
                "source": "SHOONYA_TPSERIES",
            },
            {
                "candle_key": make_candle_key("NIFTY", exp.isoformat(), 25200, "PE", "5m", ts.isoformat()),
                "index_name": "NIFTY",
                "expiry": exp.isoformat(),
                "strike": 25200,
                "option_type": "PE",
                "exch": "NFO",
                "tsym": "NIFTY22DEC26P25200",
                "interval": "5m",
                "session_date": d1.isoformat(),
                "bar_ts": ts.isoformat(),
                "open": 130.0,
                "high": 136.0,
                "low": 128.0,
                "close": 134.0,
                "volume": 1200,
                "oi": 60000,
                "source": "SHOONYA_TPSERIES",
            },
        ]
        assert store.upsert_candles(rows) == 2

        lu = store.create_lazy_lookup(d1, d_miss, ["NIFTY"], interval="5m", max_contracts=1)
        assert bool(lu) is True

        # Exact & fallback hits
        assert lu.get(("NIFTY", exp, 25150, "CE", ts)) == (150.0, 158.0, 149.0, 156.0)
        assert lu.get(("NIFTY", None, 25150, "CE", ts)) == (150.0, 158.0, 149.0, 156.0)

        # Missing date short-circuits with zero DB calls
        calls = 0
        orig_load = store.load_contract_day

        def _counting_load(*args: Any, **kwargs: Any) -> Any:
            nonlocal calls
            calls += 1
            return orig_load(*args, **kwargs)

        store.load_contract_day = _counting_load  # type: ignore[method-assign]
        try:
            ts_miss = IST.localize(datetime(2026, 12, 17, 9, 25))
            assert lu.get(("NIFTY", exp, 25150, "CE", ts_miss)) is None
            assert calls == 0

            # Second distinct contract loads and evicts first because max_contracts=1
            assert lu.get(("NIFTY", exp, 25200, "PE", ts)) == (130.0, 136.0, 128.0, 134.0)
            assert calls == 1
            assert len(lu._cache) == 1
            assert ("NIFTY", d1, 25150, "CE") not in lu._cache
            assert ("NIFTY", d1, 25200, "PE") in lu._cache
        finally:
            store.load_contract_day = orig_load  # type: ignore[method-assign]
    finally:
        store.close()
