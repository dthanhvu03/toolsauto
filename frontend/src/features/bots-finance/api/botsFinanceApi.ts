import { getJson, sendJson } from "@/shared/api/http";

/** API dashboard tiền hai bot (PLAN-211, app/features/bots_finance). Đợt 1 chỉ đọc; đợt 2 thêm thao tác. */

export type Period = "7d" | "30d" | "month" | "all";

export type CashbotSummary = {
  period: Period;
  period_label: string;
  since: string;
  money: {
    orders: number; customers: number; gmv: number; commission: number; cashback: number; reserve: number;
    margin: number; cancelled_orders: number; cancelled_commission: number; settled_commission: number;
    ops_cost: number | null; profit: number | null;
  };
  previous: { commission: number; cashback: number; orders: number } | null;
  days: { day: string; commission: number; margin: number; orders: number }[];
  owed: {
    waiting_shopee: number; waiting_hold: number; in_wallet: number; owed_back: number; reserved: number;
    paid: number; open_requests: number;
  };
  fund: { verified: boolean; batches: number; allocatable: number };
  settlements: { period: string; status: string; commission: number | null; payout: number | null;
    received: number | null; customer: number }[];
};

export type StoreTotals = {
  orders: number; revenue: number; cost: number; cash_in: number; adjust: number; expense: number;
  profit: number; net: number;
};

export type StoreSummary = {
  days: number | null; from: string; to: string; total: StoreTotals; previous: StoreTotals | null;
  top: { name: string; sold: number; revenue: number; profit: number }[];
  balances: number; capital: number; capital_used: number; waiting_orders: number; waiting_cost: number;
};

export type Summary = {
  period: Period; periods: Record<Period, string>;
  cashbot: CashbotSummary | null; store: StoreSummary | null; errors: string[];
};

export type Txn = {
  at: string | null; bot: "cashbot" | "store"; dir: "in" | "out"; kind: string; label: string;
  amount: number; party: string; ref: string;
};

export type Txns = {
  days: number; total: number; totals: { in: number; out: number }; page: number; pages: number;
  rows: Txn[]; errors: string[];
};

export type Wallet = {
  user_id: number; label: string; channel: string; joined: string | null; last_active: string | null;
  links: number; orders: number; completed: number; cancelled: number; gmv: number; commission: number;
  cashback: number; margin: number; wallet: number; requested: number; paid: number; open_tickets: number;
  blocked: boolean; segment: string; flags: string[];
};

export type WalletTotals = { wallet: number; cashback: number; commission: number; margin: number; requested: number; paid: number };

export type Wallets = { total: number; totals: WalletTotals; page: number; pages: number; rows: Wallet[] };

export type Payout = {
  id: number; user_id: number; name: string; amount: number; status: string; status_label: string; open: boolean;
  bank: string; account_name: string; created_at: string | null; decided_at: string | null;
};

export type WalletDetail = {
  customer: Wallet; bank: string | null; bank_state: string;
  entries: { order: string; item: string | null; commission: number; cashback: number; status: string; label: string;
    purchase_time: string | null; available_at: string | null }[];
  payouts: Payout[];
  timeline: { at: string | null; kind: string; text: string }[];
};

export type Payouts = {
  rows: Payout[];
  groups: { status: string; label: string; count: number; amount: number; open: boolean }[];
};

export type Threshold = { key: string; label: string; unit: string; value: number; default: number; low: number; high: number };
export type PolicyChange =
  | { type: "share"; bps: number; when: "now" | "tomorrow" }
  | { type: "tier"; tier: string; bps: number }
  | { type: "threshold"; key: string; value: number }
  | { type: "reserve"; account_kind: string; fee_bps: number; tax_bps: number; when: "now" | "tomorrow" }
  | { type: "cancel"; policy_kind: "share" | "reserve"; policy_id: number };
export type PolicyPreview = {
  sample_vnd: number; recent_links: number; recent_commission: number;
  rows: { code: string; label: string; before_bps: number; after_bps: number; capped: boolean; sample_before: number;
    sample_after: number; recent_before: number; recent_after: number }[];
  reserve_counts: boolean;
};

export type Policy = {
  thresholds: Threshold[];
  reserve: { fee_bps: number; tax_reserve_bps: number; account_kind: string | null; policy_id: number | null; effective_at: string | null };
  account_kinds: Record<string, string>;
  max_reserve_bps: number;
  upcoming_reserves: { id: number; fee_bps: number; tax_reserve_bps: number; account_kind: string | null; effective_at: string | null }[];
  upcoming_shares: { id: number; share_bps: number; effective_at: string | null }[];
  pricing_version: string; label: string; share_bps: number; fee_bps: number; tax_reserve_bps: number;
  membership_enabled: boolean;
  ranks: { code: string; label: string; rate_bps: number; applied_bps: number; members: number; per_100k: number }[];
  share_history: { id: number; share_bps: number; effective_at: string | null; created_at: string | null }[];
  reserve_history: { id: number; account_kind: string; fee_bps: number; tax_reserve_bps: number; effective_at: string | null }[];
};

export type StoreDetail = {
  stats: Record<string, number>;
  products: { id: number; name: string; price: number; cost: number | null; stock: number | null; active: boolean;
    available: boolean; margin: number | null }[];
  orders: { id: number; user_id: number; product: string; quantity: number; total: number; refunded: number;
    status: string; source: string; cost: number | null; admin: boolean; created_at: string }[];
  topups: { id: number; user_id: number; amount: number; credited: number | null; status: string;
    created_at: string; resolved_at: string | null }[];
};

export type CommissionList = "alert" | "pending" | "seen" | "changed" | "approved" | "rejected";

export type CommissionRow = {
  id: string; order: string | null; item: string; platform: string; user_id: number | null; user: string;
  purchased_at: string | null; gmv: number | null; first_commission: number | null; commission: number | null;
  cashback: number | null; owner: number | null; entry_status: string | null; validation: string | null;
  validation_label: string; reason: string; settled: boolean; fraud: boolean; review: string;
  reviewed_at: string | null; can_ack: boolean; needs_ack: boolean;
};

export type Commissions = {
  list: CommissionList; labels: Record<CommissionList, string>;
  counts: Record<CommissionList | "total", number>; rows: CommissionRow[];
};

export type CommissionDetail = CommissionRow & {
  sub_id: string | null; order_status: string | null; synced_at: string | null; fee: number | null; tax: number | null;
  changes: { field: string; old: string | null; new: string | null; significant: boolean; at: string | null }[];
};

export type OpenPayout = {
  id: number; version: number; user_id: number; name: string; amount: number; status: string; status_label: string;
  created_at: string; bank: string; account_name: string; transfer_note: string | null;
  conditions: { code: string; label: string; ok: boolean }[]; verified: boolean; blocking: string[];
  can_pay: boolean; can_reject: boolean;
};
export type OpenPayouts = { locked: string[]; rows: OpenPayout[]; total: number };
export type Transfer = {
  id: number; bank_code: string; bank_name: string; account_no: string; account_name: string; amount: number;
  note: string | null; qr: boolean;
};
export type SettlementPeriod = {
  batch_id: number; period: string; status: string; status_label: string; matched: boolean; payment_ref: string | null;
  commission: number | null; fee: number | null; tax: number | null; payout: number | null; received: number | null;
  bot_commission: number; own_commission: number; customer: number; owner: number | null; confirm_amount: number | null;
};
export type SettlementAdjustment = { id: number; order: string; old: number; new: number; delta: number; detected_at: string };
export type SettlementOverview = {
  periods: SettlementPeriod[]; adjustments: SettlementAdjustment[];
  history: { at: string; action: string; batch_id: number | null; actor: string }[];
};
export type SettlementDetail = {
  batch_id: number; period: string; status: string; status_label: string; payment_ref: string | null; reversed: boolean;
  rows: [string, number | null][]; split: [string, number | null][]; customer: number | null; owner: number | null;
  discrepancies: { label: string; amount: number | null; detail: string }[];
  items: { order: string; kind: string; is_bot: boolean; user_id: number | null; approved: number | null; settled: number | null;
    adjustment: number | null; match: string; match_label: string }[];
  evidence: { id: number; kind: string; ref: string; source: string; verification: string; recorded_at: string; viewed: boolean; viewed_at: string | null }[];
};
export type SettlementChange = { type: "bank"; batch_id: number; amount: number } | { type: "adjust"; adjustment_id: number };
export type StoreMarkup = { code: string; kind: "pct" | "vnd"; value: number; label: string };
export type StoreProduct = {
  id: number; name: string; price: number; cost: number | null; active: boolean; available: boolean; fatcat: boolean;
  margin: number | null; base: number | null; own: StoreMarkup | null; sold: number; revenue: number;
};
export type StoreProducts = { global: StoreMarkup; presets: StoreMarkup[]; products: StoreProduct[] };
export type MarkupPreview = {
  rows: { id: number; name: string; cost: number; base: number; price: number; new_price: number; own: StoreMarkup | null; sold: number }[];
  changed: number; projection: { sold: number; revenue: number; profit: number; new_revenue: number; new_profit: number };
};
export type StoreTopup = { id: number; code: string; amount: number; user_id: number; user: string; created_at: string;
  product_id: number | null; quantity: number | null };
export type StoreCustomer = { user_id: number; label: string; balance: number };
export type StoreChange = { type: "topup" | "topup_cancel"; id: number } | { type: "adjust"; user_id: number; delta: number; note: string };
export type TicketRow = { id: number; user_id: number; username: string | null; category: string; status: string;
  status_label: string; message: string; resolution: string | null; created_at: string; updated_at: string };
export type SupportList = { groups: { key: string; label: string; count: number }[]; tickets: TicketRow[] };
export type TicketDetail = TicketRow & {
  facts: string[]; history: { at: string; actor: string; action: string; change: string; note: string | null }[];
  targets: { status: string; label: string; needs_reason: boolean }[]; can_reply: boolean;
};
export type EngageSwitch = "deals" | "deals_infer" | "deals_xtra_note" | "deals_saving_rank" | "sale" | "nudge" | "price_drop"
  | "watchlist" | "voucher" | "voucher_customers";
export type SaleSlot = { id: string; label: string; tier: string; stage: string; at: string; status: string; status_label: string;
  can_change: boolean; text: string };
export type DealItem = { item_id: number; category: string; name: string; price: number | null; usual: number | null;
  drop_pct: number | null; rating: number | null; cashback: number | null; removed: boolean };
export type Engage = {
  switches: Record<EngageSwitch, boolean>;
  deals: { subscribers: number; inferred: number; per_category: { label: string; count: number }[]; scan: string;
    sent_today: number; sent_people: number; items: DealItem[] };
  sale: { recipients: number; dormant: number; dormant_opener: string; nudge: { total: number; sent: number }; price_drop: string;
    watch: { items: number; sent: number }; voucher: { bound: boolean; on: number; posts: number; sent: number }; slots: SaleSlot[] };
  announcements: { key: string; title: string; text: string; buttons: string[]; sent: number; waiting: number; telegram: number; zalo: number }[];
};
export type BatchItem = { id: number; version: number; ref?: string; verify?: boolean; reason?: string };
export type Batch = {
  id: number; kind: "pay" | "reject" | "policy" | "settlement" | "store"; kind_label: string; status: string; status_label: string;
  items: { id: number; amount: number; who?: string; bank?: string; ref?: string; reason?: string; label?: string }[];
  total: number; created_at: string; expires_at: string; decided_at: string | null;
  results: { id: number; amount: number; ok: boolean; note: string; label?: string }[];
};

const q = (params: Record<string, string | number | boolean>) =>
  new URLSearchParams(Object.entries(params).map(([k, v]) => [k, String(v)])).toString();

export const fetchSummary = (period: Period) => getJson<Summary>(`/bots/api/summary?${q({ period })}`);
export const fetchTxns = (p: { days: number; bot: string; direction: string; page: number }) =>
  getJson<Txns>(`/bots/api/transactions?${q(p)}`);
export const fetchWallets = (p: { q: string; sort: string; only_money: boolean; page: number }) =>
  getJson<Wallets>(`/bots/api/wallets?${q(p)}`);
export const fetchWallet = (id: number) => getJson<WalletDetail>(`/bots/api/wallets/${id}`);
export const fetchPayouts = () => getJson<Payouts>("/bots/api/payouts");
export const fetchPolicy = () => getJson<Policy>("/bots/api/policy");
export const fetchStore = () => getJson<StoreDetail>("/bots/api/store");
export const fetchCommissions = (p: { list: CommissionList; q: string }) =>
  getJson<Commissions>(`/bots/api/commissions?${q(p)}`);
export const fetchCommission = (id: string) => getJson<CommissionDetail>(`/bots/api/commissions/${encodeURIComponent(id)}`);
export const reviewCommissions = (ids: string[]) =>
  sendJson<{ done: string[]; skipped: string[] }>("/bots/api/commissions/review", "POST", { ids });
export const fetchOpenPayouts = () => getJson<OpenPayouts>("/bots/api/payouts/open");
export const fetchTransfer = (id: number) => getJson<Transfer>(`/bots/api/payouts/${id}/transfer`);
export const qrUrl = (id: number, v: number) => `/bots/api/payouts/${id}/qr.png?v=${v}`;
export const createBatch = (kind: "pay" | "reject", items: BatchItem[]) =>
  sendJson<{ id: number; items: number; total: number; expires_at: string }>("/bots/api/batches", "POST", { kind, items });
export const fetchBatch = (id: number) => getJson<Batch>(`/bots/api/batches/${id}`);
export const fetchBatches = () => getJson<{ rows: Batch[] }>("/bots/api/batches");
export const previewPolicy = (body: { share_bps: number | null; tiers: Record<string, number>; fee_bps: number | null; tax_bps: number | null }) =>
  sendJson<PolicyPreview>("/bots/api/policy/preview", "POST", body);
export const createPolicyBatch = (changes: PolicyChange[]) =>
  sendJson<{ id: number; items: number; total: number; expires_at: string }>("/bots/api/policy/batch", "POST", { changes });
export const fetchSettlement = () => getJson<SettlementOverview>("/bots/api/settlement");
export const fetchSettlementDetail = (id: number) => getJson<SettlementDetail>(`/bots/api/settlement/${id}`);
export const reconcileSettlement = (id: number) =>
  sendJson<{ status: string; status_label: string }>(`/bots/api/settlement/${id}/reconcile`, "POST", {});
export const markEvidenceSeen = (id: number) => sendJson<{ ok: boolean }>(`/bots/api/settlement/evidence/${id}/seen`, "POST", {});
export const createSettlementBatch = (changes: SettlementChange[]) =>
  sendJson<{ id: number; items: number; total: number; expires_at: string }>("/bots/api/settlement/batch", "POST", { changes });
export const fetchStoreProducts = () => getJson<StoreProducts>("/bots/api/store/products");
export const previewMarkup = (body: { product_id: number | null; code: string }) =>
  sendJson<MarkupPreview>("/bots/api/store/markup/preview", "POST", body);
export const applyMarkup = (body: { product_id: number | null; code: string }) =>
  sendJson<{ changed: number }>("/bots/api/store/markup", "POST", body);
export const setProductActive = (id: number, active: boolean) =>
  sendJson<{ id: number; active: boolean }>(`/bots/api/store/products/${id}/active`, "POST", { active });
export const fetchStoreMoney = () => getJson<{ topups: StoreTopup[]; batches: Batch[] }>("/bots/api/store/money");
export const findStoreCustomer = (q: string) => getJson<StoreCustomer>(`/bots/api/store/customer?${new URLSearchParams({ q })}`);
export const createStoreBatch = (changes: StoreChange[]) =>
  sendJson<{ id: number; items: number; total: number; expires_at: string }>("/bots/api/store/batch", "POST", { changes });
export const fetchStoreBatch = (id: number) => getJson<Batch>(`/bots/api/store/batch/${id}`);
export const fetchSupport = (group: string) => getJson<SupportList>(`/bots/api/support?${q({ group })}`);
export const fetchTicket = (id: number) => getJson<TicketDetail>(`/bots/api/support/${id}`);
export const setTicketStatus = (id: number, status: string, note: string) =>
  sendJson<TicketDetail>(`/bots/api/support/${id}/status`, "POST", { status, note });
export const replyTicket = (id: number, text: string) => sendJson<TicketDetail>(`/bots/api/support/${id}/reply`, "POST", { text });
export const fetchEngage = () => getJson<Engage>("/bots/api/engage");
export const setEngageSwitch = (key: EngageSwitch, on: boolean) =>
  sendJson<{ key: string; on: boolean }>(`/bots/api/engage/switch/${key}`, "POST", { on });
export const setDealItem = (id: number, on: boolean) => sendJson<{ item_id: number; on: boolean }>(`/bots/api/engage/deals/${id}`, "POST", { on });
export const setSaleSlot = (id: string, action: "approve" | "skip" | "undo") =>
  sendJson<{ id: string; status: string }>(`/bots/api/engage/sale/${encodeURIComponent(id)}`, "POST", { action });
export const sendAnnouncement = (key: string) => sendJson<{ queued: number; total: number }>(`/bots/api/engage/announce/${key}`, "POST", {});
