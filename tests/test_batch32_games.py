from pathlib import Path

from alasio.config.entry.loader import ModLoader
from alasio.db.conn import SQLITE_POOL
from alasio.ext import env

from module.config._index.mod_entry import MOD_ENTRY
from module.config.config import Config
from module.main import Scheduler
from module.scheduler.scheduler import AogsScheduler

REPO_ROOT = Path(__file__).resolve().parent.parent

BROWNDUST_TASKS = (
    'BrowndustManager', 'BrowndustMail',
    'BrowndustEvent', 'BrowndustPass', 'BrowndustRedeem',
)
CROSSCORE_SCHEDULED = (
    'CrosscoreMain', 'CrosscoreRedeem', 'CrosscoreMail', 'CrosscoreTask',
    'CrosscorePass', 'CrosscoreEvent', 'CrosscoreExplore', 'CrosscoreChip',
    'CrosscoreExercise', 'CrosscoreWeekly', 'CrosscoreBase',
)
TRICKCAL_0518 = (
    'TrickcalFriend', 'TrickcalMail', 'TrickcalOrder', 'TrickcalEvent',
    'TrickcalDungeon', 'TrickcalTask', 'TrickcalPass',
)
TRICKCAL_05 = (
    'TrickcalLogin', 'TrickcalDoll', 'TrickcalClass',
    'TrickcalPvp', 'TrickcalShop', 'TrickcalNormalShop',
)


class TestBatch32Integration:
    def test_mod_loader_has_all_three_navs(self):
        env.set_project_root(str(REPO_ROOT))
        mod = ModLoader(root=MOD_ENTRY.root).self_mod
        assert mod is not None
        cfg_idx = mod.config_index_data()
        nav_idx = mod.nav_index_data()
        for nav in ('browndust', 'crosscore', 'trickcal'):
            assert nav in cfg_idx
            assert nav in nav_idx

    def test_config_compat_defaults(self):
        cfg = Config('template')
        assert cfg.BrowndustEvent_BattleMode == 'Normal'
        assert cfg.BrowndustEvent_Times == 3
        assert cfg.BrowndustManager.HuntField == 5
        assert cfg.BrowndustManager.CaveDifficulty == 'Hard'
        assert cfg.CrosscoreBase_Team1Hours == 15.5
        assert cfg.CrosscoreEvent.Mode == '困难模式'
        assert cfg.CrosscoreChip.Rarity == '3星'
        assert cfg.TrickcalPvp_Opponent == 1
        assert cfg.TrickcalDungeon_CloneFactoryStage == 5

    def test_all_33_task_methods_and_tool_isolation(self):
        sched = Scheduler('template')
        cfg = Config('template')
        all_tasks = set(cfg.get_all_tasks())
        for name in BROWNDUST_TASKS + CROSSCORE_SCHEDULED + TRICKCAL_0518 + TRICKCAL_05:
            assert name in all_tasks, f'Missing scheduled task {name}'
            assert callable(getattr(sched, name))
        for archived in ('BrowndustSummon', 'BrowndustHunt', 'BrowndustTask'):
            assert archived not in all_tasks
            assert callable(getattr(sched, archived))
            assert sched.is_archived_task(archived)
        assert 'CrosscoreStory' not in all_tasks
        assert callable(sched.CrosscoreStory)
        assert sched.is_tool_task('CrosscoreStory')

    def test_server_update_schedules(self):
        config_name = '_tmp_test_batch32'
        db_path = REPO_ROOT / 'config' / f'{config_name}.db'
        for p in (db_path, db_path.with_suffix('.db-wal'), db_path.with_suffix('.db-shm')):
            p.unlink(missing_ok=True)
        try:
            env.set_project_root(str(REPO_ROOT))
            cfg = Config(config_name)
            for t in BROWNDUST_TASKS:
                assert cfg.cross_get(t, 'Scheduler', 'ServerUpdate') == '08:00'
            for t in CROSSCORE_SCHEDULED:
                assert cfg.cross_get(t, 'Scheduler', 'ServerUpdate') == '05:00'
            for t in TRICKCAL_0518:
                assert cfg.cross_get(t, 'Scheduler', 'ServerUpdate') == '05:00, 18:00'
            for t in TRICKCAL_05:
                assert cfg.cross_get(t, 'Scheduler', 'ServerUpdate') == '05:00'
            aogs_sched = AogsScheduler(config_name)
            assert aogs_sched.task_game('BrowndustEvent') == 'browndust'
            assert aogs_sched.task_game('CrosscoreStory') == 'crosscore'
            assert aogs_sched.task_game('TrickcalPass') == 'trickcal'
        finally:
            SQLITE_POOL.release_all()
            for p in (db_path, db_path.with_suffix('.db-wal'), db_path.with_suffix('.db-shm')):
                p.unlink(missing_ok=True)
