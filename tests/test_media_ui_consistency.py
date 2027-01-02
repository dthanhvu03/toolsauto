"""Backend phải chặn bài Tin (story) không kèm media."""
from __future__ import annotations

import pytest

from toolsauto.core.queue.job import JobService


def test_story_media_is_mandatory():
    """Tin không có ảnh/video thì không đăng được (form tạo job FB đã gỡ ở PLAN-108, PLAN-301)."""
    with pytest.raises(ValueError):
        JobService.assert_story_media(None)
