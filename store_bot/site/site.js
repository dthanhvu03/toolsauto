// JS dùng chung các trang công khai (PLAN-205): giao diện sáng/tối, bộ lọc tự ẩn khi cuộn xuống và hiện khi cuộn lên,
// đếm ngược [data-until], ảnh hiện mờ dần.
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
// Tab để mở lâu rồi quay lại (chuyển app, mở lại trình duyệt): quá 10 phút thì tải lại để thấy giá / khung giờ mới.
// Máy chủ lấy dữ liệu mới 10–15 phút một lần, nên không tải lại sớm hơn (PLAN-206).
const opened=Date.now(),STALE=10*60*1000,fresh=()=>{if(document.visibilityState==='visible'&&Date.now()-opened>STALE)location.reload()};
document.addEventListener('visibilitychange',fresh);
addEventListener('pageshow',e=>{if(e.persisted)fresh()});
})();
