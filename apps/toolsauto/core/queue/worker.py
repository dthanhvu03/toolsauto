from sqlalchemy.orm import Session
from toolsauto.core import settings as runtime_settings
from toolsauto.core.database.models import SystemState, now_ts
from typing import Optional
from toolsauto.constants import JobStatus



class WorkerService:
    @staticmethod
    def get_or_create_state(db: Session) -> SystemState:
        """Gets the singleton system state row (id=1). Creates if not exists."""
        state = db.query(SystemState).filter(SystemState.id == 1).first()
        if not state:
            state = SystemState(
                id=1,
                worker_status=JobStatus.RUNNING,
                safe_mode=False
            )
            db.add(state)
            try:
                db.commit()
                db.refresh(state)
            except Exception:
                db.rollback()
                state = db.query(SystemState).filter(SystemState.id == 1).first()
        return state

    @staticmethod
    def get_state_with_trace(db: Session) -> tuple[SystemState, Optional[dict]]:
        import json
        import time
        state = WorkerService.get_or_create_state(db)
        trace_data = None
        if state.engagement_status == 'JOB_EXECUTION' and state.engagement_detail:
            try:
                trace_data = json.loads(state.engagement_detail)
                if trace_data.get("status") in ("completed", "failed") and trace_data.get("updated_at"):
                    from datetime import datetime
                    try:
                        updated_ts = datetime.fromisoformat(trace_data["updated_at"]).timestamp()
                        if time.time() - updated_ts > 45:
                            trace_data = None
                            state.engagement_status = None
                            state.engagement_detail = None
                            db.commit()
                    except Exception:
                        pass
            except Exception:
                pass
        return state, trace_data

    @staticmethod
    def update_heartbeat(db: Session, current_job_id: Optional[int]):
        """Cheap update for worker heartbeat with silent retries for locking."""
        import sqlalchemy.exc
        import time as _time
        for attempt in range(3):
            try:
                db.query(SystemState).filter(SystemState.id == 1).update(
                    {
                        "heartbeat_at": int(_time.time()),
                        "current_job_id": current_job_id,
                        "updated_at": int(_time.time())
                    }
                )
                db.commit()
                break
            except sqlalchemy.exc.OperationalError:
                db.rollback()
                if attempt < 2:
                    _time.sleep(0.5 * (attempt + 1))
                continue
            except Exception:
                db.rollback()
                break

    @staticmethod
    def set_status(db: Session, status: str) -> SystemState:
        """Sets the worker status (RUNNING / PAUSED)."""
        state = WorkerService.get_or_create_state(db)
        state.worker_status = status
        db.commit()
        db.refresh(state)
        return state

    @staticmethod
    def toggle_safe_mode(db: Session, updated_by: Optional[str] = None) -> bool:
        """Đảo chế độ chạy thử, trả trạng thái mới. Ghi vào cài đặt SAFE_MODE; cột SystemState.safe_mode không còn dùng."""
        turn_on = not runtime_settings.safe_mode_on(db)
        runtime_settings.upsert_setting(db, "SAFE_MODE", "true" if turn_on else "false", updated_by)
        return turn_on

    @staticmethod
    def set_command(db: Session, command: str) -> SystemState:
        """Sets a pending command for the worker to act upon (e.g. REQUEST_EXIT)."""
        state = WorkerService.get_or_create_state(db)
        state.pending_command = command
        db.commit()
        db.refresh(state)
        return state

    @staticmethod
    def clear_command(db: Session):
        """Clears the pending command."""
        db.query(SystemState).filter(SystemState.id == 1).update(
            {"pending_command": None, "updated_at": now_ts()}
        )
        db.commit()
