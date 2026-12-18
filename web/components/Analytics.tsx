"use client";
// GA4 như web Python (PLAN-216 / PLAN-219): page_view mỗi lần đổi trang (Next chuyển trang không tải lại),
// bấm sang sàn (chỉ tên sàn, không URL / tham số affiliate), phễu: dán link, kiểm tra, mua qua bot, lấy mã.
import Script from "next/script";
import { usePathname, useSearchParams } from "next/navigation";
import { Suspense, useEffect, useRef } from "react";

declare global { interface Window { dataLayer?: unknown[]; gtag?: (...a: unknown[]) => void } }

const EVENTS = `(()=>{const market=a=>{let u;try{u=new URL(a.href,location.href)}catch(e){return''}const h=u.hostname.toLowerCase();
if(h==='shopee.vn'||h.endsWith('.shopee.vn')||h==='shope.ee')return'shopee';
if(h==='tiktok.com'||h.endsWith('.tiktok.com'))return'tiktok';
return u.origin===location.origin&&u.pathname.startsWith('/tiktok/mua/')?'tiktok':''};
const bot=a=>{try{const u=new URL(a.href,location.href);return u.hostname==='t.me'?'telegram':u.hostname.endsWith('zalo.me')?'zalo':''}catch(e){return''}};
let pasted=false;const paste=()=>{if(!pasted){pasted=true;gtag('event','link_paste',{channel:'telegram'})}};
const click=e=>{if(e.type==='auxclick'&&e.button!==1)return;const t=e.target;if(!t||!t.closest)return;
const a=t.closest('a[href]');if(a){const m=market(a);if(m)gtag('event','marketplace_outbound_click',{marketplace:m});
const b=bot(a);if(b)gtag('event','buy_via_bot',{channel:b});return}
const q=t.closest('.mgq');if(q){gtag('event','voucher_get',{channel:q.classList.contains('ig')?'instagram':'facebook'});return}
if(t.closest('form[action="/kiem-tra"] button[type=submit]'))gtag('event','check_click',{channel:'telegram'})};
addEventListener('click',click,true);addEventListener('auxclick',click,true);
addEventListener('paste',e=>{const t=e.target;if(t&&t.tagName==='INPUT')paste()},true)})();`;

function PageViews({ id }: { id: string }) {
  const path = usePathname();
  const query = useSearchParams().toString();
  const first = useRef(true);
  useEffect(() => {
    // Lượt đầu do gtag('config') gửi; từ lượt chuyển trang sau mới gửi tay.
    if (first.current) { first.current = false; return; }
    window.gtag?.("event", "page_view", { page_location: location.href, page_title: document.title, send_to: id });
  }, [path, query, id]);
  return null;
}

export function Analytics({ id }: { id: string }) {
  if (!/^G-[A-Z0-9]{4,16}$/.test(id)) return null;
  return (
    <>
      <Script id="ga-init" strategy="afterInteractive">{`window.dataLayer=window.dataLayer||[];function gtag(){dataLayer.push(arguments)}window.gtag=gtag;gtag('js',new Date());gtag('config','${id}');${EVENTS}`}</Script>
      {/* Tải gtag.js lúc trình duyệt rảnh (sau khi trang hiện): sự kiện vẫn xếp hàng trong dataLayer, không mất. */}
      <Script src={`https://www.googletagmanager.com/gtag/js?id=${id}`} strategy="lazyOnload" />
      <Suspense fallback={null}><PageViews id={id} /></Suspense>
    </>
  );
}
