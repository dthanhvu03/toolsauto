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
// Nguồn khách (PLAN-223): link vào web có utm_source / utm_campaign / utm_content thì nhớ 30 ngày và nối vào link mở bot
// sau hai gạch dưới: nguồn, chiến dịch, nội dung (cashback_bot/attribution.py). Máy chủ bản cũ không gửi B.src thì không nối.
const SRC='bot-src',SEP='_'.repeat(B.src||2),tidy=(v,n)=>(v||'').toLowerCase().replace(/[^a-z0-9]/g,'').slice(0,n);
try{const q=new URLSearchParams(location.search),s=tidy(q.get('utm_source'),12);
  if(s)localStorage.setItem(SRC,JSON.stringify({t:Date.now(),v:[s,tidy(q.get('utm_campaign'),16),tidy(q.get('utm_content'),12)]}))}catch(e){}
window.withSource=href=>{if(!B.src||!B.web||!href||!href.startsWith(B.web.split('?')[0]+'?start=')||href.includes(SEP))return href;
  let d;try{d=JSON.parse(localStorage.getItem(SRC)||'null')}catch(e){}if(!d||Date.now()-d.t>2592e6)return href;
  const code=href.split('?start=')[1];  // Telegram giới hạn 64 ký tự: dài quá thì bỏ nội dung, rồi bỏ chiến dịch
  for(let n=3;n>0;n--){const s=code+SEP+d.v.slice(0,n).filter(Boolean).join('_');if(s.length<=64)return href.split('?start=')[0]+'?start='+s}return href};
for(const ev of['pointerdown','click','auxclick'])document.addEventListener(ev,e=>{const a=e.target.closest&&e.target.closest('a[href]');
  if(a){const to=withSource(a.href);if(to!==a.href)a.href=to}},true);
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
// Bảng «Đánh giá người mua» (PLAN-213, phương án A chủ bot chọn 10/12/2026): bấm dòng sao trên thẻ → bảng trượt từ dưới
// lên, đầu bảng là tên / ảnh / giá của thẻ, đáy bảng là nút mua của chính thẻ đó. Ruột dựng sẵn (<template class=rv-pre>)
// hoặc đọc /danh-gia/<shop>/<item> lần đầu bấm.
let rvBox;const rvSeen={};
function rvSheet(){if(rvBox)return rvBox;rvBox=document.createElement('dialog');rvBox.className='rv-sheet';rvBox.setAttribute('aria-labelledby','rv-name');
  rvBox.innerHTML='<span class="rv-grip" aria-hidden="true"></span><div class="rv-top"><span class="rv-pic"></span><div class="rv-id"><p class="rv-name" id="rv-name"></p><p class="rv-price"></p></div><button class="rv-close" type="button" aria-label="Đóng"><svg class="ic" aria-hidden="true"><use href="#i-x"/></svg></button></div><div class="rv-main" aria-live="polite"></div><div class="rv-foot"></div>';
  rvBox.querySelector('.rv-close').addEventListener('click',()=>rvBox.close());
  rvBox.addEventListener('click',e=>{if(e.target===rvBox)rvBox.close()});document.body.appendChild(rvBox);return rvBox}
document.addEventListener('click',e=>{const b=e.target.closest('.rv-open');if(!b)return;e.preventDefault();
  const box=b.closest('.card,.oi')||b.parentNode,d=rvSheet(),main=d.querySelector('.rv-main');
  const name=box.querySelector('h3,.oi-name'),price=box.querySelector('.prices strong,.oi-meta b'),img=box.querySelector('.pic img,.oi-pic img'),cta=box.querySelector('.cta');
  d.querySelector('.rv-name').textContent=name?name.textContent.trim():'';d.querySelector('.rv-price').textContent=price?price.textContent.trim():'';
  const pic=d.querySelector('.rv-pic');pic.textContent='';if(img){const i=img.cloneNode();i.loading='eager';pic.appendChild(i)}
  const foot=d.querySelector('.rv-foot');foot.textContent='';if(cta)foot.appendChild(cta.cloneNode(true));foot.hidden=!cta;
  const pre=b.nextElementSibling&&b.nextElementSibling.matches('template.rv-pre')?b.nextElementSibling:null,url=b.dataset.rv||'';d.dataset.want=url;
  if(pre)main.innerHTML=pre.innerHTML;else if(rvSeen[url])main.innerHTML=rvSeen[url];
  else{main.innerHTML='<p class="rv-wait">Đang tải đánh giá…</p>';
    fetch(url,{headers:{'Accept':'text/html'}}).then(r=>r.ok?r.text():Promise.reject(r.status)).then(t=>{rvSeen[url]=t;if(d.dataset.want===url)main.innerHTML=t})
    .catch(()=>{if(d.dataset.want===url)main.innerHTML='<p class="rv-none">Chưa tải được đánh giá, bạn thử lại sau ít phút nha.</p>'})}
  main.scrollTop=0;if(!d.open)d.showModal()});
// Mã giảm Facebook / Instagram ngay trên web (PLAN-214, chủ bot 10/12/2026): dùng chung ô dán đầu trang (#link);
// link KHÔNG hoàn tiền, muốn hoàn thì lấy link qua bot Telegram. Chống spam ở máy chủ (/ma-giam); ở đây chỉ chặn bấm dồn khi đang chờ.
(()=>{const box=document.getElementById('mg');if(!box)return;
const own=box.querySelector('.mg-link'),input=own||document.getElementById('link'),hint=document.getElementById('mg-hint'),out=document.getElementById('mg-out'),hp=document.getElementById('mg-hp');
const btns=[...box.querySelectorAll('[data-kenh]')],NAME={fb:'Facebook',ig:'Instagram'};
const MSG={bad_link:'Chưa nhận ra link món Shopee. Trong app Shopee, mở món → Chia sẻ → Sao chép liên kết rồi dán vào ô phía trên.',
  limit:'Bạn lấy mã hơi nhanh, đợi vài phút rồi thử lại nha.',busy:'Đang đông, thử lại sau vài giây nha.',
  full:'Hôm nay web đã hết lượt tạo mã. Lấy mã qua bot Telegram nha, còn được hoàn tiền.',
  off:'Web tạm chưa gắn được mã. Lấy mã qua bot Telegram nha, còn được hoàn tiền.',fail:'Chưa tạo được link, bạn thử lại nha.',
  cf:'Bạn bấm hơi nhanh nên mạng tạm chặn. Đợi khoảng 1 phút rồi bấm lại, không cần tải lại trang.',slow:'Shopee phản hồi chậm quá, bạn bấm lại nha.'};
function say(t,bad){hint.textContent=t;hint.classList.toggle('bad',!!bad)}
function icon(name){const s=document.createElementNS('http://www.w3.org/2000/svg','svg'),u=document.createElementNS('http://www.w3.org/2000/svg','use');
  s.setAttribute('class','ic');s.setAttribute('aria-hidden','true');u.setAttribute('href','#i-'+name);s.appendChild(u);return s}
function el(tag,cls,text){const e=document.createElement(tag);if(cls)e.className=cls;if(text)e.append(text);return e}
function botLine(bot,text){const a=el('a','mg-bot');a.href=bot;a.target='_blank';a.rel='noopener';a.append(icon('send'),text);return a}
function show(data,kenh){out.replaceChildren();out.classList.remove('warn');
  if(data.ok&&/^https:\/\//.test(data.url||'')){
    const h=el('h3');h.append(icon(data.voucher?'check':'circle-help'),data.voucher?'Đã gắn mã giảm '+NAME[kenh]:'Chưa gắn được mã '+NAME[kenh]);out.append(h);
    if(!data.voucher){out.classList.add('warn');out.append(el('p','','Link vẫn mở đúng món, chỉ chưa có mã. Thử lại sau ít phút hoặc lấy qua bot.'))}
    const act=el('div','mg-act'),go=el('a','go');go.href=data.url;go.target='_blank';go.rel='noopener nofollow';
    go.append(icon('external-link'),'Mở Shopee'+(data.voucher?' với mã '+NAME[kenh]:''));
    const cp=el('button','mg-copy');cp.type='button';cp.append(icon('copy'),'Chép link');
    cp.addEventListener('click',()=>copyText(data.url).then(ok=>say(ok?'Đã chép link, dán vào trình duyệt hoặc app Shopee nha.':'Chưa chép được, bấm giữ nút Mở Shopee để chép.',!ok)));
    act.append(go,cp);out.append(act);
    if(data.bot)out.append(botLine(data.bot,'Link này không hoàn tiền. Muốn được hoàn, lấy link món này qua bot Telegram'));
  }else if(data.bot)out.append(botLine(data.bot,'Lấy mã qua bot Telegram'));
  out.hidden=!out.childElementCount}
let busy=false;
// Đang chờ: nút bấm quay vòng, thẻ chờ có thanh chạy và lời đổi theo thời gian (ký mã thường 3–15 giây).
function wait(kenh){out.replaceChildren();out.classList.remove('warn');const w=el('div','mg-wait');w.setAttribute('role','status');
  const t=el('span','mg-wait-t','Đang đọc link món…');w.append(el('i','mg-spin'),t,el('b','mg-bar'));out.append(w);out.hidden=false;
  const steps=[[1500,'Đang gắn mã '+NAME[kenh]+'…'],[6000,'Sắp xong, gắn mã thường mất 5–15 giây…'],[16000,'Vẫn đang chờ Shopee, bạn đợi thêm chút nha…']];
  const ids=steps.map(([ms,text])=>setTimeout(()=>{t.textContent=text},ms));return()=>ids.forEach(clearTimeout)}
async function get(kenh){if(busy)return;const link=input.value.trim();
  if(!link){say(own?'Dán link món Shopee vào ô trước nha.':'Dán link món Shopee vào ô phía trên trước nha.',true);input.focus();return}
  if(/tiktok/i.test(link)&&!/shopee|shp\.ee/i.test(link)){say('Mã Facebook / Instagram chỉ dùng cho món Shopee. Món TikTok thì bấm «Kiểm tra hoàn tiền».',true);return}
  busy=true;input.readOnly=true;for(const b of btns){b.disabled=true;b.classList.toggle('loading',b.dataset.kenh===kenh);b.setAttribute('aria-busy',String(b.dataset.kenh===kenh))}
  say('');const stop=wait(kenh);const ctl=new AbortController(),timer=setTimeout(()=>ctl.abort(),40000);
  let data;try{const r=await fetch('/ma-giam',{method:'POST',headers:{'Content-Type':'application/json'},credentials:'same-origin',signal:ctl.signal,
    body:JSON.stringify({link,kenh,hp:hp.value})});
    data=(r.headers.get('content-type')||'').includes('application/json')?await r.json():{ok:false,code:r.status===429||r.status===403?'cf':'fail'}}
  catch(e){data={ok:false,code:e.name==='AbortError'?'slow':'fail'}}
  clearTimeout(timer);stop();busy=false;input.readOnly=false;
  for(const b of btns){b.disabled=false;b.classList.remove('loading');b.removeAttribute('aria-busy')}
  if(data.ok){say('');show(data,kenh)}else{say(MSG[data.code]||MSG.fail,true);show(['full','off'].includes(data.code)?data:{},kenh)}}
for(const b of btns)b.addEventListener('click',()=>get(b.dataset.kenh));
// Trang Tết / Flash: khối có ô dán riêng. Nút Dán luôn có phản hồi: đọc bộ nhớ tạm nếu trình duyệt cho; không
// cho / trống / treo quá 6 giây (trình duyệt trong Telegram, Zalo) thì nháy ô và chỉ cách nhấn giữ để dán.
const pb=box.querySelector('.mg-pastebtn');
if(own&&pb){const ok=t=>/shopee|shp\.ee/i.test(t);
  const flash=()=>{box.classList.remove('mg-flash');void box.offsetWidth;box.classList.add('mg-flash')};
  const manual=()=>{own.focus();flash();say('Nhấn giữ vào ô link, chọn «Dán», rồi bấm chọn mã.')};
  pb.addEventListener('click',async()=>{
    if(!(navigator.clipboard&&navigator.clipboard.readText&&isSecureContext))return manual();
    say('Đang lấy link… điện thoại hỏi thì bấm «Dán».');let t='';
    try{t=await Promise.race([navigator.clipboard.readText(),new Promise((_,no)=>setTimeout(()=>no(new Error('slow')),6000))])}catch(e){}
    t=(t||'').trim();if(!t)return manual();own.value=t;flash();
    say(ok(t)?'Đã dán link. Bấm chọn mã Facebook hoặc Instagram bên dưới.':'Đã dán, nhưng chưa thấy link Shopee. Kiểm tra lại giúp mình nha.',!ok(t))});
  own.addEventListener('paste',()=>setTimeout(()=>{if(own.value.trim())say('Đã dán link. Bấm chọn mã Facebook hoặc Instagram bên dưới.')},0));
  own.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();say('Bấm chọn mã Facebook hoặc Instagram bên dưới nha.')}})}
})();
(()=>{const fab=document.getElementById('mg-fab'),box=document.getElementById('mg');if(!fab)return;if(!box){fab.hidden=true;return}
const sheet=document.getElementById('mg-sheet'),input=box.querySelector('.mg-link')||document.getElementById('link'),
  desk=matchMedia('(hover:hover) and (pointer:fine)').matches,ping=t=>{t.classList.remove('mg-ping');void t.offsetWidth;t.classList.add('mg-ping')};
if(sheet){sheet.querySelector('.rv-close').addEventListener('click',()=>sheet.close());
  sheet.addEventListener('click',e=>{if(e.target===sheet)sheet.close()});
  fab.addEventListener('click',()=>{sheet.showModal();if(desk&&input)input.focus()});return}
// Trang đã có ô: nút cuộn tới ô, ẩn nút khi ô đang nằm trên màn.
const target=box.closest('.check')||box;
fab.addEventListener('click',()=>{target.scrollIntoView({behavior:matchMedia('(prefers-reduced-motion:reduce)').matches?'auto':'smooth',block:'center'});
  ping(target);if(desk&&input)setTimeout(()=>input.focus({preventScroll:true}),400)});
if('IntersectionObserver'in window)new IntersectionObserver(es=>{for(const e of es)fab.classList.toggle('away',e.isIntersecting)},{threshold:.25}).observe(target);
})();

// Ô dán link + nút «Kiểm tra món của tôi» (PLAN-207, chuyển từ trang chủ sang dùng chung ở PLAN-219: trang chủ, /tiktok).
// Web không tạo link mua: hoàn tiền dựa trên link riêng bot tạo cho từng khách (sub_id), nên web chỉ đưa khách vào bot
// đúng món. Link dài đọc được mã món thì mở thẳng; link rút gọn thì chép rồi mở bot để khách dán.
(()=>{const input=document.getElementById('link'),go=document.getElementById('go'),pb=document.getElementById('paste'),hint=document.getElementById('hint');
if(!input||!go||!pb||!hint)return;const HINT=hint.textContent;
function parse(raw){const s=(raw.match(/https?:\/\/\S+/i)||[raw.trim()])[0];let m;
  if(!s)return{kind:'empty'};
  if((m=s.match(/-i\.(\d{1,12})\.(\d{1,15})/))||(m=s.match(/shopee\.vn\/product\/(\d{1,12})\/(\d{1,15})/i)))return{kind:'shopee',shop:m[1],item:m[2],url:s};
  if(/tiktok\.com/i.test(s)&&((m=s.match(/\/(?:product|pdp)\/(?:[^?#\s]*\/)?(\d{10,25})/i))||(m=s.match(/[?&]product_id=(\d{10,25})/i))))return{kind:'tiktok',id:m[1],url:s};
  if(/(shopee\.vn|shp\.ee|tiktok\.com)/i.test(s))return{kind:'short',url:s,...shortCode(s)};
  return{kind:'bad'}}
// Link rút gọn → mã `l_<máy>_<mã>` cho bot (cashback_bot.start_links.SHORT_HOSTS): bot tự mở link, khách khỏi dán lại.
const SHORT_HOSTS={'s.shopee.vn':'s','vn.shp.ee':'v','vt.tiktok.com':'vt','vm.tiktok.com':'vm'};
function shortCode(s){try{const u=new URL(/^https?:/i.test(s)?s:'https://'+s),h=u.hostname.toLowerCase(),seg=u.pathname.split('/').filter(Boolean);
  let host=SHORT_HOSTS[h],code=seg.length===1?seg[0]:'';
  if((h==='www.tiktok.com'||h==='tiktok.com')&&seg.length===2&&seg[0]==='t'){host='t';code=seg[1]}
  return host&&code!=='an_redir'&&/^[A-Za-z0-9-]{3,40}$/.test(code)?{host,code}:{}}catch(e){return{}}}
function tell(p){hint.classList.remove('vhint');hint.classList.toggle('bad',p.kind==='bad');
  hint.textContent=p.kind==='shopee'?'Đã nhận món Shopee. Bấm «Kiểm tra món của tôi»':p.kind==='tiktok'?'Đã nhận món TikTok Shop. Bấm «Kiểm tra món của tôi»'
    :p.kind==='short'&&p.host?'Đã nhận link. Bấm «Kiểm tra món của tôi»':p.kind==='short'?'Link rút gọn: web chép link rồi mở bot, bạn dán vào khung chat':p.kind==='bad'?'Link chưa đúng: cần link món trên Shopee hoặc TikTok Shop':HINT}
function check(){const p=parse(input.value);
  if(p.kind==='empty'){hint.classList.add('bad');hint.textContent='Dán link món Shopee hoặc TikTok Shop vào ô trên trước nhé';input.focus();return}
  tell(p);if(p.kind==='bad')return;
  if(botChannel()==='zalo'&&BOT.zalo){openZalo(p.url);return}
  const t=p.kind==='shopee'&&BOT.deal?BOT.deal.replace('{shop}',p.shop).replace('{item}',p.item):p.kind==='tiktok'&&BOT.tiktok?BOT.tiktok.replace('{product}',p.id):'';
  const sl=p.kind==='short'&&p.host&&BOT.short?BOT.short.replace('{host}',p.host).replace('{code}',p.code):'';
  if(t||sl){location.href=withSource(t||sl);return}
  copyText(p.url).then(ok=>{say(ok?'Đã chép link. Trong Telegram, dán vào khung chat với bot':'Mở bot rồi dán link món vào khung chat',4200);setTimeout(()=>{location.href=withSource(BOT.web)},ok?1100:400)})}
go.addEventListener('click',check);
input.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();check()}});
input.addEventListener('input',()=>tell(parse(input.value)));
if(navigator.clipboard&&navigator.clipboard.readText&&isSecureContext)pb.addEventListener('click',async()=>{try{const t=await navigator.clipboard.readText();if(t&&t.trim()){input.value=t.trim();tell(parse(input.value))}else{input.focus();say('Nhấn giữ vào ô rồi chọn Dán')}}catch(e){input.focus();say('Nhấn giữ vào ô rồi chọn Dán')}});
else pb.hidden=true;
})();
