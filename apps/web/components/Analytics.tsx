"use client";
// GA4 (PLAN-216 / 219, làm lại ở PLAN-244): page_view mỗi lần đổi trang + bộ nghe chung cho hành động của khách.
//   voucher_get                 bấm nút có data-voucher (lưu mã)        marketplace_outbound_click  bấm ra Shopee / TikTok
//   buy_via_bot                 bấm mở bot Telegram / Zalo              link_paste                  link món vào ô (dán, nút Dán, gợi ý bàn phím)
//                               nút AI Store (data-ai, PLAN-260) kèm item_id, item_category, price_vnd, stock_status, cta_type
//                               (đường dẫn trang đã có ở source_page; gtag nuốt tên page_path); phiên có UTM thì link bot
//                               mang mã nguồn (`withCampaign`)
//   gu_pick                     chọn một gu (PLAN-245)
//   check_click                 gửi ô Kiểm tra / Tìm voucher            search_submit               gửi ô tìm kiếm / bấm từ khoá gợi ý
//                               nút mua món (data-item, PLAN-277) kèm item_id, price_vnd, cta_type; cashback_open cũng vậy
// Sự kiện khác (voucher_view, voucher_copy, cashback_*, search_no_result) gửi ở đúng component làm việc đó.
import Script from "next/script";
import { isLink } from "@/lib/link";
import { usePathname, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef } from "react";
import { campaign, cleanUrl, gaReady, marketIn, marketOf, pageView, searchTerm, startGa, track, withCampaign, type AiTag,
  readTag, type VoucherTag } from "@/lib/track";

function botOf(href: string): { channel: string; bot: string } | null {
  try {
    const u = new URL(href);
    if (u.hostname === "t.me") return { channel: "telegram", bot: u.pathname.split("/")[1] ?? "" };
    if (/(^|\.)zalo\.me$/.test(u.hostname)) return { channel: "zalo", bot: "zalo" };
  } catch { /* không phải link */ }
  return null;
}

function onClick(e: MouseEvent) {
  if (e.type === "auxclick" && e.button !== 1) return;
  const a = (e.target as Element | null)?.closest?.("a[href]") as HTMLAnchorElement | null;
  if (!a) return;
  if (a.dataset.search) { track("search_submit", { search_term: searchTerm(a.dataset.search), method: "suggestion" }); return; }
  if (a.dataset.gu) { track("gu_pick", { gu: a.dataset.gu }); return; }
  if (a.dataset.cashback) return; // mở tờ «Mua có hoàn», CashbackSheet tự ghi
  const bot = botOf(a.href);
  if (bot) {
    const ai = a.dataset.ai ? JSON.parse(a.dataset.ai) as AiTag : null;
    if (ai) a.href = withCampaign(a.href); // trình duyệt mở link sau bộ nghe này: bot nhận đúng mã nguồn
    track("buy_via_bot", { ...bot, destination_type: "bot", ...ai });
    return;
  }
  const dest = a.dataset.dest;
  // Link có hoàn của TikTok có thể đi qua tên miền trung gian: vẫn là bấm ra sàn.
  const market = marketOf(a.href) || (dest === "cashback_link" ? "tiktok" : "");
  if (!market) return;
  const tag = a.dataset.voucher ? JSON.parse(a.dataset.voucher) as VoucherTag : null;
  if (tag) track("voucher_get", { ...tag, marketplace: market });
  track("marketplace_outbound_click", { marketplace: market, destination_type: tag ? "voucher" : dest ?? "product",
    ...(tag ? { voucher_id: tag.voucher_id } : {}), ...readTag(a.dataset.item) });
}

function onSubmit(e: SubmitEvent) {
  const form = e.target as HTMLFormElement;
  const path = new URL(form.action, location.href).pathname;
  const text = (name: string) => String(new FormData(form).get(name) ?? "");
  if (path === "/kiem-tra") track("check_click", { marketplace: marketIn(text("link")) || "unknown", intent: form.dataset.intent ?? "cashback" });
  // Dán link vào ô chung là kiểm tra món, không phải tìm theo chữ.
  else if (path === "/tim-kiem" && isLink(text("q"))) track("check_click", { marketplace: marketIn(text("q")) || "unknown", intent: "cashback" });
  else if (path === "/tim-kiem") track("search_submit", { search_term: searchTerm(text("q")), method: "form" });
}

// Ô nhận nguyên một link trong một lần nhập = dán (phím dán, nút «Dán», gợi ý bàn phím Android); gõ tay từng chữ không tính.
const before = new WeakMap<HTMLInputElement, string>();
function onInput(e: Event) {
  const input = e.target;
  if (!(input instanceof HTMLInputElement)) return;
  const old = before.get(input) ?? "", now = input.value;
  before.set(input, now);
  const market = marketIn(now);
  if (market && now !== old && now.length - old.length >= 10) track("link_paste", { marketplace: market });
}

function PageViews({ id }: { id: string }) {
  const path = usePathname();
  const query = useSearchParams().toString();
  const last = useRef("");
  useEffect(() => {
    startGa(id);
    campaign(); // nhớ nguồn khách của phiên ngay ở trang vào
    const here = cleanUrl(location.href);
    if (!last.current) { last.current = here; return; } // lượt đầu do gaReady gửi
    if (last.current === here) return; // chỉ đổi tham số không gửi GA (link món): không đếm thêm lượt xem
    const from = last.current;
    last.current = here;
    pageView(id, from);
  }, [path, query, id]);
  return null;
}

export function Analytics({ id }: { id: string }) {
  const on = /^G-[A-Z0-9]{4,16}$/.test(id);
  useEffect(() => {
    if (!on) return;
    const list: [string, (e: never) => void][] = [["click", onClick], ["auxclick", onClick], ["submit", onSubmit], ["input", onInput]];
    list.forEach(([n, f]) => addEventListener(n, f as EventListener, true));
    return () => list.forEach(([n, f]) => removeEventListener(n, f as EventListener, true));
  }, [on]);
  if (!on) return null;
  return (
    <>
      <Suspense fallback={null}><PageViews id={id} /></Suspense>
      {/* Tải gtag.js lúc trình duyệt rảnh (sau khi trang hiện): sự kiện vẫn xếp hàng trong dataLayer, không mất. */}
      <Script src={`https://www.googletagmanager.com/gtag/js?id=${id}`} strategy="lazyOnload" onLoad={() => gaReady(id)} />
    </>
  );
}
