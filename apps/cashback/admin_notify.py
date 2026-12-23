import sys
from cashback.admin.notify import admin_notify as _impl

sys.modules[__name__] = _impl
