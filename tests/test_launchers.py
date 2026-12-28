"""Tests for Aogs Windows backend batch launcher and desktop UI executable builder."""

from __future__ import annotations

import importlib.util
import sysconfig
import unittest
from pathlib import Path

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

    def test_deploy_template_points_to_venv_python(self):
        template = ROOT / 'config' / 'deploy.template.yaml'
        data = yaml.safe_load(template.read_text(encoding='utf-8'))
        self.assertEqual(data['Python']['PythonExecutable'], './.venv/Scripts/python.exe')
        self.assertEqual(
            data['Adb']['AdbExecutable'],
            './.venv/Lib/site-packages/adbutils/binaries/adb.exe',
        )
        self.assertEqual(data['Backend']['Port'], 22277)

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


if __name__ == '__main__':
    unittest.main()
