#!/bin/bash
# ta — một lệnh quản lý toàn bộ ToolsAuto (PM2 + systemd + đường video Buffer).
#
#   ta                    trạng thái mọi thứ + kiểm tra sức khoẻ
#   ta up                 bật mọi thứ đang thiếu (sau khi máy khởi động / WSL mở lại)
#   ta restart <nhóm|tên> khởi động lại: cashback · store · bots · web · maint · threads · router · shopee · studio · buffer · all
#   ta start <nhóm|tên>   bật (vd: ta start studio)
#   ta stop <nhóm|tên>    dừng
#   ta logs <nhóm|tên>    xem log trực tiếp (Ctrl+C để thoát)
#
# Cài: ln -sf /home/vu/toolsauto/scripts/ta.sh /usr/local/bin/ta
set -u

# ---- danh sách dịch vụ: tên|quản lý|mô tả ----
SERVICES=(
  "Web_Dashboard|pm2|Web 8000 (trang quản trị + /buffer-media)"
  "Maintenance|pm2|Đăng Buffer, quét video, dọn file"
  "Threads_Growth|pm2|Threads trả lời / tăng trưởng"
  "9Router_Gateway|pm2|9Router"
  "shopee-mcp|pm2|Cầu nối rút link Shopee (Windows 9224)"
  "cashback-bot|systemd|Cashbot Telegram"
  "cashback-zalo|systemd|Cashbot Zalo"
  "store-bot|systemd|AI Store bot Telegram"
  "store-api|systemd|AI Store API 8091 (đại lý + webhook nạp)"
  "postgresql|systemd|Cơ sở dữ liệu"
  "tailscaled|systemd|Tailscale"
  "cloudflared|systemd|Cloudflare tunnel"
  "buffer-funnel-watch.timer|systemd|Canh đường video Buffer (2 phút/lần)"
  "Studio_Heavy|pm2|Studio: phân tích + render|tay"
  "Studio_Light|pm2|Studio: việc nhẹ|tay"
  "VieNeu_TTS|pm2|Giọng đọc VieNeu (GPU)|tay"
)
# «tay» = bật/tắt bằng tay khi cần RAM; `ta up` không tự bật. Bật: ta start studio

group() {  # nhóm → tên dịch vụ
  case "$1" in
    cashback) echo "cashback-bot cashback-zalo" ;;
    store) echo "store-bot store-api" ;;
    bots) echo "cashback-bot cashback-zalo store-bot store-api" ;;
    web) echo "Web_Dashboard" ;;
    maint) echo "Maintenance" ;;
    threads) echo "Threads_Growth" ;;
    router) echo "9Router_Gateway" ;;
    shopee) echo "shopee-mcp" ;;
    studio) echo "Studio_Heavy Studio_Light VieNeu_TTS" ;;
    buffer) echo "Web_Dashboard Maintenance buffer-funnel" ;;
    all) echo "Web_Dashboard Maintenance Threads_Growth 9Router_Gateway cashback-bot cashback-zalo store-bot store-api" ;;
    *) echo "$1" ;;
  esac
}

if [ -t 1 ]; then G=$'\e[32m'; R=$'\e[31m'; Y=$'\e[33m'; D=$'\e[2m'; B=$'\e[1m'; N=$'\e[0m'; else G= R= Y= D= B= N=; fi

manager_of() {
  local s
  for s in "${SERVICES[@]}"; do [ "${s%%|*}" = "$1" ] && { s=${s#*|}; echo "${s%%|*}"; return; }; done
  case "$1" in buffer-funnel) echo systemd ;; *) pm2 describe "$1" >/dev/null 2>&1 && echo pm2 || echo systemd ;; esac
}

pm2_table() {  # tên<TAB>trạng thái<TAB>chạy được<TAB>số lần khởi động lại
  pm2 jlist 2>/dev/null | python3 -c 'import json,sys,time
try: data=json.load(sys.stdin)
except Exception: data=[]
now=time.time()*1000
for p in data:
    e=p.get("pm2_env",{}); up=e.get("pm_uptime") or now; s=int((now-up)/1000)
    span=f"{s//86400}d{s%86400//3600}h" if s>=86400 else (f"{s//3600}h{s%3600//60}m" if s>=3600 else f"{s//60}m")
    print(p["name"], e.get("status","?"), span if e.get("status")=="online" else "-", e.get("restart_time",0), sep="\t")'
}

sd_line() {  # trạng thái<TAB>chạy được
  local u=$1 st since
  st=$(systemctl is-active "$u" 2>/dev/null)
  if [ "$st" = active ]; then
    since=$(systemctl show -p ActiveEnterTimestampMonotonic --value "$u" 2>/dev/null)
    local now; now=$(awk '{print int($1)}' /proc/uptime)
    local s=$(( now - ${since:-0} / 1000000 ))
    if [ "$s" -ge 86400 ]; then echo -e "online\t$((s/86400))d$((s%86400/3600))h"
    elif [ "$s" -ge 3600 ]; then echo -e "online\t$((s/3600))h$((s%3600/60))m"
    else echo -e "online\t$((s/60))m"; fi
  else
    echo -e "${st:-unknown}\t-"
  fi
}

status() {
  local pm s name mgr desc opt st up rs color
  pm=$(pm2_table)
  echo "${B}DỊCH VỤ                     QUẢN LÝ TRẠNG THÁI CHẠY     VIỆC${N}"
  for s in "${SERVICES[@]}"; do
    IFS='|' read -r name mgr desc opt <<< "$s"
    rs=""
    if [ "$mgr" = pm2 ]; then
      IFS=$'\t' read -r _ st up rs <<< "$(echo "$pm" | awk -F'\t' -v n="$name" '$1==n')"
      [ -z "${st:-}" ] && { st="chưa có"; up="-"; }
      [ -n "$rs" ] && [ "$rs" != 0 ] && rs=" ${D}(↺$rs)${N}" || rs=""
    else
      IFS=$'\t' read -r st up <<< "$(sd_line "$name")"
    fi
    case "$st" in online) color=$G ;; inactive|stopped|failed|"chưa có") color=$R ;; *) color=$Y ;; esac
    [ "${opt:-}" = tay ] && [ "$st" != online ] && { color=$Y; desc="$desc ${D}(tắt tay — ta start studio)${N}"; }
    printf "%-27s %-7s ${color}%-10s${N} %-8s %s%s\n" "$name" "$mgr" "$st" "$up" "$desc" "$rs"
  done
  echo
  echo "${B}KIỂM TRA${N}"
  check "Web 8000 trả lời" "$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 http://127.0.0.1:8000/health)" '^200$'
  check "Store API 8091 trả lời" "$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 http://127.0.0.1:8091/)" '^[1-5][0-9][0-9]$'
  local gw; gw=$(ip route 2>/dev/null | awk '/^default/{print $3; exit}')
  check "Rút link Shopee 9224 trả lời" "$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 "http://${gw:-192.168.112.1}:9224/health")" '^200$'
  check "9Router 20128 trả lời" "$(curl -s -o /dev/null -w '%{http_code}' --max-time 5 http://127.0.0.1:20128/)" '^[1-4][0-9][0-9]$'
  check "Cloudflare tunnel (số kết nối)" "$(curl -s --max-time 5 http://127.0.0.1:20241/ready | python3 -c 'import json,sys
try: print(json.load(sys.stdin).get("readyConnections",0))
except Exception: print(0)')" '^[1-9]'
  backup_age "Sao lưu Postgres" /home/vu/toolsauto/storage/db/backups
  backup_age "Sao lưu store_bot" /home/vu/toolsauto/storage/data/backups/store
  backup_age "Sao lưu Threads Growth" /home/vu/toolsauto/storage/data/backups/threads_growth
  check "Postgres 5432" "$(pg_isready -h 127.0.0.1 -q 2>/dev/null && echo ok || echo lỗi)" '^ok$'
  local tsb; tsb=$(tailscale status --json 2>/dev/null | python3 -c 'import json,sys
try: print(json.load(sys.stdin)["BackendState"])
except Exception: print("lỗi")')
  check "Tailscale" "$tsb" '^Running$'
  local probe; probe=$(tr '\n' ' ' < /var/lib/buffer-funnel-watch/last_probe 2>/dev/null)
  local age=""; [ -f /var/lib/buffer-funnel-watch/last_probe ] && age=" ${D}($(( ($(date +%s) - $(stat -c %Y /var/lib/buffer-funnel-watch/last_probe)) / 60 )) phút trước)${N}"
  if [ -n "$probe" ] && ! echo "$probe" | grep -q ':000'; then
    echo "  ${G}✔${N} Đường video Buffer (internet → /buffer-media): $probe$age"
  else
    echo "  ${R}✘${N} Đường video Buffer: ${probe:-chưa kiểm}$age — xem: ta logs funnel"
  fi
  local disk; disk=$(df -P /home/vu/toolsauto | awk 'NR==2{print $5}')
  check "Ổ đĩa đã dùng $disk" "${disk%\%}" '^([0-9]|[1-8][0-9])$'
}

backup_age() {  # nhãn, thư mục — báo đỏ nếu bản mới nhất cũ hơn 30 giờ
  local f h; f=$(ls -t "$2" 2>/dev/null | head -1)
  if [ -z "$f" ]; then check "$1" "không có bản nào" '^$x'; return; fi
  h=$(( ($(date +%s) - $(stat -c %Y "$2/$f")) / 3600 ))
  check "$1 ($h giờ trước)" "$h" '^([0-9]|[12][0-9])$'
}

check() {  # nhãn, giá trị, regex hợp lệ
  if [[ "$2" =~ $3 ]]; then echo "  ${G}✔${N} $1 ${D}($2)${N}"; else echo "  ${R}✘${N} $1 ${R}($2)${N}"; fi
}

act() {  # restart|stop|start, tên…
  local verb=$1; shift
  local pm=() sd=() n
  for n in "$@"; do
    if [ "$n" = buffer-funnel ]; then
      [ "$verb" = stop ] && continue
      echo "→ bật lại Funnel + kiểm đường video"
      systemctl restart buffer-funnel.service; systemctl start buffer-funnel-watch.service
      continue
    fi
    if [ "$(manager_of "$n")" = pm2 ]; then pm+=("$n"); else sd+=("$n"); fi
  done
  if [ ${#pm[@]} -gt 0 ]; then echo "→ pm2 $verb ${pm[*]}"; pm2 "$verb" "${pm[@]}" >/dev/null && echo "  ${G}xong${N}" || echo "  ${R}lỗi${N}"; fi
  if [ ${#sd[@]} -gt 0 ]; then echo "→ systemctl $verb ${sd[*]}"; systemctl "$verb" "${sd[@]}" && echo "  ${G}xong${N}" || echo "  ${R}lỗi${N}"; fi
}

up() {  # bật những gì đang thiếu, không động vào cái đang chạy
  local s name mgr desc opt st pm missing=()
  if ! pm2 ping >/dev/null 2>&1 || [ -z "$(pm2 jlist 2>/dev/null | tr -d '[]')" ]; then
    echo "→ PM2 trống: khôi phục danh sách đã lưu (pm2 resurrect)"; pm2 resurrect >/dev/null 2>&1
  fi
  pm=$(pm2_table)
  for s in "${SERVICES[@]}"; do
    IFS='|' read -r name mgr desc opt <<< "$s"
    [ "${opt:-}" = tay ] && continue
    if [ "$mgr" = pm2 ]; then
      st=$(echo "$pm" | awk -F'\t' -v n="$name" '$1==n{print $2}')
      [ "$st" = online ] || missing+=("$name")
    else
      systemctl is-active -q "$name" || missing+=("$name")
    fi
  done
  if [ ${#missing[@]} -eq 0 ]; then echo "${G}Mọi dịch vụ đã chạy.${N}"; else
    local pmm=() sdm=() n
    for n in "${missing[@]}"; do [ "$(manager_of "$n")" = pm2 ] && pmm+=("$n") || sdm+=("$n"); done
    if [ ${#pmm[@]} -gt 0 ]; then
      echo "→ bật ${pmm[*]}"
      for n in "${pmm[@]}"; do pm2 describe "$n" >/dev/null 2>&1 && pm2 start "$n" >/dev/null || pm2 start /home/vu/toolsauto/ecosystem.config.js --only "$n" >/dev/null; done
      pm2 save >/dev/null
    fi
    [ ${#sdm[@]} -gt 0 ] && { echo "→ bật ${sdm[*]}"; systemctl start "${sdm[@]}"; }
  fi
  systemctl is-active -q buffer-funnel.service || systemctl start buffer-funnel.service
  systemctl start buffer-funnel-watch.service
  echo; status
}

logs() {
  local n=$1
  case "$n" in
    funnel|buffer-funnel) exec journalctl -u buffer-funnel-watch -u buffer-funnel -u tailscale-funnel-relay -n 50 -f ;;
  esac
  local names; read -ra names <<< "$(group "$n")"
  local pm=() sd=()
  for n in "${names[@]}"; do [ "$(manager_of "$n")" = pm2 ] && pm+=("$n") || sd+=("$n"); done
  if [ ${#sd[@]} -gt 0 ] && [ ${#pm[@]} -eq 0 ]; then exec journalctl $(printf -- '-u %s ' "${sd[@]}") -n 80 -f; fi
  if [ ${#pm[@]} -eq 1 ] && [ ${#sd[@]} -eq 0 ]; then exec pm2 logs "${pm[0]}" --lines 80; fi
  exec pm2 logs --lines 40  # nhiều tiến trình PM2: log chung
}

cmd=${1:-status}; shift 2>/dev/null || true
case "$cmd" in
  status|st|"") status ;;
  up|start-all) up ;;
  restart|stop|start)
    [ $# -eq 0 ] && { echo "Cần nhóm hoặc tên. Nhóm: cashback store bots web maint threads router shopee studio buffer all"; exit 2; }
    names=(); for a in "$@"; do read -ra g <<< "$(group "$a")"; names+=("${g[@]}"); done
    act "$cmd" "${names[@]}"
    if [ "$cmd" != stop ] && [[ " ${names[*]} " == *" Web_Dashboard "* ]]; then
      printf "→ chờ web 8000 lên"
      for _ in $(seq 1 45); do
        [ "$(curl -s -o /dev/null -w '%{http_code}' --max-time 2 http://127.0.0.1:8000/health)" = 200 ] && break
        printf "."; sleep 1
      done
      echo
    else
      sleep 2
    fi
    echo; status ;;
  logs|log) logs "${1:-all}" ;;
  -h|--help|help) sed -n '2,11p' "$0" | sed 's/^# \{0,1\}//' ;;
  *) echo "Không hiểu «$cmd». Gõ: ta help"; exit 2 ;;
esac
