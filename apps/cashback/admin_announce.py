import sys
from cashback.admin.handlers import announce as _impl

sys.modules[__name__] = _impl
