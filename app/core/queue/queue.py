from sqlalchemy.orm import Session
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from typing import Optional
from app.config import MIN_DELAY_BETWEEN_POSTS
from app.core.database.models import Job
from app.utils.logger import setup_shared_logger

logger = setup_shared_logger(__name__)


class QueueService:

    @staticmethod
    def _extract_returning_id(row) -> Optional[int]:
        if not row:
            return None
        try:
            return int(row._mapping["id"])
        except Exception:
            return int(row[0])

    @staticmethod
    def claim_next_job(db: Session, platform: Optional[str] = None) -> Optional[Job]: # pylint: disable=unused-argument
        """
        Atomically claims the next PENDING job that is ready to run.

        Gates in SQL:
          - schedule_ts / scheduled_at due
          - account is_active + login_status=ACTIVE
          - per-platform cooldown: now - MAX(DONE.finished_at) >= GREATEST(cooldown, MIN_DELAY_BETWEEN_POSTS)
          - no other RUNNING job for same account+platform (mutex)
          - fair-share ORDER BY oldest last post first

        Daily publish caps are NOT in this query — enforced after claim via
        publisher_runtime.postpone_if_daily_limit (FB + Threads).
        """
        sql = """
            UPDATE jobs
            SET 
                status = 'RUNNING',
                locked_at = :now_ts,
                last_heartbeat_at = :now_ts,
                started_at = :now_ts
            -- `status='PENDING'` ở qual NGOÀI là bắt buộc, không thừa: khi hai worker
            -- tranh cùng một dòng, worker thua chờ khoá rồi chạy lại EvalPlanQual trên
            -- bản ghi MỚI. Nếu qual ngoài chỉ có `id = $0` thì nó vẫn đúng và worker
            -- thua ghi đè job đang RUNNING -> bài bị đăng hai lần.
            WHERE status = 'PENDING'
              AND id = (
                WITH last_platform_post AS (
                    SELECT account_id, platform, MAX(finished_at) AS last_ts
                    FROM jobs
                    WHERE status = 'DONE'
                    GROUP BY account_id, platform
                )
                SELECT j.id
                FROM jobs j
                JOIN accounts a ON j.account_id = a.id
                LEFT JOIN last_platform_post lpp 
                  ON lpp.account_id = j.account_id AND lpp.platform = j.platform
                WHERE j.status = 'PENDING'
                  -- Due-check không liệt kê cứng job_type: mọi mốc thời gian có mặt
                  -- trên job đều phải tới hạn. POST đặt schedule_ts, COMMENT đặt cả hai,
                  -- FEED/STORY chỉ đặt schedule_ts — cả ba loại đều được nhặt đúng hạn.
                  AND COALESCE(j.schedule_ts, j.scheduled_at, 0) <= :now_ts
                  AND COALESCE(j.scheduled_at, j.schedule_ts, 0) <= :now_ts
                  AND ( :platform IS NULL OR j.platform = :platform )
                  AND a.is_active = true
                  AND a.login_status = 'ACTIVE'
                  AND (lpp.last_ts IS NULL OR (:now_ts - lpp.last_ts) >= (CASE WHEN a.cooldown_seconds > :min_cooldown THEN a.cooldown_seconds ELSE :min_cooldown END))
                  -- Per-platform mutex: shared facebook+threads accounts can run one job per platform.
                  AND NOT EXISTS (
                      SELECT 1 FROM jobs j2
                      WHERE j2.account_id = j.account_id
                        AND j2.platform = j.platform
                        AND j2.status = 'RUNNING'
                  )
                -- Fair-share: account lâu chưa post nhất lên trước, tránh 1 account dồn nhiều job chiếm hết queue.
                ORDER BY COALESCE(lpp.last_ts, 0) ASC, j.schedule_ts ASC
                LIMIT 1
            )
            RETURNING *;
        """
        
        # [DB-LOCK-FIX] Retry with backoff if SQLite is locked by another process
        import time as _time
        for _attempt in range(3):
            try:
                now_ts = int(_time.time())
                result = db.execute(
                    text(sql),
                    {
                        "platform": platform,
                        "min_cooldown": MIN_DELAY_BETWEEN_POSTS,
                        "now_ts": now_ts,
                    },
                )
                row = result.fetchone()
                db.commit()

                job_id = QueueService._extract_returning_id(row)
                if job_id is not None:
                    logger.debug("[claim_next_job] claimed job_id=%s", job_id)
                    job = db.query(Job).filter(Job.id == job_id).first()
                    return job

                return None
            except IntegrityError:
                # Partial unique index `(account_id, platform) WHERE status='RUNNING'`
                # (ADR-011). Worker khác đã giành được account+platform này trong cùng
                # cửa sổ; ta thua một cách hợp lệ. Không phải lỗi — trả None để worker
                # thử lại ở nhịp sau. KHÔNG retry tại chỗ: hàng đợi không đổi trong
                # vài giây tới nên chỉ tốn thêm một vòng tranh chấp.
                db.rollback()
                logger.debug("[claim_next_job] thua mutex account+platform, bỏ qua nhịp này")
                return None
            except Exception as _e:
                db.rollback()
                if "locked" in str(_e).lower() and _attempt < 2:
                    _time.sleep(2 ** _attempt)  # 1s, 2s backoff
                    continue
                raise
        return None
        
    @staticmethod
    def claim_draft_job(db: Session) -> Optional[Job]:
        """
        Atomically claims the next DRAFT job that needs AI Caption Generation.
        We only claim DRAFT jobs that have '[AI_GENERATE]' in their caption.
        """
        sql = """
            UPDATE jobs
            SET 
                status = 'AI_PROCESSING',
                locked_at = :now_ts,
                last_heartbeat_at = :now_ts,
                started_at = :now_ts
            WHERE id = (
                SELECT id
                FROM jobs
                WHERE status = 'DRAFT'
                  AND caption LIKE '%[AI_GENERATE]%'
                ORDER BY created_at ASC
                LIMIT 1
            )
            RETURNING *;
        """
        # [DB-LOCK-FIX] Retry with backoff if SQLite is locked by another process
        import time as _time
        for _attempt in range(3):
            try:
                now_ts = int(_time.time())
                result = db.execute(text(sql), {"now_ts": now_ts})
                row = result.fetchone()
                db.commit()

                job_id = QueueService._extract_returning_id(row)
                if job_id is not None:
                    logger.debug("[claim_draft_job] claimed job_id=%s", job_id)
                    return db.query(Job).filter(Job.id == job_id).first()
                return None
            except Exception as _e:
                db.rollback()
                if "locked" in str(_e).lower() and _attempt < 2:
                    _time.sleep(2 ** _attempt)
                    continue
                raise
        return None
        
    @staticmethod
    def recover_crashed_jobs(db: Session, threshold_seconds: int) -> int:
        """
        Finds RUNNING/AI_PROCESSING jobs where heartbeat is stale and resets them.
        """
        import time as _time
        now_ts = int(_time.time())
        # Phase A: Read stale IDs.
        try:
            logger.debug("[recover.select_running] threshold_seconds=%s", threshold_seconds)
            stale_running_ids = [
                r[0]
                for r in db.execute(
                    text(
                        """
                        SELECT id FROM jobs
                        WHERE status = 'RUNNING'
                          AND last_heartbeat_at < (:now_ts - :threshold)
                        """
                    ),
                    {"threshold": threshold_seconds, "now_ts": now_ts},
                ).fetchall()
            ]

            logger.debug("[recover.select_ai] threshold_seconds=%s", threshold_seconds)
            stale_ai_ids = [
                r[0]
                for r in db.execute(
                    text(
                        """
                        SELECT id FROM jobs
                        WHERE status = 'AI_PROCESSING'
                          AND last_heartbeat_at < (:now_ts - :threshold)
                        """
                    ),
                    {"threshold": threshold_seconds, "now_ts": now_ts},
                ).fetchall()
            ]
        except Exception:
            db.rollback()
            logger.exception("[recover.select] Failed selecting stale jobs")
            raise

        # Phase B: Recover job statuses and commit.
        try:
            if stale_running_ids:
                logger.debug("[recover.update_running] ids=%s", stale_running_ids[:10])
                placeholders = ', '.join(f':id_{i}' for i in range(len(stale_running_ids)))
                # Cap tries: PENDING if under max_tries, else FAILED (matches mark_failed_or_retry).
                sql_running = f"""
                    UPDATE jobs
                    SET
                        tries = tries + 1,
                        status = CASE
                            WHEN (tries + 1) >= COALESCE(max_tries, 3) THEN 'FAILED'
                            ELSE 'PENDING'
                        END,
                        finished_at = CASE
                            WHEN (tries + 1) >= COALESCE(max_tries, 3)
                            THEN :now_ts
                            ELSE finished_at
                        END,
                        last_error = CASE
                            WHEN (tries + 1) >= COALESCE(max_tries, 3)
                            THEN COALESCE(last_error, 'Exceeded max_tries after crash recovery')
                            ELSE last_error
                        END,
                        locked_at = NULL,
                        last_heartbeat_at = NULL,
                        started_at = NULL
                    WHERE id IN ({placeholders})
                """
                params = {f'id_{i}': jid for i, jid in enumerate(stale_running_ids)}
                params['now_ts'] = now_ts
                db.execute(text(sql_running), params)

            if stale_ai_ids:
                logger.debug("[recover.update_ai] ids=%s", stale_ai_ids[:10])
                placeholders = ', '.join(f':id_{i}' for i in range(len(stale_ai_ids)))
                sql_ai = f"""
                    UPDATE jobs
                    SET
                        status = 'DRAFT'
                    WHERE id IN ({placeholders})
                """
                params = {f'id_{i}': jid for i, jid in enumerate(stale_ai_ids)}
                db.execute(text(sql_ai), params)

            db.commit()
        except Exception:
            db.rollback()
            logger.exception("[recover.update] Failed updating stale job statuses")
            raise

        # Phase C: Best-effort event writes. Roll back this phase only if it fails.
        try:
            import time as _time
            ts = int(_time.time())
            if stale_running_ids:
                db.execute(
                    text(
                        """
                        INSERT INTO job_events (job_id, ts, level, message, meta_json)
                        VALUES (:job_id, :ts, 'WARN', :msg, :meta)
                        """
                    ),
                    [
                        {
                            "job_id": jid,
                            "ts": ts,
                            "msg": "Recovered stale RUNNING job → PENDING",
                            "meta": f"threshold_seconds={threshold_seconds}",
                        }
                        for jid in stale_running_ids
                    ],
                )
            if stale_ai_ids:
                db.execute(
                    text(
                        """
                        INSERT INTO job_events (job_id, ts, level, message, meta_json)
                        VALUES (:job_id, :ts, 'WARN', :msg, :meta)
                        """
                    ),
                    [
                        {
                            "job_id": jid,
                            "ts": ts,
                            "msg": "Recovered stale AI_PROCESSING job → DRAFT",
                            "meta": f"threshold_seconds={threshold_seconds}",
                        }
                        for jid in stale_ai_ids
                    ],
                )
            db.commit()
        except Exception:
            db.rollback()
            logger.warning("[recover.events] Failed writing recovery job events", exc_info=True)

        recovered_total = len(stale_running_ids) + len(stale_ai_ids)

        # Telegram alert (best-effort, avoid spam by only sending when something recovered)
        if recovered_total > 0:
            try:
                from app.core.notifier.service import NotifierService
                ids_preview = []
                if stale_running_ids:
                    ids_preview.extend(stale_running_ids[:5])
                if stale_ai_ids:
                    ids_preview.extend(stale_ai_ids[:5])
                lines = ["🧯 <b>Bot tự gỡ việc bị kẹt</b>",
                         f"Có việc chạy quá {max(1, threshold_seconds // 60)} phút không xong, bot đã đặt lại:"]
                if stale_running_ids:
                    lines.append(f"• <b>{len(stale_running_ids)}</b> lệnh đăng đang gửi dở → xếp lại để gửi lần nữa")
                if stale_ai_ids:
                    lines.append(f"• <b>{len(stale_ai_ids)}</b> bài AI viết dở → về chờ anh duyệt")
                if ids_preview:
                    lines.append("Mã việc: " + ", ".join(f"#{i}" for i in ids_preview))
                lines.append("Anh không cần làm gì; lặp lại nhiều lần thì báo để kiểm tra.")
                NotifierService._broadcast("\n".join(lines))
            except Exception:
                pass

        return recovered_total

