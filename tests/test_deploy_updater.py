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
    import json
    import os
    import sys
    import yaml

    from deploy.config import DEFAULT_PYPI_MIRRORS
    from dev_tools.build_portable import _resolve_pypi_mirrors

    before_git_keys = sorted(k for k in os.environ if k.upper().startswith('GIT_CONFIG_'))

    with pytest.MonkeyPatch.context() as mp:
        mp.setenv('GITHUB_ACTIONS', 'false')
        assert _resolve_pypi_mirrors() == DEFAULT_PYPI_MIRRORS
        explicit = _resolve_pypi_mirrors('https://custom.example/simple')
        assert explicit[0] == 'https://custom.example/simple'

    with pytest.MonkeyPatch.context() as mp:
        mp.setenv('GITHUB_ACTIONS', 'true')
        ci_mirrors = _resolve_pypi_mirrors()
        assert ci_mirrors[0] == 'https://pypi.org/simple'

    probe = subprocess.run(
        [
            sys.executable,
            '-c',
            'import json, os; print(json.dumps([k for k in os.environ if k.upper().startswith("GIT_CONFIG_")]))',
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    child_upper = {k.upper() for k in json.loads(probe.stdout)}
    missing_git_keys = [k for k in before_git_keys if k.upper() not in child_upper]
    assert not missing_git_keys, f'Missing GIT_CONFIG_* env vars in subprocess: {missing_git_keys}'

    wf_path = Path(__file__).resolve().parents[1] / '.github' / 'workflows' / 'release.yml'
    wf = yaml.safe_load(wf_path.read_text(encoding='utf-8'))
    assert wf['jobs']['release']['runs-on'] == 'windows-latest'
    step_names = [step.get('name', '') for step in wf['jobs']['release']['steps']]
    assert any('portable' in name and 'framework' in name for name in step_names)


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


def test_git_manager_commit_history_and_remote_check(tmp_path):
    if shutil.which('git') is None:
        pytest.skip('git not available')

    bare, seed = _create_temp_remote(tmp_path)
    app = _make_portable_stub(tmp_path, str(bare), name='hist_app')
    cfg = DeployConfig.load(root=app, create_deploy_yaml=True)
    mgr = GitManager(cfg)
    assert mgr.git_install() is True

    sha_v1 = mgr.current_commit()
    assert len(sha_v1) == 40
    local_sha, remote_sha = mgr.check_remote_commit()
    assert local_sha == sha_v1
    assert remote_sha == sha_v1

    # Add a second commit with a multi-line body to the remote
    (seed / 'gui.py').write_text('VERSION = 2\n', encoding='utf-8')
    _git(seed, 'add', 'gui.py')
    _git(seed, 'commit', '-m', 'feat: second commit\n\nline one\nline two')
    _git(seed, 'push', 'origin', 'main')
    sha_v2 = _git(seed, 'rev-parse', 'HEAD')

    local_sha, remote_sha = mgr.check_remote_commit()
    assert local_sha == sha_v1
    assert remote_sha == sha_v2

    # Apply update and verify HistoryObj-compatible commit history
    local_head, remote_head, is_dirty, is_ahead = mgr.fetch_for_update()
    assert local_head == sha_v1
    assert remote_head == sha_v2
    # Portable stub contains untracked toolkit/desktop/config files without a .gitignore
    assert is_dirty is True
    assert is_ahead is False
    new_head = mgr.apply_fetched_head()
    assert new_head == sha_v2

    # Clean clone without untracked stub files reports is_dirty is False
    clean_dir = tmp_path / 'hist_clean'
    _git(tmp_path, 'clone', str(bare), str(clean_dir))
    clean_cfg = DeployConfig(root=clean_dir, repository=str(bare), branch='main', git_executable='git')
    _, _, clean_dirty, _ = GitManager(clean_cfg).fetch_for_update()
    assert clean_dirty is False

    history = mgr.commit_history(limit=10)
    assert len(history) >= 1
    assert history[0]['version'] == sha_v2
    assert history[0]['author'] == 'Test User'
    assert isinstance(history[0]['time'], int) and history[0]['time'] > 0
    assert history[0]['title'] == 'feat: second commit'
    assert 'line one' in history[0]['detail'] and 'line two' in history[0]['detail']

    # Local unpushed commit is recognized as ahead (remote is ancestor of HEAD)
    (app / 'gui.py').write_text('VERSION = 3\n', encoding='utf-8')
    _git(app, 'config', 'user.email', 'test@example.com')
    _git(app, 'config', 'user.name', 'Test User')
    _git(app, 'add', 'gui.py')
    _git(app, 'commit', '-m', 'local ahead commit')
    assert mgr.is_ancestor(sha_v2, 'HEAD') is True


def test_git_updater_bridge_history_check_and_apply(tmp_path):
    if shutil.which('git') is None:
        pytest.skip('git not available')

    import trio
    from types import SimpleNamespace

    from alasio.backend.app.restart.restart_step import RestartStep
    from alasio.backend.app.restart.update_check import UpdateCheck
    from alasio.backend.topic.mod import ModHistorySource
    from alasio.backend.topic.update import UpdateSource
    from alasio.config.entry.loader import MOD_LOADER
    from alasio.ext.path import PathStr
    from deploy.git_updater_bridge import GitDeployJob, install_git_updater_bridge

    install_git_updater_bridge()

    bare, seed = _create_temp_remote(tmp_path)
    app = _make_portable_stub(tmp_path, str(bare), name='bridge_app')
    cfg = DeployConfig.load(root=app, create_deploy_yaml=True)
    mgr = GitManager(cfg)
    assert mgr.git_install() is True
    sha_v1 = mgr.current_commit()

    fake_mod = SimpleNamespace(
        name='aogs',
        root=PathStr.new(str(app)),
        entry=SimpleNamespace(mirrors=None, pack_deps=(), requirements_file='requirements.txt'),
    )

    update_source = UpdateSource()
    saved_update_data = dict(update_source.data)
    try:
        # 1) ModHistorySource returns git log without .pack/history.pack
        with mock.patch.dict(MOD_LOADER.__dict__, {'dict_mod': {'aogs': fake_mod}}):
            hist = ModHistorySource().on_init()
        assert 'error' not in hist['aogs']
        assert hist['aogs']['data'][0]['version'] == sha_v1

        # 2) UpdateCheck treats git mod as managed and populates local SHA
        uc = UpdateCheck()
        uc.bind(mods={'aogs': fake_mod})
        with mock.patch('alasio.backend.app.restart.update_check.has_supervisor', return_value=True):
            uc.set_initial_states()
        mod_check = uc.mods['aogs']
        assert mod_check.mirrors is not None
        assert getattr(mod_check, '_is_git_update', False) is True
        assert mod_check.info.state == 'idle'
        assert mod_check.info.current_version == sha_v1

        # 3) Check up-to-date, then push a remote commit and verify update flow
        async def _scenario():
            job = await mod_check.job()
            assert isinstance(job, GitDeployJob)
            chk1 = await job.check()
            assert chk1.uptodate() is True
            assert chk1.local == sha_v1
            assert chk1.latest == sha_v1

            (seed / 'gui.py').write_text('VERSION = 2\n', encoding='utf-8')
            _git(seed, 'add', 'gui.py')
            _git(seed, 'commit', '-m', 'remote v2')
            _git(seed, 'push', 'origin', 'main')
            sha_v2 = _git(seed, 'rev-parse', 'HEAD')

            chk2 = await job.check()
            assert chk2.uptodate() is False
            assert chk2.latest == sha_v2

            phases = []

            async def on_phase(phase):
                phases.append(phase)

            ok = await job.update(on_phase=on_phase)
            assert ok is True
            assert phases == ['downloading', 'updating']
            assert job.changed is True
            assert (app / 'gui.py').read_text(encoding='utf-8') == 'VERSION = 2\n'
            assert (app / 'config' / 'aogs.db').read_bytes() == b'user-db'
            assert mod_check.info.current_version == sha_v2
            assert mod_check.info.latest_version == sha_v2
            assert mod_check.info.checked_at > 0

            # Second update when already up to date -> no 'updating' phase, changed=False
            phases2 = []

            async def on_phase2(phase):
                phases2.append(phase)

            job2 = await mod_check.job()
            ok2 = await job2.update(on_phase=on_phase2)
            assert ok2 is True
            assert phases2 == ['downloading']
            assert job2.changed is False

            # RestartStep.update_mod_dep delegates to PipManager.pip_install
            step = RestartStep(worker_manager=mock.Mock(), update_check=uc)
            with mock.patch('deploy.git_updater_bridge.PipManager') as mock_pip_cls:
                mock_pip_cls.return_value.pip_install.return_value = False
                assert await step.update_mod_dep('aogs') is True
                mock_pip_cls.return_value.pip_install.assert_called_once()

        trio.run(_scenario)

        # 4) Dirty non-portable dev workspace refuses auto-reset before 'updating' phase
        dev_dir = tmp_path / 'bridge_dev'
        _git(tmp_path, 'clone', str(bare), str(dev_dir))
        (dev_dir / 'config').mkdir(exist_ok=True)
        (dev_dir / 'config' / 'deploy.yaml').write_text(
            f'Repo:\n  Repository: {bare}\n  Branch: main\n  GitExecutable: git\n',
            encoding='utf-8',
        )
        (dev_dir / 'gui.py').write_text('DIRTY EDIT\n', encoding='utf-8')
        (seed / 'gui.py').write_text('VERSION = 3\n', encoding='utf-8')
        _git(seed, 'add', 'gui.py')
        _git(seed, 'commit', '-m', 'remote v3')
        _git(seed, 'push', 'origin', 'main')

        async def _dirty_scenario():
            dev_job = GitDeployJob(root=dev_dir, name='aogs')
            phases = []

            async def on_phase(phase):
                phases.append(phase)

            with pytest.raises(GitUpdateError, match='未提交改动'):
                await dev_job.update(on_phase=on_phase)
            assert phases == ['downloading']
            assert (dev_dir / 'gui.py').read_text(encoding='utf-8') == 'DIRTY EDIT\n'

        trio.run(_dirty_scenario)

        # 5) Dev workspace ahead of remote reports uptodate and does not reset backward
        ahead_dir = tmp_path / 'bridge_ahead'
        _git(tmp_path, 'clone', str(bare), str(ahead_dir))
        (ahead_dir / 'config').mkdir(exist_ok=True)
        (ahead_dir / 'config' / 'deploy.yaml').write_text(
            f'Repo:\n  Repository: {bare}\n  Branch: main\n  GitExecutable: git\n',
            encoding='utf-8',
        )
        _git(ahead_dir, 'config', 'user.email', 'test@example.com')
        _git(ahead_dir, 'config', 'user.name', 'Test User')
        (ahead_dir / 'gui.py').write_text('AHEAD LOCAL\n', encoding='utf-8')
        _git(ahead_dir, 'add', 'gui.py')
        _git(ahead_dir, 'commit', '-m', 'local ahead')

        async def _ahead_scenario():
            ahead_job = GitDeployJob(root=ahead_dir, name='aogs')
            chk = await ahead_job.check()
            assert chk.uptodate() is True
            phases = []

            async def on_phase(phase):
                phases.append(phase)

            ok = await ahead_job.update(on_phase=on_phase)
            assert ok is True
            assert phases == ['downloading']
            assert ahead_job.changed is False
            assert (ahead_dir / 'gui.py').read_text(encoding='utf-8') == 'AHEAD LOCAL\n'

        trio.run(_ahead_scenario)
    finally:
        update_source.data = saved_update_data


def test_backend_entry_picklable_and_wraps_create_config():
    import pickle

    from deploy.backend_entry import aogs_backend_entry

    data = pickle.dumps(aogs_backend_entry)
    assert pickle.loads(data) is aogs_backend_entry

    events = []

    def fake_create_config(a):
        events.append('create_config')
        return 'cfg'

    def fake_backend_entry(a):
        __import__('alasio.backend.app.asgi', fromlist=['create_config']).create_config(a)
        events.append('backend_entry')

    with mock.patch('alasio.backend.app.asgi.create_config', fake_create_config), \
            mock.patch('deploy.git_updater_bridge.install_git_updater_bridge', side_effect=lambda: events.append('install_bridge')), \
            mock.patch('deploy.alasio_patches.install_alasio_patches', side_effect=lambda: events.append('install_patches')), \
            mock.patch('alasio.backend.entry.backend_entry', fake_backend_entry):
        aogs_backend_entry([])

    assert events == ['create_config', 'install_bridge', 'install_patches', 'backend_entry']


def test_portable_client_sparse_checkout_excludes_dev_and_tests(tmp_path):
    if shutil.which('git') is None:
        pytest.skip('git not available')

    bare, seed = _create_temp_remote(tmp_path)
    layout_files = {
        'tests/test_sample.py': 'def test_ok(): pass\n',
        '.github/workflows/ci.yml': 'name: CI\n',
        'dev_tools/__init__.py': '',
        'dev_tools/import_algs_config.py': '# cli\n',
        'dev_tools/run_task.py': '# cli\n',
        'dev_tools/run_tool.py': '# cli\n',
        'dev_tools/rogue_events/events.json': '{}\n',
        'dev_tools/fixtures/sample.png': 'png-stub',
        'dev_tools/alas_lint.py': '# dev\n',
        'dev_tools/test_rogue_event_selector.js': '// test\n',
    }
    for rel, content in layout_files.items():
        target = seed / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding='utf-8')
    _git(seed, 'add', '.')
    _git(seed, 'commit', '-m', 'add dev and test layout')
    _git(seed, 'push', 'origin', 'main')

    keep_rel = (
        'gui.py',
        'module/__init__.py',
        'dev_tools/__init__.py',
        'dev_tools/import_algs_config.py',
        'dev_tools/run_task.py',
        'dev_tools/run_tool.py',
        'dev_tools/rogue_events/events.json',
    )
    exclude_rel = (
        'tests/test_sample.py',
        '.github/workflows/ci.yml',
        'dev_tools/fixtures/sample.png',
        'dev_tools/alas_lint.py',
        'dev_tools/test_rogue_event_selector.js',
    )

    # 1) Fresh portable bootstrap applies sparse-checkout
    app = _make_portable_stub(tmp_path, str(bare), name='sparse_bootstrap')
    cfg = DeployConfig.load(root=app, create_deploy_yaml=True)
    assert GitManager(cfg).git_install() is True
    for rel in keep_rel:
        assert (app / rel).is_file(), f'Expected runtime file missing: {rel}'
    for rel in exclude_rel:
        assert not (app / rel).exists(), f'Dev/test file leaked into portable client: {rel}'
    assert (app / 'config' / 'aogs.db').read_bytes() == b'user-db'
    assert (app / 'toolkit' / 'python.exe').read_bytes() == b'stub'

    # 2) Existing non-sparse portable install prunes dev/test files even at same HEAD
    old_app = tmp_path / 'sparse_upgrade'
    _git(tmp_path, 'clone', str(bare), str(old_app))
    (old_app / 'toolkit').mkdir()
    (old_app / 'toolkit' / 'python.exe').write_bytes(b'stub')
    (old_app / 'config').mkdir(exist_ok=True)
    (old_app / 'config' / 'aogs.db').write_bytes(b'user-db')
    (old_app / 'config' / 'deploy.yaml').write_text(
        f'Repo:\n  Repository: {bare}\n  Branch: main\n  GitExecutable: git\n'
        'Python:\n  PythonExecutable: ./toolkit/python.exe\n',
        encoding='utf-8',
    )
    assert (old_app / 'tests' / 'test_sample.py').is_file()
    assert (old_app / 'dev_tools' / 'fixtures' / 'sample.png').is_file()

    old_cfg = DeployConfig.load(root=old_app, create_deploy_yaml=False)
    old_mgr = GitManager(old_cfg)
    assert old_mgr.git_install() is False
    for rel in keep_rel:
        assert (old_app / rel).is_file(), f'Expected runtime file missing after prune: {rel}'
    for rel in exclude_rel:
        assert not (old_app / rel).exists(), f'Dev/test file not pruned on upgrade: {rel}'
    assert (old_app / 'config' / 'aogs.db').read_bytes() == b'user-db'

    # Pushing a new commit and applying via fetch_for_update + apply_fetched_head keeps exclusions
    (seed / 'gui.py').write_text('VERSION = 9\n', encoding='utf-8')
    _git(seed, 'add', 'gui.py')
    _git(seed, 'commit', '-m', 'bump v9')
    _git(seed, 'push', 'origin', 'main')
    old_mgr.fetch_for_update()
    old_mgr.apply_fetched_head()
    assert (old_app / 'gui.py').read_text(encoding='utf-8') == 'VERSION = 9\n'
    for rel in exclude_rel:
        assert not (old_app / rel).exists(), f'Dev/test file reappeared after update: {rel}'

    # 3) Dev checkout keeps full repository without sparse-checkout
    dev_dir = tmp_path / 'dev_full'
    _git(tmp_path, 'clone', str(bare), str(dev_dir))
    dev_cfg = DeployConfig(root=dev_dir, repository=str(bare), branch='main', git_executable='git')
    assert dev_cfg.is_portable is False
    GitManager(dev_cfg).git_install()
    for rel in (*keep_rel, *exclude_rel):
        assert (dev_dir / rel).is_file(), f'Dev checkout lost file: {rel}'


def _reset_alasio_scan_state(project_root, *, pool_size=None):
    from alasio.backend.topic._worker import BACKEND_WORKER_MANAGER
    from alasio.config.table.config import AlasioConfigTable
    from alasio.config.table.key import AlasioKeyTable
    from alasio.config.table.scan import ScanTable
    from alasio.db.conn import SQLITE_POOL
    from alasio.ext import env

    SQLITE_POOL.release_all()
    if pool_size is not None:
        SQLITE_POOL.pool_size = pool_size
    ScanTable.singleton_clear()
    AlasioKeyTable.singleton_clear()
    AlasioConfigTable.singleton_clear()
    with BACKEND_WORKER_MANAGER._lock:
        BACKEND_WORKER_MANAGER.state.clear()
    env.PROJECT_ROOT = project_root


def test_alasio_patch_config_rename_unicode_case_only_and_pool_size_one(tmp_path):
    import os
    import time

    from alasio.config.table.config import AlasioConfigTable
    from alasio.config.table.key import AlasioKeyTable
    from alasio.config.table.scan import ConfigInfo, ScanTable
    from alasio.db.conn import SQLITE_POOL
    from alasio.ext import env
    from alasio.ext.path import PathStr
    from deploy.alasio_patches import install_alasio_patches

    old_root = env.PROJECT_ROOT
    old_pool_size = SQLITE_POOL.pool_size
    try:
        _reset_alasio_scan_state(PathStr.new(str(tmp_path)), pool_size=1)
        install_alasio_patches()
        assert install_alasio_patches() is False

        AlasioKeyTable('aogs').mod_set('aogs')
        AlasioKeyTable('bar').mod_set('aogs')
        scan_table = ScanTable()
        initial = scan_table.scan()
        orig_gid, orig_iid, orig_mod = initial['aogs'].gid, initial['aogs'].iid, initial['aogs'].mod

        # Unicode rename must finish immediately even with pool_size=1 (no self-deadlock).
        t0 = time.monotonic()
        scan_table.config_rename('aogs', '苍雾')
        assert time.monotonic() - t0 < 2.0
        assert not (tmp_path / 'config' / 'aogs.db').exists()
        assert (tmp_path / 'config' / '苍雾.db').is_file()

        SQLITE_POOL.release_all()
        AlasioKeyTable.singleton_clear()
        AlasioConfigTable.singleton_clear()
        ScanTable.singleton_clear()
        after = ScanTable().scan()
        assert 'aogs' not in after
        assert after['苍雾'].mod == orig_mod
        assert after['苍雾'].gid == orig_gid
        assert after['苍雾'].iid == orig_iid

        # Case-only rename on Windows must succeed without collision error.
        if os.name == 'nt':
            ScanTable().config_rename('bar', 'Bar')
            entries = os.listdir(tmp_path / 'config')
            assert 'Bar.db' in entries

        # Orphan stale row for target name in gui.db must not trigger UNIQUE constraint failure.
        table = ScanTable()
        with table.cursor() as c:
            table.insert_row(ConfigInfo(name='目标', mod='aogs', gid=99, iid=1), _cursor_=c)
            c.commit()
        table.config_rename('苍雾', '目标')
        assert (tmp_path / 'config' / '目标.db').is_file()
        assert not (tmp_path / 'config' / '苍雾.db').exists()
    finally:
        _reset_alasio_scan_state(old_root, pool_size=old_pool_size)


def test_alasio_patch_config_rename_migrates_instance_state(tmp_path):
    import hashlib
    import json
    import os

    from alasio.config.table.key import AlasioKeyTable
    from alasio.config.table.scan import ScanTable
    from alasio.db.conn import SQLITE_POOL
    from alasio.ext import env
    from alasio.ext.path import PathStr
    from deploy.alasio_patches import install_alasio_patches
    from module.config.utils import filepath_config

    old_root = env.PROJECT_ROOT
    old_pool_size = SQLITE_POOL.pool_size
    try:
        _reset_alasio_scan_state(PathStr.new(str(tmp_path)), pool_size=1)
        install_alasio_patches()
        AlasioKeyTable('aogs').mod_set('aogs')
        AlasioKeyTable('bar').mod_set('aogs')

        state_dir = tmp_path / 'config' / 'state'
        boss_dir = state_dir / 'lostsword_boss'
        boss_dir.mkdir(parents=True, exist_ok=True)
        (state_dir / 'resonance_aogs.json').write_text(
            json.dumps({'profit_log': {'days': {'2026-12-30': 123}}, 'prison': {'ok': True}}, ensure_ascii=False),
            encoding='utf-8',
        )
        (state_dir / 'resonance_trade_state_aogs.json').write_text(
            json.dumps({'target_city': '岚心城'}, ensure_ascii=False),
            encoding='utf-8',
        )
        old_boss_key = hashlib.sha256(
            os.path.normcase(os.path.normpath(filepath_config('aogs'))).encode('utf-8')
        ).hexdigest()
        new_boss_key = hashlib.sha256(
            os.path.normcase(os.path.normpath(filepath_config('唢呐'))).encode('utf-8')
        ).hexdigest()
        (boss_dir / f'{old_boss_key}.json').write_text('{"day": "2026-12-30"}', encoding='utf-8')
        (state_dir / 'emulator_queue.json').write_text(
            json.dumps({'order': ['aogs', '交错'], 'members': ['aogs']}, ensure_ascii=False),
            encoding='utf-8',
        )
        (state_dir / 'resonance_bar.json').write_text('{"profile": {"maxLot": 900}}', encoding='utf-8')

        ScanTable().config_rename('aogs', '唢呐')

        assert not (state_dir / 'resonance_aogs.json').exists()
        moved = json.loads((state_dir / 'resonance_唢呐.json').read_text(encoding='utf-8'))
        assert moved['profit_log']['days']['2026-12-30'] == 123
        assert moved['prison'] == {'ok': True}
        assert not (state_dir / 'resonance_trade_state_aogs.json').exists()
        assert (state_dir / 'resonance_trade_state_唢呐.json').is_file()
        assert not (boss_dir / f'{old_boss_key}.json').exists()
        assert (boss_dir / f'{new_boss_key}.json').is_file()
        queue_data = json.loads((state_dir / 'emulator_queue.json').read_text(encoding='utf-8'))
        assert queue_data['order'] == ['唢呐', '交错']
        assert queue_data['members'] == ['唢呐']

        if os.name == 'nt':
            ScanTable().config_rename('bar', 'Bar')
            assert 'resonance_Bar.json' in os.listdir(state_dir)
            assert json.loads((state_dir / 'resonance_Bar.json').read_text(encoding='utf-8'))['profile']['maxLot'] == 900
    finally:
        _reset_alasio_scan_state(old_root, pool_size=old_pool_size)


def test_alasio_patch_config_rename_and_del_reject_active_worker(tmp_path):
    import time

    from alasio.backend.reactive.event import RpcValueError
    from alasio.backend.topic._worker import BACKEND_WORKER_MANAGER
    from alasio.backend.worker.manager import WorkerState
    from alasio.config.table.key import AlasioKeyTable
    from alasio.config.table.scan import ScanTable
    from alasio.db.conn import SQLITE_POOL
    from alasio.ext import env
    from alasio.ext.path import PathStr
    from deploy.alasio_patches import install_alasio_patches

    old_root = env.PROJECT_ROOT
    old_pool_size = SQLITE_POOL.pool_size
    try:
        _reset_alasio_scan_state(PathStr.new(str(tmp_path)))
        install_alasio_patches()

        AlasioKeyTable('aogs').mod_set('aogs')
        scan_table = ScanTable()
        scan_table.scan()

        # Active running worker must be rejected immediately for rename and delete.
        with BACKEND_WORKER_MANAGER._lock:
            BACKEND_WORKER_MANAGER.state['aogs'] = WorkerState(mod='aogs', config='aogs', state='running')

        t0 = time.monotonic()
        with pytest.raises(RpcValueError, match='正在运行中'):
            scan_table.config_rename('aogs', '苍雾')
        assert time.monotonic() - t0 < 0.5
        assert (tmp_path / 'config' / 'aogs.db').is_file()

        t0 = time.monotonic()
        with pytest.raises(RpcValueError, match='正在运行中'):
            scan_table.config_del('aogs')
        assert time.monotonic() - t0 < 0.5
        assert (tmp_path / 'config' / 'aogs.db').is_file()

        # Parked restarting worker must also be rejected.
        with BACKEND_WORKER_MANAGER._lock:
            BACKEND_WORKER_MANAGER.state['aogs'] = WorkerState(mod='aogs', config='aogs', state='restarting')
        with pytest.raises(RpcValueError, match='restarting'):
            scan_table.config_rename('aogs', '苍雾')

        # Stopped error worker without live process may be renamed and stale state is cleared.
        with BACKEND_WORKER_MANAGER._lock:
            BACKEND_WORKER_MANAGER.state['aogs'] = WorkerState(
                mod='aogs', config='aogs', state='error', process=None
            )
        scan_table.config_rename('aogs', '苍雾')
        assert (tmp_path / 'config' / '苍雾.db').is_file()
        assert 'aogs' not in BACKEND_WORKER_MANAGER.state
    finally:
        _reset_alasio_scan_state(old_root, pool_size=old_pool_size)


def test_alasio_patch_config_rename_and_del_locked_file_fast_fail(tmp_path):
    import os
    import time

    from alasio.backend.reactive.event import RpcValueError
    from alasio.config.table.key import AlasioKeyTable
    from alasio.config.table.scan import ScanTable
    from alasio.db.conn import SQLITE_POOL
    from alasio.ext import env
    from alasio.ext.path import PathStr
    from deploy import alasio_patches
    from deploy.patches import scan_table as scan_table_patch

    assert sum(scan_table_patch._FILE_OP_RETRY_DELAYS) < 2.0

    old_root = env.PROJECT_ROOT
    old_pool_size = SQLITE_POOL.pool_size
    try:
        _reset_alasio_scan_state(PathStr.new(str(tmp_path)))
        alasio_patches.install_alasio_patches()

        AlasioKeyTable('aogs').mod_set('aogs')
        scan_table = ScanTable()
        scan_table.scan()

        # Persistent PermissionError fails fast with RpcValueError instead of hanging >5s.
        t0 = time.monotonic()
        with mock.patch.object(os, 'name', 'nt'), \
                mock.patch.object(scan_table_patch, '_FILE_OP_RETRY_DELAYS', (0.01, 0.02)), \
                mock.patch('deploy.alasio_patches.os.rename', side_effect=PermissionError(13, 'in use')):
            with pytest.raises(RpcValueError, match='占用'):
                scan_table.config_rename('aogs', '苍雾')
        assert time.monotonic() - t0 < 1.0
        assert (tmp_path / 'config' / 'aogs.db').is_file()

        t0 = time.monotonic()
        with mock.patch.object(os, 'name', 'nt'), \
                mock.patch.object(scan_table_patch, '_FILE_OP_RETRY_DELAYS', (0.01, 0.02)), \
                mock.patch('deploy.alasio_patches.os.unlink', side_effect=PermissionError(13, 'in use')):
            with pytest.raises(RpcValueError, match='占用'):
                scan_table.config_del('aogs')
        assert time.monotonic() - t0 < 1.0
        assert (tmp_path / 'config' / 'aogs.db').is_file()

        # Transient PermissionError (fails once, succeeds on retry) completes cleanly.
        real_rename = os.rename
        calls = {'n': 0}

        def _flaky_rename(src, dst):
            calls['n'] += 1
            if calls['n'] == 1:
                raise PermissionError(13, 'transient lock')
            return real_rename(src, dst)

        with mock.patch.object(os, 'name', 'nt'), \
                mock.patch.object(scan_table_patch, '_FILE_OP_RETRY_DELAYS', (0.01, 0.02)), \
                mock.patch('deploy.alasio_patches.os.rename', side_effect=_flaky_rename):
            scan_table.config_rename('aogs', '苍雾')
        assert calls['n'] == 2
        assert (tmp_path / 'config' / '苍雾.db').is_file()
    finally:
        _reset_alasio_scan_state(old_root, pool_size=old_pool_size)


def test_alasio_patch_queue_api_and_frontend_overlay(tmp_path):
    import gzip
    import hashlib
    import json
    from datetime import datetime, timezone
    from types import SimpleNamespace

    import trio
    from starlette.requests import Request

    from alasio.backend.app import frontend as frontend_mod
    from alasio.backend.topic._worker import WorkerSource
    from alasio.backend.topic.que import TaskQueueSource, TaskRunningSource
    from alasio.backend.topic.scan import ConfigScanSource
    from alasio.config.entry.loader import MOD_LOADER
    from alasio.config.entry.model import TaskItem
    from alasio.config.entry.preload import MOD_PRELOAD
    from deploy import alasio_patches

    alasio_patches.install_alasio_patches()
    assert alasio_patches.install_alasio_patches() is False

    # 1) Verify FrontendSite._prepare injects external CSS/JS without inline script or CSP change.
    frontend_dir = tmp_path / 'alasio' / 'deploy_data' / 'frontend'
    frontend_dir.mkdir(parents=True)
    html = (
        '<!doctype html><html><head>'
        '<meta http-equiv="content-security-policy" content="default-src \'self\'; script-src \'self\'">'
        '</head><body><div id="app"></div></body></html>'
    )
    html_bytes = html.encode('utf-8')
    (frontend_dir / 'index.html').write_bytes(html_bytes)
    record = SimpleNamespace(size=len(html_bytes), sha1=hashlib.sha1(html_bytes).digest())
    site = frontend_mod.FrontendSite(root=str(tmp_path), manifest='alasio/deploy_data/frontend-manifest.pack')
    orig_body = site._prepare('index.html', record)
    decoded = (gzip.decompress(orig_body.body) if orig_body.encoding == 'gzip' else orig_body.body).decode('utf-8')
    assert '<link rel="stylesheet" href="/aogs_ui/queue_ui.css" />' in decoded
    assert '<script defer src="/aogs_ui/queue_ui.js"></script>' in decoded
    assert decoded.count('<script') == 1
    assert "script-src 'self'" in orig_body.csp
    assert orig_body.digest != hashlib.sha1(html_bytes).hexdigest()

    # 2) Verify overlay asset route serves queue_ui.css & queue_ui.js and blocks unknown names.
    async def _check_overlay():
        req_css = Request({'type': 'http', 'method': 'GET', 'path': '/aogs_ui/queue_ui.css', 'headers': [], 'path_params': {'filename': 'queue_ui.css'}})
        resp_css = await alasio_patches._aogs_overlay_asset(req_css)
        assert resp_css.status_code == 200
        assert 'aogs-q-modal' in resp_css.body.decode('utf-8')

        req_js = Request({'type': 'http', 'method': 'GET', 'path': '/aogs_ui/queue_ui.js', 'headers': [], 'path_params': {'filename': 'queue_ui.js'}})
        resp_js = await alasio_patches._aogs_overlay_asset(req_js)
        assert resp_js.status_code == 200
        assert '/api/aogs/queue' in resp_js.body.decode('utf-8')

        req_bad = Request({'type': 'http', 'method': 'GET', 'path': '/aogs_ui/nope.js', 'headers': [], 'path_params': {'filename': 'nope.js'}})
        resp_bad = await alasio_patches._aogs_overlay_asset(req_bad)
        assert resp_bad.status_code == 404

    trio.run(_check_overlay)

    # 3) Verify /api/aogs/queue returns Chinese names, excludes running from pending, handles 404.
    scan_src = ConfigScanSource()
    saved_scan = scan_src.data
    worker_src = WorkerSource()
    saved_worker = worker_src.data
    saved_mod_loader_root = MOD_LOADER.root
    q_src = TaskQueueSource('苍雾')
    r_src = TaskRunningSource('苍雾')
    saved_q_data = q_src.data
    saved_r_data = r_src.data
    now_dt = datetime(2026, 12, 28, 13, 0, 0, tzinfo=timezone.utc)
    later_dt = datetime(2026, 12, 28, 21, 0, 0, tzinfo=timezone.utc)

    try:
        scan_src.data = {'苍雾': SimpleNamespace(mod='aogs')}
        worker_src.data = {'苍雾': 'running'}
        q_src.data = {
            'pending': [
                TaskItem(TaskName='LostswordTreasure', NextRun=now_dt),
                TaskItem(TaskName='LostswordSummon', NextRun=now_dt),
            ],
            'waiting': [
                TaskItem(TaskName='HazeworldMail', NextRun=later_dt),
            ],
        }
        r_src.data = 'LostswordTreasure'

        async def _noop_reinit(*args, **kwargs):
            return None

        async def _noop_wait(*args, **kwargs):
            return None

        async def _check_api():
            with mock.patch.object(q_src, 'reinit', side_effect=_noop_reinit), \
                    mock.patch.object(scan_src, 'reinit', side_effect=_noop_reinit), \
                    mock.patch.object(MOD_PRELOAD, 'wait', side_effect=_noop_wait):
                req_ok = Request({
                    'type': 'http',
                    'method': 'GET',
                    'path': '/api/aogs/queue',
                    'query_string': 'config=%E8%8B%8D%E9%9B%BE&lang=zh-CN'.encode('ascii'),
                    'headers': [],
                })
                resp_ok = await alasio_patches._aogs_queue_endpoint(req_ok)
                assert resp_ok.status_code == 200
                payload = json.loads(resp_ok.body.decode('utf-8'))
                assert payload['config'] == '苍雾'
                assert payload['worker_state'] == 'running'
                assert payload['running']['key'] == 'LostswordTreasure'
                assert payload['running']['name'] == '失落·宝藏探索'
                assert payload['running']['game_name'] == '失落之剑'
                assert [x['key'] for x in payload['pending']] == ['LostswordSummon']
                assert payload['pending'][0]['name'] == '失落·每日免费召唤'
                assert payload['waiting'][0]['key'] == 'HazeworldMail'
                assert payload['waiting'][0]['name'] == '苍雾·邮件'
                assert payload['waiting'][0]['nav'] == 'hazeworld'
                assert payload['waiting'][0]['card'] == 'card-HazeworldMail-HazeworldMail'
                assert payload['pending_total'] == 1
                assert payload['waiting_total'] == 1

                req_missing = Request({
                    'type': 'http',
                    'method': 'GET',
                    'path': '/api/aogs/queue',
                    'query_string': b'config=missing_cfg&lang=zh-CN',
                    'headers': [],
                })
                resp_missing = await alasio_patches._aogs_queue_endpoint(req_missing)
                assert resp_missing.status_code == 404

        trio.run(_check_api)

        # 4) Verify real create_app() route order & ASGI router dispatch
        #    (Starlette normalizes app.mount('/', ..., name='static') to path == '').
        from alasio.backend.app import app as app_mod

        real_app = app_mod.create_app()
        route_paths = [getattr(r, 'path', None) for r in real_app.routes]
        route_names = [getattr(r, 'name', None) for r in real_app.routes]
        idx_queue = route_paths.index('/api/aogs/queue')
        idx_api_catchall = route_paths.index('/api/{path:path}')
        idx_overlay = route_paths.index('/aogs_ui/{filename}')
        idx_static = route_names.index('static')
        assert idx_queue < idx_api_catchall
        assert idx_overlay < idx_static

        async def _dispatch_router(path, query_string=b''):
            messages = []

            async def receive():
                return {'type': 'http.request', 'body': b'', 'more_body': False}

            async def send(msg):
                messages.append(msg)

            scope = {
                'type': 'http',
                'asgi': {'version': '3.0'},
                'http_version': '1.1',
                'method': 'GET',
                'scheme': 'http',
                'path': path,
                'raw_path': path.encode('ascii'),
                'query_string': query_string,
                'headers': [],
                'client': ('127.0.0.1', 12345),
                'server': ('127.0.0.1', 22277),
            }
            await real_app.router(scope, receive, send)
            start = next(m for m in messages if m['type'] == 'http.response.start')
            body = b''.join(m.get('body', b'') for m in messages if m['type'] == 'http.response.body')
            headers = {k.decode('latin-1').lower(): v.decode('latin-1') for k, v in start.get('headers', ())}
            return start['status'], headers, body

        async def _check_real_routes():
            status, headers, body = await _dispatch_router('/aogs_ui/queue_ui.css')
            assert status == 200
            assert 'text/css' in headers.get('content-type', '')
            assert b'aogs-q-modal' in body

            status, headers, body = await _dispatch_router('/aogs_ui/queue_ui.js')
            assert status == 200
            assert 'javascript' in headers.get('content-type', '')
            assert b'/api/aogs/queue' in body

            status, _, _ = await _dispatch_router('/aogs_ui/unknown.js')
            assert status == 404

            with mock.patch.object(q_src, 'reinit', side_effect=_noop_reinit), \
                    mock.patch.object(scan_src, 'reinit', side_effect=_noop_reinit), \
                    mock.patch.object(MOD_PRELOAD, 'wait', side_effect=_noop_wait):
                status, _, body = await _dispatch_router(
                    '/api/aogs/queue', b'config=%E8%8B%8D%E9%9B%BE&lang=zh-CN'
                )
            assert status == 200
            assert json.loads(body.decode('utf-8'))['running']['name'] == '失落·宝藏探索'

        trio.run(_check_real_routes)

        # 5) Verify new Aogs API routes sit before /api/{path:path} and work end-to-end
        expected_api_paths = [
            '/api/aogs/queue',
            '/api/aogs/serial-queue',
            '/api/aogs/serial-queue/config',
            '/api/aogs/serial-queue/resume',
            '/api/aogs/serial-queue/clear-failure',
            '/api/aogs/serial-queue/start',
            '/api/aogs/serial-queue/stop',
            '/api/aogs/rogue-events',
            '/api/aogs/rogue-events/',
            '/api/aogs/rogue-events/index.html',
            '/api/aogs/rogue-events/events.js',
            '/api/aogs/rogue-events/picks',
            '/api/aogs/resonance-status',
            '/api/aogs/game/run-now',
            '/api/aogs/tool/status',
            '/api/aogs/tool/start',
            '/api/aogs/tool/stop',
        ]
        for api_path in expected_api_paths:
            assert api_path in route_paths, f'Missing route: {api_path}'
            assert route_paths.index(api_path) < idx_api_catchall, (
                f'Route {api_path} must precede /api/{{path:path}}'
            )

        from module.scheduler.emulator_queue import EmulatorQueue

        async def _dispatch_json(method, path, payload=None, query_string=b''):
            body_bytes = json.dumps(payload).encode('utf-8') if payload is not None else b''
            messages = []
            sent = False

            async def receive():
                nonlocal sent
                if sent:
                    return {'type': 'http.request', 'body': b'', 'more_body': False}
                sent = True
                return {'type': 'http.request', 'body': body_bytes, 'more_body': False}

            async def send(msg):
                messages.append(msg)

            headers = []
            if payload is not None:
                headers.append((b'content-type', b'application/json'))
            scope = {
                'type': 'http',
                'asgi': {'version': '3.0'},
                'http_version': '1.1',
                'method': method,
                'scheme': 'http',
                'path': path,
                'raw_path': path.encode('ascii'),
                'query_string': query_string,
                'headers': headers,
                'client': ('127.0.0.1', 12345),
                'server': ('127.0.0.1', 22277),
            }
            await real_app.router(scope, receive, send)
            start = next(m for m in messages if m['type'] == 'http.response.start')
            body = b''.join(m.get('body', b'') for m in messages if m['type'] == 'http.response.body')
            resp_headers = {k.decode('latin-1').lower(): v.decode('latin-1') for k, v in start.get('headers', ())}
            return start['status'], resp_headers, body

        async def _check_extended_apis():
            # Queue endpoint skips reinit() when subscribers are active and data exists,
            # filters ARCHIVED_TASKS, and includes card_title + serial_queue summary.
            q_src.data = {
                'pending': [
                    TaskItem(TaskName='Hazeworldevent', NextRun=now_dt),
                    TaskItem(TaskName='LostswordSummon', NextRun=now_dt),
                ],
                'waiting': [
                    TaskItem(TaskName='HazeworldMail', NextRun=later_dt),
                ],
            }
            q_src._subscribers.add(object())
            reinit_mock = mock.AsyncMock()
            try:
                with mock.patch.object(q_src, 'reinit', reinit_mock), \
                        mock.patch.object(scan_src, 'reinit', side_effect=_noop_reinit), \
                        mock.patch.object(MOD_PRELOAD, 'wait', side_effect=_noop_wait):
                    status, _, body = await _dispatch_json(
                        'GET', '/api/aogs/queue', query_string=b'config=%E8%8B%8D%E9%9B%BE&lang=zh-CN'
                    )
                    assert status == 200
                    reinit_mock.assert_not_called()
                    payload = json.loads(body.decode('utf-8'))
                    assert all(x['key'] != 'Hazeworldevent' for x in payload['pending'])
                    assert 'card_title' in payload['waiting'][0]
                    assert 'serial_queue' in payload and 'halted' in payload['serial_queue']
                    sq = payload['serial_queue']
                    assert 'holder_count' in sq and 'waiter_count' in sq and 'running_count' in sq
                    assert sq['running_count'] == 1

                    # refresh=1 forces reinit
                    status, _, _ = await _dispatch_json(
                        'GET', '/api/aogs/queue',
                        query_string=b'config=%E8%8B%8D%E9%9B%BE&lang=zh-CN&refresh=1',
                    )
                    assert status == 200
                    reinit_mock.assert_called_once()
            finally:
                q_src._subscribers.clear()

            # Serial queue APIs round-trip against a temp EmulatorQueue
            tmp_q = EmulatorQueue(
                config_path=str(tmp_path / 'eq.json'),
                runtime_path=str(tmp_path / 'eq_rt.json'),
                pid_alive_fn=lambda _pid: True,
                stop_emulator_fn=lambda _name: True,
                probe_running_fn=lambda _t, _c: False,
            )
            tmp_q.save_config({'enabled': True, 'max_emulators': 1, 'order': ['苍雾']})
            tmp_q.halt('instA', kind='shutdown', reason='test halt')
            tmp_q.fail('instB', 'test fail')
            with mock.patch('module.scheduler.emulator_queue.emulator_queue', tmp_q), \
                    mock.patch('deploy.patches.serial_hooks._cleanup_idle_emulators_async'):
                status, _, body = await _dispatch_json(
                    'GET', '/api/aogs/serial-queue', query_string=b'lang=zh-CN'
                )
                assert status == 200
                data = json.loads(body.decode('utf-8'))
                assert data['ok'] is True
                assert data['status']['halted'] is True
                assert data['ordered_instances'] == ['苍雾']
                assert len(data['rows']) == 1
                assert data['rows'][0]['name'] == '苍雾'
                assert data['rows'][0]['queue_state'] in ('running', 'idle', 'holding', 'waiting', 'failed', 'error', 'closing', 'halted_waiting')

                status, _, body = await _dispatch_json(
                    'POST', '/api/aogs/serial-queue/config',
                    payload={
                        'enabled': True,
                        'max_emulators': 2,
                        'close_emulator_on_manual_stop': True,
                        'order': ['苍雾'],
                        'members': ['苍雾'],
                    },
                )
                assert status == 200
                cfg_resp = json.loads(body.decode('utf-8'))
                st_cfg = cfg_resp['status']['config']
                assert st_cfg['enabled'] is True
                assert st_cfg['max_emulators'] == 2
                assert st_cfg['close_emulator_on_manual_stop'] is True
                assert st_cfg['order'] == ['苍雾']
                assert st_cfg['members'] == ['苍雾']
                assert cfg_resp['ordered_instances'] == ['苍雾']
                assert len(cfg_resp['rows']) == 1

                status, _, _ = await _dispatch_json(
                    'POST', '/api/aogs/serial-queue/config',
                    payload={'max_emulators': 0},
                )
                assert status == 400

                status, _, body = await _dispatch_json('POST', '/api/aogs/serial-queue/resume', payload={})
                assert status == 200
                resume_resp = json.loads(body.decode('utf-8'))
                assert resume_resp['status']['halted'] is False
                assert 'rows' in resume_resp

                status, _, body = await _dispatch_json(
                    'POST', '/api/aogs/serial-queue/clear-failure',
                    payload={'instance': 'instB'},
                )
                assert status == 200
                assert 'instB' not in json.loads(body.decode('utf-8'))['status']['failures']

                # Start/stop endpoints (single + all, all-stop clears halt)
                fake_sq_mgr = mock.Mock()
                fake_sq_mgr.worker_start.return_value = (True, 'ok')
                fake_sq_mgr.worker_kill.return_value = (True, 'ok')
                fake_sq_mgr.worker_scheduler_stop.return_value = (True, 'ok')
                with mock.patch('alasio.backend.topic._worker.BACKEND_WORKER_MANAGER', fake_sq_mgr), \
                        mock.patch('deploy.patches.serial_hooks._cleanup_idle_emulators_async'):
                    status, _, body = await _dispatch_json(
                        'POST', '/api/aogs/serial-queue/start',
                        payload={'instance': '苍雾'},
                    )
                    assert status == 200
                    assert json.loads(body.decode('utf-8'))['started'] == ['苍雾']
                    fake_sq_mgr.worker_start.assert_called_once()

                    fake_sq_mgr.worker_start.reset_mock()
                    status, _, body = await _dispatch_json(
                        'POST', '/api/aogs/serial-queue/start',
                        payload={'all': True},
                    )
                    assert status == 200
                    assert json.loads(body.decode('utf-8'))['started'] == ['苍雾']

                    # Simulate halted state and running worker for stop-all
                    tmp_q.halt('苍雾', kind='manual_stop', reason='paused')
                    worker_src.data['苍雾'] = 'running'
                    status, _, body = await _dispatch_json(
                        'POST', '/api/aogs/serial-queue/stop',
                        payload={'all': True},
                    )
                    assert status == 200
                    stop_resp = json.loads(body.decode('utf-8'))
                    assert stop_resp['stopped'] == ['苍雾']
                    assert stop_resp['status']['halted'] is False
                    fake_sq_mgr.worker_kill.assert_called_once_with('苍雾')

                    fake_sq_mgr.worker_kill.reset_mock()
                    status, _, body = await _dispatch_json(
                        'POST', '/api/aogs/serial-queue/stop',
                        payload={'instance': '苍雾'},
                    )
                    assert status == 200
                    assert json.loads(body.decode('utf-8'))['stopped'] == ['苍雾']
                    fake_sq_mgr.worker_kill.assert_called_once_with('苍雾')
                    worker_src.data['苍雾'] = 'idle'

            # Rogue event selector redirect, static serving, and picks GET/POST round-trip
            status, headers, _ = await _dispatch_json('GET', '/api/aogs/rogue-events')
            assert status == 307
            assert headers.get('location') == '/api/aogs/rogue-events/'

            status, headers, body = await _dispatch_json('GET', '/api/aogs/rogue-events/')
            assert status == 200
            assert 'text/html' in headers.get('content-type', '')
            assert b'EVENTS_DATA' in body

            status, headers, _ = await _dispatch_json('GET', '/api/aogs/rogue-events/events.js')
            assert status == 200
            assert 'javascript' in headers.get('content-type', '')

            picks_file = tmp_path / 'rogue_event_picks.json'
            with mock.patch('module.chaoszero.rogue.events.EVENT_PICKS_FILE', str(picks_file)), \
                    mock.patch('module.chaoszero.rogue.events.EVENT_PICKS_LEGACY', str(tmp_path / 'missing_legacy.json')):
                status, _, body = await _dispatch_json(
                    'POST', '/api/aogs/rogue-events/picks',
                    payload={'version': 1, 'picks': {'uk_904_s01_06b': {'priority': [1, 2]}}},
                )
                assert status == 200
                assert json.loads(body.decode('utf-8'))['count'] == 1

                status, _, body = await _dispatch_json('GET', '/api/aogs/rogue-events/picks')
                assert status == 200
                picked = json.loads(body.decode('utf-8'))
                assert picked['source'] == 'user'
                assert picked['picks']['uk_904_s01_06b'] == {'priority': [1, 2]}

                status, _, _ = await _dispatch_json(
                    'POST', '/api/aogs/rogue-events/picks',
                    payload={'version': 2, 'picks': {}},
                )
                assert status == 400

            # Resonance status endpoint handles missing/empty state stores safely
            with mock.patch.object(scan_src, 'reinit', side_effect=_noop_reinit), \
                    mock.patch.object(MOD_PRELOAD, 'wait', side_effect=_noop_wait):
                status, _, body = await _dispatch_json(
                    'GET', '/api/aogs/resonance-status', query_string=b'config=%E8%8B%8D%E9%9B%BE'
                )
                assert status == 200
                r_payload = json.loads(body.decode('utf-8'))
                assert r_payload['ok'] is True
                assert r_payload.get('python_cmd')
                for key in ('market', 'profit', 'dispatch', 'material_planner', 'winter_tower', 'prison', 'raw_balance'):
                    assert key in r_payload
                assert isinstance(r_payload['raw_balance'], list)
                assert r_payload['prison'] is None or 'has_data' in r_payload['prison']

            # Game run-now endpoint uses Mod native batch set and broadcasts ConfigArg events
            batch_events = []
            broadcast_calls = []

            def _fake_schedule(_cfg_name):
                return (
                    [TaskItem(TaskName='HazeworldMail', NextRun=now_dt),
                     TaskItem(TaskName='Hazeworldevent', NextRun=now_dt)],
                    [TaskItem(TaskName='LostswordMail', NextRun=later_dt)],
                )

            def _fake_batch_set(_cfg_name, events):
                batch_events.extend(events)
                return True, events

            def _fake_broadcast(cfg_name, responses):
                broadcast_calls.append((cfg_name, responses))

            fake_mgr = mock.Mock()
            fake_mgr.worker_start.return_value = (True, 'ok')
            target_mod = MOD_LOADER.dict_mod['aogs']
            with mock.patch.object(target_mod, 'get_task_schedule', side_effect=_fake_schedule), \
                    mock.patch.object(target_mod, 'config_batch_set', side_effect=_fake_batch_set), \
                    mock.patch('alasio.backend.topic._config_event.on_config_event', side_effect=_fake_broadcast), \
                    mock.patch.object(q_src, 'reinit', side_effect=_noop_reinit), \
                    mock.patch.object(MOD_PRELOAD, 'wait', side_effect=_noop_wait), \
                    mock.patch('alasio.backend.topic._worker.BACKEND_WORKER_MANAGER', fake_mgr):
                status, _, body = await _dispatch_json(
                    'POST', '/api/aogs/game/run-now',
                    payload={'config': '苍雾', 'game': 'hazeworld', 'start': True},
                )
                assert status == 200
                r_data = json.loads(body.decode('utf-8'))
                assert r_data['ok'] is True
                assert r_data['triggered'] == ['HazeworldMail']
                assert [e.task for e in batch_events] == ['HazeworldMail']
                assert len(broadcast_calls) == 1
                assert broadcast_calls[0][0] == '苍雾'
                assert [e.task for e in broadcast_calls[0][1]] == ['HazeworldMail']

        trio.run(_check_extended_apis)

        # 6) Verify queue_ui.js fixes: scoped jumpToTask, refresh=1, config reset, double-click guard, iframe
        js_src = (Path(__file__).resolve().parents[1] / 'deploy' / 'frontend_overlay' / 'queue_ui.js').read_text(
            encoding='utf-8'
        )
        assert "trig.closest('[data-slot=\"accordion-item\"]')" in js_src
        assert "container.querySelectorAll('[data-slot=\"button\"]')" in js_src
        assert '&refresh=1' in js_src
        assert 'toolsData = null;' in js_src
        assert 'runGamePending' in js_src
        assert "document.createElement('iframe')" in js_src
        assert "frame.src = '/api/aogs/rogue-events/';" in js_src
        assert 'aogs-header-serial-btn' in js_src
        assert '/api/aogs/serial-queue/start' in js_src
        assert '/api/aogs/serial-queue/stop' in js_src
    finally:
        scan_src.data = saved_scan
        worker_src.data = saved_worker
        q_src.data = saved_q_data
        r_src.data = saved_r_data
        MOD_LOADER.root = saved_mod_loader_root


def test_alasio_worker_serial_hooks(tmp_path):
    """Verify WorkerManager & lifespan hooks installed by alasio_patches."""
    import contextlib
    import threading
    import time
    import trio
    from alasio.backend.app import app as app_mod
    from alasio.backend.worker.manager import WorkerManager
    from deploy import alasio_patches
    from module.scheduler.emulator_queue import EmulatorQueue

    class _DummyState:
        def __init__(self, config, state='running', pending_restart=False):
            self.config = config
            self.state = state
            self.pending_restart = pending_restart
            self.process = None

    class _DummyManager:
        def __init__(self):
            self._lock = threading.Lock()
            self.state = {}
            self.infos = []

        def on_worker_info(self, config, msg):
            self.infos.append((config, msg))

    stopped = []
    targets = {
        'a': {'serial': '127.0.0.1:5555'},
        'b': {'serial': '127.0.0.1:5557'},
    }
    stop_result = {'ok': True}
    tmp_q = EmulatorQueue(
        config_path=str(tmp_path / 'eq_hooks.json'),
        runtime_path=str(tmp_path / 'eq_hooks_rt.json'),
        pid_alive_fn=lambda _pid: True,
        target_reader_fn=lambda name: targets.get(name, {}),
        stop_emulator_fn=lambda name: (stopped.append(name), stop_result['ok'])[1],
    )

    saved_lifespan = app_mod.lifespan
    saved_methods = {
        name: getattr(WorkerManager, name)
        for name in (
            'worker_start',
            'worker_scheduler_stop',
            'worker_scheduler_continue',
            'worker_kill',
            'worker_force_kill',
            '_handle_disconnect',
        )
    }

    started_calls = []
    disconnect_target_state = {'val': 'idle'}
    force_kill_calls = []

    @contextlib.asynccontextmanager
    async def _fake_orig_lifespan(_app):
        yield

    def _fake_worker_start(self, mod, config, project_root='', mod_root='', path_main=''):
        started_calls.append(config)
        self.state[config] = _DummyState(config, state='starting')
        return True, 'ok'

    def _fake_sched_stop(self, config, restart_resume=False):
        self.state[config].state = 'scheduler-stopping'
        return True, 'ok'

    def _fake_sched_continue(self, config):
        self.state[config].state = 'running'
        return True, 'ok'

    def _fake_worker_kill(self, config, restart_resume=False):
        # Simulate escalation into worker_force_kill on config 'esc'
        if config == 'esc':
            return WorkerManager.worker_force_kill(self, config, restart_resume=restart_resume)
        self.state[config].state = 'idle'
        return True, 'ok'

    def _fake_worker_force_kill(self, config, restart_resume=False):
        force_kill_calls.append(config)
        self.state[config].state = 'idle'
        return True, 'ok'

    def _fake_handle_disconnect(self, state):
        state.state = disconnect_target_state['val']

    try:
        app_mod.lifespan = _fake_orig_lifespan
        WorkerManager.worker_start = _fake_worker_start
        WorkerManager.worker_scheduler_stop = _fake_sched_stop
        WorkerManager.worker_scheduler_continue = _fake_sched_continue
        WorkerManager.worker_kill = _fake_worker_kill
        WorkerManager.worker_force_kill = _fake_worker_force_kill
        WorkerManager._handle_disconnect = _fake_handle_disconnect

        alasio_patches._install_worker_serial_hooks()
        # Idempotent
        assert alasio_patches._install_worker_serial_hooks() is False

        with mock.patch('module.scheduler.emulator_queue.emulator_queue', tmp_q):
            # 1) Lifespan resets stale runtime failures & halts
            tmp_q.save_config({'enabled': True, 'max_emulators': 1, 'members': ['a', 'b', 'esc']})
            tmp_q.fail('a', 'old failure')
            tmp_q.halt('a', kind='error', reason='old halt')

            async def _run_lifespan():
                async with app_mod.lifespan(None):
                    pass

            trio.run(_run_lifespan)
            assert tmp_q.get_status()['halted'] is False
            assert tmp_q.get_status()['failures'] == {}

            mgr = _DummyManager()

            # 2) worker_start clears failure and self-inflicted halt
            tmp_q.fail('a', 'stale')
            tmp_q.halt('a', kind='manual_stop', reason='manual')
            ok, _ = WorkerManager.worker_start(mgr, 'aogs', 'a')
            assert ok is True
            assert tmp_q.is_halted() is False
            assert 'a' not in tmp_q.get_status()['failures']

            # 3a) worker_kill with close_emulator_on_manual_stop=False -> halts, no failure
            tmp_q.save_config({
                'enabled': True, 'max_emulators': 1, 'members': ['a', 'b', 'esc'],
                'close_emulator_on_manual_stop': False,
            })
            assert tmp_q.try_acquire('a', 'TaskA', pid=101)[0] is True
            mgr.state['a'] = _DummyState('a', state='running')
            ok, _ = WorkerManager.worker_kill(mgr, 'a')
            assert ok is True
            st = tmp_q.get_status()
            assert st['halted'] is True
            assert st['halt_kind'] == 'manual_stop'
            assert st['halt_instance'] == 'a'
            assert 'a' not in st['failures']
            assert stopped == []

            # 3b) worker_kill with close_emulator_on_manual_stop=True -> stops emulator and releases
            tmp_q.resume()
            tmp_q.save_config({
                'enabled': True, 'max_emulators': 1, 'members': ['a', 'b', 'esc'],
                'close_emulator_on_manual_stop': True,
            })
            assert tmp_q.try_acquire('a', 'TaskA', pid=101)[0] is True
            mgr.state['a'] = _DummyState('a', state='running')
            ok, _ = WorkerManager.worker_kill(mgr, 'a')
            assert ok is True
            deadline = time.time() + 2.0
            while tmp_q.get_status()['holders'] and time.time() < deadline:
                time.sleep(0.02)
            assert stopped == ['a']
            assert tmp_q.get_status()['holders'] == {}
            assert tmp_q.is_halted() is False

            # 3c) close_emulator_on_manual_stop=True when stop fails -> halts
            stopped.clear()
            stop_result['ok'] = False
            assert tmp_q.try_acquire('a', 'TaskA', pid=101)[0] is True
            mgr.state['a'] = _DummyState('a', state='running')
            WorkerManager.worker_kill(mgr, 'a')
            deadline = time.time() + 2.0
            while not tmp_q.is_halted() and time.time() < deadline:
                time.sleep(0.02)
            assert tmp_q.is_halted() is True
            assert tmp_q.get_status()['halt_kind'] == 'shutdown'
            tmp_q.resume()
            tmp_q.release('a')
            stop_result['ok'] = True

            # 3d) Shared emulator skips closing and releases slot cleanly
            stopped.clear()
            tmp_q.save_config({
                'enabled': True, 'max_emulators': 2, 'members': ['a', 'b', 'esc'],
                'close_emulator_on_manual_stop': True,
            })
            targets['b'] = {'serial': '127.0.0.1:5555'}  # share with 'a'
            tmp_q._save_runtime_locked({
                'holders': {
                    'a': {'pid': 101, 'task': 'T1', 'is_long_task': False, 'closing': False},
                    'b': {'pid': 102, 'task': 'T2', 'is_long_task': False, 'closing': False},
                },
                'waiters': {}, 'failures': {}, 'last_yield_until': {},
                'halted': False, 'halt_kind': '', 'halt_instance': '', 'halt_reason': '', 'halt_at': 0.0,
            })
            mgr.state['a'] = _DummyState('a', state='running')
            WorkerManager.worker_kill(mgr, 'a')
            deadline = time.time() + 2.0
            while 'a' in tmp_q.get_status()['holders'] and time.time() < deadline:
                time.sleep(0.02)
            assert stopped == []
            assert 'a' not in tmp_q.get_status()['holders']
            assert 'b' in tmp_q.get_status()['holders']
            tmp_q.release('b')
            targets['b'] = {'serial': '127.0.0.1:5557'}

            # 3e) worker_kill escalating to worker_force_kill finalizes exactly once
            tmp_q.save_config({
                'enabled': True, 'max_emulators': 1, 'members': ['a', 'b', 'esc'],
                'close_emulator_on_manual_stop': False,
            })
            assert tmp_q.try_acquire('esc', 'TaskE', pid=103)[0] is True
            mgr.state['esc'] = _DummyState('esc', state='running')
            mgr.infos.clear()
            WorkerManager.worker_kill(mgr, 'esc')
            assert force_kill_calls == ['esc']
            assert len([m for c, m in mgr.infos if c == 'esc']) == 1
            assert tmp_q.is_halted() is True
            tmp_q.resume()

            # 4a) worker_scheduler_stop + worker_scheduler_continue restores holder
            assert tmp_q.try_acquire('a', 'TaskA', pid=101)[0] is True
            mgr.state['a'] = _DummyState('a', state='running')
            WorkerManager.worker_scheduler_stop(mgr, 'a')
            assert tmp_q.is_holding('a') is False
            WorkerManager.worker_scheduler_continue(mgr, 'a')
            assert tmp_q.is_holding('a') is True

            # 4b) worker_scheduler_stop finishing via _handle_disconnect triggers finalizer
            WorkerManager.worker_scheduler_stop(mgr, 'a')
            disconnect_target_state['val'] = 'idle'
            WorkerManager._handle_disconnect(mgr, mgr.state['a'])
            assert tmp_q.is_halted() is True
            assert tmp_q.get_status()['halt_kind'] == 'manual_stop'
            tmp_q.resume()

            # 5) worker_kill with restart_resume=True does NOT halt queue
            assert tmp_q.try_acquire('a', 'TaskA', pid=101)[0] is True
            mgr.state['a'] = _DummyState('a', state='running')
            WorkerManager.worker_kill(mgr, 'a', restart_resume=True)
            assert tmp_q.is_halted() is False
            tmp_q.release('a')

            # 6) Unexpected non-zero exit records failure in _handle_disconnect
            assert tmp_q.try_acquire('b', 'TaskB', pid=102)[0] is True
            mgr.state['b'] = _DummyState('b', state='running')
            disconnect_target_state['val'] = 'error'
            WorkerManager._handle_disconnect(mgr, mgr.state['b'])
            assert 'b' in tmp_q.get_status()['failures']
    finally:
        alasio_patches._PENDING_MANUAL_STOP_HOLDERS.clear()
        alasio_patches._MANUAL_STOP_CONFIGS.clear()
        alasio_patches._KILLING_IN_PROGRESS.clear()
        app_mod.lifespan = saved_lifespan
        for name, fn in saved_methods.items():
            setattr(WorkerManager, name, fn)


def test_serial_queue_stop_all_safety_and_empty_member_semantics(tmp_path):
    """Cover P0 stop-all halt preservation and P2 empty member list consistency."""
    import json
    from types import SimpleNamespace
    import trio
    from alasio.backend.topic._worker import WorkerSource
    from alasio.backend.topic.scan import ConfigScanSource
    from alasio.config.entry.loader import MOD_LOADER
    from deploy import alasio_patches
    from module.scheduler.emulator_queue import EmulatorQueue

    from alasio.backend.app import app as app_mod

    asgi_app = None

    async def _dispatch_json(method, path, payload=None):
        body_bytes = json.dumps(payload).encode('utf-8') if payload is not None else b''
        sent = False
        status_code = 500
        resp_body = bytearray()

        async def receive():
            nonlocal sent
            if not sent:
                sent = True
                return {'type': 'http.request', 'body': body_bytes, 'more_body': False}
            return {'type': 'http.disconnect'}

        async def send(msg):
            nonlocal status_code
            if msg['type'] == 'http.response.start':
                status_code = msg['status']
            elif msg['type'] == 'http.response.body':
                resp_body.extend(msg.get('body', b''))

        headers = [(b'content-type', b'application/json')] if payload is not None else []
        scope = {
            'type': 'http',
            'asgi': {'version': '3.0'},
            'http_version': '1.1',
            'method': method,
            'scheme': 'http',
            'path': path,
            'raw_path': path.encode('utf-8'),
            'query_string': b'lang=zh-CN',
            'headers': headers,
            'client': ('127.0.0.1', 12345),
            'server': ('127.0.0.1', 22277),
        }
        await asgi_app.router(scope, receive, send)
        return status_code, json.loads(bytes(resp_body).decode('utf-8'))

    from deploy.patches import state as patch_state

    scan_src = ConfigScanSource()
    worker_src = WorkerSource()
    saved_scan = scan_src.data
    saved_worker = worker_src.data
    saved_async_count = patch_state._ACTIVE_ASYNC_SHUTDOWNS
    saved_pending = set(alasio_patches._PENDING_MANUAL_STOP_HOLDERS)
    saved_mods = dict(MOD_LOADER.dict_mod)
    try:
        alasio_patches._install_frontend_overlay_patches()
        scan_src.data = {
            'a': SimpleNamespace(mod='aogs', name='a'),
            'b': SimpleNamespace(mod='aogs', name='b'),
        }
        worker_src.data = {'a': 'running', 'b': 'running'}
        MOD_LOADER.dict_mod['aogs'] = SimpleNamespace(
            name='aogs',
            entry=SimpleNamespace(root=str(tmp_path), path_assets='assets'),
            resolve_gui_lang=lambda lang: lang,
            get_queue_i18n=lambda mod, lang: {},
        )
        asgi_app = app_mod.create_app()

        tmp_q = EmulatorQueue(
            config_path=str(tmp_path / 'eq_p0_p2.json'),
            runtime_path=str(tmp_path / 'eq_p0_p2_rt.json'),
            pid_alive_fn=lambda _pid: True,
            target_reader_fn=lambda name: {'serial': f'127.0.0.1:{16384 if name == "a" else 16416}'},
            stop_emulator_fn=lambda _name: True,
        )

        async def _run():
            fake_mgr = mock.Mock()
            fake_mgr.worker_start.return_value = (True, 'ok')
            fake_mgr.worker_kill.return_value = (True, 'ok')

            with mock.patch('module.scheduler.emulator_queue.emulator_queue', tmp_q), \
                    mock.patch('alasio.backend.topic._worker.BACKEND_WORKER_MANAGER', fake_mgr), \
                    mock.patch('deploy.patches.serial_hooks._cleanup_idle_emulators_async'):
                # P0-1: shutdown halt is NOT cleared by stop-all (even when all stop calls succeed)
                tmp_q.save_config({'enabled': True, 'max_emulators': 1, 'order': ['a', 'b'], 'members': ['a', 'b']})
                tmp_q.halt('a', kind='shutdown', reason='close failed')
                assert tmp_q.try_acquire('b', 'TaskB', pid=202) == (False, 'halted')

                status, resp = await _dispatch_json('POST', '/api/aogs/serial-queue/stop', {'all': True})
                assert status == 200
                assert resp['status']['halted'] is True
                assert resp['status']['halt_kind'] == 'shutdown'
                assert resp['status']['halt_reason'] == 'close failed'
                assert tmp_q.try_acquire('b', 'TaskB', pid=202) == (False, 'halted')

                # P0-2: partial stop failure keeps both shutdown and manual_stop halts intact
                fake_mgr.worker_kill.side_effect = lambda name: (False, 'busy') if name == 'b' else (True, 'ok')
                status, resp = await _dispatch_json('POST', '/api/aogs/serial-queue/stop', {'all': True})
                assert status == 200
                assert resp['skipped'] == [{'instance': 'b', 'reason': 'busy'}]
                assert resp['status']['halted'] is True
                assert resp['status']['halt_kind'] == 'shutdown'
                assert tmp_q.try_acquire('b', 'TaskB', pid=202) == (False, 'halted')

                # Explicit resume after shutdown halt allows waiting instances in order
                tmp_q.resume()
                tmp_q.release('a')
                tmp_q.release('b')
                tmp_q.halt('a', kind='shutdown', reason='re-halt')
                assert tmp_q.try_acquire('b', 'TaskB', pid=202) == (False, 'halted')
                assert tmp_q.try_acquire('a', 'TaskA', pid=201) == (False, 'halted')
                status, resp = await _dispatch_json('POST', '/api/aogs/serial-queue/resume', {})
                assert status == 200
                assert resp['status']['halted'] is False
                assert tmp_q.try_acquire('b', 'TaskB', pid=202) == (False, 'queued')
                assert tmp_q.try_acquire('a', 'TaskA', pid=201) == (True, 'acquired')
                tmp_q.release('a')
                assert tmp_q.try_acquire('b', 'TaskB', pid=202) == (True, 'acquired')
                tmp_q.release('b')

                # P0-3: manual_stop halt with partial stop failure stays halted
                tmp_q.halt('a', kind='manual_stop', reason='manual keep')
                status, resp = await _dispatch_json('POST', '/api/aogs/serial-queue/stop', {'all': True})
                assert status == 200
                assert resp['skipped'] == [{'instance': 'b', 'reason': 'busy'}]
                assert resp['status']['halted'] is True
                assert resp['status']['halt_kind'] == 'manual_stop'

                # P0-4: manual_stop halt with all stops succeeding clears halt
                fake_mgr.worker_kill.side_effect = None
                fake_mgr.worker_kill.return_value = (True, 'ok')
                status, resp = await _dispatch_json('POST', '/api/aogs/serial-queue/stop', {'all': True})
                assert status == 200
                assert resp['skipped'] == []
                assert resp['status']['halted'] is False

                # P0-5: new shutdown halt triggered during stop-all is NOT cleared by old request
                tmp_q.halt('a', kind='manual_stop', reason='manual keep')

                def _kill_triggering_new_fault(name):
                    if name == 'b':
                        tmp_q.halt('b', kind='shutdown', reason='new shutdown fault')
                    return True, 'ok'

                fake_mgr.worker_kill.side_effect = _kill_triggering_new_fault
                status, resp = await _dispatch_json('POST', '/api/aogs/serial-queue/stop', {'all': True})
                assert status == 200
                assert resp['status']['halted'] is True
                assert resp['status']['halt_kind'] == 'shutdown'
                assert resp['status']['halt_reason'] == 'new shutdown fault'

                # P0-6: async shutdown in flight prevents stop-all from resuming prematurely
                tmp_q.resume()
                tmp_q.halt('a', kind='manual_stop', reason='manual keep')
                fake_mgr.worker_kill.side_effect = None
                fake_mgr.worker_kill.return_value = (True, 'ok')
                with patch_state._SERIAL_HOOK_LOCK:
                    patch_state._ACTIVE_ASYNC_SHUTDOWNS = 1
                try:
                    status, resp = await _dispatch_json('POST', '/api/aogs/serial-queue/stop', {'all': True})
                    assert status == 200
                    assert resp['status']['halted'] is True
                finally:
                    with patch_state._SERIAL_HOOK_LOCK:
                        patch_state._ACTIVE_ASYNC_SHUTDOWNS = 0

                # P2: legacy null vs partial vs empty member list semantics
                tmp_q.resume()
                tmp_q.save_config({'enabled': True, 'max_emulators': 1, 'order': ['a', 'b'], 'members': None})
                _, resp = await _dispatch_json('GET', '/api/aogs/serial-queue')
                assert [r['name'] for r in resp['rows'] if r['is_member']] == ['a', 'b']
                # Reorder with null keeps all
                _, resp = await _dispatch_json('POST', '/api/aogs/serial-queue/config', {'order': ['b', 'a'], 'members': None})
                assert resp['status']['config']['members'] is None
                assert [r['name'] for r in resp['rows'] if r['is_member']] == ['b', 'a']
                fake_mgr.worker_start.reset_mock()
                _, resp = await _dispatch_json('POST', '/api/aogs/serial-queue/start', {'all': True})
                assert resp['started'] == ['b', 'a']

                # Remove first member -> ['b']; reorder preserves ['b']
                _, resp = await _dispatch_json('POST', '/api/aogs/serial-queue/config', {'order': ['a', 'b'], 'members': ['b']})
                assert resp['status']['config']['members'] == ['b']
                _, resp = await _dispatch_json('POST', '/api/aogs/serial-queue/config', {'order': ['b', 'a'], 'members': ['b']})
                assert resp['status']['config']['members'] == ['b']

                # Remove last member -> []; update max_emulators & refresh -> stays [] (0 targets)
                _, resp = await _dispatch_json('POST', '/api/aogs/serial-queue/config', {'order': ['b', 'a'], 'members': []})
                assert resp['status']['config']['members'] == []
                assert [r['name'] for r in resp['rows'] if r['is_member']] == []

                _, resp = await _dispatch_json(
                    'POST', '/api/aogs/serial-queue/config',
                    {'enabled': True, 'max_emulators': 2, 'order': ['b', 'a'], 'members': []},
                )
                assert resp['status']['config']['members'] == []
                assert resp['status']['config']['max_emulators'] == 2
                _, resp = await _dispatch_json('GET', '/api/aogs/serial-queue')
                assert resp['status']['config']['members'] == []
                assert [r['name'] for r in resp['rows'] if r['is_member']] == []

                fake_mgr.worker_start.reset_mock()
                fake_mgr.worker_kill.reset_mock()
                _, start_resp = await _dispatch_json('POST', '/api/aogs/serial-queue/start', {'all': True})
                _, stop_resp = await _dispatch_json('POST', '/api/aogs/serial-queue/stop', {'all': True})
                assert start_resp['started'] == []
                assert stop_resp['stopped'] == []
                fake_mgr.worker_start.assert_not_called()
                fake_mgr.worker_kill.assert_not_called()

        trio.run(_run)

        js_src = (Path(__file__).resolve().parents[1] / 'deploy' / 'frontend_overlay' / 'queue_ui.js').read_text(
            encoding='utf-8'
        )
        assert 'Array.isArray(draft.members) ? draft.members.slice() : null' in js_src
        assert 'draft.members && draft.members.length ? draft.members : null' not in js_src
        assert '不勾则管理全部' not in js_src
        assert 'empty = all' not in js_src
    finally:
        scan_src.data = saved_scan
        worker_src.data = saved_worker
        with patch_state._SERIAL_HOOK_LOCK:
            patch_state._ACTIVE_ASYNC_SHUTDOWNS = saved_async_count
            alasio_patches._PENDING_MANUAL_STOP_HOLDERS.clear()
            alasio_patches._PENDING_MANUAL_STOP_HOLDERS.update(saved_pending)
        MOD_LOADER.dict_mod.clear()
        MOD_LOADER.dict_mod.update(saved_mods)


def test_standalone_tool_api_and_worker_isolation(tmp_path):
    """Verify /api/aogs/tool/* endpoints and WorkerManager isolation from serial queue."""
    import contextlib
    import json
    import threading
    from types import SimpleNamespace
    import trio
    from alasio.backend.app import app as app_mod
    from alasio.backend.topic._worker import WorkerSource
    from alasio.backend.topic.scan import ConfigScanSource
    from alasio.backend.worker.manager import WorkerManager
    from alasio.config.entry.loader import MOD_LOADER
    from deploy import alasio_patches
    from module.scheduler.emulator_queue import EmulatorQueue

    class _DummyState:
        def __init__(self, config, state='running', pending_restart=False):
            self.config = config
            self.state = state
            self.pending_restart = pending_restart
            self.process = None

    class _DummyManager:
        def __init__(self):
            self._lock = threading.Lock()
            self.state = {}
            self.started_args = []
            self.killed = []

        def on_worker_info(self, config, msg):
            pass

        def worker_kill(self, config, restart_resume=False):
            return WorkerManager.worker_kill(self, config, restart_resume=restart_resume)

    scan_src = ConfigScanSource()
    worker_src = WorkerSource()
    saved_scan = scan_src.data
    saved_worker = worker_src.data
    saved_mods = dict(MOD_LOADER.dict_mod)
    saved_methods = {
        name: getattr(WorkerManager, name)
        for name in (
            'worker_start',
            'worker_scheduler_stop',
            'worker_scheduler_continue',
            'worker_kill',
            'worker_force_kill',
            '_handle_disconnect',
        )
    }

    tmp_q = EmulatorQueue(
        config_path=str(tmp_path / 'eq_tool.json'),
        runtime_path=str(tmp_path / 'eq_tool_rt.json'),
        pid_alive_fn=lambda _pid: True,
        target_reader_fn=lambda name: {'serial': '127.0.0.1:16384'},
        stop_emulator_fn=lambda _name: True,
    )
    tmp_q.save_config({'enabled': True, 'max_emulators': 1, 'members': ['苍雾'], 'close_emulator_on_manual_stop': False})

    mgr = _DummyManager()

    def _fake_start(self, mod, config, project_root='', mod_root='', path_main=''):
        self.started_args.append((mod, config, path_main))
        self.state[config] = _DummyState(config, state='running')
        worker_src.data[config] = 'running'
        return True, 'ok'

    def _fake_kill(self, config, restart_resume=False):
        self.killed.append(config)
        self.state[config].state = 'idle'
        worker_src.data[config] = 'idle'
        return True, 'ok'

    def _fake_disconnect(self, state):
        state.state = 'error'

    try:
        alasio_patches._install_frontend_overlay_patches()
        WorkerManager.worker_start = _fake_start
        WorkerManager.worker_scheduler_stop = lambda self, config, restart_resume=False: (True, 'ok')
        WorkerManager.worker_scheduler_continue = lambda self, config: (True, 'ok')
        WorkerManager.worker_kill = _fake_kill
        WorkerManager.worker_force_kill = _fake_kill
        WorkerManager._handle_disconnect = _fake_disconnect
        alasio_patches._install_worker_serial_hooks()

        scan_src.data = {'苍雾': SimpleNamespace(mod='aogs', name='苍雾')}
        worker_src.data = {}
        MOD_LOADER.dict_mod['aogs'] = SimpleNamespace(
            name='aogs',
            root=str(tmp_path),
            entry=SimpleNamespace(root=str(tmp_path), path_assets='assets'),
            resolve_gui_lang=lambda lang: lang,
            get_queue_i18n=lambda mod, lang: {},
        )
        asgi_app = app_mod.create_app()

        async def _dispatch(method, path, payload=None, query_string=b'config=%E8%8B%8D%E9%9B%BE&lang=zh-CN'):
            body_bytes = json.dumps(payload).encode('utf-8') if payload is not None else b''
            sent = False
            status_code = 500
            resp_body = bytearray()

            async def receive():
                nonlocal sent
                if not sent:
                    sent = True
                    return {'type': 'http.request', 'body': body_bytes, 'more_body': False}
                return {'type': 'http.disconnect'}

            async def send(msg):
                nonlocal status_code
                if msg['type'] == 'http.response.start':
                    status_code = msg['status']
                elif msg['type'] == 'http.response.body':
                    resp_body.extend(msg.get('body', b''))

            headers = [(b'content-type', b'application/json')] if payload is not None else []
            scope = {
                'type': 'http',
                'asgi': {'version': '3.0'},
                'http_version': '1.1',
                'method': method,
                'scheme': 'http',
                'path': path,
                'raw_path': path.encode('utf-8'),
                'query_string': query_string,
                'headers': headers,
                'client': ('127.0.0.1', 12345),
                'server': ('127.0.0.1', 22277),
            }
            await asgi_app.router(scope, receive, send)
            return status_code, json.loads(bytes(resp_body).decode('utf-8'))

        async def _noop_reinit(*args, **kwargs):
            return None

        async def _run():
            with mock.patch('module.scheduler.emulator_queue.emulator_queue', tmp_q), \
                    mock.patch('alasio.backend.topic._worker.BACKEND_WORKER_MANAGER', mgr), \
                    mock.patch.object(scan_src, 'reinit', side_effect=_noop_reinit):
                # 1) Status returns both tools with --config in CLI fallback
                status, data = await _dispatch('GET', '/api/aogs/tool/status')
                assert status == 200
                keys = [t['key'] for t in data['tools']]
                assert keys == ['Starsavior2', 'CrosscoreStory']
                assert all('--config 苍雾' in t['cli'] for t in data['tools'])
                assert data['active_tool'] == ''
                assert data['scheduler_busy'] is False

                # 2) Reject unknown tool & unknown config
                status, _ = await _dispatch('POST', '/api/aogs/tool/start', {'config': '苍雾', 'tool': 'Nope'})
                assert status == 400
                status, _ = await _dispatch('POST', '/api/aogs/tool/start', {'config': 'missing', 'tool': 'Starsavior2'})
                assert status == 404

                # 3) Reject start & stop when main scheduler is busy
                worker_src.data['苍雾'] = 'running'
                status, _ = await _dispatch('POST', '/api/aogs/tool/start', {'config': '苍雾', 'tool': 'Starsavior2'})
                assert status == 409
                status, _ = await _dispatch('POST', '/api/aogs/tool/stop', {'config': '苍雾', 'tool': 'Starsavior2'})
                assert status == 409
                assert mgr.killed == []
                worker_src.data['苍雾'] = 'idle'

                # 4) Start Starsavior2 via custom path_main
                status, data = await _dispatch('POST', '/api/aogs/tool/start', {'config': '苍雾', 'tool': 'Starsavior2'})
                assert status == 200
                assert data['active_tool'] == 'Starsavior2'
                assert mgr.started_args == [('aogs', '苍雾', 'module/tools/starsavior2.py')]
                assert any(t['key'] == 'Starsavior2' and t['running'] for t in data['tools'])

                # 5) Stop tool does NOT halt serial queue
                tmp_q.try_acquire('other_holder', 'TaskX', pid=101)
                status, data = await _dispatch('POST', '/api/aogs/tool/stop', {'config': '苍雾', 'tool': 'Starsavior2'})
                assert status == 200
                assert data['stopped'] is True
                assert mgr.killed == ['苍雾']
                assert tmp_q.is_halted() is False

                # 6) Idempotent stop when already idle
                status, data = await _dispatch('POST', '/api/aogs/tool/stop', {'config': '苍雾', 'tool': 'Starsavior2'})
                assert status == 200
                assert data['already_stopped'] is True

                # 7) Disconnect after tool run clears _ACTIVE_TOOL_RUNS, releases device_lease, no serial failure
                alasio_patches._ACTIVE_TOOL_RUNS['苍雾'] = 'CrosscoreStory'
                tmp_q.acquire_device_lease('苍雾', {'serial': '127.0.0.1:16384'}, task='CrosscoreStory', pid=101)
                mgr.state['苍雾'] = _DummyState('苍雾', state='running')
                WorkerManager._handle_disconnect(mgr, mgr.state['苍雾'])
                assert '苍雾' not in alasio_patches._ACTIVE_TOOL_RUNS
                assert '苍雾' not in tmp_q.get_status()['failures']
                with tmp_q._lock():
                    assert '苍雾' not in tmp_q._load_runtime_locked()['device_leases']

        trio.run(_run)

        js_src = (Path(__file__).resolve().parents[1] / 'deploy' / 'frontend_overlay' / 'queue_ui.js').read_text(
            encoding='utf-8'
        )
        for marker in (
            'card-Starsavior2-Starsavior2',
            'card-CrosscoreMain-CrosscoreMain',
            '/api/aogs/tool/status',
            '/api/aogs/tool/start',
            '/api/aogs/tool/stop',
            'aogs-tool-inline-bar',
            'aogs-tool-standalone-wrap',
            'aogs-nav-tool-btn',
            'aogs-rogue-inline-panel',
            'card-ChaoszeroRogue-ChaoszeroRogue',
            'aogs-overview-resonance',
            'aogs-games-replaced',
            '星救刷初始',
            'running_count',
            'holder_count',
            "'running'",
            'card-ResonancePrison-ResonancePrison',
            'aogs-prison-inline-panel',
            '整顿中心状态（订单与在产）',
            '原料平衡检测',
            'raw_balance',
        ):
            assert marker in js_src, f'Missing marker in queue_ui.js: {marker}'
        css_src = (Path(__file__).resolve().parents[1] / 'deploy' / 'frontend_overlay' / 'queue_ui.css').read_text(
            encoding='utf-8'
        )
        assert '[data-mode="running"]' in css_src
    finally:
        with alasio_patches._SERIAL_HOOK_LOCK:
            alasio_patches._ACTIVE_TOOL_RUNS.clear()
        scan_src.data = saved_scan
        worker_src.data = saved_worker
        MOD_LOADER.dict_mod.clear()
        MOD_LOADER.dict_mod.update(saved_mods)
        for name, fn in saved_methods.items():
            setattr(WorkerManager, name, fn)


def _run_node_queue_ui_script(script_body: str) -> dict:
    """Execute real deploy/frontend_overlay/queue_ui.js inside a lightweight Node DOM harness."""
    import json

    node_exe = shutil.which('node')
    if node_exe is None:
        pytest.skip('node not available')

    js_path = Path(__file__).resolve().parents[1] / 'deploy' / 'frontend_overlay' / 'queue_ui.js'
    harness = r"""
const fs = require('fs');
const vm = require('vm');

class FakeNode {
  constructor(tag, text = '') {
    this.nodeType = tag === '#text' ? 3 : 1;
    this.tagName = String(tag).toUpperCase();
    this.className = '';
    this.dataset = {};
    this.attributes = {};
    this.style = {};
    this.children = [];
    this.parentElement = null;
    this.listeners = {};
    this.scrollTop = 0;
    this.scrollLeft = 0;
    this.open = false;
    this.disabled = false;
    this.title = '';
    this.type = '';
    this.value = '';
    this.checked = false;
    this._text = String(text);
  }
  get classList() {
    const self = this;
    const list = () => self.className.split(/\s+/).filter(Boolean);
    return {
      add(...cls) {
        const s = new Set(list());
        cls.forEach((c) => s.add(c));
        self.className = Array.from(s).join(' ');
      },
      remove(...cls) {
        const s = new Set(list());
        cls.forEach((c) => s.delete(c));
        self.className = Array.from(s).join(' ');
      },
      contains(c) {
        return list().includes(c);
      },
      toggle(c, force) {
        const has = list().includes(c);
        const want = force === undefined ? !has : !!force;
        if (want) this.add(c);
        else this.remove(c);
      },
    };
  }
  get textContent() {
    if (this.nodeType === 3) return this._text;
    if (!this.children.length) return this._text;
    return this.children.map((c) => c.textContent).join('');
  }
  set textContent(v) {
    this.children = [];
    this._text = v === null || v === undefined ? '' : String(v);
  }
  set innerHTML(v) {
    this.children = [];
    this._text = v ? String(v) : '';
  }
  get firstChild() {
    return this.children[0] || null;
  }
  get nextElementSibling() {
    if (!this.parentElement) return null;
    const idx = this.parentElement.children.indexOf(this);
    return idx >= 0 ? (this.parentElement.children[idx + 1] || null) : null;
  }
  appendChild(child) {
    if (child.tagName === '#FRAGMENT') {
      const items = child.children.slice();
      child.children = [];
      items.forEach((c) => this.appendChild(c));
      return child;
    }
    if (child.parentElement) {
      const idx = child.parentElement.children.indexOf(child);
      if (idx >= 0) child.parentElement.children.splice(idx, 1);
    }
    child.parentElement = this;
    this.children.push(child);
    return child;
  }
  insertBefore(child, ref) {
    if (!ref) return this.appendChild(child);
    const idx = this.children.indexOf(ref);
    if (idx < 0) return this.appendChild(child);
    if (child.parentElement) {
      const oldIdx = child.parentElement.children.indexOf(child);
      if (oldIdx >= 0) child.parentElement.children.splice(oldIdx, 1);
    }
    child.parentElement = this;
    this.children.splice(idx, 0, child);
    return child;
  }
  insertAdjacentElement(pos, child) {
    if (pos === 'afterend' && this.parentElement) {
      const idx = this.parentElement.children.indexOf(this);
      if (idx >= 0) {
        if (child.parentElement) {
          const oldIdx = child.parentElement.children.indexOf(child);
          if (oldIdx >= 0) child.parentElement.children.splice(oldIdx, 1);
        }
        child.parentElement = this.parentElement;
        this.parentElement.children.splice(idx + 1, 0, child);
        return child;
      }
    }
    return child;
  }
  replaceWith(child) {
    if (!this.parentElement) return;
    const idx = this.parentElement.children.indexOf(this);
    if (idx < 0) return;
    if (child.parentElement) {
      const oldIdx = child.parentElement.children.indexOf(child);
      if (oldIdx >= 0) child.parentElement.children.splice(oldIdx, 1);
    }
    child.parentElement = this.parentElement;
    this.parentElement.children[idx] = child;
    this.parentElement = null;
  }
  remove() {
    if (!this.parentElement) return;
    const idx = this.parentElement.children.indexOf(this);
    if (idx >= 0) this.parentElement.children.splice(idx, 1);
    this.parentElement = null;
  }
  setAttribute(k, v) {
    this.attributes[k] = String(v);
    if (k.startsWith('data-')) {
      const camel = k.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase());
      this.dataset[camel] = String(v);
    }
  }
  getAttribute(k) {
    if (k in this.attributes) return this.attributes[k];
    if (k.startsWith('data-')) {
      const camel = k.slice(5).replace(/-([a-z])/g, (_, ch) => ch.toUpperCase());
      if (camel in this.dataset) return this.dataset[camel];
    }
    return null;
  }
  addEventListener(type, fn) {
    if (!this.listeners[type]) this.listeners[type] = [];
    this.listeners[type].push(fn);
  }
  dispatchEvent(type) {
    (this.listeners[type] || []).forEach((fn) => fn({ target: this, stopPropagation() {}, preventDefault() {} }));
  }
  _matchesSimple(sel) {
    const s = sel.trim();
    if (!s) return false;
    let rest = s;
    const tagMatch = rest.match(/^([a-zA-Z0-9_-]+)/);
    if (tagMatch) {
      if (this.tagName !== tagMatch[1].toUpperCase()) return false;
      rest = rest.slice(tagMatch[0].length);
    }
    const attrRe = /\[([^\]=]+)(?:="([^"]*)")?\]/g;
    let m;
    while ((m = attrRe.exec(rest)) !== null) {
      const val = this.getAttribute(m[1]);
      if (m[2] === undefined) {
        if (val === null) return false;
      } else if (val !== m[2]) {
        return false;
      }
    }
    rest = rest.replace(attrRe, '');
    const clsMatches = rest.match(/\.[a-zA-Z0-9_-]+/g) || [];
    for (const c of clsMatches) {
      if (!this.classList.contains(c.slice(1))) return false;
    }
    return true;
  }
  querySelectorAll(selector) {
    const selectors = selector.split(',').map((s) => s.trim()).filter(Boolean);
    const out = [];
    const seen = new Set();
    const walk = (node, directOnly, parts, idx) => {
      const list = directOnly ? node.children : [];
      if (!directOnly) {
        const stack = node.children.slice();
        while (stack.length) {
          const cur = stack.shift();
          list.push(cur);
          stack.push(...cur.children);
        }
      }
      for (const child of list) {
        if (child.nodeType !== 1) continue;
        if (child._matchesSimple(parts[idx].sel)) {
          if (idx === parts.length - 1) {
            if (!seen.has(child)) {
              seen.add(child);
              out.push(child);
            }
          } else {
            walk(child, parts[idx + 1].direct, parts, idx + 1);
          }
        }
      }
    };
    for (const sel of selectors) {
      const raw = sel.replace(/^:scope\s*>\s*/, '> ').trim();
      const tokens = [];
      let direct = false;
      for (const part of raw.split(/\s+/)) {
        if (part === '>') {
          direct = true;
        } else {
          tokens.push({ sel: part, direct });
          direct = false;
        }
      }
      if (tokens.length) walk(this, tokens[0].direct, tokens, 0);
    }
    return out;
  }
  querySelector(selector) {
    return this.querySelectorAll(selector)[0] || null;
  }
  closest(selector) {
    let cur = this;
    while (cur) {
      if (selector.split(',').some((s) => cur._matchesSimple(s.trim()))) return cur;
      cur = cur.parentElement;
    }
    return null;
  }
}

function createHarness(initialPath = '/config/instA/overview') {
  const root = new FakeNode('html');
  root.lang = 'zh-CN';
  const body = new FakeNode('body');
  root.appendChild(body);

  const headerActions = new FakeNode('div');
  headerActions.setAttribute('data-slot', 'header-actions');
  const headerInner = new FakeNode('div');
  headerActions.appendChild(headerInner);
  body.appendChild(headerActions);

  const prisonGroup = new FakeNode('div');
  prisonGroup.setAttribute('data-group-key', 'card-ResonancePrison-ResonancePrison');
  const prisonCard = new FakeNode('div');
  prisonCard.setAttribute('data-slot', 'card');
  prisonGroup.appendChild(prisonCard);
  body.appendChild(prisonGroup);

  const overviewSection = new FakeNode('section');
  overviewSection.className = 'aogs-games';
  body.appendChild(overviewSection);

  const schedulerSlot = new FakeNode('div');
  schedulerSlot.setAttribute('data-slot', 'scheduler');
  const schedulerGrid = new FakeNode('div');
  schedulerGrid.className = 'grid';
  schedulerSlot.appendChild(schedulerGrid);
  body.appendChild(schedulerSlot);

  let hookedApi = null;
  const fetchCalls = [];
  let fetchHandler = async (url) => ({ ok: true, status: 200, json: async () => ({ ok: true }) });

  const document = {
    documentElement: root,
    body,
    hidden: false,
    createElement: (tag) => new FakeNode(tag),
    createTextNode: (t) => new FakeNode('#text', t),
    createDocumentFragment: () => new FakeNode('#FRAGMENT'),
    querySelector: (s) => root.querySelector(s),
    querySelectorAll: (s) => root.querySelectorAll(s),
    addEventListener() {},
  };

  const windowObj = {
    location: { pathname: initialPath },
    addEventListener() {},
    open() {},
    __AOGS_UI_TEST_HOOK__(api) {
      hookedApi = api;
    },
  };

  const sandbox = {
    window: windowObj,
    document,
    navigator: { language: 'zh-CN', clipboard: null },
    MutationObserver: class { observe() {} disconnect() {} },
    requestAnimationFrame: (fn) => fn(),
    setTimeout: () => 0,
    clearTimeout() {},
    setInterval: () => 0,
    clearInterval() {},
    fetch: async (url, opts) => {
      fetchCalls.push(url);
      return fetchHandler(url, opts);
    },
    Date,
    Math,
    JSON,
    Number,
    String,
    Array,
    Object,
    Set,
    Map,
    Boolean,
    Promise,
    Error,
    encodeURIComponent,
    decodeURIComponent,
    parseInt,
    console,
  };
  vm.createContext(sandbox);
  const code = fs.readFileSync(process.env.AOGS_QUEUE_UI_JS, 'utf8');
  vm.runInContext(code, sandbox);

  return {
    api: hookedApi,
    document,
    window: windowObj,
    headerInner,
    prisonCard,
    overviewSection,
    schedulerSlot,
    fetchCalls,
    setFetchHandler(fn) { fetchHandler = fn; },
  };
}

(async () => {
  const result = {};
""" + script_body + r"""
  process.stdout.write(JSON.stringify(result));
})().catch((err) => {
  console.error(err && err.stack ? err.stack : err);
  process.exit(1);
});
"""
    env = dict(**__import__('os').environ, AOGS_QUEUE_UI_JS=str(js_path))
    proc = subprocess.run(
        [node_exe, '-'],
        input=harness,
        capture_output=True,
        text=True,
        encoding='utf-8',
        env=env,
        check=False,
    )
    assert proc.returncode == 0, f'Node harness failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}'
    return json.loads(proc.stdout)


def test_serial_queue_deduplicated_counts_backend_and_js(tmp_path):
    """P2: Backend & JS header pill agree on deduplicated running+waiting counts (1+1, not 2+1)."""
    import json
    from types import SimpleNamespace
    import trio

    from alasio.backend.app import app as app_mod
    from alasio.backend.topic._worker import WorkerSource
    from alasio.backend.topic.que import TaskQueueSource, TaskRunningSource
    from alasio.backend.topic.scan import ConfigScanSource
    from alasio.config.entry.loader import MOD_LOADER
    from alasio.config.entry.preload import MOD_PRELOAD
    from deploy import alasio_patches
    from deploy.patches.api_queue_and_games import _serial_queue_summary
    from deploy.patches.api_serial_queue import _build_serial_queue_payload
    from module.scheduler.emulator_queue import EmulatorQueue

    alasio_patches.install_alasio_patches()

    tmp_q = EmulatorQueue(
        config_path=str(tmp_path / 'eq_counts.json'),
        runtime_path=str(tmp_path / 'eq_counts_rt.json'),
        pid_alive_fn=lambda _pid: True,
        target_reader_fn=lambda name: {'serial': f'127.0.0.1:{16384 if name == "instA" else 16416}'},
        stop_emulator_fn=lambda _name: True,
    )
    tmp_q.save_config({'enabled': True, 'max_emulators': 1, 'order': ['instA', 'instB'], 'members': ['instA', 'instB']})
    assert tmp_q.try_acquire('instA', 'TaskA', pid=101) == (True, 'acquired')
    assert tmp_q.try_acquire('instB', 'TaskB', pid=102) == (False, 'queued')

    scan_data = {
        'instA': SimpleNamespace(mod='aogs', name='instA'),
        'instB': SimpleNamespace(mod='aogs', name='instB'),
    }

    with mock.patch('module.scheduler.emulator_queue.emulator_queue', tmp_q):
        # 1) A holding + B waiting (both alive) -> running_count=1, waiter_count=1 (1+1, NOT 2+1!)
        worker_states = {'instA': 'running', 'instB': 'running'}
        summary = _serial_queue_summary(worker_states)
        assert summary['enabled'] is True
        assert summary['holder_count'] == 1
        assert summary['waiter_count'] == 1
        assert summary['running_count'] == 1

        payload = _build_serial_queue_payload(tmp_q.get_status(), scan_data, worker_states, lang='zh-CN')
        assert payload['summary'] == summary
        row_map = {r['name']: r for r in payload['rows']}
        assert row_map['instA']['queue_state'] == 'holding'
        assert row_map['instA']['alive'] is True
        assert row_map['instB']['queue_state'] == 'waiting'
        assert row_map['instB']['alive'] is True

        # 2) Stopping states: closing holder still active (1); standalone killing/updating/restarting/resuming -> 0
        tmp_q.mark_holder_closing('instA')
        closing_summary = _serial_queue_summary({'instA': 'scheduler-stopping', 'instB': 'running'})
        assert closing_summary['holder_count'] == 1
        assert closing_summary['waiter_count'] == 1
        assert closing_summary['running_count'] == 1
        tmp_q.unmark_holder_closing('instA')

        # 3) Release holder + cancel waiter -> check standalone running, stopping, halted, 0 instances
        tmp_q.release('instA')
        tmp_q.cancel_wait('instB')
        tmp_q.save_config({'enabled': False, 'max_emulators': 1, 'order': ['instA', 'instB'], 'members': None})

        assert _serial_queue_summary({'instA': 'running'})['running_count'] == 1
        assert _serial_queue_summary({'instA': 'scheduler-stopping'})['running_count'] == 1
        for non_running in ('idle', 'error', 'disconnected', 'killing', 'force-killing', 'restarting', 'updating', 'resuming'):
            s = _serial_queue_summary({'instA': non_running})
            assert s['running_count'] == 0, f'state {non_running} must not count as running'
        empty_summary = _serial_queue_summary({})
        assert (empty_summary['holder_count'], empty_summary['waiter_count'], empty_summary['running_count']) == (0, 0, 0)

        # 4) Verify HTTP endpoints /api/aogs/queue and /api/aogs/serial-queue return identical 1+1 counts
        tmp_q.save_config({'enabled': True, 'max_emulators': 1, 'order': ['instA', 'instB'], 'members': ['instA', 'instB']})
        assert tmp_q.try_acquire('instA', 'TaskA', pid=101) == (True, 'acquired')
        assert tmp_q.try_acquire('instB', 'TaskB', pid=102) == (False, 'queued')

        scan_src = ConfigScanSource()
        worker_src = WorkerSource()
        q_src = TaskQueueSource('instA')
        r_src = TaskRunningSource('instA')
        saved_scan, saved_worker, saved_q, saved_r = scan_src.data, worker_src.data, q_src.data, r_src.data
        try:
            scan_src.data = scan_data
            worker_src.data = {'instA': 'running', 'instB': 'running'}
            q_src.data = {'pending': [], 'waiting': []}
            r_src.data = 'TaskA'
            real_app = app_mod.create_app()

            async def _get_json(path, qs=b''):
                msgs = []

                async def receive():
                    return {'type': 'http.request', 'body': b'', 'more_body': False}

                async def send(msg):
                    msgs.append(msg)

                await real_app.router(
                    {
                        'type': 'http',
                        'asgi': {'version': '3.0'},
                        'http_version': '1.1',
                        'method': 'GET',
                        'scheme': 'http',
                        'path': path,
                        'raw_path': path.encode('ascii'),
                        'query_string': qs,
                        'headers': [],
                        'client': ('127.0.0.1', 12345),
                        'server': ('127.0.0.1', 22277),
                    },
                    receive,
                    send,
                )
                body = b''.join(m.get('body', b'') for m in msgs if m['type'] == 'http.response.body')
                return json.loads(body.decode('utf-8'))

            async def _noop(*_a, **_kw):
                return None

            async def _check_http():
                with mock.patch.object(q_src, 'reinit', side_effect=_noop), \
                        mock.patch.object(scan_src, 'reinit', side_effect=_noop), \
                        mock.patch.object(MOD_PRELOAD, 'wait', side_effect=_noop):
                    q_resp = await _get_json('/api/aogs/queue', b'config=instA&lang=zh-CN')
                    sq_resp = await _get_json('/api/aogs/serial-queue', b'lang=zh-CN')
                    assert q_resp['serial_queue'] == sq_resp['summary']
                    assert q_resp['serial_queue']['holder_count'] == 1
                    assert q_resp['serial_queue']['waiter_count'] == 1
                    assert q_resp['serial_queue']['running_count'] == 1

            trio.run(_check_http)
        finally:
            scan_src.data = saved_scan
            worker_src.data = saved_worker
            q_src.data = saved_q
            r_src.data = saved_r

    # 5) Real Node execution of queue_ui.js header pill logic across all scenarios
    node_res = _run_node_queue_ui_script(r"""
  const h = createHarness('/config/instA/overview');
  const readBtn = () => {
    const btn = h.headerInner.querySelector('.aogs-header-serial-btn');
    const badge = btn && btn.querySelector('.aogs-header-serial-badge');
    const text = btn && btn.querySelector('.aogs-header-serial-text');
    return {
      mode: btn ? btn.dataset.mode : '',
      title: btn ? btn.title : '',
      label: text ? text.textContent : '',
      badge: badge ? badge.textContent : '',
    };
  };

  // Case 1a: A holding + B waiting (alive=true, queue_state='waiting') via serialData (useSerial=true)
  h.api.setState({
    latestData: { lang: 'zh-CN', serial_queue: { enabled: true, halted: false, holder_count: 1, waiter_count: 1, running_count: 1 } },
    latestDataAt: 1000,
    serialData: {
      ok: true,
      status: {
        config: { enabled: true },
        halted: false,
        holders: { instA: { task: 'TaskA', closing: false } },
        waiters: { instB: { task: 'TaskB' } },
      },
      rows: [
        { name: 'instA', worker_state: 'running', alive: true, queue_state: 'holding' },
        { name: 'instB', worker_state: 'running', alive: true, queue_state: 'waiting' },
      ],
    },
    serialDataAt: 2000,
  });
  h.api.renderHeaderSerialButton();
  result.holdWaitSerial = readBtn();

  // Case 1b: Same 1+1 via latestData.serial_queue when latestData is fresher (stale serialData ignored!)
  h.api.setState({
    latestData: { lang: 'zh-CN', serial_queue: { enabled: true, halted: false, holder_count: 1, waiter_count: 1, running_count: 1 } },
    latestDataAt: 5000,
    serialData: {
      ok: true,
      status: { config: { enabled: true }, halted: false, holders: {}, waiters: {} },
      rows: [],
    },
    serialDataAt: 2000,
  });
  h.api.renderHeaderSerialButton();
  result.staleSerialIgnored = readBtn();

  // Case 1c: applySerialPayload ignores an older fetchedAt response
  h.api.applySerialPayload({
    ok: true,
    status: { config: { enabled: true }, halted: false, holders: { a: {}, b: {}, c: {} }, waiters: {} },
    rows: [],
  }, { fetchedAt: 1500 });
  result.afterStaleApply = h.api.getState().serialDataAt;

  // Case 2: Standalone running (disabled serial, 1 running)
  h.api.setState({
    latestDataAt: 1000,
    serialData: {
      ok: true,
      status: { config: { enabled: false }, halted: false, holders: {}, waiters: {} },
      rows: [{ name: 'instA', worker_state: 'running', alive: true, queue_state: 'running' }],
    },
    serialDataAt: 6000,
  });
  h.api.renderHeaderSerialButton();
  result.standalone = readBtn();

  // Case 3a: Stopping (closing holder + waiting -> 1+1)
  h.api.setState({
    serialData: {
      ok: true,
      status: {
        config: { enabled: true },
        halted: false,
        holders: { instA: { task: 'TaskA', closing: true } },
        waiters: { instB: { task: 'TaskB' } },
      },
      rows: [
        { name: 'instA', worker_state: 'scheduler-stopping', alive: true, queue_state: 'closing' },
        { name: 'instB', worker_state: 'running', alive: true, queue_state: 'waiting' },
      ],
    },
    serialDataAt: 7000,
  });
  h.api.renderHeaderSerialButton();
  result.stoppingClosing = readBtn();

  // Case 3b: Stopping (killing/updating/restarting/resuming standalone -> 0)
  h.api.setState({
    serialData: {
      ok: true,
      status: { config: { enabled: false }, halted: false, holders: {}, waiters: {} },
      rows: [
        { name: 'instA', worker_state: 'killing', alive: true, queue_state: 'running' },
        { name: 'instB', worker_state: 'updating', alive: true, queue_state: 'running' },
        { name: 'instC', worker_state: 'restarting', alive: true, queue_state: 'running' },
        { name: 'instD', worker_state: 'resuming', alive: true, queue_state: 'running' },
      ],
    },
    serialDataAt: 8000,
  });
  h.api.renderHeaderSerialButton();
  result.stoppingNonActive = readBtn();

  // Case 4: Halted
  h.api.setState({
    serialData: {
      ok: true,
      status: {
        config: { enabled: true },
        halted: true,
        halt_reason: '关闭模拟器失败',
        holders: { instA: { task: 'TaskA' } },
        waiters: { instB: { task: 'TaskB' } },
      },
      rows: [
        { name: 'instA', worker_state: 'running', alive: true, queue_state: 'holding' },
        { name: 'instB', worker_state: 'running', alive: true, queue_state: 'halted_waiting' },
      ],
    },
    serialDataAt: 9000,
  });
  h.api.renderHeaderSerialButton();
  result.halted = readBtn();

  // Case 5: 0 instances
  h.api.setState({
    serialData: {
      ok: true,
      status: { config: { enabled: false }, halted: false, holders: {}, waiters: {} },
      rows: [],
    },
    serialDataAt: 10000,
  });
  h.api.renderHeaderSerialButton();
  result.empty = readBtn();
""")
    assert node_res['holdWaitSerial'] == {
        'mode': 'enabled',
        'title': '串行调度 · 运行中 1 · 排队中 1',
        'label': '串行调度',
        'badge': '1+1',
    }
    assert node_res['staleSerialIgnored'] == {
        'mode': 'enabled',
        'title': '串行调度 · 运行中 1 · 排队中 1',
        'label': '串行调度',
        'badge': '1+1',
    }
    assert node_res['afterStaleApply'] == 2000
    assert node_res['standalone'] == {
        'mode': 'running',
        'title': '串行调度 · 运行中 1',
        'label': '串行调度',
        'badge': '1',
    }
    assert node_res['stoppingClosing'] == {
        'mode': 'enabled',
        'title': '串行调度 · 运行中 1 · 排队中 1',
        'label': '串行调度',
        'badge': '1+1',
    }
    assert node_res['stoppingNonActive'] == {
        'mode': 'idle',
        'title': '串行调度',
        'label': '串行调度',
        'badge': '',
    }
    assert node_res['halted'] == {
        'mode': 'halted',
        'title': '关闭模拟器失败',
        'label': '串行已暂停',
        'badge': '',
    }
    assert node_res['empty'] == {
        'mode': 'idle',
        'title': '串行调度',
        'label': '串行调度',
        'badge': '',
    }


def test_prison_countdown_signature_and_dom_refresh_in_node():
    """P2: Real Node test verifying prison countdown/order signature changes, re-render, open/scroll preservation, and config isolation."""
    node_res = _run_node_queue_ui_script(r"""
  const h = createHarness('/config/instA/overview');
  await new Promise((r) => setImmediate(r));

  const makePayload = (cfg, overrides = {}) => ({
    ok: true,
    config: cfg,
    prison: {
      has_data: true,
      meta_line: 'Lv37 · 入住 99/180',
      updated_text: '更新于 23:10',
      overview_lines: ['车间 1号 羊毛布料×48'],
      active_workshops: overrides.active_workshops || [
        { room: '1号生产车间', item: '羊毛布料', output: 48, tier_label: '短档', eta: '23:15 (剩5分)', done: false },
        { room: '2号生产车间', item: '羊毛布料', output: 30, tier_label: '短档', eta: '23:20 (剩10分)', done: false },
      ],
      active_raw: overrides.active_raw || [
        { room: '纺织原料车间', item: '羊毛', qty_text: '100 / 200', speed_label: '原料 · 1小时/轮', eta: '23:40 (剩30分)', done: false },
      ],
      weekly_orders: overrides.weekly_orders || [
        { name: '周订单A', progress_text: '10/20', stock: 5, status: '已接' },
      ],
      daily_orders: overrides.daily_orders || [
        { name: '日订单B', amount: 15, stock: 8, status: '待生产' },
      ],
    },
    raw_balance: [
      { item: '羊毛', stock: 120, supply: 20, demand: 15, net: 5, status: 'Surplus' },
    ],
  });

  const p5 = makePayload('instA');
  const p3 = makePayload('instA', {
    active_workshops: [
      { room: '1号生产车间', item: '羊毛布料', output: 48, tier_label: '短档', eta: '23:15 (剩3分)', done: false },
      { room: '2号生产车间', item: '羊毛布料', output: 30, tier_label: '短档', eta: '23:20 (剩10分)', done: false },
    ],
  });
  const pDone = makePayload('instA', {
    active_workshops: [
      { room: '1号生产车间', item: '羊毛布料', output: 48, tier_label: '短档', eta: '已完工待领', done: true },
      { room: '2号生产车间', item: '羊毛布料', output: 30, tier_label: '短档', eta: '23:20 (剩10分)', done: false },
    ],
  });
  const pRawEta = makePayload('instA', {
    active_raw: [
      { room: '纺织原料车间', item: '羊毛', qty_text: '120 / 200', speed_label: '原料 · 1小时/轮', eta: '23:40 (剩25分)', done: false },
    ],
  });
  const pWeekly = makePayload('instA', {
    weekly_orders: [
      { name: '周订单A', progress_text: '15/20', stock: 12, status: '已接（本轮交付5）' },
    ],
  });
  const pDaily = makePayload('instA', {
    daily_orders: [
      { name: '日订单B', amount: 15, stock: 15, status: '可交付' },
    ],
  });

  const sig5 = h.api.resonanceStatusSignature(p5);
  const sig3 = h.api.resonanceStatusSignature(p3);
  const sigDone = h.api.resonanceStatusSignature(pDone);
  const sigRaw = h.api.resonanceStatusSignature(pRawEta);
  const sigWeekly = h.api.resonanceStatusSignature(pWeekly);
  const sigDaily = h.api.resonanceStatusSignature(pDaily);
  result.distinctSigs = new Set([sig5, sig3, sigDone, sigRaw, sigWeekly, sigDaily]).size;

  // Render initial state, open both <details>, set scroll positions
  h.api.setState({ toolsData: p5, toolsLoading: false, lastResonanceFetchAt: Date.now() });
  h.api.renderInlinePrisonPanels();
  h.api.renderOverviewResonanceStatus();

  const panel = h.prisonCard.querySelector('.aogs-prison-inline-panel');
  const statusDet = panel.querySelector('details[data-section="status"]');
  const balanceDet = panel.querySelector('details[data-section="balance"]');
  statusDet.open = true;
  statusDet.dispatchEvent('toggle');
  balanceDet.open = true;
  balanceDet.dispatchEvent('toggle');
  panel.scrollTop = 44;
  statusDet.querySelector('.aogs-prison-details-body').scrollTop = 77;
  statusDet.querySelectorAll('.aogs-prison-table-wrap')[0].scrollLeft = 33;
  const ovrBody = h.overviewSection.querySelector('.aogs-ovr-body');
  ovrBody.scrollTop = 123;

  // Update countdown to 剩3分 -> must re-render and preserve open state + scroll
  h.api.setState({ toolsData: p3 });
  h.api.renderInlinePrisonPanels();
  h.api.renderOverviewResonanceStatus();

  const statusDetAfter3 = panel.querySelector('details[data-section="status"]');
  const balanceDetAfter3 = panel.querySelector('details[data-section="balance"]');
  result.after3 = {
    textHas3: statusDetAfter3.textContent.includes('23:15 (剩3分)'),
    textHasOld5: statusDetAfter3.textContent.includes('23:15 (剩5分)'),
    statusOpen: statusDetAfter3.open,
    balanceOpen: balanceDetAfter3.open,
    panelScrollTop: panel.scrollTop,
    detailsBodyScrollTop: statusDetAfter3.querySelector('.aogs-prison-details-body').scrollTop,
    tableScrollLeft: statusDetAfter3.querySelectorAll('.aogs-prison-table-wrap')[0].scrollLeft,
    ovrScrollTop: h.overviewSection.querySelector('.aogs-ovr-body').scrollTop,
  };

  // Update to 已完工待领 + weekly order update -> must re-render again
  h.api.setState({ toolsData: pDone });
  h.api.renderInlinePrisonPanels();
  result.afterDoneHasText = panel.querySelector('details[data-section="status"]').textContent.includes('已完工待领');

  h.api.setState({ toolsData: pWeekly });
  h.api.renderInlinePrisonPanels();
  result.afterWeeklyHasText = panel.querySelector('details[data-section="status"]').textContent.includes('15/20');

  // Switch config to instB -> must NOT display instA data and must trigger fetch for instB
  const pB = makePayload('instB', {
    active_workshops: [
      { room: '1号生产车间', item: '冲锋衣', output: 12, tier_label: '长档', eta: '01:00 (剩90分)', done: false },
    ],
  });
  h.fetchCalls.length = 0;
  h.setFetchHandler(async (url) => ({
    ok: true,
    status: 200,
    json: async () => pB,
  }));
  h.window.location.pathname = '/config/instB/overview';
  h.api.renderInlinePrisonPanels();
  // Immediately after switching (before instB fetch resolves), instA data must NOT appear
  result.switchBeforeFetchHasInstA = panel.textContent.includes('羊毛布料');
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));
  result.switchFetchedUrl = h.fetchCalls.find((u) => u.includes('/api/aogs/resonance-status')) || '';
  result.switchAfterFetchHasInstB = panel.textContent.includes('冲锋衣');
  result.switchAfterFetchHasInstA = panel.textContent.includes('羊毛布料');
""")
    assert node_res['distinctSigs'] == 6
    assert node_res['after3'] == {
        'textHas3': True,
        'textHasOld5': False,
        'statusOpen': True,
        'balanceOpen': True,
        'panelScrollTop': 44,
        'detailsBodyScrollTop': 77,
        'tableScrollLeft': 33,
        'ovrScrollTop': 123,
    }
    assert node_res['afterDoneHasText'] is True
    assert node_res['afterWeeklyHasText'] is True
    assert node_res['switchBeforeFetchHasInstA'] is False
    assert 'config=instB' in node_res['switchFetchedUrl']
    assert node_res['switchAfterFetchHasInstB'] is True
    assert node_res['switchAfterFetchHasInstA'] is False


def test_update_recovery_intent_logging_and_deduplication(tmp_path):
    """P2: Verify 5-stage per-instance update recovery logging, manual stop exclusion, dedup, and serial queue holder+waiter preservation."""
    import os
    import trio

    from alasio.backend.app.restart.restart_step import RestartStep
    from alasio.backend.app.restart.resume_file import OWNER_RESTART, RESUME_TOKEN_ENV, ResumeFiles
    from alasio.backend.worker.manager import WorkerManager, WorkerState
    from alasio.ext.path import PathStr
    from alasio.logger import logger
    from deploy import alasio_patches
    from deploy.patches import state as patch_state
    from deploy.patches import updater as updater_patch
    from module.scheduler.emulator_queue import EmulatorQueue

    alasio_patches.install_alasio_patches()
    assert updater_patch.install_update_recovery_hooks() is False

    class _TestWorkerManager(WorkerManager):
        """Isolated non-singleton WorkerManager subclass for recovery lifecycle tests."""

        def __init__(self):
            WorkerManager.__init__(self)
            self.resumed_starts = []
            self.scheduler_stops = []

        def on_worker_info(self, config, msg):
            pass

        def on_worker_state(self, config, state):
            pass

        def _worker_start_process(self, state, mod, config, child_conn, project_root='', mod_root='', path_main=''):
            child_conn.close()
            state.conn_close()
            self.resumed_starts.append((mod, config))
            with self._lock:
                self._set_state(state, 'running')
            return True, 'Success'

    def _new_mgr():
        mgr = object.__new__(_TestWorkerManager)
        _TestWorkerManager.__init__(mgr)
        return mgr

    def _add_running(mgr, config, state='running'):
        st = WorkerState(mod='aogs', config=config, state=state)
        st.set_state(state)
        mgr.state[config] = st
        return st

    def _simulate_disconnect(mgr, config):
        st = mgr.state.get(config)
        if st is None:
            return
        with mgr._lock:
            st.reset_runtime()
            if st.pending_restart:
                mgr._set_state(st, mgr.park_state)
            else:
                mgr._set_state(st, 'idle')

    logs: list[str] = []

    def _log_info(msg, *args, **kwargs):
        logs.append(str(msg))

    def _capture_logs():
        logs.clear()
        return mock.patch.object(logger, 'info', side_effect=_log_info)

    saved_env_token = os.environ.pop(RESUME_TOKEN_ENV, None)
    try:
        # Scenario 1: Update-only (2 running configs -> handoff -> post-restart receive -> resume once each)
        async def _scenario_update_only():
            updater_patch.reset_recovery_tracking()
            mgr = _new_mgr()
            _add_running(mgr, 'instA')
            _add_running(mgr, 'instB')
            files = ResumeFiles(folder=PathStr.new(str(tmp_path / 'resume_1')))

            with _capture_logs(), mock.patch.object(files, 'announce'):
                mgr.set_park_state('updating')
                waiting = mgr.restart_begin()
                assert waiting == ['instA', 'instB']
                _simulate_disconnect(mgr, 'instA')
                _simulate_disconnect(mgr, 'instB')
                ok, resume_list = mgr.restart_wait(timeout=1.0)
                assert ok is True
                assert resume_list == ['instA', 'instB']

                # Also verify duplicate entries passed to write are deduplicated
                cred = await files.write(['instA', 'instA', 'instB'], owner=OWNER_RESTART)

                # Simulate new backend process receiving the handoff file
                new_mgr = _new_mgr()
                step = RestartStep(worker_manager=new_mgr, files=files)
                os.environ[RESUME_TOKEN_ENV] = cred
                rec = await step.read_resume_intent()
                assert rec is not None
                assert rec.configs == ['instA', 'instB']

                # Resume each config; second attempt for same config must be skipped (at-most-once)
                assert new_mgr.worker_resume('aogs', 'instA')[0] is True
                assert new_mgr.worker_resume('aogs', 'instB')[0] is True
                ok_dup, dup_msg = new_mgr.worker_resume('aogs', 'instA')
                assert ok_dup is False
                assert 'already resumed' in dup_msg
                assert new_mgr.resumed_starts == [('aogs', 'instA'), ('aogs', 'instB')]

            for cfg in ('instA', 'instB'):
                assert any(f'[UpdateRecovery][stop_request] config="{cfg}"' in ln for ln in logs)
                assert any(f'[UpdateRecovery][handoff_write] config="{cfg}"' in ln and 'intent="resume"' in ln for ln in logs)
                assert any(f'[UpdateRecovery][handoff_received] config="{cfg}"' in ln and 'intent="queued"' in ln for ln in logs)
                assert any(f'[UpdateRecovery][resume_start] config="{cfg}"' in ln and 'status="started"' in ln for ln in logs)
            assert any('[UpdateRecovery][handoff_write] config="instA"' in ln and 'intent="dedup"' in ln for ln in logs)
            assert any('[UpdateRecovery][resume_start] config="instA"' in ln and 'already_resumed_in_session' in ln for ln in logs)

        trio.run(_scenario_update_only)

        # Scenario 2: Manual stop of 1 instance during update (parked + live stopping variants)
        async def _scenario_manual_stop_one():
            updater_patch.reset_recovery_tracking()
            mgr = _new_mgr()
            _add_running(mgr, 'instA')
            _add_running(mgr, 'instB')
            _add_running(mgr, 'instC')
            files = ResumeFiles(folder=PathStr.new(str(tmp_path / 'resume_2')))

            with _capture_logs(), mock.patch.object(files, 'announce'):
                mgr.set_park_state('updating')
                mgr.restart_begin()
                # instA finishes and parks in 'updating'; user cancels instA manually
                _simulate_disconnect(mgr, 'instA')
                assert mgr.state['instA'].state == 'updating'
                assert mgr.worker_kill('instA', restart_resume=False)[0] is True
                assert 'instA' not in mgr.state

                # instB is still stopping; user manually kills instB during update
                assert mgr.state['instB'].state == 'scheduler-stopping'
                assert mgr.state['instB'].pending_restart is True
                # Simulate kill completing immediately
                with mock.patch.object(WorkerState, 'wait_stopped', return_value=True):
                    assert mgr.worker_kill('instB', restart_resume=False)[0] is True
                _simulate_disconnect(mgr, 'instB')
                assert 'instB' not in mgr.state

                # instC finishes normally for update -> parks in 'updating'
                _simulate_disconnect(mgr, 'instC')
                ok, resume_list = mgr.restart_wait(timeout=1.0)
                assert ok is True
                assert resume_list == ['instC']

                # Defensive guard: even if cancelled configs were passed to write(), they are stripped!
                cred = await files.write(['instA', 'instB', 'instC'], owner=OWNER_RESTART)

                new_mgr = _new_mgr()
                step = RestartStep(worker_manager=new_mgr, files=files)
                os.environ[RESUME_TOKEN_ENV] = cred
                rec = await step.read_resume_intent()
                assert rec is not None
                assert rec.configs == ['instC']
                assert new_mgr.worker_resume('aogs', 'instA')[0] is False
                assert new_mgr.worker_resume('aogs', 'instB')[0] is False
                assert new_mgr.worker_resume('aogs', 'instC')[0] is True
                assert new_mgr.resumed_starts == [('aogs', 'instC')]

            assert any('[UpdateRecovery][resume_cancelled] config="instA"' in ln and 'manual_stop_cancelled_auto_resume' in ln for ln in logs)
            assert any('[UpdateRecovery][resume_cancelled] config="instB"' in ln and 'manual_kill_during_update' in ln for ln in logs)
            assert any('[UpdateRecovery][handoff_write] config="instA"' in ln and 'cancelled_before_handoff' in ln for ln in logs)
            assert any('[UpdateRecovery][handoff_write] config="instB"' in ln and 'cancelled_before_handoff' in ln for ln in logs)
            assert any('[UpdateRecovery][handoff_write] config="instC"' in ln and 'handoff_recorded' in ln for ln in logs)

        trio.run(_scenario_manual_stop_one)

        # Scenario 3: Cancel-all during update -> 0 configs in handoff, 0 resumed
        async def _scenario_cancel_all():
            updater_patch.reset_recovery_tracking()
            mgr = _new_mgr()
            _add_running(mgr, 'instA')
            _add_running(mgr, 'instB')
            files = ResumeFiles(folder=PathStr.new(str(tmp_path / 'resume_3')))

            with _capture_logs(), mock.patch.object(files, 'announce'):
                mgr.set_park_state('updating')
                mgr.restart_begin()
                _simulate_disconnect(mgr, 'instA')
                _simulate_disconnect(mgr, 'instB')
                assert mgr.worker_kill('instA', restart_resume=False)[0] is True
                assert mgr.worker_kill('instB', restart_resume=False)[0] is True
                ok, resume_list = mgr.restart_wait(timeout=1.0)
                assert ok is True
                assert resume_list == []

                cred = await files.write(resume_list, owner=OWNER_RESTART)
                new_mgr = _new_mgr()
                step = RestartStep(worker_manager=new_mgr, files=files)
                os.environ[RESUME_TOKEN_ENV] = cred
                rec = await step.read_resume_intent()
                assert rec is not None
                assert rec.configs == []
                assert new_mgr.resume_intent() == []
                assert new_mgr.resumed_starts == []

            assert any('[UpdateRecovery][resume_cancelled] config="instA"' in ln for ln in logs)
            assert any('[UpdateRecovery][resume_cancelled] config="instB"' in ln for ln in logs)
            assert any('[UpdateRecovery][handoff_write]' in ln and 'no_intended_configs' in ln for ln in logs)
            assert any('[UpdateRecovery][handoff_received]' in ln and 'empty_handoff' in ln for ln in logs)

        trio.run(_scenario_cancel_all)

        # Scenario 4: Serial queue holder busy + waiter queued during update-only
        async def _scenario_holder_busy_waiter_queued():
            updater_patch.reset_recovery_tracking()
            tmp_q = EmulatorQueue(
                config_path=str(tmp_path / 'eq_upd.json'),
                runtime_path=str(tmp_path / 'eq_upd_rt.json'),
                pid_alive_fn=lambda _pid: True,
                target_reader_fn=lambda name: {'serial': f'127.0.0.1:{16384 if name == "holder" else 16416}'},
                stop_emulator_fn=lambda _name: True,
            )
            tmp_q.save_config({
                'enabled': True,
                'max_emulators': 1,
                'order': ['holder', 'waiter'],
                'members': ['holder', 'waiter'],
                'close_emulator_on_manual_stop': False,
            })
            assert tmp_q.try_acquire('holder', 'ResonancePrison', pid=301) == (True, 'acquired')
            assert tmp_q.try_acquire('waiter', 'LostswordTreasure', pid=302) == (False, 'queued')

            mgr = _new_mgr()
            _add_running(mgr, 'holder')
            _add_running(mgr, 'waiter')
            files = ResumeFiles(folder=PathStr.new(str(tmp_path / 'resume_4')))

            with mock.patch('module.scheduler.emulator_queue.emulator_queue', tmp_q), \
                    _capture_logs(), mock.patch.object(files, 'announce'):
                mgr.set_park_state('updating')
                waiting = mgr.restart_begin()
                assert waiting == ['holder', 'waiter']
                # Update stop MUST NOT misclassify holder or waiter as manual stop or halt serial queue!
                with patch_state._SERIAL_HOOK_LOCK:
                    assert 'holder' not in patch_state._MANUAL_STOP_CONFIGS
                    assert 'waiter' not in patch_state._MANUAL_STOP_CONFIGS
                    assert 'holder' not in patch_state._PENDING_MANUAL_STOP_HOLDERS
                assert tmp_q.is_halted() is False
                assert tmp_q.is_holding('holder') is True
                assert 'waiter' in tmp_q.get_status()['waiters']

                # Waiter stops cleanly first -> parks in 'updating'
                _simulate_disconnect(mgr, 'waiter')
                assert mgr.state['waiter'].state == 'updating'
                # Holder stays busy and gets killed by restart_wait timeout escalation (restart_resume=True)
                with mock.patch.object(WorkerState, 'wait_stopped', return_value=True):
                    assert mgr.worker_kill('holder', restart_resume=True)[0] is True
                _simulate_disconnect(mgr, 'holder')
                assert mgr.state['holder'].state == 'updating'
                assert tmp_q.is_halted() is False

                ok, resume_list = mgr.restart_wait(timeout=1.0)
                assert ok is True
                assert resume_list == ['holder', 'waiter']

                cred = await files.write(resume_list, owner=OWNER_RESTART)
                new_mgr = _new_mgr()
                step = RestartStep(worker_manager=new_mgr, files=files)
                os.environ[RESUME_TOKEN_ENV] = cred
                rec = await step.read_resume_intent()
                assert rec is not None
                assert rec.configs == ['holder', 'waiter']
                assert new_mgr.worker_resume('aogs', 'holder')[0] is True
                assert new_mgr.worker_resume('aogs', 'waiter')[0] is True
                assert new_mgr.resumed_starts == [('aogs', 'holder'), ('aogs', 'waiter')]

            for cfg in ('holder', 'waiter'):
                assert any(f'[UpdateRecovery][stop_request] config="{cfg}"' in ln for ln in logs)
                assert any(f'[UpdateRecovery][handoff_write] config="{cfg}"' in ln and 'handoff_recorded' in ln for ln in logs)
                assert any(f'[UpdateRecovery][handoff_received] config="{cfg}"' in ln and 'handoff_accepted' in ln for ln in logs)
                assert any(f'[UpdateRecovery][resume_start] config="{cfg}"' in ln and 'auto_resume_started' in ln for ln in logs)

        trio.run(_scenario_holder_busy_waiter_queued)
    finally:
        updater_patch.reset_recovery_tracking()
        with patch_state._SERIAL_HOOK_LOCK:
            patch_state._MANUAL_STOP_CONFIGS.clear()
            patch_state._PENDING_MANUAL_STOP_HOLDERS.clear()
        if saved_env_token is not None:
            os.environ[RESUME_TOKEN_ENV] = saved_env_token
        else:
            os.environ.pop(RESUME_TOKEN_ENV, None)


def test_update_recovery_chained_lifecycle_startup_cleanup_and_check_failures(tmp_path):
    """P2: End-to-end 6-stage lifecycle trace, 3-scenario comparison, pre/post failures+halted cleanup, and update-check failure separation."""
    import os
    from types import SimpleNamespace
    import trio

    from alasio.backend.app.restart.restart_step import RestartStep
    from alasio.backend.app.restart.resume_file import OWNER_RESTART, RESUME_TOKEN_ENV, ResumeFiles
    from alasio.backend.app.restart.update_check import UpdateCheck
    from alasio.backend.worker.manager import WorkerManager, WorkerState
    from alasio.ext.path import PathStr
    from alasio.logger import logger
    from deploy import alasio_patches
    from deploy.git_manager import GitUpdateError
    from deploy.patches import serial_hooks
    from deploy.patches import state as patch_state
    from deploy.patches import updater as updater_patch
    from module.scheduler.emulator_queue import EmulatorQueue

    alasio_patches.install_alasio_patches()

    class _IsolatedManager(WorkerManager):
        def __init__(self):
            WorkerManager.__init__(self)
            self.resumed_starts = []

        def on_worker_info(self, config, msg):
            pass

        def on_worker_state(self, config, state):
            pass

        def _worker_start_process(self, state, mod, config, child_conn, project_root='', mod_root='', path_main=''):
            child_conn.close()
            state.conn_close()
            self.resumed_starts.append((mod, config))
            with self._lock:
                self._set_state(state, 'running')
            return True, 'Success'

    def _new_mgr():
        mgr = object.__new__(_IsolatedManager)
        _IsolatedManager.__init__(mgr)
        return mgr

    def _add_worker(mgr, config, state='running'):
        st = WorkerState(mod='aogs', config=config, state=state)
        st.set_state(state)
        mgr.state[config] = st
        return st

    def _disconnect(mgr, config):
        st = mgr.state.get(config)
        if st is None:
            return
        with mgr._lock:
            st.reset_runtime()
            mgr._set_state(st, mgr.park_state if st.pending_restart else 'idle')

    info_logs: list[str] = []
    warn_logs: list[str] = []
    saved_token = os.environ.pop(RESUME_TOKEN_ENV, None)

    def _capture_all():
        info_logs.clear()
        warn_logs.clear()
        return (
            mock.patch.object(logger, 'info', side_effect=lambda msg, *a, **kw: info_logs.append(str(msg))),
            mock.patch.object(logger, 'warning', side_effect=lambda msg, *a, **kw: warn_logs.append(str(msg))),
        )

    try:
        # (a) 1 active + 1 queued + pre-existing failure -> startup cleanup -> both resume once & chain through first_slot_acquire
        async def _scenario_a_active_and_queued():
            updater_patch.reset_recovery_tracking()
            alive_pids = {401, 402, 501, 502}
            stop_calls = []
            tmp_q = EmulatorQueue(
                config_path=str(tmp_path / 'eq_a.json'),
                runtime_path=str(tmp_path / 'eq_a_rt.json'),
                pid_alive_fn=lambda pid: pid in alive_pids,
                target_reader_fn=lambda name: {'serial': f'127.0.0.1:{16384 if name == "holder" else 16416}'},
                stop_emulator_fn=lambda name: (stop_calls.append(name), True)[1],
            )
            tmp_q.save_config({
                'enabled': True, 'max_emulators': 1,
                'order': ['holder', 'waiter', 'oldFail'],
                'members': ['holder', 'waiter', 'oldFail'],
                'close_emulator_on_manual_stop': False,
            })
            assert tmp_q.try_acquire('holder', 'ResonancePrison', pid=401) == (True, 'acquired')
            assert tmp_q.try_acquire('waiter', 'LostswordTreasure', pid=402) == (False, 'queued')
            tmp_q.fail('oldFail', 'previous_crash')
            pre_snap = tmp_q.get_status()
            assert 'oldFail' in pre_snap['failures']
            assert pre_snap['halted'] is False

            mgr = _new_mgr()
            _add_worker(mgr, 'holder')
            _add_worker(mgr, 'waiter')
            files = ResumeFiles(folder=PathStr.new(str(tmp_path / 'res_a')))
            p_info, p_warn = _capture_all()
            with mock.patch('module.scheduler.emulator_queue.emulator_queue', tmp_q), \
                    mock.patch.object(files, 'announce'), p_info, p_warn:
                mgr.set_park_state('updating')
                assert mgr.restart_begin() == ['holder', 'waiter']
                _disconnect(mgr, 'waiter')
                _disconnect(mgr, 'holder')
                ok, resume_list = mgr.restart_wait(timeout=1.0)
                assert (ok, resume_list) == (True, ['holder', 'waiter'])
                cred = await files.write(resume_list, owner=OWNER_RESTART)

                # Simulate old process exit & new backend startup cleanup
                alive_pids.difference_update({401, 402})
                stop_calls.clear()
                cleanup = serial_hooks._reset_serial_queue_on_startup(tmp_q)
                assert stop_calls == []
                assert cleanup['pre']['failure_configs'] == ['oldFail']
                assert cleanup['pre']['halted'] is False
                assert cleanup['post']['failure_configs'] == []
                assert cleanup['post']['halted'] is False
                assert cleanup['post']['holders'] == []
                assert cleanup['post']['waiters'] == []

                new_mgr = _new_mgr()
                step = RestartStep(worker_manager=new_mgr, files=files)
                os.environ[RESUME_TOKEN_ENV] = cred
                rec = await step.read_resume_intent()
                assert rec is not None and rec.configs == ['holder', 'waiter']

                assert new_mgr.worker_resume('aogs', 'holder')[0] is True
                assert new_mgr.worker_resume('aogs', 'holder')[0] is False  # at-most-once
                assert new_mgr.worker_resume('aogs', 'waiter')[0] is True
                assert new_mgr.worker_resume('aogs', 'waiter')[0] is False
                assert new_mgr.resumed_starts == [('aogs', 'holder'), ('aogs', 'waiter')]

                # First slot acquisition: holder acquires immediately, waiter queues until holder releases
                assert tmp_q.try_acquire('holder', 'ResonancePrison', pid=501) == (True, 'acquired')
                assert tmp_q.try_acquire('holder', 'ResonancePrison', pid=501) == (True, 'already_holder')
                assert tmp_q.try_acquire('waiter', 'LostswordTreasure', pid=502) == (False, 'queued')
                assert [ev['stage'] for ev in updater_patch.get_recovery_trace('waiter')] == [
                    'stop_request', 'handoff_write', 'handoff_received', 'resume_start',
                ]
                tmp_q.release('holder')
                assert tmp_q.try_acquire('waiter', 'LostswordTreasure', pid=502) == (True, 'acquired')

            expected_stages = [
                'stop_request', 'handoff_write', 'handoff_received', 'resume_start', 'first_slot_acquire',
            ]
            for cfg in ('holder', 'waiter'):
                trace = updater_patch.get_recovery_trace(cfg)
                assert [ev['stage'] for ev in trace] == expected_stages
                assert len({ev['trace_id'] for ev in trace}) == 1
                post_handoffs = {ev['handoff_id'] for ev in trace[1:]}
                assert len(post_handoffs) == 1 and next(iter(post_handoffs)) != ''
                assert sum(
                    1 for ln in info_logs
                    if f'[UpdateRecovery][first_slot_acquire] config="{cfg}"' in ln
                ) == 1
            assert any('[UpdateRecovery][startup_cleanup]' in ln and "pre_failures=['oldFail']" in ln for ln in info_logs)

        trio.run(_scenario_a_active_and_queued)

        # (b) Manually stopping 1 instance during update + pre-restart halted=True -> cancelled one never revives, survivor resumes once
        async def _scenario_b_manual_stop_one():
            updater_patch.reset_recovery_tracking()
            alive_pids = {601, 602, 702}
            tmp_q = EmulatorQueue(
                config_path=str(tmp_path / 'eq_b.json'),
                runtime_path=str(tmp_path / 'eq_b_rt.json'),
                pid_alive_fn=lambda pid: pid in alive_pids,
                target_reader_fn=lambda name: {'serial': f'127.0.0.1:{16384 if name == "holder" else 16416}'},
                stop_emulator_fn=lambda _name: True,
            )
            tmp_q.save_config({
                'enabled': True, 'max_emulators': 1,
                'order': ['holder', 'waiter'], 'members': ['holder', 'waiter'],
                'close_emulator_on_manual_stop': False,
            })
            assert tmp_q.try_acquire('holder', 'ResonancePrison', pid=601) == (True, 'acquired')
            assert tmp_q.try_acquire('waiter', 'LostswordTreasure', pid=602) == (False, 'queued')
            tmp_q.halt('holder', kind='manual_stop', reason='manual_keep_before_update')
            tmp_q.fail('waiter', 'stale_failure')

            mgr = _new_mgr()
            _add_worker(mgr, 'holder')
            _add_worker(mgr, 'waiter')
            files = ResumeFiles(folder=PathStr.new(str(tmp_path / 'res_b')))
            p_info, p_warn = _capture_all()
            with mock.patch('module.scheduler.emulator_queue.emulator_queue', tmp_q), \
                    mock.patch.object(files, 'announce'), p_info, p_warn:
                mgr.set_park_state('updating')
                mgr.restart_begin()
                with mock.patch.object(WorkerState, 'wait_stopped', return_value=True):
                    assert mgr.worker_kill('holder', restart_resume=False)[0] is True
                _disconnect(mgr, 'holder')
                _disconnect(mgr, 'waiter')
                ok, resume_list = mgr.restart_wait(timeout=1.0)
                assert (ok, resume_list) == (True, ['waiter'])

                # Even if holder were defensively passed into write(), it is stripped
                cred = await files.write(['holder', 'waiter'], owner=OWNER_RESTART)

                alive_pids.difference_update({601, 602})
                cleanup = serial_hooks._reset_serial_queue_on_startup(tmp_q)
                assert cleanup['pre']['halted'] is True
                assert cleanup['pre']['halt_kind'] == 'manual_stop'
                assert cleanup['pre']['failure_configs'] == ['waiter']
                assert cleanup['post']['halted'] is False
                assert cleanup['post']['failure_configs'] == []

                new_mgr = _new_mgr()
                step = RestartStep(worker_manager=new_mgr, files=files)
                os.environ[RESUME_TOKEN_ENV] = cred
                rec = await step.read_resume_intent()
                assert rec is not None and rec.configs == ['waiter']
                assert new_mgr.worker_resume('aogs', 'holder')[0] is False
                assert new_mgr.worker_resume('aogs', 'waiter')[0] is True
                assert new_mgr.worker_resume('aogs', 'waiter')[0] is False
                assert new_mgr.resumed_starts == [('aogs', 'waiter')]

                # Also verify cross-process get_status() observation path records first_slot_acquire
                assert tmp_q.try_acquire('waiter', 'LostswordTreasure', pid=702) == (True, 'acquired')
                _ = tmp_q.get_status()

            holder_trace = updater_patch.get_recovery_trace('holder')
            assert [ev['stage'] for ev in holder_trace] == ['stop_request', 'resume_cancelled', 'handoff_write']
            assert holder_trace[-1]['intent'] == 'skip'
            assert holder_trace[-1]['reason'] == 'cancelled_before_handoff'

            waiter_trace = updater_patch.get_recovery_trace('waiter')
            assert [ev['stage'] for ev in waiter_trace] == [
                'stop_request', 'handoff_write', 'handoff_received', 'resume_start', 'first_slot_acquire',
            ]

        trio.run(_scenario_b_manual_stop_one)

        # (c) Cancelling all -> empty handoff is status="ok" recovery_failure=false, zero revivals, not misclassified
        async def _scenario_c_cancel_all_and_cold_start():
            updater_patch.reset_recovery_tracking()
            tmp_q = EmulatorQueue(
                config_path=str(tmp_path / 'eq_c.json'),
                runtime_path=str(tmp_path / 'eq_c_rt.json'),
                pid_alive_fn=lambda _pid: False,
                target_reader_fn=lambda name: {'serial': f'127.0.0.1:{16384 if name == "holder" else 16416}'},
                stop_emulator_fn=lambda _name: True,
            )
            tmp_q.save_config({'enabled': True, 'max_emulators': 1, 'order': ['holder', 'waiter'], 'members': ['holder', 'waiter']})
            tmp_q.halt('holder', kind='manual_stop', reason='cancel_all_check')

            mgr = _new_mgr()
            _add_worker(mgr, 'holder')
            _add_worker(mgr, 'waiter')
            files = ResumeFiles(folder=PathStr.new(str(tmp_path / 'res_c')))
            p_info, p_warn = _capture_all()
            with mock.patch('module.scheduler.emulator_queue.emulator_queue', tmp_q), \
                    mock.patch.object(files, 'announce'), p_info, p_warn:
                mgr.set_park_state('updating')
                mgr.restart_begin()
                _disconnect(mgr, 'holder')
                _disconnect(mgr, 'waiter')
                assert mgr.worker_kill('holder', restart_resume=False)[0] is True
                assert mgr.worker_kill('waiter', restart_resume=False)[0] is True
                ok, resume_list = mgr.restart_wait(timeout=1.0)
                assert (ok, resume_list) == (True, [])
                cred = await files.write(resume_list, owner=OWNER_RESTART)

                cleanup = serial_hooks._reset_serial_queue_on_startup(tmp_q)
                assert cleanup['pre']['halted'] is True
                assert cleanup['post']['halted'] is False

                new_mgr = _new_mgr()
                step = RestartStep(worker_manager=new_mgr, files=files)
                os.environ[RESUME_TOKEN_ENV] = cred
                rec = await step.read_resume_intent()
                assert rec is not None and rec.configs == []
                assert new_mgr.resumed_starts == []

                # Cold start with no token also logs recovery_failure=false
                os.environ.pop(RESUME_TOKEN_ENV, None)
                assert await step.read_resume_intent() is None

            assert any('reason="empty_handoff"' in ln and 'recovery_failure=false' in ln for ln in info_logs)
            assert any('reason="no_handoff_record"' in ln and 'recovery_failure=false' in ln for ln in info_logs)
            assert updater_patch.get_update_check_failures() == []
            assert not any('[UpdateCheck][check_failed]' in ln for ln in warn_logs)

        trio.run(_scenario_c_cancel_all_and_cold_start)

        # (d) Update-check / update-apply failures logged separately under [UpdateCheck][check_failed]
        async def _scenario_d_update_check_failures_separate():
            updater_patch.reset_recovery_tracking()
            fake_mod = SimpleNamespace(
                name='aogs',
                root=PathStr.new(str(tmp_path)),
                entry=SimpleNamespace(mirrors=object(), pack_deps=(), requirements_file='requirements.txt'),
            )
            uc = UpdateCheck()
            uc.bind(mods={'aogs': fake_mod})
            mod_check = uc.mods['aogs']

            class _FailingJob:
                def __init__(self, exc):
                    self._exc = exc

                async def check(self):
                    raise self._exc

                async def update(self, _on_phase=None):
                    raise self._exc

            p_info, p_warn = _capture_all()
            with mock.patch('alasio.backend.app.restart.update_check.has_supervisor', return_value=True), \
                    p_info, p_warn:
                # 1) git exit 128 during check
                with mock.patch.object(
                    mod_check,
                    'job',
                    side_effect=mock.AsyncMock(
                        return_value=_FailingJob(GitUpdateError('git ls-remote returned exit code 128: fatal: unable to access'))
                    ),
                ):
                    await mod_check._run_update_check()
                mod_check._checked_mono = 0.0

                # 2) timeout during check
                with mock.patch.object(
                    mod_check,
                    'job',
                    side_effect=mock.AsyncMock(return_value=_FailingJob(TimeoutError('mirror check timed out'))),
                ):
                    await mod_check._run_update_check()

                # 3) dirty workspace during update_mod_repo
                step = RestartStep(worker_manager=_new_mgr(), update_check=uc)
                with mock.patch.object(
                    mod_check,
                    'job',
                    side_effect=mock.AsyncMock(return_value=_FailingJob(GitUpdateError('当前开发工作区有未提交改动'))),
                ):
                    assert await step.update_mod_repo('aogs') is None

            failures = updater_patch.get_update_check_failures()
            assert [(f['stage'], f['category']) for f in failures] == [
                ('check', 'git_exit_128'),
                ('check', 'timeout'),
                ('apply', 'dirty_workspace'),
            ]
            assert sum(1 for ln in warn_logs if '[UpdateCheck][check_failed]' in ln) == 3
            assert not any('[UpdateRecovery]' in ln for ln in warn_logs)

        trio.run(_scenario_d_update_check_failures_separate)
    finally:
        updater_patch.reset_recovery_tracking()
        with patch_state._SERIAL_HOOK_LOCK:
            patch_state._MANUAL_STOP_CONFIGS.clear()
            patch_state._PENDING_MANUAL_STOP_HOLDERS.clear()
        if saved_token is not None:
            os.environ[RESUME_TOKEN_ENV] = saved_token
        else:
            os.environ.pop(RESUME_TOKEN_ENV, None)


def test_queue_ui_stale_inflight_isolation_and_inventory_order_updates_in_node():
    """P2: Real Node JS test for queue dedup across shapes, stale in-flight isolation on switch, and inventory/order/countdown updates preserving open+scroll."""
    node_res = _run_node_queue_ui_script(r"""
  const h = createHarness('/config/instA/overview');
  await new Promise((r) => setImmediate(r));

  const defer = () => {
    let resolve;
    let reject;
    const promise = new Promise((res, rej) => { resolve = res; reject = rej; });
    return { promise, resolve, reject };
  };

  // 1) Deduplication across overlapping /api/aogs/queue vs /api/aogs/serial-queue shapes
  h.api.setState({
    latestData: {
      config: 'instA',
      lang: 'zh-CN',
      serial_queue: { enabled: true, halted: false, holder_count: 1, waiter_count: 1, running_count: 1 },
    },
    latestDataAt: 2000,
    serialData: {
      ok: true,
      status: {
        config: { enabled: true },
        halted: false,
        holders: { instA: { task: 'TaskA' } },
        waiters: { instA: { task: 'TaskA' }, instB: { task: 'TaskB' } },
      },
      rows: [
        { name: 'instA', worker_state: 'running', alive: true, queue_state: 'holding' },
        { name: 'instA', worker_state: 'running', alive: true, queue_state: 'holding' },
        { name: 'instB', worker_state: 'running', alive: true, queue_state: 'waiting' },
        { name: 'instB', worker_state: 'running', alive: true, queue_state: 'waiting' },
      ],
    },
    serialDataAt: 3000,
  });
  result.dedupFromSerial = h.api.computeHeaderSerialCounts(true);
  result.dedupFromQueue = h.api.computeHeaderSerialCounts(false);

  // 2) Stale in-flight /api/aogs/queue response must NOT overwrite newly selected instance panel
  const qA1 = defer();
  const qB1 = defer();
  const qA2 = defer();
  h.setFetchHandler((url) => {
    if (url.includes('/api/aogs/queue?config=instA') && !qA1.used) { qA1.used = true; return qA1.promise; }
    if (url.includes('/api/aogs/queue?config=instB')) return qB1.promise;
    if (url.includes('/api/aogs/queue?config=instA')) return qA2.promise;
    return Promise.resolve({ ok: true, status: 200, json: async () => ({ ok: true }) });
  });
  h.api.setState({ activeConfig: 'instA', latestData: null, latestDataAt: 0, latestSig: '' });
  const fA1 = h.api.fetchQueue(true);
  // Switch to instB while instA queue fetch is still in flight
  h.window.location.pathname = '/config/instB/overview';
  const fB1 = h.api.fetchQueue(true);
  qB1.resolve({
    ok: true,
    status: 200,
    json: async () => ({
      config: 'instB',
      lang: 'zh-CN',
      worker_state: 'running',
      running: { key: 'TaskB', name: '任务B', next_run: null },
      pending: [],
      waiting: [],
      serial_queue: { enabled: true, halted: false, holder_count: 1, waiter_count: 0, running_count: 1 },
    }),
  });
  await fB1;
  // Now slow instA response resolves late -> must be dropped!
  qA1.resolve({
    ok: true,
    status: 200,
    json: async () => ({
      config: 'instA',
      lang: 'zh-CN',
      worker_state: 'running',
      running: { key: 'TaskA_STALE', name: '旧任务A', next_run: null },
      pending: [],
      waiting: [],
      serial_queue: { enabled: true, halted: false, holder_count: 1, waiter_count: 1, running_count: 1 },
    }),
  });
  await fA1;
  result.queueAfterSwitch = {
    latestCfg: h.api.getState().latestData && h.api.getState().latestData.config,
    sidebarText: h.schedulerSlot.textContent,
  };

  // Switch back to instA and resolve newer qA2; verify stale response cannot overwrite same-name revisit
  h.window.location.pathname = '/config/instA/overview';
  const qAStale = defer();
  const qAFresh = defer();
  let aCall = 0;
  h.setFetchHandler((url) => {
    if (url.includes('/api/aogs/queue?config=instA')) {
      aCall += 1;
      return aCall === 1 ? qAStale.promise : qAFresh.promise;
    }
    return Promise.resolve({ ok: true, status: 200, json: async () => ({ ok: true }) });
  });
  const fAStale = h.api.fetchQueue(true);
  h.window.location.pathname = '/config/instB/overview';
  h.api.resetPerConfigState();
  h.api.setState({ activeConfig: 'instB' });
  h.window.location.pathname = '/config/instA/overview';
  const fAFresh = h.api.fetchQueue(true);
  qAFresh.resolve({
    ok: true,
    status: 200,
    json: async () => ({
      config: 'instA',
      lang: 'zh-CN',
      worker_state: 'running',
      running: { key: 'TaskA_FRESH', name: '新任务A', next_run: null },
      pending: [],
      waiting: [],
    }),
  });
  await fAFresh;
  qAStale.resolve({
    ok: true,
    status: 200,
    json: async () => ({
      config: 'instA',
      lang: 'zh-CN',
      worker_state: 'running',
      running: { key: 'TaskA_OLD', name: '过期任务A', next_run: null },
      pending: [],
      waiting: [],
    }),
  });
  await fAStale;
  result.queueSameConfigRevisit = h.schedulerSlot.textContent;

  // 3) Stale in-flight /api/aogs/resonance-status (success AND error) + /api/aogs/tool/status on switch
  const rA = defer();
  const rB = defer();
  const tA = defer();
  const tB = defer();
  h.setFetchHandler((url) => {
    if (url.includes('/api/aogs/resonance-status?config=instA')) return rA.promise;
    if (url.includes('/api/aogs/resonance-status?config=instB')) return rB.promise;
    if (url.includes('/api/aogs/tool/status?config=instA')) return tA.promise;
    if (url.includes('/api/aogs/tool/status?config=instB')) return tB.promise;
    return Promise.resolve({ ok: true, status: 200, json: async () => ({ ok: true }) });
  });
  h.window.location.pathname = '/config/instA/overview';
  h.api.resetPerConfigState();
  const loadRA = h.api.loadResonanceStatus(true);
  const loadTA = h.api.loadToolStatus(false);

  // Switch to instB while instA requests are still in flight (must NOT be blocked by toolsLoading!)
  h.window.location.pathname = '/config/instB/overview';
  const loadRB = h.api.loadResonanceStatus(false);
  const loadTB = h.api.loadToolStatus(false);
  rB.resolve({
    ok: true,
    status: 200,
    json: async () => ({
      ok: true,
      config: 'instB',
      dispatch: { stock: { drill: 10, enhance: 20 }, day: '2026-12-30' },
      material_planner: { rows: [{ label: '核心', owned: 40, target: 60, status: 'doing' }] },
      prison: {
        has_data: true,
        meta_line: 'Lv40 · 入住 100/180',
        updated_text: '更新于 01:00',
        active_workshops: [
          { room: '1号生产车间', item: '冲锋衣', output: 12, tier_label: '长档', eta: '02:00 (剩5分)', done: false },
        ],
        active_raw: [],
        weekly_orders: [{ name: '周单B', progress_text: '10/20', stock: 5, status: '已接' }],
        daily_orders: [{ name: '日单B', amount: 15, stock: 8, status: '待生产' }],
      },
      raw_balance: [{ item: '羊毛', stock: 120, supply: 20, demand: 15, net: 5, status: 'Surplus' }],
    }),
  });
  tB.resolve({ ok: true, status: 200, json: async () => ({ ok: true, config: 'instB', tools: [] }) });
  await Promise.all([loadRB, loadTB]);

  // Now stale instA resonance request REJECTS and stale tool request RESOLVES -> neither may touch instB!
  rA.reject(new Error('instA network failure'));
  tA.resolve({ ok: true, status: 200, json: async () => ({ ok: true, config: 'instA', tools: [] }) });
  await Promise.all([loadRA, loadTA]);

  result.afterStaleResonanceReject = {
    toolsCfg: h.api.getState().toolsData && h.api.getState().toolsData.config,
    toolsStatusMsg: h.api.getState().toolsStatusMsg,
    toolStatusCfg: h.api.getState().toolStatusData && h.api.getState().toolStatusData.config,
    prisonHasInstB: h.prisonCard.textContent.includes('冲锋衣'),
    prisonHasInstAError: h.prisonCard.textContent.includes('instA network failure'),
  };

  // 4) Countdown, inventory, and order updates render while preserving expand/collapse state & scroll positions
  const panel = h.prisonCard.querySelector('.aogs-prison-inline-panel');
  const statusDet = panel.querySelector('details[data-section="status"]');
  const balanceDet = panel.querySelector('details[data-section="balance"]');
  statusDet.open = true;
  statusDet.dispatchEvent('toggle');
  balanceDet.open = false;
  balanceDet.dispatchEvent('toggle');
  panel.scrollTop = 51;
  statusDet.querySelector('.aogs-prison-details-body').scrollTop = 88;
  statusDet.querySelectorAll('.aogs-prison-table-wrap')[0].scrollLeft = 29;
  const ovrBody = h.overviewSection.querySelector('.aogs-ovr-body');
  ovrBody.scrollTop = 142;

  const updatedPayload = {
    ok: true,
    config: 'instB',
    dispatch: { stock: { drill: 25, enhance: 20 }, day: '2026-12-30' },
    material_planner: { rows: [{ label: '核心', owned: 55, target: 60, status: 'doing' }] },
    prison: {
      has_data: true,
      meta_line: 'Lv40 · 入住 100/180',
      updated_text: '更新于 01:03',
      active_workshops: [
        { room: '1号生产车间', item: '冲锋衣', output: 12, tier_label: '长档', eta: '已完工待领', done: true },
      ],
      active_raw: [],
      weekly_orders: [{ name: '周单B', progress_text: '18/20', stock: 14, status: '已接（本轮交付8）' }],
      daily_orders: [{ name: '日单B', amount: 15, stock: 15, status: '可交付' }],
    },
    raw_balance: [{ item: '羊毛', stock: 95, supply: 12, demand: 15, net: -3, status: 'Deficit' }],
  };
  const sigBefore = h.api.resonanceStatusSignature(h.api.getState().toolsData);
  const sigAfter = h.api.resonanceStatusSignature(updatedPayload);
  h.api.setState({ toolsData: updatedPayload });
  h.api.renderInlinePrisonPanels();
  h.api.renderOverviewResonanceStatus();

  const statusDet2 = panel.querySelector('details[data-section="status"]');
  const balanceDet2 = panel.querySelector('details[data-section="balance"]');
  result.liveUpdate = {
    sigChanged: sigBefore !== sigAfter,
    countdownUpdated: statusDet2.textContent.includes('已完工待领') && !statusDet2.textContent.includes('剩5分'),
    weeklyOrderUpdated: statusDet2.textContent.includes('18/20') && statusDet2.textContent.includes('14'),
    dailyOrderUpdated: statusDet2.textContent.includes('可交付'),
    inventoryRawUpdated: balanceDet2.textContent.includes('95') && balanceDet2.textContent.includes('短缺'),
    inventoryOverviewUpdated: h.overviewSection.textContent.includes('战斗演习: 25') && h.overviewSection.textContent.includes('55 / 60'),
    statusOpenPreserved: statusDet2.open === true,
    balanceClosedPreserved: balanceDet2.open === false,
    panelScrollTop: panel.scrollTop,
    detailsBodyScrollTop: statusDet2.querySelector('.aogs-prison-details-body').scrollTop,
    tableScrollLeft: statusDet2.querySelectorAll('.aogs-prison-table-wrap')[0].scrollLeft,
    ovrScrollTop: h.overviewSection.querySelector('.aogs-ovr-body').scrollTop,
  };
""")
    assert node_res['dedupFromSerial'] == {
        'enabled': True, 'halted': False, 'haltReason': '', 'activeCount': 1, 'waiterCount': 1,
    }
    assert node_res['dedupFromQueue'] == {
        'enabled': True, 'halted': False, 'haltReason': '', 'activeCount': 1, 'waiterCount': 1,
    }
    assert node_res['queueAfterSwitch']['latestCfg'] == 'instB'
    assert '任务B' in node_res['queueAfterSwitch']['sidebarText']
    assert '旧任务A' not in node_res['queueAfterSwitch']['sidebarText']
    assert '新任务A' in node_res['queueSameConfigRevisit']
    assert '过期任务A' not in node_res['queueSameConfigRevisit']
    assert node_res['afterStaleResonanceReject'] == {
        'toolsCfg': 'instB',
        'toolsStatusMsg': '',
        'toolStatusCfg': 'instB',
        'prisonHasInstB': True,
        'prisonHasInstAError': False,
    }
    assert node_res['liveUpdate'] == {
        'sigChanged': True,
        'countdownUpdated': True,
        'weeklyOrderUpdated': True,
        'dailyOrderUpdated': True,
        'inventoryRawUpdated': True,
        'inventoryOverviewUpdated': True,
        'statusOpenPreserved': True,
        'balanceClosedPreserved': True,
        'panelScrollTop': 51,
        'detailsBodyScrollTop': 88,
        'tableScrollLeft': 29,
        'ovrScrollTop': 142,
    }


def test_queue_ui_resonance_status_401_renew_and_relogin_recovery():
    """queue_ui.js retries 401 after /api/auth/renew=200 and pauses polling with a relogin button on 401/401."""
    node_res = _run_node_queue_ui_script(r"""
  const h = createHarness('/config/instR/overview');
  const calls = [];
  let mode = 'renew_ok';
  let statusHits = 0;

  h.setFetchHandler(async (url) => {
    calls.push(String(url));
    if (String(url).startsWith('/api/aogs/resonance-status')) {
      statusHits += 1;
      if (mode === 'renew_ok' && statusHits === 1) {
        return { ok: false, status: 401, json: async () => ({ err: 'AUTH_TOKEN_INVALID' }) };
      }
      if (mode === 'renew_ok') {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            ok: true,
            config: 'instR',
            profit: { overview_line: '今日 +123,456' },
          }),
        };
      }
      return { ok: false, status: 401, json: async () => ({ err: 'AUTH_TOKEN_INVALID' }) };
    }
    if (String(url) === '/api/auth/renew') {
      if (mode === 'renew_ok') return { ok: true, status: 200, json: async () => ({}) };
      return { ok: false, status: 401, json: async () => ({ err: 'AUTH_TOKEN_INVALID' }) };
    }
    return { ok: true, status: 200, json: async () => ({ ok: true }) };
  });

  // Case 1: initial 401 -> /api/auth/renew returns 200 -> retries and renders data cleanly.
  h.api.resetPerConfigState();
  await h.api.loadResonanceStatus(true);
  result.renewOk = {
    authExpired: h.api.getState().authExpired,
    toolsCfg: h.api.getState().toolsData && h.api.getState().toolsData.config,
    toolsStatusMsg: h.api.getState().toolsStatusMsg,
    statusHits,
    renewCalled: calls.includes('/api/auth/renew'),
  };

  // Case 2: both resonance-status and /api/auth/renew return 401 -> shows 登录已过期 + relogin button, no auto-hammering.
  mode = 'renew_fail';
  calls.length = 0;
  statusHits = 0;
  h.api.resetPerConfigState();
  await h.api.loadResonanceStatus(true);
  const hitsAfterForce = statusHits;
  h.api.renderOverviewResonanceStatus();
  h.api.renderOverviewResonanceStatus();
  const reloginBtn = h.overviewSection.querySelector('.aogs-ovr-relogin-btn');
  result.renewFail = {
    authExpired: h.api.getState().authExpired,
    toolsStatusMsg: h.api.getState().toolsStatusMsg,
    hasReloginBtn: !!reloginBtn,
    reloginBtnText: reloginBtn ? reloginBtn.textContent : '',
    hitsAfterForce,
    hitsAfterTicks: statusHits,
  };
""")
    assert node_res['renewOk'] == {
        'authExpired': False,
        'toolsCfg': 'instR',
        'toolsStatusMsg': '',
        'statusHits': 2,
        'renewCalled': True,
    }
    assert node_res['renewFail'] == {
        'authExpired': True,
        'toolsStatusMsg': '登录已过期，请重新登录',
        'hasReloginBtn': True,
        'reloginBtnText': '重新登录',
        'hitsAfterForce': 1,
        'hitsAfterTicks': 1,
    }
