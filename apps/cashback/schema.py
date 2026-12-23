"""Lược đồ SQLite của bot cashback (bảng, chỉ mục). Chạy lại được: mọi lệnh đều IF NOT EXISTS.

Tách khỏi ``db.py`` (PLAN-261 đợt 7). Cột thêm sau và backfill vẫn nằm ở ``db.py``.
"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS telegram_users (
    telegram_user_id INTEGER PRIMARY KEY,
    username TEXT,
    created_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS link_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_update_id INTEGER UNIQUE,
    telegram_user_id INTEGER NOT NULL,
    sub_id TEXT UNIQUE,
    original_url TEXT NOT NULL,
    affiliate_url TEXT,
    item_id INTEGER,
    shop_id INTEGER,
    product_name TEXT,
    price_vnd INTEGER,
    estimated_commission INTEGER,
    estimated_cashback INTEGER,
    cashback_rate_percent INTEGER,
    api_status TEXT,
    data_source TEXT,
    product_last_update TEXT,
    link_status TEXT NOT NULL,
    reject_reason TEXT,
    delivery_status TEXT,
    created_at TEXT NOT NULL,
    FOREIGN KEY (telegram_user_id) REFERENCES telegram_users(telegram_user_id)
);

CREATE TABLE IF NOT EXISTS bot_state (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS outbound_messages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_update_id INTEGER UNIQUE,
    telegram_user_id INTEGER NOT NULL,
    body_html TEXT NOT NULL,
    button_url TEXT,
    edit_message_id INTEGER,
    status TEXT NOT NULL DEFAULT 'pending',
    attempt_count INTEGER NOT NULL DEFAULT 0,
    next_retry_at TEXT,
    last_error TEXT,
    created_at TEXT NOT NULL,
    sent_at TEXT
);

CREATE TABLE IF NOT EXISTS admin_notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_key TEXT UNIQUE NOT NULL,
    event_type TEXT NOT NULL,
    chat_id INTEGER NOT NULL,
    message_html TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending',
    attempt_count INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    created_at TEXT NOT NULL,
    last_attempt_at TEXT,
    sent_at TEXT
);

CREATE TABLE IF NOT EXISTS shopee_cookies (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    status TEXT NOT NULL DEFAULT 'disconnected',
    account_name TEXT,
    last_sync_at TEXT,
    last_error TEXT,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS shopee_clicks (
    click_id TEXT PRIMARY KEY,
    sub_id TEXT,
    click_time TEXT,
    raw_json TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS shopee_conversions (
    conversion_id TEXT PRIMARY KEY,
    sub_id TEXT,
    order_sn TEXT,
    order_status TEXT,
    conversion_status TEXT,
    purchase_time TEXT,
    gross_commission_vnd INTEGER,
    net_commission_vnd INTEGER,
    matched_link_id INTEGER,
    telegram_user_id INTEGER,
    raw_json TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS shopee_sync_runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    trigger_type TEXT NOT NULL,
    status TEXT NOT NULL,
    clicks_synced INTEGER NOT NULL DEFAULT 0,
    conversions_synced INTEGER NOT NULL DEFAULT 0,
    new_orders_count INTEGER NOT NULL DEFAULT 0,
    error_message TEXT,
    started_at TEXT NOT NULL,
    completed_at TEXT
);

-- PLAN-066: sổ hoàn tiền. Mỗi đơn khớp link bot một dòng; số tiền đã chốt không tính lại.
CREATE TABLE IF NOT EXISTS cashback_entries (
    conversion_id TEXT PRIMARY KEY,
    telegram_user_id INTEGER NOT NULL,
    link_id INTEGER,
    order_sn TEXT,
    item_name TEXT,
    commission_vnd INTEGER NOT NULL DEFAULT 0,
    cashback_vnd INTEGER NOT NULL DEFAULT 0,
    fee_vnd INTEGER NOT NULL DEFAULT 0,
    tax_vnd INTEGER NOT NULL DEFAULT 0,
    policy_label TEXT,
    status TEXT NOT NULL,
    purchase_time TEXT,
    completed_at TEXT,
    available_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS cashback_payouts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_user_id INTEGER NOT NULL,
    amount_vnd INTEGER NOT NULL,
    status TEXT NOT NULL,
    bank_code TEXT NOT NULL,
    account_no TEXT NOT NULL,
    account_name TEXT NOT NULL,
    transfer_note TEXT,
    created_at TEXT NOT NULL,
    decided_at TEXT,
    decided_by INTEGER
);

CREATE TABLE IF NOT EXISTS bank_accounts (
    telegram_user_id INTEGER PRIMARY KEY,
    bank_code TEXT NOT NULL,
    account_no TEXT NOT NULL,
    account_name TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

-- Lịch sử thay đổi của từng đơn Shopee (PLAN-074). Chỉ thêm dòng, không sửa, không xoá.
CREATE TABLE IF NOT EXISTS shopee_conversion_changes (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversion_id TEXT NOT NULL,
    field TEXT NOT NULL,
    old_value TEXT,
    new_value TEXT,
    significant INTEGER NOT NULL DEFAULT 0,
    source TEXT NOT NULL,
    sync_run_id INTEGER,
    detected_at TEXT NOT NULL,
    UNIQUE (conversion_id, field, sync_run_id)
);
CREATE INDEX IF NOT EXISTS idx_conversion_changes_conv ON shopee_conversion_changes(conversion_id);

-- Đối soát thanh toán Shopee (PLAN-075, ADR-052). Từ 2026-11-03 kỳ MATCHED (cùng quyết định thuế APPROVED)
-- là điều kiện mở khoá tài chính (trigger financial_lock_*, payout_gate.py), thay bảng nháp `shopee_settlements`. Tiền là VND nguyên; NULL nghĩa là "chưa xác minh", không phải 0.
CREATE TABLE IF NOT EXISTS settlement_batches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    period TEXT NOT NULL CHECK (length(period) = 7),
    shopee_payment_ref TEXT,
    status TEXT NOT NULL DEFAULT 'DRAFT' CHECK (status IN
        ('DRAFT', 'EVIDENCE_PENDING', 'PARTIALLY_MATCHED', 'MATCHED', 'DISPUTED', 'REVERSED')),
    reported_commission_vnd INTEGER,
    adjustments_vnd INTEGER,
    fee_vnd INTEGER,
    fee_vat_vnd INTEGER,
    fee_includes_vat INTEGER,
    tax_withheld_vnd INTEGER,
    shopee_payout_vnd INTEGER,
    bank_received_vnd INTEGER,
    statement_evidence_id INTEGER,
    bank_evidence_id INTEGER,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_settlement_batch_ref
    ON settlement_batches(period, shopee_payment_ref) WHERE shopee_payment_ref IS NOT NULL;

-- Chứng cứ: chỉ thêm. Thay chứng từ = dòng mới + superseded_by, không sửa đè.
CREATE TABLE IF NOT EXISTS settlement_evidence (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id INTEGER NOT NULL REFERENCES settlement_batches(id),
    kind TEXT NOT NULL CHECK (kind IN ('shopee_validation_report', 'shopee_payment_report', 'bank_statement')),
    source TEXT NOT NULL,
    document_ref TEXT NOT NULL CHECK (length(document_ref) > 0),
    content_sha256 TEXT NOT NULL CHECK (length(content_sha256) = 64),
    stored_name TEXT NOT NULL,
    size_bytes INTEGER NOT NULL,
    parser TEXT NOT NULL,
    verification TEXT NOT NULL DEFAULT 'RECEIVED' CHECK (verification IN ('RECEIVED', 'VERIFIED', 'REJECTED', 'SUPERSEDED')),
    viewed_by INTEGER,
    viewed_at TEXT,
    superseded_by INTEGER,
    recorded_by TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    UNIQUE (content_sha256),
    UNIQUE (kind, document_ref)
);

-- Khoản theo từng đơn trong một kỳ. conversion_id NULL: Shopee có trả nhưng bot không xác định được đơn.
CREATE TABLE IF NOT EXISTS settlement_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id INTEGER NOT NULL REFERENCES settlement_batches(id),
    evidence_id INTEGER NOT NULL REFERENCES settlement_evidence(id),
    order_ref TEXT NOT NULL,
    conversion_id TEXT,
    is_bot INTEGER NOT NULL DEFAULT 0,
    telegram_user_id INTEGER,
    approved_vnd INTEGER,
    settled_vnd INTEGER,
    adjustment_vnd INTEGER,
    match_status TEXT NOT NULL CHECK (match_status IN
        ('MATCHED', 'NOT_BOT', 'UNKNOWN_ORDER', 'AMOUNT_MISMATCH', 'DUPLICATE', 'NEEDS_REVIEW')),
    created_at TEXT NOT NULL,
    UNIQUE (batch_id, evidence_id, order_ref)
);
CREATE INDEX IF NOT EXISTS idx_settlement_items_conv ON settlement_items(conversion_id);

-- Điều chỉnh hoa hồng sau khi đã vào một kỳ (giảm, thu hồi, gian lận về sau). Một sự kiện một dòng.
CREATE TABLE IF NOT EXISTS settlement_adjustments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversion_id TEXT NOT NULL,
    original_batch_id INTEGER,
    old_vnd INTEGER NOT NULL,
    new_vnd INTEGER NOT NULL,
    delta_vnd INTEGER NOT NULL,
    source TEXT NOT NULL CHECK (source IN ('conversion_change', 'settlement_item')),
    source_ref TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN', 'RESOLVED', 'DISPUTED')),
    detected_at TEXT NOT NULL,
    resolved_by TEXT,
    resolved_at TEXT,
    UNIQUE (source, source_ref)
);

-- Nhật ký đối soát: chỉ thêm. Trigger chặn sửa và xoá.
CREATE TABLE IF NOT EXISTS settlement_audit (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    batch_id INTEGER,
    action TEXT NOT NULL,
    actor TEXT NOT NULL,
    detail_json TEXT,
    created_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS settlement_audit_no_update BEFORE UPDATE ON settlement_audit
BEGIN SELECT RAISE(ABORT, 'settlement_audit is append-only'); END;
CREATE TRIGGER IF NOT EXISTS settlement_audit_no_delete BEFORE DELETE ON settlement_audit
BEGIN SELECT RAISE(ABORT, 'settlement_audit is append-only'); END;
CREATE TRIGGER IF NOT EXISTS settlement_evidence_no_delete BEFORE DELETE ON settlement_evidence
BEGIN SELECT RAISE(ABORT, 'settlement_evidence is append-only'); END;

-- Chính sách chốt cho từng link lúc báo giá (PLAN-076, ADR-053). Một link một dòng, chỉ thêm.
-- captured: ghi cùng lúc tạo link. backfilled: dựng lại từ link cũ và đã tính ra đúng số đã báo.
-- unresolved: link cũ không dựng lại được; cột chính sách để trống, không gán chính sách mới.
CREATE TABLE IF NOT EXISTS link_policy_snapshots (
    link_id INTEGER PRIMARY KEY REFERENCES link_requests(id),
    schema_version INTEGER NOT NULL,
    provenance TEXT NOT NULL CHECK (provenance IN ('captured', 'backfilled', 'unresolved')),
    policy_label TEXT NOT NULL,
    pricing_version TEXT CHECK (pricing_version IN ('v1.1', 'v1.2')),
    formula TEXT,
    rounding TEXT,
    share_bps INTEGER,
    share_policy_id INTEGER,
    reserve_policy_id INTEGER,
    fee_bps INTEGER,
    tax_reserve_bps INTEGER,
    other_reserve_vnd INTEGER,
    rounding_unit INTEGER,
    resolved_at TEXT,
    quote_commission_vnd INTEGER,
    quote_cashback_vnd INTEGER,
    quote_source TEXT,
    note TEXT,
    created_at TEXT NOT NULL,
    CHECK (provenance = 'unresolved' OR (
        pricing_version IS NOT NULL AND formula IS NOT NULL AND rounding IS NOT NULL
        AND share_bps IS NOT NULL AND fee_bps IS NOT NULL AND tax_reserve_bps IS NOT NULL
        AND other_reserve_vnd IS NOT NULL AND rounding_unit IS NOT NULL AND resolved_at IS NOT NULL))
);
CREATE TRIGGER IF NOT EXISTS link_policy_snapshots_no_update BEFORE UPDATE ON link_policy_snapshots
BEGIN SELECT RAISE(ABORT, 'link_policy_snapshots is append-only'); END;
CREATE TRIGGER IF NOT EXISTS link_policy_snapshots_no_delete BEFORE DELETE ON link_policy_snapshots
BEGIN SELECT RAISE(ABORT, 'link_policy_snapshots is append-only'); END;

-- Điều khoản khách theo phiên bản (PLAN-077, ADR-054). Nội dung chỉ sửa được khi còn DRAFT.
-- Trạng thái chỉ đi DRAFT → PUBLISHED → SUPERSEDED. Bản đã công bố không xoá được.
CREATE TABLE IF NOT EXISTS customer_terms_versions (
    id INTEGER PRIMARY KEY,
    version TEXT NOT NULL UNIQUE,
    title TEXT NOT NULL,
    content TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('DRAFT', 'PUBLISHED', 'SUPERSEDED')),
    effective_from TEXT,
    created_by TEXT NOT NULL,
    created_at TEXT NOT NULL,
    approved_by TEXT,
    published_at TEXT,
    CHECK (status = 'DRAFT' OR (effective_from IS NOT NULL AND approved_by IS NOT NULL AND published_at IS NOT NULL))
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_terms_one_published ON customer_terms_versions(status) WHERE status = 'PUBLISHED';
CREATE TRIGGER IF NOT EXISTS terms_content_frozen BEFORE UPDATE OF version, title, content, content_hash ON customer_terms_versions
WHEN OLD.status != 'DRAFT'
BEGIN SELECT RAISE(ABORT, 'published terms are immutable'); END;
CREATE TRIGGER IF NOT EXISTS terms_status_forward BEFORE UPDATE OF status ON customer_terms_versions
WHEN NOT ((OLD.status = 'DRAFT' AND NEW.status IN ('DRAFT', 'PUBLISHED'))
       OR (OLD.status = 'PUBLISHED' AND NEW.status IN ('PUBLISHED', 'SUPERSEDED'))
       OR (OLD.status = 'SUPERSEDED' AND NEW.status = 'SUPERSEDED'))
BEGIN SELECT RAISE(ABORT, 'terms status only moves forward'); END;
CREATE TRIGGER IF NOT EXISTS terms_publish_frozen BEFORE UPDATE OF effective_from, approved_by, published_at ON customer_terms_versions
WHEN OLD.status != 'DRAFT'
BEGIN SELECT RAISE(ABORT, 'published terms are immutable'); END;
CREATE TRIGGER IF NOT EXISTS terms_no_delete BEFORE DELETE ON customer_terms_versions
WHEN OLD.status != 'DRAFT'
BEGIN SELECT RAISE(ABORT, 'published terms are immutable'); END;

-- Chấp thuận điều khoản: chỉ ghi khi khách bấm đồng ý. Một khách một dòng mỗi phiên bản. Chỉ thêm.
CREATE TABLE IF NOT EXISTS customer_terms_acceptances (
    id INTEGER PRIMARY KEY,
    telegram_user_id INTEGER NOT NULL,
    terms_version_id INTEGER NOT NULL REFERENCES customer_terms_versions(id),
    terms_hash TEXT NOT NULL,
    acceptance_source TEXT NOT NULL,
    accepted_at TEXT NOT NULL,
    recorded_at TEXT NOT NULL,
    UNIQUE (telegram_user_id, terms_version_id)
);
CREATE TRIGGER IF NOT EXISTS terms_acceptances_no_update BEFORE UPDATE ON customer_terms_acceptances
BEGIN SELECT RAISE(ABORT, 'customer_terms_acceptances is append-only'); END;
CREATE TRIGGER IF NOT EXISTS terms_acceptances_no_delete BEFORE DELETE ON customer_terms_acceptances
BEGIN SELECT RAISE(ABORT, 'customer_terms_acceptances is append-only'); END;

-- Điều khoản đang công bố lúc tạo link, tách khỏi snapshot tiền (link_policy_snapshots). Link trước PLAN-077
-- không có dòng: LEGACY / NOT_RECORDED. terms_version_id NULL: lúc tạo link chưa có điều khoản công bố.
CREATE TABLE IF NOT EXISTS link_terms_context (
    link_id INTEGER PRIMARY KEY REFERENCES link_requests(id),
    terms_version_id INTEGER REFERENCES customer_terms_versions(id),
    acceptance_id INTEGER REFERENCES customer_terms_acceptances(id),
    recorded_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS link_terms_context_no_update BEFORE UPDATE ON link_terms_context
BEGIN SELECT RAISE(ABORT, 'link_terms_context is append-only'); END;
CREATE TRIGGER IF NOT EXISTS link_terms_context_no_delete BEFORE DELETE ON link_terms_context
BEGIN SELECT RAISE(ABORT, 'link_terms_context is append-only'); END;

-- Yêu cầu hỗ trợ / khiếu nại (PLAN-077). Ticket không chạm tiền: không có cột hay đường nào đổi hoa hồng,
-- trạng thái duyệt, sổ ví hay payout. source_update_id chặn tạo trùng khi Telegram gửi lại cùng update.
CREATE TABLE IF NOT EXISTS support_tickets (
    id INTEGER PRIMARY KEY,
    telegram_user_id INTEGER NOT NULL,
    category TEXT NOT NULL,
    link_id INTEGER REFERENCES link_requests(id),
    conversion_id TEXT,
    message TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN (
        'OPEN', 'IN_REVIEW', 'WAITING_CUSTOMER', 'WAITING_SHOPEE', 'RESOLVED', 'REJECTED', 'CLOSED')),
    assigned_to INTEGER,
    resolution TEXT,
    source_update_id INTEGER UNIQUE,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_support_tickets_user ON support_tickets(telegram_user_id);
CREATE INDEX IF NOT EXISTS idx_support_tickets_status ON support_tickets(status);
CREATE TABLE IF NOT EXISTS support_ticket_events (
    id INTEGER PRIMARY KEY,
    ticket_id INTEGER NOT NULL REFERENCES support_tickets(id),
    actor TEXT NOT NULL,
    action TEXT NOT NULL,
    from_status TEXT,
    to_status TEXT,
    note TEXT,
    source_update_id INTEGER UNIQUE,
    created_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS support_ticket_events_no_update BEFORE UPDATE ON support_ticket_events
BEGIN SELECT RAISE(ABORT, 'support_ticket_events is append-only'); END;
CREATE TRIGGER IF NOT EXISTS support_ticket_events_no_delete BEFORE DELETE ON support_ticket_events
BEGIN SELECT RAISE(ABORT, 'support_ticket_events is append-only'); END;
CREATE TRIGGER IF NOT EXISTS support_tickets_no_delete BEFORE DELETE ON support_tickets
BEGIN SELECT RAISE(ABORT, 'support tickets are kept for audit'); END;

-- PLAN-078: vòng đời yêu cầu rút (ADR-055). cashback_payouts giữ làm bảng yêu cầu; thêm phân bổ, sự kiện,
-- lịch sử và xác minh tài khoản, quyết định chính sách, hạn mức. Mọi bảng mới chỉ thêm.
-- Mỗi đồng của một yêu cầu rút trỏ về một khoản sổ ví (conversion). Tổng phân bổ = số tiền yêu cầu.
CREATE TABLE IF NOT EXISTS payout_allocations (
    id INTEGER PRIMARY KEY,
    payout_id INTEGER NOT NULL REFERENCES cashback_payouts(id),
    conversion_id TEXT NOT NULL,
    amount_vnd INTEGER NOT NULL CHECK (amount_vnd > 0),
    created_at TEXT NOT NULL,
    UNIQUE (payout_id, conversion_id)
);
CREATE INDEX IF NOT EXISTS idx_payout_allocations_conv ON payout_allocations(conversion_id);
CREATE TRIGGER IF NOT EXISTS payout_allocations_no_update BEFORE UPDATE ON payout_allocations
BEGIN SELECT RAISE(ABORT, 'payout_allocations is append-only'); END;
CREATE TRIGGER IF NOT EXISTS payout_allocations_no_delete BEFORE DELETE ON payout_allocations
BEGIN SELECT RAISE(ABORT, 'payout_allocations is append-only'); END;

-- Mọi thay đổi trạng thái yêu cầu rút, kèm người làm, lý do, chứng từ. Chỉ thêm. idempotency_key chặn ghi lặp.
CREATE TABLE IF NOT EXISTS payout_events (
    id INTEGER PRIMARY KEY,
    payout_id INTEGER NOT NULL REFERENCES cashback_payouts(id),
    from_status TEXT,
    to_status TEXT NOT NULL,
    actor TEXT NOT NULL,
    note TEXT,
    evidence_ref TEXT,
    version INTEGER NOT NULL,
    idempotency_key TEXT UNIQUE,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_payout_events_payout ON payout_events(payout_id);
CREATE TRIGGER IF NOT EXISTS payout_events_no_update BEFORE UPDATE ON payout_events
BEGIN SELECT RAISE(ABORT, 'payout_events is append-only'); END;
CREATE TRIGGER IF NOT EXISTS payout_events_no_delete BEFORE DELETE ON payout_events
BEGIN SELECT RAISE(ABORT, 'payout_events is append-only'); END;

-- Lịch sử tài khoản nhận tiền. Không lưu số đầy đủ: 4 số cuối + sha256 để nhận ra trùng / đổi.
CREATE TABLE IF NOT EXISTS bank_account_history (
    id INTEGER PRIMARY KEY,
    telegram_user_id INTEGER NOT NULL,
    bank_code TEXT NOT NULL,
    account_last4 TEXT NOT NULL,
    account_sha TEXT NOT NULL,
    account_name TEXT NOT NULL,
    action TEXT NOT NULL CHECK (action IN ('add', 'change')),
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_bank_history_sha ON bank_account_history(account_sha);
CREATE TRIGGER IF NOT EXISTS bank_account_history_no_update BEFORE UPDATE ON bank_account_history
BEGIN SELECT RAISE(ABORT, 'bank_account_history is append-only'); END;
CREATE TRIGGER IF NOT EXISTS bank_account_history_no_delete BEFORE DELETE ON bank_account_history
BEGIN SELECT RAISE(ABORT, 'bank_account_history is append-only'); END;

-- Xác minh thủ công có bằng chứng, gắn với đúng tài khoản (sha). Đổi tài khoản thì về UNVERIFIED.
-- Tạo được mã QR không phải là xác minh.
CREATE TABLE IF NOT EXISTS bank_account_verifications (
    id INTEGER PRIMARY KEY,
    telegram_user_id INTEGER NOT NULL,
    account_sha TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('VERIFIED', 'REJECTED')),
    method TEXT NOT NULL,
    evidence_ref TEXT NOT NULL CHECK (length(evidence_ref) >= 4),
    decided_by INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS bank_account_verifications_no_update BEFORE UPDATE ON bank_account_verifications
BEGIN SELECT RAISE(ABORT, 'bank_account_verifications is append-only'); END;
CREATE TRIGGER IF NOT EXISTS bank_account_verifications_no_delete BEFORE DELETE ON bank_account_verifications
BEGIN SELECT RAISE(ABORT, 'bank_account_verifications is append-only'); END;

-- Quyết định chính sách cần trước khi chi (thuế, thu hồi, điều khoản chi trả, xác minh tài khoản, hạn mức,
-- quy trình chuyển khoản). Dòng mới nhất mỗi chủ đề có hiệu lực. Bot không có nút duyệt; APPROVED cần người
-- duyệt và tham chiếu. Quyết định thuế mới nhất APPROVED là một điều kiện của trigger financial_lock_*.
CREATE TABLE IF NOT EXISTS payout_policy_decisions (
    id INTEGER PRIMARY KEY,
    topic TEXT NOT NULL CHECK (topic IN
        ('tax', 'clawback', 'payout_terms', 'bank_verification', 'payment_limits', 'manual_payment')),
    status TEXT NOT NULL CHECK (status IN ('PENDING_REVIEW', 'APPROVED', 'REJECTED', 'REVOKED')),
    summary TEXT NOT NULL,
    reference TEXT,
    decided_by TEXT,
    decided_at TEXT,
    created_at TEXT NOT NULL,
    CHECK (status != 'APPROVED' OR (reference IS NOT NULL AND decided_by IS NOT NULL AND decided_at IS NOT NULL))
);
CREATE TRIGGER IF NOT EXISTS payout_policy_decisions_no_update BEFORE UPDATE ON payout_policy_decisions
BEGIN SELECT RAISE(ABORT, 'payout_policy_decisions is append-only'); END;
CREATE TRIGGER IF NOT EXISTS payout_policy_decisions_no_delete BEFORE DELETE ON payout_policy_decisions
BEGIN SELECT RAISE(ABORT, 'payout_policy_decisions is append-only'); END;

-- PLAN-088 (B8): máy trạng thái yêu cầu rút ở tầng DB, đúng như payouts.TRANSITIONS (test so khớp hai bên).
CREATE TRIGGER IF NOT EXISTS payout_status_machine BEFORE UPDATE OF status ON cashback_payouts
WHEN NEW.status != OLD.status AND (OLD.status || '>' || NEW.status) NOT IN (
    'requested>under_review', 'requested>rejected', 'requested>cancelled', 'requested>needs_review',
    'under_review>approved_for_payment', 'under_review>rejected', 'under_review>needs_review',
    'approved_for_payment>processing', 'approved_for_payment>cancelled', 'approved_for_payment>needs_review',
    'processing>sent_unconfirmed', 'processing>failed', 'processing>needs_review',
    'sent_unconfirmed>paid_confirmed', 'sent_unconfirmed>failed', 'sent_unconfirmed>needs_review',
    'needs_review>under_review', 'needs_review>sent_unconfirmed', 'needs_review>rejected', 'needs_review>failed',
    'paid_confirmed>returned')
BEGIN SELECT RAISE(ABORT, 'payout: transition not allowed'); END;
-- Đã từng bắt đầu chuyển thì không quay lại vòng duyệt / từ chối (chuyển hai lần, giải phóng tiền đã đi).
CREATE TRIGGER IF NOT EXISTS payout_no_second_round BEFORE UPDATE OF status ON cashback_payouts
WHEN OLD.status = 'needs_review' AND NEW.status IN ('under_review', 'rejected') AND EXISTS (
    SELECT 1 FROM payout_events WHERE payout_id = NEW.id AND to_status IN ('processing', 'sent_unconfirmed'))
BEGIN SELECT RAISE(ABORT, 'payout: money may have left'); END;
-- Khoá theo dữ liệu thật, không chỉ theo bảng có tồn tại: tạo bảng rỗng (migration 007) không mở được khoá.
-- Yêu cầu rút cần một kỳ đối soát MATCHED và quyết định thuế mới nhất APPROVED; khoản vào ví cần đơn đã SETTLED
-- (settlement._sync_conversion_settlement chỉ gán khi đơn nằm trong kỳ MATCHED). Dòng thu hồi (số âm) không bị chặn.
-- Dòng thưởng giới thiệu «<đơn>:ref» (PLAN-155) xét theo đơn gốc: chỉ vào ví khi đơn gốc đã SETTLED.
CREATE TRIGGER IF NOT EXISTS financial_lock_v2_payout_insert BEFORE INSERT ON cashback_payouts
WHEN NOT EXISTS (SELECT 1 FROM settlement_batches WHERE status = 'MATCHED')
    OR (SELECT status FROM payout_policy_decisions WHERE topic = 'tax' ORDER BY id DESC LIMIT 1) IS NOT 'APPROVED'
BEGIN SELECT RAISE(ABORT, 'financial_lock: no matched settlement or tax decision'); END;
CREATE TRIGGER IF NOT EXISTS financial_lock_v2_entry_insert BEFORE INSERT ON cashback_entries
WHEN NEW.status = 'available' AND NEW.cashback_vnd > 0 AND NOT EXISTS (
    SELECT 1 FROM shopee_conversions WHERE conversion_id = substr(NEW.conversion_id, 1, instr(NEW.conversion_id || ':ref', ':ref') - 1) AND settlement_status = 'SETTLED')
BEGIN SELECT RAISE(ABORT, 'financial_lock: entry not in a matched settlement'); END;
CREATE TRIGGER IF NOT EXISTS financial_lock_v2_entry_update BEFORE UPDATE OF status ON cashback_entries
WHEN NEW.status = 'available' AND OLD.status != 'available' AND NEW.cashback_vnd > 0 AND NOT EXISTS (
    SELECT 1 FROM shopee_conversions WHERE conversion_id = substr(NEW.conversion_id, 1, instr(NEW.conversion_id || ':ref', ':ref') - 1) AND settlement_status = 'SETTLED')
BEGIN SELECT RAISE(ABORT, 'financial_lock: entry not in a matched settlement'); END;

-- Hạn mức rút. Dòng mới nhất có hiệu lực; chỉ ACTIVE có người duyệt mới được dùng. Mặc định không có dòng nào.
CREATE TABLE IF NOT EXISTS payout_limit_policies (
    id INTEGER PRIMARY KEY,
    min_vnd INTEGER NOT NULL CHECK (min_vnd > 0),
    max_per_request_vnd INTEGER NOT NULL CHECK (max_per_request_vnd >= min_vnd),
    daily_total_vnd INTEGER NOT NULL CHECK (daily_total_vnd >= max_per_request_vnd),
    monthly_total_vnd INTEGER NOT NULL CHECK (monthly_total_vnd >= daily_total_vnd),
    max_open_per_user INTEGER NOT NULL DEFAULT 1 CHECK (max_open_per_user = 1),
    status TEXT NOT NULL CHECK (status IN ('DRAFT', 'PENDING_APPROVAL', 'ACTIVE', 'INACTIVE')),
    created_by TEXT NOT NULL,
    approved_by TEXT,
    approved_at TEXT,
    created_at TEXT NOT NULL,
    CHECK (status != 'ACTIVE' OR (approved_by IS NOT NULL AND approved_at IS NOT NULL))
);
CREATE TRIGGER IF NOT EXISTS payout_limit_policies_no_update BEFORE UPDATE ON payout_limit_policies
BEGIN SELECT RAISE(ABORT, 'payout_limit_policies is append-only'); END;
CREATE TRIGGER IF NOT EXISTS payout_limit_policies_no_delete BEFORE DELETE ON payout_limit_policies
BEGIN SELECT RAISE(ABORT, 'payout_limit_policies is append-only'); END;

-- Tuỳ chọn thông báo của từng khách (PLAN-079). Chưa có dòng = mặc định bật; cờ toàn cục vẫn quyết định
-- thông báo đơn hàng có được gửi hay không.
-- PLAN-080: lịch tự đồng bộ Shopee và khoá một lượt chạy (single flight). Một dòng id = 1.
-- Lease: lượt nào giữ lease_owner mới được gọi Shopee và ghi kết quả; hết lease_expires_at thì lượt khác thu hồi.
CREATE TABLE IF NOT EXISTS shopee_sync_state (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    enabled INTEGER NOT NULL DEFAULT 0,
    interval_minutes INTEGER,
    paused INTEGER NOT NULL DEFAULT 0,
    paused_at TEXT,
    paused_by INTEGER,
    next_due_at TEXT,
    last_scheduled_at TEXT,
    last_started_at TEXT,
    last_finished_at TEXT,
    last_success_at TEXT,
    last_result TEXT,
    last_run_id INTEGER,
    last_error_category TEXT,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    needs_auth_since TEXT,
    last_success_window_start TEXT,
    last_success_window_end TEXT,
    lease_owner TEXT,
    lease_run_id INTEGER,
    lease_trigger TEXT,
    lease_started_at TEXT,
    lease_expires_at TEXT,
    heartbeat_at TEXT,
    updated_at TEXT NOT NULL
);

-- PLAN-080: sự cố đồng bộ (cookie, lỗi liên tiếp, định dạng Shopee đổi). Một sự cố mở một lần, báo admin một lần,
-- nhắc lại tối đa mỗi 24 giờ, báo khi phục hồi.
CREATE TABLE IF NOT EXISTS shopee_sync_incidents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    category TEXT NOT NULL,
    opened_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL,
    resolved_at TEXT,
    failures INTEGER NOT NULL DEFAULT 1,
    last_alert_at TEXT,
    alerts INTEGER NOT NULL DEFAULT 0,
    first_run_id INTEGER,
    last_run_id INTEGER,
    summary TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_sync_incident_open ON shopee_sync_incidents((1)) WHERE resolved_at IS NULL;

-- PLAN-081 (ADR-058): theo dõi đơn qua bot đang chờ xác minh khi ra khỏi khung đồng bộ 30 ngày.
-- Lớp riêng: KHÔNG thay validation_status / settlement_status / sổ ví; ví và payout không đọc bảng này.
CREATE TABLE IF NOT EXISTS conversion_reconciliation (
    conversion_id TEXT PRIMARY KEY REFERENCES shopee_conversions(conversion_id),
    tracking_status TEXT NOT NULL CHECK (tracking_status IN (
        'OBSERVED_RECENTLY', 'APPROACHING_WINDOW', 'OUTSIDE_WINDOW_UNVERIFIED', 'RECONCILIATION_REQUIRED', 'RECONCILED'
    )),
    reason TEXT,
    next_action TEXT,
    missed_runs INTEGER NOT NULL DEFAULT 0,
    last_run_id INTEGER,
    status_since TEXT NOT NULL,
    evaluated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS conversion_reconciliation_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    conversion_id TEXT NOT NULL,
    from_status TEXT,
    to_status TEXT NOT NULL,
    reason TEXT,
    run_id INTEGER,
    created_at TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS conversion_reconciliation_events_no_update
BEFORE UPDATE ON conversion_reconciliation_events
BEGIN SELECT RAISE(ABORT, 'conversion_reconciliation_events is append-only'); END;
CREATE TRIGGER IF NOT EXISTS conversion_reconciliation_events_no_delete
BEFORE DELETE ON conversion_reconciliation_events
BEGIN SELECT RAISE(ABORT, 'conversion_reconciliation_events is append-only'); END;

CREATE TABLE IF NOT EXISTS customer_notification_prefs (
    telegram_user_id INTEGER PRIMARY KEY,
    orders INTEGER NOT NULL DEFAULT 1,
    updates INTEGER NOT NULL DEFAULT 1,
    support INTEGER NOT NULL DEFAULT 1,
    wallet INTEGER NOT NULL DEFAULT 1,
    reminders INTEGER NOT NULL DEFAULT 1,
    updated_at TEXT NOT NULL
);

-- PLAN-082: khách kênh khác Telegram mang ID nội bộ âm, đi qua cùng sổ link / ví / đối soát.
CREATE TABLE IF NOT EXISTS channel_identities (
    internal_user_id INTEGER PRIMARY KEY CHECK (internal_user_id < 0),
    channel TEXT NOT NULL,
    external_id TEXT NOT NULL,
    display_name TEXT,
    created_at TEXT NOT NULL,
    UNIQUE (channel, external_id)
);

-- Tin Zalo đã nhận (chống xử lý trùng theo message_id). −id là update_id cho lõi. Không lưu nội dung khách gửi;
-- reply_json là câu trả lời của bot, để gửi lại khi lỗi mạng mà không chạy lại thao tác.
CREATE TABLE IF NOT EXISTS zalo_inbox (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    message_id TEXT NOT NULL UNIQUE,
    internal_user_id INTEGER NOT NULL,
    event_name TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('received', 'replied', 'retry', 'failed')),
    reply_json TEXT,
    attempt_count INTEGER NOT NULL DEFAULT 0,
    last_error TEXT,
    next_retry_at TEXT,
    received_at TEXT NOT NULL,
    replied_at TEXT
);

-- Update Telegram xử lý lỗi (hardening P0-4). Khoá chính là update_id: không ghi trùng.
-- retrying: còn thử lại, chưa tiến offset. quarantined: đã cách ly, offset đi tiếp, admin xem.
CREATE TABLE IF NOT EXISTS failed_updates (
    telegram_update_id INTEGER PRIMARY KEY,
    update_type TEXT NOT NULL,
    telegram_user_id INTEGER,
    category TEXT NOT NULL,
    error_code TEXT NOT NULL,
    error_detail TEXT,
    attempt_count INTEGER NOT NULL DEFAULT 0,
    status TEXT NOT NULL CHECK (status IN ('retrying', 'quarantined', 'resolved')),
    first_seen_at TEXT NOT NULL,
    last_seen_at TEXT NOT NULL
);

-- Khoá tài chính ở tầng DB (Production Safety Hardening V1): chưa có kỳ đối soát MATCHED (báo cáo Shopee khớp
-- tiền về ngân hàng) hoặc quyết định thuế người nhận mới nhất chưa APPROVED thì không ghi được khoản 'available'
-- (số dương), yêu cầu rút mới hay trạng thái đưa tiền ra, kể cả khi gọi SQL trực tiếp. Điều kiện chi tiết (đơn
-- SETTLED, đủ quỹ, không gian lận) ở payout_gate.py. Trước 2026-11-03 các trigger này đòi bảng nháp
-- shopee_settlements / payout_tax_policies (migration 007, không bao giờ chạy): TrackingRepository._migrate
-- xoá bản cũ để tạo lại theo điều kiện dưới (FINANCIAL_LOCK_TRIGGERS).
CREATE TRIGGER IF NOT EXISTS financial_lock_entry_insert BEFORE INSERT ON cashback_entries
WHEN NEW.status = 'available' AND NEW.cashback_vnd > 0 AND (
    NOT EXISTS (SELECT 1 FROM settlement_batches WHERE status = 'MATCHED')
    OR (SELECT status FROM payout_policy_decisions WHERE topic = 'tax' ORDER BY id DESC LIMIT 1) IS NOT 'APPROVED')
BEGIN SELECT RAISE(ABORT, 'financial_lock: no settlement evidence'); END;

CREATE TRIGGER IF NOT EXISTS financial_lock_entry_update BEFORE UPDATE OF status ON cashback_entries
WHEN NEW.status = 'available' AND OLD.status != 'available' AND NEW.cashback_vnd > 0 AND (
    NOT EXISTS (SELECT 1 FROM settlement_batches WHERE status = 'MATCHED')
    OR (SELECT status FROM payout_policy_decisions WHERE topic = 'tax' ORDER BY id DESC LIMIT 1) IS NOT 'APPROVED')
BEGIN SELECT RAISE(ABORT, 'financial_lock: no settlement evidence'); END;

CREATE TRIGGER IF NOT EXISTS financial_lock_payout_insert BEFORE INSERT ON cashback_payouts
WHEN (
    NOT EXISTS (SELECT 1 FROM settlement_batches WHERE status = 'MATCHED')
    OR (SELECT status FROM payout_policy_decisions WHERE topic = 'tax' ORDER BY id DESC LIMIT 1) IS NOT 'APPROVED')
BEGIN SELECT RAISE(ABORT, 'financial_lock: no settlement evidence'); END;

CREATE TRIGGER IF NOT EXISTS financial_lock_payout_paid BEFORE UPDATE OF status ON cashback_payouts
WHEN NEW.status = 'paid' AND (
    NOT EXISTS (SELECT 1 FROM settlement_batches WHERE status = 'MATCHED')
    OR (SELECT status FROM payout_policy_decisions WHERE topic = 'tax' ORDER BY id DESC LIMIT 1) IS NOT 'APPROVED')
BEGIN SELECT RAISE(ABORT, 'financial_lock: no settlement evidence'); END;

-- PLAN-078: các trạng thái đưa tiền ra (duyệt chi, đang chuyển, đã gửi, đã trả) cũng bị khoá như 'paid'.
CREATE TRIGGER IF NOT EXISTS financial_lock_payout_progress BEFORE UPDATE OF status ON cashback_payouts
WHEN NEW.status IN ('approved_for_payment', 'processing', 'sent_unconfirmed', 'paid_confirmed') AND (
    NOT EXISTS (SELECT 1 FROM settlement_batches WHERE status = 'MATCHED')
    OR (SELECT status FROM payout_policy_decisions WHERE topic = 'tax' ORDER BY id DESC LIMIT 1) IS NOT 'APPROVED')
BEGIN SELECT RAISE(ABORT, 'financial_lock: no settlement evidence'); END;

-- Đã trả chỉ ghi được từ «đã gửi, chờ xác nhận» và khi đã có sự kiện kèm chứng từ ngân hàng.
CREATE TRIGGER IF NOT EXISTS payout_paid_needs_evidence BEFORE UPDATE OF status ON cashback_payouts
WHEN NEW.status = 'paid_confirmed' AND (OLD.status != 'sent_unconfirmed' OR NOT EXISTS (
    SELECT 1 FROM payout_events WHERE payout_id = NEW.id AND to_status = 'paid_confirmed'
    AND evidence_ref IS NOT NULL AND length(evidence_ref) >= 4))
BEGIN SELECT RAISE(ABORT, 'payout: paid needs bank evidence after sent'); END;

CREATE INDEX IF NOT EXISTS idx_cashback_entries_user ON cashback_entries(telegram_user_id);
CREATE INDEX IF NOT EXISTS idx_cashback_payouts_user ON cashback_payouts(telegram_user_id);
CREATE INDEX IF NOT EXISTS idx_shopee_conversions_sub_id ON shopee_conversions(sub_id);
CREATE INDEX IF NOT EXISTS idx_shopee_conversions_user_id ON shopee_conversions(telegram_user_id);
CREATE INDEX IF NOT EXISTS idx_shopee_clicks_sub_id ON shopee_clicks(sub_id);

-- Theo dõi giá món khách chọn (PLAN-103, watchlist.py). Giá gần nhất: mốc để biết «có giảm».
CREATE TABLE IF NOT EXISTS price_watches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    telegram_user_id INTEGER NOT NULL,
    link_id INTEGER NOT NULL,
    item_id INTEGER NOT NULL,
    shop_id INTEGER NOT NULL,
    product_name TEXT,
    start_price_vnd INTEGER NOT NULL,
    last_price_vnd INTEGER NOT NULL,
    check_times TEXT,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    stopped_at TEXT,
    last_checked_at TEXT,
    last_slot TEXT,
    last_alert_at TEXT,
    alerts INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (link_id) REFERENCES link_requests(id)
);
CREATE INDEX IF NOT EXISTS idx_price_watches_user ON price_watches(telegram_user_id, stopped_at);

-- Mã giảm giá AddLiveTag đọc từ kênh trung gian (PLAN-104, voucher.py). Một dòng = một tin trong kênh.
CREATE TABLE IF NOT EXISTS voucher_posts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    channel_id INTEGER NOT NULL,
    message_id INTEGER NOT NULL,
    code TEXT NOT NULL,
    name TEXT,
    discount TEXT,
    max_discount TEXT,
    min_spend TEXT,
    used_percent INTEGER,
    url TEXT,
    status TEXT NOT NULL DEFAULT 'live',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    sent INTEGER NOT NULL DEFAULT 0,
    UNIQUE (channel_id, message_id)
);
CREATE INDEX IF NOT EXISTS idx_voucher_posts_code ON voucher_posts(code, created_at);
"""
