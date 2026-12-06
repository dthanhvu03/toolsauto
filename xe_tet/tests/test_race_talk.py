"""Anh Tư bình luận trận đua (PLAN-204 §16.2, T1–T5)."""

import random
import re
import string

from xe_tet.server.game.parser import normalize
from xe_tet.server.game.race_talk import BANNED, GAP, LINES, RULES, Commentator, fixed_lines, names_of
from xe_tet.server.voice import ADMIN, GIFT, LOXE


def talk() -> Commentator:
    return Commentator(random.Random(3))


def drain(c: Commentator, t0: float, t1: float, step: float = 0.1, idle=None) -> list[tuple[float, str, int]]:
    out, t = [], t0
    while t < t1:
        said = c.tick(t, idle)
        if said:
            out.append((t, *said))
        t = round(t + step, 6)
    return out


def test_t1_at_most_one_line_per_gap():
    c = talk()
    for i in range(30):
        c.observe("boost", 0.0, name=f"n{i}", team=["Bắc", "Trung", "Nam"][i % 3], place="Huế")
        c.observe("lion", 0.0, name=f"x{i}", team="Bắc")
    said = drain(c, 0.0, 30.0)
    times = [t for t, _, _ in said]
    assert all(b - a >= GAP - 1e-6 for a, b in zip(times, times[1:]))


def test_t2_finish_always_read_others_expire():
    c = talk()
    c.observe("horn", 0.0, names="A", name="A", team="Bắc")
    c.observe("finish_countdown", 0.0)
    c.observe("finish_win", 0.0, team="miền Nam")
    c.observe("lead_change", 0.0, team="Nam", rival="Bắc", place="Huế")
    said = drain(c, 0.0, 20.0)
    texts = [s for _, s, _ in said]
    assert texts[0] == "Ba. Hai. Một." and texts[1] == "Chúc mừng năm mới bà con miền Nam!"
    assert said[0][2] == ADMIN
    # câu đổi ngôi hạn 5 s, câu còi hạn 4 s: tới lượt (8 s) đã quá hạn → bỏ
    assert len(texts) == 2
    c2 = talk()
    c2.last_said = 0.0
    c2.observe("finish_win", 0.0, team="miền Bắc")
    assert drain(c2, 0.0, 100.0)[0][1].endswith("miền Bắc!")  # không bao giờ hết hạn


def test_t3_horn_throttled_and_names_merged():
    c = talk()
    for i in range(10):
        c.observe("horn", i * 1.0, name=f"h{i}", team="Bắc")
    assert sum(1 for i in c.queue if i.kind == "horn") == 1
    c2 = talk()
    for n in ("Minh Anh", "Hùng", "Lan", "Tú", "Vy"):
        c2.observe("boost", 0.5, name=n, team="Bắc", place="Huế")
    c2.observe("boost", 0.5, name="Khác", team="Nam", place="Cần Thơ")
    assert len(c2.queue) == 2
    first = c2.tick(1.0)[0]
    assert "Minh Anh, Hùng và 3 người nữa" in first
    assert names_of(["A", "B"]) == "A và B"


def test_t3_same_person_block_once_per_window():
    c = talk()
    c.observe("lion", 0.0, name="Tèo", team="Bắc")
    c.observe("toll", 2.0, name="Tèo", team="Bắc")
    assert len(c.queue) == 1
    c.observe("toll", 7.0, name="Tèo", team="Bắc")
    assert len(c.queue) == 2


def test_t4_line_bank_clean_and_complete():
    sample = {"name": "Lan", "names": "Lan", "team": "Bắc", "rival": "Nam", "pct": 42, "place": "Huế"}
    for kind in RULES:
        lines = LINES[kind]
        if kind not in ("finish_countdown", "finish_win"):
            assert len(lines) >= 5, kind
        for text in lines:
            low = text.lower()
            for word in BANNED:
                assert not re.search(rf"(?<!\w){re.escape(word)}", low), (kind, text)
            fields = {f for _, f, _, _ in string.Formatter().parse(text) if f}
            assert fields <= set(sample), (kind, fields)
            filled = text.format(**sample)
            assert "{" not in filled and "}" not in filled
    assert "xin" not in normalize(" ".join(t for lines in LINES.values() for t in lines)).split()
    assert len(fixed_lines()) >= 4 + 15


def test_t5_role_play_once_per_20s_per_person():
    c = talk()
    assert c.role_ok("a", 0.0)
    assert not c.role_ok("a", 19.9)
    assert c.role_ok("b", 5.0)
    assert c.role_ok("a", 20.0)


def test_idle_line_after_silence():
    c = talk()
    idle = {"team": "Trung", "rival": "Nam", "pct": 30, "place": "Gia Lai"}
    said = drain(c, 0.0, 20.0, idle=idle)
    assert said and said[0][2] == LOXE


def test_priority_order():
    c = talk()
    c.observe("horn", 0.0, name="a", team="Bắc")
    c.observe("grand", 0.0, name="Đại gia")
    c.observe("lion", 0.0, name="b", team="Nam")
    order = [p for _, _, p in drain(c, 0.0, 12.0)]
    assert order[:2] == sorted(order[:2]) and order[0] < GIFT
