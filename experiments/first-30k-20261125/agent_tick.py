"""One PLAN-194 tick. Reads the two-bot ledger, asks Xingchi, writes a checkpoint.

No claim, no public post, no price or wallet change. Default is a dry run.
``--once`` sends exactly one HTTP request to /responses and checkpoints that
cycle. Status and metrics are included in that request. A tool call in the
reply is ignored and does not send another request.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import re
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FOLDER = Path(__file__).resolve().parent
STATE = FOLDER / "continuous-state.json"
CONFIG = ROOT / "storage/db/config/9router_config.json"
MEMORY = ROOT / "storage/db/config/acquisition_agent_memory.json"
SLUG = re.compile(r"cycle_result=([a-z0-9_]{8,80})")
SECRET = re.compile(r"\b(?:sk-[A-Za-z0-9_-]{8,}|gh[pousr]_[A-Za-z0-9_-]{20,}|xox[baprs]-[A-Za-z0-9_-]{20,})\b")
BEARER = re.compile(r"(?i)\b(Bearer\s+|(?:api[_-]?key|access[_-]?token|refresh[_-]?token)\s*[:=]\s*)[^\s,;\"']+")
URL = re.compile(r"https?://\S+")
REPLY_DIAGNOSTIC_LIMIT = 1200
REQUEST_ID = re.compile(r"[A-Za-z0-9._:-]{1,128}\Z")
REQUEST_ERRORS = {
    "ConnectionError", "ConnectTimeout", "ReadTimeout", "Timeout", "ProxyError",
    "SSLError", "ChunkedEncodingError", "TooManyRedirects", "InvalidURL",
    "InvalidSchema", "MissingSchema", "InvalidHeader", "URLRequired", "RequestException",
}


class RouteError(RuntimeError):
    def __init__(self, message, *, category="route", http_status=None, request_id=None):
        super().__init__(message)
        self.diagnostic_category = category if category in {"route", "transport", "http", "response"} else "route"
        self.diagnostic_http_status = (
            http_status if isinstance(http_status, int) and 100 <= http_status <= 599 else None
        )
        value = str(request_id or "").strip()
        self.diagnostic_request_id = value if REQUEST_ID.fullmatch(value) else None


def redact(value):
    text = SECRET.sub("[secret redacted]", str(value))
    return BEARER.sub(r"\1[secret redacted]", text)


def redacted_reply(value):
    text = redact(value)
    text = URL.sub("[url redacted]", text)
    return text[:REPLY_DIAGNOSTIC_LIMIT]


def moment(value):
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("Timezone-aware timestamp required")
    return parsed.astimezone(timezone.utc)


def load_memory(path):
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return []
    entries = data.get("entries") if isinstance(data, dict) else None
    return list(entries)[-8:] if isinstance(entries, list) else []


def save_memory(path, entries):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = {"schema_version": 1, "entries": entries[-8:]}
    path.write_text(json.dumps(body, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def parse_decision(text):
    match = SLUG.search(text or "")
    if not match:
        return "model_reply_unusable", "Model reply did not include a cycle_result label."
    note = URL.sub("", (text or "")[match.end():])
    note = note.lstrip(" |").replace("\n", " ").strip()
    return match.group(1), redact(note)[:240]


def snapshot_pair(status_fn, metrics_fn):
    status = status_fn()
    metrics = metrics_fn()
    if not isinstance(status, dict) or "at" not in status:
        raise ValueError("Status snapshot missing at")
    if not isinstance(metrics, dict) or "at" not in metrics:
        raise ValueError("Metrics snapshot missing at")
    return status, metrics


def output_text(item):
    if not isinstance(item, dict):
        return ""
    if item.get("type") == "output_text":
        return str(item.get("text") or "")
    if item.get("type") != "message":
        return ""
    parts = []
    for part in item.get("content") or []:
        if isinstance(part, dict) and part.get("type") in {"output_text", "text"}:
            parts.append(str(part.get("text") or ""))
    return "\n".join(parts)


def response_diagnostic(body, text):
    output = body.get("output") if isinstance(body, dict) else None
    item_types = []
    content_types = []
    refusal_present = False
    for item in output if isinstance(output, list) else []:
        if not isinstance(item, dict):
            item_types.append(type(item).__name__)
            continue
        item_types.append(str(item.get("type") or "unknown")[:40])
        if item.get("type") == "message":
            for part in item.get("content") or []:
                if isinstance(part, dict):
                    kind = str(part.get("type") or "unknown")[:40]
                    content_types.append(kind)
                    refusal_present = refusal_present or kind == "refusal"
    return {
        "output_item_types": item_types[:12],
        "message_content_types": content_types[:12],
        "refusal_present": refusal_present,
        "extracted_text_chars": len(text),
    }


def ask_model(poster, model, status, metrics, memory):
    brief = (
        "Số liệu dưới đây là sổ thật, đã đọc xong. "
        "Hai bot là Cashbot và AI Pass Store. Bán Store đang tắt. "
        "Không đăng bài, không claim, không đưa link, không đổi giá, không tiêu tiền. "
        "Trả một dòng: cycle_result=<nhan> | <một câu>. "
        "status: " + json.dumps(status, ensure_ascii=False) + " "
        "metrics: " + json.dumps(metrics, ensure_ascii=False) + " "
        "Ba lượt nhớ gần nhất: " + json.dumps(memory[-3:], ensure_ascii=False)
    )
    body = poster({
        "model": model,
        "input": [{"role": "user", "content": brief}],
        "max_output_tokens": 300,
    })
    output = body.get("output") if isinstance(body, dict) else None
    if not isinstance(output, list):
        raise RouteError("xingchi_unexpected_shape")
    text = "\n".join(filter(None, (output_text(item) for item in output)))
    return text, 1, response_diagnostic(body, text)


def report_path(folder, finished):
    stamp = finished.strftime("%Y%m%dT%H%M%SZ")
    path = Path(folder) / f"continuous-cycle-{stamp}.json"
    if path.exists():
        path = Path(folder) / f"continuous-cycle-{stamp}-agent.json"
    return path


def write_report(path, started, finished, trigger, slug, note, status, metrics, rounds, diagnostic=None):
    report = {
        "plan": "PLAN-194",
        "trigger": trigger,
        "started_at": started.isoformat(),
        "finished_at": finished.isoformat(),
        "cycle_result": slug,
        "status_snapshot": status,
        "metrics_snapshot": metrics,
        "claims": 0,
        "public_actions": 0,
        "action_slots": [],
        "http_calls": rounds,
        "note": note,
        "controls": {
            "public_actions": 0,
            "customer_messages": 0,
            "vendor_http_calls": 0,
            "money_ledger_mutations": 0,
        },
    }
    if diagnostic is not None:
        report["model_reply_diagnostic"] = diagnostic
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return report


def run_tick(poster, status_fn, metrics_fn, checkpoint_fn, report_dir, state_path, memory_path,
             *, model="gpt-6.1-sol", trigger="manual", clock=None):
    clock = clock or (lambda: datetime.now(timezone.utc))
    started = clock()
    diagnostic = None
    try:
        status, metrics = snapshot_pair(status_fn, metrics_fn)
        memory = load_memory(memory_path)
        text, rounds, diagnostic = ask_model(poster, model, status, metrics, memory)
        slug, note = parse_decision(text)
        if slug == "model_reply_unusable":
            diagnostic["reply_text_redacted"] = redacted_reply(text)
    except RouteError as exc:
        if "status" not in locals():
            return {"status": "blocked", "error": redact(exc), "submit_permitted": False}
        slug, note, rounds = "xingchi_unavailable", redact(exc)[:180], 0
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return {"status": "blocked", "error": redact(exc), "submit_permitted": False}
    finished = max(started, moment(status["at"]), moment(metrics["at"]), clock())
    path = report_path(report_dir, finished)
    write_report(path, started, finished, trigger, slug, note, status, metrics, rounds, diagnostic)
    try:
        saved = checkpoint_fn(path, state_path, at=finished)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return {"status": "blocked", "error": redact(exc), "report": path.name, "submit_permitted": False}
    cashbot = metrics.get("cashbot") if isinstance(metrics.get("cashbot"), dict) else {}
    entries = load_memory(memory_path)
    entries.append({
        "at": finished.isoformat(),
        "cycle_result": slug,
        "public_action_allowed": bool(status.get("public_action_allowed")),
        "campaign_actions_24h": status.get("campaign_actions_24h"),
        "source_customers": cashbot.get("source_customers"),
        "created_links": cashbot.get("created_links"),
        "orders": cashbot.get("recorded_non_rejected_orders"),
        "note": note,
    })
    try:
        save_memory(memory_path, entries)
    except OSError:
        pass
    return {
        "status": saved.get("status", "checkpointed"),
        "cycle_result": slug,
        "report": path.name,
        "claims": 0,
        "public_actions": 0,
        "submit_permitted": False,
    }


def load_route(path=CONFIG):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    base = str(data.get("base_url") or "").rstrip("/")
    key = str(data.get("api_key") or "")
    model = str(data.get("default_model") or "gpt-6.1-sol")
    if not base or not key or key.endswith("••••••••"):
        raise RouteError("xingchi_route_unavailable")
    return base, key, model


def post_responses(base_url, api_key, payload, timeout=(5, 45)):
    import requests
    from toolsauto.core.ai.pipeline import _router_headers

    headers = _router_headers(api_key, base_url)
    try:
        response = requests.post(
            base_url + "/responses",
            headers=headers,
            json=payload,
            timeout=timeout,
            allow_redirects=False,
        )
    except requests.RequestException as exc:
        error_name = exc.__class__.__name__
        safe_name = error_name if error_name in REQUEST_ERRORS else "RequestException"
        raise RouteError(safe_name, category="transport") from None
    if response.status_code >= 400:
        request_id = response.headers.get("x-request-id") or response.headers.get("request-id")
        raise RouteError(
            f"xingchi_http_{response.status_code}", category="http",
            http_status=response.status_code, request_id=request_id,
        )
    try:
        body = json.loads(response.content.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        request_id = response.headers.get("x-request-id") or response.headers.get("request-id")
        raise RouteError(
            "xingchi_unexpected_shape", category="response",
            http_status=response.status_code, request_id=request_id,
        ) from None
    return body


def load_continuous():
    spec = importlib.util.spec_from_file_location("first30k_continuous", FOLDER / "continuous.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Call Xingchi once and checkpoint")
    args = parser.parse_args(argv)
    ledger = load_continuous()
    if not args.once:
        status, metrics = snapshot_pair(ledger.status, ledger.metrics)
        print(json.dumps({
            "status": "dry_run",
            "public_action_allowed": status.get("public_action_allowed"),
            "campaign_actions_24h": status.get("campaign_actions_24h"),
            "campaign_cap_24h": status.get("campaign_cap_24h"),
            "cashbot": metrics.get("cashbot"),
            "store_paid_promotion": (metrics.get("store") or {}).get("paid_promotion"),
            "submit_permitted": False,
        }, ensure_ascii=False, indent=2))
        return 0
    base, key, model = load_route()

    def poster(payload):
        return post_responses(base, key, payload)

    result = run_tick(
        poster, ledger.status, ledger.metrics, ledger.checkpoint,
        FOLDER, STATE, MEMORY, model=model, trigger="manual",
    )
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result.get("status") in {"checkpointed", "already_checkpointed"} else 1


if __name__ == "__main__":
    sys.exit(main())
