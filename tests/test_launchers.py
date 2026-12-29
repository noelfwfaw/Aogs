"""Tests for Aogs Windows backend batch launcher and desktop UI executable builder."""

from __future__ import annotations

import subprocess
import sysconfig
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml
from PIL import Image

from dev_tools.build_desktop import (
    LAUNCHER_ICON,
    find_csc_exe,
    quote_windows_arg,
    read_pe_subsystem,
    sha256_file,
)

ROOT = Path(__file__).resolve().parents[1]


class LauncherTest(unittest.TestCase):
    def test_start_backend_bat_exists_and_invokes_gui(self):
        bat = ROOT / 'start_backend.bat'
        self.assertTrue(bat.is_file())
        content = bat.read_text(encoding='utf-8')
        self.assertIn(r'.venv\Scripts\python.exe', content)
        self.assertIn(r'toolkit\python.exe', content)
        self.assertIn('gui.py %*', content)
        self.assertIn('AOGS_NO_PAUSE', content)

    def test_deploy_template_uses_portable_defaults(self):
        template = ROOT / 'config' / 'deploy.template.yaml'
        data = yaml.safe_load(template.read_text(encoding='utf-8'))
        self.assertEqual(data['Repo']['Repository'], 'https://github.com/noelfwfaw/Aogs.git')
        self.assertEqual(data['Repo']['Branch'], 'main')
        self.assertEqual(data['Repo']['GitExecutable'], './toolkit/Git/cmd/git.exe')
        self.assertEqual(data['Python']['PythonExecutable'], './toolkit/python.exe')
        self.assertEqual(
            data['Adb']['AdbExecutable'],
            './toolkit/Lib/site-packages/adbutils/binaries/adb.exe',
        )
        self.assertEqual(data['Backend']['Port'], 22277)

    def test_start_backend_bat_portable_priority_and_dev_fallback(self):
        bat_src = (ROOT / 'start_backend.bat').read_text(encoding='utf-8')
        # Rewrite the final execution line so we can probe which PY path was selected without starting gui.py
        probe_bat = bat_src.replace('"%PY%" gui.py %*', 'echo SELECTED_PY=%PY%\nexit /b 0')
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bat = root / 'start_backend.bat'
            bat.write_text(probe_bat, encoding='utf-8')
            env = dict(**__import__('os').environ, AOGS_NO_PAUSE='1')

            # Neither exists -> non-zero error exit
            res_missing = subprocess.run(['cmd', '/c', str(bat)], cwd=tmp, env=env, capture_output=True, text=True)
            self.assertNotEqual(res_missing.returncode, 0)

            # Dev fallback (.venv only)
            venv_py = root / '.venv' / 'Scripts' / 'python.exe'
            venv_py.parent.mkdir(parents=True)
            venv_py.write_bytes(b'stub')
            res_dev = subprocess.run(['cmd', '/c', str(bat)], cwd=tmp, env=env, capture_output=True, text=True)
            self.assertEqual(res_dev.returncode, 0, res_dev.stdout + res_dev.stderr)
            self.assertIn(f'SELECTED_PY={venv_py}', res_dev.stdout)

            # Portable priority (both toolkit and .venv exist)
            toolkit_py = root / 'toolkit' / 'python.exe'
            toolkit_py.parent.mkdir(parents=True)
            toolkit_py.write_bytes(b'stub')
            res_portable = subprocess.run(['cmd', '/c', str(bat)], cwd=tmp, env=env, capture_output=True, text=True)
            self.assertEqual(res_portable.returncode, 0, res_portable.stdout + res_portable.stderr)
            self.assertIn(f'SELECTED_PY={toolkit_py}', res_portable.stdout)

    def test_adb_binary_resolution_for_portable_and_dev(self):
        from module.device.connection_attr import ConnectionAttr

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Case 1: portable toolkit layout via sys.executable/../Lib/...
            portable_adb = root / 'toolkit' / 'Lib' / 'site-packages' / 'adbutils' / 'binaries' / 'adb.exe'
            portable_adb.parent.mkdir(parents=True)
            portable_adb.write_bytes(b'adb')
            fake_portable_py = root / 'toolkit' / 'python.exe'
            fake_portable_py.write_bytes(b'py')

            obj = ConnectionAttr.__new__(ConnectionAttr)
            obj.adb_binary_list = []
            with mock.patch('sys.executable', str(fake_portable_py)), \
                    mock.patch('sys.prefix', str(root / 'toolkit')), \
                    mock.patch('sysconfig.get_paths', return_value={'purelib': str(root / 'toolkit' / 'Lib' / 'site-packages')}):
                resolved = obj.adb_binary
            self.assertEqual(Path(resolved), portable_adb)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            # Case 2: dev venv layout where sys.executable is under Scripts/
            venv_adb = root / '.venv' / 'Lib' / 'site-packages' / 'adbutils' / 'binaries' / 'adb.exe'
            venv_adb.parent.mkdir(parents=True)
            venv_adb.write_bytes(b'adb')
            fake_venv_py = root / '.venv' / 'Scripts' / 'python.exe'
            fake_venv_py.parent.mkdir(parents=True)
            fake_venv_py.write_bytes(b'py')

            obj = ConnectionAttr.__new__(ConnectionAttr)
            obj.adb_binary_list = []
            with mock.patch('sys.executable', str(fake_venv_py)), \
                    mock.patch('sys.prefix', str(root / '.venv')), \
                    mock.patch('sysconfig.get_paths', return_value={'purelib': str(root / '.venv' / 'Lib' / 'site-packages')}):
                resolved = obj.adb_binary
            self.assertEqual(Path(resolved), venv_adb)

    def test_build_desktop_helpers_and_launcher_source(self):
        cs = ROOT / 'dev_tools' / 'launcher' / 'AogsLauncher.cs'
        self.assertTrue(cs.is_file())
        source = cs.read_text(encoding='utf-8')
        self.assertIn('"desktop"', source)
        self.assertIn('"Alasio.exe"', source)

        self.assertEqual(quote_windows_arg('plain'), 'plain')
        self.assertEqual(quote_windows_arg('two words'), '"two words"')
        self.assertEqual(quote_windows_arg(r'a"b\c'), r'"a\"b\c"')
        self.assertEqual(quote_windows_arg(r'C:\dir with space\\'), r'"C:\dir with space\\\\"')

        csc = find_csc_exe()
        if csc is not None:
            self.assertTrue(csc.is_file())

    def test_custom_launcher_icon_assets(self):
        ico_path = ROOT / 'dev_tools' / 'launcher' / 'aogs.ico'
        png_path = ROOT / 'dev_tools' / 'launcher' / 'aogs.png'
        circle_png = ROOT / 'dev_tools' / 'launcher' / 'aogs-circle.png'
        circle_svg = ROOT / 'dev_tools' / 'launcher' / 'aogs-circle.svg'
        self.assertEqual(LAUNCHER_ICON, ico_path)
        self.assertTrue(ico_path.is_file())
        self.assertTrue(png_path.is_file())
        self.assertTrue(circle_png.is_file())
        self.assertTrue(circle_svg.is_file())
        with Image.open(ico_path) as ico:
            self.assertEqual(ico.format, 'ICO')
            sizes = ico.info.get('sizes') or set()
            self.assertIn((16, 16), sizes)
            self.assertIn((256, 256), sizes)
        with Image.open(circle_png) as img:
            self.assertEqual(img.size, (256, 256))
            self.assertEqual(img.mode, 'RGBA')
        svg_text = circle_svg.read_text(encoding='utf-8')
        self.assertIn('<svg', svg_text)
        self.assertIn('data:image/png;base64,', svg_text)

    def test_built_desktop_artifacts_if_present(self):
        launcher_exe = ROOT / 'Aogs.exe'
        desktop_exe = ROOT / 'desktop' / 'Alasio.exe'
        if not launcher_exe.is_file() or not desktop_exe.is_file():
            self.skipTest('Desktop UI artifacts are not built in this checkout')

        self.assertEqual(read_pe_subsystem(launcher_exe), 2)
        desktop_asar = ROOT / 'desktop' / 'resources' / 'app.asar'
        self.assertTrue(desktop_asar.is_file())

        site_packages = Path(sysconfig.get_paths()['purelib'])
        manifest = site_packages / 'alasio' / 'deploy_data' / 'frontend-manifest.pack'
        bundled_asar = site_packages / 'alasio' / 'deploy_data' / 'webapp' / 'app.asar'
        self.assertTrue(manifest.is_file(), f'Missing {manifest}')
        self.assertTrue(bundled_asar.is_file(), f'Missing {bundled_asar}')
        self.assertEqual(sha256_file(desktop_asar), sha256_file(bundled_asar))

        brand_icon = site_packages / 'alasio' / 'deploy_data' / 'frontend' / 'static' / 'icon' / 'aogs-brand.svg'
        legacy_mod_icon = site_packages / 'alasio' / 'deploy_data' / 'frontend' / 'static' / 'icon' / 'aogs.svg'
        circle_svg = ROOT / 'dev_tools' / 'launcher' / 'aogs-circle.svg'
        self.assertTrue(brand_icon.is_file(), f'Missing {brand_icon}')
        self.assertEqual(sha256_file(brand_icon), sha256_file(circle_svg))
        self.assertFalse(legacy_mod_icon.exists(), f'Unexpected per-instance icon: {legacy_mod_icon}')

    def test_run_task_rejects_standalone_tool_tasks(self):
        from dev_tools import run_task
        from module.scheduler.scheduler import AogsScheduler

        for tool_name in ('Starsavior2', 'CrosscoreStory'):
            with self.subTest(tool=tool_name):
                fake_sched = mock.Mock()
                fake_sched.is_tool_task.return_value = True
                with mock.patch.object(run_task, 'Scheduler', return_value=fake_sched), \
                        mock.patch.object(run_task.logger, 'critical') as mock_crit:
                    with self.assertRaises(SystemExit) as cm:
                        run_task.main([tool_name, '--config', 'aogs'])
                self.assertEqual(cm.exception.code, 2)
                fake_sched.is_tool_task.assert_called_once_with(tool_name)
                fake_sched._run_task.assert_not_called()
                self.assertIn('dev_tools.run_tool', mock_crit.call_args.args[0])

        sched = AogsScheduler('template')
        self.assertFalse(sched._run_task('Starsavior2'))
        self.assertFalse(sched._run_task('CrosscoreStory'))


if __name__ == '__main__':
    unittest.main()
