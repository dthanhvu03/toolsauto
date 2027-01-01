import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { get, send, sendForm, type Ok } from "@/lib/api";
import type { Tone } from "@/ui/Badge";
import { say } from "@/ui/toast";

export type ProjectStatus = "DRAFT" | "RENDERING" | "RENDERED" | "REVIEW" | "APPROVED" | "SCHEDULED" | "POSTED" | "FAILED" | "REJECTED";

export type ProjectRow = {
  id: number; status: ProjectStatus; channel: string | null; channel_id: number | null; caption: string | null; hashtags: string[];
  duration: number | null; error: string | null; rendered_at: number | null; has_video: boolean; parent_project_id: number | null; tags: string[];
};
export type Projects = { projects: ProjectRow[]; counts: Partial<Record<ProjectStatus, number>>; tasks_pending: number };

export type Clip = { asset: number; start: number; end: number | null; audio: { asset: number; volume: number }[]; hflip: boolean; motion?: string };
export type SubLine = { start: number; end: number; text: string };
/** Đúng hình `features/studio/spec.py`: máy chủ từ chối trường lạ, nên chỉ sửa trên bản nhận về. */
export type Spec = {
  v: 1;
  canvas: { w: number; h: number; fps: number; fit: string; lut: string | null };
  clips: Clip[];
  subtitles: { enabled: boolean; source: "transcript" | "dub" | "lines"; lines: SubLine[]; edits: Record<string, string>; font_size: number; margin_v: number; max_chars: number };
  texts: { text: string; start: number; end: number | null; pos: "top" | "center" | "bottom"; size: number }[];
  audio: { original: number; tracks: { asset: number; volume: number; start: number; loop: boolean }[] };
  logo: { asset: number; pos: string; width: number } | null;
  credit: string | null;
};
export type Asset = { id: number; kind: "video" | "audio" | "image"; origin: string; title: string | null; credit: string | null; duration: number | null; width: number | null; height: number | null; has_audio: boolean | null };

export type ProjectDetail = {
  project: {
    id: number; status: ProjectStatus; caption: string | null; hashtags: string[]; duration: number | null; error: string | null;
    rendered_at: number | null; viral_material_id: number | null; editable: boolean; tags: string[];
  };
  spec: Spec; asset: Asset | null; assets: Asset[]; channel: { id: number; name: string } | null; template: { id: number; name: string; kind: string } | null;
  subtitle_lines: SubLine[]; luts: string[]; variants_allowed: boolean;
  group: { root_id: number; members: { id: number; status: ProjectStatus; look: [boolean, string | null]; is_root: boolean }[] };
  dub?: { speech_lang: string | null; has_speech: boolean; dubbed: boolean; reason: string | null; can_redub: boolean };
};

export type Channel = {
  id: number; buffer_channel_id: string; name: string; template_id: number | null; auto_approve: boolean; show_credit: boolean; take_reup: boolean; active: boolean;
  logo_asset_id: number | null; intro_asset_id: number | null; outro_asset_id: number | null; dub_voice: string | null;
};
export type Template = { id: number; name: string; kind: string; params: Record<string, unknown> };
export type Setup = { channels: Channel[]; buffer_channels: { id: string; name: string }[]; templates: Template[]; template_kinds: { kind: string; defaults: Record<string, unknown> }[]; luts: string[] };
export type Voice = { name: string; gender: "female" | "male" | ""; region: string; description: string };
export type Techniques = { subtitles: boolean; dub: boolean; vieneu_voice: string; hook: string; music_asset_id: number | null; mirror: boolean; lut: string };
export const DEFAULT_TECHNIQUES: Techniques = { subtitles: true, dub: true, vieneu_voice: "", hook: "", music_asset_id: null, mirror: false, lut: "" };

export type JobStep = {
  stage: string; label: string; status: "pending" | "queued" | "running" | "retry" | "done" | "skipped" | "failed" | "waiting" | "cancelled" | "warn";
  note: string | null; started_at: number | null; finished_at: number | null;
};
export type Job = {
  id: number; source: string; title: string; url: string | null; project_id: number | null; project_status: ProjectStatus | null;
  state: "running" | "queued" | "retry" | "failed" | "review" | "done" | "stopped"; summary: string; current: string; steps: JobStep[]; can_resume: boolean;
};
export type Jobs = { jobs: Job[]; active: number; now: number };

const BASE = "/studio/api";
export const studioUrl = {
  video: (id: number, v?: number | null) => `${BASE}/projects/${id}/video?v=${v ?? 0}`,
  download: (id: number) => `${BASE}/projects/${id}/video?download=1`,
  poster: (id: number, v?: number | null) => `${BASE}/projects/${id}/poster.jpg?v=${v ?? 0}`,
  asset: (id: number) => `${BASE}/assets/${id}/file`,
  strip: (id: number) => `${BASE}/assets/${id}/strip.jpg`,
  voicePreview: `${BASE}/voices/preview`,
};
export const studioGet = <T,>(path: string) => get<T>(`${BASE}${path}`);
export const studioSend = <T = Ok,>(path: string, method: "POST" | "PUT" | "PATCH", body: unknown = {}) => send<T>(`${BASE}${path}`, method, body);
export const studioForm = <T = Ok,>(path: string, form: FormData) => sendForm<T>(`${BASE}${path}`, form);

export const PROJECT: Record<ProjectStatus, { text: string; tone: Tone }> = {
  DRAFT: { text: "Đang dựng", tone: "water" },
  RENDERING: { text: "Đang xuất video", tone: "water" },
  RENDERED: { text: "Đã xuất video", tone: "water" },
  REVIEW: { text: "Chờ duyệt", tone: "warn" },
  APPROVED: { text: "Đã duyệt", tone: "leaf" },
  SCHEDULED: { text: "Đã hẹn giờ", tone: "leaf" },
  POSTED: { text: "Đã đăng", tone: "navy" },
  FAILED: { text: "Lỗi", tone: "danger" },
  REJECTED: { text: "Đã bỏ", tone: "quiet" },
};
export const MAKING: ProjectStatus[] = ["DRAFT", "RENDERING", "RENDERED"];

export function mmss(sec?: number | null): string {
  const s = Math.max(0, Math.round(sec ?? 0));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
export const round2 = (x: number) => Math.round(x * 100) / 100;

/** Bỏ khoảng [from, to] (giây của video gốc) khỏi mọi đoạn; đoạn bị cắt giữa thành hai. */
export function cutRange(clips: Clip[], asset: number, duration: number, from: number, to: number): Clip[] {
  const a = Math.max(0, Math.min(from, to));
  const b = Math.max(from, to);
  return clips.flatMap((c) => {
    const end = c.end ?? duration;
    if (c.asset !== asset || b <= c.start || a >= end) return [c];
    const out: Clip[] = [];
    if (a - c.start >= 0.2) out.push({ ...c, end: round2(a) });
    if (end - b >= 0.2) out.push({ ...c, start: round2(b), end: c.end === null && b < duration ? null : round2(end) });
    return out;
  });
}

export const useProjects = () => useQuery({ queryKey: ["dung", "du-an"], queryFn: () => studioGet<Projects>("/projects?limit=200"), refetchInterval: (q) => ((q.state.data?.tasks_pending ?? 0) > 0 ? 8_000 : 60_000) });
export const useSetup = () => useQuery({ queryKey: ["dung", "thiet-lap"], queryFn: () => studioGet<Setup>("/setup"), staleTime: 60_000 });
export const useAssets = (kind = "") => useQuery({ queryKey: ["dung", "nguyen-lieu", kind], queryFn: () => studioGet<{ assets: Asset[] }>(`/assets${kind ? `?kind=${kind}` : ""}`) });
export const useVoices = () => useQuery({ queryKey: ["dung", "giong"], queryFn: () => studioGet<{ online: boolean; voices: Voice[] }>("/voices"), staleTime: 300_000 });

/** Tiến trình từng video. Có `ids` thì chỉ theo dõi các việc đó và thôi hỏi khi xong; không thì mọi việc gần đây. */
export function useJobs(ids?: number[]) {
  return useQuery({
    queryKey: ["dung", "tien-trinh", ids ?? "tat-ca"],
    queryFn: () => studioGet<Jobs>(`/jobs${ids?.length ? `?ids=${ids.join(",")}` : ""}`),
    enabled: !ids || ids.length > 0,
    refetchInterval: (q) => ((q.state.data?.active ?? 0) > 0 ? 3_000 : ids ? false : 30_000),
  });
}

/** Một việc ghi: báo kết quả và làm mới mọi danh sách của phần Dựng video. */
export function useDo<A = void, R = unknown>(fn: (arg: A) => Promise<R>, done: string | ((r: R) => string)) {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: fn,
    onSuccess: (r) => { say.ok(typeof done === "function" ? done(r) : done); void qc.invalidateQueries({ queryKey: ["dung"] }); },
    onError: say.fail,
  });
}

/** Các lựa chọn giọng đọc, kèm vùng miền. */
export const voiceOptions = (voices: Voice[]) => voices.map((v) => ({ value: v.name, label: `${v.name}${v.region ? ` · ${v.region}` : ""}`, hint: v.gender === "female" ? "Giọng nữ" : v.gender === "male" ? "Giọng nam" : undefined }));
export const lutName = (file: string) => file.replace(/\.cube$/, "");
