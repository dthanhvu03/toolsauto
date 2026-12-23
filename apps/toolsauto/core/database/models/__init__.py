"""SQLAlchemy ORM models — re-exported here for backward compatibility.

Historical layout had a single `apps/toolsauto/database/models.py` file. After the
TASK-022 split, models live in domain submodules. Every previous import path
of the form `from toolsauto.core.database.models import X` continues to work because
each class is re-exported below.

When adding a new model:
1. Create the class in the domain file (or a new domain file).
2. Add it to the import block AND `__all__` below.
"""

from toolsauto.core.database.models.base import Base, now_ts

# Domain models — order chosen for human readability, not import dependency.
# SQLAlchemy resolves cross-table relationships via string names, so import
# order does not matter for ORM correctness.
from toolsauto.core.database.models.accounts import Account, EngagementSession
from toolsauto.core.database.models.jobs import Job, JobEvent
from toolsauto.core.database.models.viral import (
    AffiliateLink,
    CompetitorReel,
    DiscoveredChannel,
    PageInsight,
    ViralMaterial,
    ViralSource,
)
from toolsauto.core.database.models.incidents import IncidentGroup, IncidentLog
from toolsauto.core.database.models.threads import NewsArticle, ThreadsInteraction
from toolsauto.core.database.models.settings import (
    AuditLog,
    CtaTemplate,
    PlatformConfig,
    PlatformSelector,
    RuntimeSetting,
    RuntimeSettingAudit,
    SystemState,
    WorkflowDefinition,
)
from toolsauto.core.database.models.compliance import (
    ComplianceAllowlist,
    ComplianceRegexRule,
    KeywordBlacklist,
    ViolationLog,
)
from toolsauto.core.database.models.doctype import DocRecord, DocType
from toolsauto.core.database.models.studio import (
    StudioAnalysis,
    StudioAsset,
    StudioChannel,
    StudioProject,
    StudioTask,
    StudioTemplate,
)

__all__ = [
    "Base",
    "now_ts",
    # accounts
    "Account",
    "EngagementSession",
    # jobs
    "Job",
    "JobEvent",
    # viral / discovery / affiliate / insights
    "ViralMaterial",
    "ViralSource",
    "DiscoveredChannel",
    "CompetitorReel",
    "PageInsight",
    "AffiliateLink",
    # incidents
    "IncidentLog",
    "IncidentGroup",
    # threads
    "NewsArticle",
    "ThreadsInteraction",
    # settings / system / audit / platform
    "SystemState",
    "RuntimeSetting",
    "RuntimeSettingAudit",
    "AuditLog",
    "PlatformConfig",
    "WorkflowDefinition",
    "PlatformSelector",
    "CtaTemplate",
    # compliance
    "KeywordBlacklist",
    "ComplianceAllowlist",
    "ComplianceRegexRule",
    "ViolationLog",
    # doctype (PLAN-109)
    "DocType",
    "DocRecord",
    # studio (ADR-061)
    "StudioAsset",
    "StudioAnalysis",
    "StudioTemplate",
    "StudioChannel",
    "StudioProject",
    "StudioTask",
]
