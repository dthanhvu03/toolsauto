"""Cài đặt từng kênh Buffer (giờ đăng + ngôn ngữ caption) chỉnh trên web, thay cho bảng ghi cứng trong code."""

import json
from datetime import datetime

import pytest

from toolsauto.features.buffer import channel_prefs, keys_ui, slots
from toolsauto.features.buffer.when import ICT
from toolsauto.features.viral_intake.service import caption_language

CHANNELS = [{"id": "c-trump", "name": "Trump Dump"}, {"id": "c-la", "name": "Kênh lạ"},
            {"id": "c-yt", "name": "YouTube: Kênh Shorts"}]


@pytest.fixture
def store(monkeypatch):
    """Cài đặt giả trong bộ nhớ: không đụng DB thật."""
    saved: dict[str, str] = {}

    def get_json(key, default=None, db=None):
        return json.loads(saved[key]) if saved.get(key) else default

    def upsert_setting(db, key, raw_value, updated_by=None):
        saved[key] = raw_value

    monkeypatch.setattr(channel_prefs.runtime_settings, "get_json", get_json)
    monkeypatch.setattr(channel_prefs.runtime_settings, "upsert_setting", upsert_setting)
    monkeypatch.setattr("toolsauto.features.buffer.queue_job._channels", lambda: list(CHANNELS))
    return saved


def _save(channel_id, hours, language="vi"):
    return keys_ui.save_channel_prefs(channel_id, {"hours": hours, "language": language}, db=None)


def _row(channel_id):
    return next(c for c in keys_ui.list_channel_prefs()["channels"] if c["id"] == channel_id)


def test_parse_hours_sorts_dedupes_and_rejects_nonsense():
    assert channel_prefs.parse_hours("18:30, 7:00 11h45;7:00") == [(7, 0), (11, 45), (18, 30)]
    assert channel_prefs.parse_hours("  ") == [] and channel_prefs.parse_hours("9h") == [(9, 0)]
    for bad in ("25:00", "07:61", "sáng", "7"):
        with pytest.raises(ValueError):
            channel_prefs.parse_hours(bad)
    with pytest.raises(ValueError):
        channel_prefs.parse_hours(" ".join(f"{h:02d}:00" for h in range(9)))


def test_defaults_until_admin_sets_them(store):
    assert _row("c-la") == {"id": "c-la", "name": "Kênh lạ", "hours": "09:00, 14:00, 19:00",
                            "default_hours": "09:00, 14:00, 19:00", "custom_hours": False,
                            "language": "vi", "custom_language": False, "link": None, "link_as_code": False}
    trump = _row("c-trump")
    assert trump["hours"] == "07:00, 11:45, 18:30, 20:30" and trump["language"] == "en" and not trump["custom_language"]
    assert caption_language("Trump Dump", "c-trump") == "en" and caption_language("Kênh lạ", "c-la") == "vi"


def test_saved_hours_and_language_drive_scheduling_and_captions(store):
    result = _save("c-la", "21:00, 06:30", "en")
    assert result["ok"] and result["channel"]["hours"] == "06:30, 21:00" and result["channel"]["custom_hours"]
    assert slots.channel_hours("Kênh lạ", "c-la") == [(6, 30), (21, 0)] and slots.daily_limit("Kênh lạ", "c-la") == 2
    assert slots.channel_hours("Kênh lạ") == [(9, 0), (14, 0), (19, 0)]  # không có id: vẫn giờ mặc định
    assert caption_language("Kênh lạ", "c-la") == "en" and caption_language("Kênh lạ", "c-khac") == "vi"
    now = datetime(2026, 12, 24, 5, 0, tzinfo=ICT)
    first, _ = slots.next_free_slot("Kênh lạ", [], now=now, channel_id="c-la")
    second, _ = slots.next_free_slot("Kênh lạ", [first], now=now, channel_id="c-la")
    third, _ = slots.next_free_slot("Kênh lạ", [first, second], now=now, channel_id="c-la")
    stamp = [datetime.fromtimestamp(ts, ICT).strftime("%d %H:%M") for ts in (first, second, third)]
    assert stamp == ["24 06:30", "24 21:00", "25 06:30"]  # đủ 2 bài trong ngày thì sang ngày sau


def test_blank_hours_or_default_values_store_nothing(store):
    _save("c-la", "21:00", "en")
    _save("c-la", "", "vi")  # ô giờ trống + ngôn ngữ mặc định: về mặc định, không để lại dòng riêng
    assert json.loads(store[channel_prefs.KEY]) == {} and _row("c-la")["hours"] == "09:00, 14:00, 19:00"
    _save("c-trump", "07:00, 11:45, 18:30, 20:30", "vi")  # giờ trùng mặc định, chỉ đổi ngôn ngữ
    assert json.loads(store[channel_prefs.KEY]) == {"c-trump": {"language": "vi"}}
    assert caption_language("Trump Dump", "c-trump") == "vi"


def test_bad_input_is_refused_and_keeps_old_value(store):
    _save("c-la", "08:00")
    for hours, language in (("8 giờ", "vi"), ("08:00", "fr")):
        response = _save("c-la", hours, language)
        assert response.status_code == 400
    assert _save("c-khong-co", "08:00").status_code == 404
    assert _save("c-yt", "09:00, 12:00, 20:00").status_code == 400  # Buffer chỉ cho 2 bài YouTube / ngày
    assert _save("c-yt", "12:00, 20:00")["ok"]
    assert slots.channel_hours("Kênh lạ", "c-la") == [(8, 0)]


def test_broken_stored_json_falls_back_to_defaults(store):
    store[channel_prefs.KEY] = json.dumps({"c-la": {"hours": ["bậy"], "language": "xx"}, "c-trump": "hỏng"})
    assert slots.channel_hours("Kênh lạ", "c-la") == [(9, 0), (14, 0), (19, 0)]
    assert caption_language("Kênh lạ", "c-la") == "vi" and caption_language("Trump Dump", "c-trump") == "en"


def test_link_switch_per_channel_keeps_old_value_when_not_sent(store, monkeypatch):
    page = "6adb578c778b240e2f9cde9b"  # Uyển Nhi
    monkeypatch.setattr("toolsauto.features.buffer.queue_job._channels", lambda: [*CHANNELS, {"id": page, "name": "Uyển Nhi"}])
    assert _row(page)["link"] is True and _row("c-la")["link"] is None
    out = keys_ui.save_channel_prefs(page, {"hours": "", "language": "vi", "link": False}, db=None)
    assert out["channel"]["link"] is False and "không gắn link món" in out["message"]
    _save(page, "06:30")  # trang cũ không gửi `link`
    assert _row(page)["link"] is False and _row(page)["hours"] == "06:30"
    keys_ui.save_channel_prefs(page, {"hours": "", "language": "vi", "link": True}, db=None)
    assert json.loads(store[channel_prefs.KEY]) == {}
