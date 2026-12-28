"""Tests for portable bootstrap, self-updater, and launcher compilation."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path
from unittest import mock

import pytest

from deploy.config import DeployConfig
from deploy.git_manager import GitManager, GitUpdateError
from deploy.installer import run_installer
from deploy.pip_manager import PipManager, parse_requirements_file
from dev_tools.build_desktop import find_csc_exe, read_pe_subsystem


def _git(cwd: Path, *args: str) -> str:
    res = subprocess.run(
        ['git', '-c', 'safe.directory=*', *args],
        cwd=str(cwd),
        check=True,
        text=True,
        capture_output=True,
    )
    return res.stdout.strip()


def _create_temp_remote(tmp_path: Path) -> tuple[Path, Path]:
    """Create a bare remote repo and a seed working repo on branch main."""
    bare = tmp_path / 'remote.git'
    seed = tmp_path / 'seed'
    bare.mkdir()
    seed.mkdir()

    _git(bare, 'init', '--bare', '-b', 'main')
    _git(seed, 'init', '-b', 'main')
    _git(seed, 'config', 'user.email', 'test@example.com')
    _git(seed, 'config', 'user.name', 'Test User')
    _git(seed, 'remote', 'add', 'origin', str(bare))

    (seed / 'gui.py').write_text('VERSION = 1\n', encoding='utf-8')
    (seed / 'module').mkdir()
    (seed / 'module' / '__init__.py').write_text('', encoding='utf-8')
    (seed / 'deploy').mkdir()
    (seed / 'deploy' / 'marker.txt').write_text('from-git-v1\n', encoding='utf-8')
    (seed / 'config').mkdir()
    (seed / 'config' / 'deploy.template.yaml').write_text(
        'Repo:\n  Repository: https://github.com/noelfwfaw/Aogs.git\n  Branch: main\n'
        'Python:\n  PythonExecutable: ./toolkit/python.exe\n'
        'Update:\n  AutoUpdate: true\n'
        'Backend:\n  Port: 22277\n  Password: null\n',
        encoding='utf-8',
    )
    _git(seed, 'add', '.')
    _git(seed, 'commit', '-m', 'initial commit')
    _git(seed, 'push', '-u', 'origin', 'main')
    return bare, seed


def _make_portable_stub(tmp_path: Path, remote_url: str, name: str = 'portable_app') -> Path:
    app = tmp_path / name
    (app / 'config').mkdir(parents=True)
    (app / 'toolkit').mkdir(parents=True)
    (app / 'desktop').mkdir(parents=True)
    (app / 'deploy').mkdir(parents=True)
    (app / 'toolkit' / 'python.exe').write_bytes(b'stub')
    (app / 'desktop' / 'Alasio.exe').write_bytes(b'stub')
    (app / 'config' / 'deploy.template.yaml').write_text(
        f'Repo:\n  Repository: {remote_url}\n  Branch: main\n  GitExecutable: git\n'
        'Python:\n  PythonExecutable: ./toolkit/python.exe\n'
        'Update:\n  AutoUpdate: true\n'
        'Backend:\n  Port: 22277\n  Password: null\n',
        encoding='utf-8',
    )
    (app / 'config' / 'aogs.db').write_bytes(b'user-db')
    return app


def test_config_creates_deploy_yaml_and_reads_updater_yaml(tmp_path):
    app = tmp_path / 'app'
    (app / 'config').mkdir(parents=True)
    template = (
        'Repo:\n  Repository: https://github.com/noelfwfaw/Aogs.git\n  Branch: main\n'
        '  GitProxy: null\n'
        'Python:\n  PythonExecutable: ./toolkit/python.exe\n'
        'Update:\n  AutoUpdate: true\n'
        'Backend:\n  Port: 22277\n  Password: null\n'
    )
    (app / 'config' / 'deploy.template.yaml').write_text(template, encoding='utf-8')
    (app / 'config' / 'updater.yaml').write_text(
        'InstallDependencies: false\n'
        'PypiMirrors:\n'
        '  - https://example.com/simple\n'
        'GitMirrors:\n'
        '  - https://mirror.example.com/Aogs.git\n',
        encoding='utf-8',
    )

    cfg = DeployConfig.load(root=app, create_deploy_yaml=True)
    assert (app / 'config' / 'deploy.yaml').is_file()
    assert cfg.repository == 'https://github.com/noelfwfaw/Aogs.git'
    assert cfg.branch == 'main'
    assert cfg.auto_update is True
    assert cfg.install_dependencies is False
    assert cfg.pypi_mirrors == ['https://example.com/simple']
    assert cfg.git_mirrors == ['https://mirror.example.com/Aogs.git']
    # deploy.yaml remains pure Alasio schema
    deploy_text = (app / 'config' / 'deploy.yaml').read_text(encoding='utf-8')
    assert 'PypiMirrors' not in deploy_text
    assert 'InstallDependencies' not in deploy_text


def test_git_bootstrap_preserves_untracked_and_updates_incrementally(tmp_path):
    if shutil.which('git') is None:
        pytest.skip('git not available')

    bare, seed = _create_temp_remote(tmp_path)
    app = _make_portable_stub(tmp_path, str(bare))

    cfg = DeployConfig.load(root=app, create_deploy_yaml=True)
    mgr = GitManager(cfg)

    assert mgr.needs_bootstrap() is True
    assert mgr.git_install() is True
    assert (app / 'gui.py').read_text(encoding='utf-8') == 'VERSION = 1\n'
    assert (app / 'module' / '__init__.py').is_file()
    # Untracked portable/user files stay intact
    assert (app / 'toolkit' / 'python.exe').read_bytes() == b'stub'
    assert (app / 'desktop' / 'Alasio.exe').read_bytes() == b'stub'
    assert (app / 'config' / 'aogs.db').read_bytes() == b'user-db'
    assert str(bare) in (app / 'config' / 'deploy.yaml').read_text(encoding='utf-8')

    # Second launch with no new commits -> no-op
    assert mgr.needs_bootstrap() is False
    assert mgr.git_install() is False

    # Push a new commit to the remote and verify incremental pull
    (seed / 'gui.py').write_text('VERSION = 2\n', encoding='utf-8')
    _git(seed, 'add', 'gui.py')
    _git(seed, 'commit', '-m', 'bump v2')
    _git(seed, 'push', 'origin', 'main')

    assert mgr.git_install() is True
    assert (app / 'gui.py').read_text(encoding='utf-8') == 'VERSION = 2\n'
    assert (app / 'config' / 'aogs.db').read_bytes() == b'user-db'


def test_git_failure_fatal_on_bootstrap_nonfatal_on_update(tmp_path):
    if shutil.which('git') is None:
        pytest.skip('git not available')

    bad_remote = str(tmp_path / 'does_not_exist.git')
    app = _make_portable_stub(tmp_path, bad_remote)

    # Bootstrap fails fatally
    assert run_installer(['--root', str(app), '--skip-pip', '--no-pause']) == 1

    # Once core files exist in a git repo, unreachable remote only warns
    bare, _ = _create_temp_remote(tmp_path)
    app2 = _make_portable_stub(tmp_path, str(bare), name='portable_app_2')
    cfg2 = DeployConfig.load(root=app2, create_deploy_yaml=True)
    GitManager(cfg2).git_install()
    (app2 / 'config' / 'deploy.yaml').write_text(
        f'Repo:\n  Repository: {bad_remote}\n  Branch: main\n  GitExecutable: git\n'
        'Python:\n  PythonExecutable: ./toolkit/python.exe\n'
        'Update:\n  AutoUpdate: true\n',
        encoding='utf-8',
    )
    with mock.patch('deploy.installer._check_core_imports', return_value=[]):
        assert run_installer(['--root', str(app2), '--skip-pip', '--no-pause']) == 0


def test_git_dirty_dev_workspace_skips_auto_reset(tmp_path):
    if shutil.which('git') is None:
        pytest.skip('git not available')

    bare, seed = _create_temp_remote(tmp_path)
    dev_dir = tmp_path / 'dev_repo'
    _git(tmp_path, 'clone', str(bare), str(dev_dir))
    (dev_dir / 'gui.py').write_text('DIRTY LOCAL EDIT\n', encoding='utf-8')

    cfg = DeployConfig.load(root=dev_dir, create_deploy_yaml=True)
    cfg.repository = str(bare)
    cfg.git_executable = 'git'
    assert cfg.is_portable is False

    assert GitManager(cfg).git_install() is False
    assert (dev_dir / 'gui.py').read_text(encoding='utf-8') == 'DIRTY LOCAL EDIT\n'


def test_pip_manager_filters_editable_and_installs_only_missing(tmp_path):
    req_file = tmp_path / 'requirements.txt'
    req_file.write_text(
        '# comment\n'
        '-e ../Alasio[image,backend,test]\n'
        '\n'
        'PyYAML>=6.0  # inline comment\n'
        'definitely-missing-aogs-pkg-xyz==0.0.1\n',
        encoding='utf-8',
    )
    specs = parse_requirements_file(req_file)
    assert specs == ['PyYAML>=6.0', 'definitely-missing-aogs-pkg-xyz==0.0.1']

    cfg = DeployConfig(root=tmp_path, requirements_file='requirements.txt', pypi_mirrors=['https://example.com/simple'])
    mgr = PipManager(cfg)

    missing = mgr.missing_requirements(include_alasio_extras=False)
    assert missing == ['definitely-missing-aogs-pkg-xyz==0.0.1']

    with mock.patch('deploy.pip_manager.subprocess.run') as run_mock:
        run_mock.return_value = subprocess.CompletedProcess([], 0)
        assert mgr.pip_install(include_alasio_extras=False) is True
        cmd = run_mock.call_args[0][0]
        assert 'definitely-missing-aogs-pkg-xyz==0.0.1' in cmd
        assert '-i' in cmd and 'https://example.com/simple' in cmd
        assert not any('Alasio' in part for part in cmd)


def test_launcher_exe_gui_subsystem():
    exe = Path(__file__).resolve().parents[1] / 'Aogs.exe'
    if not exe.is_file() or find_csc_exe() is None:
        pytest.skip('Aogs.exe or csc.exe not present')
    assert read_pe_subsystem(exe) == 2


def test_resolve_pypi_mirrors_and_release_workflow_yaml():
    import yaml

    from deploy.config import DEFAULT_PYPI_MIRRORS
    from dev_tools.build_portable import _resolve_pypi_mirrors

    with mock.patch.dict('os.environ', {'GITHUB_ACTIONS': 'false'}, clear=False):
        assert _resolve_pypi_mirrors() == DEFAULT_PYPI_MIRRORS
        explicit = _resolve_pypi_mirrors('https://custom.example/simple')
        assert explicit[0] == 'https://custom.example/simple'

    with mock.patch.dict('os.environ', {'GITHUB_ACTIONS': 'true'}, clear=False):
        ci_mirrors = _resolve_pypi_mirrors()
        assert ci_mirrors[0] == 'https://pypi.org/simple'

    wf_path = Path(__file__).resolve().parents[1] / '.github' / 'workflows' / 'release.yml'
    wf = yaml.safe_load(wf_path.read_text(encoding='utf-8'))
    assert wf['jobs']['release']['runs-on'] == 'windows-latest'
    step_names = [step.get('name', '') for step in wf['jobs']['release']['steps']]
    assert any('portable full and lite' in name for name in step_names)


def test_git_manager_find_git_supports_cmd_and_ucrt64_layouts(tmp_path):
    app = tmp_path / 'app'
    cmd_git = app / 'toolkit' / 'Git' / 'cmd' / 'git.exe'
    ucrt_git = app / 'toolkit' / 'Git' / 'ucrt64' / 'bin' / 'git.exe'
    ucrt_git.parent.mkdir(parents=True)
    ucrt_git.write_bytes(b'stub')

    cfg = DeployConfig(root=app, git_executable='./toolkit/Git/mingw64/bin/git.exe')
    mgr = GitManager(cfg)
    assert Path(mgr.find_git()) == ucrt_git

    cmd_git.parent.mkdir(parents=True)
    cmd_git.write_bytes(b'stub')
    assert Path(mgr.find_git()) == cmd_git
