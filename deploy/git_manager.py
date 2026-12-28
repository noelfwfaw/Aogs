"""Git bootstrap (shallow clone-in-place) and incremental update manager."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

from deploy.config import DeployConfig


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

    def _run_git(
        self,
        git: str,
        args: list[str],
        *,
        check: bool = True,
        capture: bool = False,
        timeout: int = 600,
    ) -> subprocess.CompletedProcess[str]:
        cmd = [git, '-c', 'safe.directory=*', *args]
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
            )
        except subprocess.TimeoutExpired as exc:
            raise GitUpdateError(f'Git command timed out after {timeout}s: {" ".join(args)}') from exc
        except subprocess.CalledProcessError as exc:
            stderr = (exc.stderr or '').strip()
            detail = f'\n{stderr}' if stderr else ''
            raise GitUpdateError(
                f'Git command failed (exit {exc.returncode}): {" ".join(args)}{detail}'
            ) from exc

    def _remove_stale_locks(self) -> None:
        branch_rel = self.config.branch.replace('\\', '/')
        lock_paths = [
            self.root / '.git' / 'index.lock',
            self.root / '.git' / 'HEAD.lock',
            self.root / '.git' / 'refs' / 'heads' / f'{branch_rel}.lock',
        ]
        for lock_path in lock_paths:
            if lock_path.is_file():
                print(f'[Git] Removing stale lock file: {lock_path}', flush=True)
                try:
                    lock_path.unlink()
                except OSError as exc:
                    print(f'[Git] Warning: could not remove {lock_path}: {exc}', flush=True)

    def _configure_repo(self, git: str) -> None:
        self._run_git(git, ['config', '--local', 'core.autocrlf', 'false'], check=False, capture=True)
        self._run_git(git, ['config', '--local', 'core.longpaths', 'true'], check=False, capture=True)
        ssl_value = 'true' if self.config.ssl_verify else 'false'
        self._run_git(git, ['config', '--local', 'http.sslVerify', ssl_value], check=False, capture=True)

        if self.config.git_proxy:
            print(f'[Git] Using proxy: {self.config.git_proxy}', flush=True)
            self._run_git(git, ['config', '--local', 'http.proxy', self.config.git_proxy], check=False, capture=True)
            self._run_git(git, ['config', '--local', 'https.proxy', self.config.git_proxy], check=False, capture=True)
        else:
            self._run_git(git, ['config', '--local', '--unset', 'http.proxy'], check=False, capture=True)
            self._run_git(git, ['config', '--local', '--unset', 'https.proxy'], check=False, capture=True)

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

    def _candidate_repos(self) -> list[str]:
        urls = [self.config.repository]
        for mirror in self.config.git_mirrors:
            if mirror and mirror not in urls:
                urls.append(mirror)
        return urls

    def needs_bootstrap(self) -> bool:
        return not (self.root / '.git').exists() or not (self.root / 'gui.py').is_file() or not (self.root / 'module').is_dir()

    def _fetch_with_fallback(self, git: str, branch: str, shallow: bool) -> str:
        last_error: Exception | None = None
        for url in self._candidate_repos():
            print(f'[Git] Fetching {url} (branch: {branch})...', flush=True)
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
                print(f'[Git] Fetch failed from {url}: {exc}', flush=True)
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
            print(f'[Git] First-time setup: downloading Aogs ({branch}) into {self.root}', flush=True)
            if not (self.root / '.git').exists():
                self._run_git(git, ['init'], capture=True)
            self._configure_repo(git)
            self._fetch_with_fallback(git, branch, shallow=True)
            self._run_git(git, ['checkout', '-f', '-B', branch, 'FETCH_HEAD'])
            head_info = self._run_git(git, ['log', '-1', '--oneline'], check=False, capture=True)
            if head_info.stdout:
                print(f'[Git] Checked out: {head_info.stdout.strip()}', flush=True)
            return True

        # Incremental update path
        if not self.config.is_portable and not force and self._is_dirty(git):
            print('[Git] Warning: dev workspace has uncommitted changes; skipping auto-reset.', flush=True)
            return False

        self._configure_repo(git)
        is_shallow = (self.root / '.git' / 'shallow').is_file()
        self._fetch_with_fallback(git, branch, shallow=is_shallow)

        local_head = self._rev_parse(git, 'HEAD')
        remote_head = self._rev_parse(git, 'FETCH_HEAD')
        if local_head and remote_head and local_head == remote_head:
            print(f'[Git] Already up to date ({local_head[:7]}).', flush=True)
            return False

        summary = self._run_git(git, ['log', '-1', '--oneline', 'FETCH_HEAD'], check=False, capture=True)
        if summary.stdout:
            print(f'[Git] Updating to: {summary.stdout.strip()}', flush=True)
        self._run_git(git, ['reset', '--hard', 'FETCH_HEAD'])
        return True
