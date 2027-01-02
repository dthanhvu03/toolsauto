"""Sinh icons.svg từ lucide-react (ISC) trong apps/console/node_modules (PLAN-207).

Chạy: python apps/store/site/ui/build_icons.py leaf,search,... (tên biểu tượng Lucide, cách nhau dấu phẩy).
Thêm biểu tượng: chạy lại với danh sách cũ (các id «i-…» trong icons.svg) cộng tên mới.
"""

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
SRC = ROOT / "apps/console/node_modules/lucide-react/dist/esm/icons"
OUT = Path(__file__).resolve().parent / "icons.svg"


def build(names: list[str]) -> str:
    package = (ROOT / "apps/console/node_modules/lucide-react/package.json").read_text(encoding="utf-8")
    version = re.search(r'"version":\s*"([^"]+)"', package).group(1)
    lines = [f"<!-- Lucide v{version} (ISC License, Copyright (c) Lucide Contributors; https://lucide.dev). Sinh bằng "
             "apps/store/site/ui/build_icons.py (PLAN-207): chỉ các biểu tượng web dùng. -->",
             '<svg xmlns="http://www.w3.org/2000/svg" aria-hidden="true" width="0" height="0" style="position:absolute">'
             "<defs>"]
    for name in names:
        body = (SRC / f"{name}.js").read_text(encoding="utf-8").split("createLucideIcon(", 1)[1]
        parts = []
        for tag, attrs in re.findall(r'\[\s*"(\w+)",\s*\{(.*?)\}\s*\]', body, re.S):
            pairs = [(k, v) for k, v in re.findall(r'(\w+):\s*"([^"]*)"', attrs) if k != "key"]
            parts.append(f"<{tag} " + " ".join(f'{k}="{v}"' for k, v in pairs) + "/>")
        if not parts:
            raise SystemExit(f"không đọc được biểu tượng {name}")
        lines.append(f'<symbol id="i-{name}" viewBox="0 0 24 24">{"".join(parts)}</symbol>')
    lines.append("</defs></svg>")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    OUT.write_text(build(sys.argv[1].split(",")), encoding="utf-8")
