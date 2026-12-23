import sys
from cashback.admin.handlers import wallet as _impl

sys.modules[__name__] = _impl
