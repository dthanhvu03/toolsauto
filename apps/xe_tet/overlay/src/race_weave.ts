// Lạng lách / đánh võng / giành làn (anh 07/12): mỗi xe có làn nhà (của đội) nhưng không chạy thẳng đơ.
//
//   Tự nhiên:  võng nhẹ trong làn (hai sóng sin lệch pha); xe đang nhanh võng mạnh hơn; đuổi sát thì lách ra mép,
//              vượt xong thì tạt đầu rồi về làn.
//   Theo quà (maneuver):
//     📯 còi        đánh võng nhẹ
//     ⚡ tăng lực   lấn làn — ép sang nửa làn bên cạnh (phía xe dẫn)
//     🛣️ làn ưu tiên chuyển làn — sang hẳn làn xe dẫn: song song thì ép sát, vượt lên thì tạt đầu chiếm làn
//     🚌 bao xe     giành làn giữa — xe khác bị ép dạt ra
//     🚧 / 🦁       tạt đầu xe dẫn
//     🎆 đại gia    xe đội đó giành làn giữa, cả đoàn đánh võng
//   Ràng buộc cứng: hai xe chồng nhau theo chiều dọc (song song) luôn cách tâm ≥ SAFE → không bao giờ đè nhau. Xe đang có
//   quà «hung» hơn (pushy cao): khi chen thì xe kia bị đẩy dạt, xe có quà gần như không lùi. Không xe nào ra khỏi đường.
// Chỉ là hình (không đổi tiến độ / luật).

export const BUS_LEN = 12.2;
export const BUS_W = 2.56;
const SAFE = BUS_W + 0.4;  // khoảng cách tâm tối thiểu khi song song
const EDGE = 4.3;  // |z| tối đa của tâm xe (đường 3 làn rộng ±5,8)
const BASE_AMP = 0.14;
const FAST_AMP = 0.32;
const WIGGLE_X = 2.5;
const DODGE = 0.75;
const CUT = 1.0;
const CUT_S = 1.3;
const K = 14;
const D = 2 * Math.sqrt(K) * 0.85;
const MAX_YAW = 0.22;
const CALM = 0.5;  // độ «hung» khi chạy thường

export type Move = "horn" | "nudge" | "lane" | "center" | "cut" | "grand";

export interface WeaveCar {
  lane: number;  // tâm làn nhà (z)
  outward: number;  // -1 / +1: phía mép ngoài; xe làn giữa = 0
  phase: number;
  z: number;
  vz: number;
  yaw: number;
  roll: number;
  swing: number;
  swingUntil: number;
  wiggleUntil: number;
  goal: number | null;  // làn đang chiếm tạm do quà (z); null = về làn nhà
  goalUntil: number;
  pushy: number;  // 0..1: chen thì ai phải dạt
  move: Move | null;  // pha đang làm (overlay hiện chữ «lấn làn», «tạt đầu»…)
}

export function weaveCar(lane: number, index: number): WeaveCar {
  return { lane, outward: Math.sign(lane), phase: index * 2.1, z: lane, vz: 0, yaw: 0, roll: 0, swing: 0, swingUntil: 0,
    wiggleUntil: 0, goal: null, goalUntil: 0, pushy: CALM, move: null };
}

/** Đánh võng `seconds` giây. */
export function wiggle(car: WeaveCar, now: number, seconds: number): void {
  car.wiggleUntil = Math.max(car.wiggleUntil, now + seconds);
}

/**
 * Quà → pha xử lý cho xe `car`. `leadZ` = làn xe đang dẫn (z), `lanes` = tâm 3 làn. Trả tên pha để hiện trên màn.
 */
export function maneuver(car: WeaveCar, move: Move, now: number, leadZ: number | null, lanes: number[]): string {
  const toward = (z: number) => (z === car.lane ? (car.outward ? -car.outward : 1) : Math.sign(z - car.lane));
  const set = (goal: number, seconds: number, pushy: number, label: Move) => {
    car.goal = Math.max(-EDGE, Math.min(EDGE, goal));
    car.goalUntil = now + seconds;
    car.pushy = pushy;
    car.move = label;
  };
  switch (move) {
    case "horn":
      wiggle(car, now, 1.5);
      return "";
    case "nudge": {  // lấn nửa làn về phía xe dẫn (mình dẫn thì lấn sang làn giữa / bên cạnh)
      const side = toward(leadZ ?? 0);
      set(car.lane + side * 2.0, 4, 0.75, "nudge");
      wiggle(car, now, 4);
      return "lấn làn";
    }
    case "lane": {  // sang hẳn làn xe dẫn (mình dẫn rồi thì sang làn kề có chỗ)
      const target = leadZ != null && Math.abs(leadZ - car.lane) > 0.5 ? leadZ
        : lanes.reduce((a, b) => (Math.abs(b - car.lane) > 0.5 && Math.abs(b - car.lane) < Math.abs(a - car.lane) ? b : a), lanes[0]);
      set(target, 6, 0.85, "lane");
      return "chuyển làn";
    }
    case "center":
      set(0, 8, 1, "center");
      wiggle(car, now, 3);
      return "giành làn";
    case "cut":  // tạt đầu xe dẫn: lao sang làn xe dẫn thật gắt rồi trả về
      set(leadZ ?? car.lane, 3, 0.9, "cut");
      return "tạt đầu";
    case "grand":
      set(0, 12, 1, "center");
      wiggle(car, now, 12);
      return "giành làn";
  }
}

/**
 * Một bước: `cars` theo thứ tự làn nhà (trái → phải), `xs` vị trí dọc đường, `prevXs` bước trước, `mults` hệ số tốc độ,
 * `moving` = đang chạy (đứng ở bến / về đích thì về giữa làn nhà).
 */
export function steer(cars: WeaveCar[], xs: number[], prevXs: number[], mults: number[], visible: boolean[], speed: number,
                      now: number, dt: number, moving: boolean): void {
  const n = cars.length;
  for (const c of cars) {
    if (c.goal != null && (now >= c.goalUntil || !moving)) {
      c.goal = null;
      c.move = null;
      c.pushy = CALM;
    }
  }
  // 1. vượt / đuổi sát giữa hai xe đang ở hai làn kề nhau (theo vị trí thật)
  for (let i = 0; i < n; i++) {
    for (let j = i + 1; j < n; j++) {
      if (!moving || !visible[i] || !visible[j]) continue;
      const a = cars[i].z <= cars[j].z ? i : j;  // a bên trái, b bên phải
      const b = a === i ? j : i;
      if (cars[b].z - cars[a].z > 5) continue;  // cách hai làn: không tính
      const before = prevXs[a] - prevXs[b];
      const after = xs[a] - xs[b];
      if (Math.sign(before) !== Math.sign(after) && Math.abs(after) > 0.01) {  // thứ tự đổi: xe vừa lên trước tạt đầu
        const [passer, dir] = after > 0 ? [cars[a], +1] : [cars[b], -1];
        if (passer.goal == null) {
          passer.swing = CUT * dir;
          passer.swingUntil = now + CUT_S;
        }
      } else if (Math.abs(after) < Math.abs(before)) {
        const gap = Math.abs(after) - BUS_LEN;
        if (gap > -BUS_LEN * 0.6 && gap < 4) {
          const back = xs[a] < xs[b] ? a : b;
          const c = cars[back];
          if (c.goal == null && c.swingUntil < now) {
            c.swing = DODGE * (c.outward || (back === a ? -1 : +1));
            c.swingUntil = now + 1.0;
          }
        }
      }
    }
  }
  // 2. vị trí muốn
  const want = cars.map((c, i) => {
    if (!moving) return c.lane;
    const amp = (BASE_AMP + FAST_AMP * Math.min(1.5, Math.max(0, mults[i] - 1))) * (now < c.wiggleUntil ? WIGGLE_X : 1);
    const sway = amp * (Math.sin(now * (1.5 + 0.35 * i) + c.phase) + 0.45 * Math.sin(now * 3.3 + c.phase * 1.7));
    if (now >= c.swingUntil) c.swing *= Math.exp(-dt * 2.5);
    return (c.goal ?? c.lane) + sway + (c.goal == null ? c.swing : 0);
  });
  const pushy = cars.map((c) => c.pushy);
  separate(want, xs, visible, pushy, cars.map((c) => c.z));
  // 3. lò xo + ràng buộc cứng trên vị trí thật
  for (let i = 0; i < n; i++) {
    const c = cars[i];
    const acc = (want[i] - c.z) * K - c.vz * D;
    c.vz += acc * dt;
    c.z += c.vz * dt;
  }
  const real = cars.map((c) => c.z);
  separate(real, xs, visible, pushy, real.slice());
  for (let i = 0; i < n; i++) {
    const c = cars[i];
    if (real[i] !== c.z) {
      c.vz = (real[i] - c.z) / Math.max(dt, 1e-3) * 0.3;
      c.z = real[i];
    }
    const v = Math.max(4, speed);
    c.yaw += (Math.max(-MAX_YAW, Math.min(MAX_YAW, -Math.atan2(c.vz, v))) - c.yaw) * Math.min(1, dt * 8);
    c.roll = Math.max(-0.06, Math.min(0.06, c.vz * 0.03));
  }
}

/**
 * Mọi cặp xe chồng nhau theo chiều dọc phải cách tâm ≥ SAFE. Thứ tự trái → phải giữ theo `order` (vị trí hiện tại — xe không
 * «xuyên» qua nhau); phần đẩy chia theo độ hung (xe hung lùi ít hơn); sau cùng quét trái → phải rồi phải → trái để chắc chắn
 * thoả ràng buộc trong mặt đường (3 xe song song cần 2 × SAFE = 5,9 < 8,6 bề rộng cho tâm xe nên luôn xếp được).
 */
function separate(z: number[], xs: number[], visible: boolean[], pushy: number[], order: number[]): void {
  const n = z.length;
  const ids = Array.from({ length: n }, (_, i) => i).filter((i) => visible[i])
    .sort((a, b) => order[a] - order[b] || a - b);
  const overlap = (a: number, b: number) => Math.abs(xs[a] - xs[b]) < BUS_LEN + 0.5;
  for (let pass = 0; pass < 4; pass++) {  // chia phần đẩy theo độ hung
    for (let p = 0; p < ids.length; p++) {
      for (let q = p + 1; q < ids.length; q++) {
        const a = ids[p];
        const b = ids[q];
        if (!overlap(a, b)) continue;
        const gap = z[b] - z[a];
        if (gap < SAFE) {
          const need = SAFE - gap;
          const wa = 1 - pushy[a] + 0.05;
          const wb = 1 - pushy[b] + 0.05;
          z[a] -= need * wa / (wa + wb);
          z[b] += need * wb / (wa + wb);
        }
      }
    }
  }
  // bảo đảm cứng: quét trái → phải (đẩy sang phải, kẹp mép phải), rồi phải → trái (đẩy sang trái, kẹp mép trái)
  for (const i of ids) z[i] = Math.max(-EDGE, Math.min(EDGE, z[i]));
  for (let p = 0; p < ids.length; p++) {
    for (let q = 0; q < p; q++) {
      if (overlap(ids[q], ids[p])) z[ids[p]] = Math.max(z[ids[p]], z[ids[q]] + SAFE);
    }
  }
  for (let p = ids.length - 1; p >= 0; p--) {
    z[ids[p]] = Math.min(z[ids[p]], EDGE);
    for (let q = ids.length - 1; q > p; q--) {
      if (overlap(ids[q], ids[p])) z[ids[p]] = Math.min(z[ids[p]], z[ids[q]] - SAFE);
    }
  }
}
