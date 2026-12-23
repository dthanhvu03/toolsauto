// Cảnh 3D chế độ «Đua 3 Miền» (PLAN-204 §13.1): cao tốc 3 làn, 3 xe Tết sơn màu đội chạy đua theo % server gửi.
// Chỉ vẽ theo state / sự kiện — không tự quyết luật. Máy quay sau lưng, lệch trái, nhìn chéo cả 3 làn, tự co giãn cho đủ 3 xe.

import * as THREE from "three";
import { CSS2DObject, CSS2DRenderer } from "three/examples/jsm/renderers/CSS2DRenderer.js";
import { at, box, Bus, label, Petals, SkyDome } from "./art";
import { bendTree, setBend } from "./bend";
import { Fireworks, Floaters, LIXI_TEX, Puffs } from "./effects";
import { Landscape } from "./landscape";
import { maneuver, steer, weaveCar, wiggle, type Move, type WeaveCar } from "./race_weave";
import { Roadway } from "./road";
import type { Quality, RaceEvent, RaceState, RaceTeam, TeamKey } from "./types";

export const W = 1080;
export const H = 1920;
const TEAMS: TeamKey[] = ["bac", "trung", "nam"];
const LANE_Z: Record<TeamKey, number> = { bac: -3.7, trung: 0, nam: 3.7 };  // trái → phải trên màn: Bắc, Trung, Nam (cố định)
const TEAM_HEX: Record<TeamKey, number> = { bac: 0xd64545, trung: 0xe8b923, nam: 0x2e9e5b };
const TEAM_NAME: Record<TeamKey, string> = { bac: "MIỀN BẮC", trung: "MIỀN TRUNG", nam: "MIỀN NAM" };
const TEAM_SHORT: Record<TeamKey, string> = { bac: "BẮC", trung: "TRUNG", nam: "NAM" };
const LANES = TEAMS.map((k) => LANE_Z[k]);
const POWER_MOVE: Record<string, Move> = { horn: "horn", boost: "nudge", lane: "lane", bao: "center", toll: "cut", lion: "cut" };
const POWER_ICON: Record<string, string> = { boost: "⚡", lane: "🛣️", bao: "🚌", toll: "🚧", lion: "🦁" };
const TAG_Y: Record<TeamKey, number> = { bac: 6.2, trung: 7.6, nam: 6.2 };  // so le: 3 nhãn sát nhau không đè chữ
const METERS_PER_PCT = 1.6;  // 1 % tiến độ = 1,6 đơn vị dọc đường (4 thì xe dẫn 14 % chạy khuất sau thẻ thông báo — anh 07/12)
const MAX_BEHIND = 24;  // xe sau quá 24 đơn vị (15 %) thì đứng ở mép, hiện «còn cách X %»
const ROAD_WIDEN = 1.45;  // đường gốc 2 làn (rộng 8) → giãn ngang thành 3 làn
const BASE_SPEED = 14;  // đơn vị / giây khi hệ số tốc độ = 1 (như chế độ cổ điển)
const INACTIVE_OPACITY = 0.4;
const CAM_LERP = 1 / 0.8;
const CAM_DIST = 50;
/** Góc máy chế độ đua theo nút /control: lùi (back), cao (up), lệch ngang (side, âm = bên trái) — nhân với khoảng cách. */
const CAMS: Record<string, { dist: number; back: number; up: number; side: number; lead?: boolean }> = {
  wide: { dist: 1, back: 0.92, up: 0.42, side: -0.16 },  // đuổi theo sau lưng, lệch trái
  high: { dist: 1.15, back: 0.55, up: 0.85, side: -0.08 },  // trên cao nhìn xuống cả 3 làn
  side: { dist: 0.85, back: 0.5, up: 0.62, side: -0.62 },  // ngang hông đoàn xe (bên trái), đủ cao để cây / nhà ven đường không che
  close: { dist: 0.55, back: 0.9, up: 0.38, side: -0.22, lead: true },  // cận xe dẫn
};  // khoảng lùi tối thiểu: đủ 3 xe (rộng ~11 đơn vị) trong khung dọc 9:16  // máy quay đuổi theo trong ~0,8 giây
const URL_PARAMS = new URLSearchParams(location.search);
const BASE_RES = Math.min(1, Math.max(0.25, Number(URL_PARAMS.get("res")) || 1));
const RES: Record<Quality, number> = { high: 1, medium: 0.75, low: 0.6 };
const SKY = { top: 0x3586d0, horizon: 0xffe2b5 };

interface Car {
  key: TeamKey;
  bus: Bus;
  materials: THREE.Material[];
  opacity: number;
  shown: number;  // tiến độ đang vẽ (đuổi theo server)
  target: number;
  x: number;
  mult: number;
  tag: CSS2DObject;
  pop: CSS2DObject;
  popUntil: number;
  shield: THREE.Mesh;
  flame: THREE.Mesh;
  barrier: THREE.Group;
  barrierUntil: number;
  lion: CSS2DObject;
  lionUntil: number;
  flashUntil: number;
  weave: WeaveCar;  // lạng lách trong làn (race_weave.ts)
  prevX: number;
}

/** Barie trạm thu phí: hai cột + thanh sọc đỏ trắng, hạ xuống chắn trước đầu xe. */
function barrier(): THREE.Group {
  const g = new THREE.Group();
  g.add(at(box(0.35, 3.2, 0.35, 0x5d6066), 0, 1.6, -1.7), at(box(0.35, 3.2, 0.35, 0x5d6066), 0, 1.6, 1.7));
  g.add(at(box(0.6, 0.5, 4.2, 0x2c6db5), 0, 3.3, 0));  // mái trạm
  for (let i = 0; i < 6; i++) g.add(at(box(0.18, 0.28, 0.58, i % 2 ? 0xffffff : 0xd32f2f), 0, 1.1, -1.45 + i * 0.58));
  return g;
}

export class RaceWorld {
  private renderer: THREE.WebGLRenderer;
  private labels: CSS2DRenderer;
  private scene = new THREE.Scene();
  private cam = new THREE.PerspectiveCamera(42, W / H, 0.5, 600);
  private camPos = new THREE.Vector3(-40, 26, -12);
  private camLook = new THREE.Vector3(0, 1.5, 0);
  private hemi = new THREE.HemisphereLight(0xfff0d4, 0x5a623c, 1.1);
  private sun = new THREE.DirectionalLight(0xffe8c2, 2.6);
  private sky = new SkyDome();
  private petals = new Petals(160);
  private road = new Roadway();
  private land = new Landscape();
  private fx = new Fireworks();
  private lixi = new Floaters(LIXI_TEX, 24, { scale: 0.9, rise: 2.4, sway: 0.8, life: 4 });
  private smoke = new Puffs(48);
  private cars: Record<TeamKey, Car>;
  private state: RaceState | null = null;
  private quality: Quality | null = null;
  private speed = 0;
  private t = 0;
  private curve = 0;
  private finishAt = 0;
  private fireworksAt: number[] = [];

  constructor(canvas: HTMLCanvasElement, labelsEl: HTMLElement) {
    this.renderer = new THREE.WebGLRenderer({ canvas, antialias: true });
    this.renderer.setPixelRatio(BASE_RES);
    this.renderer.setSize(W, H, false);
    this.renderer.toneMapping = THREE.ACESFilmicToneMapping;
    this.renderer.toneMappingExposure = 1.03;
    this.renderer.shadowMap.enabled = true;
    this.renderer.shadowMap.type = THREE.PCFShadowMap;
    this.labels = new CSS2DRenderer({ element: labelsEl });
    this.labels.setSize(W, H);
    this.labels.sortObjects = false;

    // nhìn dọc đường (chế độ cổ điển nhìn ngang): sương dày hơn để mép dải cảnh quay vòng (±80) không lộ
    this.scene.fog = new THREE.Fog(SKY.horizon, 40, 150);
    this.sky.set(SKY.top, SKY.horizon);
    this.sun.position.set(-20, 40, -18);
    this.sun.target.position.set(10, 0, 0);
    this.sun.castShadow = true;
    this.sun.shadow.mapSize.set(2048, 2048);
    Object.assign(this.sun.shadow.camera, { left: -40, right: 40, top: 30, bottom: -30, near: 1, far: 140 });
    this.sun.shadow.bias = -0.0004;
    this.sun.shadow.normalBias = 0.025;
    this.road.group.scale.z = ROAD_WIDEN;
    this.land.setRegion("trung");
    this.scene.add(this.hemi, this.sun, this.sun.target, this.sky.mesh, this.petals.points, this.road.group, this.land.group,
      this.fx.group, this.lixi.group, this.smoke.group, this.laneLines());
    this.petals.setColor(0xffd23f);

    const flameMat = new THREE.MeshBasicMaterial({ color: 0xff8a1e, transparent: true, opacity: 0.85 });
    const flameGeo = new THREE.ConeGeometry(0.5, 2.4, 10).rotateZ(Math.PI / 2);
    const shieldGeo = new THREE.SphereGeometry(1, 24, 16);
    this.cars = {} as Record<TeamKey, Car>;
    for (const key of TEAMS) {
      const bus = new Bus();
      bus.paint(TEAM_HEX[key]);
      bus.setRoute(TEAM_NAME[key]);
      bus.setBanner(null);
      const materials: THREE.Material[] = [];
      bus.group.traverse((o) => {  // vật liệu riêng từng xe: xe đội không tham gia vẽ mờ mà không làm mờ lây xe khác
        const m = o as THREE.Mesh;
        if (!m.isMesh) return;
        const list = Array.isArray(m.material) ? m.material : [m.material];
        const own = list.map((x) => {
          const c = x.clone();
          materials.push(c);
          return c;
        });
        m.material = Array.isArray(m.material) ? own : own[0];
      });
      bus.group.position.set(0, 0, LANE_Z[key]);
      const tag = label("", `lbl race-tag team-${key}`);
      tag.position.set(0, TAG_Y[key], 0);
      const pop = label("", "lbl race-pop");
      pop.position.set(1, 8.2, 0);
      pop.visible = false;
      const lion = label("🦁🦁", "lbl race-lion");
      lion.position.set(9, 1.6, 0);
      lion.visible = false;
      bus.group.add(tag, pop, lion);
      const shield = new THREE.Mesh(shieldGeo, new THREE.MeshBasicMaterial({ color: TEAM_HEX[key], transparent: true, opacity: 0.18,
        depthWrite: false }));
      shield.scale.set(7.4, 3.6, 2.4);
      shield.position.set(0, 2.4, 0);
      shield.visible = false;
      const flame = new THREE.Mesh(flameGeo, flameMat);
      flame.position.set(-7.2, 0.9, 0.6);
      flame.visible = false;
      bus.group.add(shield, flame);
      const bar = barrier();
      bar.visible = false;
      this.scene.add(bus.group, bar);
      this.cars[key] = { key, bus, materials, opacity: 1, shown: 0, target: 0, x: 0, mult: 1, tag, pop, popUntil: 0, shield, flame,
        barrier: bar, barrierUntil: 0, lion, lionUntil: 0, flashUntil: 0,
        weave: weaveCar(LANE_Z[key], TEAMS.indexOf(key)), prevX: 0 };
    }
    bendTree(this.scene);
    this.applyQuality("medium");
  }

  /** Hai vạch đứt phân 3 làn (vạch gốc của đường nằm giữa làn giữa, xe che). */
  private laneLines(): THREE.Group {
    const g = new THREE.Group();
    const c = document.createElement("canvas");
    c.width = 256;
    c.height = 16;
    const ctx = c.getContext("2d")!;
    ctx.fillStyle = "#f4f1e6";
    ctx.fillRect(0, 0, 100, 16);
    const tex = new THREE.CanvasTexture(c);
    tex.wrapS = THREE.RepeatWrapping;
    tex.repeat.set(70, 1);
    const material = new THREE.MeshBasicMaterial({ map: tex, transparent: true, alphaTest: 0.3 });
    for (const z of [-1.85, 1.85]) {
      const geo = new THREE.PlaneGeometry(700, 0.16, 280, 1);
      const line = new THREE.Mesh(geo, material);
      line.rotation.x = -Math.PI / 2;
      line.position.set(0, 0.035, z);
      g.add(line);
    }
    g.userData.tex = tex;
    return g;
  }

  private applyQuality(q: Quality): void {
    this.quality = q;
    this.renderer.setPixelRatio(BASE_RES * RES[q]);
    this.renderer.setSize(W, H, false);
    this.renderer.shadowMap.enabled = q !== "low";
    this.fx.setQuality(q === "low");
    this.smoke.setQuality(q === "low");
    this.petals.setDensity(q === "low" ? 0.3 : 1);
  }

  update(s: RaceState): void {
    this.state = s;
    const q = s.control?.quality ?? "medium";
    if (q !== this.quality) this.applyQuality(q);
    for (const team of s.teams) this.updateCar(this.cars[team.key], team, s);
  }

  private updateCar(car: Car, team: RaceTeam, s: RaceState): void {
    car.target = team.progress;
    car.mult = s.phase === "RACE" && !s.paused && !s.grand ? team.mult : 0;
    const visible = team.active || !s.solo;
    car.bus.group.visible = visible;
    const want = team.active ? 1 : INACTIVE_OPACITY;
    if (want !== car.opacity) {
      car.opacity = want;
      for (const m of car.materials) {
        m.transparent = want < 1;
        m.opacity = want;
        m.depthWrite = want >= 1;
        m.needsUpdate = true;
      }
    }
    car.bus.setBanner(team.banner);
    // xe mang tên nhà xe (chủ xe = người tặng nhiều nhất cho đội); Bắc / Trung / Nam chỉ ở thanh đua trên cùng
    const busName = team.bus_name ?? TEAM_SHORT[team.key];
    car.bus.setRoute(busName);
    const first = s.leader === team.key && s.phase !== "BEN" ? "🥇 " : "";
    const sub = team.owner ? (team.captain && team.captain !== team.owner ? `🚩 ${esc(team.captain)}` : "")
      : "chờ chủ xe";
    const html = `<b>${first}${esc(busName)}</b> <i>👥 ${team.members}</i>${sub ? `<small>${sub}</small>` : ""}`;
    if (car.tag.element.dataset.html !== html) {
      car.tag.element.innerHTML = html;
      car.tag.element.dataset.html = html;
    }
    car.shield.visible = team.shield_left > 0;
    car.shield.userData.left = team.shield_left;
    car.flame.visible = team.effects.some((e) => e.kind === "boost" || e.kind === "grand_boost" || e.kind === "bao");
  }

  onEvent(e: RaceEvent): void {
    const now = this.t;
    switch (e.type) {
      case "race_power": {
        const own = e.team ? this.cars[e.team] : null;
        const target = e.target ? this.cars[e.target] : null;
        // quà → pha xử lý của xe người tặng (race_weave.ts): lấn làn / chuyển làn / giành làn / tạt đầu xe dẫn
        const move = POWER_MOVE[e.power ?? ""];
        const icon = POWER_ICON[e.power ?? ""] ?? "";
        const said = own && move && !e.queued ? maneuver(own.weave, move, now, this.leadZ(e.target ?? null), LANES) : "";
        if (own && said) this.popOn(own, `${icon} ${said}`, 3);
        if (e.power === "horn" && own) this.popOn(own, "📯", 2);
        else if ((e.power === "boost" || e.power === "lane") && own) { /* chữ pha đã hiện ở trên */ }
        else if (e.power === "bao" && own) {
          this.lixi.emit(own.bus.group.position.clone().add(new THREE.Vector3(0, 5, 0)), 10, 4);
        } else if (e.power === "toll" && target) {
          target.barrierUntil = now + (e.seconds ?? 2) + 0.6;
          if (!said) this.popOn(target, "🚧", 2.5);
        } else if (e.power === "lion" && target) {
          target.lionUntil = now + (e.seconds ?? 3);
          this.lixi.emit(target.bus.group.position.clone().add(new THREE.Vector3(9, 2, 0)), 12, 2.5);
        } else if ((e.power === "shield" || e.power === "blocked") && (target ?? own)) {
          (target ?? own)!.flashUntil = now + 0.9;
        }
        break;
      }
      case "race_grand":
        for (const k of TEAMS) {
          if (e.team === k) maneuver(this.cars[k].weave, "grand", now, null, LANES);
          else wiggle(this.cars[k].weave, now, 4);
        }
        for (let i = 0; i < 6; i++) this.fireworksAt.push(now + i * 1.6);
        break;
      case "race_start":
        this.fx.launch(this.centre().add(new THREE.Vector3(18, 12, 0)), 2);
        break;
      case "race_finish":  // 0–4 s xe vào đích, 4–7 s đếm ngược, 7 s pháo hoa
        this.finishAt = now;
        for (let i = 0; i < 7; i++) this.fireworksAt.push(now + 7 + i * 0.7);
        break;
      case "race_cheer": {
        const car = e.team ? this.cars[e.team] : null;
        if (car && now > car.popUntil) this.popOn(car, `📣${(e.count ?? 1) > 1 ? ` ×${e.count}` : ""}`, 1.5);
        break;
      }
    }
  }

  /** Làn (z thật) của xe đang dẫn — đích của «chuyển làn» / «tạt đầu». */
  private leadZ(target: TeamKey | null): number | null {
    const key = target ?? this.state?.leader ?? null;
    return key ? this.cars[key].weave.z : null;
  }

  private popOn(car: Car, html: string, seconds: number): void {
    car.pop.element.innerHTML = html;
    car.pop.visible = true;
    car.popUntil = this.t + seconds;
  }

  private centre(): THREE.Vector3 {
    const xs = TEAMS.filter((k) => this.cars[k].bus.group.visible).map((k) => this.cars[k].x);
    return new THREE.Vector3(xs.length ? (Math.min(...xs) + Math.max(...xs)) / 2 : 0, 0, 0);
  }

  async warmUp(): Promise<void> {
    const hidden: THREE.Object3D[] = [];
    this.scene.traverse((o) => {
      if (!o.visible) {
        hidden.push(o);
        o.visible = true;
      }
    });
    try {
      await this.renderer.compileAsync(this.scene, this.cam);
      for (const program of this.renderer.info.programs ?? []) program.getUniforms();
      this.renderer.render(this.scene, this.cam);
    } finally {
      for (const o of hidden) o.visible = false;
    }
  }

  stats(): { calls: number; triangles: number; geometries: number; textures: number } {
    const { render, memory } = this.renderer.info;
    return { calls: render.calls, triangles: render.triangles, geometries: memory.geometries, textures: memory.textures };
  }

  frame(dt: number): void {
    this.t += dt;
    const s = this.state;
    // tiến độ đuổi theo state (0,2 s / lần): xe không giật; lúc về đích xe chưa tới tua nhanh theo server
    const lead = Math.max(...TEAMS.map((k) => this.cars[k].target));
    for (const k of TEAMS) {
      const car = this.cars[k];
      car.shown += (car.target - car.shown) * Math.min(1, dt * 4);
      if (Math.abs(car.target - car.shown) > 25) car.shown = car.target;  // vòng mới (về 0) / mở màn giữa trận
    }
    const leadShown = Math.max(...TEAMS.map((k) => this.cars[k].shown));
    for (const k of TEAMS) {
      const car = this.cars[k];
      const behind = (car.shown - leadShown) * METERS_PER_PCT;
      const want = Math.max(-MAX_BEHIND, behind);
      car.x += (want - car.x) * Math.min(1, dt * 3);
      car.bus.group.position.x = car.x;
      const gap = lead - car.target;
      const far = behind < -MAX_BEHIND && gap > 0.5;
      const tagFar = far ? ` · ⬇ còn cách ${Math.round(gap)}%` : "";
      if (car.tag.element.dataset.far !== tagFar) {
        car.tag.element.dataset.far = tagFar;
        car.tag.element.querySelector("i")?.setAttribute("data-far", tagFar);
        car.tag.element.classList.toggle("far", far);
      }
      car.pop.visible = this.t < car.popUntil;
      const blocked = this.t < car.barrierUntil;
      car.barrier.visible = blocked;
      if (blocked) car.barrier.position.set(car.x + 9, 0, car.weave.z);
      car.lion.visible = this.t < car.lionUntil;
      if (car.shield.visible) {
        const left = Number(car.shield.userData.left ?? 0);
        const blink = left < 2 ? 0.5 + 0.5 * Math.sin(this.t * 18) : 1;
        const flash = this.t < car.flashUntil ? 2.6 : 1;
        (car.shield.material as THREE.MeshBasicMaterial).opacity = 0.16 * blink * flash;
      } else if (this.t < car.flashUntil) {
        car.shield.visible = true;
        (car.shield.material as THREE.MeshBasicMaterial).opacity = 0.4;
      }
      if (car.flame.visible) car.flame.scale.set(0.8 + Math.random() * 0.5, 1, 1);
    }
    // đường trôi theo xe dẫn (chạy / dừng theo pha); mỗi xe quay bánh theo hệ số tốc độ của nó
    const racing = s?.phase === "RACE" && !s.paused && !s.grand;
    const grandRun = s?.phase === "RACE" && !s.paused && !!s.grand;  // pháo hoa đại gia: đứng tiến độ nhưng vẫn đánh võng
    const list = TEAMS.map((k) => this.cars[k]);
    steer(list.map((c) => c.weave), list.map((c) => c.x), list.map((c) => c.prevX), list.map((c) => c.mult),
      list.map((c) => c.bus.group.visible), Math.max(this.speed, BASE_SPEED * 0.5), this.t, dt, racing || grandRun);
    for (const c of list) {
      c.prevX = c.x;
      c.bus.group.position.z = c.weave.z;
      c.bus.group.rotation.y = c.weave.yaw;
      c.bus.setLean(c.weave.roll);
    }
    const finishing = s?.phase === "FINISH" && this.t - this.finishAt < 4;
    const multLead = Math.max(0.4, ...TEAMS.map((k) => this.cars[k].mult));
    const want = racing ? BASE_SPEED * multLead : finishing ? BASE_SPEED * 0.6 : 0;
    this.speed += (want - this.speed) * Math.min(1, dt * 1.5);
    if (this.speed > 0.01) {
      const dx = this.speed * dt;
      this.road.advance(dx, []);
      this.land.advance(dx);
      const lines = this.scene.children.find((o) => o.userData.tex) as THREE.Group | undefined;
      if (lines) (lines.userData.tex as THREE.Texture).offset.x += dx / 10;
    }
    for (const k of TEAMS) {
      const car = this.cars[k];
      const v = racing ? BASE_SPEED * Math.max(0.2, car.mult) : this.speed;
      car.bus.update(dt, v, false);
      if (car.flame.visible && Math.random() < dt * 20) {
        this.smoke.emit(car.bus.group.position.clone().add(new THREE.Vector3(-7, 1, 0.6)), new THREE.Vector3(-3, 1.2, 0), 0xff9d3c, 0.6, 0.8, 0.9);
      }
    }
    while (this.fireworksAt.length && this.fireworksAt[0] <= this.t) {
      this.fireworksAt.shift();
      this.fx.launch(this.centre().add(new THREE.Vector3(22, 14, (Math.random() - 0.5) * 8)), 2);
    }
    this.fx.update(dt);
    this.lixi.update(dt);
    this.smoke.update(dt);
    this.petals.update(dt, this.t, this.speed * 0.05);
    // đường cao tốc uốn nhẹ qua lại cho đỡ thẳng đơ
    this.curve += ((racing ? Math.sin(this.t / 9) * 0.0011 : 0) - this.curve) * Math.min(1, dt);
    setBend(this.curve, 0, 0);
    this.aim(dt);
    this.sky.mesh.position.copy(this.cam.position);
    this.renderer.shadowMap.autoUpdate = this.quality === "high";
    if (this.quality === "medium") this.renderer.shadowMap.needsUpdate = Math.floor(this.t * 30) % 2 === 0;
    this.renderer.render(this.scene, this.cam);
    this.labels.render(this.scene, this.cam);
  }

  /** Máy quay sau lưng lệch trái, lùi xa / gần cho vừa cả 3 xe (giữa x nhỏ nhất và lớn nhất). */
  private aim(dt: number): void {
    const xs = TEAMS.filter((k) => this.cars[k].bus.group.visible).map((k) => this.cars[k].x);
    const min = xs.length ? Math.min(...xs) : 0;
    const max = xs.length ? Math.max(...xs) : 0;
    const span = max - min;
    // góc máy + khoảng cách theo nút Camera trên /control (cùng khoá cam / zoom với chế độ cổ điển)
    const c = this.state?.control;
    const view = CAMS[(c?.cam as string) ?? "wide"] ?? CAMS.wide;
    const zoom = THREE.MathUtils.clamp(Number(c?.zoom) || 1, 0.6, 1.8);
    const dist = THREE.MathUtils.clamp((CAM_DIST * view.dist + span * 0.6) * zoom, 20, 140);
    // «cận xe dẫn» nhìn theo xe dẫn; các góc khác nhìn hơi sau tâm đoàn xe (xe lên giữa khung, tránh khung comment TikTok)
    const lookX = view.lead ? max - 1 : (min + max) / 2 - 2;
    const wantLook = new THREE.Vector3(lookX, 1.5, 0.6);
    const wantPos = new THREE.Vector3(lookX - dist * view.back, dist * view.up, dist * view.side);
    const k = Math.min(1, dt * CAM_LERP);
    this.camLook.lerp(wantLook, k);
    this.camPos.lerp(wantPos, k);
    this.cam.position.copy(this.camPos);
    this.cam.lookAt(this.camLook);
  }
}

function esc(t: string): string {
  return t.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]!);
}
