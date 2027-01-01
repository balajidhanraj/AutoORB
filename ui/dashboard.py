"""FastAPI routes and REST API for the live Shoonya ORB trading terminal UI."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

TEMPLATES_DIR = Path(__file__).resolve().parent / "templates"
STATIC_DIR = Path(__file__).resolve().parent / "static"


class BrokerConnectRequest(BaseModel):
    user_id: str
    password: str
    totp_secret: str
    secret_key: str
    account_id: str = ""
    api_key: str = ""
    sebi_algo_id: str = ""


class BrokerFundsRequest(BaseModel):
    amount: float
    action: str = "add"


class BrokerOrderRequest(BaseModel):
    exchange: str = "NSE"
    tradingsymbol: str = "TCS-EQ"
    buy_or_sell: str = "B"
    quantity: int = 1
    price_type: str = "LMT"
    price: float = 0.0
    product_type: str = "C"


class OrbWindowRequest(BaseModel):
    minutes: int = 15


class OrbAnchorRequest(BaseModel):
    start_time: str = "09:15"
    minutes: int = 15


class EntryCutoffRequest(BaseModel):
    cutoff_time: str = "14:15"


class AutoTriggerRequest(BaseModel):
    index_name: str = "BANKNIFTY"
    signal_type: Optional[str] = "AUTO"


class PositionExitRequest(BaseModel):
    index_name: str = "NIFTY"


class ModifySlRequest(BaseModel):
    index_name: str = "NIFTY"
    sl_trigger_price: float


class SetLotsRequest(BaseModel):
    index_name: str = "NIFTY"
    lots: int = 2


class SetProductTypeRequest(BaseModel):
    index_name: str = "NIFTY"
    product_type: str = "NRML"


class ScheduleMilestoneRequest(BaseModel):
    milestone: str = "all"
    action: str = "restart"


class SyncBackupIpRequest(BaseModel):
    ip: str = ""


class MaxDailyLossRequest(BaseModel):
    amount: Optional[float] = None


class ResetRiskRequest(BaseModel):
    reset_type: str = "all"


class EnabledIndicesRequest(BaseModel):
    nifty: Optional[bool] = None
    banknifty: Optional[bool] = None
    sensex: Optional[bool] = None


class WeekdayScheduleRequest(BaseModel):
    enabled: Optional[bool] = None
    index_weekdays: Optional[Dict[str, List[str]]] = None
    index_weekday_band_pct: Optional[Dict[str, Dict[str, float]]] = None


class OptionArchiveRecordRequest(BaseModel):
    lookback_days: int = 1
    strike_radius: int = 6
    indices: Optional[List[str]] = None


class OptionArchiveImportRequest(BaseModel):
    file_path: str
    source: str = "KAGGLE_CSV"
    default_index: Optional[str] = None
    resample_to_5m: bool = True


class StrategyConfigRequest(BaseModel):
    orb_start_time: Optional[str] = None
    orb_window_minutes: Optional[int] = None
    entry_start_time: Optional[str] = None
    entry_cutoff_time: Optional[str] = None
    nifty_htf_entry_start_time: Optional[str] = None
    auto_squareoff_time: Optional[str] = None
    min_india_vix: Optional[float] = None
    min_orb_range_pct: Optional[float] = None
    max_orb_range_pct: Optional[float] = None
    rsi_bull_threshold: Optional[float] = None
    rsi_bear_threshold: Optional[float] = None
    daily_bias_filter: Optional[bool] = None
    use_ema_filter: Optional[bool] = None
    min_candle_body_ratio: Optional[float] = None
    require_vwap_slope: Optional[bool] = None
    min_vwap_slope_pct: Optional[float] = None
    use_supertrend_filter: Optional[bool] = None
    supertrend_period: Optional[int] = None
    supertrend_multiplier: Optional[float] = None
    nifty_use_htf_swing_hybrid: Optional[bool] = None
    nifty_use_ema_body_filter: Optional[bool] = None
    nifty_htf_swing_len: Optional[int] = None
    nifty_htf_break_buf_atr: Optional[float] = None
    nifty_htf_stop_atr_mult: Optional[float] = None
    nifty_htf_opt_sl_cap: Optional[float] = None
    nifty_htf_max_trades_per_day: Optional[int] = None
    strategy_profile: Optional[str] = None
    nifty_04011_pct: Optional[float] = None
    nifty_04011_max_trades_per_day: Optional[int] = None
    nifty_04011_be_after_time: Optional[str] = None
    nifty_04011_be_trigger_mtm: Optional[float] = None
    nifty_04011_be_lock_mtm: Optional[float] = None
    nifty_04011_profit_lock_tiers: Optional[str] = None
    combined_profit_lock_enabled: Optional[bool] = None
    combined_profit_lock_start_mtm: Optional[float] = None
    combined_profit_lock_step_mtm: Optional[float] = None
    combined_profit_lock_ratio: Optional[float] = None
    gann_box_mode: Optional[str] = None
    gann_confirm_candles: Optional[int] = None
    gann_hold_candles: Optional[int] = None
    gann_warmup_minutes: Optional[int] = None
    gann_use_htf_view_protection: Optional[bool] = None
    gann_stop_atr_mult: Optional[float] = None
    max_trades_per_day: Optional[int] = None
    max_weekly_losses: Optional[int] = None
    tuesday_expiry_boost: Optional[bool] = None
    banknifty_be_pyramiding: Optional[bool] = None
    allow_concurrent_indices: Optional[bool] = None
    nifty_target_premium: Optional[float] = None
    banknifty_target_premium: Optional[float] = None
    sensex_target_premium: Optional[float] = None
    nifty_itm_offset: Optional[int] = None
    banknifty_itm_offset: Optional[int] = None
    sensex_itm_offset: Optional[int] = None
    roll_0dte_to_next_expiry: Optional[bool] = None
    atm_on_0dte_roll: Optional[bool] = None
    use_weekday_schedule: Optional[bool] = None
    index_weekdays: Optional[Dict[str, List[str]]] = None
    index_weekday_band_pct: Optional[Dict[str, Dict[str, float]]] = None


class BacktestRunRequest(BaseModel):
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    lookback_days: Optional[int] = None
    data_source: str = "AUTO"
    force_refresh: bool = False
    use_real_options: bool = True
    lots: Optional[int] = None
    capital: Optional[float] = None
    orb_start_time: Optional[str] = None
    orb_window_minutes: Optional[int] = None
    entry_start_time: Optional[str] = None
    entry_cutoff_time: Optional[str] = None
    nifty_htf_entry_start_time: Optional[str] = None
    auto_squareoff_time: Optional[str] = None
    max_trades_per_day: Optional[int] = None
    daily_loss_limit: Optional[float] = None
    indices: Optional[list] = None
    use_live_gates: bool = True
    save: bool = False
    min_india_vix: Optional[float] = None
    min_orb_range_pct: Optional[float] = None
    max_orb_range_pct: Optional[float] = None
    rsi_bull_threshold: Optional[float] = None
    rsi_bear_threshold: Optional[float] = None
    use_ema_filter: Optional[bool] = None
    min_candle_body_ratio: Optional[float] = None
    require_vwap_slope: Optional[bool] = None
    min_vwap_slope_pct: Optional[float] = None
    use_supertrend_filter: Optional[bool] = None
    supertrend_period: Optional[int] = None
    supertrend_multiplier: Optional[float] = None
    nifty_use_htf_swing_hybrid: Optional[bool] = None
    tuesday_expiry_boost: Optional[bool] = None
    strategy_profile: Optional[str] = None
    nifty_04011_pct: Optional[float] = None
    nifty_04011_max_trades_per_day: Optional[int] = None
    nifty_04011_be_after_time: Optional[str] = None
    nifty_04011_be_trigger_mtm: Optional[float] = None
    nifty_04011_be_lock_mtm: Optional[float] = None
    nifty_04011_profit_lock_tiers: Optional[str] = None
    combined_profit_lock_enabled: Optional[bool] = None
    combined_profit_lock_start_mtm: Optional[float] = None
    combined_profit_lock_step_mtm: Optional[float] = None
    combined_profit_lock_ratio: Optional[float] = None
    gann_box_mode: Optional[str] = None
    gann_confirm_candles: Optional[int] = None
    gann_hold_candles: Optional[int] = None
    gann_warmup_minutes: Optional[int] = None
    gann_use_htf_view_protection: Optional[bool] = None
    gann_stop_atr_mult: Optional[float] = None
    use_weekday_schedule: Optional[bool] = None
    index_weekdays: Optional[Dict[str, List[str]]] = None
    index_weekday_band_pct: Optional[Dict[str, Dict[str, float]]] = None
    nifty_itm_offset: Optional[int] = None
    banknifty_itm_offset: Optional[int] = None
    sensex_itm_offset: Optional[int] = None
    roll_0dte_to_next_expiry: Optional[bool] = None
    atm_on_0dte_roll: Optional[bool] = None


def create_app(orchestrator: Any) -> FastAPI:
    """Build and return the FastAPI web dashboard application."""
    from api.auth_router import router as auth_router
    from api.broker_router import router as broker_router
    from api.risk_router import router as risk_router
    from api.trades_router import router as trades_router
    from database.connection import get_db, init_db

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        if get_db not in _app.dependency_overrides:
            import asyncio as _asyncio
            import logging as _logging

            _log = _logging.getLogger("shoonya_orb.ui")
            for attempt in range(1, 3):
                try:
                    await init_db()
                    break
                except Exception as exc:
                    _log.error("Database init_db() attempt %d/2 failed: %s", attempt, exc)
                    if attempt < 2:
                        await _asyncio.sleep(2.0)
        yield

    app = FastAPI(title="Shoonya ORB Algo Terminal", version="2.0.0", lifespan=lifespan)
    app.state.last_backtest_result = None
    templates = Jinja2Templates(directory=str(TEMPLATES_DIR))

    raw_origins = os.getenv("CORS_ORIGINS", "*").strip()
    allow_origins = ["*"] if raw_origins == "*" else [o.strip() for o in raw_origins.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allow_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Mount multi-tenant production routers
    app.include_router(auth_router)
    app.include_router(broker_router)
    app.include_router(risk_router)
    app.include_router(trades_router)

    STATIC_DIR.mkdir(exist_ok=True)
    app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", response_class=HTMLResponse)
    def index(request: Request) -> HTMLResponse:
        snapshot = orchestrator.get_status_snapshot()
        return templates.TemplateResponse(
            request=request,
            name="index.html",
            context={"snapshot": snapshot},
        )

    @app.get("/app", response_class=HTMLResponse)
    @app.get("/mobile", response_class=HTMLResponse)
    def mobile_app_view(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request=request,
            name="mobile_app.html",
            context={},
        )

    @app.get("/download/apk")
    def download_apk() -> Response:
        apk_path = Path(__file__).resolve().parent.parent / "builds" / "app-debug.apk"
        if apk_path.exists():
            return FileResponse(
                path=str(apk_path),
                filename="AutoORB-debug.apk",
                media_type="application/vnd.android.package-archive",
                headers={"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"},
            )
        release_url = os.getenv(
            "APK_DOWNLOAD_URL",
            "https://github.com/balajidhanraj/AutoORB/releases/download/latest-apk/AutoORB-debug.apk",
        )
        return RedirectResponse(url=release_url, status_code=302)

    @app.get("/backtest", response_class=HTMLResponse)
    def backtest_view(request: Request) -> HTMLResponse:
        return templates.TemplateResponse(
            request=request,
            name="backtest.html",
            context={},
        )

    @app.get("/api/status")
    def api_status() -> JSONResponse:
        return JSONResponse(content=orchestrator.get_status_snapshot())

    @app.post("/api/dashboard/refresh")
    def api_dashboard_refresh() -> JSONResponse:
        snap = orchestrator.refresh_dashboard_snapshot()
        return JSONResponse(
            content={
                "ok": True,
                "message": "Dashboard refreshed",
                "snapshot": snap,
            }
        )

    @app.get("/api/logs")
    def api_logs(limit: int = 150) -> JSONResponse:
        from utils.logger import get_recent_logs
        logs = get_recent_logs(limit=limit)
        return JSONResponse(content={"ok": True, "count": len(logs), "logs": logs})

    @app.post("/api/kill-switch")
    def api_kill_switch() -> JSONResponse:
        orchestrator.trigger_kill_switch(reason="MANUAL_UI_KILL_SWITCH")
        return JSONResponse(
            content={
                "ok": True,
                "message": "Emergency kill switch executed",
                "snapshot": orchestrator.get_status_snapshot(),
            }
        )

    @app.post("/api/oauth-login")
    def api_oauth_login() -> JSONResponse:
        try:
            token = orchestrator.run_daily_login(force_refresh=True, claim_if_transferred=True)
        except TypeError:
            token = orchestrator.run_daily_login(force_refresh=True)
        return JSONResponse(
            content={
                "ok": bool(token),
                "oauth_status": orchestrator.auth.last_login_status,
                "token_date": orchestrator.auth.last_token_date,
            }
        )

    @app.post("/api/session/reclaim")
    def api_reclaim_session() -> JSONResponse:
        ok, msg = orchestrator.reclaim_broker_session()
        return JSONResponse(
            content={
                "ok": bool(ok),
                "message": msg,
                "snapshot": orchestrator.get_status_snapshot(),
            }
        )

    @app.post("/api/toggle-mode")
    def api_toggle_mode() -> JSONResponse:
        changed, msg = orchestrator.toggle_mode()
        if not changed:
            raise HTTPException(status_code=409, detail=msg)
        return JSONResponse(
            content={
                "ok": True,
                "mode": orchestrator.settings.mode,
                "message": msg,
            }
        )

    @app.get("/api/trades/csv")
    def api_trades_csv() -> Response:
        csv_path = orchestrator.risk_manager.export_daily_trades_csv()
        csv_text = csv_path.read_text(encoding="utf-8")
        return Response(
            content=csv_text,
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{csv_path.name}"'},
        )

    @app.get("/api/slippage/summary")
    def api_slippage_summary(days: int = 28, mode: Optional[str] = None) -> JSONResponse:
        summary = orchestrator.risk_manager.get_slippage_audit_summary(
            days=days, mode_filter=mode
        )
        return JSONResponse(content={"ok": True, **summary})

    @app.get("/api/slippage/csv")
    def api_slippage_csv(days: int = 28, mode: Optional[str] = None) -> Response:
        csv_text = orchestrator.risk_manager.export_slippage_ledger_csv(
            days=days, mode_filter=mode
        )
        return Response(
            content=csv_text,
            media_type="text/csv",
            headers={"Content-Disposition": 'attachment; filename="autoorb_live_slippage_audit.csv"'},
        )

    def _build_broker_archive_comparison(
        trades: List[Dict[str, Any]],
        start_date_str: str = "",
        end_date_str: str = "",
    ) -> Dict[str, Any]:
        store = getattr(orchestrator, "broker_archive", None)
        s_str = str(start_date_str or "").strip()[:10]
        e_str = str(end_date_str or "").strip()[:10]
        if store is None or not hasattr(store, "query_archive"):
            return {
                "ok": False,
                "start_date": s_str,
                "end_date": e_str,
                "archived_days": 0,
                "total_orders": 0,
                "total_trades": 0,
                "total_positions": 0,
                "live_realized_pnl": 0.0,
                "live_unrealized_pnl": 0.0,
                "live_total_pnl": 0.0,
                "overlap_bt_net_pnl": 0.0,
                "overlap_bt_trades": 0,
                "last_sync_ist": None,
                "by_date": [],
            }
        try:
            arch = store.query_archive(
                start_date=s_str or None,
                end_date=e_str or None,
                limit=500,
            )
        except Exception as exc:
            arch = {"ok": False, "error": str(exc), "summary": {}, "by_date": []}

        summary = arch.get("summary") or {}
        by_date = arch.get("by_date") or []

        bt_by_date: Dict[str, Dict[str, Any]] = {}
        for tr in trades or []:
            d_str = str(tr.get("date") or "").strip()[:10]
            if not d_str:
                continue
            pnl = float(tr.get("net") if tr.get("net") is not None else tr.get("net_pnl") or tr.get("pnl") or 0.0)
            b = bt_by_date.setdefault(d_str, {"net": 0.0, "trades": 0})
            b["net"] = round(b["net"] + pnl, 2)
            b["trades"] += 1

        enriched_days: List[Dict[str, Any]] = []
        overlap_bt_net = 0.0
        overlap_bt_trades = 0
        for row in by_date:
            d_str = str(row.get("date") or "")[:10]
            bt_info = bt_by_date.get(d_str, {"net": 0.0, "trades": 0})
            live_tot = float(row.get("total_pnl") or 0.0)
            bt_net = float(bt_info["net"])
            overlap_bt_net = round(overlap_bt_net + bt_net, 2)
            overlap_bt_trades += int(bt_info["trades"])
            enriched_days.append(
                {
                    **row,
                    "bt_net_pnl": bt_net,
                    "bt_trades": int(bt_info["trades"]),
                    "delta_pnl": round(live_tot - bt_net, 2),
                }
            )

        return {
            "ok": bool(arch.get("ok")),
            "start_date": s_str,
            "end_date": e_str,
            "archived_days": len(enriched_days),
            "total_orders": int(summary.get("total_orders") or 0),
            "total_trades": int(summary.get("total_trades") or 0),
            "total_positions": int(summary.get("total_positions") or 0),
            "live_realized_pnl": round(float(summary.get("total_realized_pnl") or 0.0), 2),
            "live_unrealized_pnl": round(float(summary.get("total_unrealized_pnl") or 0.0), 2),
            "live_total_pnl": round(float(summary.get("total_pnl") or 0.0), 2),
            "overlap_bt_net_pnl": round(overlap_bt_net, 2),
            "overlap_bt_trades": overlap_bt_trades,
            "last_sync_ist": getattr(store, "last_archive_time_ist", None),
            "by_date": enriched_days[:30],
        }

    @app.get("/api/backtest/trades")
    def api_backtest_trades() -> JSONResponse:
        import json
        from engine.backtest_insights import compute_backtest_insights

        eff_cap = float(getattr(orchestrator.settings, "capital", 100000.0) or 100000.0)
        cached = getattr(app.state, "last_backtest_result", None)
        if cached and isinstance(cached, dict) and cached.get("trades") is not None:
            data = cached["trades"]
            cached_meta = cached.get("meta") or {}
            meta_cap = float(cached_meta.get("capital") or eff_cap or 100000.0)
            insights = cached.get("insights") or compute_backtest_insights(data, capital=meta_cap)
            ba_cmp = _build_broker_archive_comparison(
                data,
                cached_meta.get("start_date", ""),
                cached_meta.get("end_date", ""),
            )
            return JSONResponse(
                content={
                    "ok": True,
                    "count": len(data),
                    "trades": data,
                    "summary": cached.get("summary") or {},
                    "insights": insights,
                    "broker_archive": ba_cmp,
                    "data_source": cached.get("data_source", "IN_MEMORY"),
                    "meta": cached_meta,
                }
            )

        p = Path("data/backtest/all_trades_180d.json")
        meta_path = Path("data/backtest/backtest_meta.json")
        meta = {}
        if meta_path.exists():
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
            except Exception:
                meta = {}
        meta_cap = float(meta.get("capital") or eff_cap or 100000.0)
        if p.exists():
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
                summary = meta.get("summary")
                if summary is None:
                    try:
                        from scripts.update_backtest_data import compute_metrics
                        summary = compute_metrics(data)
                    except Exception:
                        summary = {}
                insights = compute_backtest_insights(data, capital=meta_cap)
                ba_cmp = _build_broker_archive_comparison(
                    data,
                    meta.get("start_date", ""),
                    meta.get("end_date", ""),
                )
                return JSONResponse(
                    content={
                        "ok": True,
                        "count": len(data),
                        "trades": data,
                        "summary": summary,
                        "insights": insights,
                        "broker_archive": ba_cmp,
                        "data_source": meta.get("data_source", "LOCAL_CACHE"),
                        "meta": meta,
                    }
                )
            except Exception as e:
                return JSONResponse(status_code=500, content={"ok": False, "error": str(e)})
        return JSONResponse(
            content={
                "ok": True,
                "count": 0,
                "trades": [],
                "summary": {},
                "insights": compute_backtest_insights([], capital=meta_cap),
                "data_source": "NONE",
                "meta": meta,
            }
        )

    @app.post("/api/backtest/run")
    def api_run_backtest(payload: Optional[BacktestRunRequest] = None) -> JSONResponse:
        import json
        from datetime import date as date_cls, datetime as dt_cls, timedelta as td_cls
        try:
            from config.settings import IST
            from engine.backtest_insights import (
                compute_backtest_insights,
                fetch_market_data_on_the_fly,
                run_strategy_backtest,
            )
            from scripts.update_backtest_data import compute_metrics

            req = payload or BacktestRunRequest()
            cfg = orchestrator.get_strategy_config() if req.use_live_gates and hasattr(orchestrator, "get_strategy_config") else {}

            def pick(name: str, fallback: Any) -> Any:
                val = getattr(req, name, None)
                if val is not None:
                    return val
                return cfg.get(name, fallback)

            strat_prof_val = str(
                pick("strategy_profile", "NIFTY_04011_ST" if req.use_live_gates else "DUAL_ORB_HYBRID")
                or "NIFTY_04011_ST"
            ).strip().upper()
            default_start = "09:20" if strat_prof_val == "NIFTY_04011_ST" else "09:30"
            default_cut = "14:00" if strat_prof_val == "NIFTY_04011_ST" else "15:00"
            default_mult = 4.0 if strat_prof_val == "NIFTY_04011_ST" else 3.0

            if req.indices:
                req_set = {str(x).upper() for x in req.indices}
                active_indices = tuple(idx for idx in ("NIFTY", "BANKNIFTY", "SENSEX") if idx in req_set)
            elif req.use_live_gates and hasattr(orchestrator, "risk_manager"):
                enabled_map = orchestrator.risk_manager.get_enabled_indices()
                active_indices = tuple(idx for idx in ("NIFTY", "BANKNIFTY", "SENSEX") if enabled_map.get(idx, True))
            else:
                active_indices = ("NIFTY", "BANKNIFTY", "SENSEX")
            if not active_indices:
                active_indices = ("NIFTY",)

            start_d = date_cls.fromisoformat(req.start_date) if req.start_date else None
            end_d = date_cls.fromisoformat(req.end_date) if req.end_date else None

            candles_by_index, vix_map, data_meta = fetch_market_data_on_the_fly(
                client=getattr(orchestrator, "client", None),
                indices=active_indices,
                start_date=start_d,
                end_date=end_d,
                lookback_days=req.lookback_days,
                data_source=req.data_source,
                force_refresh=req.force_refresh,
            )

            filter_start = start_d
            if filter_start is None and req.lookback_days:
                cov_end = data_meta.get("coverage_end")
                anchor_end = end_d or (date_cls.fromisoformat(cov_end) if cov_end else dt_cls.now(IST).date())
                filter_start = anchor_end - td_cls(days=max(1, int(req.lookback_days)))

            entry_start_val = pick("entry_start_time", default_start)
            entry_cut_val = pick("entry_cutoff_time", default_cut)
            nifty_start_val = (
                req.nifty_htf_entry_start_time
                if req.nifty_htf_entry_start_time is not None
                else (cfg.get("nifty_htf_entry_start_time") if req.use_live_gates and req.entry_start_time is None else entry_start_val)
            )
            orb_start_val = pick("orb_start_time", "09:15")
            orb_min_val = int(pick("orb_window_minutes", 5 if strat_prof_val == "NIFTY_04011_ST" else 15))
            squareoff_val = pick("auto_squareoff_time", "15:20")
            max_tr_val = int(pick("max_trades_per_day", 4))
            eff_lots = req.lots
            if eff_lots is None and hasattr(orchestrator, "risk_manager"):
                rm = orchestrator.risk_manager
                eff_lots = rm.custom_lots.get("NIFTY") or rm.calculate_dynamic_lots("NIFTY")
            daily_risk_val = float(
                req.daily_loss_limit
                if req.daily_loss_limit is not None
                else (
                    float(max(1, eff_lots or 1) * 5000.0)
                    if strat_prof_val == "NIFTY_04011_ST"
                    else getattr(orchestrator.settings, "max_daily_loss", 10000.0)
                )
            )
            eff_cap = float(
                req.capital
                if req.capital is not None
                else (getattr(orchestrator.settings, "capital", 100000.0) or 100000.0)
            )

            use_wd_sched = (
                bool(req.use_weekday_schedule)
                if req.use_weekday_schedule is not None
                else (
                    bool(cfg.get("use_weekday_schedule", True))
                    if (req.use_live_gates and strat_prof_val == "NIFTY_04011_ST")
                    else False
                )
            )
            nf_itm_val = max(0, int(pick("nifty_itm_offset", 100)))
            bnf_itm_val = max(0, int(pick("banknifty_itm_offset", 200)))
            sx_itm_val = max(0, int(pick("sensex_itm_offset", 200)))
            roll_0dte_val = bool(pick("roll_0dte_to_next_expiry", True))
            atm_0dte_val = bool(pick("atm_on_0dte_roll", True))
            eff_wd_map = (
                req.index_weekdays
                if req.index_weekdays is not None
                else cfg.get("index_weekdays")
            )
            eff_band_map = (
                req.index_weekday_band_pct
                if req.index_weekday_band_pct is not None
                else (cfg.get("index_weekday_band_pct") if use_wd_sched else {})
            )

            trades = run_strategy_backtest(
                candles_by_index,
                vix_map=vix_map,
                strategy_profile=strat_prof_val,
                active_indices=active_indices,
                start_date=filter_start,
                end_date=end_d,
                lots=eff_lots,
                daily_loss_limit=daily_risk_val,
                banknifty_uncapped=False,
                banknifty_daily_loss_cap=(8000.0 * eff_lots) if (req.daily_loss_limit is None and strat_prof_val == "NIFTY_04011_ST") else daily_risk_val,
                sensex_uncapped=False,
                use_weekday_schedule=use_wd_sched,
                index_weekdays=eff_wd_map,
                index_weekday_band_pct=eff_band_map,
                supertrend_period=int(pick("supertrend_period", 10)),
                supertrend_multiplier=float(pick("supertrend_multiplier", default_mult)),
                min_india_vix=float(pick("min_india_vix", 12.0)),
                entry_cutoff_time=entry_cut_val,
                nifty_04011_pct=float(pick("nifty_04011_pct", 0.4011)),
                nifty_04011_be_after_time=pick("nifty_04011_be_after_time", "12:00"),
                nifty_04011_be_trigger_mtm=float(pick("nifty_04011_be_trigger_mtm", 5000.0)),
                nifty_04011_be_lock_mtm=float(pick("nifty_04011_be_lock_mtm", 300.0)),
                nifty_04011_profit_lock_tiers=pick("nifty_04011_profit_lock_tiers", cfg.get("nifty_04011_profit_lock_tiers")),
                combined_profit_lock_enabled=bool(pick("combined_profit_lock_enabled", False)),
                combined_profit_lock_start_mtm=float(pick("combined_profit_lock_start_mtm", 8000.0)),
                combined_profit_lock_step_mtm=float(pick("combined_profit_lock_step_mtm", 4000.0)),
                combined_profit_lock_ratio=float(pick("combined_profit_lock_ratio", 0.50)),
                max_trades_per_day=max_tr_val,
                orb_start_time=orb_start_val,
                orb_window_minutes=orb_min_val,
                entry_start_time=entry_start_val,
                nifty_htf_entry_start_time=nifty_start_val,
                auto_squareoff_time=squareoff_val,
                min_orb_range_pct=float(pick("min_orb_range_pct", 0.20)),
                max_orb_range_pct=float(pick("max_orb_range_pct", 0.85)),
                rsi_bull_threshold=float(pick("rsi_bull_threshold", 60.0)),
                rsi_bear_threshold=float(pick("rsi_bear_threshold", 40.0)),
                use_ema_filter=bool(pick("use_ema_filter", True)),
                min_candle_body_ratio=float(pick("min_candle_body_ratio", 0.40)),
                require_vwap_slope=bool(pick("require_vwap_slope", False)),
                min_vwap_slope_pct=float(pick("min_vwap_slope_pct", 0.015)),
                use_supertrend_filter=bool(pick("use_supertrend_filter", True)),
                nifty_use_htf_swing_hybrid=bool(pick("nifty_use_htf_swing_hybrid", True)),
                nifty_htf_swing_len=int(cfg.get("nifty_htf_swing_len", 2)),
                nifty_htf_break_buf_atr=float(cfg.get("nifty_htf_break_buf_atr", 0.1)),
                nifty_htf_stop_atr_mult=float(cfg.get("nifty_htf_stop_atr_mult", 0.5)),
                nifty_htf_opt_sl_cap=float(cfg.get("nifty_htf_opt_sl_cap", 35.0)),
                nifty_htf_max_trades_per_day=int(cfg.get("nifty_htf_max_trades_per_day", 2)),
                tuesday_expiry_boost=bool(pick("tuesday_expiry_boost", strat_prof_val != "NIFTY_04011_ST")),
                gann_box_mode=str(pick("gann_box_mode", "BREAKOUT") or "BREAKOUT"),
                gann_confirm_candles=int(pick("gann_confirm_candles", 1)),
                gann_hold_candles=int(pick("gann_hold_candles", 2)),
                gann_warmup_minutes=int(pick("gann_warmup_minutes", 15)),
                gann_use_htf_view_protection=bool(pick("gann_use_htf_view_protection", True)),
                gann_stop_atr_mult=float(pick("gann_stop_atr_mult", 0.5)),
                option_candle_store=getattr(orchestrator, "option_candles", None),
                use_real_options=bool(req.use_real_options),
                nifty_itm_offset=nf_itm_val,
                banknifty_itm_offset=bnf_itm_val,
                sensex_itm_offset=sx_itm_val,
                roll_0dte_to_next_expiry=roll_0dte_val,
                atm_on_0dte_roll=atm_0dte_val,
            )
            trades.sort(key=lambda t: (t["date"], t["in_t"]))
            summary = compute_metrics(trades)
            insights = compute_backtest_insights(trades, capital=eff_cap)
            real_cnt = sum(1 for t in trades if t.get("price_source") == "REAL_OPTION")
            hyb_cnt = sum(1 for t in trades if t.get("price_source") == "HYBRID")
            bs_cnt = max(0, len(trades) - real_cnt - hyb_cnt)
            meta = {
                "strategy_profile": strat_prof_val,
                "entry_start_time": str(entry_start_val),
                "entry_cutoff_time": str(entry_cut_val),
                "orb_start_time": str(orb_start_val),
                "orb_window_minutes": orb_min_val,
                "auto_squareoff_time": str(squareoff_val),
                "indices": list(active_indices),
                "lots": eff_lots,
                "daily_loss_limit": daily_risk_val,
                "nifty_daily_loss_limit": daily_risk_val,
                "banknifty_daily_loss_limit": (8000.0 * eff_lots) if (req.daily_loss_limit is None and strat_prof_val == "NIFTY_04011_ST") else daily_risk_val,
                "sensex_daily_loss_limit": daily_risk_val,
                "use_weekday_schedule": use_wd_sched,
                "index_weekdays": eff_wd_map,
                "index_weekday_band_pct": eff_band_map,
                "capital": eff_cap,
                "lookback_days": int(req.lookback_days or 365),
                "nifty_04011_be_after_time": str(pick("nifty_04011_be_after_time", "12:00")),
                "nifty_04011_be_trigger_mtm": float(pick("nifty_04011_be_trigger_mtm", 5000.0)),
                "nifty_04011_be_lock_mtm": float(pick("nifty_04011_be_lock_mtm", 300.0)),
                "nifty_04011_profit_lock_tiers": str(pick("nifty_04011_profit_lock_tiers", cfg.get("nifty_04011_profit_lock_tiers") or "") or ""),
                "combined_profit_lock_enabled": bool(pick("combined_profit_lock_enabled", False)),
                "combined_profit_lock_start_mtm": float(pick("combined_profit_lock_start_mtm", 8000.0)),
                "combined_profit_lock_step_mtm": float(pick("combined_profit_lock_step_mtm", 4000.0)),
                "combined_profit_lock_ratio": float(pick("combined_profit_lock_ratio", 0.50)),
                "nifty_itm_offset": nf_itm_val,
                "banknifty_itm_offset": bnf_itm_val,
                "sensex_itm_offset": sx_itm_val,
                "roll_0dte_to_next_expiry": roll_0dte_val,
                "atm_on_0dte_roll": atm_0dte_val,
                "start_date": req.start_date or (trades[0]["date"] if trades else data_meta.get("coverage_start", "")),
                "end_date": req.end_date or (trades[-1]["date"] if trades else data_meta.get("coverage_end", "")),
                "data_source": data_meta["source"],
                "data_meta": data_meta,
                "use_real_options": bool(req.use_real_options),
                "real_option_trades": real_cnt,
                "hybrid_option_trades": hyb_cnt,
                "bs_model_trades": bs_cnt,
                "summary": summary,
            }
            app.state.last_backtest_result = {
                "trades": trades,
                "summary": summary,
                "insights": insights,
                "meta": meta,
                "data_source": data_meta["source"],
            }
            if req.save:
                out_dir = Path("data/backtest")
                out_dir.mkdir(parents=True, exist_ok=True)
                (out_dir / "all_trades_180d.json").write_text(json.dumps(trades, indent=2), encoding="utf-8")
                (out_dir / "trades_minified.json").write_text(json.dumps(trades, separators=(",", ":")), encoding="utf-8")
                (out_dir / "backtest_meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

            ba_cmp = _build_broker_archive_comparison(
                trades,
                req.start_date or meta.get("start_date", ""),
                req.end_date or meta.get("end_date", ""),
            )
            return JSONResponse(
                content={
                    "ok": True,
                    "count": len(trades),
                    "trades": trades,
                    "summary": summary,
                    "insights": insights,
                    "broker_archive": ba_cmp,
                    "data_source": data_meta["source"],
                    "data_meta": data_meta,
                    "meta": meta,
                    "message": f"Backtest [{strat_prof_val} | {data_meta['source']}] complete ({entry_start_val}-{entry_cut_val} IST): {len(trades)} trades.",
                }
            )
        except Exception as e:
            return JSONResponse(status_code=500, content={"ok": False, "error": str(e)})

    @app.get("/api/backtest/csv")
    def api_backtest_csv() -> Response:
        import io, csv, json
        cached = getattr(app.state, "last_backtest_result", None)
        if cached and isinstance(cached, dict) and cached.get("trades") is not None:
            trades = cached["trades"]
        else:
            p = Path("data/backtest/all_trades_180d.json")
            trades = []
            if p.exists():
                try:
                    trades = json.loads(p.read_text(encoding="utf-8"))
                except Exception:
                    pass
        output = io.StringIO()
        fieldnames = [
            "trade_id", "date", "index_name", "tradingsymbol", "mode", "signal_type",
            "entry_time", "entry_price", "lots", "qty", "exit_time", "exit_price",
            "pnl", "reason", "duration_minutes"
        ]
        writer = csv.DictWriter(output, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for t in trades:
            writer.writerow({
                "trade_id": t.get("id") or t.get("trade_id", ""),
                "date": t.get("date", ""),
                "index_name": t.get("idx") or t.get("index_name", ""),
                "tradingsymbol": t.get("tradingsymbol", ""),
                "mode": "BACKTEST",
                "signal_type": t.get("side") or t.get("signal_type", ""),
                "entry_time": t.get("in_t") or t.get("entry_time", ""),
                "entry_price": t.get("in_px", t.get("entry_price", 0.0)),
                "lots": t.get("lots", 0),
                "qty": t.get("qty", 0),
                "exit_time": t.get("out_t") or t.get("exit_time", ""),
                "exit_price": t.get("out_px", t.get("exit_price", 0.0)),
                "pnl": t.get("net", t.get("pnl", 0.0)),
                "reason": t.get("reason", ""),
                "duration_minutes": t.get("duration_minutes", 0),
            })
        return Response(
            content=output.getvalue(),
            media_type="text/csv",
            headers={"Content-Disposition": "attachment; filename=master_alpha_backtest_180d.csv"},
        )

    @app.get("/api/options/archive/stats")
    def api_option_archive_stats() -> JSONResponse:
        store = getattr(orchestrator, "option_candles", None)
        if store is None:
            return JSONResponse(status_code=503, content={"ok": False, "error": "Option archive store unavailable"})
        return JSONResponse(content=store.get_archive_stats())

    @app.post("/api/options/archive/record")
    def api_option_archive_record(payload: Optional[OptionArchiveRecordRequest] = None) -> JSONResponse:
        req = payload or OptionArchiveRecordRequest()
        if not hasattr(orchestrator, "run_option_candle_archive"):
            return JSONResponse(status_code=503, content={"ok": False, "error": "Recorder unavailable"})
        res = orchestrator.run_option_candle_archive(
            lookback_days=int(req.lookback_days or 1),
            strike_radius=int(req.strike_radius or 6),
            indices=req.indices,
        )
        store = getattr(orchestrator, "option_candles", None)
        stats = store.get_archive_stats() if store is not None else {}
        return JSONResponse(
            status_code=200 if res.get("ok") else 500,
            content={**res, "stats": stats},
        )

    @app.post("/api/options/archive/import")
    def api_option_archive_import(payload: OptionArchiveImportRequest) -> JSONResponse:
        store = getattr(orchestrator, "option_candles", None)
        if store is None:
            return JSONResponse(status_code=503, content={"ok": False, "error": "Option archive store unavailable"})
        try:
            res = store.import_option_file(
                payload.file_path,
                source=payload.source,
                default_index=payload.default_index,
                resample_to_5m=bool(payload.resample_to_5m),
            )
            return JSONResponse(content={**res, "stats": store.get_archive_stats()})
        except FileNotFoundError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except Exception as exc:
            return JSONResponse(status_code=500, content={"ok": False, "error": str(exc)})

    @app.post("/api/broker/connect")
    def api_broker_connect(payload: BrokerConnectRequest) -> JSONResponse:
        ok, msg = orchestrator.connect_shoonya_account(
            user_id=payload.user_id,
            password=payload.password,
            totp_secret=payload.totp_secret,
            secret_key=payload.secret_key,
            account_id=payload.account_id,
            api_key=payload.api_key,
            sebi_algo_id=payload.sebi_algo_id,
        )
        return JSONResponse(
            content={
                "ok": ok,
                "message": msg,
                "oauth_status": orchestrator.auth.last_login_status,
                "snapshot": orchestrator.get_status_snapshot(),
            }
        )

    @app.post("/api/broker/refresh")
    def api_broker_refresh() -> JSONResponse:
        broker = orchestrator.refresh_broker_data()
        return JSONResponse(
            content={
                "ok": bool(broker.get("connected")),
                "broker": broker,
                "snapshot": orchestrator.get_status_snapshot(),
            }
        )

    @app.get("/api/broker/archive")
    def api_broker_archive(
        session_date: Optional[str] = None,
        start_date: Optional[str] = None,
        end_date: Optional[str] = None,
        user_id: Optional[str] = None,
        limit: int = 100,
    ) -> JSONResponse:
        return JSONResponse(
            content=orchestrator.broker_archive.query_archive(
                session_date=session_date,
                start_date=start_date,
                end_date=end_date,
                user_id=user_id,
                limit=limit,
            )
        )

    @app.post("/api/broker/archive/sync")
    def api_broker_archive_sync() -> JSONResponse:
        sync_res = orchestrator.sync_live_broker_archive(
            trigger_event="MANUAL_API_SYNC",
            force_refresh=True,
            sync=True,
        )
        archive = orchestrator.broker_archive.query_archive(limit=50)
        return JSONResponse(
            content={
                "ok": bool(sync_res.get("stored")),
                "sync": sync_res,
                "summary": archive.get("summary", {}),
            }
        )

    @app.post("/api/broker/sync-backup-ip")
    def api_sync_backup_ip(payload: Optional[SyncBackupIpRequest] = None) -> JSONResponse:
        target_ip = payload.ip.strip() if payload and payload.ip else ""
        ok, msg = orchestrator.sync_shoonya_backup_ip(target_ip=target_ip)
        return JSONResponse(
            content={
                "ok": ok,
                "message": msg,
                "public_ip": orchestrator.public_ip,
                "backup_ip_status": orchestrator.auth.last_ip_sync_status,
                "snapshot": orchestrator.get_status_snapshot(),
            }
        )

    @app.post("/api/broker/funds")
    def api_broker_funds(payload: BrokerFundsRequest) -> JSONResponse:
        ok, msg = orchestrator.add_or_update_funds(amount=payload.amount, action=payload.action)
        return JSONResponse(
            content={
                "ok": ok,
                "message": msg,
                "capital": orchestrator.settings.capital,
                "snapshot": orchestrator.get_status_snapshot(),
            }
        )

    @app.post("/api/broker/order")
    def api_broker_order(payload: BrokerOrderRequest) -> JSONResponse:
        ok, msg, resp = orchestrator.place_manual_broker_order(
            exchange=payload.exchange,
            tradingsymbol=payload.tradingsymbol,
            buy_or_sell=payload.buy_or_sell,
            quantity=payload.quantity,
            price_type=payload.price_type,
            price=payload.price,
            product_type=payload.product_type,
        )
        return JSONResponse(
            content={
                "ok": ok,
                "message": msg,
                "response": resp,
                "snapshot": orchestrator.get_status_snapshot(),
            }
        )

    @app.post("/api/settings/orb-window")
    def api_set_orb_window(payload: OrbWindowRequest) -> JSONResponse:
        ok, msg = orchestrator.set_orb_window(payload.minutes)
        return JSONResponse(
            content={
                "ok": ok,
                "message": msg,
                "orb_start_time": orchestrator.settings.orb_start_time.strftime("%H:%M"),
                "orb_window_minutes": orchestrator.settings.orb_window_minutes,
                "orb_end_time": orchestrator.settings.orb_end_time.strftime("%H:%M"),
                "snapshot": orchestrator.get_status_snapshot(),
            }
        )

    @app.post("/api/settings/orb-anchor")
    def api_set_orb_anchor(payload: OrbAnchorRequest) -> JSONResponse:
        ok, msg = orchestrator.set_orb_anchor(start_time=payload.start_time, minutes=payload.minutes)
        return JSONResponse(
            content={
                "ok": ok,
                "message": msg,
                "orb_start_time": orchestrator.settings.orb_start_time.strftime("%H:%M"),
                "orb_window_minutes": orchestrator.settings.orb_window_minutes,
                "orb_end_time": orchestrator.settings.orb_end_time.strftime("%H:%M"),
                "snapshot": orchestrator.get_status_snapshot(),
            }
        )

    @app.get("/api/settings/strategy")
    def api_get_strategy_config() -> JSONResponse:
        return JSONResponse(
            content={
                "ok": True,
                "strategy_config": orchestrator.get_strategy_config(),
            }
        )

    @app.post("/api/settings/strategy")
    def api_set_strategy_config(payload: StrategyConfigRequest) -> JSONResponse:
        raw = payload.model_dump() if hasattr(payload, "model_dump") else payload.dict()
        updates = {k: v for k, v in raw.items() if v is not None}
        ok, msg = orchestrator.update_strategy_config(updates)
        return JSONResponse(
            content={
                "ok": ok,
                "message": msg,
                "strategy_config": orchestrator.get_strategy_config(),
                "snapshot": orchestrator.get_status_snapshot(),
            }
        )

    @app.post("/api/trades/reset")
    def api_reset_trades() -> JSONResponse:
        ok, msg = orchestrator.reset_daily_trades()
        return JSONResponse(
            content={
                "ok": ok,
                "message": msg,
                "snapshot": orchestrator.get_status_snapshot(),
            }
        )

    @app.post("/api/settings/max-daily-loss")
    def api_set_max_daily_loss(payload: MaxDailyLossRequest) -> JSONResponse:
        ok, msg = orchestrator.set_max_daily_loss(payload.amount)
        return JSONResponse(
            content={
                "ok": ok,
                "message": msg,
                "max_daily_loss": orchestrator.settings.max_daily_loss,
                "is_custom_max_daily_loss": orchestrator.risk_manager.custom_max_daily_loss is not None,
                "snapshot": orchestrator.get_status_snapshot(),
            }
        )

    @app.post("/api/settings/enabled-indices")
    def api_set_enabled_indices(payload: EnabledIndicesRequest) -> JSONResponse:
        ok, msg = orchestrator.set_enabled_indices(
            nifty=payload.nifty,
            banknifty=payload.banknifty,
            sensex=payload.sensex,
        )
        return JSONResponse(
            content={
                "ok": ok,
                "message": msg,
                "enabled_indices": orchestrator.risk_manager.get_enabled_indices(),
                "snapshot": orchestrator.get_status_snapshot(),
            }
        )

    @app.post("/api/settings/weekday-schedule")
    def api_set_weekday_schedule(payload: WeekdayScheduleRequest) -> JSONResponse:
        ok, msg = orchestrator.set_weekday_schedule(
            enabled=payload.enabled,
            index_weekdays=payload.index_weekdays,
            index_weekday_band_pct=payload.index_weekday_band_pct,
        )
        return JSONResponse(
            content={
                "ok": ok,
                "message": msg,
                "weekday_schedule": orchestrator.risk_manager.get_weekday_schedule(),
                "snapshot": orchestrator.get_status_snapshot(),
            }
        )

    @app.post("/api/risk/reset-halt")
    def api_reset_risk_halt(payload: Optional[ResetRiskRequest] = None) -> JSONResponse:
        reset_type = payload.reset_type if payload else "all"
        ok, msg = orchestrator.reset_risk_guardrails(reset_type=reset_type)
        return JSONResponse(
            content={
                "ok": ok,
                "message": msg,
                "snapshot": orchestrator.get_status_snapshot(),
            }
        )

    @app.post("/api/schedule/milestone")
    def api_schedule_milestone(payload: ScheduleMilestoneRequest) -> JSONResponse:
        ok, msg = orchestrator.control_schedule_milestone(
            milestone_key=payload.milestone,
            action=payload.action,
        )
        return JSONResponse(
            content={
                "ok": ok,
                "message": msg,
                "snapshot": orchestrator.get_status_snapshot(),
            }
        )

    @app.post("/api/settings/entry-cutoff")
    def api_set_entry_cutoff(payload: EntryCutoffRequest) -> JSONResponse:
        ok, msg = orchestrator.set_entry_cutoff_time(payload.cutoff_time)
        return JSONResponse(
            content={
                "ok": ok,
                "message": msg,
                "entry_cutoff_time": orchestrator.settings.entry_cutoff_time.strftime("%H:%M"),
                "snapshot": orchestrator.get_status_snapshot(),
            }
        )

    @app.post("/api/strategy/auto-trigger")
    def api_auto_trigger(payload: AutoTriggerRequest) -> JSONResponse:
        ok, msg, data = orchestrator.trigger_auto_order(
            index_name=payload.index_name,
            signal_type=payload.signal_type,
        )
        return JSONResponse(
            content={
                "ok": ok,
                "message": msg,
                "data": data,
                "snapshot": orchestrator.get_status_snapshot(),
            }
        )

    @app.post("/api/positions/exit")
    def api_exit_position(payload: PositionExitRequest) -> JSONResponse:
        ok, msg = orchestrator.exit_position(payload.index_name)
        return JSONResponse(
            content={
                "ok": ok,
                "message": msg,
                "snapshot": orchestrator.get_status_snapshot(),
            }
        )

    @app.post("/api/positions/modify-sl")
    def api_modify_sl(payload: ModifySlRequest) -> JSONResponse:
        ok, msg = orchestrator.modify_position_sl(payload.index_name, payload.sl_trigger_price)
        return JSONResponse(
            content={
                "ok": ok,
                "message": msg,
                "snapshot": orchestrator.get_status_snapshot(),
            }
        )

    @app.get("/api/config/public")
    def api_public_config() -> JSONResponse:
        from services.neon_service import get_neon_config_summary

        neon_summary = get_neon_config_summary()
        return JSONResponse(
            content={
                "app_name": "Shoonya Automated ORB Terminal",
                "version": "2.0.0",
                "mode": orchestrator.settings.mode,
                "sebi_algo_id": orchestrator.settings.sebi_algo_id,
                "auth_providers": ["email", "google", "facebook", "phone"],
                "google_oauth_enabled": bool(os.getenv("GOOGLE_CLIENT_ID")),
                "facebook_oauth_enabled": bool(os.getenv("FACEBOOK_APP_ID")),
                "firebase_enabled": bool(os.getenv("FIREBASE_WEB_API_KEY")),
                "neon_auth_enabled": neon_summary["auth_enabled"],
                "neon_realtime_enabled": neon_summary["realtime_enabled"],
                "neon": neon_summary,
                "env": os.getenv("APP_ENV", "development"),
            }
        )

    @app.post("/api/settings/lots")
    def api_set_lots(payload: SetLotsRequest) -> JSONResponse:
        ok, msg = orchestrator.set_index_lots(payload.index_name, payload.lots)
        return JSONResponse(
            content={
                "ok": ok,
                "message": msg,
                "snapshot": orchestrator.get_status_snapshot(),
            }
        )

    @app.post("/api/settings/product-type")
    def api_set_product_type(payload: SetProductTypeRequest) -> JSONResponse:
        ok, msg = orchestrator.set_index_product_type(payload.index_name, payload.product_type)
        return JSONResponse(
            content={
                "ok": ok,
                "message": msg,
                "snapshot": orchestrator.get_status_snapshot(),
            }
        )

    @app.get("/health")
    def health() -> JSONResponse:
        from services.neon_service import get_neon_config_summary

        return JSONResponse(
            content={
                "status": "ok",
                "mode": orchestrator.settings.mode,
                "env": os.getenv("APP_ENV", "development"),
                "neon": get_neon_config_summary(),
            }
        )

    @app.post("/api/telegram/test")
    def api_telegram_test() -> JSONResponse:
        ok, msg = orchestrator.send_test_telegram()
        return JSONResponse(
            content={
                "ok": ok,
                "enabled": orchestrator.notifier.enabled,
                "message": msg,
            }
        )

    @app.post("/api/telegram/send-eod-csv")
    def api_telegram_send_eod_csv() -> JSONResponse:
        ok, msg = orchestrator.send_daily_csv_to_telegram()
        return JSONResponse(
            content={
                "ok": ok,
                "enabled": orchestrator.notifier.enabled,
                "message": msg,
            }
        )

    @app.get("/api/eod/summary")
    def api_eod_summary() -> JSONResponse:
        summary = orchestrator.build_daily_eod_summary()
        return JSONResponse(content={"ok": True, **summary})

    @app.post("/api/eod/send-telegram")
    def api_eod_send_telegram() -> JSONResponse:
        ok, msg = orchestrator.send_eod_review_to_telegram()
        return JSONResponse(
            content={
                "ok": ok,
                "enabled": orchestrator.notifier.enabled,
                "message": msg,
            }
        )

    app.state.handlers = {
        "index": index,
        "api_status": api_status,
        "api_dashboard_refresh": api_dashboard_refresh,
        "api_kill_switch": api_kill_switch,
        "api_oauth_login": api_oauth_login,
        "api_toggle_mode": api_toggle_mode,
        "api_trades_csv": api_trades_csv,
        "api_broker_connect": api_broker_connect,
        "api_broker_refresh": api_broker_refresh,
        "api_broker_archive": api_broker_archive,
        "api_broker_archive_sync": api_broker_archive_sync,
        "api_broker_funds": api_broker_funds,
        "api_broker_order": api_broker_order,
        "api_set_orb_window": api_set_orb_window,
        "api_set_orb_anchor": api_set_orb_anchor,
        "api_get_strategy_config": api_get_strategy_config,
        "api_set_strategy_config": api_set_strategy_config,
        "api_backtest_trades": api_backtest_trades,
        "api_run_backtest": api_run_backtest,
        "api_set_entry_cutoff": api_set_entry_cutoff,
        "api_set_lots": api_set_lots,
        "api_set_product_type": api_set_product_type,
        "api_auto_trigger": api_auto_trigger,
        "api_exit_position": api_exit_position,
        "api_modify_sl": api_modify_sl,
        "api_public_config": api_public_config,
        "api_reset_trades": api_reset_trades,
        "api_set_enabled_indices": api_set_enabled_indices,
        "api_set_weekday_schedule": api_set_weekday_schedule,
        "api_telegram_test": api_telegram_test,
        "api_telegram_send_eod_csv": api_telegram_send_eod_csv,
        "health": health,
    }
    return app
