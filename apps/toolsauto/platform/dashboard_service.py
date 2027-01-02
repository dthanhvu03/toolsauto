import logging
import math
from typing import Any, Dict
from sqlalchemy.orm import Session
from sqlalchemy import func, or_
from toolsauto.core.database.models import Account, ViralMaterial
from toolsauto.core import settings as runtime_settings

logger = logging.getLogger(__name__)

class DashboardService:

    @staticmethod
    def save_setting(db: Session, key: str, value: str, updated_by: str = None) -> None:
        runtime_settings.upsert_setting(db, key=key, raw_value=value, updated_by=updated_by)
        runtime_settings.load_runtime_settings_into_process(db)

    @staticmethod
    def reset_setting(db: Session, key: str, updated_by: str = None) -> None:
        runtime_settings.reset_setting(db, key=key, updated_by=updated_by)
        runtime_settings.load_runtime_settings_into_process(db)

    @staticmethod
    def get_viral_materials(
        db: Session, 
        page: int = 1, 
        per_page: int = 100, 
        q: str = "", 
        status: str = "", 
        platform: str = "", 
        min_views: int = 0,
        no_caption: bool = False,
    ) -> Dict[str, Any]:
        per_page = max(50, min(200, int(per_page or 100)))
        page = max(1, int(page or 1))
        q = (q or "").strip()
        status = (status or "").strip()
        platform = (platform or "").strip()
        min_views = int(min_views or 0)

        query = db.query(ViralMaterial)
        if platform:
            query = query.filter(ViralMaterial.platform == platform)
        if status:
            query = query.filter(ViralMaterial.status == status)
        if min_views > 0:
            query = query.filter(ViralMaterial.views >= min_views)
        if no_caption:
            query = query.filter(func.trim(func.coalesce(ViralMaterial.ai_caption, "")) == "")
        if q:
            like = f"%{q}%"
            found = [ViralMaterial.url.ilike(like), ViralMaterial.title.ilike(like), ViralMaterial.ai_caption.ilike(like)]
            number = q.lstrip("#")
            if number.isdigit() and int(number) < 2**31:
                found.append(ViralMaterial.id == int(number))
            query = query.filter(or_(*found))

        total = query.count()
        total_pages = max(1, int(math.ceil(total / per_page))) if total else 1
        page = min(page, total_pages)

        items = (
            query.order_by(ViralMaterial.created_at.desc())
            .offset((page - 1) * per_page)
            .limit(per_page)
            .all()
        )
        accounts = {acc.id: acc.name for acc in db.query(Account).all()}
        from toolsauto.features.viral_intake.service import ViralService

        reup_by_id = ViralService.batch_reup_by_id(db, items)
        jobs_by_id = ViralService.batch_jobs_by_material(db, {it.id for it in items})
        banner = ViralService.pipeline_banner(db)
        mega_th = int((banner.get("diversity") or {}).get("mega_threshold") or 0)

        return {
            "items": [
                {
                    "item": it,
                    "account_name": accounts.get(it.scraped_by_account_id, "—"),
                    "has_reup": bool(reup_by_id.get(it.id)),
                    "job": jobs_by_id.get(it.id),
                    "is_mega": bool(mega_th > 0 and int(it.views or 0) >= mega_th),
                }
                for it in items
            ],
            "page": page,
            "per_page": per_page,
            "total": total,
            "total_pages": total_pages,
            **banner,
        }
