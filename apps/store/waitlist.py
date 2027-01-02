"""Khách hẹn báo khi một món có hàng lại (PLAN-293). State `want:<món>:<khách>` = lúc hẹn; báo xong thì xoá."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from store.db import StoreRepository

KEY = "want:"
KEEP = timedelta(days=30)  # hẹn lâu quá thì thôi, khách đã quên


def _key(product_id: int, user_id: int) -> str:
    return f"{KEY}{product_id}:{user_id}"


def waiting(repo: StoreRepository, product_id: int, user_id: int) -> bool:
    return repo.get_state(_key(product_id, user_id)) is not None


def toggle(repo: StoreRepository, product_id: int, user_id: int) -> bool:
    """Đảo hẹn / bỏ hẹn. Trả True nếu sau khi đảo là đang hẹn."""
    if waiting(repo, product_id, user_id):
        drop(repo, product_id, user_id)
        return False
    repo.set_state(_key(product_id, user_id), datetime.now(timezone.utc).isoformat(timespec="seconds"))
    return True


def drop(repo: StoreRepository, product_id: int, user_id: int) -> None:
    repo.delete_state(_key(product_id, user_id))


def by_product(repo: StoreRepository) -> dict[int, list[int]]:
    """{món: khách đang hẹn}; hẹn quá KEEP thì xoá luôn."""
    oldest = (datetime.now(timezone.utc) - KEEP).isoformat(timespec="seconds")
    found: dict[int, list[int]] = {}
    for key, at in repo.states_with_prefix(KEY).items():
        product_id, user_id = map(int, key.removeprefix(KEY).split(":"))
        if at < oldest:
            drop(repo, product_id, user_id)
        else:
            found.setdefault(product_id, []).append(user_id)
    return found
