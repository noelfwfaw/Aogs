from pathlib import Path

from alasio.base import exception as alasio_exception
from alasio.config.entry.loader import ModLoader
from alasio.ext import env
from alasio.logger import logger as alasio_logger

from module import exception as aogs_exception
from module import logger as aogs_logger
from module.config._index.mod_entry import MOD_ENTRY
from module.config.config import Config
from module.main import Scheduler

REPO_ROOT = Path(__file__).resolve().parent.parent
EXPECTED_GAMES = (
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
REQUIRED_SCHEDULER_TASKS = (
    'RestartDevice',
    'RestartGame',
    'StopDevice',
    'StopGame',
    'GotoMain',
)


def test_mod_entry():
    assert MOD_ENTRY.validate()
    assert MOD_ENTRY.name == 'aogs'
    assert Path(MOD_ENTRY.root).resolve() == REPO_ROOT
    assert tuple(MOD_ENTRY.asset_lang.keys()) == EXPECTED_GAMES


def test_mod_loader_discovers_aogs():
    env.set_project_root(str(REPO_ROOT))
    loader = ModLoader(root=MOD_ENTRY.root)
    assert loader.self_mod is not None
    assert loader.self_mod.name == 'aogs'
    assert 'aogs' in loader.dict_mod


def test_config_template_defaults():
    cfg = Config('template')
    assert cfg.Game.PackageName == 'auto'
    assert cfg.Game.ServerName == 'disabled'
    assert cfg.Emulator.Serial == 'auto'
    assert cfg.DropRecord.SaveFolder == './screenshots'
    assert cfg.Coupon.ClearRecord is False


def test_logger_and_exception_shims():
    assert aogs_logger.logger._target is alasio_logger
    aogs_logger.logger.info('compat %s %d', 'ok', 1)
    assert aogs_logger.set_file_logger('test') is None
    assert aogs_logger.set_func_logger(None) is None
    assert aogs_exception.GameStuckError is alasio_exception.GameStuckError
    assert aogs_exception.ScriptError is alasio_exception.ScriptError
    assert issubclass(aogs_exception.HardNotSatisfied, alasio_exception.RequestHumanTakeover)
    assert issubclass(aogs_exception.TaskFailed, Exception)


def test_scheduler_and_required_tasks():
    scheduler = Scheduler('template')
    cfg = scheduler.create_config()
    assert isinstance(cfg, Config)
    for task_name in REQUIRED_SCHEDULER_TASKS:
        assert callable(getattr(scheduler, task_name))
