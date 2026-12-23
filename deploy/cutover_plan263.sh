#!/usr/bin/env bash
# PLAN-263 mức 2 + 3 — gom dữ liệu chạy vào storage/, bot chuyển sang venv/ (chạy MỘT lần, bằng root).
#
#   Mức 3: unit Cashbot / AI Store đổi .venv/bin/python → venv/bin/python. .venv/ GIỮ NGUYÊN (rollback cần nó);
#   xoá sau khi chủ bot xác nhận bot ổn.
#
#   data/    → storage/data/      (SQLite của Cashbot, AI Store, Threads Growth + sao lưu)  ← dời NGUYÊN thư mục
#   logs/    → storage/logs/
#   content/ → storage/archive_legacy/content-root-<ngày>/   (hồ sơ trình duyệt cũ, code không còn dùng)
#   reports/ → docs/reports/      (file theo git đã dời bằng commit; ở đây dời nốt file chưa theo git)
#   reports/customer-agents/status.json → storage/db/config/customer-agents/status.json
#
# Chạy từ worktree:
#   bash /home/vu/toolsauto-storage/deploy/cutover_plan263.sh --dry-run   # chỉ kiểm + in các bước
#   bash /home/vu/toolsauto-storage/deploy/cutover_plan263.sh             # làm thật
#
# Dừng 5 unit systemd + các app pm2 (KHÔNG đụng store-web, 9Router_Gateway). Bot dừng ~1 phút: dời thư mục trên
# cùng ổ đĩa là đổi tên, không chép. Lỗi TRƯỚC khi đổi code → tự bật lại hệ cũ. Lỗi SAU → chạy rollback.sh.
set -euo pipefail

ROOT=/home/vu/toolsauto
WT=/home/vu/toolsauto-storage
BRANCH=refactor/storage-layout
LIVE_BRANCH=cursor/store-fatcat-actual-cost
UNITS="cashback-bot cashback-zalo cashback-web store-bot store-api"
PM2_DELETE="Maintenance Threads_Growth Web_Dashboard shopee-mcp DB_Backup Bot_DB_Backup Studio_Heavy Studio_Light VieNeu_TTS"
# Studio_* và VieNeu_TTS đang tắt: không bật lại. Cần thì: pm2 start ecosystem.config.js --only Studio_Heavy
PM2_START="Maintenance,Threads_Growth,Web_Dashboard,shopee-mcp,DB_Backup,Bot_DB_Backup"
STAMP=$(date +%Y%m%d-%H%M%S)
BACKUP="$ROOT/storage/db/config/cutover-plan263-$STAMP"
LEGACY_CONTENT="storage/archive_legacy/content-root-$STAMP"
STATE_DIR="storage/db/config/customer-agents"
DRY=0; [ "${1:-}" = "--dry-run" ] && DRY=1
STAGE=precheck
run() { echo "+ $*"; [ $DRY -eq 1 ] || eval "$@"; }

holders() {  # tiến trình còn mở file trong các thư mục sắp dời
  local p
  for p in /proc/[0-9]*; do
    if ls -l "$p/fd" 2>/dev/null | grep -qE " $ROOT/(data|logs|content|reports)/"; then
      echo "$(basename "$p") $(tr '\0' ' ' < "$p/cmdline" 2>/dev/null | cut -c1-100)"
    fi
  done
}

on_err() {
  local line=$1
  echo "!! LỖI ở dòng $line (bước: $STAGE)"
  if [ "$STAGE" = "stopped" ]; then
    echo "!! Code và dữ liệu CHƯA đổi — bật lại hệ cũ"
    systemctl start $UNITS || true
    (cd "$ROOT" && pm2 start ecosystem.config.js --only "$PM2_START" && pm2 save --force) || true
  elif [ "$STAGE" = "merged" ]; then
    echo "!! Code ĐÃ đổi — xem và chạy: bash $BACKUP/rollback.sh"
  fi
}
trap 'on_err $LINENO' ERR

# ---------- 0. Kiểm trước, khi hệ vẫn chạy ----------
cd "$ROOT"
[ "$(id -u)" = 0 ] || { echo "phải chạy bằng root"; exit 1; }
[ "$(git rev-parse --abbrev-ref HEAD)" = "$LIVE_BRANCH" ] || { echo "HEAD không phải $LIVE_BRANCH"; exit 1; }
[ "$(git rev-parse "$BRANCH")" != "$(git rev-parse HEAD)" ] || { echo "$BRANCH chưa có commit mới"; exit 1; }
git cat-file -e "$BRANCH:docs/reports/README.md" || { echo "$BRANCH chưa có docs/reports/"; exit 1; }
git merge-base --is-ancestor HEAD "$BRANCH" || { echo "$BRANCH không nối tiếp HEAD"; exit 1; }
[ -z "$(git status --porcelain --untracked-files=no)" ] || { echo "hệ thật có file theo git đang sửa dở"; exit 1; }
collide=$(git diff --name-only --diff-filter=A HEAD "$BRANCH" | while read -r f; do [ -e "$f" ] && echo "$f"; done || true)
[ -z "$collide" ] || { echo "file chưa theo git trùng chỗ file mới: $collide"; exit 1; }
[ -z "$(git -C "$WT" status --porcelain --untracked-files=no)" ] || { echo "worktree còn thay đổi chưa commit"; exit 1; }
for d in data logs; do [ -d "$d" ] || { echo "không thấy $d/ ở gốc kho"; exit 1; }; done
for d in storage/data storage/logs "$STATE_DIR/status.json"; do
  [ ! -e "$d" ] || { echo "$d đã tồn tại — không ghi đè, xem lại bằng tay"; exit 1; }
done
[ -f data/cashback.sqlite ] && [ -f data/store.sqlite ] || { echo "không thấy DB bot trong data/"; exit 1; }
for d in data logs content reports; do
  [ ! -e "$d" ] || [ "$(stat -c %d "$d")" = "$(stat -c %d storage)" ] || { echo "$d khác ổ đĩa với storage/ — dời sẽ là chép, dừng lại"; exit 1; }
done
grep -qE '^CASHBACK_DB_PATH=\./data/cashback\.sqlite$' .env || { echo ".env: CASHBACK_DB_PATH không như dự kiến — sửa tay"; exit 1; }
for v in STORE_DB_PATH STORE_DEALS_DB_PATH THREADS_GROWTH_DB_PATH CASHBACK_BACKUP_DIR LOG_DIR; do
  ! grep -qE "^$v=" .env || { echo ".env có $v — script chưa biết sửa biến này, xem lại bằng tay"; exit 1; }
done
(cd "$WT" && PYTHONPATH=apps ADMIN_USERNAME=x ADMIN_PASSWORD=x SECRET_KEY=x "$ROOT/venv/bin/python" -c "import cashback, cashback.web_channel, cashback.zalo_bot, store, store.api_server") \
  || { echo "import thử cashback/store lỗi"; exit 1; }
(cd "$WT" && PYTHONPATH=apps ADMIN_USERNAME=x ADMIN_PASSWORD=x SECRET_KEY=x "$ROOT/venv/bin/python" -c "import toolsauto.main") \
  || { echo "import thử toolsauto lỗi"; exit 1; }
"$ROOT/venv/bin/python" -c "import pywebpush, py_vapid, http_ece" || { echo "venv/ thiếu gói web push — bot chưa chạy được bằng venv/"; exit 1; }
for a in ${PM2_START//,/ }; do pm2 describe "$a" >/dev/null 2>&1 || { echo "pm2 không có $a"; exit 1; }; done
present=""  # Studio_* / VieNeu_TTS có thể đã gỡ khỏi pm2 từ lần chuyển hệ trước: chỉ gỡ app đang có
for a in $PM2_DELETE; do if pm2 describe "$a" >/dev/null 2>&1; then present="$present $a"; fi; done
PM2_DELETE="${present# }"
echo "== 0. Kiểm trước: OK"

echo "== 1. Sao lưu → $BACKUP"
run "umask 077 && mkdir -p '$BACKUP'"
for u in $UNITS; do run "cp /etc/systemd/system/$u.service '$BACKUP/'"; done
run "cp /etc/logrotate.d/cashback '$BACKUP/logrotate-cashback'"
run "pm2 save --force >/dev/null && cp /root/.pm2/dump.pm2 '$BACKUP/dump.pm2'"
run "crontab -u vu -l > '$BACKUP/crontab.vu'"
run "cp -p .env '$BACKUP/env.before' && chmod 600 '$BACKUP/env.before'"
run "git rev-parse HEAD > '$BACKUP/old_head.txt'"
if [ $DRY -eq 0 ]; then
cat > "$BACKUP/rollback.sh" <<EOF
#!/usr/bin/env bash
# Rollback PLAN-263 mức 2 — đưa hệ về $(git rev-parse --short HEAD). Chạy bằng root.
set -x
cd $ROOT
systemctl stop $UNITS
pm2 delete ${PM2_START//,/ } 2>/dev/null
# dữ liệu: dời ngược về gốc kho (trước khi reset code)
[ -d storage/data ] && [ ! -e data ] && mv storage/data data
[ -d storage/logs ] && [ ! -e logs ] && mv storage/logs logs
[ -d $LEGACY_CONTENT ] && [ ! -e content ] && mv $LEGACY_CONTENT content
mkdir -p reports/customer-agents
[ -f $STATE_DIR/status.json ] && mv $STATE_DIR/status.json reports/customer-agents/status.json
# file chưa theo git đã dời sang docs/reports: dời ngược (file theo git do git reset trả lại)
if [ -f $BACKUP/reports-untracked.txt ]; then
  while IFS= read -r f; do
    [ -e "docs/\$f" ] && mkdir -p "\$(dirname "\$f")" && mv "docs/\$f" "\$f"
  done < $BACKUP/reports-untracked.txt
fi
git reset --hard $(git rev-parse HEAD)
cp -p $BACKUP/env.before .env
cp $BACKUP/*.service /etc/systemd/system/ && systemctl daemon-reload
cp $BACKUP/logrotate-cashback /etc/logrotate.d/cashback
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
if [ $DRY -eq 0 ]; then
  sleep 3
  left=$(holders)
  [ -z "$left" ] || { echo "còn tiến trình mở file trong data/ logs/ content/ reports/:"; echo "$left"; false; }
fi

echo "== 3. Đổi code (fast-forward)"
if [ $DRY -eq 0 ]; then  # danh sách file reports/ chưa theo git, để dời và để rollback
  git ls-files --others --ignored --exclude-standard -- reports > "$BACKUP/reports-untracked.txt"
  git ls-files --others --exclude-standard -- reports >> "$BACKUP/reports-untracked.txt"
fi
run "git merge --ff-only $BRANCH"
STAGE=merged

echo "== 4. Dời dữ liệu (đổi tên thư mục, cùng ổ đĩa)"
run "mv data storage/data"
run "mv logs storage/logs"
if [ -d content ]; then run "mkdir -p storage/archive_legacy && mv content '$LEGACY_CONTENT'"; fi
if [ -f reports/customer-agents/status.json ]; then
  run "mkdir -p '$STATE_DIR' && mv reports/customer-agents/status.json '$STATE_DIR/status.json'"
fi
if [ $DRY -eq 1 ]; then
  echo "+ (dời $(git ls-files --others --ignored --exclude-standard -- reports | wc -l) file reports/ chưa theo git sang docs/reports/, giữ nguyên đường dẫn con)"
else
  while IFS= read -r f; do
    [ -e "$f" ] || continue
    [ ! -e "docs/$f" ] || { echo "docs/$f đã có — giữ nguyên $f"; continue; }
    mkdir -p "docs/$(dirname "$f")" && mv "$f" "docs/$f"
  done < "$BACKUP/reports-untracked.txt"
  find reports -depth -type d -empty -delete 2>/dev/null || true
  [ ! -d reports ] || { echo "   reports/ còn file, không xoá:"; find reports -type f | head -5; }
fi

echo "== 4b. .env, crontab, logrotate theo đường dẫn mới"
run "sed -i -E 's#^(CASHBACK_DB_PATH=\./)data/#\1storage/data/#; s#^(DB_PATH=/home/vu/toolsauto/)data/#\1storage/data/#' .env"
run "crontab -u vu -l | sed 's#>> logs/ai_reporter.log#>> storage/logs/ai_reporter.log#' | crontab -u vu -"
run "cp deploy/cashback/logrotate-cashback /etc/logrotate.d/cashback"

echo "== 5. Cài unit mới + khởi động"
for u in cashback-bot cashback-zalo cashback-web; do run "cp deploy/cashback/$u.service /etc/systemd/system/"; done
for u in store-bot store-api; do run "cp deploy/store/$u.service /etc/systemd/system/"; done
run "systemctl daemon-reload"
run "systemctl start $UNITS"
run "pm2 start ecosystem.config.js --only $PM2_START"
run "pm2 save --force"
STAGE=done

echo "== 6. Kiểm"
[ $DRY -eq 1 ] && { echo "(dry-run xong)"; exit 0; }
sleep 25
fail=0
systemctl is-active $UNITS store-web || fail=1
pm2 list
curl -fsS -o /dev/null -w "dashboard HTTP %{http_code}\n" http://127.0.0.1:8000/health || fail=1
curl -fsS -o /dev/null -w "store-web HTTP %{http_code}\n" http://127.0.0.1:3000/ || fail=1
for d in data logs content; do  # code nào còn trỏ đường dẫn cũ sẽ tạo lại thư mục ở gốc kho
  [ ! -e "$d" ] || { echo "!! $d/ lại xuất hiện ở gốc kho — còn chỗ trỏ đường dẫn cũ:"; find "$d" -type f | head -5; fail=1; }
done
for f in storage/logs/cashback_bot.log storage/logs/store_bot.log storage/logs/app.log; do
  [ -n "$(find "$f" -mmin -2 2>/dev/null)" ] || { echo "!! $f không có dòng mới trong 2 phút"; fail=1; }
done
grep -qE '^CASHBACK_DB_PATH=\./storage/data/cashback\.sqlite$' .env || { echo "!! .env chưa đổi CASHBACK_DB_PATH"; fail=1; }
pgrep -f "$ROOT/venv/bin/python -m cashback" >/dev/null && pgrep -f "$ROOT/venv/bin/python -m store" >/dev/null \
  || { echo "!! bot chưa chạy bằng venv/"; fail=1; }
for u in $UNITS; do
  journalctl -u "$u" --since "-2 min" --no-pager 2>/dev/null | grep -E "ModuleNotFoundError|ImportError|Traceback|OperationalError" && fail=1
done
tail -n 60 storage/logs/cashback_bot.log storage/logs/store_bot.log 2>/dev/null | grep -E "Traceback|OperationalError|unable to open" && fail=1
pm2 logs --nostream --lines 30 2>/dev/null | grep -E "ModuleNotFoundError|ImportError|unable to open database" && fail=1
if [ $fail -eq 0 ]; then echo "== XONG: mọi dịch vụ chạy trên storage/. Rollback nếu cần: bash $BACKUP/rollback.sh"
else echo "!! CÓ LỖI ở bước kiểm — xem trên. Rollback: bash $BACKUP/rollback.sh"; exit 1; fi
