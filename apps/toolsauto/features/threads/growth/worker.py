"""Worker Threads Growth (PM2 ``Threads_Growth``, PLAN-158): quét Threads theo từ khóa → AI viết reply →
tự đăng bài đủ điểm trong hạn mức; bài điểm thấp hơn chờ duyệt (web / Telegram).

Mỗi nhịp (``TICK_SEC``):
- ``growth.enabled`` tắt hoặc chưa đăng nhập → nghỉ.
- Tới hạn ``growth.scan_interval_min`` → vòng quét (mở trình duyệt, tìm từng từ khóa, đóng trình duyệt) → nhận bài.
- Có bài ``approved`` + còn hạn mức → mở trình duyệt đăng lần lượt, giãn cách ngẫu nhiên.
Checkpoint / mất đăng nhập → tự tắt ``growth.enabled`` + báo Telegram; không thử vượt.

Chạy tay một vòng: ``python -m toolsauto.features.threads.growth.worker --once``.

Các bước nằm ở growth/cycle/; file này ghép lại thành một worker và là chỗ PM2 chạy.
"""

from __future__ import annotations

import argparse
import signal
import sys
import time
from typing import List, Optional

from toolsauto.features.threads.growth.customer_agents import CustomerAgentStatus
from toolsauto.features.threads.growth.cycle.base import Base
from toolsauto.features.threads.growth.cycle.common import (
    WATCHDOG_SEC,
    _hung,
    _setup_growth_detail_logging,
    watchdog_sleep,
)
from toolsauto.features.threads.growth.cycle.loop import Loop
from toolsauto.features.threads.growth.cycle.own_posts import OwnPosts
from toolsauto.features.threads.growth.cycle.posting import Posting
from toolsauto.features.threads.growth.cycle.replies import Replies
from toolsauto.features.threads.growth.cycle.scanning import Scanning
from toolsauto.features.threads.growth.cycle.social import Social
from toolsauto.features.threads.growth.cycle.social_gate import SocialGate
from toolsauto.utils.logger import setup_shared_logger


class GrowthWorker(Scanning, Posting, Social, SocialGate, OwnPosts, Replies, Loop, Base):
    """Worker Threads, chia bước theo file trong growth/cycle/."""


def main(argv: Optional[List[str]] = None) -> int:
    setup_shared_logger("toolsauto")
    setup_shared_logger("threads_growth")
    _setup_growth_detail_logging()
    parser = argparse.ArgumentParser(description="Threads Growth worker")
    parser.add_argument("--once", action="store_true", help="Chạy đúng một vòng (quét + đăng) rồi thoát")
    args = parser.parse_args(argv)
    if args.once:
        worker = GrowthWorker()
        report = worker.tick(force_scan=True)
        print(report.as_dict() if report else "Không chạy (chưa đăng nhập / profile đang mở)")
        return 0
    signal.signal(signal.SIGALRM, _hung)
    signal.alarm(WATCHDOG_SEC)
    GrowthWorker(sleep=watchdog_sleep, agent_status=CustomerAgentStatus(), first_round=int(time.time() // 600)).run_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
