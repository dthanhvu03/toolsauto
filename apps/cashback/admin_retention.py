import sys
from cashback.admin.handlers import retention as _impl

sys.modules[__name__] = _impl
