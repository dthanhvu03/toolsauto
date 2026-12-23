"""Đăng nhập cho TestClient: từ PLAN-203 các route /api/buffer* và /buffer-cluster cần phiên admin."""
from itsdangerous import URLSafeTimedSerializer

import toolsauto.config as config


def login(client):
    """Gắn cookie phiên admin hợp lệ vào client (giống token /login phát ra). Trả lại chính client."""
    token = URLSafeTimedSerializer(config.SECRET_KEY).dumps({"user": "admin", "role": "superuser"})
    client.cookies.set("session_token", token)
    return client
