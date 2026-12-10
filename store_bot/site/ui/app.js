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
  say(channel==='zalo'?'Đã chọn Zalo: bấm nút mua, web chép link món để bạn dán cho bot Zalo':'Đã chọn Telegram: bấm nút mua là mở bot đúng món')});
paint();
window.botChannel=()=>channel;
// Chép chữ: thử Clipboard API, không được thì dùng ô ẩn (trình duyệt cũ / trang không an toàn).
window.copyText=text=>{try{if(navigator.clipboard&&isSecureContext)return navigator.clipboard.writeText(text).then(()=>true,()=>legacy(text))}catch(e){}return Promise.resolve(legacy(text))};
function legacy(text){const t=document.createElement('textarea');t.value=text;t.setAttribute('readonly','');t.style.position='fixed';t.style.opacity='0';document.body.appendChild(t);t.select();let ok=false;try{ok=document.execCommand('copy')}catch(e){}t.remove();return ok}
// Mở bot Zalo kèm link món đã chép: gọi chép ngay trong lúc bấm (trình duyệt chỉ cho chép khi người dùng thao tác).
// Link zalo.me của bot chỉ mở trang giới thiệu (không có nút nhắn tin trên điện thoại, 08/12): không tự chuyển trang
// mà hiện hướng dẫn tìm bot trong Zalo rồi dán; nút «Mở Zalo» vẫn dẫn vào link bot để mở ứng dụng.
const ZALO_NAME='Bot Săn Hoàn Tiền';let zbox;
function zaloBox(){if(zbox)return zbox;zbox=document.createElement('dialog');zbox.className='zbox';
  zbox.innerHTML='<h3><svg class="ic" aria-hidden="true"><use href="#i-check"/></svg><span class="zt"></span></h3><ol>'
    +'<li>Mở Zalo, gõ tìm <b>'+ZALO_NAME+'</b> rồi bấm vào bot</li><li>Trong khung chat với bot, nhấn giữ rồi chọn <b>Dán</b></li>'
    +'<li>Bot trả link mua và số tiền hoàn của món</li></ol><div class="zact"><a class="go" target="_blank" rel="noopener">'
    +'<svg class="ic" aria-hidden="true"><use href="#i-message-circle"/></svg>Mở Zalo</a><button type="button" class="zclose">Đã hiểu</button></div>';
  zbox.querySelector('a').href=B.zalo;zbox.querySelector('.zclose').addEventListener('click',()=>zbox.close());
  zbox.addEventListener('click',e=>{if(e.target===zbox)zbox.close()});document.body.appendChild(zbox);return zbox}
window.openZalo=link=>{const done=link?copyText(link):Promise.resolve(false);
  done.then(ok=>{const box=zaloBox();box.querySelector('.zt').textContent=ok?'Đã chép link món':'Chép link món rồi làm theo';
    if(box.showModal)box.showModal();else location.href=B.zalo})};
document.addEventListener('click',e=>{const a=e.target.closest('a[data-bot]');if(!a||channel!=='zalo'||!B.zalo)return;
  e.preventDefault();openZalo(a.dataset.link)});
})();
// Ô «Xem đánh giá người mua» (chủ bot 10/12/2026): mở lần đầu mới đọc /danh-gia/<shop>/<item>; toggle không nổi bọt nên bắt ở pha capture.
document.addEventListener('toggle',e=>{const d=e.target;if(!d.matches||!d.matches('details.rv')||!d.open||d.hasAttribute('data-done')||d.dataset.busy)return;
  d.dataset.busy='1';const body=d.querySelector('.rv-body');
  fetch(d.dataset.rv,{headers:{'Accept':'text/html'}}).then(r=>r.ok?r.text():Promise.reject(r.status)).then(t=>{body.innerHTML=t;d.setAttribute('data-done','')})
  .catch(()=>{body.innerHTML='<p class="rv-none">Chưa tải được đánh giá, bạn bấm lại sau ít phút nha.</p>'}).finally(()=>{delete d.dataset.busy})},true);
