import os

import uvicorn

if __name__ == "__main__":
    # PLAN-261: chưa đặt XE_TET_TOKEN thì chỉ nghe trên máy — /api/admin không có khoá thì không mở ra mạng.
    default_host = "0.0.0.0" if os.getenv("XE_TET_TOKEN") else "127.0.0.1"
    uvicorn.run("xe_tet.server.app:app", host=os.getenv("XE_TET_HOST") or default_host,
                port=int(os.getenv("XE_TET_PORT", "8810")), log_level="info",
                access_log=False)  # log truy cập ghi cả ?token=… → tắt; lỗi vẫn ghi
