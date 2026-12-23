import sys
from cashback.admin.handlers import deals as _impl

sys.modules[__name__] = _impl
