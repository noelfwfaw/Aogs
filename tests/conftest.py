# Ensure pkg_resources shim is registered before any test imports uiautomator2 directly
import module.device.pkg_resources  # noqa: F401
