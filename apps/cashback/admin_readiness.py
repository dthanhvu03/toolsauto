import sys
from cashback.admin.handlers import readiness as _impl

sys.modules[__name__] = _impl
