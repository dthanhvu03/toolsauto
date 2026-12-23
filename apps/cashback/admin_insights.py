import sys
from cashback.admin.handlers import insights as _impl

sys.modules[__name__] = _impl
