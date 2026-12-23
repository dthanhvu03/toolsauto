import { getJson, redirectToLoginIfUnauthorized } from "@/shared/api/http";
import type { LogsResponse } from "../types/logs.types";

export function fetchLogs(params: { q?: string; level?: string; page?: number }) {
  const sp = new URLSearchParams();
  if (params.q) sp.set("q", params.q);
  if (params.level) sp.set("level", params.level);
  if (params.page) sp.set("page", String(params.page));
  return getJson<LogsResponse>(`/api/admin/logs?${sp}`);
}

export const LOG_PROCESSES = {
  Threads_Growth: "Threads kéo khách",
  Studio_Heavy: "Video · xử lý nặng",
  Studio_Light: "Video · tải và đăng",
  VieNeu_TTS: "Video · giọng đọc",
  Maintenance: "Bảo trì",
  DB_Backup: "Sao lưu dữ liệu",
  "9Router_Gateway": "Cổng AI",
  Web_Dashboard: "Web quản trị",
  "shopee-mcp": "Kết nối Shopee",
} as const;

export type LogProcess = keyof typeof LOG_PROCESSES;
export type ProcessLogLevel = "INFO" | "WARNING" | "ERROR" | "DEBUG" | "UNKNOWN";
export type ProcessLogEntry = {
  id: string;
  process: LogProcess;
  kind: "out" | "error";
  level: ProcessLogLevel;
  message: string;
  raw: string;
  timeLabel?: string;
  timeSort?: number;
  order: number;
  technical: boolean;
};
export type ProcessLogSource = {
  process: LogProcess;
  kind: "out" | "error";
  status: "ok" | "empty" | "missing" | "error";
  detail?: string;
};
export type ProcessLogs = { entries: ProcessLogEntry[]; sources: ProcessLogSource[] };

/** The source may have no timestamp. Never replace it with the fetch time. */
export function parseProcessLog(process: LogProcess, kind: "out" | "error", text: string): ProcessLogEntry[] {
  const entries: ProcessLogEntry[] = [];
  for (const [order, original] of text.split(/\r?\n/).entries()) {
    const raw = original.replace(/\u001b\[[0-?]*[ -/]*[@-~]/g, "");
    if (!raw.trim()) continue;
    const stamp = raw.match(/^(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?)/);
    const clock = raw.match(/^\[(\d{2}:\d{2}:\d{2})\]/);
    const timeLabel = stamp?.[1] || clock?.[1];
    const rest = raw.slice(stamp?.[0].length || clock?.[0].length || 0).trimStart();
    const severity = rest.match(/^(?:\[(INFO|WARN|WARNING|ERROR|CRITICAL|FATAL|DEBUG)\]|(INFO|WARN|WARNING|ERROR|CRITICAL|FATAL|DEBUG):)/);
    const severityName = severity?.[1] || severity?.[2];
    const errorHeading = /^(?:[\w.]*(?:Error|Exception|Timeout)):/.test(rest);
    const previous = entries[entries.length - 1];
    if (!timeLabel && !severity && !errorHeading && previous && (kind === "error" || /^\s/.test(raw))) {
      previous.raw += `\n${raw}`;
      previous.message += `\n${raw.trimEnd()}`;
      continue;
    }
    const level: ProcessLogLevel = severityName
      ? ["WARN", "WARNING"].includes(severityName) ? "WARNING"
        : ["ERROR", "CRITICAL", "FATAL"].includes(severityName) ? "ERROR"
          : severityName as ProcessLogLevel
      : errorHeading ? "ERROR" : "UNKNOWN";
    let message = severity ? rest.slice((severity.index || 0) + severity[0].length).trimStart() : rest;
    const module = message.match(/^([A-Za-z_][\w.]*):\s*/);
    if (module && (module[1].includes(".") || module[1] === "threads_growth")) message = message.slice(module[0].length);
    const technical = level === "DEBUG" || (level !== "WARNING" && level !== "ERROR" && (
      (kind === "error" && level === "UNKNOWN") ||
      /launch_persistent|Opening persistent context|cached authenticated handle|Authenticated indicator found|growth\.search|AI read thread|growth: vòng xong/.test(message)
    ));
    const dated = stamp && /(?:Z|[+-]\d{2}:?\d{2})$/.test(stamp[1]) ? Date.parse(stamp[1].replace(",", ".")) : NaN;
    entries.push({
      id: `${process}:${kind}:${order}:${raw}`, process, kind, level, message, raw,
      timeLabel, timeSort: Number.isFinite(dated) ? dated : undefined, order, technical,
    });
  }
  return entries;
}

async function readProcessLog(process: LogProcess, kind: "out" | "error", signal?: AbortSignal) {
  const query = new URLSearchParams({ proc: process, kind, lines: "200", category: "all" });
  const response = await fetch(`/app/logs/tail?${query}`, {
    credentials: "same-origin", headers: { Accept: "text/plain" }, signal,
  });
  if (response.status === 401 || (response.redirected && response.url.includes("/login"))) {
    redirectToLoginIfUnauthorized(401);
    throw new Error("Phiên đăng nhập đã hết hạn.");
  }
  if (!response.ok) throw new Error(`Không đọc được nhật ký (${response.status}).`);
  if (response.headers.get("content-type")?.includes("text/html")) throw new Error("Máy chủ chưa trả về dữ liệu nhật ký.");
  const text = await response.text();
  let status: ProcessLogSource["status"] = "ok";
  if (!text.trim() || text.startsWith("Không có dòng log nào.")) status = "empty";
  else if (/^\[missing\]|^Không tìm thấy file PM2 log/.test(text)) status = "missing";
  else if (/^\[error reading log\]/.test(text)) status = "error";
  const source: ProcessLogSource = { process, kind, status };
  if (status === "error") source.detail = "Không đọc được tệp nhật ký của nguồn này.";
  return { source, entries: status === "ok" ? parseProcessLog(process, kind, text) : [] };
}

export async function fetchProcessLogs(processes: readonly LogProcess[], signal?: AbortSignal): Promise<ProcessLogs> {
  const requests = processes.flatMap((process) => (["out", "error"] as const).map((kind) => ({ process, kind })));
  const results = await Promise.allSettled(requests.map(({ process, kind }) => readProcessLog(process, kind, signal)));
  if (signal?.aborted) throw new DOMException("Đã hủy tải nhật ký", "AbortError");
  const entries: ProcessLogEntry[] = [];
  const sources: ProcessLogSource[] = [];
  results.forEach((result, index) => {
    if (result.status === "fulfilled") {
      sources.push(result.value.source);
      entries.push(...result.value.entries);
    } else {
      sources.push({ ...requests[index], status: "error", detail: result.reason instanceof Error ? result.reason.message : "Không tải được nguồn nhật ký." });
    }
  });
  if (sources.length && sources.every((source) => source.status === "error")) throw new Error("Chưa tải được nhật ký. Anh thử làm mới lại nhé.");
  entries.sort((a, b) => {
    if (a.timeSort != null || b.timeSort != null) return (b.timeSort ?? 0) - (a.timeSort ?? 0);
    return processes.indexOf(a.process) - processes.indexOf(b.process) || a.kind.localeCompare(b.kind) || b.order - a.order;
  });
  return { entries, sources };
}
