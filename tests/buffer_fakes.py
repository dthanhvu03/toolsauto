"""Tài khoản Buffer giả cho test (PLAN-261).

Trước đó nhiều test Buffer ngầm đọc 3 khoá trong .env và 8 kênh BUFFER_CHANNELS của DB thật; conftest nay làm rỗng
khoá thật và tách DB. Mã / tên kênh đầu giữ như các test đang kiểm. Khoá là chuỗi giả; mạng ra ngoài bị conftest chặn.
"""
from __future__ import annotations

FAKE_KEYS = ["AnD91-fake-cluster-key-one-ABTm", "fake-cluster-key-two-0002", "fake-cluster-key-three-0003"]
FAKE_CHANNELS = [
    {"id": "6ad724e7778b240e2f66d1f9", "name": "Uyển Nhi", "service": "facebook"},
    {"id": "fakech000000000000000002", "name": "Kênh mẫu 2", "service": "facebook"},
    {"id": "fakech000000000000000003", "name": "Kênh mẫu 3", "service": "facebook"},
    {"id": "fakech000000000000000004", "name": "Kênh mẫu 4", "service": "facebook"},
    {"id": "fakech000000000000000005", "name": "Kênh mẫu 5", "service": "tiktok"},
    {"id": "fakech000000000000000006", "name": "Kênh mẫu 6", "service": "facebook"},
    {"id": "fakech000000000000000007", "name": "Kênh mẫu 7", "service": "facebook"},
    {"id": "fakech000000000000000008", "name": "Kênh mẫu 8", "service": "facebook"},
]


def use_fake_buffer_accounts(monkeypatch) -> None:
    """3 khoá giả qua BUFFER_API_KEYS, 8 kênh giả qua runtime setting BUFFER_CHANNELS."""
    from toolsauto.core import settings as runtime_settings

    monkeypatch.setenv("BUFFER_API_KEYS", ",".join(FAKE_KEYS))
    real_get_json = runtime_settings.get_json
    monkeypatch.setattr(
        runtime_settings, "get_json",
        lambda key, *a, **kw: list(FAKE_CHANNELS) if key == "BUFFER_CHANNELS" else real_get_json(key, *a, **kw),
    )
