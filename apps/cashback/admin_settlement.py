import sys
from cashback.admin.handlers import settlement as _impl

sys.modules[__name__] = _impl
