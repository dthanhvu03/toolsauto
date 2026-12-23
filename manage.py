#!/usr/bin/env python3
"""
Unified management CLI (Phase 2 SaaS Hardening).

Examples:
  python manage.py db backup
  python manage.py db upgrade
  python manage.py db stamp head          # existing DB already matches models — mark migrated without SQL
  python manage.py worker status
  python manage.py viral scan
  python manage.py serve

DB path: env DB_PATH or storage/data/auto_publisher.db. Backup before first Alembic run on production data.
"""
from __future__ import annotations

import logging
import os
import shutil
import subprocess
import sys
from datetime import datetime
from pathlib import Path
from typing import Optional

import typer

# Console Windows mac dinh cp1252: moi chuoi tieng Viet in ra deu nem
# UnicodeEncodeError va giet lenh. errors="replace" de tham chi console cu cung chi
# hien dau hoi thay vi lam hong ca tien trinh.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, OSError):  # pragma: no cover - stream khong ho tro
        pass

ROOT = Path(__file__).resolve().parent
if str(ROOT / "apps") not in sys.path:  # PLAN-262: package nằm trong apps/
    sys.path.insert(0, str(ROOT / "apps"))

app = typer.Typer(help="Auto Publisher — manage.py")
db_app = typer.Typer(help="Alembic database migrations")
worker_app = typer.Typer(help="Worker / PM2 helpers")
viral_app = typer.Typer(help="Viral scan & processing")
pages_app = typer.Typer(help="Facebook page tools (archived scripts)")
insights_app = typer.Typer(help="Insights scraping (archived script)")
ai_app = typer.Typer(help="AI provider tools")
buffer_app = typer.Typer(help="Buffer API — kênh và xếp hàng bài")
storage_app = typer.Typer(help="Storage retention and cleanup tools")

app.add_typer(db_app, name="db")
app.add_typer(ai_app, name="ai")
app.add_typer(buffer_app, name="buffer")
app.add_typer(worker_app, name="worker")
app.add_typer(viral_app, name="viral")
app.add_typer(pages_app, name="pages")
app.add_typer(insights_app, name="insights")
app.add_typer(storage_app, name="storage")


def _env() -> dict:
    return {**os.environ, "PYTHONPATH": os.pathsep.join([str(ROOT / "apps"), str(ROOT)])}


def _alembic(args: list[str]) -> None:
    subprocess.check_call([sys.executable, "-m", "alembic", *args], cwd=str(ROOT), env=_env())


@db_app.command("upgrade")
def db_upgrade(revision: str = typer.Argument("head", help="Target revision (default: head)")) -> None:
    """Apply pending migrations.

    If the DB already has all tables from a pre-Alembic install, run `db stamp head` once instead of upgrade.
    """
    import sqlite3
    from toolsauto.config import DB_PATH
    
    try:
        conn = sqlite3.connect(DB_PATH)
        cursor = conn.cursor()
        cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name LIKE '_alembic_tmp_%'")
        for (tmp_table,) in cursor.fetchall():
            cursor.execute(f"DROP TABLE {tmp_table}")
            typer.echo(f"[cleanup] Dropped orphaned Alembic temp table: {tmp_table}")
        conn.commit()
        conn.close()
    except Exception as e:
        typer.echo(f"Warning: Failed to clean tmp tables: {e}")

    _alembic(["upgrade", revision])


@db_app.command("migrate")
def db_migrate() -> None:
    """Alias for `db upgrade head`."""
    _alembic(["upgrade", "head"])


@db_app.command("downgrade")
def db_downgrade(revision: str = typer.Argument(..., help="Target revision (e.g. -1 or revision id)")) -> None:
    """Revert migrations (use with care)."""
    _alembic(["downgrade", revision])


@db_app.command("history")
def db_history() -> None:
    _alembic(["history"])


@db_app.command("current")
def db_current() -> None:
    """Show current Alembic revision."""
    _alembic(["current"])


@db_app.command("stamp")
def db_stamp(revision: str = typer.Argument("head", help="Revision id to stamp")) -> None:
    """Mark DB at revision without running migration SQL (for existing DBs that already match models)."""
    _alembic(["stamp", revision])


@db_app.command("stamp-if-needed")
def stamp_if_needed() -> None:
    """Stamp head if DB has tables but no alembic_version."""
    import sqlite3
    from toolsauto.config import DB_PATH
    
    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = [r[0] for r in cursor.fetchall()]
    conn.close()

    has_tables = len(tables) > 1  # có tables thực sự
    has_version = "alembic_version" in tables

    if has_tables and not has_version:
        print("DB exists without alembic_version -> stamping head...")
        _alembic(["stamp", "head"])
    else:
        print("alembic_version OK, skipping stamp.")


@db_app.command("revision")
def db_revision(
    message: str = typer.Option(..., "--message", "-m", help="Migration message"),
    autogenerate: bool = typer.Option(True, "--autogenerate/--empty", help="Autogenerate from models"),
) -> None:
    """Create a new migration (dev)."""
    if autogenerate:
        _alembic(["revision", "--autogenerate", "-m", message])
    else:
        _alembic(["revision", "-m", message])


def _parse_db_url(url: str) -> dict:
    """Tách DATABASE_URL kiểu SQLAlchemy thành tham số kết nối cho pg_dump."""
    from urllib.parse import unquote, urlparse

    parsed = urlparse(url.replace("postgresql+psycopg2://", "postgresql://"))
    return {
        "user": unquote(parsed.username or "postgres"),
        "password": unquote(parsed.password or ""),
        "host": parsed.hostname or "localhost",
        "port": str(parsed.port or 5432),
        "dbname": (parsed.path or "/").lstrip("/") or "postgres",
    }


@db_app.command("backup")
def db_backup(
    keep: int = typer.Option(
        14, "--keep", help="Giu lai N ban dump moi nhat, 0 = giu tat ca."
    ),
) -> None:
    """Dump database ra storage/db/backups/<db>_<timestamp>.sql.

    Postgres: dùng pg_dump trên PATH, nếu không có thì fallback `docker exec` vào
    container (tên lấy từ env POSTGRES_CONTAINER, mặc định toolsauto_postgres).
    SQLite legacy: copy file như cũ.

    Thất bại thì thoát khác 0. Trước đây lệnh này copy2(DB_PATH) — tức là backup
    file SQLite legacy chứ không phải Postgres đang chạy — mà vẫn in thành công.
    """
    from toolsauto.config import DATABASE_URL, DB_PATH
    from toolsauto.core.observability import heartbeat  # ADR-014: ping / hoac /fail

    ts = datetime.now().strftime("%Y%m%d_%H%M%S")

    if not DATABASE_URL.startswith("postgres"):
        src = Path(DB_PATH)
        if not src.is_file():
            typer.echo(f"Database file not found: {src}", err=True)
            heartbeat.ping(heartbeat.KEY_BACKUP, fail=True)
            raise typer.Exit(code=1)
        dest = src.parent / f"{src.name}.bak.{ts}"
        shutil.copy2(src, dest)
        typer.echo(f"Backed up (sqlite): {dest}")
        return

    cfg = _parse_db_url(DATABASE_URL)
    backup_dir = Path("storage/db/backups")
    backup_dir.mkdir(parents=True, exist_ok=True)
    dest = backup_dir / f"{cfg['dbname']}_{ts}.sql"

    env = os.environ.copy()
    if cfg["password"]:
        env["PGPASSWORD"] = cfg["password"]

    if shutil.which("pg_dump"):
        cmd = ["pg_dump", "-h", cfg["host"], "-p", cfg["port"],
               "-U", cfg["user"], "-d", cfg["dbname"], "--no-owner", "--no-acl"]
        how = "pg_dump"
    elif shutil.which("docker"):
        container = os.getenv("POSTGRES_CONTAINER", "toolsauto_postgres")
        cmd = ["docker", "exec"]
        if cfg["password"]:
            cmd += ["-e", f"PGPASSWORD={cfg['password']}"]
        cmd += [container, "pg_dump", "-U", cfg["user"], "-d", cfg["dbname"],
                "--no-owner", "--no-acl"]
        how = f"docker exec {container}"
    else:
        typer.echo("Không tìm thấy pg_dump lẫn docker — không thể backup Postgres.", err=True)
        heartbeat.ping(heartbeat.KEY_BACKUP, fail=True)
        raise typer.Exit(code=1)

    with open(dest, "wb") as fh:
        proc = subprocess.run(cmd, stdout=fh, stderr=subprocess.PIPE, env=env, check=False)

    if proc.returncode != 0:
        dest.unlink(missing_ok=True)
        typer.echo(f"pg_dump thất bại ({how}): {proc.stderr.decode(errors='replace').strip()}", err=True)
        heartbeat.ping(heartbeat.KEY_BACKUP, fail=True)
        raise typer.Exit(code=1)

    size = dest.stat().st_size
    if size == 0:
        dest.unlink(missing_ok=True)
        typer.echo(f"pg_dump trả về file rỗng ({how}) — coi như thất bại.", err=True)
        heartbeat.ping(heartbeat.KEY_BACKUP, fail=True)
        raise typer.Exit(code=1)

    typer.echo(f"Backed up ({how}): {dest} ({size:,} bytes)")

    # Ban sao ngoai vi (ADR-012). Loi o day KHONG duoc lam backup that bai —
    # ban local da co roi, Drive chi la ban thu hai.
    from toolsauto.core import settings as runtime_settings
    from toolsauto.core.storage import offsite

    if runtime_settings.get_bool("DRIVE_COPY_BACKUPS", True):
        copied = offsite.copy_out(dest, "backup")
        if copied:
            typer.echo(f"  -> Drive: {copied}")

    # Don dump cu de o dia VPS khong day dan — backup lam sap dia thi phan tac dung.
    if keep > 0:
        dumps = sorted(backup_dir.glob(f"{cfg['dbname']}_*.sql"), reverse=True)
        for stale in dumps[keep:]:
            try:
                stale.unlink()
                typer.echo(f"  pruned: {stale.name}")
            except OSError as exc:
                typer.echo(f"  [WARN] khong xoa duoc {stale.name}: {exc}", err=True)

    heartbeat.ping(heartbeat.KEY_BACKUP)  # dump + offsite xong: bao "con song"


@db_app.command("drive-check")
def db_drive_check() -> None:
    """Kiem tra thu muc Google Drive co dung duoc khong (ADR-012)."""
    from toolsauto.core.storage import offsite

    root = offsite.get_root()
    ok, message = offsite.check_root(root)
    typer.echo(("[OK] " if ok else "[LOI] ") + message)
    if not ok:
        raise typer.Exit(code=1)


@ai_app.command("check")
def ai_check() -> None:
    """Kiem key AI truoc khi bat stack (ADR-014): goi 1 request nho toi moi provider co key.

    Di qua dung client dang chay that (native_fallback / openrouter_fallback) de
    kiem cai se duoc dung, khong phai mot ban sao. Thoat ma 1 neu co provider FAIL
    hoac khong co key nao. KHONG in gia tri key.
    """
    # Key AI co the nam trong runtime_settings (/app/settings) chu khong phai .env — tien
    # trinh web ap override luc khoi dong nen thay, CLI thi khong. Ap trươc khi kiem, neu
    # khong lenh nay bao "chua co key" trong khi web van goi AI duoc (ADR-021).
    try:
        from toolsauto.core.database.core import SessionLocal
        from toolsauto.core import settings as _rs

        with SessionLocal() as _db:
            _rs.apply_runtime_overrides_to_config(_db)
    except Exception:
        pass

    import toolsauto.config as config

    prompt = "Tra loi dung mot tu: OK"
    gemini_key = (getattr(config, "GEMINI_API_KEY", "") or "").strip()
    or_key = (getattr(config, "OPENROUTER_API_KEY", "") or "").strip()

    if not gemini_key and not or_key:
        typer.echo("Chua co key AI nao. Dien vao .env mot trong hai:", err=True)
        typer.echo("  GEMINI_API_KEY=AIza...      (aistudio.google.com/apikey)", err=True)
        typer.echo("  OPENROUTER_API_KEY=...      (+ OPENROUTER_BASE_URL / OPENROUTER_MODEL)", err=True)
        raise typer.Exit(code=1)

    def _short(text: str, width: int = 60) -> str:
        return " ".join((text or "").split())[:width]

    failed = False

    if gemini_key:
        if not gemini_key.startswith("AIza"):
            typer.echo("[WARN] gemini: khong phai API key Gemini — key that dang AIza... (aistudio.google.com/apikey)")
        from toolsauto.core.ai import native_fallback

        text, meta = native_fallback.call_native_gemini(prompt)
        if meta.get("ok"):
            typer.echo(f"[OK] gemini: {meta.get('model')} -> {_short(text)}")
        else:
            failed = True
            typer.echo(f"[FAIL] gemini: {_short(str(meta.get('fail_reason')), 200)}")

    if or_key:
        from toolsauto.core.ai import openrouter_fallback

        label = f"{config.OPENROUTER_BASE_URL} / {config.OPENROUTER_MODEL}"
        text, meta = openrouter_fallback.call_openrouter(prompt)
        if meta.get("ok"):
            typer.echo(f"[OK] openrouter ({label}): {meta.get('model')} -> {_short(text)}")
        else:
            failed = True
            typer.echo(f"[FAIL] openrouter ({label}): {_short(str(meta.get('fail_reason')), 200)}")

    if failed:
        raise typer.Exit(code=1)


@worker_app.command("status")
def worker_status() -> None:
    """Print worker row from system_state (heartbeat, job, safe mode)."""
    import time

    from toolsauto.core.database.core import SessionLocal
    from toolsauto.core.queue.worker import WorkerService

    with SessionLocal() as db:
        state = WorkerService.get_or_create_state(db)
        now = int(time.time())
        hb_age = (now - state.heartbeat_at) if state.heartbeat_at else None
        uptime = (now - state.worker_started_at) if state.worker_started_at else None

        typer.echo(f"worker_status: {state.worker_status}")
        typer.echo(f"heartbeat_at: {state.heartbeat_at} (age_s: {hb_age})")
        typer.echo(f"current_job_id: {state.current_job_id}")
        typer.echo(f"safe_mode: {state.safe_mode}")
        typer.echo(f"pending_command: {state.pending_command}")
        if uptime is not None:
            typer.echo(f"uptime_s: {uptime}")


@worker_app.command("restart")
def worker_restart(
    name: str = typer.Argument(
        "all",
        help="PM2 process name or 'all' (override with env PM2_APP)",
    ),
) -> None:
    """Restart PM2 process(es). Uses `pm2 restart <name>`."""
    pm2 = shutil.which("pm2")
    if not pm2:
        typer.echo("pm2 not found on PATH. Restart workers manually.", err=True)
        raise typer.Exit(code=1)
    target = os.getenv("PM2_APP", name)
    subprocess.check_call([pm2, "restart", target], cwd=str(ROOT), env=_env())


@viral_app.command("scan")
def viral_scan() -> None:
    """TikTok competitor channel scan → new ViralMaterial rows."""
    from toolsauto.core.database.core import SessionLocal
    from toolsauto.features.viral_intake.scan import run_tiktok_competitor_scan

    with SessionLocal() as db:
        n, ch, sq, sm = run_tiktok_competitor_scan(db)
    typer.echo(f"new_videos={n} channels_scanned={ch} skipped_quota={sq} skipped_mega={sm}")


@viral_app.command("process")
def viral_process() -> None:
    """Download / queue viral materials (yt-dlp pipeline)."""
    from toolsauto.core.database.core import SessionLocal
    from toolsauto.features.viral_intake.processor import ViralProcessorService

    svc = ViralProcessorService()
    with SessionLocal() as db:
        svc.process_all(db)
    typer.echo("process_all finished.")


@viral_app.command("clean")
def viral_clean(
    force: bool = typer.Option(False, "--force", "-f", help="Bypass maintenance hourly throttle"),
) -> None:
    """Orphan target cleanup + stale NEW virals (same as maintenance helper)."""
    from toolsauto.core.database.core import SessionLocal
    from workers import maintenance as maint

    if force:
        maint._last_orphan_cleanup_ts = 0
    with SessionLocal() as db:
        maint._cleanup_orphaned_virals(db)
    typer.echo("clean done.")


def _run_archived_script(rel: str, extra: list[str]) -> None:
    script = ROOT / "scripts" / "archive" / rel
    if not script.is_file():
        typer.echo(f"Script not found: {script}", err=True)
        raise typer.Exit(code=1)
    subprocess.check_call([sys.executable, str(script), *extra], cwd=str(ROOT), env=_env())


@pages_app.command("scrape")
def pages_scrape(
    account: Optional[int] = typer.Option(None, "--account", "-a", help="Single account id"),
) -> None:
    """Run archived scrape_pages.py (managed Facebook pages)."""
    cmd: list[str] = []
    if account is not None:
        cmd.extend(["--account", str(account)])
    _run_archived_script("scrape_pages.py", cmd)


@insights_app.command("scrape")
def insights_scrape() -> None:
    """Run archived scrape_insights.py."""
    _run_archived_script("scrape_insights.py", [])


def _register_web_notifier() -> None:
    """
    ADR-022 — dang ky kenh Telegram cho chinh tien trinh web.

    Token co the nam trong bang ``runtime_settings`` (Owner luu qua /app/settings) chu khong
    phai ``.env``, nen phai ``apply_runtime_overrides_to_config`` TRUOC khi doc config —
    dung bai hoc ADR-021. Khong co token thi chi ghi log roi chay tiep; moi loi o day deu
    bi nuot vi thong bao hong KHONG duoc chan server khoi dong.
    """
    log = logging.getLogger("toolsauto")
    try:
        import toolsauto.config as _config
        from toolsauto.core import settings as _runtime_settings
        from toolsauto.core.database.core import SessionLocal
        from toolsauto.core.notifier.service import NotifierService, TelegramNotifier

        with SessionLocal() as _db:
            _runtime_settings.apply_runtime_overrides_to_config(_db)

        token = (getattr(_config, "TELEGRAM_BOT_TOKEN", "") or "").strip()
        chat = (getattr(_config, "TELEGRAM_CHAT_ID", "") or "").strip()
        if token and chat:
            NotifierService.register(TelegramNotifier(token, chat))
            log.info("serve: đã bật thông báo Telegram (chat %s)", chat)
        else:
            log.info("serve: không có TELEGRAM_BOT_TOKEN/TELEGRAM_CHAT_ID, bỏ qua thông báo Telegram")
    except Exception:
        log.warning("serve: không đăng ký được kênh Telegram — server vẫn chạy", exc_info=True)


@app.command("serve")
def serve(
    # PLAN-261: chỉ nghe trên máy. Ra ngoài đi qua tunnel Cloudflare (127.0.0.1:8000); Windows vào bằng localhost.
    host: str = typer.Option(os.getenv("DASHBOARD_HOST", "127.0.0.1"), "--host"),
    port: int = typer.Option(8000, "--port"),
    reload: bool = typer.Option(True, "--reload/--no-reload"),
) -> None:
    """Start uvicorn dev server (requires DB migrated)."""
    import uvicorn

    # Tien trinh web chay ca cac viec nen (dan link, quet nguon, viet caption) nhung
    # truoc day KHONG cau hinh logger nao -> moi loi trong background task bien mat
    # khong dau vet, ca app.log lan stdout deu trong. Cac worker deu goi dong nay.
    # Luu y: voi --reload, uvicorn tao tien trinh con nen setup o day khong ap dung.
    from toolsauto.utils.logger import setup_shared_logger

    setup_shared_logger("toolsauto")
    _register_web_notifier()

    uvicorn.run("toolsauto.main:app", host=host, port=port, reload=reload)


@app.command("stack")
def stack(
    host: str = typer.Option("127.0.0.1", "--host", help="Web bind host"),
    port: int = typer.Option(0, "--port", help="Web port (0 = app.config.WEB_PORT)"),
    no_web: bool = typer.Option(False, "--no-web", help="Only maintenance + FB publisher + AI generator"),
    reload_web: bool = typer.Option(
        False,
        "--reload-web/--no-reload-web",
        help="Pass --reload to web (creates extra process; off by default in stack)",
    ),
) -> None:
    """Local supervisor: keep 1 web + 1 maintenance + 1 FB publisher + 1 AI generator (PLAN-048)."""
    import toolsauto.config as config
    from toolsauto.platform.local_supervisor import StackConfig, run_stack

    resolved = port if port > 0 else int(getattr(config, "WEB_PORT", 8002) or 8002)
    raise SystemExit(
        run_stack(
            StackConfig(host=host, port=resolved, no_web=no_web, reload_web=reload_web)
        )
    )


def _buffer_client():
    import toolsauto.config as config
    from toolsauto.features.buffer.client import BufferClient, BufferError

    key = (getattr(config, "BUFFER_API_KEY", "") or "").strip()
    if not key:
        typer.echo("Chua co BUFFER_API_KEY. Lay key o Buffer Settings → API.", err=True)
        raise typer.Exit(code=1)
    return BufferClient(key), BufferError


@buffer_app.command("channels")
def buffer_channels() -> None:
    """Liet ke organization va channel. Khong in API key."""
    client, BufferError = _buffer_client()
    try:
        orgs = client.organizations()
    except BufferError as exc:
        typer.echo(f"[LOI] {exc}", err=True)
        raise typer.Exit(code=1)
    if not orgs:
        typer.echo("Khong co organization.")
        raise typer.Exit(code=1)
    for org in orgs:
        org_id = org.get("id") or ""
        typer.echo(f"org {org_id}")
        try:
            rows = client.channels(org_id)
        except BufferError as exc:
            typer.echo(f"  [LOI] {exc}", err=True)
            continue
        for row in rows:
            typer.echo(
                "  {id}  {service}  {name}  paused={paused}".format(
                    id=row.get("id") or "",
                    service=row.get("service") or "",
                    name=row.get("displayName") or row.get("name") or "",
                    paused=row.get("isQueuePaused"),
                )
            )


@buffer_app.command("post")
def buffer_post(
    channel_id: str = typer.Option(..., "--channel", help="Channel id tu lenh channels"),
    text: str = typer.Option(..., "--text"),
    media_url: str = typer.Option("", "--media", help="URL https cong khai (mp4/jpg)"),
    mode: str = typer.Option("addToQueue", "--mode", help="addToQueue | shareNow | shareNext"),
) -> None:
    """Xep 1 bai vao Buffer. Mac dinh vao queue, khong dang ngay."""
    from toolsauto.features.buffer.adapter import normalize_mode

    client, BufferError = _buffer_client()
    try:
        chosen = normalize_mode(mode)
        if chosen == "customScheduled":
            raise BufferError("Lenh post khong nhan customScheduled. Dung schedule_ts tren job.")
        post = client.create_post(
            text=text,
            channel_id=channel_id,
            mode=chosen,
            media_url=media_url.strip() or None,
        )
    except BufferError as exc:
        typer.echo(f"[LOI] {exc}", err=True)
        raise typer.Exit(code=1)
    typer.echo(f"[OK] post {post.get('id')} dueAt={post.get('dueAt')}")


@storage_app.command("audit")
def storage_audit() -> None:
    """Calculates reclaimable bytes without deleting anything (dry-run)."""
    from toolsauto.features.maintenance.storage_cleanup_service import StorageCleanupService

    typer.echo("Auditing storage for reclaimable disk space (dry-run)...")
    data = StorageCleanupService.audit()
    reclaimed_bytes = data.get("reclaimable_bytes", 0)
    reclaimed_mb = reclaimed_bytes / (1024 * 1024)
    typer.echo(f"Total reclaimable: {reclaimed_mb:.2f} MB ({reclaimed_bytes:,} bytes)")
    typer.echo(f"  Media files: {data.get('media_files_count', 0)}")
    typer.echo(f"  Profiles: {data.get('profiles_count', 0)}")
    typer.echo(f"  Logs & Backups: {data.get('logs_count', 0)}")
    if data.get("errors"):
        typer.echo(f"Warnings/Errors encountered: {len(data['errors'])}")
        for err in data["errors"]:
            typer.echo(f"  - {err}", err=True)


@storage_app.command("cleanup")
def storage_cleanup(
    retention_days: int = typer.Option(7, "--retention-days", "-r", help="Retention period for media files in days (default: 7)"),
    dry_run: bool = typer.Option(False, "--dry-run", help="Simulate cleanup without deleting any files"),
    purge_obsolete: bool = typer.Option(False, "--purge-obsolete", help="Permanently delete obsolete test profiles instead of quarantining"),
) -> None:
    """Executes storage cleanup across media, browser profile caches, and logs/backups."""
    from toolsauto.features.maintenance.storage_cleanup_service import StorageCleanupService

    mode = "DRY-RUN" if dry_run else "EXECUTE"
    typer.echo(f"Starting storage cleanup [{mode}] (retention_days={retention_days}, purge_obsolete={purge_obsolete})...")
    res = StorageCleanupService.run_all(
        dry_run=dry_run,
        retention_days=retention_days,
        include_obsolete=purge_obsolete,
        quarantine=not purge_obsolete,
    )
    reclaimed_mb = res.reclaimed_bytes / (1024 * 1024)
    typer.echo(f"Cleanup completed. Total space reclaimed: {reclaimed_mb:.2f} MB ({res.reclaimed_bytes:,} bytes)")
    typer.echo(f"  Media files deleted: {res.media_files_deleted}")
    typer.echo(f"  Profiles cleaned: {res.profiles_cleaned}")
    typer.echo(f"  Logs cleaned: {res.logs_cleaned}")
    if res.errors:
        typer.echo(f"Errors encountered ({len(res.errors)}):", err=True)
        for err in res.errors:
            typer.echo(f"  - {err}", err=True)


if __name__ == "__main__":
    app()
