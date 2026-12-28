"""Integration smoke tests for Batch 3.4: chaoszero (incl. rogue) and resonance."""

import json
import unittest
from pathlib import Path
from unittest.mock import patch

from alasio.config.entry.mod import Mod
from alasio.db.conn import SQLITE_POOL

from module.config import env, server
from module.config._index.mod_entry import MOD_ENTRY
from module.config.config import Config
from module.main import Scheduler

REPO_ROOT = Path(__file__).resolve().parents[1]

CHAOSZERO_TASKS = (
    'ChaoszeroArk',
    'ChaoszeroSimulation',
    'ChaoszeroWeekly',
    'ChaoszeroTwilight',
    'ChaoszeroDaily',
    'ChaoszeroPass',
    'ChaoszeroRedeem',
    'ChaoszeroMain',
    'ChaoszeroRogue',
)

RESONANCE_TASKS = (
    'ResonanceMail',
    'ResonanceDailyLike',
    'ResonanceDispatch',
    'ResonanceMaterialPlanner',
    'ResonanceOperations',
    'ResonancePreparation',
    'ResonanceIsland',
    'ResonancePrison',
    'ResonanceBookMaze',
    'ResonanceWinterTower',
    'ResonanceDeepDive',
    'ResonanceDaily',
    'ResonancePass',
    'ResonanceShop',
    'ResonanceExchange',
    'ResonanceLocalShop',
    'ResonanceTrade',
)

RESONANCE_GROUPS = (
    'ResonanceMaterialPlanner',
    'ResonanceOperations',
    'ResonancePreparation',
    'ResonanceIsland',
    'ResonancePrison',
    'ResonanceBookMaze',
    'ResonanceWinterTower',
    'ResonanceDeepDive',
    'ResonanceDispatch',
    'ResonanceShop',
    'ResonanceExchange',
    'ResonanceLocalShop',
    'ResonanceTrade',
)


class TestBatch34ChaoszeroResonance(unittest.TestCase):
    def test_mod_index_and_scheduler_entries(self):
        mod = Mod(MOD_ENTRY)
        nav_data = mod.nav_index_data()
        cfg_data = mod.config_index_data()
        self.assertIn('chaoszero', nav_data)
        self.assertIn('resonance', nav_data)
        self.assertIn('chaoszero', cfg_data)
        self.assertIn('resonance', cfg_data)

        priority = [item.strip() for item in MOD_ENTRY.scheduler_priority.split('>')]
        for task_name in CHAOSZERO_TASKS + RESONANCE_TASKS:
            with self.subTest(task=task_name):
                self.assertIn(task_name, priority)
                self.assertTrue(callable(getattr(Scheduler, task_name, None)))

        cz_idx = [priority.index(name) for name in CHAOSZERO_TASKS]
        self.assertEqual(cz_idx, sorted(cz_idx))
        rs_idx = [priority.index(name) for name in RESONANCE_TASKS]
        self.assertEqual(rs_idx, sorted(rs_idx))

    def test_template_config_groups_and_compat_views(self):
        cfg = Config('template')
        self.assertEqual(cfg.SCHEDULER_PRIORITY, MOD_ENTRY.scheduler_priority)
        self.assertEqual(cfg.ChaoszeroArk.PolicySide, 'auto')
        self.assertEqual(cfg.ChaoszeroSimulation.TrainingTarget, '單元幣')
        self.assertEqual(cfg.ChaoszeroWeekly.Difficulty, 10)
        self.assertEqual(cfg.ChaoszeroRogue.RogueWorld, '霧之城市')
        self.assertEqual(cfg.ChaoszeroRogue.RogueCookingPriority, '1 > 2 > 3')
        self.assertEqual(cfg.ChaoszeroRogue.RogueCopyCard, '劍之雨')

        rogue_view = cfg.data.get('ChaoszeroRogue', {}).get('ChaoszeroRogue', {})
        self.assertEqual(rogue_view.get('RogueWorld'), '霧之城市')
        self.assertEqual(rogue_view.get('RogueSparkFilter'), '')
        self.assertEqual(rogue_view.get('RogueDeleteFilter'), '')

        self.assertEqual(cfg.cross_get('ResonancePrison.TransportSell', 'fallback'), 'none')
        self.assertEqual(cfg.cross_get('ResonanceIsland.ResonanceIsland.FriendClean', False), True)
        self.assertEqual(cfg.cross_get('ResonanceTrade.ResonanceTrade.RecycleAtWilderness', True), False)

        for group in RESONANCE_GROUPS:
            with self.subTest(group=group):
                self.assertIsNotNone(getattr(cfg, group))

        self.assertEqual(cfg.ResonanceTrade.ManualCityA, '阿妮塔发射中心')
        self.assertEqual(cfg.ResonanceTrade.ManualCityB, '阿妮塔战备工厂')
        self.assertEqual(cfg.ResonanceIsland.VolleyballMatchesPerDay, 'auto')
        self.assertEqual(cfg.ResonanceDeepDive.TargetPoints, 2400)

    def test_storage_json_roundtrip_on_sqlite(self):
        config_name = '_tmp_batch34_storage'
        db_path = REPO_ROOT / 'config' / f'{config_name}.db'
        for p in (db_path, db_path.with_suffix('.db-wal'), db_path.with_suffix('.db-shm')):
            p.unlink(missing_ok=True)
        try:
            cfg = Config(config_name)
            payload = {'day': '2026-12-28', 'approved': 2}
            cfg.cross_set('ChaoszeroArk.Storage.Storage', payload)
            cfg.save()

            reloaded = Config(config_name)
            self.assertEqual(reloaded.cross_get('ChaoszeroArk.Storage.Storage', {}), payload)
        finally:
            SQLITE_POOL.release_all()
            for p in (db_path, db_path.with_suffix('.db-wal'), db_path.with_suffix('.db-shm')):
                p.unlink(missing_ok=True)

    def test_dedicated_onnx_ocr_models_available(self):
        saved = server.server
        try:
            server.set_server('chaoszero')
            from module.chaoszero.ocr import get_cht_ocr
            self.assertTrue(get_cht_ocr().available())

            server.set_server('resonance')
            from module.resonance.ocr import get_resonance_ocr
            self.assertTrue(get_resonance_ocr().available())
        finally:
            server.set_server(saved)

    def test_nav_index_has_bilingual_labels(self):
        nav_data = json.loads((REPO_ROOT / 'module/config/_index/nav.index.json').read_text(encoding='utf-8'))
        for nav, tasks in (('chaoszero', CHAOSZERO_TASKS), ('resonance', RESONANCE_TASKS)):
            for task_name in tasks:
                with self.subTest(nav=nav, task=task_name):
                    key = f'card-{task_name}-{task_name}'
                    self.assertIn(key, nav_data[nav])
                    i18n = nav_data[nav][key]['i18n']
                    self.assertTrue(i18n.get('zh-CN'))
                    self.assertTrue(i18n.get('en-US'))


if __name__ == '__main__':
    unittest.main()
