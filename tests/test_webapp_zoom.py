"""Check that webapp native-zoom patches apply cleanly and restore Alasio byte for byte."""

from pathlib import Path
import re

import pytest

from dev_tools.build_desktop import DEFAULT_ALASIO_DIR
from dev_tools.webapp_branding import _patches, webapp_branding


def _snapshot(root: Path, rel_paths: set[str]) -> dict[str, bytes]:
    return {rel: (root / rel).read_bytes() for rel in sorted(rel_paths)}


@pytest.fixture
def synthetic_webapp(tmp_path: Path) -> Path:
    webapp = tmp_path / 'webapp'
    for name, anchor, _ in _patches():
        path = webapp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('ab') as stream:
            stream.write(anchor.encode('utf-8') + b'\r\n')
    return webapp


def test_webapp_branding_applies_zoom_patches_and_restores_on_error(tmp_path: Path, synthetic_webapp: Path):
    rel_paths = {name for name, _, _ in _patches()}
    before = _snapshot(synthetic_webapp, rel_paths)

    with pytest.raises(RuntimeError, match='failed webapp build'):
        with webapp_branding(tmp_path):
            ipc_ts = (synthetic_webapp / 'shared/ipc.ts').read_text(encoding='utf-8')
            assert 'IPC_WINDOW_GET_ZOOM = "window:get-zoom"' in ipc_ts
            assert 'IPC_WINDOW_SET_ZOOM = "window:set-zoom"' in ipc_ts
            assert 'IPC_WINDOW_ZOOM_CHANGE = "window:zoom-change"' in ipc_ts

            preload_ts = (synthetic_webapp / 'preload/index.ts').read_text(encoding='utf-8')
            assert 'getZoomFactor:' in preload_ts
            assert 'setZoomFactor:' in preload_ts
            assert 'onZoomFactorChange:' in preload_ts

            window_ts = (synthetic_webapp / 'main/window.ts').read_text(encoding='utf-8')
            assert 'const ZOOM_MIN = 0.75;' in window_ts
            assert 'const ZOOM_MAX = 1.5;' in window_ts
            assert 'const ZOOM_STEP = 0.05;' in window_ts
            assert 'before-input-event' in window_ts
            assert 'code === "Equal"' in window_ts
            assert 'code === "Minus"' in window_ts
            assert '!input.shift && code === "Digit0"' in window_ts
            assert 'zoom-changed' in window_ts
            assert 'applyWindowZoomFactor(win, factor, false)' in window_ts
            assert 'IPC_WINDOW_GET_ZOOM' in window_ts
            assert 'IPC_WINDOW_SET_ZOOM' in window_ts

            page_svelte = (synthetic_webapp / 'renderer/routes/app/+page.svelte').read_text(encoding='utf-8')
            assert 'let zoomReqSeq = 0;' in page_svelte
            assert 'const reqSeq = ++zoomReqSeq;' in page_svelte
            assert 'if (reqSeq !== zoomReqSeq) return;' in page_svelte
            assert 'zoomReqSeq += 1;' in page_svelte
            assert 'alasio:zoom-state' in page_svelte
            assert 'alasio:zoom-probe' in page_svelte
            assert 'alasio:zoom' in page_svelte
            assert 'onZoomFactorChange' in page_svelte

            raise RuntimeError('failed webapp build')

    assert _snapshot(synthetic_webapp, rel_paths) == before


def test_webapp_branding_missing_anchor_leaves_sources_untouched(tmp_path: Path, synthetic_webapp: Path):
    rel_paths = {name for name, _, _ in _patches()}
    (synthetic_webapp / 'main/window.ts').write_bytes(b'changed upstream\r\n')
    before = _snapshot(synthetic_webapp, rel_paths)

    with pytest.raises(RuntimeError, match='webapp patch anchor'):
        with webapp_branding(tmp_path):
            pytest.fail('unexpected webapp build')

    assert _snapshot(synthetic_webapp, rel_paths) == before


def test_webapp_branding_duplicate_anchor_rejected(tmp_path: Path, synthetic_webapp: Path):
    rel_paths = {name for name, _, _ in _patches()}
    ipc_path = synthetic_webapp / 'shared/ipc.ts'
    ipc_path.write_bytes(ipc_path.read_bytes() * 2)
    before = _snapshot(synthetic_webapp, rel_paths)

    with pytest.raises(RuntimeError, match='webapp patch anchor'):
        with webapp_branding(tmp_path):
            pytest.fail('unexpected webapp build')

    assert _snapshot(synthetic_webapp, rel_paths) == before


@pytest.mark.skipif(not (DEFAULT_ALASIO_DIR / 'webapp').is_dir(), reason='local ../Alasio/webapp checkout not present')
def test_webapp_branding_against_local_alasio_restores_byte_for_byte():
    webapp = DEFAULT_ALASIO_DIR / 'webapp'
    rel_paths = {name for name, _, _ in _patches()}
    before = _snapshot(webapp, rel_paths)

    with pytest.raises(RuntimeError, match='simulated failure'):
        with webapp_branding(DEFAULT_ALASIO_DIR):
            for rel in rel_paths:
                assert (webapp / rel).read_bytes() != before[rel]
            raise RuntimeError('simulated failure')

    assert _snapshot(webapp, rel_paths) == before


def test_theme_css_uses_rem_for_content_fonts_and_px_for_header():
    css = Path('dev_tools/frontend/theme.css').read_text(encoding='utf-8')
    # Header chrome stays fixed in px to align with Electron's 48px TitleBar.
    assert re.search(r'\.app-header h1\s*\{[^}]*font-size:\s*16px;', css)
    assert re.search(r'\.aogs-brand\s*\{[^}]*font-size:\s*20px;', css)

    # All other font-size declarations (outside header chrome) must use rem.
    without_header = re.sub(r'\.(?:app-header h1|aogs-brand)\s*\{[^}]*\}', '', css)
    assert re.findall(r'font-size:\s*\d+(?:\.\d+)?px', without_header) == []
    assert 'font: 600 1.3125rem/1.2' in css
