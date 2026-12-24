import { useId, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronRight, Send } from "lucide-react";
import { get, send } from "@/lib/api";
import { whenIso } from "@/lib/time";
import { useFilters } from "@/lib/useFilters";
import { Page } from "@/shell/Page";
import { Badge, type Tone } from "@/ui/Badge";
import { Button } from "@/ui/Button";
import { Card } from "@/ui/Card";
import { Drawer } from "@/ui/Drawer";
import { Pick } from "@/ui/Pick";
import { Segments } from "@/ui/Segments";
import { Empty, Failed, Loading } from "@/ui/States";
import { say } from "@/ui/toast";

const API = "/bots/api/support";
type Ticket = { id: number; user_id: number; username: string | null; category: string; status: string; status_label: string; message: string; resolution: string | null; created_at: string; updated_at: string };
type List = { groups: { key: string; label: string; count: number }[]; tickets: Ticket[] };
type Detail = Ticket & {
  facts: string[]; history: { at: string; actor: string; action: string; change: string; note: string | null }[];
  targets: { status: string; label: string; needs_reason: boolean }[]; can_reply: boolean;
};

/** «🆕 Mới» → «Mới»: bỏ biểu tượng đầu dòng của Telegram. */
const bare = (text: string) => text.replace(/^[^\p{L}\p{N}]+/u, "").trim();
const TONE: Record<string, Tone> = { OPEN: "warn", IN_REVIEW: "water", WAITING_CUSTOMER: "navy", WAITING_SHOPEE: "navy", RESOLVED: "leaf", REJECTED: "danger", CLOSED: "quiet" };
/** Nhãn máy chủ viết cho khách («Chờ bạn bổ sung»); ở đây viết cho người xử lý. */
const STATUS: Record<string, string> = { WAITING_CUSTOMER: "Chờ khách bổ sung", WAITING_SHOPEE: "Chờ sàn trả lời" };
const statusText = (t: { status: string; status_label: string }) => STATUS[t.status] ?? bare(t.status_label);
const GROUP: Record<string, string> = { new: "Mới, chưa ai xem", review: "Đang xử lý", customer: "Chờ khách bổ sung", shopee: "Chờ sàn trả lời", done: "Đã kết luận" };
/** Trạng thái mà khách nhận được tin báo khi đổi (`engage.support_status`). */
const TELLS = ["RESOLVED", "REJECTED", "WAITING_CUSTOMER", "WAITING_SHOPEE"];
const who = (t: Ticket) => (t.username ? `@${t.username}` : `khách ${t.user_id}`);

function Area({ label, value, onChange, placeholder }: { label: string; value: string; onChange: (v: string) => void; placeholder?: string }) {
  const id = useId();
  return (
    <div>
      <label htmlFor={id} className="mb-1.5 flex justify-between text-[13.5px] font-bold text-navy-2">{label}<span className="tnum font-normal text-muted">{value.length}/1000</span></label>
      <textarea id={id} rows={3} maxLength={1000} value={value} placeholder={placeholder} onChange={(e) => onChange(e.target.value)} className="w-full rounded-xl border border-line bg-paper px-3.5 py-2.5 text-[16px] placeholder:text-[#7c978d] hover:border-leaf" />
    </div>
  );
}

function TicketDrawer({ id, onClose }: { id: number | null; onClose: () => void }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["support", "one", id], queryFn: () => get<Detail>(`${API}/${id}`), enabled: id != null });
  const [reply, setReply] = useState("");
  const [target, setTarget] = useState("");
  const [note, setNote] = useState("");
  const done = (d: Detail) => { qc.setQueryData(["support", "one", id], d); qc.invalidateQueries({ queryKey: ["support", "list"] }); };
  const sendReply = useMutation({
    mutationFn: () => send<Detail>(`${API}/${id}/reply`, "POST", { text: reply.trim() }),
    onSuccess: (d) => { say.ok("Đã gửi câu trả lời cho khách."); setReply(""); done(d); },
    onError: say.fail,
  });
  const move = useMutation({
    mutationFn: () => send<Detail>(`${API}/${id}/status`, "POST", { status: target, note: note.trim() }),
    onSuccess: (d) => { say.ok(`Đã chuyển sang «${statusText(d)}».`); setTarget(""); setNote(""); done(d); },
    onError: say.fail,
  });
  const t = q.data;
  const chosen = t?.targets.find((x) => x.status === target);
  const needNote = !!chosen?.needs_reason && note.trim().length === 0;

  return (
    <Drawer open={id != null} onClose={onClose} title={t ? `Yêu cầu #${t.id} · ${bare(t.category)}` : "Yêu cầu hỗ trợ"}>
      {q.isPending ? <Loading rows={6} /> : q.isError || !t ? <Failed error={q.error} retry={() => q.refetch()} /> : (
        <div className="grid gap-5">
          <div>
            <p className="flex flex-wrap items-center gap-2 text-[14px] text-muted"><Badge tone={TONE[t.status] ?? "quiet"}>{statusText(t)}</Badge> {who(t)} · gửi {whenIso(t.created_at)}</p>
            <p className="mt-2 whitespace-pre-line rounded-xl bg-paper px-4 py-3 text-[15px] wrap-anywhere">{t.message}</p>
            {t.resolution ? <p className="mt-2 text-[14.5px]"><b>Kết luận:</b> {t.resolution}</p> : null}
          </div>

          <section>
            <h3 className="mb-2 text-[15px] font-extrabold">Dữ liệu của khách này trong bot</h3>
            <ul className="space-y-1.5 rounded-xl border border-line bg-card p-4 text-[14px] wrap-anywhere">
              {t.facts.length ? t.facts.map((f, i) => <li key={i} className="whitespace-pre-line">{f}</li>) : <li className="text-muted">Chưa có dữ liệu nào.</li>}
            </ul>
          </section>

          {t.can_reply ? (
            <section className="grid gap-3">
              <h3 className="text-[15px] font-extrabold">Trả lời khách</h3>
              <Area label="Nội dung (bot gửi nguyên văn cho khách)" value={reply} onChange={setReply} />
              <Button className="justify-self-start" busy={sendReply.isPending} disabled={!reply.trim()} onClick={() => sendReply.mutate()}><Send size={17} aria-hidden /> Gửi cho khách</Button>
            </section>
          ) : null}

          {t.targets.length ? (
            <section className="grid gap-3">
              <h3 className="text-[15px] font-extrabold">Chuyển trạng thái</h3>
              <Pick label="Chuyển sang" value={target} onChange={setTarget} options={t.targets.map((x) => ({ value: x.status, label: STATUS[x.status] ?? bare(x.label), hint: TELLS.includes(x.status) ? "Bot báo cho khách" : "Khách không nhận tin" }))} />
              {chosen ? <Area label={chosen.needs_reason ? "Lý do (bắt buộc)" : "Ghi chú (không bắt buộc)"} value={note} onChange={setNote} placeholder={TELLS.includes(chosen.status) ? "Khách sẽ đọc được dòng này" : undefined} /> : null}
              <Button className="justify-self-start" tone="navy" busy={move.isPending} disabled={!target || needNote} onClick={() => move.mutate()}>Chuyển trạng thái</Button>
            </section>
          ) : <p className="text-[14px] text-muted">Yêu cầu đã đóng, không đổi được nữa.</p>}

          <section>
            <h3 className="mb-2 text-[15px] font-extrabold">Diễn biến</h3>
            <ol className="space-y-2.5 border-l-2 border-line pl-4 text-[14px]">
              {t.history.map((h, i) => (
                <li key={i}>
                  <p><b>{h.actor}</b> {h.action}{h.change ? `: ${h.change.split(" → ").map(bare).join(" → ")}` : ""} <span className="tnum text-muted">· {whenIso(h.at)}</span></p>
                  {h.note ? <p className="whitespace-pre-line text-muted wrap-anywhere">{h.note}</p> : null}
                </li>
              ))}
            </ol>
          </section>
        </div>
      )}
    </Drawer>
  );
}

export function Support() {
  const f = useFilters();
  const group = GROUP[f.get("nhom")] ? f.get("nhom") : "new";
  const q = useQuery({ queryKey: ["support", "list", group], queryFn: () => get<List>(`${API}?group=${group}`) });
  const [openId, setOpenId] = useState<number | null>(null);
  const d = q.data;

  return (
    <Page title="Hỗ trợ khách" about="Yêu cầu hỗ trợ khách gửi qua Cashbot: không thấy đơn, số hoàn không đúng, đơn chờ lâu. Trả lời và đổi trạng thái làm thẳng ở đây, bot nhắn lại cho khách.">
      <Segments label="Lọc theo tình trạng" value={group} onChange={(v) => f.set({ nhom: !v || v === "new" ? null : v })} items={Object.entries(GROUP).map(([value, label]) => ({ value, label, count: d?.groups.find((g) => g.key === value)?.count }))} />
      <Card>
        {q.isPending ? <Loading rows={5} /> : q.isError || !d ? <Failed error={q.error} retry={() => q.refetch()} /> : d.tickets.length === 0 ? (
          <Empty title={group === "new" ? "Không có yêu cầu mới nào" : "Không có yêu cầu nào ở nhóm này"}>{d.groups.every((g) => g.count === 0) ? "Chưa khách nào gửi yêu cầu hỗ trợ qua Cashbot." : "Xem các nhóm khác ở dải phía trên."}</Empty>
        ) : (
          <ul>
            {d.tickets.map((t) => (
              <li key={t.id} className="border-t border-line first:border-t-0">
                <button type="button" onClick={() => setOpenId(t.id)} className="flex w-full items-center gap-4 px-5 py-3.5 text-left hover:bg-paper">
                  <span className="min-w-0 flex-1">
                    <span className="flex flex-wrap items-center gap-2">
                      <b className="text-[15.5px]">#{t.id} · {bare(t.category)}</b>
                      <Badge tone={TONE[t.status] ?? "quiet"}>{statusText(t)}</Badge>
                    </span>
                    <span className="mt-1 line-clamp-2 block text-[14.5px] wrap-anywhere">{t.message}</span>
                    <span className="tnum mt-1 block text-[13.5px] text-muted">{who(t)} · gửi {whenIso(t.created_at)}{t.updated_at !== t.created_at ? ` · cập nhật ${whenIso(t.updated_at)}` : ""}</span>
                  </span>
                  <ChevronRight size={18} className="shrink-0 text-muted" aria-hidden />
                </button>
              </li>
            ))}
          </ul>
        )}
        {d && d.tickets.length >= 30 ? <p className="border-t border-line bg-paper px-5 py-3 text-[14px] text-muted">Mỗi nhóm hiện 30 yêu cầu gần nhất.</p> : null}
      </Card>
      <TicketDrawer key={openId ?? "none"} id={openId} onClose={() => setOpenId(null)} />
    </Page>
  );
}
