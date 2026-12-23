from sqlalchemy.orm import Session
from sqlalchemy import text
from typing import Optional
from toolsauto.core.database.models import Job
from toolsauto.core.notifier import notices
from toolsauto.utils.logger import setup_shared_logger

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
                # Cap tries: PENDING if under max_tries, else FAILED (cùng luật «tries < max_tries» của JobService).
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
                from toolsauto.core.notifier.service import NotifierService
                ids_preview = []
                if stale_running_ids:
                    ids_preview.extend(stale_running_ids[:5])
                if stale_ai_ids:
                    ids_preview.extend(stale_ai_ids[:5])
                NotifierService._broadcast(notices.stuck_reset(
                    threshold_seconds, len(stale_running_ids), len(stale_ai_ids), ids_preview))
            except Exception:
                pass

        return recovered_total

