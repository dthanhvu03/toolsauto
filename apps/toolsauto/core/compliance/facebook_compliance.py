"""
Facebook Content Compliance Checker
3-layer: DB-backed keywords + allowlist + regex (cached) → AI rewrite
"""
from __future__ import annotations

import json
import logging
import re
import threading
import time
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Optional

logger = logging.getLogger(__name__)

CACHE_TTL = 300  # seconds

_keyword_cache: dict[str, Any] = {
    "block": [],
    "warning": [],
    "allowlist": [],
    "regex": [],  # list[tuple[re.Pattern, Severity, str]]  description = evidence label
    "last_loaded": 0,
}
_cache_lock = threading.Lock()


def _load_compliance_from_db() -> None:
    """Load keyword_blacklist + compliance_allowlist + compliance_regex_rules into cache."""
    block_list: list[dict[str, str]] = []
    warning_list: list[dict[str, str]] = []
    allow_list: list[str] = []
    regex_list: list[tuple[re.Pattern, Severity, str]] = []
    try:
        from sqlalchemy import select

        from toolsauto.core.database.core import SessionLocal
        from toolsauto.core.database.models import (
            ComplianceAllowlist,
            ComplianceRegexRule,
            KeywordBlacklist,
        )

        with SessionLocal() as db:
            kw_rows = db.execute(
                select(
                    KeywordBlacklist.keyword,
                    KeywordBlacklist.severity,
                    KeywordBlacklist.category,
                ).where(KeywordBlacklist.is_active.is_(True))
            ).all()

            al_rows = db.execute(
                select(ComplianceAllowlist.phrase).where(
                    ComplianceAllowlist.is_active.is_(True)
                )
            ).all()

            rx_rows = db.execute(
                select(
                    ComplianceRegexRule.pattern,
                    ComplianceRegexRule.description,
                    ComplianceRegexRule.severity,
                )
                .where(ComplianceRegexRule.is_active.is_(True))
                .order_by(ComplianceRegexRule.sort_order, ComplianceRegexRule.id)
            ).all()

        for row in kw_rows:
            kw, sev, cat = row[0], row[1], row[2]
            if not kw:
                continue
            phrase = kw.strip().lower()
            category = (cat or "custom").strip() or "custom"
            s = (sev or "").strip().upper()
            item = {"keyword": phrase, "category": category}
            if s == "VIOLATION":
                block_list.append(item)
            elif s == "WARNING":
                warning_list.append(item)

        for (phrase,) in al_rows:
            if phrase and phrase.strip():
                allow_list.append(phrase.strip().lower())

        for pat, desc, sev in rx_rows:
            if not pat or not pat.strip():
                continue
            label = (desc or "").strip() or pat[:80]
            raw_sev = (sev or "WARNING").strip().upper()
            sev_enum = (
                Severity.VIOLATION if raw_sev == "VIOLATION" else Severity.WARNING
            )
            try:
                compiled = re.compile(pat)
            except re.error as err:
                logger.error(
                    "[Compliance] Skip invalid regex (id pattern len=%s): %s",
                    len(pat),
                    err,
                )
                continue
            regex_list.append((compiled, sev_enum, label))

        with _cache_lock:
            _keyword_cache["block"] = block_list
            _keyword_cache["warning"] = warning_list
            _keyword_cache["allowlist"] = allow_list
            _keyword_cache["regex"] = regex_list
            _keyword_cache["last_loaded"] = time.time()

        logger.info(
            "[Compliance] Loaded DB: %s block, %s warn, %s allowlist, %s regex",
            len(block_list),
            len(warning_list),
            len(allow_list),
            len(regex_list),
        )
        if not block_list and not warning_list:
            logger.warning(
                "[Compliance] No active keywords in keyword_blacklist; only allowlist/regex apply."
            )
    except Exception as e:
        db.rollback()
        logger.error("[Compliance] Failed to load compliance rules: %s", e)


def _maybe_reload_compliance_cache() -> None:
    now = time.time()
    if now - _keyword_cache.get("last_loaded", 0) > CACHE_TTL:
        _load_compliance_from_db()


def _get_keywords() -> tuple[list[dict[str, str]], list[dict[str, str]]]:
    """Active keywords from DB: each item is {\"keyword\", \"category\"}."""
    _maybe_reload_compliance_cache()
    with _cache_lock:
        return (
            list(_keyword_cache.get("block", [])),
            list(_keyword_cache.get("warning", [])),
        )


def _get_allowlist_phrases() -> list[str]:
    _maybe_reload_compliance_cache()
    with _cache_lock:
        return list(_keyword_cache.get("allowlist", []))


def _get_regex_rules() -> list[tuple[re.Pattern, Severity, str]]:
    _maybe_reload_compliance_cache()
    with _cache_lock:
        return list(_keyword_cache.get("regex", []))


def invalidate_keyword_cache() -> None:
    """Force reload on next check (call after CRUD)."""
    with _cache_lock:
        _keyword_cache["last_loaded"] = 0.0


class Severity(str, Enum):
    SAFE = "SAFE"
    WARNING = "WARNING"
    VIOLATION = "VIOLATION"


@dataclass
class ViolationItem:
    category: str
    severity: Severity
    evidence: str
    suggestion: str


@dataclass
class ComplianceResult:
    status: Severity
    violations: list[ViolationItem] = field(default_factory=list)
    rewritten: Optional[str] = None


class CompliancePublishError(ValueError):
    """Raised when content must not be published (VIOLATION)."""


class FacebookComplianceChecker:
    def _mask_allowlisted_phrases(self, content_lower: str) -> str:
        """Replace allowlisted substrings so keyword scan ignores them."""
        masked = content_lower
        for i, phrase in enumerate(_get_allowlist_phrases()):
            if phrase in masked:
                masked = masked.replace(phrase, f" __allow{i}__ ")
        return masked

    def check(self, content: str) -> ComplianceResult:
        violations: list[ViolationItem] = []
        if not content or not content.strip():
            return ComplianceResult(status=Severity.SAFE)

        content_lower = content.lower()
        masked_lower = self._mask_allowlisted_phrases(content_lower)

        block_keywords, warning_keywords = _get_keywords()

        for item in block_keywords:
            kw = item.get("keyword") or ""
            category = item.get("category") or "custom"
            if not kw or kw not in masked_lower:
                continue
            violations.append(
                ViolationItem(
                    category=category,
                    severity=Severity.VIOLATION,
                    evidence=kw,
                    suggestion=f"Xóa hoặc thay thế '{kw}'",
                )
            )

        for item in warning_keywords:
            kw = item.get("keyword") or ""
            category = item.get("category") or "custom"
            if not kw or kw not in masked_lower:
                continue
            violations.append(
                ViolationItem(
                    category=category,
                    severity=Severity.WARNING,
                    evidence=kw,
                    suggestion=f"Làm mềm ngôn ngữ: '{kw}'",
                )
            )

        # Regex rules: synthetic bucket (rules live in DB; no per-rule category column yet)
        for compiled, severity, description in _get_regex_rules():
            if compiled.search(content):
                violations.append(
                    ViolationItem(
                        category="regex",
                        severity=severity,
                        evidence=description,
                        suggestion=f"Sửa định dạng: {description}",
                    )
                )

        if any(v.severity == Severity.VIOLATION for v in violations):
            return ComplianceResult(status=Severity.VIOLATION, violations=violations)
        if violations:
            return ComplianceResult(status=Severity.WARNING, violations=violations)
        return ComplianceResult(status=Severity.SAFE)

    def rewrite(
        self,
        content: str,
        violations: list[ViolationItem],
        product_category: str = "general",
    ) -> str:
        try:
            from toolsauto.core.ai.use_cases import AIUseCases

            result, meta = AIUseCases.rewrite_for_facebook_compliance(
                content, violations, product_category
            )
            if not result:
                logger.error("[Compliance] Rewrite empty from pipeline meta=%s", meta)
                return content
            if "[REJECT]" in result:
                logger.warning("[Compliance] AI rejected rewrite for: %s", content[:50])
                return "[REJECT]"
            return result.strip()
        except Exception as e:
            logger.error("[Compliance] Rewrite failed: %s", e)
            return content

    def check_and_rewrite(
        self,
        content: str,
        product_category: str = "general",
        max_iterations: int = 2,
    ) -> ComplianceResult:
        result = self.check(content)

        if result.status == Severity.SAFE:
            return result

        if result.status == Severity.VIOLATION:
            return result

        current_content = content
        original_violations = list(result.violations)
        for _ in range(max_iterations):
            rewritten = self.rewrite(
                current_content,
                original_violations,
                product_category,
            )

            if rewritten == "[REJECT]":
                return ComplianceResult(
                    status=Severity.VIOLATION,
                    violations=original_violations,
                    rewritten=None,
                )

            new_result = self.check(rewritten)
            if new_result.status == Severity.SAFE:
                return ComplianceResult(
                    status=Severity.WARNING,
                    violations=original_violations,
                    rewritten=rewritten,
                )
            current_content = rewritten

        return ComplianceResult(
            status=Severity.VIOLATION,
            violations=original_violations,
            rewritten=None,
        )


compliance_checker = FacebookComplianceChecker()


def log_violation(
    *,
    content: str,
    violations: list[ViolationItem],
    action: str,
    job_id: Optional[int] = None,
    affiliate_id: Optional[int] = None,
    content_type: str = "comment",
    rewritten: Optional[str] = None,
) -> None:
    from toolsauto.core.database.core import SessionLocal
    from toolsauto.core.database.models import ViolationLog

    try:
        with SessionLocal() as db:
            db.add(
                ViolationLog(
                    job_id=job_id,
                    affiliate_id=affiliate_id,
                    content_type=content_type,
                    original_content=content,
                    rewritten_content=rewritten,
                    violations_found=json.dumps(
                        [
                            {"evidence": v.evidence, "category": v.category}
                            for v in violations
                        ],
                        ensure_ascii=False,
                    ),
                    action_taken=action,
                    checked_at=int(time.time()),
                )
            )
            db.commit()
    except Exception as e:
        db.rollback()
        logger.error("[Compliance] Failed to log violation: %s", e)


# Categories blocked on captions only — COMMENT / affiliate templates may include links.
_CAPTION_ONLY_CATEGORIES = frozenset({"direct_link"})


def apply_content_type_policy(
    result: ComplianceResult,
    content_type: str,
    *,
    job_id: Optional[int] = None,
) -> ComplianceResult:
    """Drop caption-only categories when scanning comment-like content."""
    ct = (content_type or "").strip().lower()
    if ct not in {"comment", "manual_save", "affiliate_template"}:
        return result
    violations = list(result.violations)
    if not violations:
        return result
    skipped = [v for v in violations if v.category in _CAPTION_ONLY_CATEGORIES]
    if not skipped:
        return result
    logger.info(
        "[Compliance] %s: skipping caption-only hits %s (job_id=%s)",
        ct,
        [v.evidence for v in skipped],
        job_id,
    )
    kept = [v for v in violations if v.category not in _CAPTION_ONLY_CATEGORIES]
    if any(v.severity == Severity.VIOLATION for v in kept):
        status = Severity.VIOLATION
    elif kept:
        status = Severity.WARNING
    else:
        status = Severity.SAFE
    return ComplianceResult(status=status, violations=kept)


def check_before_publish(
    comment_text: str,
    *,
    job_id: Optional[int] = None,
    content_type: str = "comment",
) -> str:
    """
    Hard block VIOLATION. SAFE and WARNING pass through (WARNING logged if any hits).

    For comments, skip direct_link hits (http/shopee/…) so affiliate comments can post;
    those rules still hard-block captions.
    """
    result = apply_content_type_policy(
        compliance_checker.check(comment_text),
        content_type,
        job_id=job_id,
    )

    if result.violations:
        log_violation(
            content=comment_text,
            violations=result.violations,
            action=result.status.value,
            job_id=job_id,
            content_type=content_type,
        )

    if result.status == Severity.VIOLATION:
        ev = [v.evidence for v in result.violations]
        raise CompliancePublishError(
            f"Nội dung vi phạm chính sách Facebook: {ev}"
        )

    return comment_text
