import sys
from cashback.admin.handlers import terms as _impl

sys.modules[__name__] = _impl
