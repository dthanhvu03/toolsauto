import sys
from cashback.admin.handlers import sync as _impl

sys.modules[__name__] = _impl
