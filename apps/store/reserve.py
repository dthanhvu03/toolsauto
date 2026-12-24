"""Thư mục hàng dự trữ (PLAN-267): app TunoShop Sniper lưu file .txt vào đây, bot tự nhập kho rồi giao cho khách.

App đặt tên `<tên hoặc mã món>_x<số lượng>_….txt`, mỗi dòng một tài khoản. Bot chỉ nhập khi biết chắc file thuộc món
nào và số dòng đúng bằng số lượng ghi trên tên file. Không chắc thì để nguyên file và báo admin một lần. File không theo
mẫu (hoặc bot không nhận ra món) sang `CAN-XEM/`; admin xem rồi bỏ vào thư mục con tên bắt đầu bằng số món trong bot,
ví dụ `39` hay `39 - Muse 4B`: khi đó admin đã xác nhận món nên bot không so số lượng nữa.

Nhập xong, lô gốc sang `da-nhap/`, còn mỗi tài khoản có một file riêng nằm theo trạng thái (`mirror`): `CON-HANG`,
`DA-GIAO`, `LOI-NGUNG-BAN`. DB là sổ chính, thư mục chỉ phản chiếu. Riêng một việc đi chiều ngược lại: admin kéo file vào
`LOI-NGUNG-BAN` thì bot ngừng bán tài khoản đó. Nội dung file là tài khoản khách sẽ nhận: không ghi ra log.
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
SELLING_DIR = "CON-HANG"
SOLD_DIR = "DA-GIAO"
STOPPED_DIR = "LOI-NGUNG-BAN"
REVIEW_DIR = "CAN-XEM"
GUIDE = "DOC-TRUOC.txt"
GUIDE_TEXT = """KHO DU TRU AI STORE

App TunoShop Sniper luu lo hang vao thu muc nay. Bot tu tach moi tai khoan thanh mot file.

CON-HANG        dang ban
DA-GIAO         da giao cho khach, ten file co so don
LOI-NGUNG-BAN   khong ban nua. Keo file tu CON-HANG sang day la bot ngung ban tai khoan do
CAN-XEM         lo bot chua nhap duoc. Tao thu muc ten la so cua mon (vi du 39) roi bo file vao do
da-nhap         file lo goc, chi de doi chieu

Xoa file trong CON-HANG khong lam bot ngung ban: bot se tao lai file.
Sua noi dung file cung khong doi hang trong bot.
"""
SETTLE_SEC = 3  # app có thể đang ghi dở
MAX_BYTES = 2_000_000
APP_NAME = re.compile(r"^(?P<goods>.+)_x(?P<quantity>\d+)_[^_].*$", re.IGNORECASE)
ITEM_NAME = re.compile(r"^(?:don-\d+_)?\d+-[^_]*_(\d{6,})_")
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


def _move(path: Path, folder: Path, name: str | None = None) -> None:
    """Chuyển file, không bao giờ ghi đè file đang có."""
    folder.mkdir(exist_ok=True)
    target = folder / (name or path.name)
    if target.exists():
        target = folder / f"{target.stem}-{time.time_ns()}{target.suffix}"
    path.rename(target)


def item_name(item: dict) -> str:
    """`55-MUSE-AI-TK-TRANG_000012_email.txt`: số món, tên món, số tài khoản trong kho, email (hoặc phần đầu nội dung)."""
    plain = unicodedata.normalize("NFD", item["name"].replace("đ", "d").replace("Đ", "D"))
    plain = "".join(c for c in plain if unicodedata.category(c) != "Mn")
    goods = re.sub(r"[^A-Za-z0-9]+", "-", plain).strip("-")[:40]
    who = re.sub(r"[^A-Za-z0-9@.+-]+", "-", re.split(r"[|\s]", item["content"], maxsplit=1)[0])[:60].strip("-.")
    return f"{item['product_id']}-{goods}_{item['id']:06d}_{who or 'hang'}.txt"


def _items_in(folder: Path) -> dict[int, list[Path]]:
    """{số tài khoản: các file} trong một thư mục trạng thái. File lạ thì bỏ qua, không đụng tới."""
    found: dict[int, list[Path]] = {}
    for entry in folder.iterdir() if folder.is_dir() else ():
        number = ITEM_NAME.match(entry.name)
        if number and entry.is_file() and not entry.is_symlink():
            found.setdefault(int(number.group(1)), []).append(entry)
    return found


def mirror(repo: StoreRepository, root: Path) -> list[dict]:
    """Đưa thư mục về đúng trạng thái trong DB. Trả các tài khoản vừa ngừng bán vì admin kéo vào `LOI-NGUNG-BAN`."""
    for name in (SELLING_DIR, SOLD_DIR, STOPPED_DIR, REVIEW_DIR):
        (root / name).mkdir(exist_ok=True)
    if not (root / GUIDE).exists():
        (root / GUIDE).write_text(GUIDE_TEXT, encoding="utf-8")
    dragged = set(_items_in(root / STOPPED_DIR))
    selling = repo.reserve_items()
    stopped = set(repo.stop_reserve([item["id"] for item in selling if item["id"] in dragged]))
    selling_ids = {item["id"] for item in selling} - stopped
    shown = _items_in(root / SELLING_DIR)
    for item in repo.reserve_items([i for i in shown if i not in selling_ids]):
        sold = item["status"] == "sold"
        if item["status"] == "available":
            continue  # vừa nhập sau lúc đọc danh sách
        for path in shown[item["id"]]:
            try:
                _move(path, root / (SOLD_DIR if sold else STOPPED_DIR),
                      f"don-{item['order_id']}_{path.name}" if sold else None)
            except OSError as exc:  # file đang mở trên Windows: lượt sau chuyển
                logger.info("[Store] dự trữ: chưa chuyển được file trạng thái (%s)", type(exc).__name__)
    for item in selling:
        if item["id"] in selling_ids and item["id"] not in shown:
            (root / SELLING_DIR / item_name(item)).write_text(item["content"] + "\n", encoding="utf-8")
    return [item for item in selling if item["id"] in stopped]


def _files(root: Path) -> list[tuple[Path, int | None]]:
    """(file, số món theo thư mục con hoặc None), cũ trước."""
    found = []
    for entry in root.iterdir():
        if entry.is_symlink():
            continue
        if entry.is_file():
            if entry.name != GUIDE:
                found.append((entry, None))
        elif entry.is_dir() and (number := PRODUCT_DIR.match(entry.name)):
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
            if number is None and len(lines) != int(parts["quantity"]):
                raise ValueError(f"tên file ghi {int(parts['quantity'])} món mà trong file có {len(lines)} dòng")
        except ValueError as exc:
            results.append(Refused(name, str(exc)))
            try:
                _move(path, root / REVIEW_DIR)
            except OSError as error:
                logger.warning("[Store] dự trữ: chưa chuyển được file cần xem (%s)", type(error).__name__)
            continue
        except OSError as exc:  # Windows đang khoá file: lượt sau thử lại
            logger.info("[Store] dự trữ: chưa đọc được một file (%s)", type(exc).__name__)
            continue
        added, skipped, _ = repo.add_stock(product.id, lines)
        try:
            _move(path, root / DONE_DIR)
        except OSError as exc:
            logger.warning("[Store] dự trữ: chưa chuyển được một file đã nhập (%s)", type(exc).__name__)
            if not added:
                continue  # đã báo ở lượt nhập được hàng
        results.append(Imported(name, product.id, added, skipped))
    return results
