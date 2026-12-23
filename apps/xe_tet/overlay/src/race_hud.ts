// Lớp chữ chế độ «Đua 3 Miền» (PLAN-204 §13.2). Dựng DOM riêng trong #hud (giữ 🔇 và «mất kết nối»), mọi chữ quan trọng
// nằm ngoài vùng TikTok che (khung 1080×1920): thanh trên y 0–150, khung comment x 0–720 × y 1240–1760, thanh dưới y ≥ 1780.
//
//   y 160–290  thanh đua 3 dải (👥 số người · xe ở vị trí % · tỉnh kế tiếp; 👑 xe dẫn) — không hiện km / hệ số tốc độ
//   y 300      dòng luật + vòng + đồng hồ xuất bến + thắng hôm nay
//   y 360      Anh Tư bình luận
//   y 576–1056 thẻ quyền năng / thông báo, lề trái, tối đa 2 cái
//   y 700–1200 giữa màn: đếm ngược, chúc mừng, đèo / nước rút / đại gia, danh sách tên về đích
//   x 740–1060 × y 1250–1720  bảng phải (không bị khung comment che): mốc quà ở bến, bình chọn nhạc

import "./race_hud.css";
import { avatarImg } from "./hud";
import type { RaceEvent, RaceState, RaceTeam, TeamKey } from "./types";

const TEAMS: TeamKey[] = ["bac", "trung", "nam"];
const TEAM_NAME: Record<TeamKey, string> = { bac: "MIỀN BẮC", trung: "MIỀN TRUNG", nam: "MIỀN NAM" };
const MAX_TOASTS = 2;
const TOAST_MS = 4200;
const NAMES_PER_PAGE = 6;
const PAGE_MS = 3000;
const NAMES_MIN_MS = 12_000;
const POWER_TEXT: Record<string, string> = {
  horn: "bóp còi tiếp xăng",
  boost: "bật tăng tốc",
  toll: "dựng trạm thu phí chặn xe dẫn",
  lane: "mở làn ưu tiên",
  bao: "bao xe cả đội",
  lion: "gọi đoàn lân chặn đường",
  grand: "làm ĐẠI GIA thả pháo hoa",
};
const POWER_ICON: Record<string, string> = { horn: "📯", boost: "⚡", toll: "🚧", lane: "🛣️", bao: "🚌", lion: "🦁", grand: "🎆" };

const el = <T extends HTMLElement = HTMLElement>(tag: string, cls = "", html = ""): T => {
  const node = document.createElement(tag) as T;
  if (cls) node.className = cls;
  if (html) node.innerHTML = html;
  return node;
};

function clock(seconds: number): string {
  const s = Math.max(0, Math.ceil(seconds));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

export class RaceHud {
  private root = el("div");
  private rows = {} as Record<TeamKey, { row: HTMLElement; who: HTMLElement; fill: HTMLElement; car: HTMLElement; next: HTMLElement }>;
  private rules = el("div");
  private loxe = el("div");
  private loxeText = el("span");
  private toasts = el("div");
  private center = el("div");
  private names = el("div");
  private side = el("div");
  private state: RaceState | null = null;
  private loxeTimer = 0;
  private centerUntil = 0;
  private centerKey = "";
  private finishTimers: number[] = [];
  private pageTimer = 0;
  private namesTimer = 0;
  private tiersUntil = 0;

  constructor() {
    const hud = document.getElementById("hud")!;
    for (const child of Array.from(hud.children)) {  // bỏ khung chữ chế độ cổ điển, giữ 🔇 và «mất kết nối»
      if (child.id !== "sound-lock" && child.id !== "offline") child.remove();
    }
    hud.classList.add("race");
    this.root.id = "race-hud";
    const bar = el("section", "", "");
    bar.id = "race-bar";
    for (const k of TEAMS) {
      const row = el("div", `r-row team-${k}`);
      const who = el("div", "r-who");
      const track = el("div", "r-track");
      const fill = el("i", "r-fill");
      const car = el("div", "r-car", "🚌");
      const next = el("div", "r-next");
      track.append(fill, car);
      row.append(who, track, next);
      bar.append(row);
      this.rows[k] = { row, who, fill, car, next };
    }
    this.rules.id = "race-rules";
    this.loxe.id = "race-loxe";
    this.loxe.append(el("div", "face", "🧢"), Object.assign(el("div", "bubble", "<b>Anh Tư</b>"), {}));
    this.loxe.querySelector(".bubble")!.append(this.loxeText);
    this.loxe.classList.add("hidden");
    this.toasts.id = "race-toasts";
    this.center.id = "race-center";
    this.center.classList.add("hidden");
    this.names.id = "race-names";
    this.names.classList.add("hidden");
    this.side.id = "race-side";
    this.side.classList.add("hidden");
    this.root.append(bar, this.rules, this.loxe, this.toasts, this.center, this.names, this.side);
    hud.prepend(this.root);
    window.setInterval(() => this.tickCenter(), 250);
  }

  setOnline(online: boolean): void {
    document.getElementById("offline")?.classList.toggle("hidden", online);
  }

  update(s: RaceState): void {
    this.state = s;
    const c = s.control;
    this.root.classList.toggle("no-toasts", c?.show_toasts === false);
    this.loxe.classList.toggle("off", c?.show_loxe === false);
    for (const t of s.teams) this.renderRow(t, s);
    const wins = TEAMS.map((k) => `${TEAM_NAME[k].replace("MIỀN ", "")} ${s.today.wins[k] ?? 0}`).join(" · ");
    const ben = s.phase === "BEN" && s.phase_left != null
      ? `<b class="r-clock">${s.paused ? "⏸ Tạm dừng" : `Xuất bến sau ${clock(s.phase_left)}`}</b>` : "";
    const lead = s.phase === "RACE" && s.paused ? `<b class="r-clock">⏸ Tạm dừng</b>` : "";
    // đèo / đại gia kéo dài 12–20 giây: báo trên dòng luật, không đặt giữa màn che đường đua
    const event = s.grand ? `<b class="r-clock">🎆 Đại gia ${esc(s.grand.name)} · ${Math.ceil(s.grand.left)}s</b>`
      : s.deo.on && s.phase === "RACE" ? `<b class="r-clock">⛰️ Đèo Hải Vân · xe dẫn chậm · ${Math.ceil(s.deo.left)}s</b>` : "";
    const html = `<div class="r-rule">${esc(s.rules)}</div><div class="r-meta">${ben}${lead}${event}<span>Vòng ${s.round}</span>`
      + `<span>🏆 ${wins}</span></div>`;
    if (this.rules.dataset.html !== html) {
      this.rules.innerHTML = html;
      this.rules.dataset.html = html;
    }
    this.renderSide(s);
    this.tickCenter();
  }

  private renderRow(t: RaceTeam, s: RaceState): void {
    const r = this.rows[t.key];
    r.row.classList.toggle("off", !t.active);
    r.row.classList.toggle("lead", s.leader === t.key);
    r.row.classList.toggle("hidden", s.solo && !t.active);
    const who = `${s.leader === t.key ? "👑 " : ""}${TEAM_NAME[t.key].replace("MIỀN ", "")} <i>👥 ${t.members}</i>`;
    if (r.who.dataset.html !== who) {
      r.who.innerHTML = who;
      r.who.dataset.html = who;
    }
    const pct = Math.max(0, Math.min(100, t.progress));
    r.fill.style.width = `${pct}%`;
    r.car.style.left = `${pct}%`;
    r.car.classList.toggle("shield", t.shield_left > 0);
    r.car.classList.toggle("slow", t.effects.some((e) => e.kind === "toll" || e.kind === "lion" || e.kind === "grand_slow"));
    r.car.classList.toggle("fast", t.effects.some((e) => e.kind === "boost" || e.kind === "bao" || e.kind === "grand_boost"));
    const next = s.phase === "BEN" ? `→ ${esc(s.dest[t.key] ?? "")}` : t.next_place ? `→ ${esc(t.next_place)}` : esc(t.place);
    if (r.next.dataset.html !== next) {
      r.next.innerHTML = next;
      r.next.dataset.html = next;
    }
  }

  /** Bảng phải: bình chọn nhạc (ưu tiên) hoặc mốc quà (luôn hiện ở bến, giữa trận chỉ khi có người hỏi). */
  private renderSide(s: RaceState): void {
    let html = "";
    if (s.vote) {
      const total = s.vote.counts.reduce((a, b) => a + b, 0) || 1;
      html = `<h3>🎵 Chọn bài · ${Math.ceil(s.vote.left)}s</h3><p>Comment <b>số</b> để chọn</p>`
        + s.vote.options.map((title, i) => `<div class="r-vote"><b>${i + 1}</b><span>${esc(title)}</span>`
          + `<i style="width:${Math.round((s.vote!.counts[i] / total) * 100)}%"></i><em>${s.vote!.counts[i]}</em></div>`).join("");
    } else if (s.phase === "BEN" || Date.now() < this.tiersUntil) {
      html = `<h3>🎁 Quà giúp xe miền mình</h3>`
        + s.tiers.map((t) => `<div class="r-tier"><span>${t.icon}</span><b>${t.min} xu</b><em>${esc(t.label)}</em></div>`).join("");
    }
    this.side.classList.toggle("hidden", !html);
    if (this.side.dataset.html !== html) {
      this.side.innerHTML = html;
      this.side.dataset.html = html;
    }
  }

  onEvent(e: RaceEvent): void {
    const name = esc(e.name ?? "");
    const team = e.team ? TEAM_NAME[e.team] : "";
    switch (e.type) {
      case "loxe":
        if (e.text) this.say(e.text);
        break;
      case "announce":  // băng rôn anh gõ trên /control
        if (e.title) this.show("announce", `<div class="r-big">${esc(e.title)}</div>` + (e.text ? `<div class="r-sub">${esc(e.text)}</div>` : ""),
          (e.seconds ?? 8) * 1000);
        break;
      case "race_owner":  // tặng nhiều nhất cho đội → xe mang tên người đó
        this.toast(e.team ?? null, `👑 <b>${name}</b> làm chủ xe`, `xe ${team} giờ là ${esc(String((e as { bus?: string }).bus ?? ""))}`
          + ((e as { prev?: string }).prev ? ` · thay ${esc(String((e as { prev?: string }).prev))}` : ""), e.avatar);
        break;
      case "race_board":
        this.toast(e.team ?? null, `🎫 <b>${name}</b> lên ${esc(this.busOf(e.team))}`, e.province ? `quê ${esc(e.province)}` : "", e.avatar);
        break;
      case "race_power":
        this.power(e);
        break;
      case "race_captain":
        this.toast(e.team ?? null, `🚩 <b>${name}</b> làm trưởng đoàn`, `${esc(this.busOf(e.team))} · cổ vũ nhiều nhất`, e.avatar);
        break;
      case "race_refused":
        this.toast(null, `<b>${name}</b> đã đổi đội một lần rồi`, "mỗi vòng chỉ đổi một lần");
        break;
      case "race_hint":
        this.toast(null, `❤ <b>${name}</b> ơi, comment <b>tên quê</b>`, "để tim tiếp xăng cho xe miền mình");
        break;
      case "race_stay":
        this.toast(null, `🏠 <b>${name}</b> ở lại trông nhà`, "comment tên quê để lên xe lại");
        break;
      case "race_bag":
        this.toast(e.team ?? null, `🛍️ <b>${name}</b> say xe`, "Anh Tư đưa túi rồi nha");
        break;
      case "race_vote_end":
        if (e.title) this.toast(null, `🎵 Bài được chọn`, esc(e.title));
        break;
      case "race_tiers_card":
        this.tiersUntil = Date.now() + 10_000;
        if (this.state) this.renderSide(this.state);
        break;
      case "race_start":
        this.hideNames();
        this.show("start", `<div class="r-big">🚌 XUẤT BẾN!</div><div class="r-sub">Thả tim tiếp xăng · comment cổ vũ</div>`, 2500);
        break;
      case "race_deo":
        this.show("deo", `<div class="r-big">⛰️ ĐÈO HẢI VÂN</div><div class="r-sub">Xe dẫn đầu lên dốc chậm lại</div>`, 3500);
        break;
      case "race_sprint":
        this.show("sprint", `<div class="r-big">🏁 NƯỚC RÚT!</div><div class="r-sub">Còn 20% — dồn tim về đích</div>`, 3500);
        break;
      case "race_finish":
        this.finish(e);
        break;
    }
  }

  /** Tên xe của đội theo state mới nhất (thẻ thông báo gọi xe bằng tên nhà xe). */
  private busOf(team: TeamKey | null | undefined): string {
    if (!team) return "";
    return this.state?.teams.find((t) => t.key === team)?.bus_name ?? `xe ${TEAM_NAME[team]}`;
  }

  private power(e: RaceEvent): void {
    const power = e.power ?? "";
    const name = `<b>${esc(e.name ?? "")}</b>`;
    const tier = e.next_tier && e.next_tier.need_xu > 0 ? `thêm ${e.next_tier.need_xu} xu → ${esc(e.next_tier.name)}` : "";
    const team = e.team ? esc(this.busOf(e.team)) : "";
    const target = e.target ? esc(this.busOf(e.target)) : "";
    if (e.queued) {
      this.toast(e.team ?? null, `${POWER_ICON[power] ?? "🎁"} ${name} ${POWER_TEXT[power] ?? "tặng quà"}`, "kích khi xuất bến", e.avatar);
    } else if (power === "shield") {
      this.toast(e.team ?? null, `🛡️ ${name} giữ khiên cho ${team}`, "đội đang dẫn: quà thành khiên", e.avatar);
    } else if (power === "blocked") {
      this.toast(e.team ?? null, `🛡️ Khiên ${target} chặn quà của ${name}`, "quà đổi thành còi cho đội mình", e.avatar);
    } else if (power === "grand") {
      this.show("grand", `<div class="r-big">🎆 ĐẠI GIA ${esc(e.name ?? "")}</div><div class="r-sub">Pháo hoa ${e.seconds ?? 12} giây · ${team} tăng tốc</div>`,
        (e.seconds ?? 12) * 1000);
    } else if (power === "toll" || power === "lion") {
      this.toast(e.team ?? null, `${POWER_ICON[power]} ${name} ${POWER_TEXT[power]}`, `${target} khựng ${e.seconds ?? 2} giây${tier ? " · " + tier : ""}`,
        e.avatar);
    } else {
      this.toast(e.team ?? null, `${POWER_ICON[power] ?? "🎁"} ${name} ${POWER_TEXT[power] ?? "tặng quà"}`, `${team}${tier ? " · " + tier : ""}`,
        e.avatar);
    }
  }

  private finish(e: RaceEvent): void {
    for (const id of this.finishTimers) window.clearTimeout(id);
    this.finishTimers = [];
    const winner = e.winner;
    if (!winner) return;
    const later = (ms: number, fn: () => void) => this.finishTimers.push(window.setTimeout(fn, ms));
    this.show("finish", `<div class="r-big">🏁 ${esc(this.busOf(winner).toUpperCase())} VỀ ĐÍCH!</div>`, 4000);
    for (const [i, n] of ["3", "2", "1"].entries()) later(4000 + i * 1000, () => this.show("count", `<div class="r-count">${n}</div>`, 1000));
    later(7000, () => {
      this.show("win", `<div class="r-big">🧧 CHÚC MỪNG NĂM MỚI</div><div class="r-big team-${winner}">BÀ CON ${TEAM_NAME[winner]}</div>`
        + (e.captain_by_team?.[winner] ? `<div class="r-sub">🚩 Đội trưởng ${esc(e.captain_by_team[winner]!)}</div>` : ""), 6000);
      this.showNames(winner, e.names_by_team?.[winner] ?? []);
    });
  }

  /** Danh sách tên đội thắng: 6 tên / trang, lật 3 giây (như băng rôn chế độ cổ điển). */
  private showNames(team: TeamKey, people: { name: string; avatar?: string }[]): void {
    this.hideNames();
    if (!people.length) return;
    const pages = Math.ceil(people.length / NAMES_PER_PAGE);
    let page = 0;
    const render = () => {
      const rows = people.slice(page * NAMES_PER_PAGE, (page + 1) * NAMES_PER_PAGE)
        .map((p) => `<li>${avatarImg(p.avatar)}<b>${esc(p.name)}</b></li>`).join("");
      this.names.innerHTML = `<h3 class="team-${team}">🏡 ${TEAM_NAME[team]} về quê ăn Tết</h3><ul>${rows}</ul>`
        + (pages > 1 ? `<p>${people.length} người · ${page + 1}/${pages}</p>` : "");
      this.names.classList.remove("hidden");
      page = (page + 1) % pages;
    };
    render();
    if (pages > 1) this.pageTimer = window.setInterval(render, PAGE_MS);
    // hiện qua sang bến vòng sau (ai cũng kịp thấy tên mình), tối đa 2 lượt lật hoặc 20 giây; xuất bến thì tắt ngay
    this.namesTimer = window.setTimeout(() => this.hideNames(), Math.max(NAMES_MIN_MS, Math.min(20_000, pages * 2 * PAGE_MS)));
  }

  private hideNames(): void {
    window.clearInterval(this.pageTimer);
    window.clearTimeout(this.namesTimer);
    this.pageTimer = 0;
    this.names.classList.add("hidden");
  }

  /** Giữa màn: một khung tại một thời điểm, khung mới thay khung cũ; hết hạn thì về trạng thái nền (đại gia / đèo / vắng). */
  private show(key: string, html: string, ms: number): void {
    this.centerKey = key;
    this.centerUntil = Date.now() + ms;
    this.center.innerHTML = html;
    this.center.dataset.key = key;
    this.center.classList.remove("hidden");
  }

  private tickCenter(): void {
    if (Date.now() < this.centerUntil) return;
    const s = this.state;
    let key = "";
    let html = "";
    if (s?.phase === "BEN" && s.empty) {
      key = "empty";
      html = `<div class="r-mid">💬 Comment <b>tên quê</b> để lên xe miền mình</div>`;
    }
    if (key !== this.centerKey || html !== this.center.innerHTML) {
      this.centerKey = key;
      this.center.innerHTML = html;
      this.center.dataset.key = key;
    }
    this.center.classList.toggle("hidden", !html);
  }

  private say(text: string): void {
    this.loxeText.textContent = text;
    this.loxe.classList.remove("hidden");
    window.clearTimeout(this.loxeTimer);
    this.loxeTimer = window.setTimeout(() => this.loxe.classList.add("hidden"), Math.min(9000, 2500 + text.length * 70));
  }

  private toast(team: TeamKey | null, big: string, small: string, avatar?: string): void {
    const node = el("div", `r-toast${team ? ` team-${team}` : ""}`, `${avatar ? avatarImg(avatar) : ""}<div><p>${big}</p>`
      + (small ? `<small>${small}</small>` : "") + `</div>`);
    this.toasts.prepend(node);
    while (this.toasts.children.length > MAX_TOASTS) this.toasts.lastElementChild!.remove();
    window.setTimeout(() => node.remove(), TOAST_MS);
  }
}

function esc(t: string): string {
  return t.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]!);
}
