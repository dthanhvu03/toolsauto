"""
Centralized Pydantic schemas for ToolsAuto.
All request/response models should live here, organized by domain.
"""
from toolsauto.schemas.log import CanonicalLogEvent
from toolsauto.schemas.compliance import KeywordCreateBody, KeywordUpdateBody, TestCheckBody
from toolsauto.schemas.affiliates import (
    BatchItem,
    BatchImportRequest,
    AIGenerateRequest,
    ComplianceTextRequest,
)

__all__ = [
    # Log
    "CanonicalLogEvent",
    # Compliance
    "KeywordCreateBody",
    "KeywordUpdateBody",
    "TestCheckBody",
    # Affiliates
    "BatchItem",
    "BatchImportRequest",
    "AIGenerateRequest",
    "ComplianceTextRequest",
]
