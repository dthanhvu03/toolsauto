"""Thư mục cho Muse (PLAN-222): liên kết cứng, caption .txt, video đã lấy không đưa lại."""
from __future__ import annotations

import json
import os

import pytest
from fastapi.testclient import TestClient

import toolsauto.config as config
from toolsauto.features.buffer import muse_folder
from toolsauto.features.buffer.media import media_sig
from toolsauto.features.buffer.muse_feed import done_sig


@pytest.fixture
def box(tmp_path, monkeypatch):
    monkeypatch.setattr(muse_folder, "MUSE_DIR", tmp_path / "muse")
    monkeypatch.setattr(muse_folder, "STATE_FILE", tmp_path / "cfg" / "muse.json")
    items = []
    for mid in (8, 7):
        src = tmp_path / f"viral_{mid}_a_reup.mp4"
        src.write_bytes(b"v%d" % mid)
        items.append({"id": mid, "caption": "Đồ đẹp\n#viral", "path": str(src)})

    def fake_ready(db, limit=50, exclude=None):
        return [i for i in items if i["id"] not in (exclude or set())][:limit]

    monkeypatch.setattr(muse_folder, "ready_items", fake_ready)
    return tmp_path / "muse", items


def test_dua_video_va_caption_bang_lien_ket_cung(box):
    folder, items = box
    assert muse_folder.sync_folder(None)["added"] == 2
    assert sorted(p.name for p in folder.iterdir()) == ["do-dep-7.mp4", "do-dep-7.txt", "do-dep-8.mp4", "do-dep-8.txt"]
    assert os.path.samefile(folder / "do-dep-7.mp4", items[1]["path"])
    assert (folder / "do-dep-7.txt").read_text(encoding="utf-8") == "Đồ đẹp\n#viral"
    assert muse_folder.sync_folder(None) == {"total": 2, "added": 0, "removed": 0, "taken": 0}


def test_muse_lay_di_thi_khong_dua_lai_va_giu_file_goc(box):
    folder, items = box
    muse_folder.sync_folder(None)
    (folder / "do-dep-7.mp4").unlink()
    assert muse_folder.sync_folder(None)["taken"] == 1
    muse_folder.sync_folder(None)
    assert not (folder / "do-dep-7.mp4").exists() and not (folder / "do-dep-7.txt").exists()
    assert muse_folder.taken_ids() == {7}
    assert os.path.exists(items[1]["path"])


def test_het_dieu_kien_thi_go_nhung_khong_tinh_la_da_lay(box):
    folder, items = box
    muse_folder.sync_folder(None)
    src = items.pop(1)["path"]
    assert muse_folder.sync_folder(None)["removed"] == 1
    assert not (folder / "do-dep-7.mp4").exists() and os.path.exists(src)
    assert muse_folder.taken_ids() == set()


def test_xoa_ca_thu_muc_thi_dung_lai(box):
    folder, _ = box
    muse_folder.sync_folder(None)
    for p in folder.iterdir():
        p.unlink()
    folder.rmdir()
    assert muse_folder.sync_folder(None)["added"] == 2
    assert muse_folder.taken_ids() == set()


def test_so_ghi_hong_thi_dung_khong_dua_video(box):
    folder, _ = box
    muse_folder.STATE_FILE.parent.mkdir(parents=True)
    muse_folder.STATE_FILE.write_text("{hỏng")
    with pytest.raises(json.JSONDecodeError):
        muse_folder.sync_folder(None)
    assert not folder.exists()


def test_link_da_dang_chi_ghi_khi_bam_nut(box, monkeypatch):
    from toolsauto.main import app

    monkeypatch.setattr(config, "SECRET_KEY", "test-secret")
    folder, items = box
    muse_folder.sync_folder(None)
    client = TestClient(app)
    url = f"/buffer-media/done/7/{done_sig(7)}"

    page = client.get(url)
    assert page.status_code == 200 and "Đã đăng</button>" in page.text
    assert muse_folder.taken_ids() == set()

    for _ in range(2):
        assert "Đã ghi nhận" in client.post(url).text
    assert muse_folder.taken_ids() == {7}
    assert not (folder / "do-dep-7.mp4").exists() and not (folder / "do-dep-7.txt").exists()
    assert os.path.exists(items[1]["path"])
    assert muse_folder.sync_folder(None)["added"] == 0

    assert "chưa được đánh dấu" in client.post(url + "/undo").text
    assert muse_folder.sync_folder(None)["added"] == 1


def test_link_da_dang_sai_chu_ky_thi_404(box, monkeypatch):
    from toolsauto.main import app

    monkeypatch.setattr(config, "SECRET_KEY", "test-secret")
    client = TestClient(app)
    for sig in ("sai", media_sig(7), done_sig(8)):
        assert client.get(f"/buffer-media/done/7/{sig}").status_code == 404
        assert client.post(f"/buffer-media/done/7/{sig}").status_code == 404
        assert client.post(f"/buffer-media/done/7/{sig}/undo").status_code == 404
    assert muse_folder.taken_ids() == set()
