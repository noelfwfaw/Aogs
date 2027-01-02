"""Build a slim, relocatable portable Aogs Windows bundle (.7z).

Modeled after AlasApp's portable distribution:
- Bundled standalone CPython 3.12 (`toolkit/`, zero `pyvenv.cfg`!)
- Bundled portable Git (`toolkit/Git/`)
- Pre-installed Aogs-branded `alasio` wheel (matching `desktop/resources/app.asar`)
- Electron desktop shell (`desktop/`) + `Aogs.exe` launcher
- Bootstrap updater (`deploy/`) + clean `config/deploy.yaml` (`Password: null`)
- Excludes game assets, modules, OCR models, git history, and dev files —
  first launch downloads the latest commit from GitHub, and subsequent launches
  pull incremental updates via `deploy.installer`.

Usage:
    .\\.venv\\Scripts\\python.exe -m dev_tools.build_portable
    .\\.venv\\Scripts\\python.exe -m dev_tools.build_portable --mode lite
    .\\.venv\\Scripts\\python.exe -m dev_tools.build_portable --git-from-7z "D:\\...\\AlasApp_0.4.13_fullcn.7z"
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import sysconfig
import tomllib
import urllib.request
import zipfile
from pathlib import Path

from deploy.config import DEFAULT_PYPI_MIRRORS
from deploy.pip_manager import alasio_runtime_requirements, parse_requirements_file

AOGS_ROOT = Path(__file__).resolve().parents[1]
BUILD_DIR = AOGS_ROOT / 'build' / 'portable'
CACHE_DIR = BUILD_DIR / 'cache'
STAGE_PARENT = BUILD_DIR / 'stage'
DEFAULT_DIST_DIR = AOGS_ROOT / 'dist'

CONSOLE_BAT = """@echo off
setlocal
set "_root=%~dp0"
set "_root=%_root:~0,-1%"
cd /d "%_root%"
set "PYTHONUTF8=1"
set "_pyBin=%_root%\\toolkit"
set "_gitBin=%_root%\\toolkit\\Git\\mingw64\\bin"
set "_gitUcrtBin=%_root%\\toolkit\\Git\\ucrt64\\bin"
set "_gitCmd=%_root%\\toolkit\\Git\\cmd"
set "_adbBin=%_root%\\toolkit\\Lib\\site-packages\\adbutils\\binaries"
set "PATH=%_pyBin%;%_pyBin%\\Scripts;%_gitBin%;%_gitUcrtBin%;%_gitCmd%;%_adbBin%;%PATH%"
title Aogs Console
cmd /k
"""

UPDATE_BAT = """@echo off
setlocal
chcp 65001 >nul
cd /d "%~dp0"
set "PYTHONUTF8=1"
title Aogs Updater
"%~dp0toolkit\\python.exe" -m deploy.installer
set "EXIT_CODE=%ERRORLEVEL%"
if %EXIT_CODE% neq 0 pause
exit /b %EXIT_CODE%
"""

STRIP_PYTHON_DIRS = (
    'Lib/test',
    'Lib/idlelib',
    'Lib/tkinter',
    'Lib/turtledemo',
    'Lib/ensurepip/_bundled',  # keep? wait: handled separately after ensurepip
    'tcl',
    'Tools',
    'Doc',
)

FORBIDDEN_STAGE_ENTRIES = (
    'assets',
    'module',
    'bin',
    'dev_tools',
    'tests',
    '.git',
    '.venv',
    'log',
    'temp',
    'screenshots',
)


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _project_version() -> str:
    pyproject = AOGS_ROOT / 'pyproject.toml'
    if pyproject.is_file():
        data = tomllib.loads(pyproject.read_text(encoding='utf-8'))
        version = data.get('project', {}).get('version')
        if version:
            return str(version)
    return '0.1.0'


def _find_7z() -> Path | None:
    found = shutil.which('7z')
    if found:
        return Path(found)
    for candidate in (
        Path(r'C:\Program Files\7-Zip\7z.exe'),
        Path(r'C:\Program Files (x86)\7-Zip\7z.exe'),
    ):
        if candidate.is_file():
            return candidate
    return None


def _dir_size_mb(path: Path) -> float:
    total = 0
    for root, _, files in os.walk(path):
        for name in files:
            try:
                total += os.path.getsize(os.path.join(root, name))
            except OSError:
                pass
    return total / (1024 * 1024)


def _strip_bytecode(root: Path) -> None:
    for dirpath, dirnames, filenames in os.walk(root, topdown=False):
        if os.path.basename(dirpath) == '__pycache__':
            shutil.rmtree(dirpath, ignore_errors=True)
            continue
        for name in filenames:
            if name.endswith(('.pyc', '.pyo')):
                try:
                    os.remove(os.path.join(dirpath, name))
                except OSError:
                    pass


def _copy_tree_clean(src: Path, dst: Path) -> None:
    shutil.copytree(
        src,
        dst,
        ignore=shutil.ignore_patterns('__pycache__', '*.pyc', '*.pyo', '.git'),
    )


def _ensure_standalone_python(python_dir: Path | None) -> Path:
    if python_dir is not None:
        resolved = python_dir.resolve()
        if not (resolved / 'python.exe').is_file():
            raise RuntimeError(f'python.exe not found in --python-dir: {resolved}')
        if (resolved / 'pyvenv.cfg').exists():
            raise RuntimeError(f'--python-dir must be standalone CPython, not a venv: {resolved}')
        return resolved

    uv_exe = shutil.which('uv')
    if not uv_exe:
        raise RuntimeError(
            'uv was not found on PATH. Install uv or pass --python-dir <standalone CPython 3.12 dir>.'
        )

    py_cache = CACHE_DIR / 'python'
    py_cache.mkdir(parents=True, exist_ok=True)

    def _find_cached() -> Path | None:
        matches = sorted(py_cache.glob('cpython-3.12*-windows-x86_64-none/python.exe'))
        return matches[-1].parent if matches else None

    found = _find_cached()
    if found is None:
        print('==> Downloading standalone relocatable CPython 3.12 via uv...', flush=True)
        subprocess.run(
            [
                uv_exe,
                'python',
                'install',
                '3.12',
                '--managed-python',
                '--no-bin',
                '--install-dir',
                str(py_cache),
            ],
            check=True,
        )
        found = _find_cached()
    if found is None:
        raise RuntimeError(f'Could not locate downloaded CPython 3.12 under {py_cache}')
    print(f'==> Using standalone Python: {found}', flush=True)
    return found


def _stage_python(src_python: Path, toolkit_dir: Path) -> Path:
    print(f'==> Copying standalone Python {src_python} -> {toolkit_dir}', flush=True)
    _copy_tree_clean(src_python, toolkit_dir)

    py_exe = toolkit_dir / 'python.exe'
    # Ensure pip exists before stripping ensurepip bundles
    pip_check = subprocess.run(
        [str(py_exe), '-m', 'pip', '--version'],
        capture_output=True,
        text=True,
    )
    if pip_check.returncode != 0:
        print('==> Bootstrapping pip inside toolkit/ via ensurepip...', flush=True)
        subprocess.run([str(py_exe), '-m', 'ensurepip', '--upgrade'], check=True)

    # Remove unneeded stdlib bloat to keep the portable archive small
    for rel in STRIP_PYTHON_DIRS:
        if rel == 'Lib/ensurepip/_bundled':
            continue
        target = toolkit_dir / rel
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)

    # Remove uv's PEP 668 marker so both packager and end-user updater can pip install into toolkit/
    ext_managed = toolkit_dir / 'Lib' / 'EXTERNALLY-MANAGED'
    if ext_managed.is_file():
        ext_managed.unlink()

    # Remove any bundled venv cfg just in case (and assert below)
    if (toolkit_dir / 'pyvenv.cfg').exists():
        raise RuntimeError(f'Unexpected pyvenv.cfg inside standalone toolkit: {toolkit_dir}')

    return py_exe


def _resolve_pypi_mirrors(explicit: str | None = None) -> list[str]:
    """Choose PyPI mirror priority: explicit override, CI (pypi.org first), or CN defaults."""
    if explicit:
        mirrors = [explicit.strip()]
        for item in DEFAULT_PYPI_MIRRORS:
            if item not in mirrors:
                mirrors.append(item)
        return mirrors
    if os.environ.get('GITHUB_ACTIONS', '').lower() == 'true':
        official = 'https://pypi.org/simple'
        return [official, *[m for m in DEFAULT_PYPI_MIRRORS if m != official]]
    return list(DEFAULT_PYPI_MIRRORS)


def _install_alasio_and_deps(
    py_exe: Path,
    toolkit_dir: Path,
    *,
    mode: str,
    alasio_wheel: Path | None,
    pypi_mirror: str | None = None,
) -> None:
    site_packages = toolkit_dir / 'Lib' / 'site-packages'
    site_packages.mkdir(parents=True, exist_ok=True)

    if alasio_wheel is not None:
        print(f'==> Installing alasio wheel: {alasio_wheel}', flush=True)
        subprocess.run(
            [
                str(py_exe),
                '-m',
                'pip',
                'install',
                '--no-deps',
                '--no-cache-dir',
                '--no-warn-script-location',
                str(alasio_wheel),
            ],
            check=True,
        )
    else:
        src_sp = Path(sysconfig.get_paths()['purelib'])
        src_alasio = src_sp / 'alasio'
        dist_infos = sorted(src_sp.glob('alasio-*.dist-info'))
        if not src_alasio.is_dir() or not dist_infos:
            raise RuntimeError(
                f'Could not find installed alasio package in {src_sp}. '
                'Run `python -m dev_tools.build_desktop` first or pass --alasio-wheel.'
            )
        print(f'==> Copying Aogs-branded alasio package from {src_sp}', flush=True)
        _copy_tree_clean(src_alasio, site_packages / 'alasio')
        for di in dist_infos:
            _copy_tree_clean(di, site_packages / di.name)

    if mode == 'lite':
        packages = ['PyYAML>=6.0.3', 'packaging>=23', 'certifi']
    else:
        req_specs = parse_requirements_file(AOGS_ROOT / 'requirements.txt')
        alasio_deps = alasio_runtime_requirements(('image', 'backend'))
        packages = []
        seen: set[str] = set()
        for spec in [*req_specs, *alasio_deps]:
            norm = spec.strip()
            if not norm or norm.lower().startswith(('alasio', 'pytest', 'ruff', 'isort')):
                continue
            if norm not in seen:
                seen.add(norm)
                packages.append(norm)

    print(f'==> Installing {len(packages)} Python packages into toolkit/ (mode={mode})...', flush=True)
    last_err = ''
    for mirror in _resolve_pypi_mirrors(pypi_mirror):
        print(f'    Trying mirror: {mirror}', flush=True)
        cmd = [
            str(py_exe),
            '-m',
            'pip',
            'install',
            '--no-cache-dir',
            '--no-warn-script-location',
            '--disable-pip-version-check',
            '-i',
            mirror,
            *packages,
        ]
        res = subprocess.run(cmd, check=False)
        if res.returncode == 0:
            break
        last_err = f'pip failed (exit {res.returncode}) with mirror {mirror}'
    else:
        raise RuntimeError(last_err)

    # Re-verify alasio was not overwritten or deleted
    if not (site_packages / 'alasio' / 'deploy_data' / 'webapp' / 'app.asar').is_file():
        raise RuntimeError('alasio deploy_data/webapp/app.asar missing in toolkit after dependency install!')

    _strip_bytecode(toolkit_dir / 'Lib')


def _download_mingit(zip_dest: Path) -> Path:
    api_url = 'https://api.github.com/repos/git-for-windows/git/releases/latest'
    headers = {'User-Agent': 'Aogs-Portable-Builder'}
    token = os.environ.get('GITHUB_TOKEN') or os.environ.get('GH_TOKEN')
    if token:
        headers['Authorization'] = f'Bearer {token}'
    req = urllib.request.Request(api_url, headers=headers)
    with urllib.request.urlopen(req, timeout=20) as resp:
        release = json.loads(resp.read().decode('utf-8'))
    asset = next(
        (
            a
            for a in release.get('assets', [])
            if a.get('name', '').startswith('MinGit-')
            and a.get('name', '').endswith('-64-bit.zip')
            and 'busybox' not in a.get('name', '')
        ),
        None,
    )
    if asset is None:
        raise RuntimeError('Could not find MinGit 64-bit zip asset in latest git-for-windows release.')
    dl_url = asset['browser_download_url']
    print(f'==> Downloading {asset["name"]} ({asset["size"] / 1024 / 1024:.1f} MB)...', flush=True)
    zip_dest.parent.mkdir(parents=True, exist_ok=True)
    with urllib.request.urlopen(dl_url, timeout=180) as resp, zip_dest.open('wb') as out:
        shutil.copyfileobj(resp, out)
    return zip_dest


def _stage_git(
    toolkit_dir: Path,
    *,
    git_dir: Path | None,
    git_zip: Path | None,
    git_from_7z: Path | None,
) -> str:
    dst_git = toolkit_dir / 'Git'

    if git_dir is not None:
        src = git_dir.resolve()
        if not src.is_dir():
            raise RuntimeError(f'--git-dir not found: {src}')
        print(f'==> Copying portable Git from {src} -> {dst_git}', flush=True)
        shutil.copytree(src, dst_git)
        source_label = f'git-dir:{src}'
    elif git_zip is not None:
        src = git_zip.resolve()
        if not src.is_file():
            raise RuntimeError(f'--git-zip not found: {src}')
        print(f'==> Extracting portable Git zip {src} -> {dst_git}', flush=True)
        dst_git.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(src) as zf:
            zf.extractall(dst_git)
        source_label = f'git-zip:{src}'
    elif git_from_7z is not None:
        archive = git_from_7z.resolve()
        seven_z = _find_7z()
        if seven_z is None:
            raise RuntimeError('7z.exe is required for --git-from-7z.')
        if not archive.is_file():
            raise RuntimeError(f'--git-from-7z not found: {archive}')
        extract_tmp = BUILD_DIR / 'git_extract_tmp'
        if extract_tmp.exists():
            shutil.rmtree(extract_tmp)
        extract_tmp.mkdir(parents=True, exist_ok=True)
        print(f'==> Extracting portable Git from {archive}...', flush=True)
        subprocess.run(
            [
                str(seven_z),
                'x',
                str(archive),
                f'-o{extract_tmp}',
                '-y',
                'AzurLaneAutoScript\\toolkit\\Git\\*',
            ],
            check=True,
        )
        extracted = extract_tmp / 'AzurLaneAutoScript' / 'toolkit' / 'Git'
        if not extracted.is_dir():
            # Fallback search for any */toolkit/Git directory
            matches = list(extract_tmp.rglob('Git'))
            extracted = next(
                (
                    m for m in matches
                    if any(
                        (m / rel).is_file()
                        for rel in ('cmd/git.exe', 'ucrt64/bin/git.exe', 'mingw64/bin/git.exe')
                    )
                ),
                None,
            )  # type: ignore[assignment]
        if extracted is None or not extracted.is_dir():
            raise RuntimeError(f'No portable Git folder found inside {archive}')
        shutil.move(str(extracted), str(dst_git))
        shutil.rmtree(extract_tmp, ignore_errors=True)
        source_label = f'git-from-7z:{archive.name}'
    else:
        cached_zip = CACHE_DIR / 'MinGit-64-bit.zip'
        if not cached_zip.is_file():
            try:
                _download_mingit(cached_zip)
            except Exception as exc:
                raise RuntimeError(
                    f'Failed to download MinGit from GitHub ({exc}). '
                    'Pass --git-zip <MinGit.zip>, --git-dir <Git>, or --git-from-7z <AlasApp.7z>.'
                ) from exc
        dst_git.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(cached_zip) as zf:
            zf.extractall(dst_git)
        source_label = f'mingit:{cached_zip.name}'

    git_exe = next(
        (
            dst_git / rel
            for rel in ('cmd/git.exe', 'ucrt64/bin/git.exe', 'mingw64/bin/git.exe')
            if (dst_git / rel).is_file()
        ),
        None,
    )
    if git_exe is None:
        raise RuntimeError(f'git.exe not found in staged portable Git directory: {dst_git}')
    ver = subprocess.check_output([str(git_exe), '--version'], text=True).strip()
    print(f'==> Verified portable Git ({source_label}): {ver}', flush=True)
    return source_label


def _stage_desktop_and_bootstrap(stage: Path, toolkit_dir: Path) -> None:
    desktop_src = AOGS_ROOT / 'desktop'
    launcher_src = AOGS_ROOT / 'Aogs.exe'
    if not (desktop_src / 'Alasio.exe').is_file():
        raise RuntimeError(f'desktop/Alasio.exe missing: {desktop_src}. Run build_desktop first.')
    if not launcher_src.is_file():
        raise RuntimeError(f'Aogs.exe missing: {launcher_src}. Run build_desktop --launcher-only first.')

    print(f'==> Copying desktop/ and Aogs.exe -> {stage}', flush=True)
    shutil.copytree(desktop_src, stage / 'desktop')
    shutil.copy2(launcher_src, stage / 'Aogs.exe')

    # Keep desktop/resources/app.asar byte-identical to toolkit alasio's bundled copy
    bundled_asar = toolkit_dir / 'Lib' / 'site-packages' / 'alasio' / 'deploy_data' / 'webapp' / 'app.asar'
    desktop_asar = stage / 'desktop' / 'resources' / 'app.asar'
    if not bundled_asar.is_file():
        raise RuntimeError(f'Missing bundled app.asar: {bundled_asar}')
    if not desktop_asar.is_file() or _sha256_file(bundled_asar) != _sha256_file(desktop_asar):
        print('==> Syncing desktop/resources/app.asar from toolkit alasio wheel', flush=True)
        shutil.copy2(bundled_asar, desktop_asar)

    print('==> Copying deploy/ and clean config/...', flush=True)
    _copy_tree_clean(AOGS_ROOT / 'deploy', stage / 'deploy')

    config_dst = stage / 'config'
    config_dst.mkdir(parents=True, exist_ok=True)
    template_src = AOGS_ROOT / 'config' / 'deploy.template.yaml'
    shutil.copy2(template_src, config_dst / 'deploy.template.yaml')
    shutil.copy2(template_src, config_dst / 'deploy.yaml')

    for name in ('start_backend.bat', 'README.md'):
        src = AOGS_ROOT / name
        if src.is_file():
            shutil.copy2(src, stage / name)

    (stage / 'console.bat').write_text(CONSOLE_BAT, encoding='utf-8', newline='\r\n')
    (stage / 'update.bat').write_text(UPDATE_BAT, encoding='utf-8', newline='\r\n')


def _validate_stage(stage: Path) -> None:
    print('==> Validating portable stage...', flush=True)
    pyvenv_files = list(stage.rglob('pyvenv.cfg'))
    if pyvenv_files:
        raise RuntimeError(f'Forbidden pyvenv.cfg found in portable bundle: {pyvenv_files}')

    for forbidden in FORBIDDEN_STAGE_ENTRIES:
        if (stage / forbidden).exists():
            raise RuntimeError(f'Forbidden entry found in portable bundle: {stage / forbidden}')

    db_files = list((stage / 'config').glob('*.db*'))
    if db_files:
        raise RuntimeError(f'Forbidden database file found in portable config: {db_files}')

    deploy_text = (stage / 'config' / 'deploy.yaml').read_text(encoding='utf-8')
    for required in (
        'Repository: https://github.com/noelfwfaw/Aogs.git',
        'Branch: main',
        'PythonExecutable: ./toolkit/python.exe',
        'AdbExecutable: ./toolkit/Lib/site-packages/adbutils/binaries/adb.exe',
        'Port: 22277',
        'Password: null',
    ):
        if required not in deploy_text:
            raise RuntimeError(f'Missing expected setting in portable config/deploy.yaml: {required!r}')

    bundled_asar = stage / 'toolkit' / 'Lib' / 'site-packages' / 'alasio' / 'deploy_data' / 'webapp' / 'app.asar'
    desktop_asar = stage / 'desktop' / 'resources' / 'app.asar'
    if _sha256_file(bundled_asar) != _sha256_file(desktop_asar):
        raise RuntimeError('app.asar SHA-256 mismatch between desktop/ and toolkit/ alasio wheel!')


def _compress_stage(stage_parent: Path, output_path: Path, ultra: bool) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    if output_path.exists():
        output_path.unlink()

    seven_z = _find_7z()
    if seven_z is not None and output_path.suffix.lower() == '.7z':
        level = '-mx=9' if ultra else '-mx=7'
        print(f'==> Compressing portable bundle -> {output_path} ({level})...', flush=True)
        subprocess.run(
            [str(seven_z), 'a', '-t7z', level, '-mmt=on', str(output_path), 'Aogs'],
            cwd=str(stage_parent),
            check=True,
        )
        return output_path

    # Fallback to .zip if 7z is unavailable or .zip requested
    zip_out = output_path if output_path.suffix.lower() == '.zip' else output_path.with_suffix('.zip')
    print(f'==> Compressing portable bundle -> {zip_out} (ZIP)...', flush=True)
    with zipfile.ZipFile(zip_out, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for root, _, files in os.walk(stage_parent / 'Aogs'):
            for name in files:
                full = Path(root) / name
                rel = full.relative_to(stage_parent)
                zf.write(full, rel.as_posix())
    return zip_out


def _build_framework_upgrade(stage: Path, output: Path) -> None:
    """Publish only the portable runtime and the installer that swaps it."""
    output.parent.mkdir(parents=True, exist_ok=True)
    launcher = (
        '@echo off\r\nsetlocal\r\nchcp 65001 >nul\r\n'
        'set "PSModulePath="\r\n'
        'powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0upgrade_framework.ps1"\r\n'
        'set "EXIT_CODE=%ERRORLEVEL%"\r\npause\r\nexit /b %EXIT_CODE%\r\n'
    )
    with zipfile.ZipFile(output, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=6) as archive:
        archive.writestr('Upgrade.bat', launcher)
        script = Path(__file__).with_name('upgrade_framework.ps1').read_text(encoding='utf-8')
        archive.writestr('upgrade_framework.ps1', script.encode('utf-8-sig'))
        archive.write(stage / 'Aogs.exe', 'payload/Aogs.exe')
        for name in ('toolkit', 'desktop'):
            for path in (stage / name).rglob('*'):
                if path.is_file():
                    archive.write(path, 'payload/' + path.relative_to(stage).as_posix())


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    version = _project_version()
    parser = argparse.ArgumentParser(description='Build portable Aogs Windows bundle (.7z).')
    parser.add_argument('--mode', choices=('full', 'lite'), default='full', help='Dependency bundle mode.')
    parser.add_argument(
        '--output',
        type=Path,
        default=DEFAULT_DIST_DIR / f'Aogs_Portable_v{version}.7z',
        help='Output archive path.',
    )
    parser.add_argument('--python-dir', type=Path, default=None, help='Local standalone CPython 3.12 dir.')
    parser.add_argument('--git-dir', type=Path, default=None, help='Local portable Git directory.')
    parser.add_argument('--git-zip', type=Path, default=None, help='Local MinGit zip archive.')
    parser.add_argument('--git-from-7z', type=Path, default=None, help='Extract toolkit/Git from AlasApp .7z.')
    parser.add_argument('--alasio-wheel', type=Path, default=None, help='Install explicit alasio .whl.')
    parser.add_argument('--pypi-mirror', type=str, default=None, help='Preferred PyPI simple index URL.')
    parser.add_argument('--rebuild-desktop', action='store_true', help='Run build_desktop before packaging.')
    parser.add_argument('--framework-output', type=Path, help='Also build a standalone framework upgrade ZIP (full mode).')
    parser.add_argument('--ultra', action='store_true', help='Use 7z -mx=9 compression.')
    parser.add_argument('--keep-staging', action='store_true', help='Keep build/portable/stage after packing.')
    args = parser.parse_args(argv)
    if args.framework_output and (
        args.mode != 'full' or args.framework_output.suffix.lower() != '.zip'
        or args.framework_output.resolve() == args.output.with_suffix('.zip').resolve()
    ):
        parser.error('--framework-output needs full mode and a separate .zip path')
    return args


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    if args.rebuild_desktop:
        subprocess.run([sys.executable, '-m', 'dev_tools.build_desktop'], cwd=str(AOGS_ROOT), check=True)

    stage = STAGE_PARENT / 'Aogs'
    if STAGE_PARENT.exists():
        shutil.rmtree(STAGE_PARENT)
    stage.mkdir(parents=True, exist_ok=True)
    toolkit_dir = stage / 'toolkit'

    src_python = _ensure_standalone_python(args.python_dir)
    py_exe = _stage_python(src_python, toolkit_dir)
    _install_alasio_and_deps(
        py_exe,
        toolkit_dir,
        mode=args.mode,
        alasio_wheel=args.alasio_wheel,
        pypi_mirror=args.pypi_mirror,
    )
    git_source = _stage_git(
        toolkit_dir,
        git_dir=args.git_dir,
        git_zip=args.git_zip,
        git_from_7z=args.git_from_7z,
    )
    _stage_desktop_and_bootstrap(stage, toolkit_dir)
    _validate_stage(stage)

    archive_path = _compress_stage(STAGE_PARENT, args.output.resolve(), ultra=args.ultra)
    if args.framework_output:
        _build_framework_upgrade(stage, args.framework_output.resolve())
        print(f'==> Framework upgrade: {args.framework_output.resolve()}', flush=True)

    print('\n==> Portable build complete:')
    print(f'    Archive:      {archive_path} ({archive_path.stat().st_size / 1024 / 1024:.2f} MB)')
    print(f'    Mode:         {args.mode}')
    print(f'    Git source:   {git_source}')
    print(f'    Uncompressed: {_dir_size_mb(stage):.2f} MB')
    print(f'      toolkit/:   {_dir_size_mb(toolkit_dir):.2f} MB')
    print(f'      desktop/:   {_dir_size_mb(stage / "desktop"):.2f} MB')

    if not args.keep_staging:
        shutil.rmtree(STAGE_PARENT, ignore_errors=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
