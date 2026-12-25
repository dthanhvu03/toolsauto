"""/api/site/video/<số> và bộ đếm người vào từ video."""
from __future__ import annotations

import json
import os

from fastapi.testclient import TestClient

from store.site.videos import VideoSource, count_key, video_json
from tests.test_store_site_deals import _client

ROW = {"id": 10, "at": 1_798_200_000, "source": "facebook", "page": "hoa-le-day", "way": "caption", "tiktok": None,
       "shopee": {"name": "Quần Jean", "image": "https://i", "price": 200_000, "rate_bps": 1000, "link": "https://s", "page": "https://shopee.vn/product/1/2"}}
SITE = {"Host": "chondogiadung.id.vn", "Origin": "https://chondogiadung.id.vn"}


def test_nguon_doc_lai_khi_file_doi_va_giu_ban_cu_khi_hong(tmp_path):
    path = tmp_path / "v.json"
    source = VideoSource(path)
    assert source.get(10) is None
    path.write_text(json.dumps({"videos": {"10": ROW}}))
    assert source.get(10)["id"] == 10
    path.write_text("hong")
    os.utime(path, (1, 1))
    assert source.get(10)["id"] == 10


def test_json_thieu_gia_hay_chinh_sach_thi_hoan_bang_0():
    data = video_json({**ROW, "tiktok": {"name": "Quần", "link": "https://t", "product_id": "17", "price": None, "rate_bps": None}}, None)
    assert data["shopee"]["price"] == 200_000 and data["shopee"]["cashback"] == 0
    assert data["tiktok"]["price"] == 0 and data["tiktok"]["product_id"] == "17"
    assert data["checked"].endswith("+07:00")


def test_dem_nguoi_vao(tmp_path, monkeypatch):
    path = tmp_path / "v.json"
    path.write_text(json.dumps({"videos": {"10": ROW}}))
    monkeypatch.setattr("store.api_server.VideoSource", lambda _p: VideoSource(path))
    app = _client(tmp_path, tmp_path / "khong-co.sqlite").app
    web, repo_state = TestClient(app), {}
    monkeypatch.setattr("store.db.StoreRepository.bump_state", lambda self, key: repo_state.update({key: repo_state.get(key, 0) + 1}))
    assert web.get("/api/site/video/10").json()["shopee"]["name"] == "Quần Jean"
    assert web.get("/api/site/video/11").status_code == 404
    for body in ({"so": 10, "viec": "xem"}, {"so": 10, "viec": "xem"}, {"so": 10, "viec": "mua"}):
        assert web.post("/video-dem", json=body, headers=SITE).status_code == 200
    for bad in ({"so": 11, "viec": "xem"}, {"so": 10, "viec": "xoa"}, {"so": "10", "viec": "xem"}, []):
        assert web.post("/video-dem", json=bad, headers=SITE).status_code == 400
    assert web.post("/video-dem", json={"so": 10, "viec": "xem"}, headers={"Host": SITE["Host"], "Origin": "https://x.vn"}).status_code == 403
    assert repo_state == {count_key(10, "xem"): 2, count_key(10, "mua"): 1}


def test_bump_state(tmp_path):
    from store.db import StoreRepository

    repo = StoreRepository(str(tmp_path / "s.sqlite"))
    repo.migrate()
    repo.bump_state("vid:1:xem:20261225")
    repo.bump_state("vid:1:xem:20261225")
    assert repo.get_state("vid:1:xem:20261225") == "2"
