"""Bridge Aogs's Git-based repository into Alasio's built-in Updater UI.

Alasio 2.0.12's Updater (`ModHistory`, `Update`, `RestartManager`) expects
a `.pack/history.pack` ledger and `Update.mirrors` pack-server URLs. Because
Aogs ships and updates via Git (`deploy/git_manager.py` + `deploy/pip_manager.py`),
this module idempotently adapts those three hooks inside the backend process:

1. `ModHistorySource.on_init` — read commit history from `git log` when no
   `.pack/history.pack` file exists.
2. `ModUpdateCheck` / `UpdateCheck` — treat Git-backed mods without pack
   mirrors as managed, populate the local commit SHA1, check remote HEAD via
   `git ls-remote`, and stage/apply updates via `git fetch` + `git reset --hard FETCH_HEAD`.
3. `RestartStep.update_mod_dep` — reconcile Python dependencies with
   `PipManager.pip_install()` instead of Alasio's `.pack` `InstallBase`.
"""

from __future__ import annotations

import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from deploy.config import DeployConfig
from deploy.git_manager import GitManager, GitUpdateError
from deploy.pip_manager import PipManager

_BRIDGE_INSTALLED = False


class _GitMirrorSentinel:
    """Truthy sentinel marking a Git-managed mod as having an update source."""

    def __init__(self, root: Path):
        self.root = root

    def __repr__(self) -> str:
        return f'_GitMirrorSentinel(root={self.root!r})'


def _is_git_mod(mod: Any) -> bool:
    """Return True when `mod` has no pack mirrors but is a Git repo with a configured remote."""
    if getattr(mod.entry, 'mirrors', None) is not None:
        return False
    root = Path(str(mod.root))
    if not (root / '.git').exists():
        return False
    cfg = DeployConfig.load(root=root, create_deploy_yaml=False)
    return bool(cfg.repository)


@dataclass
class GitDeployCheck:
    """Result object matching Alasio's `DeployCheck` interface."""

    local: str
    latest: str
    _uptodate: bool

    def uptodate(self) -> bool:
        return self._uptodate


class GitDeployJob:
    """Deploy job matching Alasio's `DeployJob` interface for Git-backed mods."""

    def __init__(self, root: Path, name: str = '', mod_check: Any = None):
        self.root = Path(root)
        self.name = name
        self.mod_check = mod_check
        self.changed = False
        self.local_version = ''
        self.latest_version = ''

    def _update_mod_info(self, current: str, latest: str, checked_at: int | None = None) -> None:
        if self.mod_check is None:
            return
        from alasio.backend.topic.update import UpdateInfo

        prev = self.mod_check.info
        self.mod_check.info = UpdateInfo(
            state=prev.state,
            current_version=current if current is not None else prev.current_version,
            latest_version=latest if latest is not None else prev.latest_version,
            checked_at=prev.checked_at if checked_at is None else checked_at,
            error='',
        )

    async def check(self) -> GitDeployCheck:
        import trio

        cancel_event = threading.Event()

        def _check_sync() -> GitDeployCheck:
            cfg = DeployConfig.load(root=self.root, create_deploy_yaml=False)
            mgr = GitManager(cfg)
            local, remote = mgr.check_remote_commit(cancel_event=cancel_event)
            is_uptodate = bool(
                local
                and remote
                and (local == remote or (not cfg.is_portable and mgr.is_ancestor(remote, 'HEAD')))
            )
            self.local_version = local
            self.latest_version = remote
            return GitDeployCheck(local=local, latest=remote, _uptodate=is_uptodate)

        try:
            return await trio.to_thread.run_sync(_check_sync, abandon_on_cancel=True)
        except trio.Cancelled:
            cancel_event.set()
            raise

    async def update(self, on_phase=None) -> bool:
        import trio

        self.changed = False
        cancel_event = threading.Event()

        if on_phase is not None:
            await on_phase('downloading')

        def _fetch_sync():
            cfg = DeployConfig.load(root=self.root, create_deploy_yaml=False)
            mgr = GitManager(cfg)
            local_head, remote_head, is_dirty, is_ahead = mgr.fetch_for_update(
                cancel_event=cancel_event
            )
            return cfg, mgr, local_head, remote_head, is_dirty, is_ahead

        try:
            cfg, mgr, local_head, remote_head, is_dirty, is_ahead = await trio.to_thread.run_sync(
                _fetch_sync, abandon_on_cancel=True
            )
        except trio.Cancelled:
            cancel_event.set()
            raise

        self.local_version = local_head
        self.latest_version = remote_head

        if local_head and remote_head and (local_head == remote_head or (not cfg.is_portable and is_ahead)):
            self._update_mod_info(local_head, remote_head, checked_at=int(time.time()))
            return True

        if not cfg.is_portable and is_dirty:
            raise GitUpdateError(
                '当前开发工作区有未提交改动，已跳过自动覆盖，请先提交或暂存本地改动后再更新'
            )

        if on_phase is not None:
            await on_phase('updating')

        new_head = await trio.to_thread.run_sync(mgr.apply_fetched_head)
        self.changed = True
        self.local_version = new_head
        self._update_mod_info(new_head, remote_head, checked_at=int(time.time()))
        return True


def install_git_updater_bridge() -> bool:
    """Idempotently install Git updater hooks onto Alasio backend classes."""
    global _BRIDGE_INSTALLED
    if _BRIDGE_INSTALLED:
        return False

    import trio
    from msgspec.structs import asdict

    from alasio.backend.app.restart.restart_step import RestartStep
    from alasio.backend.app.restart.update_check import ModUpdateCheck, UpdateCheck
    from alasio.backend.topic.mod import ModHistorySource
    from alasio.config.entry.loader import MOD_LOADER
    from alasio.deploy.history.decode_history import decode_history
    from alasio.ext.path.atomic import atomic_read_bytes
    from alasio.logger import logger

    # 1) ModHistorySource.on_init: fall back to git log when .pack/history.pack is absent
    def _git_history_on_init(self):
        dic_mod = MOD_LOADER.dict_mod
        out = {}
        for name, mod in dic_mod.items():
            if not name:
                continue
            pack_file = mod.root.joinpath('.pack/history.pack')
            if pack_file.exists():
                try:
                    history = decode_history(atomic_read_bytes(pack_file))
                except Exception as e:
                    logger.warning(f'Failed to load mod history "{pack_file}": {e}')
                    out[name] = {'data': [], 'error': f'{e.__class__.__name__}: {e}'}
                    continue
                out[name] = {'data': [asdict(obj) for obj in history]}
                continue

            root = Path(str(mod.root))
            if (root / '.git').exists():
                try:
                    cfg = DeployConfig.load(root=root, create_deploy_yaml=False)
                    out[name] = {'data': GitManager(cfg).commit_history(limit=30)}
                except Exception as e:
                    logger.warning(f'Failed to load git history for "{name}": {e}')
                    out[name] = {'data': [], 'error': f'{e.__class__.__name__}: {e}'}
                continue

            try:
                history = decode_history(atomic_read_bytes(pack_file))
                out[name] = {'data': [asdict(obj) for obj in history]}
            except Exception as e:
                logger.warning(f'Failed to load mod history "{pack_file}": {e}')
                out[name] = {'data': [], 'error': f'{e.__class__.__name__}: {e}'}
        return out

    ModHistorySource.on_init = _git_history_on_init

    # 2) ModUpdateCheck: recognize Git-backed mods as managed and supply GitDeployJob
    orig_parse_mirrors = ModUpdateCheck._parse_mirrors
    orig_job = ModUpdateCheck.job
    orig_set_initial_states = UpdateCheck.set_initial_states

    def _git_parse_mirrors(self):
        mirrors = orig_parse_mirrors(self)
        if mirrors is not None:
            self._is_git_update = False
            return mirrors
        if _is_git_mod(self.mod):
            self._is_git_update = True
            return _GitMirrorSentinel(Path(str(self.mod.root)))
        self._is_git_update = False
        return None

    async def _git_job(self):
        if getattr(self, '_is_git_update', False):
            return GitDeployJob(root=Path(str(self.mod.root)), name=self.name, mod_check=self)
        return await orig_job(self)

    def _git_set_initial_states(self):
        orig_set_initial_states(self)
        for mod in self.mods.values():
            if getattr(mod, '_is_git_update', False) and not mod.info.current_version:
                root = Path(str(mod.mod.root))
                cfg = DeployConfig.load(root=root, create_deploy_yaml=False)
                local_sha = GitManager(cfg).current_commit()
                if local_sha:
                    mod.set_state(mod.info.state, current=local_sha)

    ModUpdateCheck._parse_mirrors = _git_parse_mirrors
    ModUpdateCheck.job = _git_job
    UpdateCheck.set_initial_states = _git_set_initial_states

    # 3) RestartStep.update_mod_dep: sync Python deps via PipManager for Git mods
    orig_update_mod_dep = RestartStep.update_mod_dep

    async def _git_update_mod_dep(self, name):
        mod_check = self.update_check.mods.get(name, None)
        if mod_check is not None and getattr(mod_check, '_is_git_update', False):
            logger.info(f'[Update] Syncing Python dependencies for "{name}" via pip')
            root = Path(str(mod_check.mod.root))
            try:
                cfg = DeployConfig.load(root=root, create_deploy_yaml=False)
                await trio.to_thread.run_sync(PipManager(cfg).pip_install)
            except Exception as e:
                logger.error(f'[Update] Failed to update the dependencies of "{name}": {e}')
                logger.exception(e)
                return False
            return True
        return await orig_update_mod_dep(self, name)

    RestartStep.update_mod_dep = _git_update_mod_dep

    _BRIDGE_INSTALLED = True
    logger.info('[Update] Installed Aogs Git updater bridge')
    return True
