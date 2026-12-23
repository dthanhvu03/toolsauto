# Feature: telegram_bot

Bot lệnh + poller/event router; thông báo job dùng `toolsauto.core.notifier`.

| Entry | Path |
|-------|------|
| HTTP | `router.py` |
| Logic | `service.py`, `command_handler.py`, `event_router.py`, `poller.py` |

Depends on: `toolsauto.core.queue`, `toolsauto.core.observability`, `toolsauto.core.notifier`.
