"""Lightweight deploy/updater config reader (stdlib + optional PyYAML only).

Alasio's ``DeployModel`` strips unknown keys whenever it rewrites
``config/deploy.yaml`` (e.g. saving language/theme from Electron). Therefore:
- ``config/deploy.yaml`` strictly follows Alasio's schema.
- Extra updater-only options (optional PyPI/Git mirrors, InstallDependencies)
  live in an optional ``config/updater.yaml`` file with safe built-in defaults.
"""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

DEFAULT_REPOSITORY = 'https://github.com/noelfwfaw/Aogs.git'
DEFAULT_BRANCH = 'main'
DEFAULT_GIT_EXECUTABLE = './toolkit/Git/mingw64/bin/git.exe'
DEFAULT_PYTHON_EXECUTABLE = './toolkit/python.exe'
DEFAULT_ADB_EXECUTABLE = './toolkit/Lib/site-packages/adbutils/binaries/adb.exe'
DEFAULT_PYPI_MIRRORS = [
    'https://mirrors.aliyun.com/pypi/simple',
    'https://pypi.tuna.tsinghua.edu.cn/simple',
    'https://pypi.org/simple',
]


def _load_yaml_dict(path: Path) -> dict[str, Any]:
    """Load a YAML mapping safely without failing when PyYAML is absent."""
    if not path.is_file():
        return {}
    text = path.read_text(encoding='utf-8')
    try:
        import yaml  # type: ignore[import-untyped]
    except ImportError:
        return _parse_simple_yaml(text)
    loaded = yaml.safe_load(text)
    return loaded if isinstance(loaded, dict) else {}


def _parse_scalar(raw: str) -> Any:
    value = raw.strip()
    if not value or value.lower() in ('null', 'none', '~'):
        return None
    if value.lower() == 'true':
        return True
    if value.lower() == 'false':
        return False
    if (value.startswith('"') and value.endswith('"')) or (
        value.startswith("'") and value.endswith("'")
    ):
        return value[1:-1]
    if value.isdigit():
        return int(value)
    return value


def _parse_simple_yaml(text: str) -> dict[str, Any]:
    """Minimal fallback parser for two-level YAML mappings and string lists."""
    result: dict[str, Any] = {}
    section: str | None = None
    list_target: list[Any] | None = None

    for raw_line in text.splitlines():
        stripped = raw_line.strip()
        if not stripped or stripped.startswith('#'):
            continue
        indent = len(raw_line) - len(raw_line.lstrip(' '))

        if stripped.startswith('- ') and list_target is not None:
            list_target.append(_parse_scalar(stripped[2:]))
            continue

        if ':' not in stripped:
            continue
        key, rest = stripped.split(':', 1)
        key = key.strip()
        rest = rest.strip()
        # Drop inline comment outside quotes
        if rest and not rest.startswith(('"', "'")) and ' #' in rest:
            rest = rest.split(' #', 1)[0].strip()

        if indent == 0:
            list_target = None
            if rest == '':
                sec_dict: dict[str, Any] = {}
                result[key] = sec_dict
                section = key
            else:
                result[key] = _parse_scalar(rest)
                section = None
        else:
            target = result.setdefault(section, {}) if section else result
            if not isinstance(target, dict):
                continue
            if rest == '':
                new_list: list[Any] = []
                target[key] = new_list
                list_target = new_list
            else:
                target[key] = _parse_scalar(rest)
                list_target = None
    return result


def _merge_nested(base: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    merged = {k: (dict(v) if isinstance(v, dict) else v) for k, v in base.items()}
    for key, val in override.items():
        if isinstance(val, dict) and isinstance(merged.get(key), dict):
            merged[key] = _merge_nested(merged[key], val)
        else:
            merged[key] = val
    return merged


def _get(data: dict[str, Any], section: str, key: str, default: Any) -> Any:
    sec = data.get(section)
    if isinstance(sec, dict) and key in sec:
        val = sec[key]
        if val is not None or default is None:
            return val
    return default


def _as_str_list(value: Any, default: list[str]) -> list[str]:
    if isinstance(value, str):
        stripped = value.strip()
        return [stripped] if stripped else list(default)
    if isinstance(value, list):
        items = [str(item).strip() for item in value if str(item).strip()]
        return items if items else list(default)
    return list(default)


@dataclass
class DeployConfig:
    root: Path = field(default_factory=lambda: Path(__file__).resolve().parents[1])
    repository: str = DEFAULT_REPOSITORY
    branch: str = DEFAULT_BRANCH
    git_executable: str = DEFAULT_GIT_EXECUTABLE
    git_proxy: str | None = None
    ssl_verify: bool = True
    python_executable: str = DEFAULT_PYTHON_EXECUTABLE
    adb_executable: str = DEFAULT_ADB_EXECUTABLE
    auto_update: bool = True
    # Optional updater.yaml settings (never written to deploy.yaml)
    install_dependencies: bool = True
    requirements_file: str = 'requirements.txt'
    pypi_mirrors: list[str] = field(default_factory=lambda: list(DEFAULT_PYPI_MIRRORS))
    git_mirrors: list[str] = field(default_factory=list)

    @property
    def deploy_yaml_path(self) -> Path:
        return self.root / 'config' / 'deploy.yaml'

    @property
    def template_yaml_path(self) -> Path:
        return self.root / 'config' / 'deploy.template.yaml'

    @property
    def updater_yaml_path(self) -> Path:
        return self.root / 'config' / 'updater.yaml'

    @property
    def is_portable(self) -> bool:
        return (self.root / 'toolkit' / 'python.exe').is_file()

    def resolve_path(self, raw_path: str) -> Path:
        path = Path(raw_path)
        if path.is_absolute():
            return path
        return (self.root / path).resolve()

    def ensure_deploy_yaml(self) -> bool:
        """Create ``config/deploy.yaml`` from ``config/deploy.template.yaml`` if missing.

        Returns True if the file was created.
        """
        if self.deploy_yaml_path.is_file():
            return False
        if not self.template_yaml_path.is_file():
            return False
        self.deploy_yaml_path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(self.template_yaml_path, self.deploy_yaml_path)
        return True

    @classmethod
    def load(cls, root: Path | None = None, create_deploy_yaml: bool = True) -> 'DeployConfig':
        repo_root = (root or Path(__file__).resolve().parents[1]).resolve()
        instance = cls(root=repo_root)
        if create_deploy_yaml:
            instance.ensure_deploy_yaml()

        template_data = _load_yaml_dict(instance.template_yaml_path)
        deploy_data = _load_yaml_dict(instance.deploy_yaml_path)
        merged = _merge_nested(template_data, deploy_data)

        repo_raw = _get(merged, 'Repo', 'Repository', DEFAULT_REPOSITORY)
        branch_raw = _get(merged, 'Repo', 'Branch', DEFAULT_BRANCH)
        git_exe_raw = _get(merged, 'Repo', 'GitExecutable', DEFAULT_GIT_EXECUTABLE)
        git_proxy_raw = _get(merged, 'Repo', 'GitProxy', None)
        ssl_raw = _get(merged, 'Repo', 'SSLVerify', True)
        py_raw = _get(merged, 'Python', 'PythonExecutable', DEFAULT_PYTHON_EXECUTABLE)
        adb_raw = _get(merged, 'Adb', 'AdbExecutable', DEFAULT_ADB_EXECUTABLE)
        auto_raw = _get(merged, 'Update', 'AutoUpdate', True)

        instance.repository = str(repo_raw).strip() if repo_raw else DEFAULT_REPOSITORY
        instance.branch = str(branch_raw).strip() if branch_raw else DEFAULT_BRANCH
        instance.git_executable = str(git_exe_raw).strip() if git_exe_raw else DEFAULT_GIT_EXECUTABLE
        instance.git_proxy = str(git_proxy_raw).strip() if git_proxy_raw else None
        instance.ssl_verify = bool(ssl_raw) if ssl_raw is not None else True
        instance.python_executable = str(py_raw).strip() if py_raw else DEFAULT_PYTHON_EXECUTABLE
        instance.adb_executable = str(adb_raw).strip() if adb_raw else DEFAULT_ADB_EXECUTABLE
        instance.auto_update = bool(auto_raw) if auto_raw is not None else True

        updater_data = _load_yaml_dict(instance.updater_yaml_path)
        if updater_data:
            if 'InstallDependencies' in updater_data and updater_data['InstallDependencies'] is not None:
                instance.install_dependencies = bool(updater_data['InstallDependencies'])
            if updater_data.get('RequirementsFile'):
                instance.requirements_file = str(updater_data['RequirementsFile']).strip()
            if 'PypiMirrors' in updater_data and updater_data['PypiMirrors'] is not None:
                instance.pypi_mirrors = _as_str_list(updater_data['PypiMirrors'], DEFAULT_PYPI_MIRRORS)
            if 'GitMirrors' in updater_data and updater_data['GitMirrors'] is not None:
                instance.git_mirrors = _as_str_list(updater_data['GitMirrors'], [])

        return instance
