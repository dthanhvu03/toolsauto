"""
TelegramClient — Low-level Telegram Bot API wrapper.

Tách riêng API call khỏi business logic (NotifierService).
Chỉ chịu trách nhiệm: gọi HTTP → Telegram server → trả kết quả.

Dùng:
    from toolsauto.core.notifier.telegram_client import TelegramClient
    client = TelegramClient(bot_token, chat_id)
    client.send_message("Hello!")
    client.send_photo("/path/to/img.jpg", "Caption here")
"""
import os
import time

import httpx
import logging
from typing import Optional

logger = logging.getLogger(__name__)

# Retry config
MAX_RETRIES = 2
RETRY_DELAY = 3  # seconds
REQUEST_TIMEOUT = 30  # seconds


class TelegramClient:
    """Low-level Telegram Bot API wrapper with retry logic."""

    def __init__(self, bot_token: str, chat_id: str):
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.base_url = f"https://api.telegram.org/bot{bot_token}"

    # ─── Public API ───────────────────────────────

    def send_message(
        self,
        text: str,
        parse_mode: str = "HTML",
        disable_preview: bool = True,
        reply_markup: Optional[dict] = None,
    ) -> Optional[dict]:
        """Gửi text message. Trả response dict hoặc None nếu thất bại."""
        import json as json_mod
        data = {
            "chat_id": self.chat_id,
            "text": text,
            "parse_mode": parse_mode,
            "disable_web_page_preview": disable_preview,
        }
        if reply_markup:
            data["reply_markup"] = json_mod.dumps(reply_markup)
        return self._request("sendMessage", data=data)

    def send_photo(
        self,
        photo_path: str,
        caption: str = "",
        parse_mode: str = "HTML",
        reply_markup: Optional[dict] = None,
    ) -> Optional[dict]:
        """Gửi ảnh + caption. Trả response dict hoặc None nếu thất bại."""
        import json as json_mod
        data = {
            "chat_id": self.chat_id,
            "caption": caption[:1024],  # Telegram caption limit
            "parse_mode": parse_mode,
        }
        if reply_markup:
            data["reply_markup"] = json_mod.dumps(reply_markup)

        try:
            with open(photo_path, "rb") as f:
                files = {"photo": (photo_path.split("/")[-1], f, "image/jpeg")}
                return self._request("sendPhoto", data=data, files=files)
        except FileNotFoundError:
            logger.warning("Photo not found: %s — fallback to text", photo_path)
            return self.send_message(caption, parse_mode=parse_mode)

    def send_video(
        self,
        video_path: str,
        caption: str = "",
        parse_mode: str = "HTML",
        reply_markup: Optional[dict] = None,
    ) -> Optional[dict]:
        """Gửi video + caption. Trả response dict hoặc None nếu thất bại."""
        import json as json_mod
        data = {
            "chat_id": self.chat_id,
            "caption": caption[:1024],  # Telegram caption limit
            "parse_mode": parse_mode,
        }
        # ADR-035: thiếu `duration` thì Telegram hiện `0:00` trên khung video. Đo ở tầng client
        # nên MỌI chỗ gửi video đều được, không riêng tin "video sẵn sàng". Đo hỏng ⇒ bỏ ba
        # tham số này, gửi như cũ.
        try:
            from toolsauto.core.media.thumbnail import media_info

            probe = media_info(video_path)
            if probe.get("duration"):
                data["duration"] = int(probe["duration"])
            if probe.get("width") and probe.get("height"):
                data["width"], data["height"] = int(probe["width"]), int(probe["height"])
        except Exception:
            pass
        if reply_markup:
            data["reply_markup"] = json_mod.dumps(reply_markup)

        try:
            with open(video_path, "rb") as f:
                # Telegram supports mp4 and some other formats, mp4 is safest
                files = {"video": (video_path.split("/")[-1], f, "video/mp4")}
                # For video, increase timeout to 120s due to upload times
                return self._request("sendVideo", data=data, files=files, custom_timeout=120)
        except FileNotFoundError:
            logger.warning("Video not found: %s — fallback to text", video_path)
            return self.send_message(caption, parse_mode=parse_mode, reply_markup=reply_markup)

    def answer_callback_query(
        self,
        callback_query_id: str,
        text: str = "",
        show_alert: bool = False,
    ) -> Optional[dict]:
        """Trả lời callback query (khi user click inline button)."""
        data = {
            "callback_query_id": callback_query_id,
            "text": text,
            "show_alert": show_alert,
        }
        return self._request("answerCallbackQuery", data=data)

    def edit_message_reply_markup(
        self,
        message_id: int,
        reply_markup: Optional[dict] = None,
    ) -> Optional[dict]:
        """Xóa hoặc thay inline keyboard sau khi user đã click."""
        import json as json_mod
        data = {
            "chat_id": self.chat_id,
            "message_id": message_id,
        }
        if reply_markup:
            data["reply_markup"] = json_mod.dumps(reply_markup)
        else:
            data["reply_markup"] = json_mod.dumps({"inline_keyboard": []})
        return self._request("editMessageReplyMarkup", data=data)

    MAX_DOWNLOAD_BYTES = 20 * 1024 * 1024  # Bot API không cho bot tải file lớn hơn

    def download_file(self, file_id: str, dest_path: str) -> Optional[str]:
        """
        Tải file người dùng gửi vào chat (PLAN-106 P4: video tự quay → Studio) về ``dest_path``.
        ``None`` khi Telegram từ chối (quá 20 MB, file_id hỏng) hoặc tải hỏng — không để file dở.
        """
        info = self._request("getFile", data={"file_id": file_id})
        file_path = (info or {}).get("file_path")
        if not file_path:
            return None
        url = f"https://api.telegram.org/file/bot{self.bot_token}/{file_path}"
        tmp = dest_path + ".part"
        try:
            with httpx.stream("GET", url, timeout=120) as resp:
                if resp.status_code != 200:
                    logger.warning("Telegram download %s: HTTP %s", file_path, resp.status_code)
                    return None
                with open(tmp, "wb") as fh:
                    for chunk in resp.iter_bytes(1024 * 1024):
                        fh.write(chunk)
            os.replace(tmp, dest_path)
            return dest_path
        except Exception as e:
            logger.warning("Telegram download %s failed: %s", file_path, e)
            return None
        finally:
            if os.path.exists(tmp):
                os.remove(tmp)

    def get_updates(self, offset: int = 0, timeout: int = 30) -> list:
        """
        Long-poll Telegram for new updates.
        Blocks up to `timeout` seconds waiting for new messages/callbacks.
        Returns list of update dicts. Empty list on error/timeout.
        """
        url = f"{self.base_url}/getUpdates"
        try:
            resp = httpx.get(url, params={
                "offset": offset,
                "timeout": timeout,
                "allowed_updates": '["callback_query","message"]',
            }, timeout=timeout + 10)  # HTTP timeout > long-poll timeout
            if resp.status_code == 200:
                result = resp.json()
                if result.get("ok"):
                    return result.get("result", [])
            return []
        except Exception as e:
            logger.warning("getUpdates failed: %s", e)
            return []

    def set_my_commands(self, commands: list[dict]) -> bool:
        """
        Đăng ký menu lệnh (nút "/" trong Telegram). ``commands`` = ``[{"command", "description"}]``.

        Menu do BotFather cài tay sẽ lệch dần với code (2026-09-11: quảng cáo /done, /failed
        không tồn tại; thiếu /sansang, /moi…). Gọi API này lúc khởi động thì menu luôn là
        chính bảng lệnh trong code. Telegram: tên 1-32 ký tự thường, mô tả 3-256 ký tự.
        """
        import json as json_mod

        result = self._request("setMyCommands", data={"commands": json_mod.dumps(commands)})
        return result is not None

    def delete_webhook(self) -> bool:
        """Xóa webhook để chuyển sang polling mode. Gọi 1 lần khi khởi động."""
        result = self._request("deleteWebhook", data={"drop_pending_updates": False})
        if result is not None:
            logger.info("Telegram webhook deleted — polling mode active")
            return True
        return False

    # ─── Internal ─────────────────────────────────

    def _request(
        self,
        method: str,
        data: dict,
        files: Optional[dict] = None,
        custom_timeout: Optional[int] = None,
    ) -> Optional[dict]:
        """HTTP POST to Telegram Bot API with retry logic."""
        url = f"{self.base_url}/{method}"
        actual_timeout = custom_timeout or REQUEST_TIMEOUT

        for attempt in range(MAX_RETRIES):
            try:
                if files:
                    resp = httpx.post(url, data=data, files=files, timeout=actual_timeout)
                else:
                    resp = httpx.post(url, json=data, timeout=actual_timeout)

                if resp.status_code == 200:
                    result = resp.json()
                    if result.get("ok"):
                        return result.get("result")
                    logger.warning("Telegram API not ok: %s", result.get("description", ""))
                    return None

                # Rate limit → wait and retry
                if resp.status_code == 429:
                    retry_after = resp.json().get("parameters", {}).get("retry_after", 5)
                    logger.warning("Telegram rate limited. Retry after %ds", retry_after)
                    time.sleep(retry_after)
                    continue

                logger.warning("Telegram %s error %s: %s", method, resp.status_code, resp.text[:200])
                return None

            except Exception as e:
                if attempt < MAX_RETRIES - 1:
                    logger.warning("Telegram %s attempt %d failed: %s — retry in %ds",
                                   method, attempt + 1, e, RETRY_DELAY)
                    time.sleep(RETRY_DELAY)
                else:
                    logger.error("Telegram %s failed after %d attempts: %s",
                                 method, MAX_RETRIES, e)
                    return None

        return None
