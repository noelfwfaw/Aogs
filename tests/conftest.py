import pytest

# Ensure pkg_resources shim is registered before any test imports uiautomator2 directly
import module.device.pkg_resources  # noqa: F401
from module.config import server


@pytest.fixture(autouse=True)
def _isolate_game_server():
    """Preserve global asset namespace across tests running in a single pytest process."""
    saved = server.server
    try:
        yield
    finally:
        server.server = saved
