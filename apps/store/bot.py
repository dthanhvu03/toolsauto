"""Bot Telegram bán hàng số: khách mua bằng số dư, admin quản lý sản phẩm, kho, nạp tiền, khóa API đại lý.

Chỉ nhận chat riêng. Màn hình mở từ nút thì sửa tại chỗ; màn hình mở từ tin gõ thì gửi tin mới.
Thao tác chờ gõ chữ (số lượng, số tiền, nhập kho…) lưu ở state `await:<user_id>`.

Các màn nằm ở store/screens/; file này ghép lại thành một bot và chạy vòng nhận tin.
"""

from __future__ import annotations

import fcntl
import json
import logging
import threading
import time

import requests

from store import messages as msg
from store import referral, web_batch
from store.config import ConfigError, default_dotenv, load_settings
from store.db import StoreRepository
from store.fulfill import Fulfiller
from store.screens.admin import Admin
from store.screens.admin_input import AdminInput
from store.screens.base import Base
from store.screens.broadcast import Broadcast
from store.screens.browse import Browse
from store.screens.checkout import Checkout
from store.screens.common import (
    CLEANUP_EVERY_SEC,
    LOCK_PATH,
    RETRY_EVERY_SEC,
    TOPUP_EXPIRE_SEC,
    TOPUP_MANUAL_EXPIRE_SEC,
    logger,
)
from store.screens.ctv import Ctv
from store.screens.fulfillment import Fulfillment
from store.screens.inbox import Inbox
from store.screens.pricing_admin import PricingAdmin
from store.screens.shop_orders import ShopOrders
from store.screens.sources import Sources
from store.screens.supply import Supply
from store.screens.wallet import Wallet
from store.stars import financial_update
from store.suppliers import extra_suppliers
from store.telegram_api import TelegramApi
from store.upstream import FatCatClient, UpstreamError


class StoreBot(Inbox, Browse, ShopOrders, Checkout, Fulfillment, Supply, Wallet, Admin, Sources, Ctv, PricingAdmin, Broadcast, AdminInput, Base):
    """Một bot, chia màn theo file trong store/screens/."""


# ---------- chạy ----------

def _acquire_lock(path: str):
    handle = open(path, "w")
    try:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        handle.close()
        return None
    return handle


def run_background(bot: StoreBot, stop: threading.Event) -> None:
    """Luồng nền: gọi lại đơn FatCat đang chờ mỗi 10 giây, đồng bộ sản phẩm mỗi sync_seconds, dọn state mỗi giờ."""
    next_sync = 0.0
    next_cleanup = time.monotonic() + 60
    while not stop.is_set():
        if time.monotonic() >= next_cleanup:
            next_cleanup = time.monotonic() + CLEANUP_EVERY_SEC
            try:
                removed = bot.repo.cleanup_state(time.time())
                if removed:
                    logger.info("[Store] dọn %s khoá state cũ", removed)
            except Exception:
                logger.exception("[Store] dọn state lỗi")
        try:
            expired = bot.repo.expire_topups(TOPUP_EXPIRE_SEC if bot.sepay_auto() else TOPUP_MANUAL_EXPIRE_SEC)
            for topup_id in expired:
                bot.on_topup_expired(bot.repo.get_topup(topup_id))
            if expired:
                logger.info("[Store] huỷ %s mã nạp quá hạn", len(expired))
        except Exception:
            logger.exception("[Store] huỷ mã nạp quá hạn lỗi")
        try:
            bot.finish_lost_topups()
        except Exception:
            logger.exception("[Store] làm nốt mã nạp bị dừng giữa chừng lỗi")
        try:
            bot.check_reopen()
        except Exception:
            logger.exception("[Store] báo khách shop mở lại lỗi")
        try:
            bot.check_ctv_levels()
        except Exception:
            logger.exception("[Store] tự nâng mức CTV lỗi")
        try:
            web_batch.deliver(bot)
        except Exception:
            logger.exception("[Store] gửi lô duyệt từ web lỗi")
        try:
            bot.report_upsell()
        except Exception:
            logger.exception("[Store] báo cáo mời món lỗi")
        try:
            bot.check_promos()
        except Exception:
            logger.exception("[Store] dọn khuyến mãi hết giờ lỗi")
        try:
            bot.check_reserve()
        except Exception:
            logger.exception("[Store] nhập hàng dự trữ lỗi")
        try:
            bot.stars.recover()
        except Exception:
            logger.exception("[Stars] recovery failed; durable state retained")
        if bot.fulfiller.active:
            try:
                bot.retry_pending()
            except Exception:
                logger.exception("[Store] gọi lại đơn nguồn lỗi")
        if time.monotonic() >= next_sync:
            if bot.fulfiller.client is not None:
                try:
                    count, balance = bot.sync_upstream()
                    logger.info("[Store] đồng bộ FatCat: %s món, ví %s", count, balance)
                except UpstreamError as exc:
                    logger.warning("[Store] đồng bộ FatCat lỗi: %s", exc)
                except Exception:
                    logger.exception("[Store] đồng bộ FatCat lỗi")
            try:
                bot.sync_extras()
            except Exception:
                logger.exception("[Store] đồng bộ nguồn thêm lỗi")
            next_sync = time.monotonic() + bot.settings.sync_seconds
        stop.wait(RETRY_EVERY_SEC)


# A payment update that keeps failing is parked after this many tries so it cannot block every other customer.
FINANCIAL_UPDATE_MAX_ATTEMPTS = 5


def park_failed_update(bot: StoreBot, repo: StoreRepository, update: dict) -> None:
    """Save the raw update for manual handling and tell the admins. Never raises."""
    update_id = update.get("update_id")
    try:
        repo.set_state(f"dead_update:{update_id}", json.dumps(update, ensure_ascii=False))
    except Exception:
        logger.exception("[Store] không lưu được update %s vào dead_update", update_id)
    message = update.get("message") or {}
    sender = (message.get("from") or (update.get("pre_checkout_query") or {}).get("from") or {}).get("id")
    try:
        bot.notify_admins(
            "⚠️ Update thanh toán <b>{}</b> (khách <code>{}</code>) lỗi {} lần liền — đã bỏ qua để bot chạy tiếp.\n"
            "Bản gốc lưu ở state <code>dead_update:{}</code>, cần xử lý tay.".format(
                update_id, sender, FINANCIAL_UPDATE_MAX_ATTEMPTS, update_id)
        )
    except Exception:
        logger.exception("[Store] không báo được admin về update %s", update_id)


def run_forever(bot: StoreBot, repo: StoreRepository, telegram: TelegramApi) -> None:
    offset = int(repo.get_state("tg_offset") or 0)
    failures: dict[int, int] = {}
    while True:
        try:
            updates = telegram.get_updates(offset)
        except (requests.RequestException, ValueError) as exc:
            logger.warning("[Store] getUpdates lỗi: %s", type(exc).__name__)
            time.sleep(5)
            continue
        for update in updates:
            next_offset = max(offset, int(update.get("update_id", 0)) + 1)
            try:
                bot.handle_update(update)
            except Exception:
                # Mua hàng là một giao dịch DB: lỗi giữa chừng không mất tiền; khách xem lại ở 🧾 Đơn hàng.
                logger.exception("[Store] xử lý update %s lỗi", update.get("update_id"))
                if financial_update(update):
                    update_id = int(update.get("update_id", 0))
                    failures[update_id] = failures.get(update_id, 0) + 1
                    if failures[update_id] < FINANCIAL_UPDATE_MAX_ATTEMPTS:
                        # Do not acknowledge this or higher updates until financial persistence succeeds.
                        time.sleep(1)
                        break
                    logger.error("[Store] update thanh toán %s lỗi %s lần — chuyển dead_update",
                                 update_id, failures[update_id])
                    park_failed_update(bot, repo, update)
                    failures.pop(update_id, None)
            repo.set_state("tg_offset", str(next_offset))
            offset = next_offset


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [Store] %(levelname)s %(message)s")
    try:
        settings = load_settings(dotenv_path=default_dotenv())
    except ConfigError as exc:
        logger.error("%s", exc)
        raise SystemExit(2) from exc
    lock = _acquire_lock(LOCK_PATH)
    if lock is None:
        logger.error("đã có một store bot khác đang chạy")
        raise SystemExit(3)

    repo = StoreRepository(settings.db_path, referral.parse(settings.referral_links))
    repo.migrate()
    telegram = TelegramApi(settings.bot_token)
    me = telegram.get_me()
    if not me or not me.get("username"):
        logger.error("không gọi được getMe: kiểm tra STORE_BOT_TOKEN và mạng")
        raise SystemExit(1)
    telegram.set_my_commands(msg.BOT_COMMANDS)
    for admin_id in settings.admin_ids:
        telegram.set_my_commands(msg.ADMIN_COMMANDS, {"type": "chat", "chat_id": admin_id})
    client = FatCatClient(settings.fatcat_api_url, settings.fatcat_api_key) if settings.fatcat_api_key else None
    bot = StoreBot(settings, repo, telegram, me["username"],
                   fulfiller=Fulfiller(repo, client, settings.fatcat_discount_bps, extra_suppliers(settings)))
    bot.stars.ledger.recover_interrupted()
    bot.chat_ai_enabled = True  # Xingchi primary + 9Router fallback (pipeline)
    threading.Thread(target=run_background, args=(bot, threading.Event()), name="store-bg", daemon=True).start()
    logger.info("store bot @%s sẵn sàng (nguồn FatCat: %s, chat_ai: bật)", me["username"],
                "bật" if client else "tắt")
    run_forever(bot, repo, telegram)
