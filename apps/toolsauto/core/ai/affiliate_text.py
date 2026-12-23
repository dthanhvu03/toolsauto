"""Affiliate comment generation — always via AICaptionPipeline (ADR-006)."""
import logging
import json
import re
from typing import Optional

from toolsauto.core.ai.use_cases import AIUseCases

logger = logging.getLogger(__name__)


class AffiliateAIService:
    @staticmethod
    def generate_comment(keyword: str, url: str) -> Optional[str]:
        """
        Persuasive affiliate comment template.
        Uses AIUseCases → pipeline (9Router → native Gemini fallback), not direct RPA/API.
        """
        try:
            raw_response, meta = AIUseCases.generate_affiliate_comment(keyword, url)
            logger.info("[AffiliateAI] pipeline meta=%s", meta)
        except Exception as e:
            logger.error("[AffiliateAI] pipeline error: %s", e)
            return None

        if not raw_response:
            return None

        try:
            match = re.search(r"\{.*\}", raw_response, re.DOTALL)
            if match:
                data = json.loads(match.group(0))
            else:
                data = json.loads(raw_response)

            comment = data.get("comment")
            if comment:
                clean_comment = comment.replace("[LINK]", "").strip()
                return f"{clean_comment} [LINK]"
            return None
        except Exception as e:
            logger.error("[AffiliateAI] Parse Error: %s | Raw: %s", e, raw_response)
            return None
