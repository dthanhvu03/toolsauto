"""Sổ hoàn tiền và ví khách (PLAN-066, ADR-049).

Mỗi đơn Shopee khớp link bot là một dòng `cashback_entries`:

- pending: đơn chưa hoàn thành.
- holding: đã hoàn thành, chờ đủ số ngày giữ (Shopee còn đối soát, trả hàng có thể trừ lại).
- available: đã vào ví. Số tiền chốt, không tính lại khi chính sách đổi.
- cancelled: huỷ, trả hàng. Không tính vào số dư.

Rút được = tổng available − yêu cầu đang chờ − đã trả. Đơn đã available mà Shopee huỷ sau đó thì
chuyển cancelled, số dư có thể âm; admin được báo để xử lý.

Thu hồi (ADR-059, PLAN-088): khoản đã vào ví không bị tính lại, nhưng
- Shopee giảm hoa hồng: thêm một dòng `<conversion>:clawback:<n>` số âm, trạng thái available, theo đúng tỉ lệ
  đã chốt. Số dư giảm (có thể âm) và khách chưa rút được cho tới khi đơn sau bù đủ. Không đòi khách chuyển trả.
- Kỳ đối soát bị đảo (đơn không còn SETTLED): khoản quay về holding, vào lại ví khi kỳ khớp lại.
- Khoản đã có dòng thu hồi hoặc đã gắn vào yêu cầu rút thì giữ số gốc cả khi rời ví (PLAN-271): tính lại theo hoa
  hồng mới rồi cộng dòng thu hồi cũ là trừ khách hai lần. Dòng thu hồi luôn cùng trạng thái với khoản gốc.
"""

from __future__ import annotations

import logging
import re
import sqlite3
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from cashback import payout_readiness, payouts
from cashback.commission_validation import FRAUD, REJECTED, assess_raw
from cashback.db import TrackingRepository
from cashback.payout_gate import FinancialGate, PayoutBlocked

logger = logging.getLogger(__name__)

KEY_ENABLED = "wallet_enabled"
KEY_HOLD_DAYS = "wallet_hold_days"
KEY_MIN_WITHDRAW = "wallet_min_withdraw_vnd"
KEY_LAST_REFRESH = "wallet_last_refresh"
DEFAULT_HOLD_DAYS = 15  # ADR-059: chủ bot chọn 15 ngày
CLAWBACK_TAG = ":clawback:"
DEFAULT_MIN_WITHDRAW = 10_000
HOLD_DAY_CHOICES = (0, 7, 15, 30, 45)
MIN_WITHDRAW_CHOICES = (10_000, 20_000, 50_000, 100_000)
OPEN_STATUSES = ("pending", "holding")

# Mã gõ tắt → (BIN NAPAS dùng cho VietQR, tên hiển thị).
BANKS: dict[str, tuple[str, str]] = {
    "VCB": ("970436", "Vietcombank"),
    "TCB": ("970407", "Techcombank"),
    "MB": ("970422", "MB Bank"),
    "ACB": ("970416", "ACB"),
    "VPB": ("970432", "VPBank"),
    "BIDV": ("970418", "BIDV"),
    "CTG": ("970415", "VietinBank"),
    "TPB": ("970423", "TPBank"),
    "STB": ("970403", "Sacombank"),
    "VIB": ("970441", "VIB"),
    "HDB": ("970437", "HDBank"),
    "MSB": ("970426", "MSB"),
    "OCB": ("970448", "OCB"),
    "SHB": ("970443", "SHB"),
    "AGR": ("970405", "Agribank"),
    "SEAB": ("970440", "SeABank"),
    "EIB": ("970431", "Eximbank"),
    "LPB": ("970449", "LPBank"),
    "NAB": ("970428", "Nam A Bank"),
    "BAB": ("970409", "Bac A Bank"),
    "KLB": ("970452", "KienlongBank"),
    "PVCB": ("970412", "PVcomBank"),
    "ABB": ("970425", "ABBANK"),
    "VAB": ("970427", "VietABank"),
    "NCB": ("970419", "NCB"),
    "BVB": ("970454", "BVBank"),
    "SHBVN": ("970424", "Shinhan Bank"),
    "CAKE": ("546034", "Cake by VPBank"),
    "UBANK": ("546035", "Ubank by VPBank"),
    "TIMO": ("963388", "Timo"),
}
BANK_ALIASES = {
    "VIETCOMBANK": "VCB",
    "TECHCOMBANK": "TCB",
    "MBBANK": "MB",
    "VPBANK": "VPB",
    "VIETINBANK": "CTG",
    "TPBANK": "TPB",
    "SACOMBANK": "STB",
    "HDBANK": "HDB",
    "AGRIBANK": "AGR",
    "SEABANK": "SEAB",
    "EXIMBANK": "EIB",
    "LPBANK": "LPB",
    "NAMABANK": "NAB",
    "BACABANK": "BAB",
    "KIENLONGBANK": "KLB",
    "PVCOMBANK": "PVCB",
    "ABBANK": "ABB",
    "VIETABANK": "VAB",
    "BVBANK": "BVB",
    "SHINHAN": "SHBVN",
    "MBV": "MB",
}
_ACCOUNT_NO = re.compile(r"^\d{6,19}$")
_ACCOUNT_NAME = re.compile(r"^[A-Z ]{3,50}$")

@dataclass(frozen=True)
class Split:
    """Chia hoa hồng một đơn: khách nhận, phí và dự phòng thuế admin chịu. Phần còn lại là của admin."""

    cashback_vnd: int
    label: str
    fee_vnd: int = 0
    tax_vnd: int = 0


# (hoa hồng thật, dòng link) → Split. Do service cung cấp.
CashbackFor = Callable[[int, sqlite3.Row], Split]


@dataclass(frozen=True)
class WalletSettings:
    """`enabled` là trạng thái hiệu lực: công tắc admin VÀ khoá tài chính đã mở (hardening V1)."""

    enabled: bool
    hold_days: int
    min_withdraw_vnd: int
    locked_reasons: tuple[str, ...] = ()


@dataclass(frozen=True)
class Balance:
    """pending_vnd gồm cả held_vnd (đơn đã hoàn thành nhưng chưa đủ điều kiện vào ví)."""

    pending_vnd: int
    earned_vnd: int
    requested_vnd: int
    paid_vnd: int
    held_vnd: int = 0

    @property
    def withdrawable_vnd(self) -> int:
        return self.earned_vnd - self.requested_vnd - self.paid_vnd


@dataclass(frozen=True)
class Transition:
    conversion_id: str
    telegram_user_id: int
    previous: str | None
    status: str
    item_name: str
    cashback_vnd: int
    available_at: str | None
    purchase_time: str | None
    estimated_vnd: int | None = None  # số hoàn đã báo khách lúc tạo link


@dataclass(frozen=True)
class BankAccount:
    bank_code: str
    account_no: str
    account_name: str

    @property
    def bank_name(self) -> str:
        return BANKS[self.bank_code][1]

    @property
    def masked(self) -> str:
        return f"{self.bank_name} ••••{self.account_no[-4:]}"


def _stamp(moment: datetime) -> str:
    value = moment if moment.tzinfo else moment.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse(stamp: str | None) -> datetime | None:
    if not stamp:
        return None
    try:
        return datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def order_state(order_status: str | None) -> str:
    status = (order_status or "").upper()
    if "CANCEL" in status:
        return "cancelled"
    if "COMPLETED" in status:
        return "completed"
    return "pending"


def _plain_upper(text: str) -> str:
    """Tên chủ tài khoản kiểu ngân hàng: bỏ dấu, viết hoa."""
    text = text.replace("đ", "d").replace("Đ", "D")
    stripped = "".join(ch for ch in unicodedata.normalize("NFD", text) if unicodedata.category(ch) != "Mn")
    return " ".join(stripped.upper().split())


def bank_code_of(token: str) -> str | None:
    code = (token or "").strip().upper()
    code = BANK_ALIASES.get(code, code)
    return code if code in BANKS else None


def parse_bank_text(text: str, bank_code: str | None = None) -> BankAccount | str:
    """'MB 0123456789 Nguyễn Văn A' → BankAccount. Sai thì trả mã lỗi.

    bank_code: khách đã bấm chọn ngân hàng, chỉ cần gõ 'số tài khoản + tên'. Gõ cả mã ở đầu vẫn nhận.
    Số tài khoản gõ tách nhóm ('0123 456 789', '0123.456.789') được ghép lại.
    """
    parts = re.sub(r"[|,;\n]+", " ", text or "").split()
    if parts and bank_code_of(parts[0]) and not parts[0].isdigit():
        bank_code, parts = bank_code_of(parts[0]), parts[1:]
    elif bank_code is None:
        return "bank" if parts else "format"
    if bank_code not in BANKS:
        return "bank"
    digits: list[str] = []
    while parts and re.fullmatch(r"[\d.\-]+", parts[0]):
        digits.append(parts.pop(0))
    if not digits:
        return "account" if parts else "format"
    account_no = "".join(digits).replace(".", "").replace("-", "")
    if not _ACCOUNT_NO.fullmatch(account_no):
        return "account"
    if not parts:
        return "format"
    name = _plain_upper(" ".join(parts))
    if not _ACCOUNT_NAME.fullmatch(name):
        return "name"
    return BankAccount(bank_code, account_no, name)


transfer_note = payouts.transfer_note


class Wallet:
    def __init__(self, repo: TrackingRepository):
        self.repo = repo
        self.gate = FinancialGate(repo)
        # Đơn bị bỏ qua ở lượt cập nhật sổ gần nhất: (conversion_id, lỗi). Rỗng = lượt sạch.
        self.refresh_failures: list[tuple[str, str]] = []

    # --- Cài đặt (bot_state) -------------------------------------------------

    def settings(self) -> WalletSettings:
        def number(key: str, default: int) -> int:
            try:
                return int(self.repo.get_state(key) or default)
            except ValueError:
                return default

        readiness = self.gate.readiness()
        return WalletSettings(
            enabled=self.repo.get_state(KEY_ENABLED) == "1" and readiness.ok,
            hold_days=number(KEY_HOLD_DAYS, DEFAULT_HOLD_DAYS),
            min_withdraw_vnd=number(KEY_MIN_WITHDRAW, DEFAULT_MIN_WITHDRAW),
            locked_reasons=readiness.reasons,
        )

    def set_enabled(self, enabled: bool) -> None:
        """Tắt luôn được. Bật chỉ khi khoá tài chính đã mở; không thì ném PayoutBlocked."""
        if enabled:
            readiness = self.gate.readiness()
            if not readiness.ok:
                raise PayoutBlocked(" ".join(readiness.reasons))
        self.repo.set_state(KEY_ENABLED, "1" if enabled else "0")

    def set_hold_days(self, days: int) -> None:
        if days not in HOLD_DAY_CHOICES:
            raise ValueError("hold_days")
        self.repo.set_state(KEY_HOLD_DAYS, str(days))

    def set_min_withdraw(self, amount_vnd: int) -> None:
        if amount_vnd not in MIN_WITHDRAW_CHOICES:
            raise ValueError("min_withdraw")
        self.repo.set_state(KEY_MIN_WITHDRAW, str(amount_vnd))

    # --- Sổ ------------------------------------------------------------------

    def refresh(self, now: datetime, cashback_for: CashbackFor,
                on_transition: Callable[[sqlite3.Connection, Transition], None] | None = None) -> list[Transition]:
        """Dựng lại trạng thái từng đơn khớp bot từ shopee_conversions. Trả các dòng đổi trạng thái.

        ``on_transition(conn, item)`` chạy trong cùng savepoint với dòng sổ (PLAN-261): tin báo khách / admin ghi
        cùng giao dịch, nên sổ đã đổi thì tin chắc có trong hàng đợi, và tin lỗi thì đơn đó được làm lại lượt sau.
        Chỉ được ghi qua ``conn`` (kết nối khác sẽ chờ khoá ghi của lượt này)."""
        hold = timedelta(days=self.settings().hold_days)
        now_text = _stamp(now)
        transitions: list[Transition] = []
        failures: list[tuple[str, str]] = []
        self.refresh_failures = failures
        with self.repo.connect() as conn:
            existing = {row["conversion_id"]: row for row in conn.execute("SELECT * FROM cashback_entries")}
            locked = payouts.locked_entries(conn)
            link_columns = {row[1] for row in conn.execute("PRAGMA table_info(link_requests)")}
            # Cột V1.2 chỉ có sau migration 001; DB chưa chạy thì mọi link là V1.1.
            policy = "l.estimate_policy" if "estimate_policy" in link_columns else "NULL"
            conversion_columns = {row[1] for row in conn.execute("PRAGMA table_info(shopee_conversions)")}
            validation = "c.validation_month" if "validation_month" in conversion_columns else "NULL"
            checked = "c.validation_status" if "validation_status" in conversion_columns else "NULL"
            settled = "c.settlement_status" if "settlement_status" in conversion_columns else "NULL"
            rows = conn.execute(
                f"""
                SELECT c.conversion_id, c.telegram_user_id, c.matched_link_id, c.order_sn, c.order_status,
                       c.net_commission_vnd, c.gross_commission_vnd, c.purchase_time, c.complete_time, c.item_name,
                       l.product_name, {policy} AS estimate_policy, l.cashback_rate_percent, l.estimated_cashback,
                       l.created_at AS link_created_at, c.raw_json, {validation} AS validation_month,
                       {checked} AS validation_status, {settled} AS settlement_status
                FROM shopee_conversions c JOIN link_requests l ON l.id = c.matched_link_id
                WHERE c.telegram_user_id IS NOT NULL
                """
            ).fetchall()
            # Mở giao dịch trước savepoint đầu tiên: không thì RELEASE của savepoint ngoài cùng tự commit từng đơn.
            if not conn.in_transaction:
                conn.execute("BEGIN")
            for row in rows:
                # Mỗi đơn một savepoint (PLAN-261): một đơn lỗi (trigger chặn, dữ liệu lạ) chỉ bỏ riêng đơn đó.
                # Trước đây cả lượt là một giao dịch nên một dòng hỏng làm sổ của MỌI khách đứng lại.
                conn.execute("SAVEPOINT refresh_row")
                mark = len(transitions)
                try:
                    prev = existing.get(row["conversion_id"])
                    state = order_state(row["order_status"])
                    flagged = bool(row["raw_json"]) and assess_raw(row["raw_json"], None).fraud_flag == 1
                    if row["validation_status"] in (FRAUD, REJECTED) or flagged:
                        # Shopee gắn gian lận / từ chối hoa hồng (PLAN-074): không phát sinh nghĩa vụ chi.
                        # Lịch sử nằm ở shopee_conversion_changes; đơn đã vào ví thì đi nhánh trừ lại như huỷ.
                        state = "cancelled"
                    commission = row["net_commission_vnd"]
                    if commission is None:
                        commission = row["gross_commission_vnd"] or 0
                    reversed_batch = row["settlement_status"] not in (None, "SETTLED")
                    if prev is not None and prev["status"] == "available" and state != "cancelled" and not reversed_batch:
                        claw = _claw_partial(conn, prev, int(commission), now_text)
                        if claw is not None:
                            transitions.append(claw)
                            if on_transition is not None:
                                on_transition(conn, claw)
                        continue
                    keep = prev is not None and row["conversion_id"] in locked
                    booked = int(commission)
                    # Kỳ bị đảo: đi tiếp như khoản chưa vào ví (entry_payable cần SETTLED nên về holding), giữ số đã chốt.
                    if keep or (prev is not None and prev["status"] == "available"):
                        # Shopee huỷ (hoặc kỳ bị đảo) sau khi đã vào ví: giữ số đã chốt để admin thấy khoản bị trừ.
                        split = Split(
                            int(prev["cashback_vnd"]), prev["policy_label"], int(prev["fee_vnd"]), int(prev["tax_vnd"])
                        )
                        if keep or state != "cancelled":
                            # Phần khách giữ nguyên thì hoa hồng ghi sổ cũng giữ, không thì vượt trần (ledger_guard).
                            booked = int(prev["commission_vnd"] or 0)
                    else:
                        split = cashback_for(max(0, int(commission)), row)
                    cashback, label = split.cashback_vnd, split.label
                    completed_at = row["complete_time"] or (prev["completed_at"] if prev is not None else None)
                    available_at = None
                    if state == "cancelled":
                        status = "cancelled"
                    elif state == "completed":
                        # Hoàn thành + đủ ngày giữ KHÔNG đủ để vào ví (hardening V1): còn cần Shopee duyệt,
                        # không gian lận, và kỳ đó Shopee đã trả tiền. Thiếu bằng chứng thì ở 'holding'.
                        completed_at = completed_at or now_text
                        done = _parse(completed_at) or now
                        eligible_at = _stamp(done + hold)
                        payable = eligible_at <= now_text and self.gate.entry_payable(
                            conn, row["validation_month"], row["raw_json"], row["validation_status"],
                            link_id=row["matched_link_id"], settlement_status=row["settlement_status"],
                            conversion_id=row["conversion_id"],
                        )
                        status = "available" if payable else "holding"
                        available_at = eligible_at if payable else None
                    else:
                        status = "pending"
                    item_name = row["item_name"] or row["product_name"] or row["order_sn"] or "-"
                    conn.execute(
                        """
                        INSERT INTO cashback_entries (
                            conversion_id, telegram_user_id, link_id, order_sn, item_name, commission_vnd,
                            cashback_vnd, fee_vnd, tax_vnd, policy_label, status, purchase_time, completed_at,
                            available_at, created_at, updated_at
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                        ON CONFLICT(conversion_id) DO UPDATE SET
                            item_name = excluded.item_name,
                            commission_vnd = excluded.commission_vnd,
                            cashback_vnd = excluded.cashback_vnd,
                            fee_vnd = excluded.fee_vnd,
                            tax_vnd = excluded.tax_vnd,
                            policy_label = excluded.policy_label,
                            status = excluded.status,
                            purchase_time = excluded.purchase_time,
                            completed_at = excluded.completed_at,
                            available_at = excluded.available_at,
                            updated_at = excluded.updated_at
                        """,
                        (
                            row["conversion_id"], int(row["telegram_user_id"]), row["matched_link_id"], row["order_sn"],
                            item_name, booked, int(cashback), int(split.fee_vnd), int(split.tax_vnd), label,
                            status, row["purchase_time"],
                            completed_at, available_at, now_text, now_text,
                        ),
                    )
                    previous = None if prev is None else str(prev["status"])
                    if keep and previous != status:
                        # Dòng thu hồi đi theo khoản gốc: gốc rời ví (huỷ, kỳ bị đảo) thì không trừ thêm lần nữa.
                        conn.execute(
                            "UPDATE cashback_entries SET status = ?, updated_at = ? WHERE instr(conversion_id, ?) = 1",
                            (status, now_text, str(row["conversion_id"]) + CLAWBACK_TAG),
                        )
                        # Số báo khách / admin là phần thực vào hay ra ví, đã trừ các lần thu hồi.
                        cashback += _clawed(conn, str(row["conversion_id"]))[1]
                    if previous != status:
                        transitions.append(
                            Transition(
                                conversion_id=str(row["conversion_id"]),
                                telegram_user_id=int(row["telegram_user_id"]),
                                previous=previous,
                                status=status,
                                item_name=item_name,
                                cashback_vnd=int(cashback),
                                available_at=available_at,
                                purchase_time=row["purchase_time"],
                                estimated_vnd=row["estimated_cashback"],
                            )
                        )
                        if on_transition is not None:
                            on_transition(conn, transitions[-1])
                    if keep and previous != "available" and status == "available":
                        # Vào lại ví theo số gốc: hoa hồng đã giảm thêm trong lúc ở ngoài thì trừ ngay lượt này.
                        claw = _claw_partial(conn, prev, int(commission), now_text)
                        if claw is not None:
                            transitions.append(claw)
                            if on_transition is not None:
                                on_transition(conn, claw)
                except sqlite3.OperationalError:
                    raise  # DB bị khoá / hỏng: không phải lỗi của một đơn, dừng cả lượt
                except Exception as exc:
                    conn.execute("ROLLBACK TO refresh_row")
                    del transitions[mark:]
                    failures.append((str(row["conversion_id"]), f"{type(exc).__name__}: {exc}"[:200]))
                    logger.exception("[Wallet] bo qua don %s khi cap nhat so", row["conversion_id"])
                finally:
                    conn.execute("RELEASE refresh_row")
            # PLAN-078: khoản đang giữ cho yêu cầu rút mà không còn đủ điều kiện → yêu cầu sang cần kiểm tra.
            payouts.flag_cancelled_reservations(conn, now)
        return transitions

    def request_amount(self, user_id: int, now: datetime) -> int:
        """Số nút Rút sẽ tạo: toàn bộ số rút được, cắt theo hạn mức còn lại của khách."""
        with self.repo.connect() as conn:
            return payouts.request_amount(conn, user_id, now)

    def balance(self, user_id: int) -> Balance:
        with self.repo.connect() as conn:
            return _balance(conn, user_id)

    def entries(self, user_id: int, limit: int = 5) -> list[sqlite3.Row]:
        with self.repo.connect() as conn:
            return conn.execute(
                """
                SELECT * FROM cashback_entries WHERE telegram_user_id = ?
                ORDER BY COALESCE(purchase_time, created_at) DESC LIMIT ?
                """,
                (user_id, limit),
            ).fetchall()

    # --- Tài khoản nhận tiền -------------------------------------------------

    def bank(self, user_id: int) -> BankAccount | None:
        with self.repo.connect() as conn:
            row = conn.execute("SELECT * FROM bank_accounts WHERE telegram_user_id = ?", (user_id,)).fetchone()
        if row is None or row["bank_code"] not in BANKS:
            return None
        return BankAccount(row["bank_code"], row["account_no"], row["account_name"])

    def save_bank(self, user_id: int, account: BankAccount, now: datetime) -> list[int]:
        """Lưu tài khoản và lịch sử (PLAN-078). Yêu cầu rút còn mở giữ tài khoản đã chụp; tài khoản khác thì
        yêu cầu sang cần kiểm tra. Trả id các yêu cầu bị chuyển. Tài khoản mới luôn UNVERIFIED."""
        with self.repo.connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            old = conn.execute("SELECT * FROM bank_accounts WHERE telegram_user_id = ?", (user_id,)).fetchone()
            previous = None if old is None else payouts.account_sha(old["bank_code"], old["account_no"])
            conn.execute(
                """
                INSERT INTO bank_accounts (telegram_user_id, bank_code, account_no, account_name, updated_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(telegram_user_id) DO UPDATE SET
                    bank_code = excluded.bank_code,
                    account_no = excluded.account_no,
                    account_name = excluded.account_name,
                    updated_at = excluded.updated_at
                """,
                (user_id, account.bank_code, account.account_no, account.account_name, _stamp(now)),
            )
            return payouts.record_bank_change(
                conn, user_id, account.bank_code, account.account_no, account.account_name, previous, now
            )

    def bank_status(self, user_id: int) -> str:
        account = self.bank(user_id)
        if account is None:
            return "NONE"
        with self.repo.connect() as conn:
            return payouts.bank_status(conn, user_id, payouts.account_sha(account.bank_code, account.account_no))

    # --- Rút tiền ------------------------------------------------------------

    def open_request(self, user_id: int) -> sqlite3.Row | None:
        marks = ", ".join("?" for _ in payouts.OPEN)
        with self.repo.connect() as conn:
            return conn.execute(
                f"SELECT * FROM cashback_payouts WHERE telegram_user_id = ? AND status IN ({marks})",
                (user_id, *payouts.OPEN),
            ).fetchone()

    def request_payout(
        self, user_id: int, now: datetime, amount: int | None = None, idempotency_key: str | None = None
    ) -> tuple[sqlite3.Row | None, str]:
        """Tạo yêu cầu rút (mặc định toàn bộ số rút được). Trả (yêu cầu, 'ok' | 'duplicate') hoặc (None, mã lỗi).

        Mọi điều kiện kiểm lại ở đây, trong một transaction: khoá tài chính (locked), ví bật (disabled), tài
        khoản (no_bank), điều khoản chi trả (terms), yêu cầu đang mở (pending_exists), số rút được, hạn mức,
        quỹ có chứng từ và quỹ cũ (fund).
        """
        settings = self.settings()
        if settings.locked_reasons:
            return None, "locked"
        if not settings.enabled:
            return None, "disabled"
        account = self.bank(user_id)
        if account is None:
            return None, "no_bank"
        with self.repo.connect() as conn:
            if not all(item.ok for item in payout_readiness.user_conditions(conn, user_id)):
                return None, "terms"
            limits = payouts.active_limits(conn)
            min_vnd = max(settings.min_withdraw_vnd, 0 if limits is None else limits.min_vnd)
            return payouts.create_request(
                conn, user_id, account, amount, min_vnd, now, idempotency_key, fund_check=self.gate.check_withdrawal
            )

    def payout(self, payout_id: int) -> sqlite3.Row | None:
        with self.repo.connect() as conn:
            return conn.execute("SELECT * FROM cashback_payouts WHERE id = ?", (payout_id,)).fetchone()

    def advance(
        self,
        payout_id: int,
        target: str,
        admin_id: int,
        expected_version: int,
        now: datetime,
        note: str | None = None,
        evidence: str | None = None,
        idempotency_key: str | None = None,
    ) -> tuple[sqlite3.Row | None, str]:
        """Một bước duyệt / chuyển / xác nhận (PLAN-078). Không có đường requested → paid_confirmed.

        Bước đưa tiền ra kiểm lại: khoá tài chính (cũ + PLAN-078), điều khoản chi trả của khách, tài khoản đã
        xác minh, quỹ có chứng từ, hạn mức; bước bắt đầu chuyển kiểm thêm quỹ (payout_gate.payout_headroom).
        """

        def money_out(conn: sqlite3.Connection, row: sqlite3.Row) -> str | None:
            if target in (payouts.SENT, payouts.PAID):
                # Ghi việc đã chuyển / ngân hàng đã xác nhận: không chặn vì backup cũ, hạn mức vừa hạ hay quỹ, để
                # admin không phải bấm «thất bại» (tiền về ví, khách rút lần nữa). Mọi điều kiện đã kiểm ở bước
                # duyệt chi và bắt đầu chuyển.
                return None
            readiness = self.gate.readiness(conn)
            if not readiness.ok:
                return "locked"
            if not all(item.ok for item in payout_readiness.user_conditions(conn, int(row["telegram_user_id"]))):
                return "terms"
            for item in payout_readiness.payout_conditions(conn, row, now):
                if not item.ok:
                    return item.code
            if target == payouts.PROCESSING:
                try:
                    self.gate.check_payout(conn, int(row["amount_vnd"]))
                except PayoutBlocked:
                    return "fund"
            return None

        with self.repo.connect() as conn:
            return payouts.transition(
                conn, payout_id, target, admin_id, expected_version, now, note, evidence, idempotency_key, money_out
            )

    # --- Màn admin -----------------------------------------------------------

    def open_requests(self, limit: int = 10) -> list[sqlite3.Row]:
        with self.repo.connect() as conn:
            return conn.execute(
                """
                SELECT p.*, u.username FROM cashback_payouts p
                LEFT JOIN telegram_users u ON u.telegram_user_id = p.telegram_user_id
                WHERE p.status IN ('requested', 'under_review', 'approved_for_payment', 'processing',
                                   'sent_unconfirmed', 'needs_review')
                ORDER BY p.id LIMIT ?
                """,
                (limit,),
            ).fetchall()

    def members(self, limit: int = 10) -> list[dict]:
        """Khách có đơn khớp bot, xếp theo số rút được rồi số chờ duyệt."""
        with self.repo.connect() as conn:
            rows = conn.execute(
                """
                SELECT e.telegram_user_id, u.username, COUNT(*) AS orders,
                       COALESCE(SUM(CASE WHEN e.status IN ('pending', 'holding') THEN e.cashback_vnd END), 0) AS pending,
                       MAX(COALESCE(e.purchase_time, e.created_at)) AS last_purchase
                FROM cashback_entries e LEFT JOIN telegram_users u ON u.telegram_user_id = e.telegram_user_id
                GROUP BY e.telegram_user_id
                """
            ).fetchall()
            result = []
            for row in rows:
                balance = _balance(conn, int(row["telegram_user_id"]))
                result.append(
                    {
                        "telegram_user_id": int(row["telegram_user_id"]),
                        "username": row["username"],
                        "orders": int(row["orders"]),
                        "balance": balance,
                        "last_purchase": row["last_purchase"],
                    }
                )
        result.sort(key=lambda m: (m["balance"].withdrawable_vnd, m["balance"].pending_vnd), reverse=True)
        return result[:limit]

    def totals(self) -> Balance:
        with self.repo.connect() as conn:
            return _balance(conn, None)


def _clawed(conn: sqlite3.Connection, conversion_id: str) -> tuple[int, int, int]:
    """Các dòng thu hồi của một khoản: (số dòng, tổng tiền hoàn, tổng hoa hồng), hai tổng là số âm."""
    row = conn.execute(
        "SELECT COUNT(*), COALESCE(SUM(cashback_vnd), 0), COALESCE(SUM(commission_vnd), 0) FROM cashback_entries "
        "WHERE instr(conversion_id, ?) = 1",
        (conversion_id + CLAWBACK_TAG,),
    ).fetchone()
    return int(row[0]), int(row[1]), int(row[2])


def _claw_partial(conn: sqlite3.Connection, prev: sqlite3.Row, commission: int, now_text: str) -> Transition | None:
    """Shopee giảm hoa hồng của khoản đã vào ví: thêm dòng thu hồi số âm cho phần chưa trừ. Tăng thì giữ nguyên."""
    old_commission = int(prev["commission_vnd"] or 0)
    if old_commission <= 0 or commission >= old_commission:
        return None
    conversion_id = str(prev["conversion_id"])
    target = int(prev["cashback_vnd"]) * max(0, commission) // old_commission
    count, clawed, clawed_commission = _clawed(conn, conversion_id)
    delta = int(prev["cashback_vnd"]) + clawed - target
    if delta <= 0:
        return None
    claw_id = f"{conversion_id}{CLAWBACK_TAG}{count + 1}"
    conn.execute(
        """
        INSERT INTO cashback_entries (
            conversion_id, telegram_user_id, link_id, order_sn, item_name, commission_vnd, cashback_vnd, fee_vnd,
            tax_vnd, policy_label, status, purchase_time, completed_at, available_at, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, 0, 0, ?, 'available', ?, ?, ?, ?, ?)
        """,
        (claw_id, int(prev["telegram_user_id"]), prev["link_id"], prev["order_sn"], prev["item_name"],
         # Phần hoa hồng giảm THÊM ở lần này (PLAN-261). Trước đây ghi cả mức giảm tính từ đơn gốc, nên giảm hai
         # lần (100 → 80 → 60) thành −20 rồi −40: cộng lại ra 40 thay vì 60 và thưởng người mời bị trừ quá tay.
         commission - old_commission - clawed_commission, -delta, prev["policy_label"], prev["purchase_time"],
         prev["completed_at"],
         now_text, now_text, now_text),
    )
    return Transition(claw_id, int(prev["telegram_user_id"]), None, "clawback", prev["item_name"] or "-", -delta,
                      now_text, prev["purchase_time"])


def _balance(conn: sqlite3.Connection, user_id: int | None) -> Balance:
    where, args = ("WHERE telegram_user_id = ?", (user_id,)) if user_id is not None else ("", ())
    entry = conn.execute(
        f"""
        SELECT COALESCE(SUM(CASE WHEN status IN ('pending', 'holding') THEN cashback_vnd END), 0),
               COALESCE(SUM(CASE WHEN status = 'available' THEN cashback_vnd END), 0)
        FROM cashback_entries {where}
        """,
        args,
    ).fetchone()
    held = conn.execute(
        f"SELECT COALESCE(SUM(CASE WHEN status = 'holding' THEN cashback_vnd END), 0) FROM cashback_entries {where}",
        args,
    ).fetchone()
    # Đang giữ cho yêu cầu rút: mọi trạng thái còn mở (PLAN-078); đã trả: paid_confirmed và 'paid' cũ.
    reserved, paid = payouts.payout_totals(conn, user_id)
    return Balance(int(entry[0]), int(entry[1]), reserved, paid, int(held[0]))
