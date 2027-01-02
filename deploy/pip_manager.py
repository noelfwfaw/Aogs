"""Lightweight pip dependency checker and mirror-aware installer."""

from __future__ import annotations

import importlib.metadata
import os
import re
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

from deploy.config import DeployConfig

_SIMPLE_REQ_RE = re.compile(r'^\s*([A-Za-z0-9][A-Za-z0-9._-]*)(?:\[[^\]]*\])?\s*(.*?)\s*$')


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


class PipUpdateError(RuntimeError):
    """Raised when installing missing Python dependencies fails."""


def _normalize_name(name: str) -> str:
    return re.sub(r'[-_.]+', '-', name).lower()


def _strip_comment(line: str) -> str:
    if ' #' in line:
        line = line.split(' #', 1)[0]
    elif line.lstrip().startswith('#'):
        return ''
    return line.strip()


def parse_requirements_file(path: Path) -> list[str]:
    """Parse requirement specs, skipping comments, blanks, and editable local paths."""
    if not path.is_file():
        return []
    specs: list[str] = []
    seen_files: set[Path] = {path.resolve()}

    def _read(file_path: Path) -> None:
        for raw in file_path.read_text(encoding='utf-8').splitlines():
            line = _strip_comment(raw)
            if not line:
                continue
            if line.startswith(('-e ', '--editable ', '-e\t')):
                # Skip editable local checkouts like `-e ../Alasio[image,backend,test]`
                continue
            if line.startswith(('-r ', '--requirement ')):
                rel = line.split(None, 1)[1].strip()
                nested = (file_path.parent / rel).resolve()
                if nested.is_file() and nested not in seen_files:
                    seen_files.add(nested)
                    _read(nested)
                continue
            if line.startswith('-'):
                continue
            specs.append(line)

    _read(path)
    return specs


def alasio_runtime_requirements(extras: tuple[str, ...] = ('image', 'backend')) -> list[str]:
    """Read required runtime deps of the installed ``alasio`` package.

    This lets lite portable bundles fetch Alasio's runtime deps without
    reinstalling or overwriting the custom Aogs-branded ``alasio`` package.
    """
    try:
        dist = importlib.metadata.distribution('alasio')
    except importlib.metadata.PackageNotFoundError:
        return []
    requires = dist.requires or []
    result: list[str] = []
    for raw in requires:
        try:
            from packaging.requirements import Requirement
            req = Requirement(raw)
            if req.marker is None:
                result.append(str(req))
            else:
                for extra in extras:
                    if req.marker.evaluate({'extra': extra}):
                        result.append(raw.split(';', 1)[0].strip())
                        break
        except Exception:
            if ';' not in raw:
                result.append(raw.strip())
            else:
                spec, marker = raw.split(';', 1)
                if any(f'"{extra}"' in marker or f"'{extra}'" in marker for extra in extras):
                    result.append(spec.strip())
    return result


def is_requirement_satisfied(spec: str) -> bool:
    """Return True if a requirement spec is satisfied in the current interpreter."""
    try:
        from packaging.requirements import Requirement
        from packaging.version import Version
    except ImportError:
        match = _SIMPLE_REQ_RE.match(spec)
        if not match:
            return True
        name = _normalize_name(match.group(1))
        try:
            importlib.metadata.version(name)
            return True
        except importlib.metadata.PackageNotFoundError:
            return False

    try:
        req = Requirement(spec)
    except Exception:
        return True

    if req.marker is not None and not req.marker.evaluate():
        return True

    try:
        installed = importlib.metadata.version(req.name)
    except importlib.metadata.PackageNotFoundError:
        return False

    if not req.specifier:
        return True
    try:
        return req.specifier.contains(Version(installed), prereleases=True)
    except Exception:
        return True


class PipManager:
    def __init__(self, config: DeployConfig, python_executable: str | None = None):
        self.config = config
        self.python = python_executable or sys.executable

    def collect_requirements(self, *, include_alasio_extras: bool = True) -> list[str]:
        req_path = self.config.resolve_path(self.config.requirements_file)
        specs = parse_requirements_file(req_path)
        if include_alasio_extras:
            specs.extend(alasio_runtime_requirements())
        # Deduplicate while preserving order; never reinstall alasio itself
        deduped: list[str] = []
        seen: set[str] = set()
        for spec in specs:
            name_match = _SIMPLE_REQ_RE.match(spec)
            if name_match and _normalize_name(name_match.group(1)) == 'alasio':
                continue
            key = spec.strip()
            if key and key not in seen:
                seen.add(key)
                deduped.append(key)
        return deduped

    def missing_requirements(self, *, include_alasio_extras: bool = True) -> list[str]:
        missing: list[str] = []
        for spec in self.collect_requirements(include_alasio_extras=include_alasio_extras):
            if not is_requirement_satisfied(spec):
                missing.append(spec)
        return missing

    def _build_pip_cmd(self, packages: list[str], mirror: str | None) -> list[str]:
        cmd = [
            self.python,
            '-m',
            'pip',
            'install',
            '--disable-pip-version-check',
            '--no-warn-script-location',
        ]
        if self.config.git_proxy:
            cmd.extend(['--proxy', self.config.git_proxy])
        if mirror:
            cmd.extend(['-i', mirror])
            parsed = urlparse(mirror)
            if parsed.hostname and (parsed.scheme == 'http' or not self.config.ssl_verify):
                cmd.extend(['--trusted-host', parsed.hostname])
        elif not self.config.ssl_verify:
            cmd.extend(['--trusted-host', 'pypi.org', '--trusted-host', 'files.pythonhosted.org'])
        cmd.extend(packages)
        return cmd

    def pip_install(self, *, include_alasio_extras: bool = True) -> bool:
        """Install any missing Python dependencies.

        Returns True if packages were installed, False if already satisfied or skipped.
        """
        if not self.config.install_dependencies:
            _emit_status('[Pip] InstallDependencies is disabled, skipping.')
            return False

        missing = self.missing_requirements(include_alasio_extras=include_alasio_extras)
        if not missing:
            _emit_status('[Pip] All Python dependencies are up to date.')
            return False

        _emit_status(f'[Pip] Missing dependencies ({len(missing)}): {", ".join(missing)}')
        mirrors: list[str | None] = list(self.config.pypi_mirrors) if self.config.pypi_mirrors else [None]
        electron_mode = bool(os.environ.get('ALASIO_APP_ELECTRON_PID', ''))
        last_error: str = ''
        for mirror in mirrors:
            label = mirror or 'default PyPI'
            _emit_status(f'[Pip] Installing via {label}...')
            cmd = self._build_pip_cmd(missing, mirror)
            if electron_mode:
                kwargs: dict[str, object] = {
                    'capture_output': True,
                    'text': True,
                    'encoding': 'utf-8',
                    'errors': 'replace',
                }
                if sys.platform == 'win32':
                    flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0)
                    if flags:
                        kwargs['creationflags'] = flags
                res = subprocess.run(cmd, cwd=str(self.config.root), check=False, **kwargs)
            else:
                res = subprocess.run(cmd, cwd=str(self.config.root), check=False)
            if res.returncode == 0:
                _emit_status('[Pip] Dependencies installed successfully.')
                return True
            last_error = f'pip exited with code {res.returncode} using {label}'
            if electron_mode:
                stderr_tail = '\n'.join((getattr(res, 'stderr', '') or '').strip().splitlines()[-10:])
                if stderr_tail:
                    _emit_status(f'[Pip] stderr tail: {stderr_tail}')
            _emit_status(f'[Pip] Warning: {last_error}')

        raise PipUpdateError(f'Failed to install dependencies: {last_error}')
