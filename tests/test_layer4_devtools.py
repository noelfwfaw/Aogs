"""Layer 4 verification tests for dev_tools, lint checks, JS selector tests, and full Mod registry."""

import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from alasio.config.entry.mod import Mod

from module.config._index.mod_entry import MOD_ENTRY
from module.main import Scheduler

REPO_ROOT = Path(__file__).resolve().parents[1]

ALL_GAME_NAVS = (
    'alas',
    'hazeworld',
    'lostsword',
    'browndust',
    'chaoszero',
    'crosscore',
    'starsavior',
    'trickcal',
    'resonance',
    'promilia',
)


class TestLayer4DevTools(unittest.TestCase):
    def test_alas_lint_high_severity_clean(self):
        proc = subprocess.run(
            [sys.executable, '-B', '-m', 'dev_tools.alas_lint', '--severity', 'high'],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
        )
        self.assertEqual(proc.returncode, 0, f'STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}')

    def test_check_button_templates_clean(self):
        proc = subprocess.run(
            [sys.executable, '-B', '-m', 'dev_tools.check_button_templates'],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
        )
        self.assertEqual(proc.returncode, 0, f'STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}')

    def test_devtools_modules_import_and_cli(self):
        from dev_tools import asset_check, asset_rename, button_extract, run_task, run_tool

        for mod in (asset_check, asset_rename, button_extract, run_task, run_tool):
            self.assertIsNotNone(mod)

        args = run_task.build_parser().parse_args(['LostswordShop', '--no-boot', '--config', 'aogs'])
        self.assertEqual(args.task, 'LostswordShop')
        self.assertTrue(args.no_boot)
        self.assertEqual(args.config, 'aogs')

    def test_all_nine_games_registered_on_scheduler_and_mod(self):
        mod = Mod(MOD_ENTRY)
        nav_keys = set(mod.nav_index_data().keys())
        self.assertEqual(nav_keys, set(ALL_GAME_NAVS))
        self.assertEqual(len(mod.config_index_data()), len(ALL_GAME_NAVS))

        tasks = [t.strip() for t in MOD_ENTRY.scheduler_priority.split('>') if t.strip()]
        self.assertGreater(len(tasks), 80)
        for task_name in tasks:
            with self.subTest(task=task_name):
                self.assertTrue(callable(getattr(Scheduler, task_name, None)))

    def test_rogue_event_selector_js(self):
        node = shutil.which('node')
        if not node:
            self.skipTest('node is not installed')
        proc = subprocess.run(
            [node, 'dev_tools/test_rogue_event_selector.js'],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
        )
        self.assertEqual(proc.returncode, 0, f'STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}')


if __name__ == '__main__':
    unittest.main()
