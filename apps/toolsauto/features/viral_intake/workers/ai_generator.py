import time
import signal
import sys
import os
import threading
from pathlib import Path
import re
import unicodedata

# apps/ on sys.path so the script runs without PYTHONPATH=apps.
_root = Path(__file__).resolve().parents[4]
if str(_root) not in sys.path:
    sys.path.insert(0, str(_root))
from sqlalchemy.orm import Session
from toolsauto.core.database.core import SessionLocal
from toolsauto.core.queue.queue import QueueService
from toolsauto.core.queue.job import JobService
from toolsauto.core.queue.worker import WorkerService
from toolsauto.core.notifier.service import NotifierService
from toolsauto.core.ai.affiliate_text import AffiliateAIService
from toolsauto.core.database.models import AffiliateLink

# Setup Logging
from toolsauto.utils.logger import setup_shared_logger
logger = setup_shared_logger(__name__ if __name__ != "__main__" else "ai_generator")

import toolsauto.config as config
from toolsauto.core import settings as runtime_settings
from toolsauto.constants import JobStatus


RUNNING = True
CURRENT_JOB_ID = None

# Gemini Circuit Breaker
GEMINI_CONSECUTIVE_FAILURES = 0
GEMINI_CIRCUIT_OPEN = False
GEMINI_CIRCUIT_RESET_TIME = 0

# Affiliate keyword cache (avoid full-table scan mỗi job AI)
_AFF_CACHE_TS = 0.0
_AFF_CACHE_BY_KW: dict = {}
_AFF_CACHE_TTL_SEC = 60.0


_VI_STOPWORDS = {
    "va", "la", "cua", "cho", "voi", "mot", "nhung", "cac", "dang", "se", "roi",
    "nhe", "nha", "nhi", "qua", "rat", "deo", "day", "kia", "nay", "do", "video",
    "clip", "review", "hang", "shop", "mua", "ban", "san", "pham", "duong", "dep",
}


def _normalize_text_for_match(value: str) -> str:
    raw = (value or "").strip().lower()
    if not raw:
        return ""
    deaccent = "".join(ch for ch in unicodedata.normalize("NFD", raw) if unicodedata.category(ch) != "Mn")
    deaccent = re.sub(r"[^a-z0-9]+", " ", deaccent)
    return re.sub(r"\s+", " ", deaccent).strip()


def _extract_affiliate_hints(ai_result: dict, caption_text: str) -> list[str]:
    hints: list[str] = []
    affiliate_keyword = (ai_result.get("affiliate_keyword") or "").strip()
    if affiliate_keyword:
        hints.append(affiliate_keyword)
    for kw in (ai_result.get("keywords") or []):
        text = str(kw).strip()
        if text:
            hints.append(text)
    # Lấy thêm cụm từ từ caption để tăng tỉ lệ bắt trúng keyword kho.
    for piece in re.findall(r"[A-Za-zÀ-ỹ0-9]{3,}(?:\s+[A-Za-zÀ-ỹ0-9]{3,}){0,2}", caption_text or ""):
        hints.append(piece.strip())
    # Deduplicate giữ thứ tự.
    seen = set()
    uniq: list[str] = []
    for h in hints:
        key = _normalize_text_for_match(h)
        if not key or key in seen:
            continue
        seen.add(key)
        uniq.append(h.strip())
    return uniq


def _match_affiliate_from_hints(aff_by_keyword: dict, ai_result: dict, caption_text: str):
    matched_kw = (ai_result.get("affiliate_keyword") or "").strip()
    if matched_kw:
        direct = aff_by_keyword.get(matched_kw.lower())
        if direct:
            return direct, "direct_affiliate_keyword"

    hints = _extract_affiliate_hints(ai_result, caption_text)
    if not hints:
        return None, "no_hints"

    corpus = " ".join(_normalize_text_for_match(h) for h in hints)
    best_link = None
    best_score = 0
    best_reason = "no_match"

    for kw, link in aff_by_keyword.items():
        kw_norm = _normalize_text_for_match(kw)
        if not kw_norm:
            continue
        score = 0
        if kw_norm in corpus:
            score += 100 + len(kw_norm)
        kw_tokens = [t for t in kw_norm.split() if len(t) >= 3 and t not in _VI_STOPWORDS]
        overlap = sum(1 for t in kw_tokens if t in corpus)
        score += overlap * 15
        if score > best_score:
            best_score = score
            best_link = link
            best_reason = f"hint_overlap={overlap}"

    if best_link and best_score >= 25:
        return best_link, best_reason
    return None, "score_below_threshold"


def _enqueue_affiliate_lookup(job_id: int, ai_result: dict, caption_text: str, reason: str) -> dict:
    """
    Lưu yêu cầu tra Shopee affiliate vào runtime queue (file JSON),
    để operator/bot xử lý ở bước sau mà không cần migration DB.
    """
    from toolsauto.features.affiliates.lookup_queue import load_queue, save_queue

    hints = _extract_affiliate_hints(ai_result, caption_text)[:8]
    normalized_hints = [_normalize_text_for_match(x) for x in hints]
    normalized_hints = [x for x in normalized_hints if x]
    fingerprint = "|".join(normalized_hints[:3]) or f"job-{job_id}"
    item = {
        "job_id": job_id,
        "reason": reason,
        "affiliate_keyword": (ai_result.get("affiliate_keyword") or "").strip(),
        "hints": hints,
        "fingerprint": fingerprint,
        "created_at": int(time.time()),
        "status": "PENDING_LOOKUP",
    }

    queue = load_queue()
    # Deduplicate theo fingerprint để tránh spam queue khi retry cùng 1 nội dung.
    exists = any(
        (q.get("fingerprint") == fingerprint and q.get("status") == "PENDING_LOOKUP")
        for q in queue
        if isinstance(q, dict)
    )
    if not exists:
        queue.append(item)
        save_queue(queue)
    return item


def _get_affiliate_by_keyword(db: Session) -> dict:
    global _AFF_CACHE_TS, _AFF_CACHE_BY_KW
    now = time.time()
    if _AFF_CACHE_BY_KW and (now - _AFF_CACHE_TS) < _AFF_CACHE_TTL_SEC:
        return _AFF_CACHE_BY_KW
    by_kw: dict = {}
    try:
        for link in db.query(AffiliateLink).all():
            if link.keyword:
                by_kw[link.keyword.lower().strip()] = link
    except Exception:
        by_kw = {}
    _AFF_CACHE_BY_KW = by_kw
    _AFF_CACHE_TS = now
    return by_kw

# Infra backoff (when chromedriver/UI freezes / local read timeouts)
GEMINI_INFRA_BACKOFF_LEVEL = 0
GEMINI_NEXT_ALLOWED_TS = 0
GEMINI_INFRA_BACKOFF_SCHEDULE_SEC = [300, 900, 1800]  # 5m -> 15m -> 30m

def handle_sigterm(signum, frame):
    """Graceful shutdown handler for SIGTERM/SIGINT."""
    global RUNNING
    logger.warning("Received termination signal. Preparing to shut down...")
    RUNNING = False
    
    if CURRENT_JOB_ID is not None:
        logger.warning("Waiting for AI Job %s to finish before exiting...", CURRENT_JOB_ID)
    else:
        logger.info("No active job, exiting safely.")
        sys.exit(0)

def register_signals():
    signal.signal(signal.SIGINT, handle_sigterm)
    signal.signal(signal.SIGTERM, handle_sigterm)
    # Windows: the local supervisor stops children with CTRL_BREAK_EVENT (SIGBREAK).
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, handle_sigterm)

def process_draft_job(db: Session):
    """
    Attempts to claim and process one DRAFT job for AI Caption Generation.
    Returns True if a job was found, False otherwise.
    """
    # `GEMINI_CIRCUIT_RESET_TIME` TỪNG THIẾU ở đây: dòng gán bên dưới ghi vào biến CỤC BỘ nên
    # mốc hết hạn toàn cục giữ nguyên 0 ⇒ `time.time() >= 0` luôn đúng ⇒ ngắt mạch vừa mở đã
    # đóng lại ở vòng sau. Tin Telegram báo "tạm ngưng 30 phút" chưa bao giờ đúng.
    global CURRENT_JOB_ID, GEMINI_CONSECUTIVE_FAILURES, GEMINI_CIRCUIT_OPEN, GEMINI_CIRCUIT_RESET_TIME
    global GEMINI_INFRA_BACKOFF_LEVEL, GEMINI_NEXT_ALLOWED_TS

    # Apply runtime overrides (DB) to this process config (Whisper/limits/toggles)
    try:
        from toolsauto.core.settings import apply_runtime_overrides_to_config
        apply_runtime_overrides_to_config(db)
    except Exception:
        pass
    
    if GEMINI_CIRCUIT_OPEN:
        return False

    # If infra backoff is active, don't claim any new jobs yet.
    if GEMINI_NEXT_ALLOWED_TS and time.time() < GEMINI_NEXT_ALLOWED_TS:
        return False
        
    # Needs a dedicated claim function if multiple workers run, but our claim_draft_job 
    # uses FOR UPDATE / row locking appropriately if we wrap it in transactions.
    # SQLite doesn't truly do FOR UPDATE (it's database level), but our single AI worker ensures safety.
    job = QueueService.claim_draft_job(db)
    if not job:
        return False
        
    CURRENT_JOB_ID = job.id
    logger.info("[AI_GEN] [Job-%s] [CLAIM] Claimed DRAFT for AI generation", job.id)
    try:
        NotifierService._broadcast(
            f"🤖 <b>AI đang xử lý</b>\n"
            f"📋 Job #{job.id} | {job.platform} ({job.account.name if job.account else 'Unknown'})\n"
            f"⏳ Trạng thái: AI_PROCESSING"
        )
    except Exception:
        pass
    
    heartbeat_stop = threading.Event()
    heartbeat_interval = 60

    def _heartbeat_loop(job_id: int):
        while not heartbeat_stop.is_set():
            try:
                with SessionLocal() as hb_db:
                    JobService.update_heartbeat(hb_db, job_id)
            except Exception as hb_err:
                # [HB-Fix] Log at DEBUG level to reduce main log noise
                logger.debug("[AI_GEN] [Job-%s] [HEARTBEAT] Refresh failed: %s", job_id, hb_err)
            heartbeat_stop.wait(heartbeat_interval)

    heartbeat_thread = threading.Thread(
        target=_heartbeat_loop,
        args=(job.id,),
        daemon=True,
    )
    heartbeat_thread.start()
    
    try:
        from toolsauto.core.orchestrator import ContentOrchestrator
        from toolsauto.core.orchestrator import OutputContractViolation
        
        target_video = job.resolved_processed_media_path if job.resolved_processed_media_path else job.resolved_media_path
        
        existing_salt_match = re.search(r'\[ref:[a-zA-Z0-9]+\]|#v\d{4}', job.caption or "")
        existing_salt = existing_salt_match.group(0) if existing_salt_match else ""
        user_context = (job.caption or "").replace(r"[AI_GENERATE]", "").replace(existing_salt, "").strip()
        
        if user_context.startswith("Context:"):
            user_context = user_context.replace("Context:", "", 1).strip()
            
        orchestrator = ContentOrchestrator()
        ai_style = getattr(job, "ai_style", "short") or "short"

        # Resolve page name & niches for page-aware caption generation
        page_name = ""
        page_niches = []
        if job.target_page and job.account:
            for p in (job.account.managed_pages_list or []):
                if p.get("url") and job.target_page in p["url"]:
                    page_name = p.get("name", "")
                    break
            pn_map = job.account.page_niches_map or {}
            for p_url, niches in pn_map.items():
                if job.target_page in p_url:
                    page_niches = niches if isinstance(niches, list) else []
                    break

        # Fetch available affiliate keywords from DB to let AI match products
        aff_by_keyword = _get_affiliate_by_keyword(db)
        aff_keywords = [link.keyword for link in aff_by_keyword.values()]

        try:
            ai_result = orchestrator.generate_caption(
                target_video, style=ai_style, context=user_context,
                page_name=page_name, page_niches=page_niches,
                affiliate_keywords=aff_keywords
            )
        except OutputContractViolation:
            # Strict JSON mode: do not save prose/options. Retry later with backoff (max 3).
            idx = min(GEMINI_INFRA_BACKOFF_LEVEL, len(GEMINI_INFRA_BACKOFF_SCHEDULE_SEC) - 1)
            backoff_sec = GEMINI_INFRA_BACKOFF_SCHEDULE_SEC[idx]
            GEMINI_INFRA_BACKOFF_LEVEL = min(GEMINI_INFRA_BACKOFF_LEVEL + 1, len(GEMINI_INFRA_BACKOFF_SCHEDULE_SEC) - 1)
            GEMINI_NEXT_ALLOWED_TS = time.time() + backoff_sec

            try:
                job.tries = int(job.tries or 0) + 1
            except Exception:
                job.tries = 1

            max_retries = runtime_settings.get_int("ai.max_retries", 3, db=db)
            if int(job.tries) <= max_retries:
                job.status = JobStatus.DRAFT
                job.last_error = f"Gemini output contract violation (try {job.tries}/3). Backoff {backoff_sec}s."
                db.commit()
                logger.warning("[AI_GEN] [Job-%s] [CONTRACT_RETRY] Output contract violation. Keep DRAFT + backoff %ss (try=%s/3).", job.id, backoff_sec, job.tries)
                try:
                    NotifierService._broadcast(
                        f"⚠️ <b>Gemini trả sai format (không phải JSON)</b>\n"
                        f"📋 Job #{job.id}\n"
                        f"⏳ Backoff: {int(backoff_sec/60)} phút rồi tự thử lại.\n"
                        f"📝 Lý do: Enforce JSON output contract"
                    )
                except Exception:
                    pass
                return True
            else:
                job.status = JobStatus.FAILED
                job.last_error = "Gemini output contract violated repeatedly (>3)."
                db.commit()
                logger.error("[AI_GEN] [Job-%s] [CONTRACT_FAILED] Output contract violated repeatedly. Mark FAILED.", job.id)
                try:
                    NotifierService._broadcast(
                        f"🚨 <b>Gemini sai format liên tục</b>\n"
                        f"❌ Job #{job.id}\n"
                        f"🛑 Đã quá 3 lần retry. Mark FAILED.\n"
                        f"👉 Cần xem lại prompt/rules."
                    )
                except Exception:
                    pass
                return True
        
        if ai_result and ai_result.get("caption"):
            final_text = ai_result["caption"].strip()
            hashtags = ai_result.get("hashtags")
            if hashtags:
                final_text += "\n\n" + " ".join(hashtags)
            if existing_salt:
                final_text += f"\n\n{existing_salt}"
                
            job.caption = final_text
            job.status = JobStatus.DRAFT
            
            # Pass AI generated keywords to notifier temporarily
            job._ai_keywords = ai_result.get("keywords") or []
            
            # Affiliate injector — tracking parity với bulk create
            aff_link, aff_match_reason = _match_affiliate_from_hints(aff_by_keyword, ai_result, final_text)
            if aff_link:
                try:
                    from toolsauto.core.compliance.facebook_compliance import compliance_checker, Severity
                    from toolsauto.core.queue.job import JobService as _JobSvc

                    template = aff_link.comment_template or "Xem thêm tại [LINK]"
                    # Compliance gate lúc inject (WARNING → rewrite; VIOLATION → bỏ comment)
                    probe = template.replace("[LINK]", aff_link.url)
                    comp = compliance_checker.check_and_rewrite(probe, product_category="general")
                    if comp.status == Severity.VIOLATION:
                        logger.warning(
                            "[AI_GEN] [Job-%s] [AFFILIATE] Skip inject — VIOLATION keyword=%s",
                            job.id, aff_link.keyword,
                        )
                    else:
                        safe_template = template
                        if comp.rewritten:
                            safe_template = comp.rewritten.replace(aff_link.url, "[LINK]")
                        _JobSvc.attach_affiliate_to_job(
                            job,
                            affiliate_url=aff_link.url,
                            comment_template=safe_template,
                        )
                        logger.info(
                            "[AI_GEN] [Job-%s] [AFFILIATE] Injected keyword=%s reason=%s tracking=%s",
                            job.id, aff_link.keyword, aff_match_reason, job.tracking_code,
                        )
                except Exception as e:
                    logger.error("[AI_GEN] [Job-%s] [AFFILIATE_ERR] %s", job.id, e)
            else:
                # Chưa khớp kho affiliate: đẩy vào lookup queue + log sự kiện để operator/bot tra Shopee.
                try:
                    queue_item = _enqueue_affiliate_lookup(job.id, ai_result, final_text, aff_match_reason)
                    JobService._log_event(
                        db,
                        job.id,
                        "INFO",
                        "AFFILIATE_LOOKUP_REQUIRED",
                        meta=str(queue_item),
                    )
                except Exception:
                    pass

            db.commit()
            logger.info("[AI_GEN] [Job-%s] [DRAFT_READY] AI generation complete. Awaiting user approval.", job.id)
            NotifierService.notify_draft_ready(job)
            try:
                NotifierService._broadcast(
                    f"✅ <b>AI đã trả lời xong</b>\n"
                    f"📋 Job #{job.id}\n"
                    f"🟡 Đang chờ anh duyệt (DRAFT)"
                )
            except Exception:
                pass
            
            # Khởi động lại đếm lỗi trên thành công
            GEMINI_CONSECUTIVE_FAILURES = 0
            GEMINI_INFRA_BACKOFF_LEVEL = 0
            GEMINI_NEXT_ALLOWED_TS = 0
        else:
            try:
                job.tries = int(job.tries or 0) + 1
            except Exception:
                job.tries = 1

            max_retries = runtime_settings.get_int("ai.max_retries", 3, db=db)
            if int(job.tries) <= max_retries:
                job.status = JobStatus.DRAFT
                job.last_error = f"AI Generation returned empty result (try {job.tries}/3)"
                db.commit()
                # Thêm backoff để không lặp vô cực
                idx = min(GEMINI_INFRA_BACKOFF_LEVEL, len(GEMINI_INFRA_BACKOFF_SCHEDULE_SEC) - 1)
                backoff_sec = GEMINI_INFRA_BACKOFF_SCHEDULE_SEC[idx]
                GEMINI_INFRA_BACKOFF_LEVEL = min(GEMINI_INFRA_BACKOFF_LEVEL + 1, len(GEMINI_INFRA_BACKOFF_SCHEDULE_SEC) - 1)
                GEMINI_NEXT_ALLOWED_TS = time.time() + backoff_sec
                
                logger.warning("[AI_GEN] [Job-%s] [EMPTY_RETRY] AI returned empty. Keep DRAFT + backoff %ss (try=%d/3).", job.id, backoff_sec, job.tries)
            else:
                job.status = JobStatus.FAILED
                job.last_error = "AI Generation returned empty repeatedly (>3). Mark FAILED."
                db.commit()
                logger.error("[AI_GEN] [Job-%s] [EMPTY_FAILED] AI returned empty repeatedly. Mark FAILED.", job.id)
                try:
                    NotifierService._broadcast(
                        f"🚨 <b>Lỗi AI Trả về Rỗng Liên Tục</b>\n"
                        f"❌ Job #{job.id}\n"
                        f"🛑 Đã quá 3 lần retry bị rỗng. Đánh dấu FAILED."
                    )
                except Exception:
                    pass
        
    except Exception as e:
        logger.exception("[AI_GEN] [Job-%s] [EXCEPTION] Unhandled exception during AI generation: %s", job.id, e)
        if type(e).__name__ == "GeminiMaxRetriesExceeded":
            msg = str(e)

            # Policy per PLAN-20260317-01 (Review):
            # - Auth/Cookie/Captcha => FAILED + circuit breaker
            # - Infra timeout/driver crash => DO NOT FAILED; backoff and retry later
            from toolsauto.constants import GEMINI_INFRA_MARKERS, GEMINI_AUTH_MARKERS
            infra_markers = GEMINI_INFRA_MARKERS
            auth_markers = GEMINI_AUTH_MARKERS

            is_infra = any(m in msg for m in infra_markers)
            is_auth = any(m.lower() in msg.lower() for m in auth_markers)
            is_policy = any(p in msg.lower() for p in ["content policy", "safety", "unsafe", "can't help", "refuse"])

            if is_infra and not is_auth:
                # Backoff globally (machine is under pressure / chromedriver hanged)
                idx = min(GEMINI_INFRA_BACKOFF_LEVEL, len(GEMINI_INFRA_BACKOFF_SCHEDULE_SEC) - 1)
                backoff_sec = GEMINI_INFRA_BACKOFF_SCHEDULE_SEC[idx]
                GEMINI_INFRA_BACKOFF_LEVEL = min(GEMINI_INFRA_BACKOFF_LEVEL + 1, len(GEMINI_INFRA_BACKOFF_SCHEDULE_SEC) - 1)
                GEMINI_NEXT_ALLOWED_TS = time.time() + backoff_sec
                # Per-plan: backoff retry tối đa 3 lần rồi mới FAILED
                try:
                    job.tries = int(job.tries or 0) + 1
                except Exception:
                    job.tries = 1
                max_retries = runtime_settings.get_int("ai.max_retries", 3, db=db)
                if int(job.tries) <= max_retries:
                    job.status = JobStatus.DRAFT
                    job.last_error = f"Gemini infra timeout (try {job.tries}/3). Backoff {backoff_sec}s. Last: {msg}"
                    db.commit()
                    logger.error("[AI_GEN] [Job-%s] [INFRA_TIMEOUT] Keep DRAFT + backoff %ss (try=%s/3).", job.id, backoff_sec, job.tries)
                else:
                    job.status = JobStatus.FAILED
                    job.last_error = f"Gemini infra timeout exceeded (>{3} retries). Last: {msg}"
                    db.commit()
                    logger.error("[AI_GEN] [Job-%s] [INFRA_FAILED] Infra timeout exceeded retries. Mark FAILED.", job.id)
                try:
                    NotifierService._broadcast(
                        f"⚠️ <b>Gemini RPA bị timeout/hạ tầng</b>\n"
                        f"📋 Job #{job.id}\n"
                        f"⏳ Backoff: {int(backoff_sec/60)} phút rồi tự thử lại.\n"
                        f"📝 Error: {msg[:180]}"
                    )
                except Exception:
                    pass
                # DO NOT increment circuit-breaker failures for infra
            elif is_auth:
                # Cookie/auth issues: FAILED + open circuit breaker immediately
                job.status = JobStatus.FAILED
                job.last_error = f"Gemini auth/cookie failed: {msg}"
                db.commit()
                GEMINI_CONSECUTIVE_FAILURES = 999
                GEMINI_CIRCUIT_OPEN = True
                GEMINI_CIRCUIT_RESET_TIME = time.time() + 1800  # 30m
                try:
                    NotifierService._broadcast(
                        f"🚨 <b>GEMINI COOKIE/AUTH FAILED</b>\n"
                        f"❌ Job #{job.id}\n"
                        f"🛑 Circuit breaker: tạm ngưng 30 phút.\n"
                        f"👉 Cần login lấy cookie mới.\n"
                        f"📝 Error: {msg[:220]}"
                    )
                except Exception:
                    pass
            elif is_policy:
                # Content policy refusal: FAILED (user needs to adjust content/prompt)
                job.status = JobStatus.FAILED
                job.last_error = f"Gemini content policy refused: {msg}"
                db.commit()
                try:
                    NotifierService._broadcast(
                        f"🚫 <b>Gemini từ chối (Content Policy)</b>\n"
                        f"❌ Job #{job.id}\n"
                        f"📝 Error: {msg[:220]}"
                    )
                except Exception:
                    pass
            else:
                logger.error("[AI_GEN] [Job-%s] [AUTH_FAILED] Gemini auth/logic failed after retries. Mark FAILED.", job.id)
                job.status = JobStatus.FAILED
                job.last_error = f"Gemini RPA Failed: {e}"
                db.commit()
                GEMINI_CONSECUTIVE_FAILURES += 1
                error_msg_template = (
                    f"🚨 <b>GEMINI RPA FAILED</b>\n"
                    f"❌ Job ID: {job.id}\n"
                    f"⚠️ Error: Gemini không phản hồi sau 3 lần thử retry.\n"
                    f"🛑 Trạng thái: FAILED (cần kiểm tra cookie/prompt)."
                )
                NotifierService._broadcast(error_msg_template)
                _check_gemini_circuit(db)
        else:
            try:
                job.tries = int(job.tries or 0) + 1
            except Exception:
                job.tries = 1

            max_retries = runtime_settings.get_int("ai.max_retries", 3, db=db)
            if int(job.tries) <= max_retries:
                job.status = JobStatus.DRAFT
                job.last_error = f"AI Generation Error (try {job.tries}/3): {e}"
                db.commit()
                
                idx = min(GEMINI_INFRA_BACKOFF_LEVEL, len(GEMINI_INFRA_BACKOFF_SCHEDULE_SEC) - 1)
                backoff_sec = GEMINI_INFRA_BACKOFF_SCHEDULE_SEC[idx]
                GEMINI_INFRA_BACKOFF_LEVEL = min(GEMINI_INFRA_BACKOFF_LEVEL + 1, len(GEMINI_INFRA_BACKOFF_SCHEDULE_SEC) - 1)
                GEMINI_NEXT_ALLOWED_TS = time.time() + backoff_sec
                
                logger.warning("[AI_GEN] [Job-%s] [EXCEPTION_RETRY] Unhandled exception: %s. Keep DRAFT + backoff %ss (try=%d/3).", job.id, e, backoff_sec, job.tries)
            else:
                job.status = JobStatus.FAILED
                job.last_error = f"AI Generation Error repeatedly (>3): {e}. Mark FAILED."
                db.commit()
                logger.error("[AI_GEN] [Job-%s] [EXCEPTION_FAILED] AI generation error exceeded retries. Mark FAILED.", job.id)
                try:
                    NotifierService._broadcast(
                        f"🚨 <b>Lỗi AI Generation Liên Tục</b>\n"
                        f"❌ Job #{job.id}\n"
                        f"🛑 Đã quá 3 lần retry bị lỗi. Đánh dấu FAILED.\n"
                        f"⚠️ Lỗi: {str(e)[:100]}"
                    )
                except Exception:
                    pass
    finally:
        heartbeat_stop.set()
        try:
            heartbeat_thread.join(timeout=5)
        except Exception:
            pass
        CURRENT_JOB_ID = None
        
    return True

def _process_pending_affiliate_links(db: Session):
    """
    Finds AffiliateLinks with ai_status=JobStatus.PENDING and generates comments.
    Processes one link per tick to minimize rate limiting impact.
    """
    link = db.query(AffiliateLink).filter(AffiliateLink.ai_status == JobStatus.PENDING).first()
    if not link:
        return

    link.ai_status = "PROCESSING"
    db.commit()
    
    logger.info(f"[AffiliateBot] Generating comment for keyword: {link.keyword}")
    try:
        new_comment = AffiliateAIService.generate_comment(link.keyword, link.url)
        if new_comment:
            link.comment_template = new_comment
            link.ai_status = JobStatus.DONE
            logger.info(f"[AffiliateBot] Successfully generated comment for: {link.keyword}")
        else:
            link.ai_status = JobStatus.FAILED
            logger.warning(f"[AffiliateBot] Failed to generate comment for: {link.keyword}")
    except Exception as e:
        link.ai_status = JobStatus.FAILED
        logger.error(f"[AffiliateBot] Exception generating comment: {e}")
    
    db.commit()

def _check_gemini_circuit(db):
    global GEMINI_CONSECUTIVE_FAILURES, GEMINI_CIRCUIT_OPEN, GEMINI_CIRCUIT_RESET_TIME
    if GEMINI_CONSECUTIVE_FAILURES >= 3 and not GEMINI_CIRCUIT_OPEN:
        logger.error("🚨 3 CONSECUTIVE GEMINI FAILURES DETECTED! OPENING CIRCUIT BREAKER FOR 1 HOUR.")
        GEMINI_CIRCUIT_OPEN = True
        GEMINI_CIRCUIT_RESET_TIME = time.time() + 3600
        try:
            NotifierService._broadcast(
                "🚨 <b>CRITICAL ALERT: GEMINI CIRCUIT BREAKER OPEN</b> 🚨\n\n"
                "Worker AI Generator đã ngưng hoạt động vì lỗi Gemini liên tục (3 lần).\n"
                "👉 Hãy kiểm tra lại cookies hoặc reload trình duyệt để lấy cookie mới.\n"
                "⏱ Hệ thống sẽ tự thử lại sau 1 GIỜ."
            )
        except Exception:
            pass

def _auto_style_default(db):
    """If a job has been AWAITING_STYLE for > 30 minutes, default to 'short' and move to DRAFT."""
    from toolsauto.core.database.models import Job
    from sqlalchemy.orm import selectinload
    import time
    
    threshold_ts = int(time.time()) - 1800 # 30 mins
    
    jobs_to_update = (
        db.query(Job)
        .options(selectinload(Job.account))
        .filter(
            Job.status == JobStatus.AWAITING_STYLE,
            Job.created_at < threshold_ts,
        )
        .all()
    )
    
    if jobs_to_update:
        logger.info("Auto-defaulting %d AWAITING_STYLE jobs to 'short' (30m timeout passed)", len(jobs_to_update))
        for j in jobs_to_update:
            j.ai_style = "short"
            j.status = JobStatus.DRAFT
            
            # Optionally notify that it was auto-selected
            from toolsauto.core.notifier.service import NotifierService
            account_name = j.account.name if j.account else "Unknown"
            try:
                NotifierService._broadcast(f"⏳ <b>Hết thời gian chờ (30 phút)</b>\nJob #{j.id} ({account_name}) đã tự động được chọn phong cách: NGẮN GỌN (SHORT).\nAI đang tiến hành viết nội dung...")
            except Exception:
                pass
        db.commit()

def run_loop():
    """Main AI Generator loop."""
    # `GEMINI_CONSECUTIVE_FAILURES` TỪNG THIẾU: dòng reset bên dưới ghi vào biến cục bộ nên
    # bộ đếm lỗi toàn cục không bao giờ về 0.
    global RUNNING, GEMINI_CIRCUIT_OPEN, GEMINI_CIRCUIT_RESET_TIME, GEMINI_CONSECUTIVE_FAILURES
    from toolsauto.core.notifier.service import TelegramNotifier
    NotifierService.register(TelegramNotifier(config.TELEGRAM_BOT_TOKEN, config.TELEGRAM_CHAT_ID))

    logger.info("AI Worker started. Press Ctrl+C to stop.")
    
    # ─── MANGAGE STUCK JOBS ON STARTUP ───
    try:
        from toolsauto.core.database.models import Job
        with SessionLocal() as db:
            stuck_jobs = db.query(Job).filter(Job.status == JobStatus.AI_PROCESSING).update({"status": JobStatus.DRAFT})
            if stuck_jobs > 0:
                logger.info("Reset %d stuck jobs from AI_PROCESSING to DRAFT on startup.", stuck_jobs)
            db.commit()
    except Exception as e:
        logger.error("Failed to reset stuck AI jobs on startup: %s", e)
    
    register_signals()
    logger.info("Entering AI polling loop. Tick=60s")
    # Adaptive idle backoff to reduce DB polling when no draft jobs
    idle_sleep = int(os.getenv("AI_IDLE_SLEEP_BASE_SEC", "30"))
    idle_sleep_cap = int(os.getenv("AI_IDLE_SLEEP_CAP_SEC", "120"))
    
    while RUNNING:
        try:
            # Check Circuit Breaker timer
            if GEMINI_CIRCUIT_OPEN:
                if time.time() >= GEMINI_CIRCUIT_RESET_TIME:
                    logger.info("⏱ Circuit Breaker timeout reached. Closing circuit and retrying...")
                    GEMINI_CIRCUIT_OPEN = False
                    GEMINI_CONSECUTIVE_FAILURES = 0 # reset partial
                else:
                    time.sleep(60)
                    continue

            with SessionLocal() as db:
                state = WorkerService.get_or_create_state(db)
                
                if state.pending_command in ("REQUEST_EXIT", "RESTART_REQUESTED"):
                    logger.warning(f"Received pending command: {state.pending_command}. Graceful exit requested.")
                    break
                    
                if state.worker_status == "PAUSED":
                    time.sleep(60)
                    continue
                
                # Check for jobs that need auto-defaulting because user didn't respond to telegram style selection
                _auto_style_default(db)
                
                # Check for affiliate links needing AI comments (Phase 3 SaaS Hardening)
                _process_pending_affiliate_links(db)

                # Auto-resolve Shopee lookup queue against warehouse when possible
                try:
                    from toolsauto.features.affiliates.lookup_queue import process_pending_against_warehouse
                    process_pending_against_warehouse(db, limit=10)
                except Exception as lookup_err:
                    logger.debug("[AI_GEN] lookup queue process skipped: %s", lookup_err)
                
                found_job = process_draft_job(db)
                
            if not found_job and RUNNING:
                time.sleep(idle_sleep)
                idle_sleep = min(idle_sleep * 2, idle_sleep_cap)
            else:
                idle_sleep = int(os.getenv("AI_IDLE_SLEEP_BASE_SEC", "30"))
                
        except Exception:
            logger.exception("AI Worker encountered a core loop error. Will retry.")
            time.sleep(60)
            
    logger.info("AI Worker process completed gracefully.")

if __name__ == "__main__":
    run_loop()
