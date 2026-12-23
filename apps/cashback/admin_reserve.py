import sys
from cashback.admin.handlers import reserve as _impl

sys.modules[__name__] = _impl
