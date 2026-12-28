from pathlib import Path

from alasio.config.entry.loader import ModLoader
from alasio.db.conn import SQLITE_POOL
from alasio.ext import env

from module.config._index.mod_entry import MOD_ENTRY
from module.config.config import Config
from module.main import Scheduler
from module.scheduler.scheduler import AogsScheduler

REPO_ROOT = Path(__file__).resolve().parent.parent


class TestBatch31Integration:
    def test_mod_loader_includes_promilia_and_starsavior_navs(self):
        env.set_project_root(str(REPO_ROOT))
        loader = ModLoader(root=MOD_ENTRY.root)
        mod = loader.self_mod
        assert mod is not None
        cfg_index = mod.config_index_data()
        nav_index = mod.nav_index_data()
        assert 'promilia' in cfg_index
        assert 'starsavior' in cfg_index
        assert 'promilia' in nav_index
        assert 'starsavior' in nav_index

    def test_starsavior2_tool_task_config_and_entry(self):
        cfg = Config('template')
        assert cfg.Starsavior2.TargetMode == 'any'
        assert cfg.Starsavior2_Target == 'none'
        assert cfg.Starsavior2_Round == 0
        assert cfg.Starsavior2.TargetCount == 1
        assert cfg.Starsavior2.StopAt == 'none'

        # Tool tasks must NOT have a Scheduler group
        assert 'Starsavior2' not in cfg.get_all_tasks()

        sched = Scheduler('template')
        assert callable(sched.Starsavior2)
        assert sched.is_tool_task('Starsavior2')

    def test_promilia_activity_scheduled_with_0500_reset(self):
        config_name = '_tmp_test_batch31'
        db_path = REPO_ROOT / 'config' / f'{config_name}.db'
        for p in (db_path, db_path.with_suffix('.db-wal'), db_path.with_suffix('.db-shm')):
            p.unlink(missing_ok=True)
        try:
            env.set_project_root(str(REPO_ROOT))
            cfg = Config(config_name)
            assert 'PromiliaActivity' in cfg.get_all_tasks()
            assert cfg.cross_get('PromiliaActivity', 'Scheduler', 'ServerUpdate') == '05:00'

            cfg.cross_set('PromiliaActivity', 'Scheduler', 'Enable', True)
            pending, _, _ = cfg.get_next_task()
            assert 'PromiliaActivity' in [t.TaskName for t in pending]

            sched = AogsScheduler(config_name)
            assert sched.task_game('PromiliaActivity') == 'promilia'
        finally:
            SQLITE_POOL.release_all()
            for p in (db_path, db_path.with_suffix('.db-wal'), db_path.with_suffix('.db-shm')):
                p.unlink(missing_ok=True)
