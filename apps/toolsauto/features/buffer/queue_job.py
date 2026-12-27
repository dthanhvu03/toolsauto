"""Xếp video reup + caption AI vào hàng chờ Buffer. Gọi từ nút Telegram.

Job platform=buffer, không account. Publisher Facebook chỉ lấy job facebook nên không đụng.
File reup không ghi vào media_path — dọn file job DONE sẽ xóa nhầm bản Buffer còn phải tải.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime
from pathlib import Path

from sqlalchemy.exc import IntegrityError

from toolsauto.config import RUNTIME_CONFIG_DIR
from toolsauto.constants import JobStatus, ViralStatus
from toolsauto.core.database.models import Job, ViralMaterial
from toolsauto.core.database.models.base import now_ts
from toolsauto.core.settings import safe_mode_on
from toolsauto.features.buffer import send_guard, video_page
from toolsauto.features.buffer.adapter import UNCERTAIN, BufferAdapter
from toolsauto.features.buffer.client import BufferError
from toolsauto.features.buffer.when import accept_ts, due_iso, format_due, format_ict

logger = logging.getLogger(__name__)

# Buffer cần vài phút sau giờ hẹn mới đăng xong; trong khoảng này bài vẫn chiếm chỗ trong hàng chờ 10 bài.
QUEUE_GRACE_SEC = 15 * 60
# Một lần gửi Buffer chỉ mất vài giây; RUNNING lâu hơn mức này là tiến trình chết giữa chừng (PLAN-162).
STUCK_RUNNING_SEC = 30 * 60
# Bài Buffer đã nhận nhưng tới giờ đăng thì hỏng (sync_posted ghi vào Job.last_error).
PUBLISH_ERROR_PREFIX = "Buffer báo lỗi đăng bài"
# Trang hỏng liên tiếp bấy nhiêu bài thì ngừng xếp thêm, chỉ giữ một bài thử.
FAILING_STREAK = 3
# Lệnh tạo bài đứt giữa chừng: Buffer có thể đã nhận. Lần xếp sau phải hỏi Buffer trước khi tạo lại (PLAN-261).
UNSURE_PREFIX = "Chưa rõ Buffer đã nhận bài chưa"
STUCK_PREFIX = "Kẹt RUNNING"
_CHECKED = " [đã hỏi Buffer: chưa có bài]"
PROBE_WAIT_SEC = 24 * 3600
# Chủ bot tự bỏ bài: vòng tự xếp không được hẹn lại video này vào kênh đó, chỉ hẹn tay mới chạy tiếp (PLAN-271).
CANCEL_NOTE = "Chủ bot đã bỏ lịch bài này"
# Video chủ bot bảo xếp lại trước: {"set_at": epoch, "ids": [...]}. Xếp xong hoặc hỏng lại thì tự về thứ tự thường.
REQUEUE_FILE: Path = RUNTIME_CONFIG_DIR / "buffer_requeue.json"


def _channels() -> list[dict]:
    from toolsauto.core import settings as runtime_settings

    data = runtime_settings.get_json("BUFFER_CHANNELS") or []
    rows = []
    for item in data:
        if isinstance(item, dict) and str(item.get("id") or "").strip():
            rows.append(
                {
                    "id": str(item["id"]).strip(),
                    "name": str(item.get("name") or item["id"]).strip(),
                }
            )
    return rows


def assign_page(db, material_id: int, channel_id: str) -> tuple[bool, str]:
    """Gắn video với một page Buffer. Không xếp hàng, không gọi API."""
    allowed = {row["id"] for row in _channels()}
    if channel_id not in allowed:
        return False, "Page không có trong danh sách Buffer."
    mat = db.query(ViralMaterial).filter(ViralMaterial.id == material_id).first()
    if not mat:
        return False, "Không thấy video."
    mat.target_page = channel_id
    db.commit()
    return True, f"#{material_id} thuộc {channel_name(channel_id)}."


def taken_slots(db, channel_id: str) -> list[int]:
    """Mốc giờ đã giữ của kênh. Job lỗi không giữ ô.

    Bài không hẹn giờ (schedule_ts = 0) vẫn tính vào ngày tạo, để không đăng quá 3.
    """
    rows = (
        db.query(Job.schedule_ts, Job.created_at)
        .filter(
            Job.platform == "buffer",
            Job.target_page == channel_id,
            Job.status.in_([JobStatus.DONE, JobStatus.RUNNING]),
        )
        .all()
    )
    stamps: list[int] = []
    for schedule_ts, created_at in rows:
        if schedule_ts and int(schedule_ts) > 0:
            stamps.append(int(schedule_ts))
        elif created_at:
            stamps.append(int(created_at))
    return stamps


def _publish_failed():
    return (Job.status == JobStatus.FAILED) & Job.last_error.like(f"{PUBLISH_ERROR_PREFIX}%")


def channel_failing(db, channel_id: str) -> bool:
    """``FAILING_STREAK`` bài gần nhất đã biết kết quả của trang đều hỏng lúc đăng.

    Bài quá giờ mà Buffer chưa xác nhận (DONE, video còn READY) là chưa biết kết quả, không tính.
    """
    rows = (
        db.query(Job.status)
        .outerjoin(ViralMaterial, ViralMaterial.id == Job.viral_material_id)
        .filter(
            Job.platform == "buffer",
            Job.target_page == channel_id,
            Job.external_post_id.isnot(None),
            _publish_failed() | ((Job.status == JobStatus.DONE) & (ViralMaterial.status == ViralStatus.POSTED)),
        )
        .order_by(Job.schedule_ts.desc(), Job.id.desc())
        .limit(FAILING_STREAK)
        .all()
    )
    return len(rows) == FAILING_STREAK and all(status == JobStatus.FAILED for (status,) in rows)


def _pause_reason(db, channel_id: str) -> str | None:
    """Trang đang hỏng và còn bài chờ kết quả thì không xếp thêm. Hết bài chờ thì cho xếp đúng một bài để thử:
    bài đó lên được là trang tự chạy lại."""
    if not channel_failing(db, channel_id):
        return None
    waiting = (
        db.query(Job.id)
        .join(ViralMaterial, ViralMaterial.id == Job.viral_material_id)
        .filter(
            Job.platform == "buffer",
            Job.target_page == channel_id,
            Job.status == JobStatus.DONE,
            ViralMaterial.status == ViralStatus.READY,
            Job.schedule_ts > int(now_ts()) - PROBE_WAIT_SEC,
        )
        .first()
    )
    if not waiting:
        return None
    return f"Tạm ngừng xếp bài: {channel_name(channel_id)} hỏng {FAILING_STREAK} bài liên tiếp, chờ kết quả bài đã hẹn."


def _stop_scheduling(msg: str) -> bool:
    """Hết suất cả tuần, đầy hàng chờ hoặc Buffer chặn nhịp thì không thử ngày khác."""
    text = (msg or "").lower()
    return (
        "429" in text
        or "hết suất tuần" in text
        or "limit reached" in text
        or "đã kín" in text
    )


def _day_full(msg: str) -> bool:
    """Ngày của ô giờ đã kín: suất ngày của mình, hoặc Buffer báo YouTube đã đủ số bài hẹn trong ngày
    («You have already scheduled the maximum number of posts YouTube allows in a day»). Trước 13/12 câu YouTube
    không được nhận ra nên mỗi vòng quét lại thử đúng ô đó (747 lần tối 11/12)."""
    text = (msg or "").lower()
    return "hết suất hôm nay" in text or ("maximum number of posts" in text and "in a day" in text)


def _expire_stuck_running(db, material_id: int, channel_id: str) -> None:
    """Job Buffer RUNNING quá ``STUCK_RUNNING_SEC`` → FAILED để video xếp lại được (PLAN-162).

    Job Buffer không có heartbeat nên ``recover_crashed_jobs`` không gỡ được. Tiến trình chết đúng lúc
    Buffer đã nhận bài thì có thể ra bài trùng — ghi rõ trong lỗi để chủ bot xem web Buffer.
    """
    cutoff = int(now_ts()) - STUCK_RUNNING_SEC
    stuck = (
        db.query(Job)
        .filter(
            Job.platform == "buffer",
            Job.viral_material_id == material_id,
            Job.target_page == channel_id,
            Job.status == JobStatus.RUNNING,
            Job.created_at < cutoff,
        )
        .all()
    )
    for job in stuck:
        job.status = JobStatus.FAILED
        job.finished_at = now_ts()
        job.last_error = (
            f"{STUCK_PREFIX} quá 30 phút (tiến trình dừng giữa chừng). Lần xếp sau bot hỏi Buffer trước khi gửi lại."
        )
        logger.warning("[Buffer][job_%s] Ket RUNNING qua 30 phut -> FAILED", job.id)
    if stuck:
        db.commit()


def _owner_cancelled(db, material_id: int, channel_id: str) -> bool:
    """Lần xếp gần nhất của video vào kênh bị chủ bot bỏ. Hẹn tay sau đó tạo job mới nên tự hết hiệu lực."""
    last = (
        db.query(Job.status, Job.last_error)
        .filter(Job.platform == "buffer", Job.viral_material_id == material_id, Job.target_page == channel_id)
        .order_by(Job.id.desc())
        .first()
    )
    return bool(last and last[0] == JobStatus.CANCELLED and (last[1] or "").startswith(CANCEL_NOTE))


def auto_schedule_ready(db, material_id: int) -> tuple[bool, str]:
    """Video đã có page Buffer và caption thì lấy ô kế của kênh và hẹn giờ.

    Chỉ video READY: video đã đăng tay hoặc đã dừng nguồn thì không gửi lại. Bài chủ bot đã bỏ lịch cũng vậy.
    Đủ 3 bài trong ngày thì sang ngày sau. Hết suất hôm nay thì thử ngày mai.
    Hết suất tuần hoặc Buffer 429 thì dừng, không gọi tiếp.
    """
    from datetime import datetime

    from toolsauto.features.buffer.slots import next_free_slot
    from toolsauto.features.buffer.when import ICT

    mat = db.query(ViralMaterial).filter(ViralMaterial.id == material_id).first()
    if not mat:
        return False, "Không thấy video."
    channel_id = (mat.target_page or "").strip()
    if not channel_id:
        return False, ""
    if channel_id not in {row["id"] for row in _channels()}:
        return False, "Page không có trong danh sách Buffer."
    if not caption_of(mat):
        return False, "Chưa có caption AI."
    if _done_job(db, material_id, channel_id):
        job = _done_job(db, material_id, channel_id)
        when = f" lúc {format_ict(job.schedule_ts)}" if job and job.schedule_ts else ""
        return True, f"Đã có lịch {channel_name(channel_id)}{when}."
    if mat.status != ViralStatus.READY:
        return False, f"Video đang ở trạng thái {mat.status}, bot không tự xếp."
    if _owner_cancelled(db, material_id, channel_id):
        return False, "Anh đã bỏ lịch bài này, bot không tự xếp lại. Muốn đăng thì hẹn giờ bằng tay."
    _expire_stuck_running(db, material_id, channel_id)
    running = (
        db.query(Job)
        .filter(
            Job.platform == "buffer",
            Job.viral_material_id == material_id,
            Job.target_page == channel_id,
            Job.status == JobStatus.RUNNING,
        )
        .first()
    )
    if running:
        # Không trả True: sweep sẽ đếm là «đã xếp» và dừng ở đúng video này mãi (PLAN-162).
        return False, "Đang xếp lịch (job khác đang chạy)."

    paused = _pause_reason(db, channel_id) or send_guard.block_reason(db, channel_id)
    if paused:
        return False, paused
    resting = send_guard.video_block(db, material_id, channel_id)
    if resting:
        return False, resting

    name = channel_name(channel_id)
    skip_days: set = send_guard.full_days(db, channel_id)
    last = "Không có ô giờ."
    for _ in range(3):
        when_ts, err = next_free_slot(name, taken_slots(db, channel_id), skip_days=skip_days, channel_id=channel_id)
        if err or not when_ts:
            return False, err or last
        seen = send_guard.last_rejected_id(db, channel_id)
        ok, msg = schedule_reup(db, material_id, channel_id, int(when_ts))
        if ok:
            return True, msg
        last = msg
        if send_guard.last_rejected_id(db, channel_id) != seen:
            send_guard.notify_rejected(db, material_id, channel_id, name)
            resting = send_guard.channel_block(db, channel_id)
            if resting:
                return False, resting
        if _stop_scheduling(msg):
            return False, msg
        if _day_full(msg):
            skip_days.add(datetime.fromtimestamp(int(when_ts), ICT).date())
            continue
        return False, msg
    return False, last


def _is_local_skip(msg: str) -> bool:
    """Cooldown nội bộ, kênh chưa gắn key hoặc trang đang tạm ngừng. Không phải 429 từ Buffer."""
    text = msg or ""
    return "Tạm ngừng xếp bài" in text or "đang cooldown" in text or "chưa gắn với key" in text


def _channel_blocked_quietly(channel_id: str) -> str | None:
    """Bỏ kênh khi key của nó đang khóa hoặc chưa gắn được key đang mở. Không gọi Buffer."""
    from toolsauto.features.buffer.manager import get_buffer_manager

    try:
        client = get_buffer_manager().get_client_for_channel(channel_id)
    except BufferError as exc:
        return str(exc)
    if client is None:
        return "Kênh chưa gắn với key đang mở."
    fn = getattr(client, "cooldown_remaining", None)
    if callable(fn):
        try:
            value = fn()
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                value = 0
            if float(value) > 0:
                return "Key của kênh đang cooldown."
        except (TypeError, ValueError):
            pass
    allows = getattr(client, "allows", None)
    if callable(allows):
        try:
            if not allows("publish"):
                return "Key của kênh đang cooldown."
        except TypeError:
            pass
    return None


def requeue_first(db) -> set[int]:
    """Video trong ``REQUEUE_FILE`` chưa hỏng thêm lần nào kể từ lúc ghi danh sách."""
    try:
        data = json.loads(REQUEUE_FILE.read_text(encoding="utf-8"))
        ids, set_at = {int(i) for i in data["ids"]}, int(data["set_at"])
    except FileNotFoundError:
        return set()
    except (OSError, ValueError, KeyError, TypeError) as exc:
        logger.warning("[Buffer] %s doc loi, bo qua: %s", REQUEUE_FILE.name, exc)
        return set()
    failed_again = db.query(Job.viral_material_id).filter(
        Job.platform == "buffer", Job.viral_material_id.in_(ids), Job.status == JobStatus.FAILED, Job.created_at >= set_at
    )
    return ids - {row[0] for row in failed_again}


def sweep_unscheduled_ready(db, limit: int = 4) -> int:
    """Tự động xếp lịch cho các video READY chưa có bài, nếu kênh còn slot trống (<10 bài)."""
    if limit <= 0:
        return 0
    if safe_mode_on():
        logger.info("[Buffer] Dang chay thu, vong tu xep khong gui bai")
        return 0

    candidates = (
        db.query(ViralMaterial)
        .filter(
            ViralMaterial.status == "READY",
            ViralMaterial.target_page.isnot(None),
            ViralMaterial.target_page != "",
        )
        .order_by(ViralMaterial.id.asc())
        .all()
    )

    # Video từng hỏng lúc đăng xếp sau cùng: một video lỗi không chặn mãi các video khác của trang.
    failed_ids = {row[0] for row in db.query(Job.viral_material_id).filter(Job.platform == "buffer", _publish_failed())}
    first = requeue_first(db)
    candidates.sort(key=lambda mat: (mat.id not in first, mat.id in failed_ids, mat.id))

    scheduled = 0
    skipped = 0
    blocked_channels: set[str] = set()

    for mat in candidates:
        if scheduled >= limit:
            break
        channel_id = str(mat.target_page or "").strip()
        if not channel_id or channel_id in blocked_channels:
            continue

        done = _done_job(db, mat.id, channel_id)
        if done:
            continue

        reason = _channel_blocked_quietly(channel_id)
        if reason:
            if "429" in reason:
                logger.info("[Buffer] Dung ca vong quet vi 429: %s", reason)
                break
            blocked_channels.add(channel_id)
            skipped += 1
            continue

        ok, msg = auto_schedule_ready(db, mat.id)
        if ok:
            scheduled += 1
            logger.info("[Buffer] Tu xep lich thanh cong video #%d vao %s: %s", mat.id, channel_id, msg)
        elif "429" in (msg or ""):
            logger.info("[Buffer] Dung ca vong quet vi 429: %s", msg)
            break
        elif _stop_scheduling(msg) or _is_local_skip(msg):
            blocked_channels.add(channel_id)
            skipped += 1
            logger.info("[Buffer] Tam dung quet cho kenh %s: %s", channel_id, msg)

    if skipped:
        logger.info(
            "[Buffer] Bo qua %s kenh — key dang cooldown hoac chua gan key dang mo",
            skipped,
        )
    return scheduled


def channel_name(channel_id: str) -> str:
    for row in _channels():
        if row["id"] == channel_id:
            return row["name"]
    return channel_id


def caption_of(mat) -> str:
    text = (getattr(mat, "ai_caption", None) or "").strip()
    tags = " ".join(getattr(mat, "ai_hashtags_list", None) or [])
    if text and tags:
        return f"{text}\n\n{tags}"
    return text


def queue_reup(db, material_id: int, channel_id: str) -> tuple[bool, str]:
    """Trả (ok, câu tiếng Việt cho Telegram). Không gọi Buffer khi thiếu caption hoặc page lạ."""
    allowed = {row["id"] for row in _channels()}
    if channel_id not in allowed:
        return False, "Page không có trong danh sách Buffer."

    mat = db.query(ViralMaterial).filter(ViralMaterial.id == material_id).first()
    if not mat:
        return False, "Không thấy video."
    text = video_page.with_line(caption_of(mat), material_id, channel_id)
    if not text:
        return False, "Chưa có caption AI."

    name = channel_name(channel_id)
    if (mat.target_page or "") != channel_id:
        mat.target_page = channel_id
        db.commit()
    _expire_stuck_running(db, material_id, channel_id)
    existing = (
        db.query(Job)
        .filter(
            Job.platform == "buffer",
            Job.viral_material_id == material_id,
            Job.target_page == channel_id,
            Job.status.in_([JobStatus.DONE, JobStatus.RUNNING]),
        )
        .first()
    )
    if existing:
        if existing.status == JobStatus.RUNNING:
            return False, f"Đang xử lý xếp lịch vào {name} (job #{existing.id})."
        return True, f"Đã xếp vào {name} rồi (job #{existing.id})."

    adopted = _adopt_unsure(db, material_id, channel_id, text, name)
    if adopted:
        return adopted

    unfit = send_guard.misfit(db, mat, channel_id)
    if unfit:
        return False, unfit

    job = _open_job(db, text=text, material_id=material_id, channel_id=channel_id, schedule_ts=0)
    if job is None:
        return False, f"Đang xử lý xếp lịch vào {name}."

    result = BufferAdapter().publish(job)
    if (result.details or {}).get("safe_mode"):
        return _drop_dry_run(db, job)
    if not result.ok:
        if result.error_code == UNCERTAIN:
            return _fail_unsure(db, job, result.error)
        err_lower = (result.error or "").lower()
        is_429 = "429" in (result.error or "") or "rate limit" in err_lower
        if is_429:
            # Buffer chưa nhận bài. PENDING bị unique index chặn video và không có worker xếp lại.
            job.status = JobStatus.FAILED
            job.last_error = (result.error or "Buffer rate limit (429)")[:300]
            job.finished_at = now_ts()
            db.commit()
            logger.warning(
                "[Buffer][job_%s] Rate limit 429, job FAILED, chua nhan bai: %s",
                job.id,
                job.last_error,
            )
            return False, (
                f"Buffer đang bị giới hạn tần suất (429). "
                f"Chưa nhận bài: {job.last_error}"
            )

        is_queue_full = "scheduled posts limit reached" in err_lower or "10 scheduled posts out of 10" in err_lower
        if is_queue_full:
            # PLAN-162: không có worker nào chạy lại job PENDING của Buffer, và PENDING còn chặn video qua
            # unique index → đặt FAILED như đường 429; vòng tự xếp lịch sẽ hẹn lại khi hàng chờ trống.
            job.status = JobStatus.FAILED
            job.last_error = "Hàng chờ Buffer đã đầy 10/10 bài (gói Free). Buffer chưa nhận bài."
            job.finished_at = now_ts()
            db.commit()
            logger.info("[Buffer][job_%s] Queue limit 10/10 reached, job FAILED", job.id)
            return False, (
                "⚠️ Hàng chờ Buffer của kênh đã đầy 10/10 bài (giới hạn gói Free). Chưa nhận bài — "
                "video vẫn sẵn sàng, bot tự hẹn lại khi hàng chờ có chỗ."
            )

        job.status = JobStatus.FAILED
        job.last_error = (result.error or "Buffer từ chối")[:300]
        job.finished_at = now_ts()
        db.commit()
        logger.warning("[Buffer][job_%s] %s", job.id, job.last_error)
        return False, job.last_error

    job.status = JobStatus.DONE
    job.external_post_id = result.external_post_id
    job.finished_at = now_ts()
    job.last_error = None
    due_at = (result.details or {}).get("dueAt")
    # Thiếu giờ này thì vòng dọn đĩa xoá video trước khi Buffer kịp tải, và hàng chờ của kênh bị đếm thiếu (PLAN-271).
    job.schedule_ts = _due_ts(due_at) or 0
    db.commit()
    due = f" · đăng lúc {format_due(due_at)}" if due_at else ""
    return True, f"Đã xếp vào hàng chờ {name}{due}."


def _due_ts(due_at) -> int | None:
    """Giờ ISO của Buffer → epoch. Thiếu hoặc không đọc được thì None."""
    try:
        return int(datetime.fromisoformat(str(due_at).replace("Z", "+00:00")).timestamp())
    except (TypeError, ValueError):
        return None


def _drop_dry_run(db, job) -> tuple[bool, str]:
    """Chạy thử: bỏ job vừa tạo. Giữ lại thì video bị coi là đã có lịch, và tắt chạy thử cũng không đăng nữa."""
    logger.info("[Buffer][job_%s] chay thu, khong gui Buffer", job.id)
    db.delete(job)
    db.commit()
    return False, "Đang bật chế độ chạy thử nên không gửi bài lên Buffer. Tắt chạy thử rồi hẹn lại."


def _unsure_job(db, material_id: int, channel_id: str):
    """Lần gửi gần nhất của video vào kênh mà chưa rõ Buffer đã nhận hay chưa, và chưa hỏi lại."""
    last = (
        db.query(Job)
        .filter(Job.platform == "buffer", Job.viral_material_id == material_id, Job.target_page == channel_id)
        .order_by(Job.id.desc())
        .first()
    )
    if not last or last.status != JobStatus.FAILED or last.external_post_id:
        return None
    err = last.last_error or ""
    if _CHECKED.strip() in err or not err.startswith((UNSURE_PREFIX, STUCK_PREFIX)):
        return None
    return last


def _adopt_unsure(db, material_id: int, channel_id: str, text: str, name: str) -> tuple[bool, str] | None:
    """Trước khi tạo bài mới: lần trước chưa rõ kết quả thì hỏi Buffer.

    Trả None = không vướng gì, cứ tạo. Trả (True, …) = Buffer đã có bài, nhận luôn bài đó. Trả (False, …) =
    chưa hỏi được, không tạo lại lúc này để khỏi ra bài trùng.
    """
    job = _unsure_job(db, material_id, channel_id)
    if not job:
        return None
    try:
        post = _buffer_client(channel_id=channel_id).find_created(channel_id, job.caption or text)
    except BufferError as exc:
        return False, (
            f"Lần gửi trước vào {name} chưa rõ kết quả và chưa hỏi lại được Buffer ({exc}). "
            "Chưa gửi lại để tránh bài trùng — thử lại sau."
        )
    if not post:
        job.last_error = (job.last_error or "")[: 300 - len(_CHECKED)] + _CHECKED
        db.commit()
        return None
    job.status = JobStatus.DONE
    job.external_post_id = str(post["id"])
    job.last_error = None
    job.finished_at = now_ts()
    job.schedule_ts = _due_ts(post.get("dueAt")) or job.schedule_ts
    db.commit()
    logger.info("[Buffer][job_%s] Buffer da co bai %s tu lan gui truoc, khong tao lai", job.id, job.external_post_id)
    return True, f"Buffer đã nhận bài này vào {name} từ lần gửi trước — không gửi lại."


def _open_job(db, *, text: str, material_id: int, channel_id: str, schedule_ts: int):
    """Tạo job RUNNING. None = nơi khác vừa tạo job cho đúng video + kênh này (unique index chặn)."""
    job = Job(
        platform="buffer",
        caption=text,
        viral_material_id=material_id,
        target_page=channel_id,
        schedule_ts=schedule_ts,
        status=JobStatus.RUNNING,
        is_approved=True,
        media_path=None,
    )
    db.add(job)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        return None
    db.refresh(job)
    return job


def _fail_unsure(db, job, error: str | None) -> tuple[bool, str]:
    job.status = JobStatus.FAILED
    job.last_error = f"{UNSURE_PREFIX}: {error or 'mất kết nối'}"[:300]
    job.finished_at = now_ts()
    db.commit()
    logger.warning("[Buffer][job_%s] %s", job.id, job.last_error)
    return False, (
        "Mất kết nối giữa lúc gửi — chưa rõ Buffer đã nhận bài chưa. Lần xếp sau bot hỏi Buffer trước, "
        "có bài rồi thì không gửi lại."
    )


def _done_job(db, material_id: int, channel_id: str):
    return (
        db.query(Job)
        .filter(
            Job.platform == "buffer",
            Job.viral_material_id == material_id,
            Job.target_page == channel_id,
            Job.status == JobStatus.DONE,
        )
        .order_by(Job.id.desc())
        .first()
    )


def _buffer_client(channel_id: str | None = None, post_id: str | None = None):
    from toolsauto.features.buffer.manager import get_buffer_manager

    mgr = get_buffer_manager()
    if channel_id:
        c = mgr.get_client_for_channel(channel_id)
        if c:
            return c
        raise BufferError("Kênh chưa gắn với key đang mở.")
    if post_id:
        c = mgr.get_client_for_post(post_id)
        if c:
            return c
    clients = mgr.get_clients()
    if clients:
        return clients[0]

    import toolsauto.config as config
    from toolsauto.features.buffer.client import BufferClient

    key = (getattr(config, "BUFFER_API_KEY", None) or "").strip()
    if not key:
        raise BufferError("Chưa có khóa Buffer.")
    return BufferClient(key)


def _quota_block(channel_id: str, when_ts: int) -> str | None:
    """Chỉ lúc tạo lịch mới. Không khóa thì không chặn (ca máy không gọi mạng)."""
    import toolsauto.config as config

    if not config.BUFFER_API_KEYS and not getattr(config, "BUFFER_API_KEY", None):
        return None
    try:
        client = _buffer_client(channel_id=channel_id)
        # Hỏi suất tốn 2–3 request. Khi bucket đã chạm mức giữ cho đăng bài thì bỏ qua,
        # để createPost dùng phần còn lại. 429 thật thì vẫn chặn, không tạo job lúc này.
        if not client.allows("background"):
            if client.cooldown_remaining() > 0:
                wait_s = int(client.cooldown_remaining()) + 1
                return f"Key của kênh đang cooldown, còn {wait_s}s."
            logger.info("[Buffer] Bo qua hoi suat kenh %s — giu request cho dang bai", channel_id)
            return None
        return client.schedule_block_reason(channel_id, when_ts)
    except BufferError as exc:
        text = str(exc)
        if "suất API cho đăng bài" in text:
            logger.info("[Buffer] Bo qua hoi suat kenh %s — %s", channel_id, text)
            return None
        return text


def _post_status(post_id: str) -> str:
    snap = _buffer_client(post_id=post_id).post_snapshot(post_id)
    return str(snap.get("status") or "")


def _edit_due(post_id: str, due_at: str) -> None:
    _buffer_client(post_id=post_id).edit_post(post_id, mode="customScheduled", due_at=due_at)


def _delete_post(post_id: str) -> None:
    _buffer_client(post_id=post_id).delete_post(post_id)


def _reject_when(when_ts: int) -> str | None:
    _ts, err = accept_ts(when_ts)
    return err


def _apply_reschedule(db, job, when_ts: int, name: str) -> tuple[bool, str]:
    """Sửa đúng mã bài. Không tính suất. Nơi đăng từ chối thì không báo đã đổi."""
    post_id = str(job.external_post_id or "").strip()
    if not post_id:
        return False, f"Job #{job.id} chưa có mã bài."
    try:
        status = _post_status(post_id)
    except BufferError as exc:
        return False, str(exc)
    if status == "sent":
        return False, "Bài đã đăng."
    try:
        _edit_due(post_id, due_iso(when_ts))
    except BufferError as exc:
        return False, str(exc)
    job.schedule_ts = int(when_ts)
    db.commit()
    logger.info("[Buffer][job_%s] doi gio %s", job.id, format_ict(when_ts))
    return True, f"Đã đổi giờ {name} lúc {format_ict(when_ts)}."


def schedule_reup(db, material_id: int, channel_id: str, when_ts: int) -> tuple[bool, str]:
    """Hẹn giờ. Giờ sai thì dừng trước khi gọi nơi đăng. Cùng video cùng kênh thì sửa bài cũ."""
    err = _reject_when(when_ts)
    if err:
        return False, err
    allowed = {row["id"] for row in _channels()}
    if channel_id not in allowed:
        return False, "Page không có trong danh sách Buffer."
    mat = db.query(ViralMaterial).filter(ViralMaterial.id == material_id).first()
    if not mat:
        return False, "Không thấy video."
    text = video_page.with_line(caption_of(mat), material_id, channel_id)
    if not text:
        return False, "Chưa có lời bài."

    name = channel_name(channel_id)
    if (mat.target_page or "") != channel_id:
        mat.target_page = channel_id
        db.commit()

    _expire_stuck_running(db, material_id, channel_id)
    running_job = (
        db.query(Job)
        .filter(
            Job.platform == "buffer",
            Job.viral_material_id == material_id,
            Job.target_page == channel_id,
            Job.status == JobStatus.RUNNING,
        )
        .first()
    )
    if running_job:
        return False, f"Đang xử lý xếp lịch vào {name} (job #{running_job.id})."

    existing = _done_job(db, material_id, channel_id)
    if existing:
        return _apply_reschedule(db, existing, int(when_ts), name)

    adopted = _adopt_unsure(db, material_id, channel_id, text, name)
    if adopted:
        return adopted

    # Đếm hàng chờ trong DB trước: kênh đã kín thì không tốn request hỏi suất (PLAN-086).
    # Bài vừa tới giờ hẹn vẫn tính thêm QUEUE_GRACE_SEC vì Buffer cần vài phút mới đăng xong (PLAN-160).
    now = now_ts()
    future_count = (
        db.query(Job)
        .filter(
            Job.platform == "buffer",
            Job.target_page == channel_id,
            Job.status == JobStatus.DONE,
            Job.schedule_ts > now - QUEUE_GRACE_SEC,
        )
        .count()
    )
    if future_count >= 10:
        return False, f"Hàng chờ {name} đã kín ({future_count}/10 bài)."

    unfit = send_guard.misfit(db, mat, channel_id)
    if unfit:
        return False, unfit

    block = _quota_block(channel_id, int(when_ts))
    if block:
        return False, block

    job = _open_job(db, text=text, material_id=material_id, channel_id=channel_id, schedule_ts=int(when_ts))
    if job is None:
        return False, f"Đang xử lý xếp lịch vào {name}."

    result = BufferAdapter().publish(job)
    if (result.details or {}).get("safe_mode"):
        return _drop_dry_run(db, job)
    if not result.ok:
        if result.error_code == UNCERTAIN:
            return _fail_unsure(db, job, result.error)
        is_429 = "429" in (result.error or "") or "rate limit" in (result.error or "").lower()
        if is_429:
            # Giữ schedule_ts = ô giờ đã chọn. FAILED không nằm trong unique index nên video xếp lại được.
            job.status = JobStatus.FAILED
            job.last_error = (result.error or "Buffer rate limit (429)")[:300]
            job.finished_at = now_ts()
            db.commit()
            logger.warning(
                "[Buffer][job_%s] Rate limit 429, job FAILED, giu o gio %s: %s",
                job.id,
                job.schedule_ts,
                job.last_error,
            )
            return False, (
                f"Buffer đang bị giới hạn tần suất (429). "
                f"Chưa nhận bài, giữ ô giờ: {job.last_error}"
            )

        job.status = JobStatus.FAILED
        job.last_error = (result.error or "Buffer từ chối")[:300]
        job.finished_at = now_ts()
        db.commit()
        logger.warning("[Buffer][job_%s] %s", job.id, job.last_error)
        return False, job.last_error

    job.status = JobStatus.DONE
    job.external_post_id = result.external_post_id
    job.finished_at = now_ts()
    job.last_error = None
    db.commit()
    logger.info("[Buffer][job_%s] hen %s", job.id, format_ict(when_ts))
    return True, f"Đã hẹn {name} lúc {format_ict(when_ts)}."


def reschedule_by_post(db, post_id: str, when_ts: int) -> tuple[bool, str]:
    """Đổi giờ bài đã có. Không thấy mã thì không tạo bài mới."""
    err = _reject_when(when_ts)
    if err:
        return False, err
    pid = (post_id or "").strip()
    if not pid:
        return False, "Không thấy bài."
    job = (
        db.query(Job)
        .filter(Job.platform == "buffer", Job.external_post_id == pid, Job.status == JobStatus.DONE)
        .order_by(Job.id.desc())
        .first()
    )
    if not job:
        return False, "Không thấy bài."
    return _apply_reschedule(db, job, int(when_ts), channel_name(job.target_page or ""))


def cancel_material_schedule(db, material_id: int) -> tuple[bool, str]:
    """Hủy lịch của một video. Không có mã bài thì không gọi nơi đăng."""
    job = (
        db.query(Job)
        .filter(
            Job.platform == "buffer",
            Job.viral_material_id == material_id,
            Job.status == JobStatus.DONE,
        )
        .order_by(Job.id.desc())
        .first()
    )
    if not job or not str(job.external_post_id or "").strip():
        return False, "Video này chưa có lịch để hủy."
    return cancel_schedule(db, str(job.external_post_id))


def cancel_schedule(db, post_id: str) -> tuple[bool, str]:
    """Xóa bài chưa đăng. Bài đã đăng thì không nói đã hủy. Không xóa dòng job."""
    pid = (post_id or "").strip()
    if not pid:
        return False, "Không thấy bài."
    try:
        status = _post_status(pid)
    except BufferError as exc:
        return False, str(exc)
    if status == "sent":
        return False, "Bài đã đăng."
    try:
        _delete_post(pid)
    except BufferError as exc:
        return False, str(exc)
    job = (
        db.query(Job)
        .filter(Job.platform == "buffer", Job.external_post_id == pid, Job.status == JobStatus.DONE)
        .order_by(Job.id.desc())
        .first()
    )
    if job:
        _mark_cancelled(db, job)
    return True, "Đã hủy lịch. Bài không tự đăng."


def _mark_cancelled(db, job) -> None:
    """Bài không còn hẹn trên Buffer. Video còn READY là chủ bot tự bỏ, ghi dấu để vòng tự xếp không hẹn lại; video đã
    dừng (tắt nguồn) thì không ghi dấu, bật lại nguồn là xếp tiếp như cũ."""
    mat = db.get(ViralMaterial, job.viral_material_id) if job.viral_material_id else None
    job.status = JobStatus.CANCELLED
    job.schedule_ts = 0
    if mat is not None and mat.status == ViralStatus.READY:
        job.last_error = CANCEL_NOTE
    db.commit()
    logger.info("[Buffer][job_%s] huy lich", job.id)


def note_post_action(db, action: str, post_id: str, post: dict | None = None) -> None:
    """Nút Telegram vừa đổi một bài trên Buffer: ghi lại cho khớp vào job. Không gọi Buffer (PLAN-271).

    ``post`` là bài Buffer trả về. Bài không do bot tạo thì không có job, bỏ qua.
    """
    job = (
        db.query(Job)
        .filter(Job.platform == "buffer", Job.external_post_id == post_id)
        .order_by(Job.id.desc())
        .first()
    )
    if not job:
        return
    post = post or {}
    due = _due_ts(post.get("dueAt"))
    mat = db.get(ViralMaterial, job.viral_material_id) if job.viral_material_id else None
    if action in ("bdyes", "bdrf"):
        # Bài đã lên trang rồi mới xoá khỏi Buffer thì job vẫn là «đã đăng».
        if job.status == JobStatus.DONE and (mat is None or mat.status != ViralStatus.POSTED):
            _mark_cancelled(db, job)
        return
    if action in ("btop", "bbot") and job.status == JobStatus.DONE and due:
        job.schedule_ts = due
    elif action == "bnow":
        # Bài từng báo lỗi được gửi lại: job phải về DONE, không thì vòng tự xếp gửi thêm một bài nữa.
        job.status = JobStatus.DONE
        job.last_error = None
        job.schedule_ts = now_ts()
        job.external_post_id = str(post.get("id") or post_id)
    elif action == "bdup" and post.get("id"):
        # Unique index chỉ cho một job đang sống mỗi (video, kênh): bản nhân đôi trỏ về job gốc qua parent_job_id.
        db.add(Job(
            platform="buffer",
            caption=job.caption,
            parent_job_id=job.id,
            target_page=job.target_page,
            schedule_ts=due or 0,
            status=JobStatus.DONE,
            is_approved=True,
            external_post_id=str(post["id"]),
            finished_at=now_ts(),
        ))
    else:
        return
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        logger.warning("[Buffer] nut %s bai %s: video da co job khac dang song, giu nguyen DB", action, post_id)
