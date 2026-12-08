// JS dùng chung cho trang deal và flash sale (PLAN-205): giao diện sáng/tối, bộ lọc + thanh dưới tự ẩn khi cuộn
// xuống và hiện khi cuộn lên, nút ✕ tắt thanh dưới 3 ngày, đếm ngược [data-until], ảnh hiện mờ dần.
(function(){
const root=document.documentElement,theme=document.getElementById('theme'),tools=document.querySelector('.tools'),bar=document.querySelector('.bar');
if(theme)theme.addEventListener('click',()=>{const t=root.dataset.theme==='dark'?'light':'dark';root.dataset.theme=t;try{localStorage.setItem('deal-theme',t)}catch(e){}});
try{if(bar&&+localStorage.getItem('bar-off')>Date.now())bar.remove()}catch(e){}
const x=bar&&bar.querySelector('.x');
if(x)x.addEventListener('click',()=>{bar.remove();try{localStorage.setItem('bar-off',String(Date.now()+3*864e5))}catch(e){}});
// Mốc đo một lần lúc tải: offsetTop của phần tử sticky đổi theo vị trí đang dính.
const dock=tools?tools.getBoundingClientRect().top+scrollY:0;let last=scrollY,ticking=false;
function onScroll(){ticking=false;const y=scrollY,d=y-last;if(Math.abs(d)<6)return;
  const hide=d>0&&y>dock+160;
  if(tools){tools.classList.toggle('away',hide);tools.classList.toggle('lift',!hide&&y>dock)}
  if(bar&&bar.isConnected)bar.classList.toggle('away',hide);last=y}
addEventListener('scroll',()=>{if(!ticking){ticking=true;requestAnimationFrame(onScroll)}},{passive:true});
window.showTools=()=>{if(tools)tools.classList.remove('away')};
const show=i=>{if(i.complete&&i.naturalWidth)i.classList.add('ok')};
document.querySelectorAll('.pic img').forEach(show);
document.addEventListener('load',e=>{if(e.target.tagName==='IMG')e.target.classList.add('ok')},true);
const clocks=[...document.querySelectorAll('[data-until]')];
function tick(){const now=Date.now()/1000;for(const el of clocks){const left=Math.max(0,Math.floor(+el.dataset.until-now));
  el.textContent=[left/3600,left%3600/60,left%60].map(v=>String(Math.floor(v)).padStart(2,'0')).join(':')}}
if(clocks.length){tick();setInterval(tick,1000)}
})();
