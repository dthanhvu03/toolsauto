"""SQLite riêng cho tracking. Ví, payout và số dư nằm ở wallet.py (PLAN-066)."""

from __future__ import annotations

try:
    import fcntl
except ImportError:
    fcntl = None
import hashlib
import logging
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

from cashback_bot.commission_validation import (
    CONFIDENCE_INFERRED,
    FRAUD,
    NEEDS_REVIEW,
    REJECTED,
    SETTLEMENT_NOT_VERIFIED,
    SOURCE_REPORT,
    UNKNOWN,
    Assessment,
    assess_raw,
    is_regression,
    is_significant_drop,
)
from cashback_bot.schema import SCHEMA  # lược đồ tách riêng (PLAN-261 đợt 7)

logger = logging.getLogger("cashback_bot")


# Số liệu đối soát thêm (PLAN-066), theo các ô của Addlivetag. NULL: dòng kéo trước PLAN-066.
SHOPEE_CONVERSION_COLUMNS = (
    ("gmv_vnd", "INTEGER"),
    ("item_qty", "INTEGER"),
    ("item_name", "TEXT"),
    ("mcn_fee_vnd", "INTEGER"),
    ("complete_time", "TEXT"),
    ("validation_month", "TEXT"),
)

# Dữ liệu sản phẩm thêm cho thống kê (PLAN-064). Cho phép NULL: link cũ không có.
PRODUCT_INSIGHT_COLUMNS = (
    ("cat_name", "TEXT"),
    ("shop_name", "TEXT"),
    ("seller_commission_vnd", "INTEGER"),
    ("shopee_commission_vnd", "INTEGER"),
    ("commission_rate_bps", "INTEGER"),
    ("is_xtra", "INTEGER"),
    ("is_capped", "INTEGER"),
)


# Trạng thái duyệt hoa hồng (PLAN-074). Ba trạng thái tách cột: order_status / validation_status / settlement_status.
VALIDATION_COLUMNS = (
    ("first_commission_vnd", "INTEGER"),
    ("validation_status", "TEXT NOT NULL DEFAULT 'UNKNOWN'"),
    ("validation_reason", "TEXT"),
    ("fraud_flag", "INTEGER"),
    ("affiliate_item_status", "TEXT"),
    ("checkout_status", "TEXT"),
    ("settlement_status", f"TEXT NOT NULL DEFAULT '{SETTLEMENT_NOT_VERIFIED}'"),
    ("validation_source", "TEXT"),
    ("validation_confidence", "TEXT"),
    ("evidence_ref", "TEXT"),
    ("review_status", "TEXT NOT NULL DEFAULT 'none'"),
    ("reviewed_by", "INTEGER"),
    ("reviewed_at", "TEXT"),
)


@dataclass(frozen=True)
class ConversionChange:
    field: str
    old: str | None
    new: str | None
    significant: bool


@dataclass(frozen=True)
class ConversionResult:
    is_new: bool
    is_matched: bool
    matched_link_id: int | None
    telegram_user_id: int | None
    changes: tuple[ConversionChange, ...]
    validation_status: str


def _text(value) -> str | None:
    return None if value is None else str(value)


# PLAN-088 (C3): tin admin có số tài khoản đầy đủ (bước Đang chuyển) mang dấu này. Gửi xong thì xoá nội dung khỏi
# outbound_messages để số không nằm lại trong DB và các bản backup sau đó.
SCRUB_AFTER_SEND_MARK = "🏦 <b>Chuyển tay</b>"
SCRUBBED_BODY = "(đã xoá sau khi gửi: có số tài khoản)"


# PLAN-235: khách đăng nhập web bằng Google có ID âm như khách Zalo nhưng không có Zalo: tin của họ hiện trên web.
WEB_IDS = "(SELECT internal_user_id FROM channel_identities WHERE channel = 'web_google')"


def _channel_scope(channel: str) -> str:
    """PLAN-082: bot Telegram lo tin admin và tin khách ID dương; bot Zalo lo tin khách ID âm (trừ khách web Google)."""
    if channel == "zalo":
        return f"audience = 'customer' AND chat_id < 0 AND chat_id NOT IN {WEB_IDS}"
    return "(audience = 'admin' OR chat_id > 0)"


def _utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _stamp(moment: datetime | None = None) -> str:
    value = moment or datetime.now(timezone.utc)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _backfill_validation(conn: sqlite3.Connection) -> None:
    """Dòng có từ trước PLAN-074: chép hoa hồng hiện tại làm mốc đầu, đánh giá lại từ raw_json đã lưu.

    Không ghi lịch sử (đây là mốc, không phải thay đổi), không bao giờ ra APPROVED hay SETTLED.
    Chạy lại nhiều lần không đổi gì: chỉ đụng dòng còn UNKNOWN chưa có nguồn.
    """
    rows = conn.execute(
        "SELECT conversion_id, raw_json, net_commission_vnd, gross_commission_vnd FROM shopee_conversions "
        "WHERE validation_source IS NULL"
    ).fetchall()
    for row in rows:
        commission = row["net_commission_vnd"] if row["net_commission_vnd"] is not None else row["gross_commission_vnd"]
        found = assess_raw(row["raw_json"], commission)
        conn.execute(
            """
            UPDATE shopee_conversions SET
                first_commission_vnd = COALESCE(first_commission_vnd, net_commission_vnd),
                validation_status = ?, validation_reason = ?, fraud_flag = ?, affiliate_item_status = ?,
                checkout_status = ?, validation_source = ?, validation_confidence = ?,
                review_status = CASE WHEN ? = 'NEEDS_REVIEW' THEN 'needs_review' ELSE review_status END
            WHERE conversion_id = ?
            """,
            (
                found.status, found.reason, found.fraud_flag, found.item_statuses, found.checkout_status,
                SOURCE_REPORT, CONFIDENCE_INFERRED, found.status, row["conversion_id"],
            ),
        )


def _add_column(conn: sqlite3.Connection, table: str, column: str, ddl: str) -> None:
    columns = {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}
    if column not in columns:
        conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {ddl}")


@dataclass(frozen=True)
class LinkRow:
    id: int
    telegram_update_id: int | None
    telegram_user_id: int
    sub_id: str | None
    affiliate_url: str | None
    item_id: int | None
    product_name: str | None
    price_vnd: int | None
    estimated_commission: int | None
    estimated_cashback: int | None
    cashback_rate_percent: int | None
    link_status: str
    reject_reason: str | None
    estimate_policy: str | None = None
    platform: str = "shopee"
    shop_id: int | None = None


def insert_snapshot(conn: sqlite3.Connection, link_id: int, snapshot: dict) -> None:
    row = {"link_id": link_id, **snapshot}
    names = ", ".join(row)
    conn.execute(
        f"INSERT INTO link_policy_snapshots ({names}) VALUES ({', '.join('?' for _ in row)})",
        list(row.values()),
    )


# Bảng huỷ lịch chính sách (PLAN-076). Admin cũng chạy file này khi mở kết nối, như 004–006.
FINANCIAL_LOCK_TRIGGERS = (
    "financial_lock_entry_insert", "financial_lock_entry_update", "financial_lock_payout_insert",
    "financial_lock_payout_paid", "financial_lock_payout_progress",
)
# PLAN-155: trigger xét theo đơn gốc của dòng «:ref». Bản cũ (so đúng conversion_id) xoá để tạo lại.
REF_AWARE_TRIGGERS = (
    "financial_lock_v2_entry_insert", "financial_lock_v2_entry_update", "financial_lock_platform_entry_insert",
    "financial_lock_platform_entry_update", "ledger_cashback_cap_insert", "ledger_cashback_cap_update",
)
CANCEL_SCHEMA_PATH = Path(__file__).resolve().parent / "migrations" / "008_policy_cancellations.sql"


# Cột thêm cho hàng đợi gửi (PLAN-079). status: pending, sending, sent, retry, failed, suppressed, unknown.
# PLAN-081: nguồn của last_seen_at khi ghi từ lượt đồng bộ (report/list, khung 30 ngày theo giờ mua) và khi tra
# khung hẹp quanh giờ mua của một đơn đã ra khung (Phương án A).
SEEN_SOURCE = "report_list_30d"
# Nguồn đánh giá theo nền tảng (validation_source, shopee_conversion_changes.source).
PLATFORM_SOURCES = {"tiktok": "riohub_orders"}
# Link ShopeeFood (PLAN-102): có sub_id riêng để làm căn cứ, nhưng chưa hoàn tiền.
FOOD_PLATFORM = "shopeefood"
# Nền tảng chưa có nguồn đối soát tiền thật: khoản của đơn đó không được vào ví (tầng DB, sau khi có cột). Shopee và
# TikTok Shop (PLAN-225) có kỳ thanh toán; trigger v2 vẫn đòi đơn nằm trong kỳ khớp.
# Sổ ví (rà soát 2026-10-26): phần khách không vượt hoa hồng (trừ dòng đã huỷ: giữ số đã chốt để thấy khoản bị trừ);
# khoản đã vào ví thì số tiền không đổi được nữa
# (huỷ / thu hồi đi bằng trạng thái và dòng «:clawback:» riêng).
# Dòng thưởng giới thiệu «<đơn>:ref» (PLAN-155) ghi hoa hồng 0 (không đếm hai lần) nên trần là hoa hồng của đơn gốc.
LEDGER_GUARD_SQL = """
CREATE TRIGGER IF NOT EXISTS ledger_cashback_cap_insert BEFORE INSERT ON cashback_entries
WHEN NEW.cashback_vnd > 0 AND NEW.status != 'cancelled' AND NEW.cashback_vnd > (CASE
    WHEN instr(NEW.conversion_id, ':ref') > 0
    THEN COALESCE((SELECT commission_vnd FROM cashback_entries WHERE conversion_id = substr(NEW.conversion_id, 1, instr(NEW.conversion_id || ':ref', ':ref') - 1)), 0)
    ELSE NEW.commission_vnd END)
BEGIN SELECT RAISE(ABORT, 'ledger_guard: cashback above commission'); END;
CREATE TRIGGER IF NOT EXISTS ledger_cashback_cap_update BEFORE UPDATE OF cashback_vnd, commission_vnd ON cashback_entries
WHEN NEW.cashback_vnd > 0 AND NEW.status != 'cancelled' AND NEW.cashback_vnd > (CASE
    WHEN instr(NEW.conversion_id, ':ref') > 0
    THEN COALESCE((SELECT commission_vnd FROM cashback_entries WHERE conversion_id = substr(NEW.conversion_id, 1, instr(NEW.conversion_id || ':ref', ':ref') - 1)), 0)
    ELSE NEW.commission_vnd END)
BEGIN SELECT RAISE(ABORT, 'ledger_guard: cashback above commission'); END;
CREATE TRIGGER IF NOT EXISTS ledger_available_frozen BEFORE UPDATE OF cashback_vnd ON cashback_entries
WHEN OLD.status = 'available' AND NEW.cashback_vnd != OLD.cashback_vnd
BEGIN SELECT RAISE(ABORT, 'ledger_guard: available amount is frozen'); END;
"""
PLATFORM_LOCK_SQL = """
CREATE TRIGGER IF NOT EXISTS financial_lock_platform_entry_insert BEFORE INSERT ON cashback_entries
WHEN NEW.status = 'available' AND EXISTS (
    SELECT 1 FROM shopee_conversions WHERE conversion_id = substr(NEW.conversion_id, 1, instr(NEW.conversion_id || ':ref', ':ref') - 1) AND platform NOT IN ('shopee', 'tiktok'))
BEGIN SELECT RAISE(ABORT, 'financial_lock: no settlement source for this platform'); END;
CREATE TRIGGER IF NOT EXISTS financial_lock_platform_entry_update BEFORE UPDATE OF status ON cashback_entries
WHEN NEW.status = 'available' AND OLD.status != 'available' AND EXISTS (
    SELECT 1 FROM shopee_conversions WHERE conversion_id = substr(NEW.conversion_id, 1, instr(NEW.conversion_id || ':ref', ':ref') - 1) AND platform NOT IN ('shopee', 'tiktok'))
BEGIN SELECT RAISE(ABORT, 'financial_lock: no settlement source for this platform'); END;
"""
NARROW_SOURCE = "report_list_narrow"
SYNC_RUN_COLUMNS = (
    ("lease_owner", "TEXT"),
    ("error_category", "TEXT"),
    ("pages_fetched", "INTEGER NOT NULL DEFAULT 0"),
    ("pages_failed", "INTEGER NOT NULL DEFAULT 0"),
    ("conversions_new", "INTEGER NOT NULL DEFAULT 0"),
    ("conversions_changed", "INTEGER NOT NULL DEFAULT 0"),
    ("conversions_unchanged", "INTEGER NOT NULL DEFAULT 0"),
    ("invalid_records", "INTEGER NOT NULL DEFAULT 0"),
    ("notifications_queued", "INTEGER NOT NULL DEFAULT 0"),
    ("notifications_suppressed", "INTEGER NOT NULL DEFAULT 0"),
    ("window_start", "TEXT"),
    ("window_end", "TEXT"),
)
NOTIFICATION_COLUMNS = (
    ("audience", "TEXT NOT NULL DEFAULT 'admin'"),
    ("category", "TEXT"),
    ("next_retry_at", "TEXT"),
    ("telegram_message_id", "INTEGER"),
    ("reply_markup_json", "TEXT"),
    ("source_ref", "TEXT"),
)
# Tin gửi khách đã có trước PLAN-079 (đi chung bảng): đối tượng và loại để áp tuỳ chọn của khách.
CUSTOMER_EVENT_TYPES = {"WALLET_ENTRY": "wallet", "PAYOUT_DECIDED": "wallet", "SUPPORT_CUSTOMER": "support"}


def enqueue_event(
    conn: sqlite3.Connection,
    *,
    event_key: str,
    event_type: str,
    chat_id: int,
    message_html: str,
    audience: str = "admin",
    category: str | None = None,
    reply_markup_json: str | None = None,
    source_ref: str | None = None,
    suppressed_reason: str | None = None,
    now: str | None = None,
) -> bool:
    """Ghi một tin vào hàng đợi trong transaction của người gọi. Trùng event_key thì bỏ qua (False).

    suppressed_reason: ghi để theo dõi nhưng không bao giờ gửi (cờ tắt, khách tắt, đơn lịch sử…).
    """
    cursor = conn.execute(
        """
        INSERT OR IGNORE INTO admin_notifications
            (event_key, event_type, chat_id, message_html, status, attempt_count, last_error, created_at,
             audience, category, reply_markup_json, source_ref)
        VALUES (?, ?, ?, ?, ?, 0, ?, ?, ?, ?, ?, ?)
        """,
        (
            event_key, event_type, chat_id, message_html,
            "suppressed" if suppressed_reason else "pending", suppressed_reason, now or _utc_now(),
            audience, category, reply_markup_json, source_ref,
        ),
    )
    return cursor.rowcount == 1


def _backfill_bank_history(conn: sqlite3.Connection) -> None:
    """Tài khoản khai trước PLAN-078 chưa có lịch sử: ghi một dòng 'add' (4 số cuối + sha), một lần."""
    rows = conn.execute(
        """
        SELECT b.* FROM bank_accounts b
        WHERE NOT EXISTS (SELECT 1 FROM bank_account_history h WHERE h.telegram_user_id = b.telegram_user_id)
        """
    ).fetchall()
    for row in rows:
        sha = hashlib.sha256(f"{row['bank_code']}:{row['account_no']}".encode()).hexdigest()
        conn.execute(
            """
            INSERT INTO bank_account_history (telegram_user_id, bank_code, account_last4, account_sha, account_name,
                action, created_at)
            VALUES (?, ?, ?, ?, ?, 'add', ?)
            """,
            (row["telegram_user_id"], row["bank_code"], str(row["account_no"])[-4:], sha, row["account_name"], row["updated_at"]),
        )


class TrackingRepository:
    def __init__(self, path: str):
        self.path = path
        # PLAN-079: hàm gọi trong transaction ghi đơn (sau khi ghi lịch sử thay đổi), để sinh sự kiện thông báo
        # cùng transaction. Lỗi trong hook không làm hỏng việc ghi đơn (SAVEPOINT).
        self.conversion_hooks: list = []

    def column_names(self, table: str) -> set[str]:
        with self.connect() as conn:
            return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}

    def connect(self) -> sqlite3.Connection:
        Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        # PLAN-080: đồng bộ chạy ở luồng nền; chờ khoá ghi lâu hơn mặc định 5 giây thay vì báo lỗi ngay.
        conn = sqlite3.connect(self.path, timeout=15)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.execute("PRAGMA synchronous = NORMAL")
            conn.execute("PRAGMA busy_timeout = 15000")
        except Exception as exc:
            logger.debug("[DB] Failed to set WAL/busy_timeout pragma: %s", exc)
        return conn

    def migrate(self) -> None:
        # Hai bot khởi động cùng lúc cùng chạy migrate: khoá file để ALTER TABLE không chạy chồng (rà soát 2026-10-26).
        lock_path = Path(f"{self.path}.migrate.lock")
        lock_path.parent.mkdir(parents=True, exist_ok=True)
        if fcntl is not None:
            with open(lock_path, "a") as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                try:
                    self._migrate()
                finally:
                    fcntl.flock(lock, fcntl.LOCK_UN)
        else:
            self._migrate()

    def _migrate(self) -> None:
        with self.connect() as conn:
            # Khoá tài chính bản cũ (đòi bảng nháp migration 007): xoá để SCHEMA tạo lại theo kỳ đối soát MATCHED.
            for name in FINANCIAL_LOCK_TRIGGERS:
                row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'trigger' AND name = ?", (name,)).fetchone()
                if row is not None and "shopee_settlements" in (row[0] or ""):
                    conn.execute(f"DROP TRIGGER {name}")
            for name in REF_AWARE_TRIGGERS:
                row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'trigger' AND name = ?", (name,)).fetchone()
                if row is not None and "':ref'" not in (row[0] or ""):
                    conn.execute(f"DROP TRIGGER {name}")
            for name in ("financial_lock_platform_entry_insert", "financial_lock_platform_entry_update"):
                row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'trigger' AND name = ?", (name,)).fetchone()
                if row is not None and "'tiktok'" not in (row[0] or ""):  # PLAN-225: bản cũ khoá cả TikTok
                    conn.execute(f"DROP TRIGGER {name}")
            conn.executescript(SCHEMA)
            conn.executescript(CANCEL_SCHEMA_PATH.read_text(encoding="utf-8"))
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS product_review_cache (
                    shop_id TEXT NOT NULL,
                    item_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    fetched_at TEXT NOT NULL,
                    report_json TEXT NOT NULL,
                    sample_count INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY (shop_id, item_id)
                )
                """
            )
            columns = {row[1] for row in conn.execute("PRAGMA table_info(link_requests)")}
            if "delivery_status" not in columns:
                conn.execute("ALTER TABLE link_requests ADD COLUMN delivery_status TEXT")
            _add_column(conn, "link_requests", "delivery_attempts", "INTEGER NOT NULL DEFAULT 0")
            _add_column(conn, "link_requests", "next_retry_at", "TEXT")
            _add_column(conn, "link_requests", "last_delivery_error", "TEXT")
            # PLAN-085 A5: link Shopee hay TikTok Shop. Dòng cũ đều là Shopee.
            _add_column(conn, "link_requests", "platform", "TEXT NOT NULL DEFAULT 'shopee'")
            # Nhắc mùa sale (engagement.py): khách tắt được ở /thongbao.
            _add_column(conn, "customer_notification_prefs", "reminders", "INTEGER NOT NULL DEFAULT 1")
            _add_column(conn, "telegram_users", "rate_window_start", "TEXT")
            _add_column(conn, "telegram_users", "rate_count", "INTEGER NOT NULL DEFAULT 0")
            _add_column(conn, "telegram_users", "cooldown_until", "TEXT")
            _add_column(conn, "outbound_messages", "edit_message_id", "INTEGER")
            _add_column(conn, "outbound_messages", "reply_markup_json", "TEXT")
            for column, ddl in PRODUCT_INSIGHT_COLUMNS:
                _add_column(conn, "link_requests", column, ddl)
            for column, ddl in SHOPEE_CONVERSION_COLUMNS:
                _add_column(conn, "shopee_conversions", column, ddl)
            for column, ddl in VALIDATION_COLUMNS:
                _add_column(conn, "shopee_conversions", column, ddl)
            _backfill_validation(conn)
            # Phần admin chịu trên từng đơn: phí và dự phòng thuế (admin còn = HH − hoàn − phí − thuế).
            _add_column(conn, "cashback_entries", "fee_vnd", "INTEGER NOT NULL DEFAULT 0")
            _add_column(conn, "cashback_entries", "tax_vnd", "INTEGER NOT NULL DEFAULT 0")
            # PLAN-078: số phiên bản (chống callback cũ), khoá chống gửi lặp, dấu tài khoản đã chụp.
            _add_column(conn, "cashback_payouts", "version", "INTEGER NOT NULL DEFAULT 1")
            _add_column(conn, "cashback_payouts", "idempotency_key", "TEXT")
            _add_column(conn, "cashback_payouts", "account_sha", "TEXT")
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_payout_idempotency ON cashback_payouts(idempotency_key) "
                "WHERE idempotency_key IS NOT NULL"
            )
            _backfill_bank_history(conn)
            # PLAN-079: admin_notifications là hàng đợi gửi chung cho admin và khách (ADR-056).
            for column, ddl in NOTIFICATION_COLUMNS:
                _add_column(conn, "admin_notifications", column, ddl)
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_admin_notifications_due ON admin_notifications(status, next_retry_at)"
            )
            _add_column(conn, "telegram_users", "notify_blocked_at", "TEXT")
            # PLAN-080: số liệu từng lượt đồng bộ.
            for column, ddl in SYNC_RUN_COLUMNS:
                _add_column(conn, "shopee_sync_runs", column, ddl)
            # PLAN-081: lần cuối đơn có trong response của một lượt đồng bộ. Dòng cũ lấy từ updated_at (trước PLAN-081
            # updated_at chỉ được ghi khi lượt đồng bộ thấy đơn), có đánh dấu nguồn để không lẫn với giá trị thật.
            _add_column(conn, "shopee_conversions", "last_seen_at", "TEXT")
            _add_column(conn, "shopee_conversions", "last_seen_run_id", "INTEGER")
            _add_column(conn, "shopee_conversions", "last_seen_source", "TEXT")
            # Phương án A: lần tra khung hẹp gần nhất của đơn đang theo dõi.
            _add_column(conn, "conversion_reconciliation", "last_attempt_at", "TEXT")
            _add_column(conn, "conversion_reconciliation", "last_attempt_result", "TEXT")
            conn.execute(
                "UPDATE shopee_conversions SET last_seen_at = updated_at, last_seen_source = 'backfill_updated_at' "
                "WHERE last_seen_at IS NULL AND last_seen_source IS NULL AND updated_at IS NOT NULL"
            )
            # Rà soát 2026-10-26 (đợt 2): đơn Shopee hay TikTok Shop. Đơn TikTok (mã «tt:») có từ PLAN-095.
            _add_column(conn, "shopee_conversions", "platform", "TEXT NOT NULL DEFAULT 'shopee'")
            conn.execute("UPDATE shopee_conversions SET platform = 'tiktok' WHERE conversion_id LIKE 'tt:%' AND platform != 'tiktok'")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_conversions_platform_user ON shopee_conversions(platform, telegram_user_id)")
            conn.executescript(PLATFORM_LOCK_SQL)
            conn.executescript(LEDGER_GUARD_SQL)
            # Mỗi khách tối đa một yêu cầu còn giữ tiền: chặn rút trùng ở tầng DB.
            conn.execute(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_payout_one_open ON cashback_payouts(telegram_user_id) "
                "WHERE status IN ('requested', 'under_review', 'approved_for_payment', 'processing', "
                "'sent_unconfirmed', 'needs_review')"
            )

    def upsert_user(self, telegram_user_id: int, username: str | None) -> bool:
        now = _utc_now()
        with self.connect() as conn:
            existed = conn.execute(
                "SELECT 1 FROM telegram_users WHERE telegram_user_id = ?",
                (telegram_user_id,),
            ).fetchone() is not None
            conn.execute(
                """
                INSERT INTO telegram_users (telegram_user_id, username, created_at, last_seen_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(telegram_user_id) DO UPDATE SET
                    -- Kênh web / Zalo gọi với username rỗng: giữ @username Telegram đã biết (PLAN-261).
                    username = COALESCE(excluded.username, username),
                    last_seen_at = excluded.last_seen_at
                """,
                (telegram_user_id, username, now, now),
            )
            # Khách nhắn lại bot: không còn bị coi là đã chặn bot (PLAN-079).
            if "notify_blocked_at" in {row[1] for row in conn.execute("PRAGMA table_info(telegram_users)")}:
                conn.execute(
                    "UPDATE telegram_users SET notify_blocked_at = NULL WHERE telegram_user_id = ? AND notify_blocked_at IS NOT NULL",
                    (telegram_user_id,),
                )
        return not existed

    def get_user(self, telegram_user_id: int) -> sqlite3.Row | None:
        with self.connect() as conn:
            return conn.execute(
                "SELECT telegram_user_id, username, created_at, last_seen_at FROM telegram_users WHERE telegram_user_id = ?",
                (telegram_user_id,),
            ).fetchone()

    def count_users(self) -> int:
        with self.connect() as conn:
            return int(conn.execute("SELECT COUNT(*) FROM telegram_users").fetchone()[0])

    def get_by_update_id(self, update_id: int) -> LinkRow | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM link_requests WHERE telegram_update_id = ?",
                (update_id,),
            ).fetchone()
        return _row(row) if row else None

    def sub_id_exists(self, sub_id: str) -> bool:
        with self.connect() as conn:
            found = conn.execute(
                "SELECT 1 FROM link_requests WHERE sub_id = ?",
                (sub_id,),
            ).fetchone()
        return found is not None

    def insert_created(self, fields: dict, snapshot: dict | None = None, terms: dict | None = None) -> int:
        """snapshot: dòng link_policy_snapshots; terms: dòng link_terms_context (cả hai chưa có link_id).
        Ghi cùng transaction với link."""
        fields = dict(fields)
        fields["delivery_status"] = "pending"
        return self._insert(fields, snapshot, terms)

    def insert_rejected(self, fields: dict) -> int:
        fields = dict(fields)
        fields["link_status"] = "rejected"
        fields.setdefault("sub_id", None)
        fields.setdefault("affiliate_url", None)
        return self._insert(fields)

    def _insert(self, fields: dict, snapshot: dict | None = None, terms: dict | None = None) -> int:
        columns = [
            "telegram_update_id",
            "telegram_user_id",
            "sub_id",
            "original_url",
            "affiliate_url",
            "item_id",
            "shop_id",
            "product_name",
            "price_vnd",
            "estimated_commission",
            "estimated_cashback",
            "cashback_rate_percent",
            "api_status",
            "data_source",
            "product_last_update",
            "link_status",
            "reject_reason",
            "delivery_status",
            "created_at",
        ]
        existing = self.column_names("link_requests")
        if fields.get("estimate_policy") and "estimate_policy" in existing:
            columns.append("estimate_policy")
        columns += [name for name, _ddl in PRODUCT_INSIGHT_COLUMNS if name in existing and name in fields]
        if fields.get("platform") and "platform" in existing:
            columns.append("platform")
        payload = {key: fields.get(key) for key in columns}
        payload["created_at"] = payload["created_at"] or _utc_now()
        placeholders = ", ".join("?" for _ in columns)
        with self.connect() as conn:
            cursor = conn.execute(
                f"INSERT INTO link_requests ({', '.join(columns)}) VALUES ({placeholders})",
                [payload[key] for key in columns],
            )
            link_id = int(cursor.lastrowid)
            if snapshot is not None:
                insert_snapshot(conn, link_id, snapshot)
            if terms is not None:
                row = {"link_id": link_id, **terms}
                conn.execute(
                    f"INSERT INTO link_terms_context ({', '.join(row)}) VALUES ({', '.join('?' for _ in row)})",
                    list(row.values()),
                )
            return link_id

    def get_offset(self) -> int:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT value FROM bot_state WHERE key = 'update_offset'"
            ).fetchone()
        return int(row["value"]) if row else 0

    def mark_delivered(self, update_id: int) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE link_requests
                SET delivery_status = 'sent',
                    next_retry_at = NULL,
                    last_delivery_error = NULL
                WHERE telegram_update_id = ?
                """,
                (update_id,),
            )

    def mark_link_delivery(
        self,
        update_id: int,
        status: str,
        attempts: int,
        next_retry_at: str | None,
        error_kind: str | None,
    ) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE link_requests
                SET delivery_status = ?,
                    delivery_attempts = ?,
                    next_retry_at = ?,
                    last_delivery_error = ?
                WHERE telegram_update_id = ?
                """,
                (status, attempts, next_retry_at, error_kind, update_id),
            )

    def consume_link_attempt(
        self,
        telegram_user_id: int,
        now: datetime,
        limit: int,
        window_sec: int,
        cooldown_sec: int,
    ) -> bool:
        """True nếu còn lượt. False thì không tạo link. limit <= 0 là tắt giới hạn."""
        if limit <= 0:
            return True
        moment = now if now.tzinfo else now.replace(tzinfo=timezone.utc)
        moment = moment.astimezone(timezone.utc)
        now_text = _stamp(moment)
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT rate_window_start, rate_count, cooldown_until
                FROM telegram_users WHERE telegram_user_id = ?
                """,
                (telegram_user_id,),
            ).fetchone()
            if row is None:
                return True
            cooldown_until = row["cooldown_until"]
            if cooldown_until and cooldown_until > now_text:
                return False
            window_start = row["rate_window_start"]
            count = int(row["rate_count"] or 0)
            expired = True
            if window_start:
                started = datetime.strptime(window_start, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
                expired = (moment - started).total_seconds() >= window_sec
            if expired or (cooldown_until and cooldown_until <= now_text):
                conn.execute(
                    """
                    UPDATE telegram_users
                    SET rate_window_start = ?, rate_count = 1, cooldown_until = NULL
                    WHERE telegram_user_id = ?
                    """,
                    (now_text, telegram_user_id),
                )
                return True
            if count >= limit:
                until = _stamp(moment + timedelta(seconds=cooldown_sec))
                conn.execute(
                    """
                    UPDATE telegram_users
                    SET cooldown_until = ?
                    WHERE telegram_user_id = ?
                    """,
                    (until, telegram_user_id),
                )
                return False
            conn.execute(
                """
                UPDATE telegram_users
                SET rate_count = ?
                WHERE telegram_user_id = ?
                """,
                (count + 1, telegram_user_id),
            )
            return True

    def enqueue_outbound(
        self,
        update_id: int,
        telegram_user_id: int,
        body_html: str,
        button_url: str | None,
        edit_message_id: int | None = None,
        reply_markup_json: str | None = None,
    ) -> sqlite3.Row:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO outbound_messages (
                    telegram_update_id, telegram_user_id, body_html, button_url, edit_message_id,
                    reply_markup_json, status, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'pending', ?)
                ON CONFLICT(telegram_update_id) DO NOTHING
                """,
                (update_id, telegram_user_id, body_html, button_url, edit_message_id, reply_markup_json, _utc_now()),
            )
            return conn.execute(
                "SELECT * FROM outbound_messages WHERE telegram_update_id = ?",
                (update_id,),
            ).fetchone()

    def get_outbound(self, update_id: int) -> sqlite3.Row | None:
        with self.connect() as conn:
            return conn.execute(
                "SELECT * FROM outbound_messages WHERE telegram_update_id = ?",
                (update_id,),
            ).fetchone()

    def list_due_outbound(self, now: datetime, limit: int) -> list[sqlite3.Row]:
        now_text = _stamp(now)
        with self.connect() as conn:
            return conn.execute(
                """
                SELECT * FROM outbound_messages
                WHERE status IN ('pending', 'retry', 'ambiguous', 'sending')
                  AND (next_retry_at IS NULL OR next_retry_at <= ?)
                ORDER BY id ASC
                LIMIT ?
                """,
                (now_text, limit),
            ).fetchall()

    def mark_outbound_sending(self, outbound_id: int) -> int:
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE outbound_messages
                SET status = 'sending',
                    attempt_count = attempt_count + 1,
                    next_retry_at = NULL
                WHERE id = ?
                """,
                (outbound_id,),
            )
            row = conn.execute(
                "SELECT attempt_count FROM outbound_messages WHERE id = ?",
                (outbound_id,),
            ).fetchone()
        return int(row["attempt_count"])

    def mark_outbound_sent(self, outbound_id: int) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE outbound_messages
                SET status = 'sent', sent_at = ?, last_error = NULL, next_retry_at = NULL,
                    body_html = CASE WHEN instr(body_html, ?) > 0 THEN ? ELSE body_html END
                WHERE id = ?
                """,
                (_utc_now(), SCRUB_AFTER_SEND_MARK, SCRUBBED_BODY, outbound_id),
            )

    def schedule_outbound(
        self,
        outbound_id: int,
        status: str,
        next_retry_at: str | None,
        error_kind: str,
        attempts: int,
    ) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE outbound_messages
                SET status = ?, next_retry_at = ?, last_error = ?, attempt_count = ?
                WHERE id = ?
                """,
                (status, next_retry_at, error_kind[:40], attempts, outbound_id),
            )

    def enqueue_admin_event(
        self,
        event_key: str,
        event_type: str,
        chat_id: int,
        message_html: str,
        reply_markup_json: str | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> bool:
        """Tin vào hàng đợi chung. Loại tin gửi khách có sẵn (ví, chi trả, hỗ trợ) được gắn audience=customer.

        ``conn``: ghi trong giao dịch đang mở của người gọi (PLAN-261), không mở kết nối riêng."""
        category = CUSTOMER_EVENT_TYPES.get(event_type)
        if conn is not None:
            return enqueue_event(
                conn, event_key=event_key, event_type=event_type, chat_id=chat_id, message_html=message_html,
                audience="customer" if category else "admin", category=category,
                reply_markup_json=reply_markup_json,
            )
        with self.connect() as own:
            return enqueue_event(
                own, event_key=event_key, event_type=event_type, chat_id=chat_id, message_html=message_html,
                audience="customer" if category else "admin", category=category,
                reply_markup_json=reply_markup_json,
            )

    def list_pending_admin_events(self, limit: int = 10, max_attempts: int = 5, now: str | None = None,
                                  audiences: tuple[str, ...] = ("admin", "customer"),
                                  channel: str = "telegram") -> list[sqlite3.Row]:
        """Tin tới lượt gửi: pending, hoặc retry đã tới giờ. Không lấy sending / unknown / failed / suppressed.

        PLAN-082: Telegram lấy tin admin và tin khách ID dương; Zalo chỉ lấy tin khách ID âm.
        """
        marks = ", ".join("?" for _ in audiences)
        scope = _channel_scope(channel)
        with self.connect() as conn:
            return conn.execute(
                f"""
                SELECT * FROM admin_notifications
                WHERE status IN ('pending', 'retry') AND attempt_count < ? AND audience IN ({marks})
                  AND {scope}
                  AND (next_retry_at IS NULL OR next_retry_at <= ?)
                ORDER BY id ASC
                LIMIT ?
                """,
                (max_attempts, *audiences, now or _utc_now(), limit),
            ).fetchall()

    def claim_admin_event(self, event_id: int) -> bool:
        """Đánh dấu đang gửi trước khi gọi Telegram. Restart giữa chừng thì dòng ở 'sending' → recover_sending."""
        with self.connect() as conn:
            cursor = conn.execute(
                """
                UPDATE admin_notifications SET status = 'sending', attempt_count = attempt_count + 1, last_attempt_at = ?
                WHERE id = ? AND status IN ('pending', 'retry')
                """,
                (_utc_now(), event_id),
            )
            return cursor.rowcount == 1

    def finish_admin_event(self, event_id: int, status: str, error: str | None = None,
                           next_retry_at: str | None = None, message_id: int | None = None) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE admin_notifications
                SET status = ?, last_error = ?, next_retry_at = ?, telegram_message_id = COALESCE(?, telegram_message_id),
                    sent_at = CASE WHEN ? = 'sent' THEN ? ELSE sent_at END
                WHERE id = ?
                """,
                (status, None if error is None else error[:120], next_retry_at, message_id, status, _utc_now(), event_id),
            )

    def release_admin_event(self, event_id: int, error: str, next_retry_at: str) -> None:
        """Chưa kết nối được nên tin chưa đi: trả về 'retry' và hoàn lượt thử vừa tính lúc claim."""
        with self.connect() as conn:
            conn.execute(
                "UPDATE admin_notifications SET status = 'retry', attempt_count = MAX(0, attempt_count - 1), "
                "last_error = ?, next_retry_at = ? WHERE id = ? AND status = 'sending'",
                (error[:120], next_retry_at, event_id),
            )

    def suppress_admin_event(self, event_id: int, reason: str) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE admin_notifications SET status = 'suppressed', last_error = ? WHERE id = ? AND status IN ('pending', 'retry')",
                (reason[:120], event_id),
            )

    def notification_mark(self) -> int:
        """Mã dòng lớn nhất của hàng đợi: mốc để đếm tin một lượt đồng bộ sinh ra (PLAN-080)."""
        with self.connect() as conn:
            return int(conn.execute("SELECT COALESCE(MAX(id), 0) FROM admin_notifications").fetchone()[0])

    def order_events_after(self, mark: int) -> tuple[int, int]:
        """(chờ gửi, bỏ qua) của tin đơn hàng ghi sau mốc mark: đúng phần của lượt đồng bộ, không lẫn lượt trước."""
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT COALESCE(SUM(status IN ('pending', 'retry', 'sending', 'sent')), 0),
                       COALESCE(SUM(status = 'suppressed'), 0)
                FROM admin_notifications
                WHERE audience = 'customer' AND id > ? AND source_ref LIKE 'conversion:%'
                """,
                (mark,),
            ).fetchone()
        return int(row[0]), int(row[1])

    def recover_sending(self, channel: str = "telegram") -> int:
        """Lúc khởi động: tin kẹt ở 'sending' (bot dừng giữa lúc gửi) thành 'unknown'. Mỗi bot chỉ gỡ tin của kênh
        mình, để bot này khởi động không đụng tin bot kia đang gửi.

        Không tự gửi lại: Telegram có thể đã nhận tin. Admin xem và chủ động gửi lại ở 🔔 Thông báo khách.
        """
        with self.connect() as conn:
            return conn.execute(
                "UPDATE admin_notifications SET status = 'unknown', last_error = 'interrupted_while_sending' "
                f"WHERE status = 'sending' AND {_channel_scope(channel)}"
            ).rowcount

    def mark_admin_event_sent(self, event_id: int) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE admin_notifications
                SET status = 'sent',
                    attempt_count = attempt_count + 1,
                    last_attempt_at = ?,
                    sent_at = ?,
                    last_error = NULL
                WHERE id = ?
                """,
                (_utc_now(), _utc_now(), event_id),
            )

    def mark_admin_event_failed(self, event_id: int, error_code: str) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE admin_notifications
                SET status = 'pending',
                    attempt_count = attempt_count + 1,
                    last_attempt_at = ?,
                    last_error = ?
                WHERE id = ?
                """,
                (_utc_now(), error_code[:80], event_id),
            )

    def record_update_failure(
        self,
        update_id: int,
        update_type: str,
        telegram_user_id: int | None,
        category: str,
        error_code: str,
        error_detail: str,
    ) -> int:
        """Ghi một lần xử lý lỗi, trả số lần đã lỗi. Lỗi ghi DB thì ném ra: caller không được tiến offset."""
        now = _utc_now()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO failed_updates (
                    telegram_update_id, update_type, telegram_user_id, category, error_code, error_detail,
                    attempt_count, status, first_seen_at, last_seen_at
                ) VALUES (?, ?, ?, ?, ?, ?, 1, 'retrying', ?, ?)
                ON CONFLICT(telegram_update_id) DO UPDATE SET
                    category = excluded.category,
                    error_code = excluded.error_code,
                    error_detail = excluded.error_detail,
                    attempt_count = failed_updates.attempt_count + 1,
                    status = CASE WHEN failed_updates.status = 'quarantined' THEN 'quarantined' ELSE 'retrying' END,
                    last_seen_at = excluded.last_seen_at
                """,
                (update_id, update_type, telegram_user_id, category, error_code, error_detail, now, now),
            )
            row = conn.execute(
                "SELECT attempt_count FROM failed_updates WHERE telegram_update_id = ?", (update_id,)
            ).fetchone()
        return int(row["attempt_count"])

    def quarantine_update(self, update_id: int) -> None:
        with self.connect() as conn:
            cursor = conn.execute(
                "UPDATE failed_updates SET status = 'quarantined', last_seen_at = ? WHERE telegram_update_id = ?",
                (_utc_now(), update_id),
            )
            if cursor.rowcount != 1:
                raise sqlite3.OperationalError("failed_updates row missing")

    def resolve_update_failure(self, update_id: int) -> None:
        """Update từng lỗi tạm rồi xử lý được: đánh dấu resolved, giữ lịch sử."""
        with self.connect() as conn:
            conn.execute(
                "UPDATE failed_updates SET status = 'resolved', last_seen_at = ? "
                "WHERE telegram_update_id = ? AND status = 'retrying'",
                (_utc_now(), update_id),
            )

    def update_failure(self, update_id: int) -> sqlite3.Row | None:
        with self.connect() as conn:
            return conn.execute("SELECT * FROM failed_updates WHERE telegram_update_id = ?", (update_id,)).fetchone()

    def count_quarantined_updates(self) -> int:
        try:
            with self.connect() as conn:
                row = conn.execute("SELECT COUNT(*) FROM failed_updates WHERE status = 'quarantined'").fetchone()
        except sqlite3.OperationalError:
            return 0
        return int(row[0])

    def get_state(self, key: str) -> str | None:
        with self.connect() as conn:
            row = conn.execute("SELECT value FROM bot_state WHERE key = ?", (key,)).fetchone()
        return None if row is None else str(row["value"])

    def set_state(self, key: str, value: str) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO bot_state (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (key, value),
            )

    def delete_state(self, key: str) -> None:
        with self.connect() as conn:
            conn.execute("DELETE FROM bot_state WHERE key = ?", (key,))

    def set_offset(self, offset: int) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO bot_state (key, value) VALUES ('update_offset', ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (str(offset),),
            )

    def get_shopee_cookie_status(self) -> dict:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM shopee_cookies WHERE id = 1").fetchone()
            if row is None:
                return {
                    "status": "disconnected",
                    "account_name": None,
                    "last_sync_at": None,
                    "last_error": None,
                    "updated_at": None,
                }
            return dict(row)

    def update_shopee_cookie_status(
        self,
        status: str,
        account_name: str | None = None,
        last_error: str | None = None,
        last_sync_at: str | None = None,
    ) -> None:
        now = _utc_now()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO shopee_cookies (id, status, account_name, last_sync_at, last_error, updated_at)
                VALUES (1, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    status = excluded.status,
                    account_name = COALESCE(excluded.account_name, shopee_cookies.account_name),
                    last_sync_at = COALESCE(excluded.last_sync_at, shopee_cookies.last_sync_at),
                    last_error = excluded.last_error,
                    updated_at = excluded.updated_at
                """,
                (status, account_name, last_sync_at, last_error, now),
            )

    def record_shopee_click(
        self,
        click_id: str,
        sub_id: str | None,
        click_time: str | None,
        raw_json: str | None = None,
    ) -> bool:
        now = _utc_now()
        with self.connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO shopee_clicks (click_id, sub_id, click_time, raw_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(click_id) DO NOTHING
                """,
                (click_id, sub_id, click_time, raw_json, now),
            )
            return cursor.rowcount > 0

    def record_shopee_conversion(
        self,
        conversion_id: str,
        sub_id: str | None,
        order_sn: str | None,
        order_status: str | None,
        conversion_status: str | None,
        purchase_time: str | None,
        gross_commission_vnd: int | None,
        net_commission_vnd: int | None,
        raw_json: str | None = None,
        details: dict | None = None,
    ) -> tuple[bool, bool, int | None, int | None]:
        """Lưu đơn hàng và đối soát sub_id. Trả về (is_new, is_matched, matched_link_id, telegram_user_id).

        Bản rút gọn của record_conversion_snapshot (giữ cho code và test cũ). Có raw_json thì đánh giá
        trạng thái hoa hồng từ đó.
        """
        assessment = assess_raw(raw_json, net_commission_vnd if net_commission_vnd is not None else gross_commission_vnd) if raw_json else None
        result = self.record_conversion_snapshot(
            conversion_id=conversion_id,
            sub_id=sub_id,
            order_sn=order_sn,
            order_status=order_status,
            conversion_status=conversion_status,
            purchase_time=purchase_time,
            gross_commission_vnd=gross_commission_vnd,
            net_commission_vnd=net_commission_vnd,
            raw_json=raw_json,
            details=details,
            assessment=assessment,
        )
        return result.is_new, result.is_matched, result.matched_link_id, result.telegram_user_id

    def record_conversion_snapshot(
        self,
        conversion_id: str,
        sub_id: str | None,
        order_sn: str | None,
        order_status: str | None,
        conversion_status: str | None,
        purchase_time: str | None,
        gross_commission_vnd: int | None,
        net_commission_vnd: int | None,
        raw_json: str | None = None,
        details: dict | None = None,
        assessment: Assessment | None = None,
        sync_run_id: int | None = None,
        seen_source: str = SEEN_SOURCE,
        platform: str = "shopee",
    ) -> ConversionResult:
        """Ghi một lần Shopee báo về đơn (PLAN-074), trong một transaction.

        - Người thụ hưởng giữ theo lần gắn đầu tiên; Sub ID lần sau trỏ link khác → ghi lịch sử, cần kiểm tra.
        - Giá trị thiếu (None) không ghi đè giá trị đã có; hoa hồng không bị đưa về 0 vì response thiếu field.
        - Chỉ ghi lịch sử khi giá trị thật sự đổi; đồng bộ lại y hệt không tạo dòng.
        - Không bao giờ gán APPROVED hay SETTLED ở đây.
        """
        extra = {name: (details or {}).get(name) for name, _ddl in SHOPEE_CONVERSION_COLUMNS}
        now = _utc_now()
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            prev = conn.execute("SELECT * FROM shopee_conversions WHERE conversion_id = ?", (conversion_id,)).fetchone()
            found_link, found_user = None, None
            if sub_id:
                # Link ShopeeFood (PLAN-102) chưa hoàn tiền: đơn trùng sub_id không gắn khách, không thành tiền hoàn.
                link = conn.execute(
                    "SELECT id, telegram_user_id FROM link_requests WHERE sub_id = ? AND platform != ? "
                    "ORDER BY id DESC LIMIT 1",
                    (sub_id, FOOD_PLATFORM),
                ).fetchone()
                if link is not None:
                    found_link, found_user = int(link["id"]), int(link["telegram_user_id"])

            def keep(column: str, new):
                return new if new is not None else (None if prev is None else prev[column])

            changes: list[ConversionChange] = []
            review = "none" if prev is None else (prev["review_status"] or "none")
            matched_link_id, telegram_user_id = found_link, found_user
            if prev is not None and prev["matched_link_id"] is not None:
                matched_link_id, telegram_user_id = prev["matched_link_id"], prev["telegram_user_id"]
                if found_link is not None and found_link != prev["matched_link_id"]:
                    changes.append(ConversionChange("attribution", str(prev["matched_link_id"]), str(found_link), True))

            net = keep("net_commission_vnd", net_commission_vnd)
            gross = keep("gross_commission_vnd", gross_commission_vnd)
            status = keep("order_status", order_status or None)
            if assessment is not None and assessment.complete:
                validation, reason = assessment.status, assessment.reason
                fraud_flag, item_statuses = assessment.fraud_flag, assessment.item_statuses
                checkout = assessment.checkout_status
                if prev is not None and is_regression(prev["validation_status"], validation):
                    validation, reason = NEEDS_REVIEW, "status_regression"
            elif prev is not None:
                validation, reason = prev["validation_status"], prev["validation_reason"]
                fraud_flag, item_statuses, checkout = prev["fraud_flag"], prev["affiliate_item_status"], prev["checkout_status"]
            else:
                validation = UNKNOWN if assessment is None else assessment.status
                reason = None if assessment is None else assessment.reason
                fraud_flag = None if assessment is None else assessment.fraud_flag
                item_statuses = None if assessment is None else assessment.item_statuses
                checkout = None if assessment is None else assessment.checkout_status

            if prev is not None:
                old_net = prev["net_commission_vnd"]
                if net_commission_vnd is not None and net_commission_vnd != old_net:
                    changes.append(
                        ConversionChange("net_commission_vnd", _text(old_net), _text(net), is_significant_drop(old_net, net))
                    )
                if order_status and order_status != prev["order_status"]:
                    changes.append(
                        ConversionChange("order_status", prev["order_status"], order_status, "CANCEL" in order_status.upper())
                    )
                if validation != prev["validation_status"]:
                    significant = validation in (FRAUD, REJECTED, NEEDS_REVIEW)
                    changes.append(ConversionChange("validation_status", prev["validation_status"], validation, significant))
                if fraud_flag is not None and fraud_flag != prev["fraud_flag"] and prev["fraud_flag"] is not None:
                    changes.append(ConversionChange("fraud_flag", _text(prev["fraud_flag"]), _text(fraud_flag), fraud_flag == 1))
            if any(change.significant for change in changes) or (validation == NEEDS_REVIEW and (prev is None or prev["validation_status"] != NEEDS_REVIEW)):
                review = "needs_review"

            values = {
                "sub_id": keep("sub_id", sub_id),
                "order_sn": keep("order_sn", order_sn),
                "order_status": status,
                "conversion_status": keep("conversion_status", conversion_status),
                "purchase_time": keep("purchase_time", purchase_time),
                "gross_commission_vnd": gross,
                "net_commission_vnd": net,
                "matched_link_id": matched_link_id,
                "telegram_user_id": telegram_user_id,
                "raw_json": keep("raw_json", raw_json),
                "updated_at": now,
                **{name: keep(name, value) for name, value in extra.items()},
                "first_commission_vnd": net if prev is None or prev["first_commission_vnd"] is None else prev["first_commission_vnd"],
                "validation_status": validation,
                "validation_reason": reason,
                "fraud_flag": fraud_flag,
                "affiliate_item_status": item_statuses,
                "checkout_status": checkout,
                "validation_source": PLATFORM_SOURCES.get(platform, SOURCE_REPORT),
                "platform": platform,
                "validation_confidence": CONFIDENCE_INFERRED,
                "evidence_ref": f"sync_run:{sync_run_id}" if sync_run_id else (None if prev is None else prev["evidence_ref"]),
                # PLAN-081: chỉ đường đồng bộ (có mã lượt) mới là «thấy trong nguồn».
                **({"last_seen_at": now, "last_seen_run_id": sync_run_id, "last_seen_source": seen_source}
                   if sync_run_id else {}),
                "review_status": review,
            }
            if prev is None:
                columns = ["conversion_id", "created_at", *values]
                conn.execute(
                    f"INSERT INTO shopee_conversions ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
                    (conversion_id, now, *values.values()),
                )
            else:
                conn.execute(
                    f"UPDATE shopee_conversions SET {', '.join(f'{name} = ?' for name in values)} WHERE conversion_id = ?",
                    (*values.values(), conversion_id),
                )
            recorded: list[tuple[ConversionChange, int]] = []
            for change in changes:
                cursor = conn.execute(
                    """
                    INSERT OR IGNORE INTO shopee_conversion_changes
                    (conversion_id, field, old_value, new_value, significant, source, sync_run_id, detected_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (conversion_id, change.field, change.old, change.new, int(change.significant),
                     PLATFORM_SOURCES.get(platform, SOURCE_REPORT), sync_run_id, now),
                )
                if cursor.rowcount == 1:
                    recorded.append((change, int(cursor.lastrowid)))
            for hook in self.conversion_hooks:
                conn.execute("SAVEPOINT conversion_hook")
                try:
                    hook(conn, conversion_id, prev, values, recorded, now)
                    conn.execute("RELEASE conversion_hook")
                except Exception:
                    conn.execute("ROLLBACK TO conversion_hook")
                    conn.execute("RELEASE conversion_hook")
                    logger.exception("[Cashback] sinh sự kiện thông báo đơn lỗi conversion=%s", conversion_id[-6:])
        return ConversionResult(
            is_new=prev is None,
            is_matched=matched_link_id is not None,
            matched_link_id=matched_link_id,
            telegram_user_id=telegram_user_id,
            changes=tuple(changes),
            validation_status=validation,
        )

    def conversion_changes(self, conversion_id: str | None = None, limit: int = 10) -> list[sqlite3.Row]:
        where, args = ("WHERE conversion_id = ?", (conversion_id,)) if conversion_id else ("", ())
        with self.connect() as conn:
            return conn.execute(
                f"SELECT * FROM shopee_conversion_changes {where} ORDER BY id DESC LIMIT ?", (*args, limit)
            ).fetchall()

    def mark_conversion_reviewed(self, conversion_id: str, admin_id: int, now: str | None = None) -> bool:
        """Admin đã xem cảnh báo. Không đổi hoa hồng, trạng thái duyệt hay quyền rút."""
        with self.connect() as conn:
            cursor = conn.execute(
                """
                UPDATE shopee_conversions SET review_status = 'reviewed', reviewed_by = ?, reviewed_at = ?
                WHERE conversion_id = ? AND review_status = 'needs_review'
                """,
                (admin_id, now or _utc_now(), conversion_id),
            )
            return cursor.rowcount == 1

    def record_shopee_sync_run(self, trigger_type: str = "manual") -> int:
        now = _utc_now()
        with self.connect() as conn:
            cursor = conn.execute(
                """
                INSERT INTO shopee_sync_runs (trigger_type, status, started_at)
                VALUES (?, 'running', ?)
                """,
                (trigger_type, now),
            )
            return int(cursor.lastrowid)

    def complete_shopee_sync_run(
        self,
        run_id: int,
        status: str,
        clicks: int,
        conversions: int,
        new_orders: int,
        error: str | None = None,
        category: str | None = None,
        stats: dict | None = None,
        conn: sqlite3.Connection | None = None,
    ) -> None:
        """Đóng một lượt. PLAN-080: thêm loại lỗi và số liệu (trang, đơn mới / đổi / không đổi, tin khách).

        conn: transaction của bên giữ khoá (sync_scheduler), để kiểm tra khoá và đóng lượt trong cùng transaction.
        """
        now = _utc_now()
        stats = stats or {}
        values = [stats.get(column) if column not in ("pages_fetched", "pages_failed") else int(stats.get(column) or 0)
                  for column, _ddl in SYNC_RUN_COLUMNS if column != "lease_owner" and column != "error_category"]
        names = [column for column, _ddl in SYNC_RUN_COLUMNS if column not in ("lease_owner", "error_category")]
        sets = ", ".join(f"{name} = COALESCE(?, {name})" for name in names)
        params = (status, clicks, conversions, new_orders, error, now, category, *values, run_id)
        sql = f"""
            UPDATE shopee_sync_runs
            SET status = ?, clicks_synced = ?, conversions_synced = ?,
                new_orders_count = ?, error_message = ?, completed_at = ?, error_category = ?, {sets}
            WHERE id = ?
        """
        if conn is not None:
            conn.execute(sql, params)
            return
        with self.connect() as own:
            own.execute(sql, params)

    def get_last_sync_run(self) -> dict | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM shopee_sync_runs ORDER BY id DESC LIMIT 1"
            ).fetchone()
            return None if row is None else dict(row)


def _row(row: sqlite3.Row) -> LinkRow:
    return LinkRow(
        id=row["id"],
        telegram_update_id=row["telegram_update_id"],
        telegram_user_id=row["telegram_user_id"],
        sub_id=row["sub_id"],
        affiliate_url=row["affiliate_url"],
        item_id=row["item_id"],
        product_name=row["product_name"],
        price_vnd=row["price_vnd"],
        estimated_commission=row["estimated_commission"],
        estimated_cashback=row["estimated_cashback"],
        cashback_rate_percent=row["cashback_rate_percent"],
        link_status=row["link_status"],
        reject_reason=row["reject_reason"],
        estimate_policy=row["estimate_policy"] if "estimate_policy" in row.keys() else None,
        platform=(row["platform"] if "platform" in row.keys() else None) or "shopee",
        shop_id=row["shop_id"] if "shop_id" in row.keys() else None,
    )
