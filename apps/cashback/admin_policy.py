import sys
from cashback.admin import panel as _impl

sys.modules[__name__] = _impl
