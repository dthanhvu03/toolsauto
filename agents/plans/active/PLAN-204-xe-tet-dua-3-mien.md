# PLAN-204 — Xe Tết «Đua 3 Miền»: đặc tả kỹ thuật cho dev

- Executor: dev được giao (Claude Code / Codex). Anh duyệt hướng 06/12; anh yêu cầu viết dạng đặc tả cho dev.
- Thiết kế cho chủ kênh: `xe_tet/docs/GDD-dua-3-mien.md` (bản 3). **Tài liệu này là nguồn chuẩn khi làm code**; GDD và đặc tả lệch nhau thì theo đặc tả và báo lại.
- Status: Chờ bắt đầu. Hạn: bản thử chạy trên 8811 ngày **11/12**, anh live thử 12–13/12, mùa bắt đầu 15/12.

---

## 0. Đọc trước khi làm

| Đọc | Để biết |
|---|---|
| `xe_tet/README.md` §0–§3 | Cách chạy, cổng 8810 / 8811, cấu trúc server ↔ overlay |
| `xe_tet/server/app.py` (`Hub`, `_loop`, `state_message`) | Vòng game 0,1 s, phát state 0,2 s, cách sự kiện đi tới giọng đọc và overlay |
| `xe_tet/server/game/engine.py` `handle()` (dòng ~2245), `Viewer` (~369), `emit/talk/drain` (~627) | Hợp đồng sự kiện vào và ra mà chế độ đua phải giữ |
| `xe_tet/server/tiktok.py` `map_event` | Sự kiện từ TikTok đã được chuẩn hoá thế nào (combo quà đã tách phần tăng) |
| `xe_tet/server/voice.py` `observe`, `offer`, mức ưu tiên `ADMIN, DROPOFF, BOARD, GIFT, LOXE` | Cách đưa câu cho Anh Tư đọc |
| `xe_tet/overlay/src/main.ts`, `scene.ts` (xe `bus` + `rival` của PLAN-152), `art.ts` `class Bus`, `hud.ts` | Overlay nhận state / event ra sao; đã vẽ được 2 xe |

**Luật bắt buộc**
- Chỉ chạy và thử trên **8811**: `XE_TET_PORT=8811 XE_TET_SETTINGS=<scratchpad>/xe_tet_test.json XE_TET_MUSIC_DIR=<scratchpad>/music /home/vu/venv-xetet/bin/python -m xe_tet.server`. **Không restart, không nạp code vào 8810**; muốn nạp thì hỏi anh.
- **Chế độ cũ (`Engine`) giữ nguyên hành vi.** Toàn bộ `xe_tet/tests` hiện có phải vẫn qua.
- Không thêm luật mới vào `engine.py`. Được phép một refactor nhỏ không đổi hành vi (mục 3.3).
- Import đặt đầu file; không gọi mạng trong test.
- Commit chỉ file của plan này.

---

## 1. Phạm vi

**Đợt 1 (làm trong plan này):** chế độ chơi mới `race` chạy song song với chế độ cũ `classic`:
- vòng 3 đội: bến → đua → về đích;
- tim, cổ vũ, quà;
- 7 quyền năng (5 cho xe mình, 2 chặn đối thủ), khiên;
- giữ sát nút, sự kiện Đèo, Nước rút;
- Anh Tư bình luận trận;
- chế độ khi phòng vắng;
- ghi số liệu vòng đua;
- overlay 3 xe trên đường 3 làn, thanh đua, hiệu ứng, đếm ngược giao thừa;
- mục điều khiển trên `/control`.

**Không làm ở đợt 1:** trạm dừng chân giữa trận, cổng làng riêng từng miền, biển «Lối ra [tỉnh]», giao diện bảng tỉnh cả mùa (vẫn ghi số liệu), mô hình 3D đoàn lân (đợt 1 dùng hình 2D).

---

## 2. Thuật ngữ

| Từ | Nghĩa trong code |
|---|---|
| đội / `team` | `"bac" \| "trung" \| "nam"`. Từ `Province.region`: `bac` → bac; `trung`, `taynguyen` → trung; `nam` → nam |
| đội cổ vũ | Người xem chưa có đội (`team is None`) |
| tiến độ / `progress` | % quãng đường về quê của một xe, số thực `0..100` |
| hệ số tốc độ / `mult` | Nhân vào tốc độ nền; `1.0` = tốc độ nền |
| quyền năng / `power` | Hiệu ứng do quà tạo ra (mục 7) |
| xe dẫn | Xe có `progress` lớn nhất (hoà: xe đội có thứ tự `bac, trung, nam` đứng trước) |
| vòng / `round` | Một lượt `BEN → RACE → FINISH` |

---

## 3. Kiến trúc

### 3.1 File

| File | Loại | Nội dung |
|---|---|---|
| `xe_tet/server/game/race.py` | **Mới** | `RaceGame`: luật chơi chế độ đua (máy trạng thái, đội, tốc độ, quyền năng, khiên, sự kiện, snapshot) |
| `xe_tet/server/game/race_talk.py` | **Mới** | `Commentator`: chọn câu bình luận theo diễn biến, hàng đợi ưu tiên, giãn cách; kho câu |
| `xe_tet/server/game/race_routes.py` | **Mới** | Đọc `routes.json` → tên tỉnh theo % cho 3 tuyến |
| `xe_tet/server/game/viewers.py` | **Mới (refactor)** | Phần tạo / nạp `Viewer` dùng chung cho `Engine` và `RaceGame` (mục 3.3) |
| `xe_tet/server/app.py` | Sửa | Chọn chế độ, đổi chế độ giữa chừng, gọi hàm chỉ có ở `Engine` khi đúng chế độ, ghi vòng đua |
| `xe_tet/server/voice.py` | Sửa nhỏ | `observe`: sự kiện `loxe` có trường `prio` thì dùng mức đó |
| `xe_tet/server/settings.py` | Sửa | Khoá cài đặt mới + kiểm tra giá trị (mục 11) |
| `xe_tet/server/live_log.py` | Sửa | Bảng `race_rounds` + lưu kết quả vòng |
| `xe_tet/server/control.html` | Sửa | Mục «Chế độ chơi» (mục 13) |
| `xe_tet/overlay/src/race_world.ts` | **Mới** | Cảnh 3D chế độ đua: 3 xe, đường 3 làn, camera, hiệu ứng quyền năng |
| `xe_tet/overlay/src/race_hud.ts` | **Mới** | Lớp chữ chế độ đua: thanh đua, thẻ quyền năng, dòng luật, đếm ngược, danh sách tên |
| `xe_tet/overlay/src/main.ts`, `types.ts` | Sửa | Chọn world / hud theo `state.mode`; kiểu dữ liệu chế độ đua |
| `xe_tet/overlay/src/sound.ts` | Sửa nhỏ | Tiếng trống lân, barie, đếm ngược (dùng bộ tổng hợp sẵn có) |
| `xe_tet/tests/test_race.py`, `test_race_talk.py`, `test_race_app.py` | **Mới** | Mục 15 |

### 3.2 Hợp đồng giữa `Hub` và game

`Hub` đang gọi các thành viên sau của `self.engine`. `RaceGame` **phải có đủ**; hàm nào không có nghĩa trong chế độ đua thì cài rỗng, ghi chú bên cạnh:

| Thành viên | `RaceGame` |
|---|---|
| `handle(event, now) -> bool` | Mục 6 |
| `tick(now)` | Mục 5, 8, 9 |
| `drain() -> list[dict]` | Sự kiện ra (mục 12.2) |
| `snapshot() -> dict` | Mục 12.1 |
| `money() -> dict` | Cùng khoá với `Engine.money()`, tính từ xu của buổi |
| `take_dirty() -> list[dict]` | Cùng định dạng hàng với `Engine.take_dirty()` |
| `viewers: dict[str, Viewer]`, `phase: str`, `questions`, `featured = None`, `names_pending`, `videos` | Có thuộc tính; `questions` dùng cho hỏi đáp AI như cũ |
| `_today()` | Ngày theo giờ Việt Nam như `Engine` |
| `ai_context(uid)`, `next_question(now, max_age)` | Giữ hỏi đáp AI chạy được (dùng lại logic câu hỏi; tối thiểu: trả về đội, % xe đội, tỉnh sắp tới) |
| `advance_music(...)`, `auto_feature(...)` | Một bài cho cả trận; `auto_feature` không làm gì |
| `network.departure.key` | `Hub._loop` đọc giá trị này. `RaceGame` có `network` (bến hiện tại) để không lỗi |

Trong `Hub._loop`, các dòng chỉ dành cho `Engine` (đổi bến do người xem gọi, `apply_blocks`, `relief_auto`…) bọc trong `if self.mode == "classic"`.

### 3.3 Refactor `viewers.py` (không đổi hành vi)

Chuyển phần thân `Engine.viewer(uid, name)` (tạo `Viewer`, nạp hồ sơ cũ qua `recall`, lưu avatar) thành hàm `get_viewer(viewers, avatars, uid, name, recall, today) -> Viewer` trong `game/viewers.py`. `Engine.viewer` gọi hàm này. `RaceGame` dùng cùng hàm và cùng lớp `Viewer` (import từ `engine.py`, không chép). Chạy toàn bộ `test_engine.py` trước và sau để chứng minh không đổi.

### 3.4 Đổi chế độ

- `settings["mode"]`: `"classic"` (mặc định) hoặc `"race"`.
- `Hub.set_mode(mode)` tạo game mới: `Engine` qua `new_engine()` như cũ, hoặc `RaceGame(now, settings, recall=self.store.load)`.
- **Trước khi đổi:** gọi `flush()` để lưu `take_dirty()` của game cũ. Người xem được nạp lại từ `store` khi tương tác lần kế.
- Đổi từ `/control` thì có hiệu lực ngay. Đổi tự động (mục 10) chỉ diễn ra **ở ranh giới vòng** (khi đang `BEN`).
- `snapshot()["mode"]` báo chế độ cho overlay.

---

## 4. Mô hình dữ liệu (`race.py`)

```python
TEAMS = ("bac", "trung", "nam")
TEAM_LABEL = {"bac": "MIỀN BẮC", "trung": "MIỀN TRUNG", "nam": "MIỀN NAM"}
TEAM_COLOR = {"bac": "#d64545", "trung": "#e8b923", "nam": "#2e9e5b"}
ROUTE_DEST = {"bac": "hanoi", "trung": "hue", "nam": "camau"}   # khoá trong routes.json, bến hcm_miendong

@dataclass
class Effect:                 # quyền năng đang chạy trên một xe
    kind: str                 # "horn" | "boost" | "bao" | "toll" | "lion" | "grand_slow" | "grand_boost"
    mult: float               # nhân vào tốc độ (toll 0.5, lion 0.0, horn 1.5 …)
    until: float              # giờ monotonic hết hiệu lực
    by: str                   # tên người tạo ra (hiện chữ, đọc tên)

@dataclass
class TeamState:
    key: str
    progress: float = 0.0
    members: list[str] = field(default_factory=list)   # uid theo thứ tự lên xe (vòng này)
    effects: list[Effect] = field(default_factory=list)
    shield_until: float = 0.0
    points: Counter = field(default_factory=Counter)   # uid -> điểm góp công vòng này (mục 8.4)
    cheers: deque = field(default_factory=deque)        # (t, uid) cổ vũ 10 s gần nhất
    hearts: deque = field(default_factory=deque)        # (t, uid, count) tim 6 s gần nhất
    xu: int = 0
    banner: str | None = None                           # người «Bao xe» vòng này
    finished_at: float | None = None
    active: bool = True                                 # có người hoạt động (mục 10)

@dataclass
class RoundState:
    no: int
    phase: str                # "BEN" | "RACE" | "FINISH"
    phase_until: float
    race_started: float = 0.0
    deo_until: float = 0.0    # sự kiện Đèo đang chạy tới lúc này (0 = không)
    deo_done: bool = False
    sprint: bool = False      # Nước rút
    winner: str | None = None
    order: list[str] = field(default_factory=list)
```

`Viewer` dùng lại. Chế độ đua dùng thêm:
- `v.province`: tỉnh đang chọn vòng này;
- `v.home`: lưu khi về đích (mục 5.3);
- `v.gift_trip`: xu cộng dồn trong vòng, reset mỗi vòng.

Đội của người xem là `team_of(v)`: theo `v.province` nếu có, nếu không theo `v.home`, nếu không nữa thì `None`.

---

## 5. Máy trạng thái vòng

```
       ┌─────────────── round.no += 1 ◄──────────────────────┐
       ▼                                                      │
   BEN (race_ben_s = 30 s) ──hết giờ──► RACE ──có xe 100 %──► FINISH (race_finish_s = 30 s)
                                         │   hoặc quá race_max_s = 200 s → xe tiến độ cao nhất thắng
                                         └─ tạm dừng (admin): đồng hồ mọi pha đứng, hiệu ứng đứng
```

### 5.1 BEN
- **Vào pha:**
  - reset `TeamState` mỗi đội: `progress = 0`, `effects = []`, `points = {}`, `xu = 0`, `banner = None`, `finished_at = None`;
  - `v.gift_trip = 0` với mọi người xem;
  - `members` giữ lại người đã có đội và còn hoạt động trong 120 s (`v.last_seen`), để khách cũ tự có mặt trên xe vòng mới;
  - phát `race_round{no, teams[], last_result}`.
- **Trong pha:** comment tỉnh thì vào đội (mục 6.1). Quà và tim **có tính**:
  - tim / cổ vũ / xu cộng vào `points` để chọn Trưởng đoàn;
  - quyền năng **chưa chạy**: quà tặng ở bến được xếp hàng và chạy ngay khi xuất bến (giây đầu `RACE`), mỗi đội tối đa 3 quyền năng xếp hàng, còn lại đổi thành tiến độ khởi đầu `+1 % / bậc`, trần `+5 %`.
- **Hết giờ:** quyết định số đội tham gia (mục 10). Chuyển `RACE`, phát `race_start{teams_active}`.

### 5.2 RACE
- Mỗi `tick(now)` với `dt = now - last` (trần 0,5 s): mỗi đội đang tham gia `progress += BASE * mult(team, now) * dt`, chặn trong `[0, 100]`.
- `BASE = 100 / race_base_s` (mặc định `race_base_s = 150`, tức 0,667 %/s).
- **Đèo:** lần đầu xe dẫn qua `40 %` thì `deo_until = now + 20`; phát `race_deo{seconds: 20}`. Chỉ một lần mỗi vòng.
- **Nước rút:** lần đầu xe dẫn qua `80 %` thì `sprint = True`; phát `race_sprint{}`. Kéo tới hết pha.
- **Về đích:** xe đầu tiên đạt `100` thì `winner = team`, `finished_at = now`; phát `race_finish`; chuyển `FINISH`. Các xe còn lại không chạy theo công thức nữa: overlay tự «tua nhanh» về đích trong 4 s; server đặt `order` theo tiến độ lúc đó.
- **An toàn:** `now - race_started >= race_max_s` thì kết thúc, đội tiến độ cao nhất thắng.

### 5.3 FINISH
- **Vào pha:**
  - mọi người trong `members` của đội thắng: `trips += 1`, `home = province`, đánh dấu `dirty`;
  - đội khác: `trips += 1` (vẫn về quê, chỉ là về sau);
  - chọn Trưởng đoàn mỗi đội (mục 8.4);
  - ghi `race_rounds` (mục 14);
  - phát `race_finish{winner, order, captain_by_team, names_by_team}`.
- **Overlay trong 30 s:** 0–4 s xe thắng vào cổng + 2 xe kia tua nhanh; 4–7 s đếm ngược 3-2-1; 7 s pháo hoa + «Chúc mừng năm mới bà con [miền]»; 8–30 s lướt tên đội thắng (6 tên / 3 s), rồi tên nhanh hai đội kia.
- **Hết giờ:** về `BEN`, `round.no += 1`.

### 5.4 Tạm dừng
`paused = True` (từ `/control`, dùng lại lệnh admin `pause`): `tick` không cộng tiến độ, mọi `phase_until`, `Effect.until`, `shield_until`, `deo_until` được dời thêm đúng thời gian dừng khi chạy tiếp.

---

## 6. Xử lý sự kiện vào (`handle`)

Định dạng sự kiện giữ như `Engine.handle`: `{"type", "uid", "name", "avatar", ...}`. Mọi sự kiện:
- `v = get_viewer(...)`, cập nhật `last_seen` (trừ `join` của người chưa có đội);
- cộng `v.comments` / `likes` / `gifts`;
- đánh dấu `dirty` như cũ.

### 6.1 `comment`

Thứ tự xử lý:
1. Câu nhập vai (mục 9.3): khớp thì trả lời, **dừng**.
2. `cmd = parser.parse(text)`; `cmd.kind == "province"` → **vào đội**:
   - `v.province = cmd.province.key`; đội mới khác đội cũ trong cùng vòng: cho đổi **1 lần / vòng**, lần sau phát `race_refused{reason: "switch_once"}`;
   - thêm `uid` vào `members` của đội (bỏ khỏi đội cũ);
   - phát `race_board{name, avatar, team, province, bed}`. `bed` là số giường `1..24` nếu còn, không thì `null` (ghế phụ).
3. `cmd.kind == "stay"` (không về): `v.province = None`, ra khỏi đội, thành đội cổ vũ; phát `race_stay{name}`.
4. **Cổ vũ:** người có đội, câu khớp mẫu cổ vũ (danh sách `CHEER_WORDS` trong `race.py`: `nhanh`, `chay di`, `len`, `go`, `bac oi`, `trung oi`, `nam oi`, `co len`, `toi`…; so trên `parser.normalize`). Mỗi người tối đa 1 lần / 10 s → `cheers.append((now, uid))`, `points[uid] += 2`; phát `race_cheer{name, team}` (gộp: tối đa 1 sự kiện / 1 s mỗi đội, kèm `count`).
5. Câu hỏi: đưa vào `questions` như `Engine` để hỏi đáp AI chạy được.
6. Chat khác: phát `chat{name, text}` **chỉ khi** `moderation.allow_chat(text)`.

### 6.2 `like`
- `count = clamp(event.count, 1, LIKE_MAX)`.
- Người có đội: `hearts.append((now, uid, count))`, `points[uid] += count / 10`.
- Người chưa có đội: không cộng xăng. Cứ mỗi 60 s, lần đầu có tim thì phát `race_hint{name, kind: "pick_team"}` một lần (overlay nhắc «comment tên quê để tiếp xăng cho xe miền mình»).

### 6.3 `gift`
- `xu = max(1, event.diamonds)`; `v.gift_trip += xu`; `team = team_of(v)`.
- Mỗi lần tặng chọn quyền năng theo **xu của lần đó** (combo TikTok đã được `tiktok.py` tách thành từng phần tăng). Gộp: các phần tăng cùng `uid` cách nhau < 3 s được cộng dồn vào `pending_gift[uid]` rồi chốt khi 3 s không có thêm, hoặc khi tổng vượt sang bậc kế.
- **Ngoại lệ:** phần đầu tiên chạy ngay bậc của nó, để người tặng thấy phản hồi tức thì. Phần cộng dồn chỉ tạo quyền năng thêm khi tổng lên bậc cao hơn: chênh bậc thì chạy quyền năng bậc mới.
- **Nước rút:** xu tính gấp đôi khi chọn bậc và khi cộng `points`.
- Áp dụng quyền năng: mục 7.
- `points[uid] += xu * 20` (×2 nếu nước rút), `team.xu += xu`.

### 6.4 `follow` / `share` / `join`
Giữ như `Engine`: phát sự kiện cảm ơn, không ảnh hưởng tốc độ.

---

## 7. Quyền năng

### 7.1 Bảng bậc (mặc định, chỉnh được: `settings["race_tiers"]`)

| Bậc | Xu tối thiểu | `kind` | Đích | Tác dụng | Thời lượng |
|---|---|---|---|---|---|
| 1 | 1 | `horn` (📯 Bóp còi) | đội mình | `mult × 1.5` | 2 s, **cộng dồn**: mỗi lần thêm +2 s, trần 10 s |
| 2 | 5 | `boost` (⚡ Nước tăng lực) | đội mình | `mult × 2.0` | 6 s |
| 3 | 10 | `toll` (🚧 Kẹt trạm thu phí) | **xe dẫn** (mục 7.2) | `mult × 0.5` | 2 s |
| 4 | 30 | `lane` (🛣️ Làn ưu tiên) | đội mình | `progress += 6` ngay, trần `97` | tức thì (overlay làm mượt 1,5 s) |
| 5 | 100 | `bao` (🚌 Bao xe) | đội mình | `mult × 1.8` + `banner = name` cả vòng + chọn nhạc + đọc lời nhắn | 8 s |
| 6 | 300 | `lion` (🦁 Đoàn múa lân) | **xe dẫn** | `mult × 0.0` | 3 s |
| 7 | 1000 | `grand` (🎆 Bao cả đoàn) | cả trận | Cảnh 12 s (mục 7.4); sau đó đội mình `× 2.0` 8 s, mỗi đội khác `× 0.5` 3 s | 12 s + 8 s |

Bậc là bậc **cao nhất có `xu ≥ min`**. Người thuộc đội cổ vũ: quyền năng «đội mình» được áp cho **đội đang thua** (tiến độ thấp nhất); quyền năng chặn vẫn nhắm xe dẫn. Phát `race_assist{name, team}` để overlay ghi «🎁 Minh Anh tiếp sức miền Nam».

### 7.2 Luật chọn mục tiêu cho quyền năng chặn (`toll`, `lion`)
1. `leader` = xe dẫn trong số đội đang tham gia.
2. Người tặng thuộc đúng đội `leader` (đội mình đang dẫn): **không chặn**, đổi thành khiên cho đội mình: `shield_until = max(shield_until, now + 12)`; phát `race_power{kind: "shield", converted_from: kind}`.
3. `leader` đang có khiên (`now < shield_until`): **không chặn**. Quà đổi thành `horn` cho đội người tặng (đội cổ vũ: cho đội đang thua); phát `race_power{kind:"blocked", target: leader}` để overlay hiện khiên loé lên.
4. Còn lại: thêm `Effect` vào `leader`, rồi **khiên tự động** `leader.shield_until = now + 2 + 12` (thời lượng chặn + 12 s).
5. Không bao giờ nhắm xe không dẫn. Một xe tại một thời điểm chỉ chịu **một** hiệu ứng chặn: hiệu ứng chặn mới thay hiệu ứng cũ, lấy `until` lớn hơn.
6. `settings["race_sabotage"] = False` → bậc 3 và 6 đổi thành `boost` cho đội mình.

### 7.3 Tính `mult` của một đội (gọi mỗi tick)

```python
def mult(team, now) -> float:
    if not team.active: return RIVAL_IDLE_MULT                    # 0.8, xe chạy nền (mục 10)
    m_fuel  = 1 + HEART_MAX * share(team, now) * activity(now)   # HEART_MAX = 0.6
    if now < round.deo_until: m_fuel = 1 + 2 * (m_fuel - 1)      # Đèo: phần tim x2
    m_cheer = 1 + min(CHEER_MAX, CHEER_STEP * len(cheers_10s))   # CHEER_STEP = 0.05, CHEER_MAX = 0.2
    m = m_fuel * m_cheer
    m = min(m, NATURAL_CAP)                                      # 2.0: tim + cổ vũ không vượt 2 lần nền
    for e in effects_active(team, now): m *= e.mult              # quyền năng nhân sau trần
    m *= rubber(team)                                            # mục 7.5
    return clamp(m, 0.0, TOTAL_CAP)                              # TOTAL_CAP = 4.0
```

- `share(team)` = tim của đội trong 6 s gần nhất / tổng tim mọi đội đang tham gia trong 6 s. Tim **mỗi người mỗi 6 s tính tối đa `HEART_CAP_PER_USER = 60`**. Không có tim nào thì `share = 0`.
- `activity(now)` = `min(1, tổng tim 6 s / HEART_REF)`, với `HEART_REF = 150`. Phòng ít tim thì xăng tim nhỏ theo, tránh 1 người thả 5 tim mà đội đó thành ×1,6.
- Ghi chú: tính theo **phần của đội** chứ không theo tổng thô để đội đông (miền Nam 41%) không mặc định thắng.

### 7.4 `grand` (Bao cả đoàn)
- Tạm dừng tiến độ cả 3 xe 12 s (cảnh riêng), phát `race_grand{name, team, seconds: 12}`. Overlay dùng lại cảnh chúc Tết 1.000 xu của chế độ cũ (cánh đồng, pháo hoa), chữ «Cả đoàn chúc Tết [tên]».
- Sau 12 s áp `grand_boost` cho đội người tặng và `grand_slow` cho các đội khác (không bị khiên chặn).
- Trong `BEN`: chạy cảnh ngay, phần tốc độ xếp hàng sang đầu `RACE`.
- Một lúc chỉ chạy một cảnh `grand`; cảnh sau xếp hàng.

### 7.5 Giữ sát nút (`rubber`)
Bật bằng `settings["race_rubber"]` (mặc định bật):

```python
gap = p_leader - p_second                                        # giữa hai đội đang tham gia
if team is leader and gap > RUBBER_GAP (15):
    return max(0.75, 1 - 0.02 * (gap - RUBBER_GAP))             # chậm dần, tối đa còn 75 %
if team is not leader and 2 <= p_leader - team.progress <= 10:
    return 1.10                                                  # «bám hút gió»
return 1.0
```

**Không** phát sự kiện, **không** hiện chữ nào nói xe bị làm chậm. Overlay chỉ nhận `progress`.

### 7.6 Gợi ý bậc kế
Sau mỗi quà, phát trong `race_power`: `next_tier: {name, need_xu}`, với `need_xu = min(xu bậc kế) - v.gift_trip`, hoặc `null` nếu đã ở bậc cao nhất.

---

## 8. Điểm, Trưởng đoàn, giường

### 8.1 Giường
24 giường mỗi xe:
- Người vào đội nhận giường trống nhỏ nhất.
- Hết giường thì ghế phụ (`bed = null`), `extra += 1`.
- Người tặng ≥ 30 xu đang ở ghế phụ được đổi lên giường của người không hoạt động lâu nhất (`last_seen` cũ nhất, quá 120 s). Không ai đủ điều kiện thì giữ ghế phụ.

### 8.2 Ai được tính là hoạt động
`now - v.last_seen <= 120`. Mỗi vòng mới bỏ khỏi `members` người không hoạt động.

### 8.3 Điểm góp công
- Tim: `count / 10`.
- Cổ vũ: `2`.
- Xu: `xu * 20` (×2 nếu nước rút).

### 8.4 Trưởng đoàn
Người có `points` cao nhất của đội trong vòng, phải `> 0`. Hoà thì người đạt điểm đó trước. Hiện trên xe ngay khi đổi người dẫn điểm (sự kiện `race_captain{team, name}`, tối đa 1 lần / 5 s mỗi đội) và được đọc đầu tiên khi về đích.

---

## 9. Bình luận (`race_talk.py`)

### 9.1 Cơ chế
- `Commentator.observe(kind, **fields, now)` nhận diễn biến từ `RaceGame`.
- `Commentator.tick(now)` chọn **tối đa 1 câu mỗi `GAP = 4 s`**, phát qua `RaceGame.emit("loxe", text=..., speak=True, prio=...)`.
- Hàng đợi có ưu tiên. Mỗi diễn biến có hạn sống; quá hạn thì bỏ (không đọc chuyện cũ):

| Diễn biến (`kind`) | Ưu tiên (`voice`) | Hạn sống | Gộp |
|---|---|---|---|
| `finish_countdown`, `finish_win` | `ADMIN` (luôn đọc) | — | — |
| `grand` | `DROPOFF` | 10 s | — |
| `lion`, `toll`, `blocked_shield` | `GIFT` | 6 s | Cùng người trong 6 s: 1 câu |
| `bao`, `lane`, `boost` | `GIFT` | 6 s | Nhiều người cùng đội trong 6 s: «Minh Anh, Hùng và 3 người nữa tiếp lửa xe Bắc» |
| `horn` | `LOXE` | 4 s | Gộp mạnh: tối đa 1 câu `horn` / 15 s |
| `lead_change` | `GIFT` | 5 s | Tối đa 1 / 8 s |
| `close_gap` (hai xe đầu cách < 2 %) | `LOXE` | 5 s | Tối đa 1 / 20 s |
| `deo_start`, `sprint_start` | `BOARD` | 5 s | — |
| `board` (người lên xe) | dùng `voice.observe` loại `ticket` sẵn có: phát `ticket{name, province}` để giọng gom tên như cũ | | |
| `idle` (8 s không có câu nào) | `LOXE` | 3 s | Câu tả trận: «Xe Trung đang dẫn, xe Nam bám sát…» |

### 9.2 Kho câu
- Mỗi `kind` có tối thiểu 5 câu, chọn ngẫu nhiên không lặp câu vừa đọc.
- Trường: `{name}`, `{team}` (Bắc / Trung / Nam), `{rival}`, `{pct}`, `{place}` (tỉnh sắp tới).
- Giọng Anh Tư, xưng «bà con», không tục, **không câu nào xin quà** («tặng quà đi», «ai donate»…).
- Có test quét kho câu bằng danh sách từ cấm: `tặng`, `donate`, `quà đi`, `xin`.

### 9.3 Câu nhập vai (trả lời, không cộng điểm)

| Mẫu (sau `normalize`) | Trả lời | Sự kiện |
|---|---|---|
| `say xe`, `mac oi`, `co boc`, `oi qua` | «Bọc nè {name}, ráng chút sắp tới {place} rồi!» | `race_bag{name}` (overlay: túi bóng bay tới giường) |
| `doi nhac`, `tat nhac`, `nhac` + `doi\|tat` | Mở bình chọn 20 s, 3 bài; comment `1`/`2`/`3` | `race_vote{options, seconds}` → `race_vote_end{index}` |
| `bao lau`, `toi chua`, `con xa` | «Xe {team} được {pct} %, sắp tới {place}» (đội của người hỏi; không có đội thì xe dẫn) | `loxe` |
| `bao tai xe`, `bao xe`, `bao nhieu` | Thẻ bảng quyền năng 5 s | `race_tiers_card{}` (tối đa 1 / 30 s) |

Mỗi người tối đa 1 câu trả lời nhập vai / 20 s.

### 9.4 Giọng đọc tạo sẵn
- Khi khởi động chế độ đua, gọi `voice` tạo sẵn các câu không có tên: đếm ngược, «Chúc mừng năm mới bà con miền …» ×3, bắt đầu Đèo, bắt đầu Nước rút, xuất bến. Lưu trong bộ nhớ đệm của `Announcer`.
- `voice.observe` sửa: `loxe` có `prio` thì dùng mức đó, không có thì `LOXE` (hành vi cũ). Câu có tên tạo lúc chạy, giữ `MAX_AGE` như hiện tại.

---

## 10. Phòng vắng

Đánh giá **lúc hết `BEN`** (không đổi giữa trận):

| Điều kiện | Kết quả |
|---|---|
| `≥ 2` đội có người hoạt động | Đua các đội đó. Đội không có ai: `active = False`, xe chạy nền `× 0.8`, không thể thắng, overlay vẽ mờ, không có tên |
| Đúng 1 đội có người | Chạy một xe (`solo = True`): không bình luận vượt / bám, không quyền năng chặn (đổi thành `boost`); về đích vẫn đếm ngược và bắn pháo hoa |
| 0 đội | Vẫn chạy một vòng «xe trống» với đội có tiến độ cao nhất ở vòng trước; overlay hiện dòng gọi «Comment tên quê để lên xe!» |
| `settings["race_auto_fallback"]` và người xem TikTok (`bridge.status["viewers"]`) `< race_min_viewers` (10) trong **2 vòng liền** | `Hub.set_mode("classic")` ở ranh giới vòng, phát `mode_change{mode: "classic", reason: "few_viewers"}` |
| Đang `classic` vì tự đổi, và người xem `≥ race_min_viewers + 5` trong 3 phút liền | Đổi lại `race` khi `Engine` ở `BOARDING` (ranh giới chuyến) |

Tự đổi **chỉ** áp dụng khi chế độ hiện tại là kết quả của lần tự đổi trước. Anh chọn tay chế độ nào trên `/control` thì giữ nguyên chế độ đó.

---

## 11. Cài đặt (`settings.py`: thêm vào `DEFAULTS` và `clean()`)

| Khoá | Mặc định | Kiểm tra |
|---|---|---|
| `mode` | `"classic"` | `classic \| race` |
| `race_ben_s` | 30 | 10–120 |
| `race_base_s` | 150 | 60–300 |
| `race_finish_s` | 30 | 15–60 |
| `race_max_s` | 200 | ≥ `race_base_s` + 20 |
| `race_sabotage` | `true` | bool |
| `race_rubber` | `true` | bool |
| `race_auto_fallback` | `true` | bool |
| `race_min_viewers` | 10 | 0–200 |
| `race_tiers` | `[1, 5, 10, 30, 100, 300, 1000]` | 7 số nguyên tăng dần, phần tử đầu = 1 |

Lưu ở `storage/db/config/xe_tet.json` như các khoá khác. Đổi trên `/control` thì có hiệu lực ngay; riêng `race_ben_s`, `race_base_s`, `race_finish_s` áp dụng từ vòng sau.

---

## 12. Dữ liệu ra overlay

### 12.1 `snapshot()` khi `mode == "race"` (gửi mỗi 0,2 s, `kind: "state"`)

```jsonc
{
  "mode": "race",
  "phase": "RACE",                     // "BEN" | "RACE" | "FINISH"
  "paused": false,
  "phase_left": 87.2,                  // giây còn lại của BEN / FINISH; RACE: null
  "round": 12,
  "solo": false,
  "deo": {"on": true, "left": 11.0},
  "sprint": false,
  "leader": "trung",
  "teams": [
    {
      "key": "bac", "label": "MIỀN BẮC", "color": "#d64545",
      "active": true,
      "progress": 61.4,                // 0..100
      "mult": 1.32,                    // để overlay chỉnh tốc độ bánh, khói (không hiện số)
      "place": "Quảng Ngãi", "next_place": "Quảng Nam",
      "members": 18, "extra": 0,
      "beds": [ {"bed": 1, "name": "Minh Anh", "avatar": "https://…", "province": "Nghệ An", "vip": true}, … ],  // tối đa 24
      "captain": "Minh Anh",
      "banner": null,
      "shield_left": 0.0,
      "effects": [ {"kind": "boost", "left": 3.1, "by": "Hùng"} ],
      "xu": 45
    },
    …                                  // luôn đủ 3 đội theo thứ tự bac, trung, nam
  ],
  "today": {"wins": {"bac": 4, "trung": 6, "nam": 5}, "streak": {"team": "trung", "count": 2}},
  "last_result": {"winner": "nam", "order": ["nam", "bac", "trung"], "captain": "Bé Su"},   // null ở vòng đầu
  "tiers": [ {"min": 1, "kind": "horn", "label": "Bóp còi", "icon": "📯"}, … ],
  "rules": "Comment tên quê → thả tim tiếp xăng cho xe miền mình",
  "music": {"index": 0, "on": true, "since": 0, "pos": 0},
  "control": { … }, "tiktok": { … }    // Hub thêm như hiện tại
}
```

Các khoá của chế độ cũ **không** có trong state chế độ đua. Overlay dựa vào `mode` để chọn cách vẽ.

### 12.2 Sự kiện (`kind: "event"`, trường `type`)

| `type` | Trường | Overlay làm gì |
|---|---|---|
| `race_round` | `no, last_result` | Màn bến: 3 xe đỗ, bảng điểm vòng trước |
| `race_board` | `name, avatar, team, province, bed` | Tên bay vào giường / ghế phụ của xe đội đó; dòng nhỏ «Minh Anh lên xe miền Trung» |
| `race_stay` | `name` | Dòng nhỏ «Minh Anh ở lại thành phố» |
| `race_start` | `teams_active` | Đèn xuất phát, còi, 3 xe lăn bánh |
| `race_cheer` | `team, name, count` | Tên bay ngang xe đội đó |
| `race_power` | `power, team, target?, name, avatar, xu, seconds, converted_from?, next_tier` | Mục 12.3 |
| `race_assist` | `name, team` | «🎁 {name} tiếp sức miền {team}» |
| `race_captain` | `team, name` | Vương miện trên nóc xe, tên Trưởng đoàn |
| `race_deo` | `seconds` | Đường dốc / hầm, chữ «⛰️ LÊN ĐÈO · TIM X2» |
| `race_sprint` | — | Khung vàng, «🏁 NƯỚC RÚT · QUÀ X2» |
| `race_grand` | `name, team, seconds` | Cảnh chúc Tết 1.000 xu |
| `race_finish` | `winner, order, captain_by_team, names_by_team` | Mục 5.3 |
| `race_hint` | `name, hint` | Nhắc chọn đội |
| `race_refused` | `name, reason` | Dòng nhỏ «Mỗi vòng đổi đội một lần thôi nha» |
| `race_bag`, `race_vote`, `race_vote_end`, `race_tiers_card` | xem mục 9.3 | |
| `ticket` | `name, province` | (Chỉ để giọng đọc gom tên lên xe; overlay chế độ đua bỏ qua) |
| `loxe` | `text, speak, prio` | Bong bóng Anh Tư (dùng lại) |
| `mode_change` | `mode, reason` | Đổi world / hud |

### 12.3 Hiệu ứng quyền năng trên overlay

| `kind` | Hình (đợt 1) | Tiếng |
|---|---|---|
| `horn` | Chữ «📯 {name}» bật trên nóc xe 2 s | Còi (có sẵn) |
| `boost` | Lửa cam ở ống xả (dùng hạt khói của `effects.ts`, đổi màu), chữ «⚡ {name}» | Gầm máy |
| `lane` | Xe chuyển sang làn trống phóng vụt lên 1,5 s, vệt sáng | Vút |
| `bao` | Băng rôn «Xe Tết của {name}» (dùng `Bus.setBanner`) + thẻ lời nhắn 5 s nếu có | Kèn |
| `toll` | Barie trạm thu phí (khung + thanh đỏ trắng) hạ xuống trước xe mục tiêu 2 s; chữ «🚧 {name} chặn xe {target}» | Tiếng «bíp» barie |
| `lion` | Hình đoàn lân 2D (CSS2D, sprite PNG trong `overlay/public/race/`) nhảy trước đầu xe mục tiêu 3 s + bao lì xì bay lên; chữ «🦁 {name} cho lân chặn xe {target}» | Trống lân (tổng hợp trong `sound.ts`) |
| `shield` | Bong bóng trong mờ màu đội quanh xe, nhấp nháy lúc còn 2 s | Tiếng «ting» |
| `blocked` | Khiên loé sáng, chữ «🛡️ Xe {target} có khiên!» | — |
| `grand` | Cảnh chúc Tết 1.000 xu (dùng lại) | Pháo hoa |

Thẻ quyền năng: tối đa 2 thẻ cùng lúc trên màn hình, thẻ mới đẩy thẻ cũ; quà ≥ 100 xu có thẻ to hơn và giữ 4 s. Dưới thẻ có dòng «🎯 thêm {need_xu} xu → {next_tier}».

---

## 13. Overlay chế độ đua (`race_world.ts`, `race_hud.ts`)

### 13.1 Cảnh
- **Đường:** cao tốc 3 làn, dùng lại `road.ts` (mặt đường, vạch, trụ, cột cây số) với tham số số làn = 3. Cảnh bên đường trung tính, cờ / câu đối / cây đào mai lác đác; không đổi theo vùng ở đợt 1.
- **Xe:** 3 đối tượng `Bus` từ `art.ts`, đặt làn trái → phải theo thứ tự `bac, trung, nam` cố định (người xem nhớ «xe đỏ bên trái»), sơn màu đội (thân xe + đèn LED đầu xe ghi «XE TẾT MIỀN …»). Xe đội không tham gia: độ mờ 0,4.
- **Vị trí dọc đường:**
  - `z_i = (progress_i - progress_leader) × METERS_PER_PCT` (`METERS_PER_PCT = 4`), chặn `≥ -60 m`.
  - Bị chặn quá 60 m thì xe đứng ở `-60 m` và hiện mũi tên «↓ còn cách X %» trên nóc.
  - Lấy `progress` server nội suy giữa hai state (0,2 s), để xe không giật.
- **Camera:** sau lưng, lệch trái, nhìn chéo 3 làn. Khoảng cách tự co giãn sao cho cả 3 xe nằm trong khung (giữa `z` nhỏ nhất và lớn nhất). Chuyển mượt (lerp 0,8 s). Không có chế độ trong xe ở đợt 1.
- **Hiệu năng:** 3 xe dùng chung geometry / vật liệu (clone). Chất lượng «Thấp» tắt bóng. Mục tiêu ≥ 30 khung hình/giây trên GTX 1650 khi bật chất lượng Thấp.

### 13.2 Lớp chữ (vùng an toàn)
- **Thanh đua:** trên cùng, cao 6–14% màn hình, 3 dải màu với icon xe ở vị trí `%`. Dưới mỗi icon có tên tỉnh sắp tới; xe dẫn có 👑; số người `👥 18` ở đầu dải. **Không hiện km, không hiện `mult`.**
- **Dòng luật:** ngay dưới thanh đua, cố định: `rules`. Ở pha `BEN` có thêm đồng hồ «Xuất bến sau 0:18».
- **Thẻ quyền năng / thông báo:** vùng 30–55% chiều cao, lề trái 4%, rộng tối đa 70%. Không đặt chữ quan trọng vào vùng TikTok che (khung 1080×1920, ước lượng ghi ở đầu `overlay/src/style.css` và `e2e/ux_scenarios.py` `TIKTOK_MASK`): thanh trên y 0–150, khung comment x 0–720 × y 1240–1760, thanh dưới y ≥ 1780. Toast tối đa 2 cái cùng lúc (`MAX_TOASTS = 2` trong `hud.ts`). Kiểm bằng `OVERLAP` trong `e2e/ux_scenarios.py`: thêm selector của `race_hud` vào danh sách, không phần tử quan trọng nào chồng vùng che.
- **Đếm ngược giao thừa:** chữ số to giữa màn hình, rồi «CHÚC MỪNG NĂM MỚI / BÀ CON MIỀN …».
- **Danh sách tên khi về đích:** dùng lại cách lật trang của chế độ cũ (6 tên / 3 s), có avatar.

### 13.3 `main.ts`
Khi state đầu tiên có `mode`, khởi tạo world / hud tương ứng. `mode` đổi thì huỷ (dispose geometry, texture) bộ cũ và tạo bộ mới. Sự kiện gửi tới bộ đang hoạt động.

---

## 14. Số liệu

- `LiveLog.update(..., phase, ...)`: chế độ đua truyền `phase` là `RACE_BEN` / `RACE` / `RACE_FINISH`, để `live_phases` tách được hai chế độ.
- Bảng mới `race_rounds` (tạo trong `LiveStore.__init__`, `CREATE TABLE IF NOT EXISTS`):

```sql
CREATE TABLE IF NOT EXISTS race_rounds (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  session_id INTEGER,             -- buổi live hiện tại (NULL nếu chưa nối TikTok)
  round INTEGER, started REAL, ended REAL, race_seconds REAL,
  winner TEXT, order_json TEXT, solo INTEGER,
  members_json TEXT,              -- {"bac": 18, "trung": 9, "nam": 22}
  xu_json TEXT,                   -- xu mỗi đội
  powers_json TEXT,               -- {"horn": 31, "toll": 2, "lion": 0, "shield": 1, ...}
  final_gap REAL,                 -- % giữa xe nhất và nhì lúc về đích
  lead_changes INTEGER,
  captain_json TEXT
);
```

- Ghi ở pha `FINISH` qua `Hub.flush()` (luồng riêng như ghi `live_minutes`).
- Trang báo cáo live (`/report`) thêm một bảng: tỉ lệ thắng theo miền, khoảng cách trung bình lúc về đích, số lần đổi người dẫn, xu theo quyền năng.

---

## 15. `/control`: mục «🏁 Chế độ chơi»

- Chọn chế độ: `Cổ điển (một xe về quê)` / `Đua 3 miền`. Kèm chữ nhỏ: chế độ đang chạy, có phải do tự đổi không.
- Các ô số và công tắc của mục 11.
- Bảng 7 mốc xu (chỉnh được), nút «Khôi phục mặc định».
- Nút: `Xuất bến ngay` (BEN → RACE), `Kết thúc vòng` (→ FINISH, xe dẫn thắng), `Vòng mới` (→ BEN).
- **Thử quà:** chọn đội + số xu, gửi qua `POST /api/event` như sự kiện thử hiện có (người thử tên «Thử»). Đang nối TikTok thì khoá như giả lập.
- Thông tin: vòng hiện tại, tiến độ 3 xe, tỉ lệ thắng hôm nay.

---

## 16. Kiểm thử

Chạy: `/home/vu/venv-xetet/bin/python -m pytest xe_tet/tests -q`. Toàn bộ test cũ phải qua. Test mới dùng đồng hồ giả (`now` truyền vào), không ngủ, không mạng.

### 16.1 `test_race.py`

| ID | Kiểm tra |
|---|---|
| R1 | Comment «Nghệ An» / «na» / «37» → đội `trung`; «Hà Nội» → `bac`; «Đắk Lắk» → `trung`; «Cà Mau» → `nam` |
| R2 | Đổi đội lần 2 trong cùng vòng bị từ chối (`race_refused`); vòng sau đổi được |
| R3 | Không ai tương tác: vòng kết thúc ở `race_base_s ± 1 s`, có đúng 1 xe thắng |
| R4 | `progress` luôn trong `[0, 100]`; `lane` không đẩy quá 97 |
| R5 | Đội A có 10 người, đội B có 1 người; cả hai thả 60 tim / 6 s mỗi người → `share` của A **không** vượt quá phần do trần mỗi người cho phép; thả tim lớn hơn trần không tăng thêm |
| R6 | `toll` / `lion` chỉ nhắm xe dẫn; người của đội đang dẫn tặng → thành khiên 12 s cho đội mình, không chặn ai |
| R7 | Xe vừa bị chặn có khiên tự động; chặn tiếp trong khiên → thành `horn` cho đội người tặng, phát `blocked` |
| R8 | Đội cổ vũ tặng 5 xu → `boost` cho đội có tiến độ thấp nhất |
| R9 | Mỗi bậc 1..7 tạo đúng `kind`, `mult`, thời lượng; `horn` cộng dồn tới trần 10 s |
| R10 | Nước rút: 5 xu → chọn bậc như 10 xu; `points` ×2 |
| R11 | Combo: 5 phần tăng 1 xu trong 2 s → 1 `horn` ngay + `boost` khi tổng đạt 5; không chạy 5 `horn` riêng |
| R12 | Quà ở `BEN` xếp hàng, chạy ở giây đầu `RACE`; quá 3 quyền năng → đổi thành tiến độ khởi đầu, trần +5 % |
| R13 | Tạm dừng 30 s: tiến độ đứng, mọi `until` dời 30 s |
| R14 | Phòng vắng: 1 đội → `solo`, quyền năng chặn đổi thành `boost`; 2 đội → đội thứ ba `active = False`, không thể thắng |
| R15 | Tự đổi về `classic` khi `< race_min_viewers` 2 vòng liền và chỉ ở `BEN`; anh chọn tay `race` thì không tự đổi |
| R16 | `FINISH`: `trips += 1` mọi người trong đội, `home` = tỉnh với đội thắng; `take_dirty()` trả đúng hàng |
| R17 | Trưởng đoàn đúng người có điểm cao nhất; hoà → người đạt trước |
| R18 | **Không pha nào chờ quà vô hạn:** mọi trạng thái đều có `until` hữu hạn; fuzz 30 lượt × 20.000 bước ngẫu nhiên (comment / tim / quà / tạm dừng / đổi cài đặt) không vi phạm R4, R6, R7, luôn tiến tới `FINISH` trong `race_max_s` |
| R19 | **Cân bằng:** mô phỏng 500 vòng, người xem Nam 41 / Bắc 27 / Trung 32 %, tim theo phân phối trong `live_minutes` tháng 11 (lấy mẫu cố định đưa vào fixture), quà ngẫu nhiên 1 % người; miền thắng nhiều nhất ≤ 45 %, khoảng cách lúc về đích trung vị ≤ 8 % |
| R20 | `snapshot()` đúng schema mục 12.1 (kiểm khoá và kiểu) |

### 16.2 `test_race_talk.py`
- **T1:** tối đa 1 câu / 4 s.
- **T2:** `finish_*` luôn đọc, các câu khác quá hạn thì bỏ.
- **T3:** gộp `horn` (≤ 1 / 15 s) và gộp tên khi nhiều người cùng đội.
- **T4:** kho câu không có từ cấm (mục 9.2), mỗi `kind` ≥ 5 câu, mọi trường `{...}` đều được điền.
- **T5:** câu nhập vai mỗi người ≤ 1 / 20 s.

### 16.3 `test_race_app.py`
- **A1:** `Hub` chạy được ở cả hai chế độ, `set_mode` giữa chừng không lỗi, `flush()` được gọi trước khi đổi.
- **A2:** `voice.observe` với `prio` đúng mức; không có `prio` thì vẫn `LOXE`.
- **A3:** `settings.clean` từ chối giá trị ngoài khoảng, giữ mặc định.
- **A4:** `race_rounds` ghi đúng một hàng mỗi vòng.

### 16.4 Trình duyệt (8811)
Script mới `xe_tet/e2e/race_scenarios.py` (Playwright, theo kiểu `ux_scenarios.py`):
- Chụp các pha: bến, xuất bến, đua thường, đèo, nước rút, mỗi quyền năng 1 ảnh, khiên, về đích, đếm ngược, danh sách tên.
- Phòng giả lập 10 / 50 / 300 người (`sim_rate`).
- Đếm lỗi JS = 0.
- Đo khung hình bằng `?fps=1` ở chất lượng Cao và Thấp.
- Ghi ảnh và số liệu vào scratchpad; dán đường dẫn vào mục Proof.

---

## 17. Công việc và thứ tự

| # | Việc | Phụ thuộc | Ngày | Xong khi |
|---|---|---|---|---|
| W1 | Refactor `viewers.py` | — | 07/12 | `test_engine.py` qua trước và sau |
| W2 | `race.py`: mục 4–8, 10 | W1 | 07–08/12 | R1–R18, R20 qua |
| W3 | Cân bằng (R19) + chỉnh hằng số | W2 | 08/12 | R19 qua; ghi hằng số chốt vào Proof |
| W4 | `race_talk.py` + kho câu + `voice.observe` `prio` + tạo sẵn giọng | W2 | 08/12 | T1–T5, A2 qua |
| W5 | `app.py` chọn / đổi chế độ, `settings.py`, `live_log.py` | W2 | 08/12 | A1, A3, A4 qua |
| W6 | `/control` mục chế độ chơi | W5 | 09/12 | Đổi chế độ và các nút chạy được trên 8811 |
| W7 | Overlay: `types.ts`, `main.ts`, `race_world.ts` (3 xe, đường 3 làn, camera) | W5 | 09–10/12 | Ảnh 8811: 3 xe vượt nhau, 0 lỗi JS |
| W8 | Overlay: `race_hud.ts`, hiệu ứng quyền năng, đếm ngược, danh sách tên, `sound.ts` | W7 | 10/12 | Ảnh 8811 đủ mục 16.4 |
| W9 | E2E + đo khung hình | W8 | 11/12 | ≥ 30 khung hình/giây chất lượng Thấp; 0 lỗi JS |
| W10 | Viết README mục «Chế độ đua», hướng dẫn `/control`; cập nhật `current-status.md` | W9 | 11/12 | Anh đọc được cách bật |
| — | **Anh live thử** (anh tự bật chế độ trên 8810 sau khi dev hỏi và anh đồng ý nạp code) | W10 | 12–13/12 | Có ≥ 1 buổi `race_rounds` |
| W11 | Chỉnh hằng số / mốc quà theo số liệu buổi thử | buổi thử | 14/12 | Anh chốt chế độ chạy mùa |

---

## 18. Hằng số khởi điểm (chỉnh ở W3 / W11, ghi lại giá trị chốt)

| Hằng | Giá trị |
|---|---|
| `HEART_MAX` | 0.6 |
| `HEART_REF` (tim / 6 s) | 150 |
| `HEART_CAP_PER_USER` (tim / 6 s) | 60 |
| `CHEER_STEP`, `CHEER_MAX`, khoảng cổ vũ mỗi người | 0.05, 0.2, 10 s |
| `NATURAL_CAP`, `TOTAL_CAP` | 2.0, 4.0 |
| `RUBBER_GAP`, hệ số giảm, sàn, hút gió | 15 %, 0.02 / %, 0.75, ×1.10 khi sau 2–10 % |
| `SHIELD_S` | 12 |
| Đèo: ngưỡng, thời lượng | xe dẫn 40 %, 20 s |
| Nước rút: ngưỡng | xe dẫn 80 % |
| `RIVAL_IDLE_MULT` | 0.8 |
| `ACTIVE_S` | 120 |
| `METERS_PER_PCT`, khoảng lùi tối đa | 4 m, 60 m |

## 19. Proof

*(dev điền khi làm: lệnh test + kết quả, giá trị hằng số chốt sau R19, ảnh 8811, số khung hình đo được, đường dẫn số liệu buổi thử)*

### 19.1 Kết quả W1–W10 (Claude Code, 06/12/2026 — chỉ chạy trên máy chủ thử 8811, 8810 không đụng)

| Việc | Lệnh / bằng chứng | Kết quả |
|---|---|---|
| Toàn bộ test | `/home/vu/venv-xetet/bin/python -m pytest xe_tet/tests -q` | **279 passed** (72 s) |
| R1–R20, T1–T5, A1–A4, R15 | `pytest xe_tet/tests/test_race*.py` | 60 passed |
| Fuzz đầy đủ | `XE_TET_FUZZ_STEPS=20000 pytest xe_tet/tests/test_race.py -k fuzz` | passed (270 s) |
| R19 cân bằng 500 vòng | `XE_TET_BALANCE_ROUNDS=500 pytest … -k r19` | Bắc 29 % · Trung 33 % · Nam 38 % (≤ 45 %), khoảng cách về đích trung vị 0,94 % (≤ 8 %) |
| E2E chế độ đua | `venv/bin/python -I xe_tet/e2e/race_scenarios.py <ảnh>` | 0 lỗi JS; 0 phần tử chữ nằm trong vùng TikTok che; thấy đủ «XUẤT BẾN», «ĐẠI GIA», về đích → đếm ngược 3/2/1 ở 4,0 / 5,0 / 6,0 s → chúc mừng + lật tên ở 7,0 s |
| E2E chế độ cổ điển (kiểm `main.ts` không làm hỏng) | `ux_scenarios.py` (thêm 1 dòng mở mục gập trên /control — ở HEAD script đã hỏng vì mục «gửi thử» gập sẵn) | control + ảnh 01–03 overlay cổ điển dựng đúng; ảnh 04 (trong xe đủ 24 giường) quá 120 s vì vẽ bằng CPU — chưa chụp được |
| Khung hình (máy live của anh) | `?fps=1` | **30 khung/s** (đạt) — anh đo 07/12. Máy thử không có GPU (swiftshader, CPU): 2–14 khung/s — **không dùng để kết luận**; mục tiêu ≥ 30 khung/s chất lượng Thấp phải đo trên máy live của anh |

**Hằng số chốt sau R19 (W3):** thêm `SIZE_EXP = 0.75` (xăng chia theo số người hoạt động của đội ^ 0,75) và `CHEER_REF_TEAM = 5` (cổ vũ chuẩn hoá theo đội 5 người) — không có hai hằng này Nam thắng 54–60 % vì đông người. Các hằng mục 18 giữ nguyên.

**Lệch so với đặc tả (đã quyết khi làm):**
1. `Viewer` chuyển hẳn sang `viewers.py` (engine.py import lại) để tránh import vòng.
2. Sự kiện `race_power` / `race_hint` dùng trường `power` / `hint` thay cho `kind`: Hub ghi đè `kind` = "event" khi phát cho overlay (bảng 12.2 đã sửa).
3. Người vào đội chưa tham gia giữa trận thì đội đó được bật luôn (không chờ vòng sau).
4. `mode_locked`: anh chọn tay chế độ nào thì không tự đổi; bật lại «tự đổi khi vắng» là thôi giữ.
5. Overlay đổi chế độ bằng tải lại trang (cảnh cổ điển không có hàm huỷ) — state lấy lại từ server, không mất gì.
6. Đoàn lân vẽ bằng emoji 🦁 (nhãn CSS2D nhảy) thay cho ảnh PNG.
8. Sau buổi anh xem 07/12 (30 khung/s đạt; «bị che nhiều quá»): `METERS_PER_PCT` 4 → 1,6, lùi tối đa 60 → 24 (xe dẫn không chạy khuất sau thẻ); đèo / đại gia báo trên dòng luật thay vì giữa màn; thẻ thông báo gọn ở y 540–770; nhãn trên nóc xe chỉ còn biểu tượng.
9. Anh yêu cầu 07/12 «lạng lách đánh võng» + «/control khó hiểu, chưa linh hoạt»:
   - `overlay/src/race_weave.ts` (mới): xe võng trong làn, tăng tốc thì võng mạnh, quà tăng tốc / còi thì đánh võng, đuổi sát thì lách ra mép, vượt xong thì tạt đầu; ràng buộc cứng không đè nhau / không ra khỏi đường. Mô phỏng 200 trận × 2 phút: khoảng tâm nhỏ nhất khi song song 2,96 (xe rộng 2,56), mép ngoài ≤ 5,58 (lề 5,8).
   - Nút Camera chạy trong chế độ đua: Đuổi theo / Trên cao / Ngang hông / Cận xe dẫn + Gần / Xa. Băng rôn /control hiện trên màn đua.
   - `/control` mục đua làm lại: «Trận đang diễn ra» (một nút chính đổi theo pha, thẻ 3 đội bằng lời, thử quà bằng 7 nút biểu tượng dưới mỗi xe, câu mẫu cho Anh Tư, màn hình đua), «Cài đặt vòng đua» gập sẵn có giải thích từng dòng + 3 mẫu nhanh. Mục Hành khách / Camera cổ điển / Bảng quảng cáo / Thời gian chuyến xe ẩn khi đua. Kiểm bằng trình duyệt thật: 0 lỗi JS, điện thoại không cuộn ngang; pytest 279 passed.
10. Anh 07/12 «hiện tên xe như các xe khách, ai tặng quà làm chủ xe» + «tặng quà để tạt đầu, lấn làn, chuyển làn, giành làn»:
   - Server `race.py`: chủ xe = người tặng nhiều xu nhất cho đội trong buổi (giữ qua các vòng; tặng *vượt* mới giành), sự kiện `race_owner{team, name, xu, prev, bus}`, snapshot đội thêm `owner`, `owner_xu`, `bus_name` («Nhà xe <tên>» hoặc mặc định Xe Bánh Chưng / Xe Cành Mai / Xe Mứt Dừa — không dùng tên nhà xe thật). Anh Tư có 5 câu «owner». Test `test_bus_owner_takeover_and_name`.
   - Overlay: LED đầu xe + nhãn nóc xe + thẻ thông báo gọi xe bằng tên nhà xe; Bắc / Trung / Nam chỉ còn ở thanh đua và lời chúc về đích. `/control` thẻ đội hiện tên xe + chủ xe.
   - `race_weave.ts`: quà → pha xử lý: ⚡ lấn làn, 🛣️ chuyển làn sang làn xe dẫn, 🚌 giành làn giữa, 🚧/🦁 tạt đầu xe dẫn, 🎆 giành làn giữa 12 s; xe có quà «hung» hơn, ép xe kia dạt ra. Ràng buộc cứng giải chính xác (quét trái → phải, phải → trái). Mô phỏng 300 trận, quà dày gấp nhiều lần thật: khoảng tâm nhỏ nhất khi song song 2,96 (xe rộng 2,56), không ra khỏi đường.
   - Màn live tự tải lại khi anh build bản mới (kiểm tên file script mỗi 30 s) — trước đó anh build mà màn chưa tải lại nên nút Camera tưởng không ăn.
   - pytest 280 passed.
7. Thử overlay mới bằng `XE_TET_OVERLAY_DIST` (build vào thư mục tạm) — chưa build `overlay/dist` của 8810.

**Chưa làm:** nạp code vào 8810 + build `overlay/dist` (chờ anh đồng ý), đo khung hình trên máy live, buổi live thử (`race_rounds` thật), W11.

