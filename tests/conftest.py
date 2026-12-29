import pytest

# Ensure pkg_resources shim is registered before any test imports uiautomator2 directly
import module.device.pkg_resources  # noqa: F401
from alasio.base.state import TaskState

from module.base.state import AogsGameState
from module.config import server
from tests.helpers import PatchTime, ReplayScreenshotDevice, ScreenshotDevice

_GAME_PREFIXES = (
    'hazeworld',
    'lostsword',
    'browndust',
    'chaoszero',
    'crosscore',
    'starsavior',
    'trickcal',
    'resonance',
    'promilia',
)


def _infer_game_from_node(node_name: str):
    stem = node_name.lower()
    if stem.startswith('test_'):
        stem = stem[5:]
    if stem.startswith('rogue_') or stem == 'rogue':
        return 'chaoszero'
    for game in _GAME_PREFIXES:
        if stem.startswith(game + '_') or stem == game:
            return game
    return None


def pytest_collection_finish(session):
    """Reset global namespace polluted by ALGS test modules doing bare top-level set_server()."""
    server.server = 'hazeworld'
    AogsGameState.server = 'hazeworld'
    TaskState.reset_all_subclasses()


@pytest.fixture(autouse=True)
def _isolate_game_server(request):
    """Bind the matching game namespace for `test_<game>_*.py` and always restore afterwards."""
    saved = server.server
    TaskState.reset_all_subclasses()
    game = _infer_game_from_node(request.path.stem)
    if game is not None:
        server.set_server(game)
        AogsGameState.server = server.server
    else:
        server.server = 'hazeworld'
        AogsGameState.server = server.server
    try:
        yield
    finally:
        server.server = saved
        AogsGameState.server = saved
        TaskState.reset_all_subclasses()


@pytest.fixture
def screenshot_device():
    """Factory fixture returning an offline ``ScreenshotDevice``."""

    def _make(image, file=None):
        return ScreenshotDevice(image, file=file)

    return _make


@pytest.fixture
def replay_device():
    """Factory fixture returning an offline ``ReplayScreenshotDevice``."""

    def _make(image=None, frames=(), hierarchies=(), file=None):
        return ReplayScreenshotDevice(
            image=image,
            frames=frames,
            hierarchies=hierarchies,
            file=file,
        )

    return _make


@pytest.fixture
def patch_time():
    """Return Alasio's ``PatchTime`` context manager class."""
    return PatchTime
