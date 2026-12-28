# Patch pkg_resources before any submodule imports adbutils/uiautomator2 on Python 3.12+
from module.device.pkg_resources import get_distribution as _get_distribution  # noqa: F401
