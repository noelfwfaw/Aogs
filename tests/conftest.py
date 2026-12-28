import pytest

# Ensure pkg_resources shim is registered before any test imports uiautomator2 directly
import module.device.pkg_resources  # noqa: F401
from module.config import server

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


@pytest.fixture(autouse=True)
def _isolate_game_server(request):
    """Bind the matching game namespace for `test_<game>_*.py` and always restore afterwards."""
    saved = server.server
    game = _infer_game_from_node(request.path.stem)
    if game is not None:
        server.set_server(game)
    else:
        server.server = 'hazeworld'
    try:
        yield
    finally:
        server.server = saved
