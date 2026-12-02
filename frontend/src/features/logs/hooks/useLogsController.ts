import { useMemo, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { fetchLogs, fetchProcessLogs, LOG_PROCESSES, type LogProcess } from "../api/logsApi";

export const LOG_GROUPS = [
  { key: "threads", label: "Threads kéo khách", description: "Tìm bài, trả lời và hộp tin của bot Threads.", processes: ["Threads_Growth"] },
  { key: "video", label: "Video", description: "Tải video, xử lý nội dung và tạo giọng đọc.", processes: ["Studio_Heavy", "Studio_Light", "VieNeu_TTS"] },
  { key: "maintenance", label: "Bảo trì", description: "Bảo trì hệ thống và sao lưu dữ liệu.", processes: ["Maintenance", "DB_Backup"] },
  { key: "ai", label: "Cổng AI", description: "Hoạt động của cổng kết nối AI.", processes: ["9Router_Gateway"] },
  { key: "all", label: "Tất cả", description: "Mỗi dòng luôn ghi rõ bộ phận phát sinh.", processes: Object.keys(LOG_PROCESSES) as LogProcess[] },
] as const satisfies readonly { key: string; label: string; description: string; processes: readonly LogProcess[] }[];

function savedChoice(key: string, fallback: string, choices: readonly string[]) {
  try {
    const value = window.localStorage.getItem(key);
    return value && choices.includes(value) ? value : fallback;
  } catch {
    return fallback;
  }
}

function saveChoice(key: string, value: string) {
  try { window.localStorage.setItem(key, value); } catch { /* Selection still works when storage is blocked. */ }
}

export function useLogsView() {
  const [view, setView] = useState(() => savedChoice("logs.view", "activity", ["activity", "events"]));
  return {
    view,
    changeView: (value: "activity" | "events") => {
      setView(value);
      saveChoice("logs.view", value);
    },
  };
}

export function useActivityLogsController() {
  const [groupKey, setGroupKey] = useState(() => savedChoice("logs.department", "threads", LOG_GROUPS.map((group) => group.key)));
  const [automatic, setAutomatic] = useState(() => savedChoice("logs.automatic", "yes", ["yes", "no"]) === "yes");
  const [mode, setMode] = useState<"activity" | "attention" | "all">("activity");
  const [qDraft, setQDraft] = useState("");
  const [q, setQ] = useState("");
  const group = LOG_GROUPS.find((item) => item.key === groupKey) || LOG_GROUPS[0];
  const query = useQuery({
    queryKey: ["admin-process-logs", group.key],
    queryFn: ({ signal }) => fetchProcessLogs(group.processes, signal),
    refetchInterval: automatic ? 10000 : false,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: automatic,
    retry: false,
    staleTime: 4000,
  });
  const entries = useMemo(() => query.data?.entries ?? [], [query.data]);
  const visible = useMemo(() => entries.filter((entry) => {
    if (mode === "activity" && entry.technical) return false;
    if (mode === "attention" && entry.level !== "ERROR" && entry.level !== "WARNING") return false;
    return !q || `${LOG_PROCESSES[entry.process]} ${entry.message}`.toLocaleLowerCase("vi-VN").includes(q.toLocaleLowerCase("vi-VN"));
  }), [entries, mode, q]);
  const sources = query.data?.sources ?? [];
  return {
    group, query, visible, entries, sources, automatic, mode, setMode, qDraft, setQDraft,
    warnings: entries.filter((entry) => entry.level === "WARNING").length,
    errors: entries.filter((entry) => entry.level === "ERROR").length,
    failedSources: sources.filter((source) => source.status === "error"),
    missingSources: sources.filter((source) => source.status === "missing"),
    readSources: sources.filter((source) => source.status === "ok" || source.status === "empty").length,
    changeGroup: (key: string) => {
      if (!LOG_GROUPS.some((item) => item.key === key)) return;
      setGroupKey(key);
      saveChoice("logs.department", key);
      setQ("");
      setQDraft("");
    },
    toggleAutomatic: () => {
      setAutomatic(!automatic);
      saveChoice("logs.automatic", automatic ? "no" : "yes");
    },
    applySearch: () => setQ(qDraft.trim()),
    clearSearch: () => { setQ(""); setQDraft(""); },
    clearFilters: () => { setQ(""); setQDraft(""); setMode("activity"); },
  };
}

export function useLogsController() {
  const [qDraft, setQDraft] = useState("");
  const [q, setQ] = useState("");
  const [level, setLevel] = useState("");
  const [page, setPage] = useState(1);

  const query = useQuery({
    queryKey: ["admin-logs", q, level, page],
    queryFn: () => fetchLogs({ q, level, page }),
    placeholderData: keepPreviousData,
  });

  const applySearch = () => {
    setPage(1);
    setQ(qDraft.trim());
  };
  const changeLevel = (value: string) => {
    setPage(1);
    setLevel(value);
  };

  return {
    qDraft,
    setQDraft,
    applySearch,
    level,
    changeLevel,
    page,
    setPage,
    query,
    events: query.data?.events ?? [],
    total: query.data?.total ?? 0,
    totalPages: query.data?.total_pages ?? 1,
  };
}
