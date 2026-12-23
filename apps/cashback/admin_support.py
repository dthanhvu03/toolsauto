import sys
from cashback.admin.handlers import support as _impl

sys.modules[__name__] = _impl
