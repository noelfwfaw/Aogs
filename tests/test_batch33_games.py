from pathlib import Path

from alasio.config.entry.loader import ModLoader
from alasio.db.conn import SQLITE_POOL
from alasio.ext import env

from module.config._index.mod_entry import MOD_ENTRY
from module.config.config import Config
from module.main import Scheduler
from module.scheduler.scheduler import AogsScheduler

REPO_ROOT = Path(__file__).resolve().parent.parent

HAZEWORLD_ACTIVE = (
    'HazeworldMail', 'HazeworldRoom', 'HazeworldSupport', 'HazeworldExercise',
    'HazeworldFriend', 'HazeworldArmor', 'HazeworldCore',
    'HazeworldPass', 'HazeworldTask', 'HazeworldShop', 'HazeworldLogistics',
    'HazeworldHonor',
)
LOSTSWORD_TASKS = (
    'LostswordTreasure', 'LostswordSummon', 'LostswordShop', 'LostswordMail',
    'LostswordGuild', 'LostswordFriend', 'LostswordBoss', 'LostswordDungeon',
    'LostswordCopy', 'LostswordEvent', 'LostswordStar', 'LostswordWorldBoss',
    'LostswordAvalon', 'LostswordArena', 'LostswordMaze', 'LostswordMain',
    'LostswordRound', 'LostswordAffection', 'LostswordTask', 'LostswordRoulette',
    'LostswordSlime', 'LostswordPass', 'LostswordRedeem',
)


class TestBatch33Integration:
    def test_mod_loader_has_hazeworld_and_lostsword_navs(self):
        env.set_project_root(str(REPO_ROOT))
        mod = ModLoader(root=MOD_ENTRY.root).self_mod
        assert mod is not None
        cfg_idx = mod.config_index_data()
        nav_idx = mod.nav_index_data()
        for nav in ('hazeworld', 'lostsword'):
            assert nav in cfg_idx
            assert nav in nav_idx

    def test_config_compat_defaults(self):
        cfg = Config('template')
        assert cfg.HazeworldRoom_Team1Task == 'Training'
        assert cfg.HazeworldCore_Monday == 'Life'
        assert cfg.HazeworldArmor_SobekCount == 3
        assert cfg.HazeworldShop_Filter == '自定义'
        assert cfg.LostswordAvalon_City == '埃塞尔城'
        assert cfg.LostswordTreasure_Claim is True
        assert cfg.LostswordAffection_Name1 == ''
        assert cfg.LostswordShop_ExchangeEnable is True

    def test_all_37_tasks_and_archived_isolation(self):
        sched = Scheduler('template')
        cfg = Config('template')
        all_tasks = set(cfg.get_all_tasks())
        for name in HAZEWORLD_ACTIVE + LOSTSWORD_TASKS:
            assert name in all_tasks, f'Missing scheduled task {name}'
            assert callable(getattr(sched, name))
        for archived in ('Hazeworldevent', 'HazeworldSnowstorm'):
            assert archived not in all_tasks
            assert callable(getattr(sched, archived))
            assert sched.is_archived_task(archived)

    def test_server_update_schedules(self):
        config_name = '_tmp_test_batch33'
        db_path = REPO_ROOT / 'config' / f'{config_name}.db'
        for p in (db_path, db_path.with_suffix('.db-wal'), db_path.with_suffix('.db-shm')):
            p.unlink(missing_ok=True)
        try:
            env.set_project_root(str(REPO_ROOT))
            cfg = Config(config_name)
            for t in HAZEWORLD_ACTIVE:
                assert cfg.cross_get(t, 'Scheduler', 'ServerUpdate') == '05:00'
            for t in LOSTSWORD_TASKS:
                assert cfg.cross_get(t, 'Scheduler', 'ServerUpdate') == '23:00'
            aogs_sched = AogsScheduler(config_name)
            assert aogs_sched.task_game('HazeworldArmor') == 'hazeworld'
            assert aogs_sched.task_game('LostswordRound') == 'lostsword'
        finally:
            SQLITE_POOL.release_all()
            for p in (db_path, db_path.with_suffix('.db-wal'), db_path.with_suffix('.db-shm')):
                p.unlink(missing_ok=True)
