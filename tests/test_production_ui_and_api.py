"""Production UI, Multi-Tenant Auth, Risk, SL Modification, and Mobile Sync Tests."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path
from typing import AsyncGenerator

from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from broker.instrument_mapper import InstrumentContract
from config.settings import AppSettings
from database.connection import get_db, normalize_database_url
from database.models import Base
from engine.risk_manager import ActivePosition, PositionState
from main import TradingSystemOrchestrator
import scripts.sync_mobile as sync_mobile_mod
from scripts.sync_mobile import sync_mobile_assets
from ui.dashboard import create_app


def _build_test_client(tmp_path: Path):
    settings = AppSettings(
        mode="PAPER",
        token_file_path=str(tmp_path / "daily_token.json"),
        data_dir=str(tmp_path / "data"),
        log_dir=str(tmp_path / "logs"),
        sebi_algo_id="ALGO_TEST_PROD",
        enable_nifty_trading=True,
    )
    orch = TradingSystemOrchestrator(settings=settings)
    app = create_app(orch)

    db_path = tmp_path / "test_prod.db"
    test_engine = create_async_engine(f"sqlite+aiosqlite:///{db_path}", future=True)
    TestSession = async_sessionmaker(bind=test_engine, class_=AsyncSession, expire_on_commit=False)

    async def _init_tables() -> None:
        async with test_engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_init_tables())

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        async with TestSession() as session:
            try:
                yield session
            finally:
                await session.close()

    app.dependency_overrides[get_db] = _override_get_db
    return orch, app, test_engine


def test_desktop_mobile_and_static_assets(tmp_path: Path) -> None:
    _orch, app, engine = _build_test_client(tmp_path)
    try:
        with TestClient(app) as client:
            home = client.get("/")
            assert home.status_code == 200
            html = home.text
            assert "Shoonya Automated ORB Terminal" in html
            assert "/static/theme.css?v=25" in html
            assert "btn-dock-profile" in html
            assert "triggerAuto('${idx}','AUTO')" in html
            assert "grid-template-columns:repeat(${gates.length},minmax(0,1fr))" in html
            assert "/static/api_client.js?v=40" in html
            assert "btn-desk-theme-toggle" in html
            assert "data-tip=\"Live Desk\"" in html
            assert "clay-stage" in html
            assert "desk-trend-meter-bar" in html
            assert "btn-hdr-zen" in html
            assert "toggleDeskZenMode" in html
            assert "kill-zen-guard" in html
            assert "rad-zen-badge" in html
            assert "desk-exec-alert-banner" in html
            assert "desk-bt-archive-card" in html
            assert "desk-top-utility-bar" in html
            assert "bt-run-from" in html and "bt-run-to" in html
            assert "handleDeskBtDateChange" in html
            assert "Josefin+Sans" in html and "Dancing+Script" in html
            assert "/static/icon-192.png" in html
            assert "handleMilestoneControl" in html
            assert "handleSyncBackupIp" in html
            assert "Inter" in html
            for marker in (
                "desk-landing-screen",
                "desk-app-header",
                "desk-app-main",
                "showDesktopLanding",
                "enterDesktopApp",
                "btn-hdr-logout",
                "view-radar",
                "view-positions",
                "view-logs",
                "view-analytics",
                "desk-eod-summary-root",
                "desk-slippage-audit-root",
                "modal-guide",
            ):
                assert marker in html

            for mobile_path in ("/app", "/mobile"):
                mres = client.get(mobile_path)
                assert mres.status_code == 200
                mhtml = mres.text
                assert "/static/theme.css?v=25" in mhtml
                assert "/static/api_client.js?v=40" in mhtml
                assert "mob-spatial" in mhtml
                assert "mob-safe-shell" in mhtml
                assert "spatial3d: true" in mhtml
                assert "m-btn-theme-hdr" in mhtml
                assert "v2-mobile-dock" in mhtml
                assert "m-trend-meter-bar" in mhtml
                assert "m-btn-zen" in mhtml
                assert "toggleMobileZenMode" in mhtml
                assert "m-kill-zen-guard" in mhtml
                assert "m-exec-alert-banner" in mhtml
                assert "m-bt-from" in mhtml and "m-bt-to" in mhtml
                assert "handleMobBtDateChange" in mhtml
                assert "Josefin+Sans" in mhtml and "Dancing+Script" in mhtml
                assert "/static/icon-192.png" in mhtml
                assert "mControlMilestone" in mhtml
                assert "mSyncBackupIp" in mhtml
                assert "m-main-safe" in mhtml
                assert "sheet-safe" in mhtml
                assert "100dvh" in mhtml
                for marker in (
                    "m-landing-screen",
                    "showLandingScreen",
                    "ma-btn-close",
                    "m-auth-screen",
                    "m-app-header",
                    "m-app-nav",
                    "showLoginScreen",
                    "enterAppShell",
                    "ma-api-base",
                    "ma-btn-preset-prod",
                    "ma-btn-preset-dev",
                    "mc-btn-preset-prod",
                    "mc-btn-preset-dev",
                    "mtab-radar",
                    "mtab-positions",
                    "mtab-logs",
                    "mtab-controls",
                    "m-eod-summary-root",
                    "m-slippage-audit-root",
                    "kill-slider-track",
                    "mGoogleAuth",
                    "mFacebookAuth",
                    "mSendOtp",
                    "mEmailAuth",
                ):
                    assert marker in mhtml

            for static_path in (
                "/static/theme.css",
                "/static/api_client.js",
                "/static/manifest.json",
                "/static/sw.js",
                "/static/icon.svg",
                "/static/icon-192.png",
                "/static/icon-512.png",
                "/static/icon-maskable-512.png",
                "/static/apple-touch-icon.png",
                "/static/favicon.png",
            ):
                sres = client.get(static_path)
                assert sres.status_code == 200, f"{static_path} returned {sres.status_code}"
                if static_path == "/static/theme.css":
                    for css_tok in ("--fs-body-md", "--fs-label-caps", "text-size-adjust", "m-main-safe", "sheet-safe", "clay-stage", "clay-well", "clay-pod-front", "clay-kill-btn", '[data-theme="light"]', "mob-spatial", "trend-radar-3d", 'input[type="checkbox"]'):
                        assert css_tok in sres.text
                if static_path == "/static/manifest.json":
                    manifest_json = sres.json()
                    icon_srcs = {i["src"]: i for i in manifest_json["icons"]}
                    assert icon_srcs["/static/icon-192.png"]["sizes"] == "192x192"
                    assert icon_srcs["/static/icon-512.png"]["sizes"] == "512x512"
                    assert icon_srcs["/static/icon-maskable-512.png"]["purpose"] == "maskable"
                if static_path == "/static/api_client.js":
                    assert "normalizeLogEntry" in sres.text
                    assert "renderLogRowHtml" in sres.text
                    assert "formatLogsForCopy" in sres.text
                    assert "getPresetUrls" in sres.text
                    assert "getDefaultApiBase" in sres.text
                    assert "isPlaceholderUrl" in sres.text
                    assert "probeHealth" in sres.text
                    assert "if (!isNativeCapacitor())" in sres.text
                    assert "Inter" in sres.text
                    assert "autoorb_zen_mode" in sres.text
                    assert "normalizeSnapMtm" in sres.text
                    assert "buildKillGuardSummary" in sres.text
                    assert "renderTrendMeterStrip" in sres.text
                    assert "renderIndexTrendTag" in sres.text
                    assert "feDropShadow" in sres.text
                    assert "trend-radar-3d" in sres.text
                    assert "spatial3d" in sres.text
                    assert "patchHtml" in sres.text

            logs_res = client.get("/api/logs")
            assert logs_res.status_code == 200
            logs_payload = logs_res.json()
            assert logs_payload["ok"] is True
            assert isinstance(logs_payload["logs"], list)
            if logs_payload["logs"]:
                first = logs_payload["logs"][0]
                assert set(first.keys()) >= {"timestamp", "level", "logger", "message"}
    finally:
        asyncio.run(engine.dispose())


def test_public_config_cors_and_modify_sl(tmp_path: Path) -> None:
    orch, app, engine = _build_test_client(tmp_path)
    try:
        with TestClient(app) as client:
            cfg = client.get("/api/config/public", headers={"Origin": "http://localhost"})
            assert cfg.status_code == 200
            assert cfg.headers.get("access-control-allow-origin") in ("*", "http://localhost")
            data = cfg.json()
            assert data["app_name"] == "Shoonya Automated ORB Terminal"
            assert data["mode"] == "PAPER"
            assert set(data["auth_providers"]) == {"email", "google", "facebook", "phone"}
            for key in ("google_oauth_enabled", "facebook_oauth_enabled", "firebase_enabled", "env", "sebi_algo_id"):
                assert key in data

            # Missing position -> ok: False
            missing_sl = client.post("/api/positions/modify-sl", json={"index_name": "NIFTY", "sl_trigger_price": 120.0})
            assert missing_sl.status_code == 200
            assert missing_sl.json()["ok"] is False

            # Active position -> updates SL trigger price cleanly
            contract = InstrumentContract(
                index_name="NIFTY",
                exchange="NFO",
                token="99999",
                tradingsymbol="NIFTY24NOV25200CE",
                strike=25200,
                option_type="CE",
                expiry="24NOV26",
                lot_size=65,
            )
            orch.risk_manager.positions["NIFTY"] = ActivePosition(
                trade_id="T_SL_1",
                index_name="NIFTY",
                contract=contract,
                signal_type="CE_BUY",
                state=PositionState.OPEN_FULL,
                initial_qty=65,
                remaining_qty=65,
                entry_order_id="ORD1",
                entry_limit_price=150.0,
                entry_submitted_monotonic=0.0,
                entry_avg_price=150.0,
                sl_order_id=None,
                sl_trigger_price=125.0,
                sl_limit_price=122.0,
                last_ltp=170.0,
            )

            mod_sl = client.post("/api/positions/modify-sl", json={"index_name": "NIFTY", "sl_trigger_price": 148.5})
            assert mod_sl.status_code == 200
            body = mod_sl.json()
            assert body["ok"] is True
            assert orch.risk_manager.positions["NIFTY"].sl_trigger_price == 148.5
            assert body["snapshot"]["positions"][0]["sl_trigger_price"] == 148.5

            # Daily schedule milestone user controls (reset -> PENDING, done -> DONE)
            ms_reset = client.post("/api/schedule/milestone", json={"milestone": "all", "action": "reset"})
            assert ms_reset.status_code == 200
            assert ms_reset.json()["ok"] is True
            for m_item in ms_reset.json()["snapshot"]["schedule"]["milestones"]:
                assert m_item["status"] == "PENDING"

            ms_done = client.post("/api/schedule/milestone", json={"milestone": "cache", "action": "done"})
            assert ms_done.status_code == 200
            assert ms_done.json()["ok"] is True
            cache_ms = next(
                m for m in ms_done.json()["snapshot"]["schedule"]["milestones"] if m["key"] == "cache"
            )
            assert cache_ms["status"] == "DONE"

            # Backup IP sync endpoint
            ip_sync = client.post("/api/broker/sync-backup-ip", json={"ip": "203.0.113.45"})
            assert ip_sync.status_code == 200
            ip_data = ip_sync.json()
            assert ip_data["public_ip"] == "203.0.113.45"
            assert ip_data["snapshot"]["last_synced_backup_ip"] == "203.0.113.45"
    finally:
        asyncio.run(engine.dispose())


def test_multitenant_auth_and_risk_endpoints(tmp_path: Path) -> None:
    _orch, app, engine = _build_test_client(tmp_path)
    try:
        with TestClient(app) as client:
            reg = client.post(
                "/api/v1/auth/register",
                json={"email": "alpha@example.com", "password": "StrongPassword!1", "name": "Alpha Trader"},
            )
            assert reg.status_code == 200
            token = reg.json()["access_token"]
            auth_hdr = {"Authorization": f"Bearer {token}"}

            login = client.post(
                "/api/v1/auth/login",
                json={"email": "alpha@example.com", "password": "StrongPassword!1"},
            )
            assert login.status_code == 200
            assert login.json()["user"]["email"] == "alpha@example.com"

            me = client.get("/api/v1/auth/me", headers=auth_hdr)
            assert me.status_code == 200
            assert me.json()["name"] == "Alpha Trader"

            risk_get = client.get("/api/v1/risk/settings", headers=auth_hdr)
            assert risk_get.status_code == 200

            risk_put = client.put(
                "/api/v1/risk/settings",
                headers=auth_hdr,
                json={"capital": 300000.0, "max_daily_loss": 6000.0, "nifty_lots": 3},
            )
            assert risk_put.status_code == 200
            assert client.get("/api/v1/risk/settings", headers=auth_hdr).json()["nifty_lots"] == 3

            g_res = client.post(
                "/api/v1/auth/google",
                json={"id_token": "dev_tok", "email": "google.user@example.com", "name": "Google User"},
            )
            assert g_res.status_code == 200
            assert g_res.json()["user"]["provider"] == "google"

            fb_res = client.post(
                "/api/v1/auth/facebook",
                json={"access_token": "dev_fb", "user_id": "fb_999", "name": "FB User"},
            )
            assert fb_res.status_code == 200
            assert fb_res.json()["user"]["provider"] == "facebook"

            otp_send = client.post("/api/v1/auth/phone/send-otp", json={"phone": "+919876540000"})
            assert otp_send.status_code == 200
            otp_code = otp_send.json()["dev_otp"]

            otp_ver = client.post("/api/v1/auth/phone/verify-otp", json={"phone": "+919876540000", "otp": otp_code})
            assert otp_ver.status_code == 200
            assert otp_ver.json()["user"]["provider"] == "phone"

            out = client.post("/api/v1/auth/logout")
            assert out.status_code == 200
            assert out.json()["status"] == "success"

            neon_res = client.post(
                "/api/v1/auth/neon",
                json={"email": "neon.unit@example.com", "name": "Neon Unit"},
            )
            assert neon_res.status_code == 200
            neon_tok = neon_res.json()["access_token"]
            neon_hdr = {"Authorization": f"Bearer {neon_tok}"}

            rec_res = client.post(
                "/api/v1/trades/record",
                headers=neon_hdr,
                json={"symbol": "NIFTY26NOV25200CE", "side": "BUY", "quantity": 65, "entry_price": 150.0, "pnl": 650.0},
            )
            assert rec_res.status_code == 200
            assert rec_res.json()["kind"] == "committed"

            my_tr = client.get("/api/v1/trades/my-trades", headers=neon_hdr)
            assert my_tr.status_code == 200
            assert len(my_tr.json()) == 1
    finally:
        asyncio.run(engine.dispose())


def test_mobile_sync_output() -> None:
    out_html = sync_mobile_assets()
    assert out_html.exists()
    css_file = out_html.parent / "static" / "theme.css"
    assert css_file.exists()
    css_text = css_file.read_text(encoding="utf-8")
    for token in ("--fs-body-md", "--fs-label-caps", "text-size-adjust", "m-main-safe", "sheet-safe"):
        assert token in css_text
    assert (out_html.parent / "static" / "icon-192.png").exists()
    content = out_html.read_text(encoding="utf-8")
    assert "m-landing-screen" in content
    assert "showLandingScreen" in content
    assert "./static/theme.css?v=25" in content
    assert "./static/api_client.js?v=40" in content
    assert "./static/icon-192.png" in content
    assert (out_html.parent / "app" / "index.html").exists()
    assert '<meta name="autoorb-api-base" content="http' in content
    assert "yourdomain.com" not in content
    assert 'href="/static/' not in content
    assert 'src="/static/' not in content


def test_android_launcher_and_splash_resources() -> None:
    res_dir = ROOT_DIR / "mobile" / "android" / "app" / "src" / "main" / "res"
    static_dir = ROOT_DIR / "ui" / "static"
    png_sig = b"\x89PNG\r\n\x1a\n"

    for asset_root in (static_dir, res_dir):
        for png_file in asset_root.rglob("*.png"):
            raw = png_file.read_bytes()
            assert raw.startswith(png_sig), f"Invalid PNG header: {png_file}"
            assert len(raw) < 100_000, f"PNG exceeds 100KB limit ({len(raw)} bytes): {png_file}"

    for density in ("mdpi", "hdpi", "xhdpi", "xxhdpi", "xxxhdpi"):
        for fname in ("ic_launcher.png", "ic_launcher_round.png", "ic_launcher_foreground.png"):
            fpath = res_dir / f"mipmap-{density}" / fname
            assert fpath.exists(), f"Missing {fpath}"
            raw = fpath.read_bytes()
            assert len(raw) > 200 and raw.startswith(png_sig), f"Invalid PNG: {fpath}"

    splash_xxxhdpi = res_dir / "drawable-port-xxxhdpi" / "splash.png"
    assert splash_xxxhdpi.exists()
    assert splash_xxxhdpi.read_bytes().startswith(png_sig)

    mono_xml = res_dir / "drawable" / "ic_launcher_monochrome.xml"
    assert mono_xml.exists() and "<vector" in mono_xml.read_text(encoding="utf-8")

    for anydpi in ("ic_launcher.xml", "ic_launcher_round.xml"):
        xml_txt = (res_dir / "mipmap-anydpi-v26" / anydpi).read_text(encoding="utf-8")
        assert "@drawable/ic_launcher_monochrome" in xml_txt
        assert "@mipmap/ic_launcher_foreground" in xml_txt

    bg_xml = (res_dir / "values" / "ic_launcher_background.xml").read_text(encoding="utf-8")
    assert "#FFFFFF" not in bg_xml.upper() and "#" in bg_xml


def test_mobile_sync_injects_custom_vps_urls(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(sync_mobile_mod, "DEST_WWW", tmp_path)
    monkeypatch.setattr(sync_mobile_mod, "DEST_STATIC", tmp_path / "static")
    out_html = sync_mobile_assets(
        api_base="https://dev.example.com/",
        prod_url="https://app.example.com/",
        dev_url="https://dev.example.com/",
    )
    content = out_html.read_text(encoding="utf-8")
    assert '<meta name="autoorb-api-base" content="https://dev.example.com"/>' in content
    assert '<meta name="autoorb-prod-api" content="https://app.example.com"/>' in content
    assert '<meta name="autoorb-dev-api" content="https://dev.example.com"/>' in content


def test_multi_env_vps_artifacts_and_db_normalization(tmp_path: Path) -> None:
    assert normalize_database_url("postgres://u:p@h:5432/db") == "postgresql+asyncpg://u:p@h:5432/db"
    assert normalize_database_url("postgresql://u:p@h:5432/db") == "postgresql+asyncpg://u:p@h:5432/db"
    assert (
        normalize_database_url("postgresql://u:p@ep.neon.tech/neondb?sslmode=require&channel_binding=require")
        == "postgresql+asyncpg://u:p@ep.neon.tech/neondb?ssl=require"
    )
    assert normalize_database_url("sqlite+aiosqlite:///data/autoorb.db") == "sqlite+aiosqlite:///data/autoorb.db"

    _orch, app, engine = _build_test_client(tmp_path)
    try:
        with TestClient(app) as client:
            hres = client.get("/health")
            assert hres.status_code == 200
            assert hres.json()["status"] == "ok"
            assert "env" in hres.json()
    finally:
        asyncio.run(engine.dispose())

    expected_files = (
        ROOT_DIR / "docker-compose.vps.yml",
        ROOT_DIR / ".env.prod.example",
        ROOT_DIR / ".env.dev.example",
        ROOT_DIR / "deploy" / ".env.vps.example",
        ROOT_DIR / "deploy" / "Caddyfile",
        ROOT_DIR / "deploy" / "postgres-init.sql",
        ROOT_DIR / "deploy" / "setup_vps_multi_env.sh",
        ROOT_DIR / "deploy" / "VPS_MULTI_ENV_GUIDE.md",
        ROOT_DIR / ".github" / "workflows" / "deploy_vps.yml",
    )
    for path in expected_files:
        assert path.exists(), f"Missing VPS deployment artifact: {path}"

    compose_txt = (ROOT_DIR / "docker-compose.vps.yml").read_text(encoding="utf-8")
    for key in ("postgres:", "autoorb-prod:", "autoorb-dev:", "caddy:"):
        assert key in compose_txt

    caddy_txt = (ROOT_DIR / "deploy" / "Caddyfile").read_text(encoding="utf-8")
    assert "reverse_proxy autoorb-prod:8000" in caddy_txt
    assert "reverse_proxy autoorb-dev:8000" in caddy_txt


def test_scheduler_0840_oauth_and_milestone_progression(tmp_path: Path, monkeypatch) -> None:
    from datetime import datetime
    from config import IST

    orch, _app, engine = _build_test_client(tmp_path)
    try:
        login_calls: list[bool] = []
        cache_calls: list[int] = []
        backfill_calls: list[int] = []

        def fake_login(force_refresh: bool = False) -> str:
            login_calls.append(force_refresh)
            orch.auth.last_token_date = "2026-11-20"
            return "tok_0840"

        def fake_cache() -> int:
            cache_calls.append(1)
            return 1396

        def fake_backfill() -> None:
            backfill_calls.append(1)

        monkeypatch.setattr(orch, "run_daily_login", fake_login)
        monkeypatch.setattr(orch, "run_instrument_cache", fake_cache)
        monkeypatch.setattr(orch, "_backfill_all_indices", fake_backfill)
        orch.client.ws_connected = True  # Even if already connected at startup

        # 1. User clicks RESET ALL at 08:30 IST (before 08:40 scheduled auth time)
        t_0830 = datetime(2026, 11, 20, 8, 30, 0, tzinfo=IST)
        ok, _msg = orch.control_schedule_milestone("all", "reset", now_ist=t_0830)
        assert ok is True
        st_0830 = orch._build_schedule_status(t_0830)
        assert all(m["status"] == "PENDING" for m in st_0830["milestones"])

        # 2. At 08:40:01 IST, step_scheduler must trigger run_daily_login(force_refresh=True)
        t_0840 = datetime(2026, 11, 20, 8, 40, 1, tzinfo=IST)
        orch.step_scheduler(t_0840)
        assert login_calls == [True], "08:40 IST scheduler must force a fresh OAuth login"
        st_0840 = orch._build_schedule_status(t_0840)
        ms_0840 = {m["key"]: m["status"] for m in st_0840["milestones"]}
        assert ms_0840["auth"] == "DONE"
        assert ms_0840["cache"] == "PENDING"

        # 3. At 08:55:01 IST, step_scheduler must trigger NFO contract cache
        t_0855 = datetime(2026, 11, 20, 8, 55, 1, tzinfo=IST)
        orch.step_scheduler(t_0855)
        assert len(cache_calls) == 1
        ms_0855 = {m["key"]: m["status"] for m in orch._build_schedule_status(t_0855)["milestones"]}
        assert ms_0855["cache"] == "DONE"

        # 4. At 09:14:01 IST, step_scheduler must trigger WS & 3D backfill even if ws_connected was True
        t_0914 = datetime(2026, 11, 20, 9, 14, 1, tzinfo=IST)
        orch.step_scheduler(t_0914)
        assert len(backfill_calls) == 1
        ms_0914 = {m["key"]: m["status"] for m in orch._build_schedule_status(t_0914)["milestones"]}
        assert ms_0914["ws"] == "DONE"
    finally:
        asyncio.run(engine.dispose())


def test_max_daily_loss_guardrail_and_halt_resets(tmp_path: Path) -> None:
    from datetime import datetime
    from config import IST

    orch, app, engine = _build_test_client(tmp_path)
    try:
        with TestClient(app) as client:
            # 1. Modify Daily Max Loss Guardrail to custom ₹7,500
            r_set = client.post("/api/settings/max-daily-loss", json={"amount": 7500})
            assert r_set.status_code == 200
            d_set = r_set.json()
            assert d_set["ok"] is True
            assert d_set["max_daily_loss"] == 7500.0
            assert d_set["is_custom_max_daily_loss"] is True
            assert d_set["snapshot"]["max_daily_loss"] == 7500.0

            # 2. Simulate daily order max, weekly loss circuit breaker, daily MTM loss, and system halt
            now_ist = datetime(2026, 12, 4, 10, 30, 0, tzinfo=IST)  # Fixed Friday (scheduled day for NIFTY)
            cur_now = datetime.now(IST)
            cur_week = (cur_now.year, cur_now.isocalendar()[1])
            orch.risk_manager.trades_taken_today = 2
            orch.risk_manager.weekly_losses[cur_week] = 2
            orch.risk_manager.realized_pnl_today = -7600.0
            orch.risk_manager.halted = True
            orch.risk_manager.halt_reason = "DAILY_LOSS_LIMIT_BREACHED"
            assert orch.risk_manager.can_take_new_trade("NIFTY", now_ist) is False

            # 3. Granular resets: daily_orders, weekly_loss, daily_mtm
            r_ord = client.post("/api/risk/reset-halt", json={"reset_type": "daily_orders"})
            assert r_ord.status_code == 200 and r_ord.json()["ok"] is True
            assert orch.risk_manager.trades_taken_today == 0
            assert orch.risk_manager.halted is False

            r_wk = client.post("/api/risk/reset-halt", json={"reset_type": "weekly_loss"})
            assert r_wk.status_code == 200 and r_wk.json()["ok"] is True
            assert orch.risk_manager.weekly_losses[cur_week] == 0
            assert r_wk.json()["snapshot"]["weekly_guard"]["is_halted"] is False

            r_mtm = client.post("/api/risk/reset-halt", json={"reset_type": "daily_mtm"})
            assert r_mtm.status_code == 200 and r_mtm.json()["ok"] is True
            assert orch.risk_manager.realized_pnl_today == 0.0
            assert orch.risk_manager.can_take_new_trade("NIFTY", now_ist) is True

            # 4. Restore Daily Max Loss Guardrail to dynamic AUTO
            r_auto = client.post("/api/settings/max-daily-loss", json={"amount": 0})
            assert r_auto.status_code == 200
            assert r_auto.json()["is_custom_max_daily_loss"] is False
    finally:
        asyncio.run(engine.dispose())


def test_backtest_right_column_layout_and_custom_date_broker_archive(tmp_path: Path, monkeypatch) -> None:
    """Verify #view-analytics lg:col-span-4 is sibling of lg:col-span-8, and custom date backtest returns broker_archive."""
    import re
    from datetime import date, datetime, time as dt_time
    from config.settings import IST
    from engine.candle_builder import Candle
    import engine.backtest_insights as bi
    import scripts.update_backtest_data as ubd

    # 1. Structural HTML check: lg:col-span-4 must NOT be trapped inside lg:col-span-8
    html = (ROOT_DIR / "ui" / "templates" / "index.html").read_text(encoding="utf-8")
    sec = html.split('id="view-analytics"')[1].split("</section>")[0]
    opens = len(re.findall(r"<div\b", sec))
    closes = len(re.findall(r"</div>", sec))
    assert opens == closes, f"Unbalanced divs inside #view-analytics: {opens} opens vs {closes} closes"
    idx8 = sec.find("lg:col-span-8")
    idx4 = sec.find("lg:col-span-4")
    assert 0 <= idx8 < idx4
    between = sec[idx8:idx4]
    depth = len(re.findall(r"<div\b", between)) - len(re.findall(r"</div>", between))
    assert depth == 0, f"lg:col-span-4 is nested inside lg:col-span-8 (depth={depth})"

    # 2. Seed BrokerArchiveStore with 2 dates & verify date-range query + /api/backtest/run comparison
    orch, app, engine = _build_test_client(tmp_path)
    try:
        d1 = "2026-12-04"
        d2 = "2026-12-08"
        for sd, tsym, rpnl in ((d1, "NIFTY08DEC26C26000", 1850.0), (d2, "SENSEX26D1084900CE", -620.0)):
            arch_res = orch.broker_archive.archive_live_snapshot(
                {
                    "connected": True,
                    "user_id": "FA53975",
                    "account_id": "FA53975",
                    "cash": 80000.0,
                    "net_available": 80000.0,
                    "realized_pnl": rpnl,
                    "unrealized_pnl": 0.0,
                    "orders": [{"norenordno": f"ORD_{sd}", "tsym": tsym, "status": "COMPLETE", "trantype": "B", "qty": "65"}],
                    "trades": [{"flid": f"FL_{sd}", "norenordno": f"ORD_{sd}", "tsym": tsym, "trantype": "B", "flqty": "65", "flprc": "100"}],
                    "positions": [{"tsym": tsym, "exch": "NFO", "prd": "M", "netqty": "0", "rpnl": str(rpnl), "urmtom": "0"}],
                },
                session_date=sd,
                sync=True,
            )
            assert arch_res["stored"] is True

        q_range = orch.broker_archive.query_archive(start_date=d2, end_date=d2)
        assert q_range["ok"] is True
        assert q_range["summary"]["archived_days"] == 1
        assert q_range["summary"]["total_pnl"] == -620.0
        assert len(q_range["by_date"]) == 1 and q_range["by_date"][0]["date"] == d2

        # 3. Verify recent Yahoo top-up merges newer bars onto stale local cache for custom end_date
        bi.clear_in_memory_cache()
        stale_bar = Candle(
            timestamp=IST.localize(datetime(2026, 12, 4, 9, 15, 0)),
            open=26000.0, high=26020.0, low=25990.0, close=26010.0, volume=100, is_closed=True,
        )
        fresh_bar = Candle(
            timestamp=IST.localize(datetime(2026, 12, 8, 9, 15, 0)),
            open=25900.0, high=25930.0, low=25895.0, close=25920.0, volume=120, is_closed=True,
        )
        monkeypatch.setattr(ubd, "load_candles_from_cache", lambda idx: [stale_bar])
        monkeypatch.setattr(ubd, "load_vix_map", lambda: {})
        monkeypatch.setattr(bi, "_fetch_yahoo_5m", lambda sym, s, e: [fresh_bar] if sym == "NIFTY" else [])

        with TestClient(app) as client:
            r_arch = client.get(f"/api/broker/archive?start_date={d1}&end_date={d1}")
            assert r_arch.status_code == 200
            assert r_arch.json()["summary"]["total_pnl"] == 1850.0

            r_bt = client.post(
                "/api/backtest/run",
                json={
                    "strategy_profile": "NIFTY_04011_ST",
                    "indices": ["NIFTY"],
                    "start_date": d2,
                    "end_date": d2,
                    "data_source": "AUTO",
                    "force_refresh": True,
                },
            )
            assert r_bt.status_code == 200
            bt_body = r_bt.json()
            assert bt_body["ok"] is True
            assert bt_body["data_source"] == "LOCAL_CACHE+YAHOO_LIVE"
            assert bt_body["broker_archive"]["archived_days"] == 1
            assert bt_body["broker_archive"]["live_total_pnl"] == -620.0
    finally:
        bi.clear_in_memory_cache()
        asyncio.run(engine.dispose())


def test_trend_meter_nr7_cpr_and_sync(tmp_path: Path) -> None:
    from datetime import datetime, timedelta
    from zoneinfo import ZoneInfo
    from engine.candle_builder import Candle

    ist = ZoneInfo("Asia/Kolkata")
    orch, _app, engine = _build_test_client(tmp_path)
    try:
        # Build 7 prior trading days where Day 6 is wide (CPR spans 24800..25200)
        # and Day 7 (latest prev day) is NR7 + tight (<0.65%) + Inside CPR!
        today = datetime.now(ist).date()
        # Generate 7 strictly earlier weekdays
        prev_dates = []
        d_cur = today - timedelta(days=1)
        while len(prev_dates) < 7:
            if d_cur.weekday() < 5:
                prev_dates.append(d_cur)
            d_cur -= timedelta(days=1)
        prev_dates.reverse()

        ranges = [
            (25000.0, 25300.0, 24900.0, 25100.0),  # 400pt
            (25100.0, 25350.0, 24950.0, 25150.0),  # 400pt
            (25150.0, 25450.0, 25000.0, 25200.0),  # 450pt
            (25200.0, 25500.0, 25050.0, 25250.0),  # 450pt
            (25250.0, 25550.0, 25100.0, 25300.0),  # 450pt
            (25000.0, 25400.0, 24700.0, 25300.0),  # Day 6: wide, PP=25133, BC=25050, TC=25217
            (25130.0, 25200.0, 25080.0, 25140.0),  # Day 7: 120pt (~0.48%), PP=25140, BC=25140, TC=25140 -> NR7 + TIGHT + INSIDE CPR!
        ]
        nf_builder = orch.candle_builders["NIFTY"]
        for d_val, (o_v, h_v, l_v, c_v) in zip(prev_dates, ranges):
            t1 = datetime(d_val.year, d_val.month, d_val.day, 9, 15, tzinfo=ist)
            t2 = datetime(d_val.year, d_val.month, d_val.day, 15, 20, tzinfo=ist)
            nf_builder._candles[t1] = Candle(timestamp=t1, open=o_v, high=h_v, low=l_v, close=(o_v + c_v) / 2.0, volume=100, is_closed=True)
            nf_builder._candles[t2] = Candle(timestamp=t2, open=(o_v + c_v) / 2.0, high=h_v, low=l_v, close=c_v, volume=100, is_closed=True)

        # BANKNIFTY: Day 7 has a 0.72% range (tight under BNF <0.80% threshold + NR7)
        bnf_ranges = [
            (63000.0, 63600.0, 62900.0, 63200.0),  # 700pt (~1.11%)
            (63100.0, 63800.0, 63000.0, 63300.0),  # 800pt (~1.26%)
            (63200.0, 63900.0, 63100.0, 63400.0),  # 800pt (~1.26%)
            (63200.0, 64000.0, 63100.0, 63500.0),  # 900pt (~1.42%)
            (63300.0, 64000.0, 63200.0, 63600.0),  # 800pt (~1.26%)
            (63100.0, 63900.0, 62900.0, 63400.0),  # 1000pt (~1.58%)
            (63200.0, 63450.0, 62995.0, 63200.0),  # 455pt (~0.72%) -> NR7 + TIGHT for BNF
        ]
        bnf_builder = orch.candle_builders["BANKNIFTY"]
        for d_val, (o_v, h_v, l_v, c_v) in zip(prev_dates, bnf_ranges):
            t1 = datetime(d_val.year, d_val.month, d_val.day, 9, 15, tzinfo=ist)
            t2 = datetime(d_val.year, d_val.month, d_val.day, 15, 20, tzinfo=ist)
            bnf_builder._candles[t1] = Candle(timestamp=t1, open=o_v, high=h_v, low=l_v, close=(o_v + c_v) / 2.0, volume=100, is_closed=True)
            bnf_builder._candles[t2] = Candle(timestamp=t2, open=(o_v + c_v) / 2.0, high=h_v, low=l_v, close=c_v, volume=100, is_closed=True)

        # SENSEX: Day 7 has a wide 1.35% range (not NR7, not tight, not inside CPR, opens ABOVE CPR)
        sx_ranges = [
            (82000.0, 82500.0, 81800.0, 82100.0),  # 700pt (~0.85%)
            (82100.0, 82600.0, 81900.0, 82200.0),  # 700pt (~0.85%)
            (82000.0, 82500.0, 81850.0, 82150.0),  # 650pt (~0.79%)
            (82100.0, 82650.0, 81950.0, 82250.0),  # 700pt (~0.85%)
            (82200.0, 82700.0, 82000.0, 82300.0),  # 700pt (~0.85%)
            (82000.0, 82600.0, 81900.0, 82100.0),  # 700pt, wide-ish prev CPR
            (81900.0, 83000.0, 81890.0, 82220.0),  # 1110pt (~1.35%), TC>BC and not inside prev CPR -> NORMAL
        ]
        sx_builder = orch.candle_builders["SENSEX"]
        for d_val, (o_v, h_v, l_v, c_v) in zip(prev_dates, sx_ranges):
            t1 = datetime(d_val.year, d_val.month, d_val.day, 9, 15, tzinfo=ist)
            t2 = datetime(d_val.year, d_val.month, d_val.day, 15, 20, tzinfo=ist)
            sx_builder._candles[t1] = Candle(timestamp=t1, open=o_v, high=h_v, low=l_v, close=(o_v + c_v) / 2.0, volume=100, is_closed=True)
            sx_builder._candles[t2] = Candle(timestamp=t2, open=(o_v + c_v) / 2.0, high=h_v, low=l_v, close=c_v, volume=100, is_closed=True)

        # Simulate all 3 indices breaking above their upper bands
        indices_data = {
            "NIFTY": {"spot_ltp": 25300.0, "band_upper": 25250.0, "band_lower": 25050.0},
            "BANKNIFTY": {"spot_ltp": 63500.0, "band_upper": 63400.0, "band_lower": 62900.0},
            "SENSEX": {"spot_ltp": 82800.0, "band_upper": 82700.0, "band_lower": 82000.0},
        }
        tm = orch.build_trend_meter(indices_data, [], now_ist=datetime(today.year, today.month, today.day, 10, 0, tzinfo=ist))
        assert tm["ready"] is True
        assert tm["level"] == "HIGH"
        assert tm["nr7"] is True
        assert tm["tight_prev_day"] is True
        assert tm["cpr"]["inside_cpr"] is True
        assert tm["cpr"]["open_vs_cpr"] == "ABOVE"
        assert tm["synced"]["count"] == 3
        assert tm["synced"]["direction"] == "CE"
        assert "NR7" in tm["signals"]
        assert "3/3 SYNCED CE" in tm["signals"]
        assert tm["per_index"]["NIFTY"]["level"] == "HIGH"
        assert tm["per_index"]["BANKNIFTY"]["level"] == "HIGH"
        assert tm["per_index"]["BANKNIFTY"]["tight_prev_day"] is True
        assert tm["per_index"]["BANKNIFTY"]["tight_threshold_pct"] == 0.8
        assert tm["per_index"]["SENSEX"]["level"] == "NORMAL"
        assert tm["coiled_indices"] == ["NIFTY", "BANKNIFTY"]
    finally:
        asyncio.run(engine.dispose())


def test_trend_meter_plan_b_schedule_advice(tmp_path: Path) -> None:
    from datetime import date, datetime, timedelta
    from zoneinfo import ZoneInfo
    from engine.candle_builder import Candle

    ist = ZoneInfo("Asia/Kolkata")
    orch, _app, engine = _build_test_client(tmp_path)
    try:
        # Use a fixed Thursday (2026-12-31)
        thu = date(2026, 12, 31)
        now_thu = datetime(2026, 12, 31, 10, 35, tzinfo=ist)
        prev_dates = []
        d_cur = thu - timedelta(days=1)
        while len(prev_dates) < 7:
            if d_cur.weekday() < 5:
                prev_dates.append(d_cur)
            d_cur -= timedelta(days=1)
        prev_dates.reverse()

        def _seed_wide(idx_name: str, base: float) -> None:
            builder = orch.candle_builders[idx_name]
            builder._candles.clear()
            # 6 normal days + 1 wide day (1.8%+) with wide CPR, opening BELOW CPR
            for i, d_val in enumerate(prev_dates):
                t1 = datetime(d_val.year, d_val.month, d_val.day, 9, 15, tzinfo=ist)
                t2 = datetime(d_val.year, d_val.month, d_val.day, 15, 20, tzinfo=ist)
                if i < 6:
                    o_v, h_v, l_v, c_v = base, base * 1.006, base * 0.996, base * 1.001
                else:
                    o_v, h_v, l_v, c_v = base, base * 1.015, base * 0.996, base * 0.998
                builder._candles[t1] = Candle(timestamp=t1, open=o_v, high=h_v, low=l_v, close=(o_v + c_v) / 2.0, volume=100, is_closed=True)
                builder._candles[t2] = Candle(timestamp=t2, open=(o_v + c_v) / 2.0, high=h_v, low=l_v, close=c_v, volume=100, is_closed=True)

        _seed_wide("NIFTY", 25000.0)
        _seed_wide("BANKNIFTY", 62000.0)
        _seed_wide("SENSEX", 81500.0)

        indices_data = {
            "NIFTY": {"spot_ltp": 24900.0, "band_upper": 25200.0, "band_lower": 24800.0},
            "BANKNIFTY": {"spot_ltp": 61700.0, "band_upper": 62500.0, "band_lower": 61500.0},
            "SENSEX": {"spot_ltp": 81100.0, "band_upper": 82000.0, "band_lower": 80800.0},
        }

        # 1) Default Plan B (SX only on Thu)
        orch.risk_manager.set_weekday_schedule(
            enabled=True,
            index_weekdays={
                "NIFTY": ["Mon", "Tue", "Wed", "Fri"],
                "BANKNIFTY": ["Tue", "Wed", "Fri"],
                "SENSEX": ["Tue", "Thu", "Fri"],
            },
        )
        tm1 = orch.build_trend_meter(indices_data, [], now_ist=now_thu)
        assert tm1["plan_b_action"] == "STICK_PLAN_B"
        assert "SX only on Thu" in tm1["advice"]

        # 2) User overrides NF + BNF ON for Thu with no coil signals
        orch.risk_manager.set_weekday_schedule(
            enabled=True,
            index_weekdays={
                "NIFTY": ["Mon", "Tue", "Wed", "Thu", "Fri"],
                "BANKNIFTY": ["Tue", "Wed", "Thu", "Fri"],
                "SENSEX": ["Tue", "Thu", "Fri"],
            },
        )
        tm2 = orch.build_trend_meter(indices_data, [], now_ist=now_thu)
        assert tm2["plan_b_action"] == "REVERT_PLAN_B"
        assert tm2["extra_non_coiled_on"] == ["NIFTY", "BANKNIFTY"]
        assert "turning NF & BNF OFF for Thu" in tm2["advice"]

        # 3) Reset Plan B and make BNF coiled (NR7 + tight <0.80%) on Thu
        orch.risk_manager.set_weekday_schedule(
            enabled=True,
            index_weekdays={
                "NIFTY": ["Mon", "Tue", "Wed", "Fri"],
                "BANKNIFTY": ["Tue", "Wed", "Fri"],
                "SENSEX": ["Tue", "Thu", "Fri"],
            },
        )
        bnf_b = orch.candle_builders["BANKNIFTY"]
        d_last = prev_dates[-1]
        bnf_b._candles[datetime(d_last.year, d_last.month, d_last.day, 9, 15, tzinfo=ist)] = Candle(
            timestamp=datetime(d_last.year, d_last.month, d_last.day, 9, 15, tzinfo=ist),
            open=62000.0, high=62250.0, low=61950.0, close=62100.0, volume=100, is_closed=True,
        )
        bnf_b._candles[datetime(d_last.year, d_last.month, d_last.day, 15, 20, tzinfo=ist)] = Candle(
            timestamp=datetime(d_last.year, d_last.month, d_last.day, 15, 20, tzinfo=ist),
            open=62100.0, high=62250.0, low=61950.0, close=62050.0, volume=100, is_closed=True,
        )
        tm3 = orch.build_trend_meter(indices_data, [], now_ist=now_thu)
        assert tm3["plan_b_action"] == "OVERRIDE_CANDIDATE"
        assert tm3["off_coiled_candidates"] == ["BANKNIFTY"]
        assert "BNF" in tm3["advice"]

        # 4) Single 1/4 signal (3/3 SYNC CE alone on a wide 1.8%+ day) stays NORMAL (requires >= 2/4 for HIGH)
        _seed_wide("BANKNIFTY", 62000.0)
        synced_only_data = {
            "NIFTY": {"spot_ltp": 25500.0, "band_upper": 25200.0, "band_lower": 24800.0},
            "BANKNIFTY": {"spot_ltp": 63000.0, "band_upper": 62500.0, "band_lower": 61500.0},
            "SENSEX": {"spot_ltp": 82500.0, "band_upper": 82000.0, "band_lower": 80800.0},
        }
        tm_1of4 = orch.build_trend_meter(synced_only_data, [], now_ist=now_thu)
        assert tm_1of4["score"] == 1
        assert tm_1of4["synced"]["count"] == 3
        assert tm_1of4["level"] == "NORMAL"
        assert tm_1of4["headline"] == "NORMAL TREND DAY"
    finally:
        asyncio.run(engine.dispose())


def test_non_blocking_broker_snapshot_and_per_option_ltp_staleness(tmp_path: Path) -> None:
    import time as time_mod
    from datetime import date, datetime
    from zoneinfo import ZoneInfo
    from broker.instrument_mapper import InstrumentContract
    from engine.risk_manager import ActivePosition, PositionState

    ist = ZoneInfo("Asia/Kolkata")
    orch, _app, engine = _build_test_client(tmp_path)
    try:
        client = orch.client
        # 1) Global tick is fresh (NIFTY spot), but option token has no tick -> stale!
        client.update_ltp("NSE|26000", 25100.0)
        assert client.get_ltp_age_sec("BFO|999999") == 9999.0

        # 2) Seed an active SENSEX option position and mark its tick stale
        contract = InstrumentContract(
            index_name="SENSEX",
            exchange="BFO",
            token="999999",
            tradingsymbol="SENSEX2710781700CE",
            expiry=date(2027, 1, 7),
            strike=81700,
            option_type="CE",
            lot_size=25,
        )
        pos = ActivePosition(
            trade_id="T-STALE-1",
            index_name="SENSEX",
            contract=contract,
            signal_type="CE_BUY",
            state=PositionState.OPEN_FULL,
            initial_qty=50,
            remaining_qty=50,
            entry_order_id="PAPER-1",
            entry_limit_price=890.0,
            entry_submitted_monotonic=time_mod.monotonic(),
            entry_avg_price=890.0,
            sl_order_id="PAPER-SL-1",
            sl_trigger_price=690.0,
            last_ltp=890.0,
            entry_time=datetime.now(ist),
        )
        orch.risk_manager.positions["SENSEX"] = pos
        client.update_ltp("BSE|1", 81900.0)
        client.update_ltp("BFO|999999", 890.0)
        assert client.get_ltp_age_sec("BFO|999999") < 1.0

        # Backdate only the option token timestamp while global spot stays fresh
        client.last_tick_by_key["BFO|999999"] -= 10.0
        quote_calls: list[tuple[str, str]] = []

        def _fake_get_quotes(exch: str, tok: str, expected_tsym: str = "") -> dict:
            quote_calls.append((exch, tok))
            return {"stat": "Ok", "exch": exch, "tk": tok, "tsym": expected_tsym, "lp": "940.0"}

        client.get_quotes = _fake_get_quotes  # type: ignore[method-assign]
        orch._refresh_active_options_via_rest(force=False, max_age_sec=3.0)
        assert quote_calls == [("BFO", "999999")]
        assert pos.last_ltp == 940.0
        assert round(pos.unrealized_pnl, 2) == 2500.0

        # 3) Non-blocking broker snapshot returns stale cache immediately while refreshing in bg
        client.api.access_token = "tok-test"
        client._broker_snapshot_cache = {
            "connected": True,
            "books_complete": True,
            "cash": 111111.0,
            "net_available": 111111.0,
        }
        client._broker_snapshot_ts = time_mod.monotonic() - 120.0  # stale!

        def _slow_limits() -> dict:
            time_mod.sleep(1.5)
            return {"stat": "Ok", "cash": "222222", "payin": "0", "payout": "0", "brkcollamt": "0", "marginused": "0"}

        client.api.get_limits = _slow_limits  # type: ignore[method-assign]
        client.api.get_user_details = lambda: {"stat": "Ok", "uname": "TEST"}  # type: ignore[method-assign]
        client.api.get_order_book = lambda **_kw: []  # type: ignore[method-assign]
        client.api.get_trade_book = lambda **_kw: []  # type: ignore[method-assign]
        client.api.get_positions = lambda **_kw: []  # type: ignore[method-assign]
        client.api.get_holdings = lambda **_kw: []  # type: ignore[method-assign]

        t0 = time_mod.monotonic()
        snap_fast = client.get_live_broker_snapshot(force=False, allow_stale_bg=True)
        elapsed = time_mod.monotonic() - t0
        assert elapsed < 0.25
        assert snap_fast["cash"] == 111111.0

        # Wait briefly for background thread to finish updating the cache
        for _ in range(30):
            if client._broker_snapshot_cache and client._broker_snapshot_cache.get("cash") == 222222.0:
                break
            time_mod.sleep(0.1)
        assert client._broker_snapshot_cache["cash"] == 222222.0
    finally:
        asyncio.run(engine.dispose())



