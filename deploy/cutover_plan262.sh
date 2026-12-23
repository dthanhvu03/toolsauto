#!/usr/bin/env bash
# PLAN-262 — chuyển hệ thật sang cấu trúc apps/ (chạy MỘT lần, bằng root).
#
# Chạy từ worktree (bản ở hệ thật chỉ có sau khi merge — đừng chép file này vào /home/vu/toolsauto trước):
#   bash /home/vu/toolsauto-apps/deploy/cutover_plan262.sh --dry-run   # chỉ kiểm + in các bước
#   bash /home/vu/toolsauto-apps/deploy/cutover_plan262.sh             # làm thật
#
# Dừng 6 unit systemd + 9 app pm2 (KHÔNG đụng 9Router_Gateway). Bot dừng ~5–10 phút (gồm build web).
# Lỗi TRƯỚC khi đổi code → tự bật lại hệ cũ. Lỗi SAU khi đổi code → chạy rollback.sh in ra ở cuối.
set -euo pipefail

ROOT=/home/vu/toolsauto
WT=/home/vu/toolsauto-apps
BRANCH=refactor/apps-layout
LIVE_BRANCH=cursor/store-fatcat-actual-cost
UNITS="cashback-bot cashback-zalo cashback-web store-bot store-api store-web"
PM2_DELETE="Maintenance Threads_Growth Web_Dashboard shopee-mcp DB_Backup Bot_DB_Backup Studio_Heavy Studio_Light VieNeu_TTS"
# Studio_* và VieNeu_TTS đang tắt: không bật lại (bật rồi tắt thì Studio có thể nhận job, VieNeu nạp model).
# Cần thì: pm2 start ecosystem.config.js --only Studio_Heavy
PM2_START="Maintenance,Threads_Growth,Web_Dashboard,shopee-mcp,DB_Backup,Bot_DB_Backup"
CRON_OLD="venv/bin/python app/features/system_panel/workers/ai_reporter.py"
CRON_NEW="venv/bin/python apps/toolsauto/features/system_panel/workers/ai_reporter.py"
BACKUP="$ROOT/storage/db/config/cutover-plan262-$(date +%Y%m%d-%H%M%S)"
DRY=0; [ "${1:-}" = "--dry-run" ] && DRY=1
STAGE=precheck
run() { echo "+ $*"; [ $DRY -eq 1 ] || eval "$@"; }

on_err() {
  local line=$1
  echo "!! LỖI ở dòng $line (bước: $STAGE)"
  if [ "$STAGE" = "stopped" ]; then
    echo "!! Code CHƯA đổi — bật lại hệ cũ"
    systemctl start $UNITS || true
    (cd "$ROOT" && pm2 start ecosystem.config.js --only "$PM2_START" && pm2 save --force) || true
  elif [ "$STAGE" = "merged" ]; then
    echo "!! Code ĐÃ đổi — xem và chạy: bash $BACKUP/rollback.sh"
  fi
}
trap 'on_err $LINENO' ERR

# ---------- 0. Kiểm trước, khi hệ vẫn chạy ----------
cd "$ROOT"
[ "$(git rev-parse --abbrev-ref HEAD)" = "$LIVE_BRANCH" ] || { echo "HEAD không phải $LIVE_BRANCH"; exit 1; }
[ "$(git rev-parse "$BRANCH")" != "$(git rev-parse HEAD)" ] || { echo "$BRANCH chưa có commit mới"; exit 1; }
git cat-file -e "$BRANCH:apps/cashback/__main__.py" || { echo "$BRANCH chưa có apps/"; exit 1; }
git merge-base --is-ancestor HEAD "$BRANCH" || { echo "$BRANCH không nối tiếp HEAD"; exit 1; }
[ -z "$(git status --porcelain --untracked-files=no)" ] || { echo "hệ thật có file theo git đang sửa dở"; exit 1; }
collide=$(git diff --name-only --diff-filter=A HEAD "$BRANCH" | while read -r f; do [ -e "$f" ] && echo "$f"; done || true)
[ -z "$collide" ] || { echo "file chưa theo git trùng chỗ file mới: $collide"; exit 1; }
[ -z "$(git -C "$WT" status --porcelain --untracked-files=no)" ] || { echo "worktree còn thay đổi chưa commit"; exit 1; }
(cd "$WT" && PYTHONPATH=apps ADMIN_USERNAME=x ADMIN_PASSWORD=x SECRET_KEY=x "$ROOT/.venv/bin/python" -c "import cashback, cashback.web_channel, cashback.zalo_bot, store, store.api_server") \
  || { echo "import thử cashback/store lỗi"; exit 1; }
(cd "$WT" && PYTHONPATH=apps ADMIN_USERNAME=x ADMIN_PASSWORD=x SECRET_KEY=x "$ROOT/venv/bin/python" -c "import toolsauto.main") \
  || { echo "import thử toolsauto lỗi"; exit 1; }
for a in $PM2_DELETE; do pm2 describe "$a" >/dev/null 2>&1 || { echo "pm2 không có $a"; exit 1; }; done
echo "== 0. Kiểm trước: OK"

echo "== 1. Sao lưu → $BACKUP"
run "mkdir -p '$BACKUP'"
for u in $UNITS; do run "cp /etc/systemd/system/$u.service '$BACKUP/'"; done
run "pm2 save --force >/dev/null && cp /root/.pm2/dump.pm2 '$BACKUP/dump.pm2'"
run "crontab -u vu -l > '$BACKUP/crontab.vu'"
run "git rev-parse HEAD > '$BACKUP/old_head.txt'"
if [ $DRY -eq 0 ]; then
cat > "$BACKUP/rollback.sh" <<EOF
#!/usr/bin/env bash
# Rollback PLAN-262 — đưa hệ về $(git rev-parse --short HEAD). Chạy bằng root.
set -x
cd $ROOT
systemctl stop $UNITS
pm2 delete ${PM2_START//,/ } 2>/dev/null
# file chưa theo git: chuyển ngược về chỗ cũ (trước khi reset để không lẫn)
mkdir -p app/static/icons web frontend xe_tet/overlay xe_tet/tools
mv apps/toolsauto/static/icons/*.png app/static/icons/ 2>/dev/null
for f in .next node_modules next-env.d.ts tsconfig.tsbuildinfo; do [ -e apps/web/\$f ] && mv apps/web/\$f web/; done
[ -e apps/admin/node_modules ] && mv apps/admin/node_modules frontend/
[ -e apps/xe_tet/overlay/dist ] && mv apps/xe_tet/overlay/dist xe_tet/overlay/
[ -e apps/xe_tet/overlay/node_modules ] && mv apps/xe_tet/overlay/node_modules xe_tet/overlay/
[ -e apps/xe_tet/tools/osrm_cache.json.gz ] && mv apps/xe_tet/tools/osrm_cache.json.gz xe_tet/tools/
git reset --hard $(git rev-parse HEAD)
cp $BACKUP/*.service /etc/systemd/system/ && systemctl daemon-reload
crontab -u vu $BACKUP/crontab.vu
systemctl start $UNITS
pm2 start ecosystem.config.js --only $PM2_START && pm2 save --force
systemctl is-active $UNITS; pm2 list
EOF
chmod 700 "$BACKUP/rollback.sh"
fi

echo "== 2. Dừng dịch vụ"
STAGE=stopped
run "systemctl stop $UNITS"
run "pm2 delete $PM2_DELETE"

echo "== 3. Đổi code sang cấu trúc mới (fast-forward)"
run "git merge --ff-only $BRANCH"
STAGE=merged

echo "== 4. Chuyển file không theo git"
mv_if() { [ -e "$1" ] || return 0; run "mkdir -p '$(dirname "$2")' && mv '$1' '$2'"; }
for f in app/static/icons/*.png; do [ -e "$f" ] && mv_if "$f" "apps/toolsauto/static/icons/$(basename "$f")"; done
for f in .next node_modules next-env.d.ts tsconfig.tsbuildinfo; do mv_if "web/$f" "apps/web/$f"; done
mv_if frontend/node_modules apps/admin/node_modules
mv_if xe_tet/overlay/dist apps/xe_tet/overlay/dist
mv_if xe_tet/overlay/node_modules apps/xe_tet/overlay/node_modules
mv_if xe_tet/tools/osrm_cache.json.gz apps/xe_tet/tools/osrm_cache.json.gz
echo "   thư mục cũ còn file (ngoài __pycache__) — không xoá thư mục đó:"
for d in app cashback_bot store_bot xe_tet web frontend chrome_extension; do
  [ -d "$d" ] && { find "$d" -type f ! -path '*/__pycache__/*' | head -5 || true; }
done
for d in app cashback_bot store_bot xe_tet web frontend chrome_extension; do
  if [ -d "$d" ] && [ -z "$(find "$d" -type f ! -path '*/__pycache__/*' -print -quit)" ]; then run "rm -rf '$d'"; fi
done

echo "== 4b. Crontab user vu: ai_reporter ở đường dẫn mới"
run "crontab -u vu -l | sed 's#$CRON_OLD#$CRON_NEW#' | crontab -u vu -"

echo "== 4c. Build lại web Next.js ở chỗ mới (.next cũ build theo đường dẫn web/)"
if [ $DRY -eq 1 ]; then
  echo "+ (cd apps/web && PATH=/opt/node22/bin:\$PATH npm run build)"
elif ! (cd apps/web && PATH=/opt/node22/bin:$PATH npm run build > "$BACKUP/web-build.log" 2>&1); then
  echo "!! CẢNH BÁO: build web lỗi — xem $BACKUP/web-build.log. Vẫn khởi động phần còn lại; store-web có thể lỗi."
fi

echo "== 5. Cài unit mới + khởi động"
for u in cashback-bot cashback-zalo cashback-web; do run "cp deploy/cashback/$u.service /etc/systemd/system/"; done
for u in store-bot store-api store-web; do run "cp deploy/store/$u.service /etc/systemd/system/"; done
run "systemctl daemon-reload"
run "systemctl start $UNITS"
run "pm2 start ecosystem.config.js --only $PM2_START"
run "pm2 save --force"
STAGE=done

echo "== 6. Kiểm"
[ $DRY -eq 1 ] && { echo "(dry-run xong)"; exit 0; }
sleep 20
fail=0
systemctl is-active $UNITS || fail=1
pm2 list
curl -fsS -o /dev/null -w "store-web HTTP %{http_code}\n" http://127.0.0.1:3000/ || fail=1
for u in $UNITS; do
  journalctl -u "$u" --since "-2 min" --no-pager 2>/dev/null | grep -E "ModuleNotFoundError|ImportError|Traceback" && fail=1
done
grep -hE "ModuleNotFoundError|ImportError" logs/cashback_bot.log logs/store_bot.log 2>/dev/null | tail -3
pm2 logs --nostream --lines 30 2>/dev/null | grep -E "ModuleNotFoundError|ImportError" && fail=1
if [ $fail -eq 0 ]; then echo "== XONG: mọi dịch vụ chạy. Rollback nếu cần: bash $BACKUP/rollback.sh"
else echo "!! CÓ LỖI ở bước kiểm — xem trên. Rollback: bash $BACKUP/rollback.sh"; exit 1; fi
