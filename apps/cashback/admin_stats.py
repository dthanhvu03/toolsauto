import sys
from cashback.admin.handlers import stats as _impl

sys.modules[__name__] = _impl
