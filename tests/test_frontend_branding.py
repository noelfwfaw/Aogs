"""Check that a desktop build cannot leave branding in the shared Alasio sources."""

from pathlib import Path

import pytest

from dev_tools.frontend_branding import CONFIG, _patches, frontend_branding


def _snapshot(root: Path) -> dict[Path, bytes]:
    return {path.relative_to(root): path.read_bytes() for path in root.rglob('*') if path.is_file()}


@pytest.fixture
def frontend(tmp_path):
    src = tmp_path / 'frontend' / 'src'
    for name, anchor, _ in _patches():
        path = src / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('ab') as stream:
            stream.write(anchor.encode() + b'\r\n')
    for name in ('i18n/Overview.json', 'i18ngen/index.ts', 'i18ngen/Overview.ts',
                 f'{CONFIG}/overview/Log.svelte', f'{CONFIG}/overview/Progress.svelte'):
        path = src / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'original\r\n')
    return src


def test_restore_frontend_after_build_error(tmp_path, frontend):
    before = _snapshot(frontend)
    with pytest.raises(RuntimeError, match='failed build'):
        with frontend_branding(tmp_path):
            assert (frontend / 'lib/aogs/theme.css').is_file()
            assert 'TaskQueue' in (frontend / CONFIG / 'overview/Progress.svelte').read_text(encoding='utf-8')
            for name in ('i18ngen/index.ts', 'i18ngen/Aogs.ts', 'i18n/Overview.json'):
                (frontend / name).write_bytes(b'generated')
            raise RuntimeError('failed build')
    assert _snapshot(frontend) == before
    assert not (frontend / 'lib/aogs').exists()


def test_missing_anchor_leaves_sources_untouched(tmp_path, frontend):
    (frontend / 'routes/+layout.svelte').write_bytes(b'changed upstream')
    before = _snapshot(frontend)
    with pytest.raises(RuntimeError, match='patch anchor'):
        with frontend_branding(tmp_path):
            pytest.fail('unexpected build')
    assert _snapshot(frontend) == before
