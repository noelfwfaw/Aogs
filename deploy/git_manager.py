"""Git bootstrap (shallow clone-in-place) and incremental update manager."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from deploy.config import DeployConfig

_SHA1_RE = re.compile(r'^[0-9a-fA-F]{40}$')


def _emit_status(msg: str) -> None:
    """Log status in Electron mode to avoid polluting the supervisor stdout pipe."""
    if os.environ.get('ALASIO_APP_ELECTRON_PID', ''):
        try:
            from alasio.logger import logger

            logger.info(msg)
            return
        except Exception:
            pass
    print(msg, flush=True)

CLIENT_SPARSE_CHECKOUT_PATTERNS = (
    '/*',
    '!/tests/',
    '!/.github/',
    '!/dev_tools/*',
    '/dev_tools/__init__.py',
    '/dev_tools/import_algs_config.py',
    '/dev_tools/run_task.py',
    '/dev_tools/run_tool.py',
    '/dev_tools/rogue_events/',
)


class GitUpdateError(RuntimeError):
    """Raised when git bootstrap or update fails."""


class GitManager:
    def __init__(self, config: DeployConfig):
        self.config = config
        self.root: Path = config.root

    def find_git(self) -> str:
        """Locate git executable: configured -> portable toolkit -> system PATH."""
        candidates = [
            self.config.resolve_path(self.config.git_executable),
            self.root / 'toolkit' / 'Git' / 'cmd' / 'git.exe',
            self.root / 'toolkit' / 'Git' / 'ucrt64' / 'bin' / 'git.exe',
            self.root / 'toolkit' / 'Git' / 'mingw64' / 'bin' / 'git.exe',
        ]
        for candidate in candidates:
            if candidate.is_file():
                return str(candidate)

        system_git = shutil.which('git')
        if system_git:
            return system_git

        raise GitUpdateError(
            'Git executable not found. Checked:\n'
            + '\n'.join(f'  - {p}' for p in candidates)
            + '\n  - system PATH (git)'
        )

    def _inline_network_config_args(self) -> list[str]:
        ssl_value = 'true' if self.config.ssl_verify else 'false'
        args = ['-c', f'http.sslVerify={ssl_value}']
        if self.config.git_proxy:
            args.extend(['-c', f'http.proxy={self.config.git_proxy}'])
            args.extend(['-c', f'https.proxy={self.config.git_proxy}'])
        return args

    def _run_git(
        self,
        git: str,
        args: list[str],
        *,
        check: bool = True,
        capture: bool = False,
        timeout: int = 600,
        extra_env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        cmd = [git, '-c', 'safe.directory=*', *args]
        env = {**os.environ, 'GIT_TERMINAL_PROMPT': '0', **(extra_env or {})}
        kwargs: dict[str, Any] = {}
        if sys.platform == 'win32' and capture:
            kwargs['creationflags'] = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        try:
            return subprocess.run(
                cmd,
                cwd=str(self.root),
                check=check,
                text=True,
                encoding='utf-8',
                errors='replace',
                capture_output=capture,
                timeout=timeout,
                env=env,
                **kwargs,
            )
        except subprocess.TimeoutExpired as exc:
            raise GitUpdateError(f'Git command timed out after {timeout}s: {" ".join(args)}') from exc
        except subprocess.CalledProcessError as exc:
            stderr = (exc.stderr or '').strip()
            detail = f'\n{stderr}' if stderr else ''
            raise GitUpdateError(
                f'Git command failed (exit {exc.returncode}): {" ".join(args)}{detail}'
            ) from exc

    def _run_git_cancellable(
        self,
        git: str,
        args: list[str],
        *,
        timeout: int = 60,
        cancel_event: threading.Event | None = None,
        extra_env: dict[str, str] | None = None,
    ) -> subprocess.CompletedProcess[str]:
        cmd = [git, '-c', 'safe.directory=*', *args]
        env = {**os.environ, 'GIT_TERMINAL_PROMPT': '0', **(extra_env or {})}
        kwargs: dict[str, Any] = {}
        if sys.platform == 'win32':
            kwargs['creationflags'] = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
        proc = subprocess.Popen(
            cmd,
            cwd=str(self.root),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding='utf-8',
            errors='replace',
            env=env,
            **kwargs,
        )
        deadline = time.monotonic() + timeout
        stdout = ''
        stderr = ''
        while True:
            if cancel_event is not None and cancel_event.is_set():
                proc.terminate()
                try:
                    proc.communicate(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.communicate()
                raise GitUpdateError(f'Git command cancelled: {" ".join(args)}')
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                proc.terminate()
                try:
                    proc.communicate(timeout=2)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.communicate()
                raise GitUpdateError(f'Git command timed out after {timeout}s: {" ".join(args)}')
            try:
                stdout, stderr = proc.communicate(timeout=min(0.1, remaining))
                break
            except subprocess.TimeoutExpired:
                continue

        if proc.returncode != 0:
            detail = f'\n{stderr.strip()}' if stderr and stderr.strip() else ''
            raise GitUpdateError(
                f'Git command failed (exit {proc.returncode}): {" ".join(args)}{detail}'
            )
        return subprocess.CompletedProcess(cmd, proc.returncode, stdout, stderr)

    def _remove_stale_locks(self) -> None:
        branch_rel = self.config.branch.replace('\\', '/')
        lock_paths = [
            self.root / '.git' / 'index.lock',
            self.root / '.git' / 'HEAD.lock',
            self.root / '.git' / 'refs' / 'heads' / f'{branch_rel}.lock',
        ]
        for lock_path in lock_paths:
            if lock_path.is_file():
                _emit_status(f'[Git] Removing stale lock file: {lock_path}')
                try:
                    lock_path.unlink()
                except OSError as exc:
                    _emit_status(f'[Git] Warning: could not remove {lock_path}: {exc}')

    def _configure_repo(self, git: str, *, set_autocrlf: bool = False) -> None:
        if set_autocrlf:
            self._run_git(git, ['config', '--local', 'core.autocrlf', 'false'], check=False, capture=True)
        self._run_git(git, ['config', '--local', 'core.longpaths', 'true'], check=False, capture=True)
        ssl_value = 'true' if self.config.ssl_verify else 'false'
        self._run_git(git, ['config', '--local', 'http.sslVerify', ssl_value], check=False, capture=True)

        if self.config.git_proxy:
            _emit_status(f'[Git] Using proxy: {self.config.git_proxy}')
            self._run_git(git, ['config', '--local', 'http.proxy', self.config.git_proxy], check=False, capture=True)
            self._run_git(git, ['config', '--local', 'https.proxy', self.config.git_proxy], check=False, capture=True)
        else:
            self._run_git(git, ['config', '--local', '--unset', 'http.proxy'], check=False, capture=True)
            self._run_git(git, ['config', '--local', '--unset', 'https.proxy'], check=False, capture=True)

    def _configure_client_sparse_checkout(self, git: str) -> bool:
        """Apply sparse-checkout rules on portable clients to exclude dev/test files."""
        if not self.config.is_portable:
            return False

        sparse_file = self.root / '.git' / 'info' / 'sparse-checkout'
        sparse_file.parent.mkdir(parents=True, exist_ok=True)
        expected = '\n'.join(CLIENT_SPARSE_CHECKOUT_PATTERNS) + '\n'
        existing = sparse_file.read_text(encoding='utf-8') if sparse_file.is_file() else None
        enabled_res = self._run_git(
            git, ['config', '--local', '--get', 'core.sparseCheckout'], check=False, capture=True
        )
        was_enabled = (enabled_res.stdout or '').strip().lower() == 'true'
        changed = (existing != expected) or (not was_enabled)
        if existing != expected:
            sparse_file.write_text(expected, encoding='utf-8')
        self._run_git(git, ['config', '--local', 'core.sparseCheckout', 'true'], check=False, capture=True)
        self._run_git(git, ['config', '--local', 'core.sparseCheckoutCone', 'false'], check=False, capture=True)
        return changed

    def _set_origin(self, git: str, repo_url: str) -> None:
        res = self._run_git(git, ['remote', 'set-url', 'origin', repo_url], check=False, capture=True)
        if res.returncode != 0:
            self._run_git(git, ['remote', 'add', 'origin', repo_url], capture=True)

    def _is_dirty(self, git: str) -> bool:
        res = self._run_git(git, ['status', '--porcelain'], check=False, capture=True)
        return res.returncode == 0 and bool((res.stdout or '').strip())

    def _rev_parse(self, git: str, rev: str) -> str | None:
        res = self._run_git(git, ['rev-parse', rev], check=False, capture=True)
        if res.returncode != 0:
            return None
        value = (res.stdout or '').strip()
        return value or None

    def current_commit(self) -> str:
        """Return HEAD 40-char commit SHA1, or '' when unavailable."""
        if not (self.root / '.git').exists():
            return ''
        try:
            git = self.find_git()
            return self._rev_parse(git, 'HEAD') or ''
        except GitUpdateError:
            return ''

    def is_ancestor(self, ancestor_rev: str, descendant_rev: str = 'HEAD') -> bool:
        """Return True if `ancestor_rev` is an ancestor of `descendant_rev`."""
        if not ancestor_rev or not (self.root / '.git').exists():
            return False
        try:
            git = self.find_git()
        except GitUpdateError:
            return False
        res = self._run_git(
            git,
            ['merge-base', '--is-ancestor', ancestor_rev, descendant_rev],
            check=False,
            capture=True,
        )
        return res.returncode == 0

    def commit_history(self, limit: int = 30) -> list[dict[str, Any]]:
        """Return recent commits formatted as Alasio `HistoryObj` dicts."""
        git = self.find_git()
        res = self._run_git(
            git,
            ['log', '-n', str(max(1, int(limit))), '--format=%H%x1f%an%x1f%at%x1f%s%x1f%b%x1e'],
            check=True,
            capture=True,
        )
        items: list[dict[str, Any]] = []
        for record in (res.stdout or '').split('\x1e'):
            record = record.strip('\r\n')
            if not record:
                continue
            fields = record.split('\x1f')
            if len(fields) < 5:
                continue
            sha, author, raw_time, title, detail = fields[0], fields[1], fields[2], fields[3], '\x1f'.join(fields[4:])
            sha = sha.strip()
            if not sha:
                continue
            try:
                ts = int(raw_time.strip())
            except ValueError:
                ts = 0
            items.append({
                'version': sha,
                'author': author.strip(),
                'time': ts,
                'title': title.strip(),
                'detail': detail.strip(),
            })
        return items

    def _candidate_repos(self) -> list[str]:
        urls = [self.config.repository]
        for mirror in self.config.git_mirrors:
            if mirror and mirror not in urls:
                urls.append(mirror)
        return urls

    def needs_bootstrap(self) -> bool:
        return not (self.root / '.git').exists() or not (self.root / 'gui.py').is_file() or not (self.root / 'module').is_dir()

    def check_remote_commit(
        self,
        *,
        timeout: int = 30,
        cancel_event: threading.Event | None = None,
    ) -> tuple[str, str]:
        """Read-only remote branch check via `git ls-remote`; returns `(local_sha, remote_sha)`."""
        git = self.find_git()
        branch = self.config.branch
        target_ref = f'refs/heads/{branch}'
        local_sha = self._rev_parse(git, 'HEAD') or ''
        net_args = self._inline_network_config_args()

        last_error: Exception | None = None
        for url in self._candidate_repos():
            try:
                res = self._run_git_cancellable(
                    git,
                    [*net_args, 'ls-remote', url, target_ref],
                    timeout=timeout,
                    cancel_event=cancel_event,
                )
            except GitUpdateError as exc:
                last_error = exc
                if cancel_event is not None and cancel_event.is_set():
                    raise
                continue

            fallback_sha = ''
            matched_sha = ''
            for line in (res.stdout or '').splitlines():
                parts = line.strip().split()
                if len(parts) < 2 or not _SHA1_RE.match(parts[0]):
                    continue
                if not fallback_sha:
                    fallback_sha = parts[0].lower()
                if parts[1] == target_ref:
                    matched_sha = parts[0].lower()
                    break
            remote_sha = matched_sha or fallback_sha
            if remote_sha:
                return local_sha, remote_sha
            last_error = GitUpdateError(f'Branch ref `{target_ref}` not found on {url}')

        assert last_error is not None
        raise last_error

    def fetch_for_update(
        self,
        *,
        timeout: int = 600,
        cancel_event: threading.Event | None = None,
    ) -> tuple[str, str, bool, bool]:
        """Fetch target branch into `FETCH_HEAD` without modifying working tree files."""
        git = self.find_git()
        branch = self.config.branch
        self._remove_stale_locks()
        is_dirty = self._is_dirty(git)
        self._configure_repo(git, set_autocrlf=self.config.is_portable)
        is_shallow = (self.root / '.git' / 'shallow').is_file()

        last_error: Exception | None = None
        for url in self._candidate_repos():
            self._set_origin(git, url)
            fetch_args = ['fetch', '--progress']
            if is_shallow:
                fetch_args.extend(['--depth', '1'])
            fetch_args.extend(['origin', branch])
            try:
                self._run_git_cancellable(
                    git,
                    fetch_args,
                    timeout=timeout,
                    cancel_event=cancel_event,
                )
                break
            except GitUpdateError as exc:
                last_error = exc
                if cancel_event is not None and cancel_event.is_set():
                    raise
        else:
            assert last_error is not None
            raise last_error

        local_head = self._rev_parse(git, 'HEAD') or ''
        remote_head = self._rev_parse(git, 'FETCH_HEAD') or ''
        if self.config.is_portable and local_head and remote_head and local_head == remote_head:
            if self._configure_client_sparse_checkout(git):
                self._run_git(git, ['reset', '--hard', 'HEAD'], check=False, capture=True)
        is_ahead = bool(
            local_head
            and remote_head
            and local_head != remote_head
            and self.is_ancestor(remote_head, 'HEAD')
        )
        return local_head, remote_head, is_dirty, is_ahead

    def apply_fetched_head(self) -> str:
        """Reset working tree to `FETCH_HEAD` and return the resulting `HEAD` SHA1."""
        git = self.find_git()
        self._configure_client_sparse_checkout(git)
        self._run_git(git, ['reset', '--hard', 'FETCH_HEAD'], check=True, capture=True)
        return self._rev_parse(git, 'HEAD') or ''

    def _fetch_with_fallback(self, git: str, branch: str, shallow: bool) -> str:
        last_error: Exception | None = None
        for url in self._candidate_repos():
            _emit_status(f'[Git] Fetching {url} (branch: {branch})...')
            self._set_origin(git, url)
            fetch_args = ['fetch', '--progress']
            if shallow:
                fetch_args.extend(['--depth', '1'])
            fetch_args.extend(['origin', branch])
            try:
                self._run_git(git, fetch_args, check=True, capture=False)
                return url
            except GitUpdateError as exc:
                last_error = exc
                _emit_status(f'[Git] Fetch failed from {url}: {exc}')
        assert last_error is not None
        raise last_error

    def git_install(self, *, bootstrap: bool = False, force: bool = False) -> bool:
        """Run bootstrap clone-in-place or incremental update.

        Returns True if the working tree was updated (or bootstrapped), False
        if already up to date or skipped in dev mode.
        """
        git = self.find_git()
        branch = self.config.branch
        is_bootstrap = bootstrap or self.needs_bootstrap()

        self._remove_stale_locks()

        if is_bootstrap:
            _emit_status(f'[Git] First-time setup: downloading Aogs ({branch}) into {self.root}')
            if not (self.root / '.git').exists():
                self._run_git(git, ['init'], capture=True)
            self._configure_repo(git, set_autocrlf=True)
            self._configure_client_sparse_checkout(git)
            self._fetch_with_fallback(git, branch, shallow=True)
            self._run_git(git, ['checkout', '-f', '-B', branch, 'FETCH_HEAD'])
            head_info = self._run_git(git, ['log', '-1', '--oneline'], check=False, capture=True)
            if head_info.stdout:
                _emit_status(f'[Git] Checked out: {head_info.stdout.strip()}')
            return True

        # Incremental update path
        if not self.config.is_portable and not force and self._is_dirty(git):
            _emit_status('[Git] Warning: dev workspace has uncommitted changes; skipping auto-reset.')
            return False

        self._configure_repo(git, set_autocrlf=self.config.is_portable)
        sparse_changed = self._configure_client_sparse_checkout(git)
        is_shallow = (self.root / '.git' / 'shallow').is_file()
        self._fetch_with_fallback(git, branch, shallow=is_shallow)

        local_head = self._rev_parse(git, 'HEAD')
        remote_head = self._rev_parse(git, 'FETCH_HEAD')
        if local_head and remote_head and local_head == remote_head:
            if sparse_changed:
                self._run_git(git, ['reset', '--hard', 'HEAD'], check=False, capture=True)
            _emit_status(f'[Git] Already up to date ({local_head[:7]}).')
            return False

        summary = self._run_git(git, ['log', '-1', '--oneline', 'FETCH_HEAD'], check=False, capture=True)
        if summary.stdout:
            _emit_status(f'[Git] Updating to: {summary.stdout.strip()}')
        self._run_git(git, ['reset', '--hard', 'FETCH_HEAD'])
        return True
