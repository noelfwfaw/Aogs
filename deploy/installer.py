"""Aogs portable bootstrap and auto-update CLI entrypoint.

Usage:
    python -m deploy.installer [--bootstrap] [--skip-git] [--skip-pip] [--force] [--no-pause]
"""

from __future__ import annotations

import argparse
import ctypes
import importlib.util
import sys
from pathlib import Path

from deploy.config import DeployConfig
from deploy.git_manager import GitManager, GitUpdateError
from deploy.pip_manager import PipManager, PipUpdateError


def _setup_console() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, 'reconfigure'):
            try:
                stream.reconfigure(encoding='utf-8', errors='replace')
            except Exception:
                pass
    if sys.platform == 'win32':
        try:
            ctypes.windll.kernel32.SetConsoleTitleW('Aogs Updater')
        except Exception:
            pass


def _pause_if_needed(no_pause: bool) -> None:
    if no_pause or not sys.stdin or not sys.stdin.isatty():
        return
    try:
        input('\nPress Enter to close... / 按回车键退出...')
    except EOFError:
        pass


def _check_core_imports() -> list[str]:
    missing: list[str] = []
    for module_name in ('alasio', 'yaml', 'hypercorn', 'trio', 'starlette'):
        if importlib.util.find_spec(module_name) is None:
            missing.append(module_name)
    return missing


def _print_network_help(config: DeployConfig) -> None:
    print('\n' + '=' * 60)
    print('  无法连接仓库完成下载，请检查网络或代理设置：')
    print(f'  Repository: {config.repository}')
    print(f'  Branch:     {config.branch}')
    print(f'  Config:     {config.deploy_yaml_path}')
    print('  如需代理，请在 config/deploy.yaml 中设置：')
    print('    Repo:')
    print('      GitProxy: http://127.0.0.1:7890')
    print('  设置完成后重新打开 Aogs.exe 即可。')
    print('=' * 60 + '\n', flush=True)


def run_installer(argv: list[str] | None = None) -> int:
    _setup_console()
    parser = argparse.ArgumentParser(description='Aogs bootstrap and auto-updater.')
    parser.add_argument('--root', type=Path, default=None, help='Override Aogs installation root.')
    parser.add_argument('--bootstrap', action='store_true', help='Force first-time bootstrap mode.')
    parser.add_argument('--skip-git', action='store_true', help='Skip git download/update.')
    parser.add_argument('--skip-pip', action='store_true', help='Skip pip dependency check/install.')
    parser.add_argument('--force', action='store_true', help='Allow resetting a dirty dev workspace.')
    parser.add_argument('--no-pause', action='store_true', help='Do not wait for Enter on failure.')
    parser.add_argument('--from-launcher', action='store_true', help='Invoked by Aogs.exe launcher.')
    args = parser.parse_args(argv)

    config = DeployConfig.load(root=args.root, create_deploy_yaml=True)
    git_mgr = GitManager(config)
    pip_mgr = PipManager(config)

    is_bootstrap = args.bootstrap or git_mgr.needs_bootstrap()

    print('=' * 60)
    print('  Aogs Updater')
    print(f'  Root:       {config.root}')
    print(f'  Repository: {config.repository} ({config.branch})')
    print(f'  Mode:       {"bootstrap" if is_bootstrap else "update"}')
    print('=' * 60, flush=True)

    if not is_bootstrap and not config.auto_update and not args.force:
        print('[Updater] AutoUpdate is disabled in config/deploy.yaml, skipping.', flush=True)
        return 0

    if not args.skip_git:
        try:
            git_mgr.git_install(bootstrap=is_bootstrap, force=args.force)
        except GitUpdateError as exc:
            print(f'[Updater] Git error: {exc}', flush=True)
            if is_bootstrap:
                _print_network_help(config)
                _pause_if_needed(args.no_pause)
                return 1
            print('[Updater] 更新检查失败，将使用本地版本继续启动...', flush=True)

    # Reload config in case git update refreshed deploy.template.yaml or updater.yaml
    config = DeployConfig.load(root=config.root, create_deploy_yaml=True)
    pip_mgr = PipManager(config)

    if not args.skip_pip:
        try:
            pip_mgr.pip_install()
        except PipUpdateError as exc:
            print(f'[Updater] Pip error: {exc}', flush=True)
            missing_core = _check_core_imports()
            if is_bootstrap or missing_core:
                if missing_core:
                    print(f'[Updater] Missing core modules: {", ".join(missing_core)}', flush=True)
                _pause_if_needed(args.no_pause)
                return 1
            print('[Updater] 依赖同步失败，尝试使用现有环境继续启动...', flush=True)

    if not (config.root / 'gui.py').is_file():
        print(f'[Updater] ERROR: gui.py not found in {config.root}', flush=True)
        _pause_if_needed(args.no_pause)
        return 1

    missing_core = _check_core_imports()
    if missing_core:
        print(f'[Updater] ERROR: Core Python modules missing: {", ".join(missing_core)}', flush=True)
        _pause_if_needed(args.no_pause)
        return 1

    print('[Updater] Ready.', flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(run_installer())
