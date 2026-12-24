"""Thư mục hàng dự trữ (PLAN-267): app TunoShop Sniper lưu file .txt vào đây, bot tự nhập kho rồi giao cho khách.

App đặt tên `<tên hoặc mã món>_x<số lượng>_….txt`, mỗi dòng một tài khoản. Bot chỉ nhập khi biết chắc file thuộc món
nào và số dòng đúng bằng số lượng ghi trên tên file. Không chắc thì để nguyên file và báo admin một lần. File không theo
mẫu (hoặc bot không nhận ra món): bỏ vào thư mục con tên bắt đầu bằng số món trong bot, ví dụ `39` hay `39 - Muse 4B`.

Nhập xong, file được chuyển vào `da-nhap/`. Nội dung file là tài khoản khách sẽ nhận: không ghi ra log.
"""

from __future__ import annotations

import logging
import re
import time
import unicodedata
from dataclasses import dataclass
from pathlib import Path

from store.db import Product, StoreRepository, clean_lines
from store.suppliers import TUNO

logger = logging.getLogger("store")

DONE_DIR = "da-nhap"
SETTLE_SEC = 3  # app có thể đang ghi dở
MAX_BYTES = 2_000_000
APP_NAME = re.compile(r"^(?P<goods>.+)_x(?P<quantity>\d+)_[^_].*$", re.IGNORECASE)
PRODUCT_DIR = re.compile(r"^#?(\d+)(?!\d)")


@dataclass(frozen=True)
class Imported:
    file: str
    product_id: int
    added: int
    skipped: int  # trùng, hoặc đã giao cho khách


@dataclass(frozen=True)
class Refused:
    file: str
    reason: str


def _key(text: str) -> str:
    text = unicodedata.normalize("NFD", text.lower().replace("đ", "d"))
    return re.sub(r"[^a-z0-9]", "", text)


def _app_key(text: str) -> str:
    """Như app đặt tên file: chữ có dấu bị bỏ hẳn («TRẮNG» → «TR_NG»), không đổi về chữ không dấu."""
    return re.sub(r"[^a-z0-9]", "", unicodedata.normalize("NFC", text).lower())


def _name_keys(name: str) -> set[str]:
    """Các cách viết tên món, có và không có phần bảo hành bot tự thêm."""
    bare = re.sub(r"\(\s*BH[^)]*\)\s*$", "", name, flags=re.I)
    return {key(text) for key in (_key, _app_key) for text in (name, bare)}


def match(goods: str, products: list[Product]) -> Product | None:
    """Món TunoShop ứng với phần đầu tên file: trùng mã món, hoặc trùng tên (có / không có phần bảo hành bot tự thêm).
    Hai món cùng khớp thì coi như không biết."""
    wanted = _key(goods)
    if not wanted:
        return None
    ours = [p for p in products if p.supplier == TUNO and p.upstream_id is not None]
    by_ref = [p for p in ours if _key(p.upstream_ref or "") == wanted]
    found = by_ref or [p for p in ours if wanted in _name_keys(p.name)]
    return found[0] if len(found) == 1 else None


def _read(path: Path) -> list[str] | None:
    """Các dòng hàng trong file; None = app còn đang ghi, để lượt sau."""
    before = path.stat()
    if time.time() - before.st_mtime < SETTLE_SEC:
        return None
    if before.st_size > MAX_BYTES:
        raise ValueError("file quá lớn")
    data = path.read_bytes()
    if path.stat().st_size != before.st_size:
        return None
    try:
        return clean_lines(data.decode("utf-8-sig").splitlines())
    except UnicodeDecodeError as exc:
        raise ValueError("không đọc được chữ trong file") from exc


def _archive(root: Path, path: Path) -> None:
    done = root / DONE_DIR
    done.mkdir(exist_ok=True)
    target = done / path.name
    if target.exists():
        target = done / f"{path.stem}-{time.time_ns()}{path.suffix}"
    path.rename(target)


def _files(root: Path) -> list[tuple[Path, int | None]]:
    """(file, số món theo thư mục con hoặc None), cũ trước."""
    found = []
    for entry in root.iterdir():
        if entry.is_symlink():
            continue
        if entry.is_file():
            found.append((entry, None))
        elif entry.is_dir() and entry.name != DONE_DIR and (number := PRODUCT_DIR.match(entry.name)):
            found += [(f, int(number.group(1))) for f in entry.iterdir() if f.is_file() and not f.is_symlink()]
    return sorted((x for x in found if x[0].suffix.lower() == ".txt"), key=lambda x: (x[0].stat().st_mtime, x[0].name))


def scan(repo: StoreRepository, root: Path) -> list[Imported | Refused]:
    """Nhập mọi file sẵn sàng. Ghi DB trước rồi mới chuyển file: chết giữa chừng thì lượt sau nhập lại, hàng trùng tự bỏ."""
    files = _files(root)
    if not files:
        return []
    products = repo.list_products(include_inactive=True)
    results: list[Imported | Refused] = []
    for path, number in files:
        name = path.name
        try:
            lines = _read(path)
            if lines is None:
                continue
            parts = APP_NAME.match(path.stem)
            product = (next((p for p in products if p.id == number and not p.contact_only), None) if number is not None
                       else match(parts["goods"], products) if parts else None)
            if product is None:
                raise ValueError("không có món này trong bot" if number is not None else "không nhận ra món nào")
            if not lines:
                raise ValueError("file trống")
            if parts and len(lines) != int(parts["quantity"]):
                raise ValueError(f"tên file ghi {int(parts['quantity'])} món mà trong file có {len(lines)} dòng")
        except ValueError as exc:
            results.append(Refused(name, str(exc)))
            continue
        except OSError as exc:  # Windows đang khoá file: lượt sau thử lại
            logger.info("[Store] dự trữ: chưa đọc được một file (%s)", type(exc).__name__)
            continue
        added, skipped, _ = repo.add_stock(product.id, lines)
        try:
            _archive(root, path)
        except OSError as exc:
            logger.warning("[Store] dự trữ: chưa chuyển được một file đã nhập (%s)", type(exc).__name__)
            if not added:
                continue  # đã báo ở lượt nhập được hàng
        results.append(Imported(name, product.id, added, skipped))
    return results
