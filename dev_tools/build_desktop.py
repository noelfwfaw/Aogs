"""Build the Aogs desktop UI (Electron shell + embedded-frontend alasio wheel + Aogs.exe launcher).

Usage:
    .\\.venv\\Scripts\\python.exe -m dev_tools.build_desktop
    .\\.venv\\Scripts\\python.exe -m dev_tools.build_desktop --launcher-only
"""

from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib.util
import json
import os
import shutil
import struct
import subprocess
import sys
import sysconfig
import zipfile
from pathlib import Path
from typing import Iterator

AOGS_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_ALASIO_DIR = AOGS_ROOT.parent / 'Alasio'
LAUNCHER_SOURCE = AOGS_ROOT / 'dev_tools' / 'launcher' / 'AogsLauncher.cs'
LAUNCHER_ICON = AOGS_ROOT / 'dev_tools' / 'launcher' / 'aogs.ico'
LAUNCHER_PNG = AOGS_ROOT / 'dev_tools' / 'launcher' / 'aogs.png'
UI_CIRCLE_PNG = AOGS_ROOT / 'dev_tools' / 'launcher' / 'aogs-circle.png'
UI_CIRCLE_SVG = AOGS_ROOT / 'dev_tools' / 'launcher' / 'aogs-circle.svg'
LAUNCHER_EXE = AOGS_ROOT / 'Aogs.exe'
DESKTOP_DIR = AOGS_ROOT / 'desktop'
PNPM_SPEC = 'pnpm@10'


def quote_windows_arg(arg: str) -> str:
    """Quote a single command-line argument using standard Windows argv escaping rules."""
    if arg and not any(ch in arg for ch in ' \t\n\v"'):
        return arg

    out = ['"']
    backslashes = 0
    for ch in arg:
        if ch == '\\':
            backslashes += 1
        elif ch == '"':
            out.append('\\' * (backslashes * 2 + 1))
            out.append('"')
            backslashes = 0
        else:
            if backslashes:
                out.append('\\' * backslashes)
                backslashes = 0
            out.append(ch)
    if backslashes:
        out.append('\\' * (backslashes * 2))
    out.append('"')
    return ''.join(out)


def find_csc_exe() -> Path | None:
    """Locate the highest-version .NET Framework 4.x C# compiler (csc.exe)."""
    candidates: list[Path] = []
    for base in (
        Path(r'C:\Windows\Microsoft.NET\Framework64'),
        Path(r'C:\Windows\Microsoft.NET\Framework'),
    ):
        if base.is_dir():
            matches = sorted(base.glob('v4.*/csc.exe'), reverse=True)
            candidates.extend(matches)
    return candidates[0] if candidates else None


def read_pe_subsystem(exe_path: Path) -> int:
    """Read the PE Optional Header Subsystem field (2 = Windows GUI, 3 = Windows CUI)."""
    data = exe_path.read_bytes()
    if len(data) < 0x40 or data[:2] != b'MZ':
        raise ValueError(f'Not a valid PE/MZ executable: {exe_path}')
    pe_offset = struct.unpack_from('<I', data, 0x3C)[0]
    if data[pe_offset:pe_offset + 4] != b'PE\x00\x00':
        raise ValueError(f'Missing PE signature in: {exe_path}')
    optional_header_offset = pe_offset + 24
    # Subsystem is at offset 68 in both PE32 and PE32+ Optional Headers.
    return struct.unpack_from('<H', data, optional_header_offset + 68)[0]


def sha256_file(path: Path) -> str:
    """Return the lowercase SHA-256 hex digest of a file."""
    digest = hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda: f.read(1 << 20), b''):
            digest.update(chunk)
    return digest.hexdigest()


def _find_npx() -> str:
    for name in ('npx.cmd', 'npx'):
        found = shutil.which(name)
        if found:
            return found
    raise RuntimeError('npx was not found on PATH; please install Node.js 22+.')


def _run(cmd: list[str], cwd: Path, env: dict[str, str] | None = None) -> None:
    print(f'==> ({cwd}) {" ".join(cmd)}', flush=True)
    subprocess.run(cmd, cwd=str(cwd), env=env, check=True)


def _site_packages_dir() -> Path:
    return Path(sysconfig.get_paths()['purelib'])


def _inject_frontend_icons(alasio_dir: Path) -> None:
    """Place circular Aogs brand logo and favicon into gitignored frontend/build output."""
    build_dir = alasio_dir / 'frontend' / 'build'
    if not build_dir.is_dir():
        return
    if UI_CIRCLE_SVG.is_file():
        icon_dir = build_dir / 'static' / 'icon'
        icon_dir.mkdir(parents=True, exist_ok=True)
        brand_dest = icon_dir / 'aogs-brand.svg'
        shutil.copy2(UI_CIRCLE_SVG, brand_dest)
        print(f'==> Injected UI brand logo -> {brand_dest}', flush=True)
        # Ensure per-instance ModIcon never repeats the portrait on every config row.
        legacy_mod_icon = icon_dir / 'aogs.svg'
        if legacy_mod_icon.exists():
            legacy_mod_icon.unlink()
            print(f'==> Removed legacy per-instance mod icon -> {legacy_mod_icon}', flush=True)
    if UI_CIRCLE_PNG.is_file():
        favicon_dest = build_dir / 'favicon.png'
        shutil.copy2(UI_CIRCLE_PNG, favicon_dest)
        print(f'==> Injected favicon -> {favicon_dest}', flush=True)


@contextlib.contextmanager
def _temporary_frontend_branding(alasio_dir: Path) -> Iterator[None]:
    """Temporarily display circular Aogs logo once at the top-left of ConfigAside, restoring Alasio afterward."""
    if not UI_CIRCLE_SVG.is_file():
        yield
        return

    fe_src = alasio_dir / 'frontend' / 'src'
    config_aside = fe_src / 'lib' / 'components' / 'aside' / 'ConfigAside.svelte'
    mod_icon = fe_src / 'lib' / 'components' / 'aside' / 'ModIcon.svelte'
    private_layout = fe_src / 'routes' / '(private)' / '+layout.svelte'

    patches = [
        (
            config_aside,
            '  <ScrollArea class="min-h-0 flex-1">',
            '  <div class="flex h-12 shrink-0 items-center justify-center border-b border-border" title="Aogs">\n'
            '    <img src="/static/icon/aogs-brand.svg" alt="Aogs" class="h-9 w-9 rounded-full object-contain" />\n'
            '  </div>\n'
            '  <ScrollArea class="min-h-0 flex-1">',
        ),
        (
            private_layout,
            '<ConfigAside class="pt-1 xl:pt-0" />',
            '<ConfigAside />',
        ),
        (
            mod_icon,
            '{#if mod && !failed}',
            '{#if mod && mod !== "aogs" && !failed}',
        ),
    ]

    backups: dict[Path, bytes] = {}
    try:
        for file_path, old, new in patches:
            if not file_path.is_file():
                raise RuntimeError(f'Expected frontend source file not found: {file_path}')
            raw = file_path.read_bytes()
            backups[file_path] = raw
            text = raw.decode('utf-8')
            if old not in text:
                raise RuntimeError(f'Expected patch anchor not found in {file_path}: {old!r}')
            file_path.write_text(text.replace(old, new, 1), encoding='utf-8')
        print('==> Temporarily applied Aogs top-left brand overlay to frontend/src', flush=True)
        yield
    finally:
        for file_path, raw in backups.items():
            file_path.write_bytes(raw)
        if backups:
            print('==> Restored original Alasio frontend/src files', flush=True)


@contextlib.contextmanager
def _temporary_webapp_icons(alasio_dir: Path) -> Iterator[None]:
    """Temporarily swap Electron app/tray icons during packaging, restoring Alasio afterward."""
    if not LAUNCHER_ICON.is_file() or not LAUNCHER_PNG.is_file():
        yield
        return

    from PIL import Image

    res_dir = alasio_dir / 'webapp' / 'resources'
    targets = [
        res_dir / 'app-icon.ico',
        res_dir / 'app-icon.png',
        res_dir / 'tray' / 'icon.ico',
        res_dir / 'tray' / 'icon.png',
        res_dir / 'tray' / 'icon@2x.png',
    ]
    backups: dict[Path, bytes] = {}
    for target in targets:
        if target.is_file():
            backups[target] = target.read_bytes()

    try:
        shutil.copy2(LAUNCHER_ICON, res_dir / 'app-icon.ico')
        shutil.copy2(LAUNCHER_ICON, res_dir / 'tray' / 'icon.ico')
        shutil.copy2(LAUNCHER_PNG, res_dir / 'app-icon.png')
        with Image.open(LAUNCHER_PNG) as im:
            im.convert('RGBA').resize((32, 32), Image.Resampling.LANCZOS).save(
                res_dir / 'tray' / 'icon.png', format='PNG'
            )
            im.convert('RGBA').resize((64, 64), Image.Resampling.LANCZOS).save(
                res_dir / 'tray' / 'icon@2x.png', format='PNG'
            )
        print('==> Temporarily applied Aogs icons to webapp/resources for packaging', flush=True)
        yield
    finally:
        for target, data in backups.items():
            target.write_bytes(data)
        if backups:
            print('==> Restored original Alasio webapp/resources icons', flush=True)


def _build_frontend(alasio_dir: Path, npx: str, env: dict[str, str]) -> None:
    frontend_dir = alasio_dir / 'frontend'
    if not (frontend_dir / 'node_modules').is_dir():
        _run([npx, '--yes', PNPM_SPEC, 'install', '--frozen-lockfile'], cwd=frontend_dir, env=env)
    _run([npx, '--yes', PNPM_SPEC, 'run', 'build'], cwd=frontend_dir, env=env)
    index_html = frontend_dir / 'build' / 'index.html'
    if not index_html.is_file():
        raise RuntimeError(f'Frontend build output missing: {index_html}')


def _ensure_electron_extracted(webapp_dir: Path) -> None:
    """Recover from Node 24 extract-zip leaving node_modules/electron/dist incomplete."""
    electron_dir = webapp_dir / 'node_modules' / 'electron'
    dist_dir = electron_dir / 'dist'
    electron_exe = dist_dir / 'electron.exe'
    if electron_exe.is_file():
        return

    pkg_json = electron_dir / 'package.json'
    checksums_json = electron_dir / 'checksums.json'
    cache_root = Path(os.environ.get('LOCALAPPDATA', '')) / 'electron' / 'Cache'
    if not pkg_json.is_file() or not checksums_json.is_file() or not cache_root.is_dir():
        return

    version = json.loads(pkg_json.read_text(encoding='utf-8'))['version']
    zip_name = f'electron-v{version}-win32-x64.zip'
    matches = sorted(cache_root.rglob(zip_name))
    if not matches:
        return

    zip_path = matches[0]
    checksums = json.loads(checksums_json.read_text(encoding='utf-8'))
    expected = checksums.get(zip_name)
    actual = sha256_file(zip_path)
    if expected and actual != expected:
        raise RuntimeError(f'Checksum mismatch for cached {zip_name}: expected {expected}, got {actual}')

    print(f'==> Extracting cached Electron archive {zip_path} -> {dist_dir}', flush=True)
    dist_dir.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zip_path) as zf:
        zf.extractall(dist_dir)

    dtd = dist_dir / 'electron.d.ts'
    if dtd.is_file():
        target = electron_dir / 'electron.d.ts'
        if target.exists():
            target.unlink()
        dtd.rename(target)
    (electron_dir / 'path.txt').write_text('electron.exe', encoding='utf-8')


def _build_webapp(alasio_dir: Path, npx: str, env: dict[str, str]) -> Path:
    webapp_dir = alasio_dir / 'webapp'
    electron_exe = webapp_dir / 'node_modules' / 'electron' / 'dist' / 'electron.exe'
    if not electron_exe.is_file():
        _run(
            [npx, '--yes', PNPM_SPEC, 'install', '--frozen-lockfile', '--config.side-effects-cache=false'],
            cwd=webapp_dir,
            env=env,
        )
        _ensure_electron_extracted(webapp_dir)
    _run([npx, '--yes', PNPM_SPEC, 'run', 'package'], cwd=webapp_dir, env=env)
    unpacked = webapp_dir / 'release' / 'win-unpacked'
    if not (unpacked / 'Alasio.exe').is_file() or not (unpacked / 'resources' / 'app.asar').is_file():
        raise RuntimeError(f'Expected Electron output missing in: {unpacked}')
    return unpacked


def _build_and_install_wheel(alasio_dir: Path) -> Path:
    if importlib.util.find_spec('pyproject_metadata') is None:
        _run(
            [sys.executable, '-m', 'pip', 'install', 'pyproject-metadata>=0.11.0,<=0.12.1'],
            cwd=AOGS_ROOT,
        )
    _run(
        [sys.executable, '-m', 'alasio.deploy_dev.wheel', 'build', '--root', str(alasio_dir), '--folder', 'alasio', '--require-static'],
        cwd=alasio_dir,
    )
    dist_dir = alasio_dir / 'dist'
    wheels = sorted(dist_dir.glob('alasio-*.whl'), key=lambda p: p.stat().st_mtime, reverse=True)
    if not wheels:
        raise RuntimeError(f'No alasio-*.whl produced in: {dist_dir}')
    _run(
        [sys.executable, '-m', 'alasio.deploy_dev.wheel', 'verify', str(dist_dir)],
        cwd=alasio_dir,
    )
    wheel = wheels[0]
    _run(
        [sys.executable, '-m', 'pip', 'install', '--no-deps', '--force-reinstall', str(wheel)],
        cwd=AOGS_ROOT,
    )
    site_packages = _site_packages_dir()
    manifest = site_packages / 'alasio' / 'deploy_data' / 'frontend-manifest.pack'
    bundled_asar = site_packages / 'alasio' / 'deploy_data' / 'webapp' / 'app.asar'
    if not manifest.is_file():
        raise RuntimeError(f'Installed wheel is missing frontend manifest: {manifest}')
    if not bundled_asar.is_file():
        raise RuntimeError(f'Installed wheel is missing webapp app.asar: {bundled_asar}')
    return bundled_asar


def _stage_desktop(alasio_dir: Path, unpacked: Path, npx: str, env: dict[str, str]) -> None:
    if DESKTOP_DIR.exists():
        shutil.rmtree(DESKTOP_DIR)
    print(f'==> Copying {unpacked} -> {DESKTOP_DIR}', flush=True)
    shutil.copytree(unpacked, DESKTOP_DIR)

    # Keep desktop/resources/app.asar byte-identical to the installed wheel's
    # deploy_data/webapp/app.asar so ShellUpdate.pending() never triggers a
    # spurious relaunch loop.
    bundled_asar = _site_packages_dir() / 'alasio' / 'deploy_data' / 'webapp' / 'app.asar'
    target_asar = DESKTOP_DIR / 'resources' / 'app.asar'
    if bundled_asar.is_file():
        print(f'==> Syncing {bundled_asar} -> {target_asar}', flush=True)
        shutil.copy2(bundled_asar, target_asar)

    webapp_dir = alasio_dir / 'webapp'
    _run(
        [npx, '--yes', PNPM_SPEC, 'exec', 'tsx', 'scripts/csp/verify-asar.ts', str(target_asar)],
        cwd=webapp_dir,
        env=env,
    )


def _compile_launcher(alasio_dir: Path) -> None:
    csc = find_csc_exe()
    if csc is None:
        raise RuntimeError('Could not locate .NET Framework 4.x csc.exe.')
    if not LAUNCHER_SOURCE.is_file():
        raise RuntimeError(f'Launcher source not found: {LAUNCHER_SOURCE}')

    cmd = [
        str(csc),
        '/nologo',
        '/target:winexe',
        '/optimize+',
        '/r:System.Windows.Forms.dll',
    ]
    icon = LAUNCHER_ICON if LAUNCHER_ICON.is_file() else (alasio_dir / 'webapp' / 'resources' / 'app-icon.ico')
    if icon.is_file():
        cmd.append(f'/win32icon:{icon}')
    cmd.append(f'/out:{LAUNCHER_EXE}')
    cmd.append(str(LAUNCHER_SOURCE))
    _run(cmd, cwd=AOGS_ROOT)

    subsystem = read_pe_subsystem(LAUNCHER_EXE)
    if subsystem != 2:
        raise RuntimeError(f'Expected GUI subsystem (2) for {LAUNCHER_EXE}, got {subsystem}')
    print(f'==> Built {LAUNCHER_EXE} (PE subsystem={subsystem}, size={LAUNCHER_EXE.stat().st_size} bytes)', flush=True)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description='Build Aogs desktop UI and launcher executable.')
    parser.add_argument(
        '--alasio-dir',
        type=Path,
        default=DEFAULT_ALASIO_DIR,
        help='Path to the local Alasio repository (default: ../Alasio).',
    )
    parser.add_argument('--skip-frontend', action='store_true', help='Skip building Alasio/frontend.')
    parser.add_argument('--skip-webapp', action='store_true', help='Skip building Alasio/webapp.')
    parser.add_argument('--skip-wheel', action='store_true', help='Skip building/installing the alasio wheel.')
    parser.add_argument('--launcher-only', action='store_true', help='Only compile Aogs.exe.')
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    alasio_dir = args.alasio_dir.resolve()
    if not alasio_dir.is_dir():
        raise RuntimeError(f'Alasio directory not found: {alasio_dir}')

    if not args.launcher_only:
        npx = _find_npx()
        env = os.environ.copy()
        env['CI'] = 'true'

        if not args.skip_frontend:
            with _temporary_frontend_branding(alasio_dir):
                _build_frontend(alasio_dir, npx, env)
        _inject_frontend_icons(alasio_dir)

        unpacked = alasio_dir / 'webapp' / 'release' / 'win-unpacked'
        if not args.skip_webapp:
            with _temporary_webapp_icons(alasio_dir):
                unpacked = _build_webapp(alasio_dir, npx, env)

        if not args.skip_wheel:
            _build_and_install_wheel(alasio_dir)

        _stage_desktop(alasio_dir, unpacked, npx, env)

    _compile_launcher(alasio_dir)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
