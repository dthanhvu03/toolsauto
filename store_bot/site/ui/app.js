// JS dùng chung các trang công khai (PLAN-205, PLAN-207): sáng/tối, bộ lọc tự ẩn khi cuộn, đếm ngược [data-until],
// ảnh hiện mờ dần, tải lại tab cũ, chọn kênh bot Telegram / Zalo.
(function(){
const root=document.documentElement,theme=document.getElementById('theme'),tools=document.querySelector('.tools');
if(theme)theme.addEventListener('click',()=>{const t=root.dataset.theme==='dark'?'light':'dark';root.dataset.theme=t;try{localStorage.setItem('deal-theme',t)}catch(e){}});
// Mốc đo một lần lúc tải: offsetTop của phần tử sticky đổi theo vị trí đang dính.
const dock=tools?tools.getBoundingClientRect().top+scrollY:0;let last=scrollY,ticking=false;
function onScroll(){ticking=false;const y=scrollY,d=y-last;if(Math.abs(d)<6)return;
  const hide=d>0&&y>dock+160;
  if(tools){tools.classList.toggle('away',hide);tools.classList.toggle('lift',!hide&&y>dock)}last=y}
addEventListener('scroll',()=>{if(!ticking){ticking=true;requestAnimationFrame(onScroll)}},{passive:true});
window.showTools=()=>{if(tools)tools.classList.remove('away')};
const show=i=>{if(i.complete&&i.naturalWidth)i.classList.add('ok')};
document.querySelectorAll('.pic img').forEach(show);
document.addEventListener('load',e=>{if(e.target.tagName==='IMG')e.target.classList.add('ok')},true);
const clocks=[...document.querySelectorAll('[data-until]')];
function tick(){const now=Date.now()/1000;for(const el of clocks){const left=Math.max(0,Math.floor(+el.dataset.until-now));
  el.textContent=[left/3600,left%3600/60,left%60].map(v=>String(Math.floor(v)).padStart(2,'0')).join(':')}}
if(clocks.length){tick();setInterval(tick,1000)}
// Tab để mở lâu rồi quay lại: quá 10 phút thì tải lại để thấy giá / khung giờ mới (máy chủ lấy dữ liệu mới 10–15 phút một lần).
const opened=Date.now(),STALE=10*60*1000,fresh=()=>{if(document.visibilityState==='visible'&&Date.now()-opened>STALE)location.reload()};
document.addEventListener('visibilitychange',fresh);
addEventListener('pageshow',e=>{if(e.persisted)fresh()});

// Thông báo nhỏ dưới màn hình.
const toast=document.getElementById('toast');
window.say=(text,ms)=>{if(!toast)return;toast.textContent=text;toast.hidden=false;clearTimeout(say.t);say.t=setTimeout(()=>toast.hidden=true,ms||2800)};

// Kênh nhận link (PLAN-207). Mẫu link bot do máy chủ gửi (cashback_bot/start_links.py): JS chỉ điền số, không tự ghép mã.
// Telegram nhận mã món trong link (?start=…); Zalo không nhận tham số nên chép link món rồi mở bot Zalo để khách dán.
const B=JSON.parse((document.getElementById('bot-links')||{}).textContent||'{}');
window.BOT=B;
let channel='telegram';try{channel=localStorage.getItem('bot-channel')==='zalo'&&B.zalo?'zalo':'telegram'}catch(e){}
const radios=[...document.querySelectorAll('.channel [data-ch]')];
function paint(){for(const r of radios)r.setAttribute('aria-checked',String(r.dataset.ch===channel))}
for(const r of radios)r.addEventListener('click',()=>{channel=r.dataset.ch;try{localStorage.setItem('bot-channel',channel)}catch(e){}paint();
  say(channel==='zalo'?'Đã chọn Zalo: bấm nút mua, web chép link món rồi mở bot Zalo để bạn dán vào':'Đã chọn Telegram: bấm nút mua là mở bot đúng món')});
paint();
window.botChannel=()=>channel;
// Chép chữ: thử Clipboard API, không được thì dùng ô ẩn (trình duyệt cũ / trang không an toàn).
window.copyText=text=>{try{if(navigator.clipboard&&isSecureContext)return navigator.clipboard.writeText(text).then(()=>true,()=>legacy(text))}catch(e){}return Promise.resolve(legacy(text))};
function legacy(text){const t=document.createElement('textarea');t.value=text;t.setAttribute('readonly','');t.style.position='fixed';t.style.opacity='0';document.body.appendChild(t);t.select();let ok=false;try{ok=document.execCommand('copy')}catch(e){}t.remove();return ok}
// Mở bot Zalo kèm link món đã chép: gọi chép ngay trong lúc bấm (trình duyệt chỉ cho chép khi người dùng thao tác).
window.openZalo=link=>{const done=link?copyText(link):Promise.resolve(false);
  done.then(ok=>{say(ok?'Đã chép link món. Trong Zalo, dán vào khung chat để bot báo số hoàn và gửi link mua':'Mở bot Zalo, rồi dán link món vào khung chat',4200);
    setTimeout(()=>{location.href=B.zalo},ok?1100:400)})};
document.addEventListener('click',e=>{const a=e.target.closest('a[data-bot]');if(!a||channel!=='zalo'||!B.zalo)return;
  e.preventDefault();openZalo(a.dataset.link)});
})();
