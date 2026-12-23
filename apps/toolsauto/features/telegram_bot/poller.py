import threading
import logging
import time
from toolsauto.features.telegram_bot.command_handler import TelegramCommandHandler
from toolsauto.features.telegram_bot.event_router import TelegramEventRouter

logger = logging.getLogger(__name__)

class TelegramPoller:
    LOCK_FILE = "/tmp/telegram_poller.lock"

    def __init__(self, bot_token: str, chat_id: str, poll_timeout: int = 30):
        from toolsauto.core.notifier.telegram_client import TelegramClient
        self.client = TelegramClient(bot_token, chat_id)
        self.authorized_chat_id = str(chat_id)
        self.poll_timeout = poll_timeout
        self._offset = 0
        self._running = False
        
        self.command_handler = TelegramCommandHandler(self.client)
        self.event_router = TelegramEventRouter(self.client, self.command_handler)

    def start(self):
        self._running = True
        self._register_menu()
        threading.Thread(target=self._poll_loop, daemon=True).start()
        logger.info("TelegramPoller started")

    def _register_menu(self) -> None:
        """Menu "/" = bảng lệnh trong code. Lỗi mạng không được chặn poller — chỉ ghi log."""
        try:
            ok = self.client.set_my_commands(self.command_handler.menu())
            logger.info("[Telegram] setMyCommands: %s (%d lệnh)", "ok" if ok else "THẤT BẠI", len(self.command_handler.menu()))
        except Exception as exc:
            logger.warning("[Telegram] Không đăng ký được menu lệnh: %s", exc)

    def stop(self):
        self._running = False

    def _poll_loop(self):
        while self._running:
            try:
                updates = self.client.get_updates(offset=self._offset, timeout=self.poll_timeout)
                if updates:
                    for u in updates:
                        self._process_update(u)
                        self._offset = u["update_id"] + 1
            except Exception as e:
                logger.error(f"Poller error: {e}")
                time.sleep(5)

    def _process_update(self, update: dict):
        # ADR-034: lọc CẢ callback_query, không riêng message. Trước đây nút bấm không bị lọc
        # theo chat — bot công khai với ai biết tên nó, mà từ nay tin nhắn link cũng làm tool
        # tải và xử lý hộ người lạ, nên siết luôn cho đều.
        if "message" in update:
            if str(update["message"].get("chat", {}).get("id")) != self.authorized_chat_id:
                return
        if "callback_query" in update:
            chat = update["callback_query"].get("message", {}).get("chat", {})
            if str(chat.get("id")) != self.authorized_chat_id:
                return
        self.event_router.dispatch(update)
