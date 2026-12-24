#!/usr/bin/env bash
# Mở TunoShop Sniper (app Windows) từ WSL. Đang mở sẵn thì không mở thêm.
set -euo pipefail

EXE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/bin/TunoShop-Sniper.exe"
SHA256=ad52ad0fbca546d65f463edc30e4bb532492803194d81c690e67291bcc63d01a  # bản 24/12/2026; đổi bản mới thì sửa dòng này
PS=/mnt/c/Windows/System32/WindowsPowerShell/v1.0/powershell.exe

[ -f "$EXE" ] || { echo "Thiếu $EXE (file nằm ngoài git, xem README.md)"; exit 1; }
echo "$SHA256  $EXE" | sha256sum --check --status || { echo "File .exe khác bản đã kiểm tra, không mở."; exit 1; }

WIN_EXE="$(wslpath -w "$EXE")"
cd /mnt/c
# Mở qua WMI: app không giữ ống xuất của terminal (mở kiểu thường thì lệnh này treo), đóng terminal app vẫn chạy.
"$PS" -NoProfile -Command "
[Console]::OutputEncoding = [Text.Encoding]::UTF8
\$p = Get-Process TunoShop-Sniper -ErrorAction SilentlyContinue | Select-Object -First 1
if (\$p) { \"Đang mở sẵn (PID \$(\$p.Id))\"; exit 0 }
\$r = Invoke-CimMethod Win32_Process -MethodName Create -Arguments @{ CommandLine = '\"$WIN_EXE\"'; CurrentDirectory = 'C:\\' }
if (\$r.ReturnValue -ne 0) { \"Không mở được, mã \$(\$r.ReturnValue)\"; exit 1 }
Start-Sleep 3
if (-not (Get-Process -Id \$r.ProcessId -ErrorAction SilentlyContinue)) { 'App tắt ngay khi mở'; exit 1 }
\"Đã mở (PID \$(\$r.ProcessId))\"
" < /dev/null | tr -d '\r'
