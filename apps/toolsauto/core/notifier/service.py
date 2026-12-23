"""
Notifier Service — Gửi thông báo qua các kênh khác nhau (Telegram, Email, Webhook…).

Kiến trúc:
    TelegramClient     → Low-level API wrapper (telegram_client.py)
    TelegramNotifier   → toolsauto.core.notifier.telegram.py (kế thừa BaseNotifier)
    NotifierService    → Facade (gọi tất cả channels)
    MediaProcessor     → (legacy note) thumbnail helpers now in toolsauto.core.media.thumbnail

Dùng:
    from toolsauto.core.notifier.service import NotifierService, TelegramNotifier
    NotifierService.register(TelegramNotifier(config.TELEGRAM_BOT_TOKEN, config.TELEGRAM_CHAT_ID))
    NotifierService.notify_job_done(job)
"""
import logging
import os
from typing import Optional

from toolsauto.core.media import thumbnail as media_thumb
from toolsauto.core.notifier import BaseNotifier, TelegramNotifier
from toolsauto.core.notifier import formatting as nf
from toolsauto.constants import JobStatus


logger = logging.getLogger(__name__)

__all__ = ["NotifierService", "BaseNotifier", "TelegramNotifier"]


class NotifierService:
    """Facade gửi thông báo qua tất cả channels đã đăng ký."""

    _channels: list[BaseNotifier] = []

    @classmethod
    def register(cls, channel: BaseNotifier):
        """Đăng ký thêm 1 notification channel. Tránh trùng: cùng channel_key chỉ giữ 1."""
        key = getattr(channel, "channel_key", None) and channel.channel_key()
        if key:
            for ch in cls._channels:
                if getattr(ch, "channel_key", None) and ch.channel_key() == key:
                    logger.debug("Notifier already registered for key %s, skip duplicate.", key)
                    return
        cls._channels.append(channel)
        logger.info("Registered notifier: %s", type(channel).__name__)

    @classmethod
    def replace(cls, channel: BaseNotifier):
        """Thay channel cùng channel_key (sau khi đổi token/chat trên Settings)."""
        key = getattr(channel, "channel_key", None) and channel.channel_key()
        if key:
            cls._channels = [
                ch
                for ch in cls._channels
                if not (getattr(ch, "channel_key", None) and ch.channel_key() == key)
            ]
        cls._channels.append(channel)
        logger.info("Replaced notifier: %s (%s)", type(channel).__name__, key)

    @classmethod
    def unregister_prefix(cls, prefix: str) -> None:
        """Gỡ mọi channel có channel_key bắt đầu bằng prefix (vd. telegram:)."""
        before = len(cls._channels)
        cls._channels = [
            ch
            for ch in cls._channels
            if not (
                getattr(ch, "channel_key", None)
                and str(ch.channel_key() or "").startswith(prefix)
            )
        ]
        removed = before - len(cls._channels)
        if removed:
            logger.info("Unregistered %s notifier(s) with prefix %s", removed, prefix)

    @classmethod
    def _broadcast(cls, message: str):
        """Gửi text message tới tất cả channels."""
        for ch in cls._channels:
            try:
                ch.send(message)
            except Exception as e:
                logger.error("Notifier %s lỗi: %s", type(ch).__name__, e)

    @classmethod
    def _broadcast_photo(cls, photo_path: str, caption: str):
        """Gửi photo + caption tới tất cả channels."""
        for ch in cls._channels:
            try:
                ch.send_photo(photo_path, caption)
            except Exception as e:
                logger.error("Notifier %s photo lỗi: %s", type(ch).__name__, e)

    @classmethod
    def _broadcast_with_buttons(cls, message: str, buttons: list):
        """Gửi text + inline buttons tới tất cả channels."""
        for ch in cls._channels:
            try:
                ch.send_with_buttons(message, buttons)
            except Exception as e:
                logger.error("Notifier %s buttons lỗi: %s", type(ch).__name__, e)

    @classmethod
    def _broadcast_video(cls, video_path: str, caption: str, buttons: Optional[list] = None):
        """Gửi video + caption tới tất cả channels."""
        for ch in cls._channels:
            try:
                ch.send_video(video_path, caption, buttons)
            except Exception as e:
                logger.error("Notifier %s video lỗi: %s", type(ch).__name__, e)

    @classmethod
    def notify_job_done(cls, job, post_url: Optional[str] = None):
        """Thông báo khi job publish thành công (có thumbnail nếu là video)."""
        msg = nf.job_done_message(job, post_url)

        video_path = job.resolved_processed_media_path or job.resolved_media_path
        thumb_path = media_thumb.extract_thumbnail(video_path, job.id)

        if thumb_path:
            cls._broadcast_photo(thumb_path, msg)
            media_thumb.cleanup_thumbnail(thumb_path)
        else:
            cls._broadcast(msg)

    @classmethod
    def notify_job_failed(cls, job, error: str = ""):
        """Thông báo khi job thất bại (hết retry)."""
        cls._broadcast(nf.job_failed_message(job, error))

    @classmethod
    def notify_draft_ready(cls, job):
        """Thông báo khi AI Caption hoàn thành, kèm nút Approve/Cancel."""
        msg = nf.draft_ready_message(job)
        buttons = nf.draft_ready_buttons(job)

        video_path = job.resolved_processed_media_path or job.resolved_media_path
        sent_video = False
        if video_path and os.path.exists(video_path):
            try:
                if media_thumb.telegram_video_within_size_limit(video_path):
                    cls._broadcast_video(video_path, msg, buttons)
                    sent_video = True
                else:
                    file_size_mb = os.path.getsize(video_path) / (1024 * 1024)
                    logger.warning("NotifierService: Video %.1fMB exceeds 50MB Telegram limit.", file_size_mb)
            except Exception as e:
                logger.warning("NotifierService: Video send failed (%s), falling back to text.", e)
        if not sent_video:
            cls._broadcast_with_buttons(msg, buttons)

    @classmethod
    def notify_style_selection(cls, job):
        """Thông báo khi video viral mới được bốc về, yêu cầu user chọn style Caption."""
        msg = nf.style_selection_message(job)
        buttons = nf.style_selection_buttons(job)

        video_path = job.resolved_processed_media_path or job.resolved_media_path
        sent_video = False
        if video_path and os.path.exists(video_path):
            try:
                if media_thumb.telegram_video_within_size_limit(video_path):
                    cls._broadcast_video(video_path, msg, buttons)
                    sent_video = True
                else:
                    file_size_mb = os.path.getsize(video_path) / (1024 * 1024)
                    logger.warning("NotifierService: Video %.1fMB exceeds 50MB Telegram limit.", file_size_mb)
            except Exception as e:
                logger.warning("NotifierService: Video send failed (%s), falling back to text.", e)
        if not sent_video:
            cls._broadcast_with_buttons(msg, buttons)

    # Telegram cắt caption của tin có media ở 1024 ký tự (telegram_client.send_video làm
    # ``caption[:1024]``). Đo trên chuỗi HTML thô — dài hơn phần chữ Telegram hiển thị sau khi
    # bóc thẻ — nên ngưỡng này nghiêng về phía an toàn: thà tách sớm một nhịp còn hơn để Owner
    # dán ra một caption cụt đuôi, hoặc cắt giữa thẻ HTML làm Telegram trả 400 (mất cả tin).
    TELEGRAM_MEDIA_CAPTION_LIMIT = 1024

    @classmethod
    def notify_material_ready(
        cls,
        mat,
        media_path: Optional[str] = None,
        drive_path: Optional[str] = None,
        source_duration: Optional[float] = None,
    ):
        """
        ADR-022 + ADR-027 — material về ``READY`` (không account ⇒ không Job): Owner tải file
        đăng tay ngay trong Telegram.

        Gửi kèm **video** nếu file còn đó và dưới ngưỡng Telegram (giống
        ``notify_style_selection``), không thì gửi chữ. Tin mang luôn khối caption bấm-là-chép
        (ADR-027); nếu dài quá hạn caption của tin có media thì **tách hai tin** để khối
        caption không bao giờ bị cắt.

        Đây là thông báo *phụ* của một việc đã commit xong — mọi lỗi chỉ ghi log, KHÔNG BAO
        GIỜ raise ngược lên processor.
        """
        try:
            # ADR-035: đo Ở ĐÂY chứ không trong `formatting` — formatting là hàm thuần dựng
            # chuỗi; nhét subprocess vào đó thì mọi test dựng tin nhắn hoá thành test ffmpeg.
            duration = 0.0
            if media_path:
                try:
                    from toolsauto.core.media.thumbnail import media_info

                    duration = float(media_info(media_path).get("duration") or 0)
                except Exception:
                    duration = 0.0
            extra = {
                "duration": duration,
                "source_duration": source_duration,
                "phone_url": cls._phone_url(mat),
            }

            msg = nf.material_ready_message(mat, media_path, drive_path=drive_path, **extra)
            # ADR-042: Owner đăng tay xong bấm ngay trên tin — khỏi mở web, khỏi gõ lệnh.
            buttons = nf.material_ready_buttons(mat)
            with_video = (
                media_path
                and os.path.exists(media_path)
                and media_thumb.telegram_video_within_size_limit(media_path)
            )
            if not with_video:
                cls._broadcast_with_buttons(msg, buttons)
                return

            block = nf.material_caption_block(mat)
            if len(msg) > cls.TELEGRAM_MEDIA_CAPTION_LIMIT:
                # Chốt này TRƯỚC ĐÂY chỉ bật khi có caption AI. Nhưng riêng tiêu đề TikTok dài
                # cũng đủ đẩy phần đầu vượt 1024 — lúc đó `send_video` cắt `caption[:1024]` giữa
                # thẻ <i>, Telegram trả 400 và MẤT LUÔN cả tin lẫn video. Nay đo tổng, không đo
                # sự tồn tại của caption.
                cls._broadcast_video(
                    media_path,
                    nf.material_ready_message(
                        mat, media_path, with_caption=False, drive_path=drive_path, **extra
                    ),
                    buttons,
                )
                if block:
                    cls._broadcast(block)
            else:
                cls._broadcast_video(media_path, msg, buttons)
        except Exception as e:
            logger.warning("NotifierService: notify_material_ready lỗi (%s) — bỏ qua.", e)

    @staticmethod
    def _phone_url(mat) -> Optional[str]:
        """ADR-044 — link tải file về điện thoại; None khi Owner chưa đặt địa chỉ. Không raise."""
        try:
            from toolsauto.core import settings as runtime_settings

            base = (runtime_settings.get_str("PUBLIC_BASE_URL") or "").strip().rstrip("/")
            mid = getattr(mat, "id", None)
            if not base or not mid:
                return None
            return f"{base}/viral/{mid}/phone"
        except Exception:
            return None

    @classmethod
    def notify_caption_ready(cls, mat):
        """ADR-022 — AI viết caption xong (hoặc hỏng) cho material. Cùng nguyên tắc: không raise."""
        try:
            cls._broadcast(nf.caption_ready_message(mat))
        except Exception as e:
            logger.warning("NotifierService: notify_caption_ready lỗi (%s) — bỏ qua.", e)

    @classmethod
    def notify_bot_ready(cls):
        """ADR-034 — báo bộ nhận lệnh Telegram đã sống, để cái chết âm thầm của nó thấy được."""
        try:
            cls._broadcast(
                "🤖 <b>Bot đã sẵn sàng</b>\n"
                "Gõ /help xem lệnh, hoặc dán thẳng link TikTok/YouTube vào đây."
            )
        except Exception as e:
            logger.warning("NotifierService: notify_bot_ready lỗi (%s) — bỏ qua.", e)

    @classmethod
    def notify_account_invalid(cls, account_name: str, reason: str = ""):
        """Thông báo khi account bị vô hiệu hóa."""
        cls._broadcast(nf.account_invalid_message(account_name, reason))

    @classmethod
    def notify_worker_down(cls):
        """Thông báo khi worker không phản hồi."""
        cls._broadcast(nf.worker_down_message())

    @classmethod
    def notify_daily_summary(cls, db):
        """Báo cáo tổng hợp cuối ngày — số job theo trạng thái + metrics."""
        import time as time_mod
        from toolsauto.core.database.models import Job

        now = int(time_mod.time())
        since = now - 86400  # 24 hours ago

        recent = db.query(Job).filter(Job.created_at >= since).all()

        done = sum(1 for j in recent if j.status == JobStatus.DONE)
        failed = sum(1 for j in recent if j.status == JobStatus.FAILED)
        pending = sum(1 for j in recent if j.status == JobStatus.PENDING)
        draft = sum(1 for j in recent if j.status == JobStatus.DRAFT)
        running = sum(1 for j in recent if j.status == JobStatus.RUNNING)
        total = len(recent)

        total_views = sum(j.view_24h or 0 for j in recent if j.status == JobStatus.DONE)
        total_clicks = sum(j.click_count or 0 for j in recent if j.status == JobStatus.DONE)
        try:
            from toolsauto.core.database.models import ViralMaterial

            posted = db.query(ViralMaterial).filter(ViralMaterial.posted_at >= since).count()
        except Exception:
            posted = None

        cls._broadcast(nf.daily_summary_message(
            done, failed, pending, draft, running, total, total_views, total_clicks, posted,
        ))
