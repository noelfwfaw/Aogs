"""Validation tests for Aogs AGENTS.md and migrated .agents/skills/aogs-multigame-dev."""

from __future__ import annotations

import re
import unittest
from pathlib import Path

import yaml

from module.config.server import VALID_SERVER

ROOT = Path(__file__).resolve().parents[1]
SKILL_DIR = ROOT / '.agents' / 'skills' / 'aogs-multigame-dev'
SKILL_MD = SKILL_DIR / 'SKILL.md'
AGENTS_MD = ROOT / 'AGENTS.md'

ALLOWED_FRONTMATTER_KEYS = {'name', 'description', 'license', 'allowed-tools', 'metadata'}


def _parse_frontmatter(text: str) -> dict:
    match = re.match(r'^---\n(.*?)\n---', text, re.DOTALL)
    assert match is not None, 'SKILL.md missing valid YAML frontmatter block'
    data = yaml.safe_load(match.group(1))
    assert isinstance(data, dict), 'SKILL.md frontmatter must be a mapping'
    return data


class SkillsAndDocsTest(unittest.TestCase):
    def test_agents_md_adapted_for_aogs(self):
        if not AGENTS_MD.is_file():
            self.skipTest('Local-only AGENTS.md is gitignored')
        self.assertTrue(AGENTS_MD.is_file())
        text = AGENTS_MD.read_text(encoding='utf-8')
        for expected in (
            '.agents/skills/aogs-multigame-dev',
            'module.config.gen',
            '@alasio_task',
            '22277',
            'Connection._adb_client_connect()',
            'rapidocr_onnxruntime',
        ):
            self.assertIn(expected, text)
        self.assertNotIn(r'C:\Users\14494', text)
        self.assertNotIn('config_updater', text)

    def test_gitignore_excludes_local_agent_artifacts(self):
        gitignore = (ROOT / '.gitignore').read_text(encoding='utf-8')
        for entry in (
            '/.agents/',
            '/AGENTS.md',
            '.workbuddy/',
            '.codebuddy/skills/',
            '.trae/',
            '.opencode/',
            'assets/*/*/manifest.json',
            'dev_tools/probe_*.py',
        ):
            self.assertIn(entry, gitignore)

    def test_skill_frontmatter_and_structure(self):
        if not SKILL_MD.is_file():
            self.skipTest('Local-only .agents/ skill directory is gitignored')
        text = SKILL_MD.read_text(encoding='utf-8')
        fm = _parse_frontmatter(text)
        self.assertEqual(set(fm.keys()) - ALLOWED_FRONTMATTER_KEYS, set())
        self.assertEqual(fm.get('name'), 'aogs-multigame-dev')
        desc = fm.get('description', '')
        self.assertIsInstance(desc, str)
        self.assertGreater(len(desc.strip()), 0)
        self.assertLessEqual(len(desc), 1024)
        self.assertNotIn('<', desc)
        self.assertNotIn('>', desc)

    def test_skill_reference_links_exist(self):
        if not SKILL_MD.is_file():
            self.skipTest('Local-only .agents/ skill directory is gitignored')
        text = SKILL_MD.read_text(encoding='utf-8')
        refs = sorted(set(re.findall(r'references/[A-Za-z0-9_./-]+\.md', text)))
        self.assertGreaterEqual(len(refs), 15)
        for rel in refs:
            self.assertTrue((SKILL_DIR / rel).is_file(), f'Missing reference file: {rel}')

    def test_all_nine_games_covered(self):
        if not SKILL_MD.is_file():
            self.skipTest('Local-only .agents/ skill directory is gitignored')
        skill_text = SKILL_MD.read_text(encoding='utf-8')
        notes_text = (SKILL_DIR / 'references' / 'game-notes.md').read_text(encoding='utf-8')
        for ns in VALID_SERVER:
            self.assertIn(ns, skill_text, f'Namespace missing from SKILL.md: {ns}')
            self.assertIn(ns, notes_text, f'Namespace missing from game-notes.md: {ns}')

    def test_no_stale_personal_paths_in_customized_docs(self):
        checked = []
        if AGENTS_MD.is_file():
            checked.append(AGENTS_MD)
        if SKILL_MD.is_file():
            checked.extend([
                SKILL_MD,
                SKILL_DIR / 'references' / 'framework-map.md',
                SKILL_DIR / 'references' / 'multigame-design.md',
                SKILL_DIR / 'references' / 'asset-sop.md',
                SKILL_DIR / 'references' / 'asset-recognition.md',
            ])
        for path in checked:
            text = path.read_text(encoding='utf-8')
            self.assertNotIn(r'C:\Users\14494', text, f'Stale personal path in {path}')


if __name__ == '__main__':
    unittest.main()
