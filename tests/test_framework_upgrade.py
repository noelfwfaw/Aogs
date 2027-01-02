import asyncio
import json
import os
import shutil
import subprocess
import zipfile
from types import SimpleNamespace

import pytest

from dev_tools.build_portable import _build_framework_upgrade


@pytest.mark.parametrize('target', ['instance', 'wrapper', 'nearby'])
def test_framework_archive_and_interrupted_upgrade(tmp_path, target):
    stage = tmp_path / 'stage'
    for name in ('toolkit/python.exe', 'desktop/Alasio.exe', 'Aogs.exe', 'config/deploy.yaml'):
        path = stage / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name, encoding='utf-8')

    archive = tmp_path / 'framework.zip'
    _build_framework_upgrade(stage, archive)
    package = tmp_path / 'package'
    with zipfile.ZipFile(archive) as packed:
        assert set(packed.namelist()) == {
            'Upgrade.bat', 'upgrade_framework.ps1', 'payload/toolkit/python.exe',
            'payload/desktop/Alasio.exe', 'payload/Aogs.exe',
        }
        assert packed.read('upgrade_framework.ps1').startswith(b'\xef\xbb\xbf')
        assert b'set "PSModulePath="' in packed.read('Upgrade.bat')
        packed.extractall(package)

    powershell = shutil.which('powershell.exe')
    if not powershell:
        return

    wrapper = tmp_path / 'Aogs_Portable_v0.4.0_full'
    instance = wrapper / 'Aogs'
    pending = instance / '.aogs-framework-upgrade' / 'pending'
    (pending / 'new').mkdir(parents=True)
    saved = pending / 'old' / 'desktop'
    saved.mkdir(parents=True)
    (saved / 'Alasio.exe').write_bytes(b'original desktop')
    for name in ('toolkit/python.exe', 'Aogs.exe', 'deploy/installer.py', 'config/sample.db'):
        path = instance / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'existing instance')

    args = [powershell, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
            str(package / 'upgrade_framework.ps1')]
    if target != 'nearby':
        args.extend(['-Instance', str(instance if target == 'instance' else wrapper)])
    result = subprocess.run(args, input=b'\r\n', capture_output=True, timeout=30)
    # The incomplete test payload fails validation after the previous interrupted move is undone.
    assert result.returncode == 1
    assert (instance / 'desktop/Alasio.exe').is_file(), (result.stdout, result.stderr)
    assert (instance / 'desktop/Alasio.exe').read_bytes() == b'original desktop', result.stdout
    assert (instance / 'config/sample.db').read_bytes() == b'existing instance'
    assert not pending.exists()


def test_framework_upgrade_ignores_polluted_psmodulepath(tmp_path):
    powershell = shutil.which('powershell.exe')
    if not powershell:
        pytest.skip('powershell.exe not available')

    stage = tmp_path / 'stage'
    for name in ('toolkit/python.exe', 'desktop/Alasio.exe', 'Aogs.exe', 'config/deploy.yaml'):
        path = stage / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(name, encoding='utf-8')

    archive = tmp_path / 'framework.zip'
    _build_framework_upgrade(stage, archive)
    package = tmp_path / 'package'
    with zipfile.ZipFile(archive) as packed:
        packed.extractall(package)

    ps7_modules = tmp_path / 'ps7_modules'
    fake_cim = ps7_modules / 'CimCmdlets'
    fake_cim.mkdir(parents=True)
    (fake_cim / 'CimCmdlets.psd1').write_text(
        "@{\nRootModule = 'nonexistent.dll'\nModuleVersion = '7.0.0.0'\n"
        "CompatiblePSEditions = @('Core')\nCmdletsToExport = @('Get-CimInstance')\n}\n",
        encoding='utf-8',
    )

    instance = tmp_path / 'instance'
    pending = instance / '.aogs-framework-upgrade' / 'pending'
    (pending / 'new').mkdir(parents=True)
    saved = pending / 'old' / 'desktop'
    saved.mkdir(parents=True)
    (saved / 'Alasio.exe').write_bytes(b'original desktop')
    for name in ('toolkit/python.exe', 'Aogs.exe', 'deploy/installer.py', 'config/sample.db'):
        path = instance / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'existing instance')

    env = os.environ.copy()
    env['PSModulePath'] = f"{ps7_modules};{env.get('PSModulePath', '')}"
    result = subprocess.run(
        [powershell, '-NoProfile', '-ExecutionPolicy', 'Bypass', '-File',
         str(package / 'upgrade_framework.ps1'), '-Instance', str(instance)],
        env=env, capture_output=True, timeout=30,
    )
    assert result.returncode == 1
    assert (instance / 'desktop/Alasio.exe').is_file(), (result.stdout, result.stderr)
    assert (instance / 'desktop/Alasio.exe').read_bytes() == b'original desktop', result.stdout
    assert (instance / 'config/sample.db').read_bytes() == b'existing instance'
    assert not pending.exists()


def test_version_endpoint_reports_runtime_and_current_project(tmp_path, monkeypatch):
    from alasio import __version__
    from alasio.ext import env as alasio_env

    from deploy.patches.overlay import _aogs_overlay_asset

    file = tmp_path / 'pyproject.toml'
    file.write_text('[project]\nversion = "0.7.1"\n', encoding='utf-8')
    monkeypatch.setattr(alasio_env, 'PROJECT_ROOT', tmp_path)
    request = SimpleNamespace(path_params={'filename': 'version.json'})
    response = asyncio.run(_aogs_overlay_asset(request))
    assert json.loads(response.body) == {'aogs': '0.7.1', 'alasio': __version__}
    assert 'no-store' in response.headers['cache-control']
