"""Regression tests for ALGS JSON config import migrations (LDPlayer14 & Chaos Zero Simulation)."""

from __future__ import annotations

import json
import tempfile
from pathlib import Path
from unittest.mock import patch

from alasio.config.table.base import AlasioConfigDB
from alasio.db.conn import SQLITE_POOL

from dev_tools.import_algs_config import import_algs_json
from module.config.alas.alas_model import AogsEmulatorInfo
from module.config.config import Config


def _import_into_temp_db(payload: dict, name: str = 'import_test'):
    tmp_dir = tempfile.TemporaryDirectory()
    db_path = Path(tmp_dir.name) / f'{name}.db'
    json_path = Path(tmp_dir.name) / f'{name}.json'
    json_path.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
    orig_cf = AlasioConfigDB.config_file
    AlasioConfigDB.config_file = staticmethod(lambda _n: str(db_path))
    try:
        imported, skipped = import_algs_json(json_path, name)
        cfg = Config(name)
        return tmp_dir, imported, skipped, cfg
    except Exception:
        SQLITE_POOL.release_all()
        tmp_dir.cleanup()
        raise
    finally:
        AlasioConfigDB.config_file = orig_cf


def _cleanup_temp(tmp_dir):
    SQLITE_POOL.release_all()
    tmp_dir.cleanup()


def test_ldplayer14_supported_in_model_options_and_import():
    alas_cfg = json.loads(
        (Path(__file__).resolve().parents[1] / 'module/config/alas/alas_config.json').read_text(encoding='utf-8')
    )
    emu_meta = alas_cfg['card-Alas-Emulator']['EmulatorInfo']['Emulator']
    assert 'LDPlayer14' in emu_meta['option']
    assert emu_meta['cls'] == 'AogsEmulatorInfo'
    assert 'LDPlayer14' in AogsEmulatorInfo.__annotations__['Emulator'].__args__

    payload = {
        'Alas': {
            'Emulator': {'Serial': '127.0.0.1:5555'},
            'EmulatorInfo': {'Emulator': 'LDPlayer14', 'Name': 'LD14', 'Path': 'C:/LDPlayer14/dnplayer.exe'},
        }
    }
    tmp_dir = tempfile.TemporaryDirectory()
    db_path = Path(tmp_dir.name) / 'ld14.db'
    json_path = Path(tmp_dir.name) / 'ld14.json'
    json_path.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
    with patch.object(AlasioConfigDB, 'config_file', staticmethod(lambda _n: str(db_path))):
        try:
            imported, _skipped = import_algs_json(json_path, 'ld14')
            assert imported == 4
            cfg = Config('ld14')
            assert cfg.cross_get('Device', 'EmulatorInfo', 'Emulator') == 'LDPlayer14'
            assert cfg.EmulatorInfo.Emulator == 'LDPlayer14'
        finally:
            _cleanup_temp(tmp_dir)


def test_legacy_chaoszero_simulation_target_migration():
    from module.chaoszero.simulation import ChaoszeroSimulation

    cases = [
        # (legacy sim dict, expected TrainingTarget, expected planned target label or None)
        (
            {
                'TrainingGrowth': False,
                'TrainingMember': False,
                'TrainingPartner': False,
                'TrainingPotential': True,
                'TrainingMemory': False,
                'TrainingChallenge': False,
                'TrainingStage': 4,
            },
            '潛力材料—虛無',
            '潛力材料—虛無',
        ),
        (
            {
                'TrainingGrowth': '不刷',
                'TrainingPotential': '潛力材料—本能',
                'TrainingChallenge': '不刷',
            },
            '潛力材料—本能',
            '潛力材料—本能',
        ),
        (
            {
                'TrainingGrowth': False,
                'TrainingMember': False,
                'TrainingPartner': False,
                'TrainingPotential': False,
                'TrainingMemory': False,
                'TrainingStage': 1,
            },
            '不刷',
            None,
        ),
        # Explicit TrainingTarget must always win over legacy tab keys
        (
            {
                'TrainingTarget': '單元幣',
                'TrainingPotential': '潛力材料—本能',
            },
            '單元幣',
            '單元幣',
        ),
    ]

    for idx, (sim_dict, expected_target, expected_plan) in enumerate(cases):
        tmp_dir = tempfile.TemporaryDirectory()
        name = f'cz_sim_{idx}'
        db_path = Path(tmp_dir.name) / f'{name}.db'
        json_path = Path(tmp_dir.name) / f'{name}.json'
        payload = {
            'ChaoszeroSimulation': {
                'Scheduler': {'Enable': True},
                'ChaoszeroSimulation': sim_dict,
            }
        }
        json_path.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
        with patch.object(AlasioConfigDB, 'config_file', staticmethod(lambda _n: str(db_path))):
            try:
                import_algs_json(json_path, name)
                cfg = Config(name)
                cfg.task = 'ChaoszeroSimulation'
                cfg.init_task()
                assert cfg.ChaoszeroSimulation.TrainingTarget == expected_target
                task = ChaoszeroSimulation.__new__(ChaoszeroSimulation)
                task.config = cfg
                planned = task.sim_planned_targets()
                if expected_plan is None:
                    assert planned == []
                else:
                    assert len(planned) == 1
                    assert planned[0][3] == expected_plan
            finally:
                _cleanup_temp(tmp_dir)


def test_legacy_training_challenge_migration_and_conflict_guard():
    # 1. String TrainingChallenge migrates to disabled ChaoszeroWeekly when Simulation is enabled
    tmp_dir = tempfile.TemporaryDirectory()
    db_path = Path(tmp_dir.name) / 'cz_w1.db'
    json_path = Path(tmp_dir.name) / 'cz_w1.json'
    payload = {
        'ChaoszeroSimulation': {
            'Scheduler': {'Enable': True},
            'ChaoszeroSimulation': {'TrainingTarget': '不刷', 'TrainingChallenge': '面對的恐懼'},
        },
        'ChaoszeroWeekly': {
            'Scheduler': {'Enable': False},
            'ChaoszeroWeekly': {'Dungeon': '嚎叫浪子', 'Difficulty': 8},
        },
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False), encoding='utf-8')
    with patch.object(AlasioConfigDB, 'config_file', staticmethod(lambda _n: str(db_path))):
        try:
            import_algs_json(json_path, 'cz_w1')
            cfg = Config('cz_w1')
            assert cfg.cross_get('ChaoszeroWeekly', 'Scheduler', 'Enable') is True
            assert cfg.cross_get('ChaoszeroWeekly', 'ChaoszeroWeekly', 'Dungeon') == '面對的恐懼'
            assert cfg.cross_get('ChaoszeroWeekly', 'ChaoszeroWeekly', 'Difficulty') == 8
        finally:
            _cleanup_temp(tmp_dir)

    # 2. Legacy bool TrainingChallenge=True, TrainingStage=2 migrates to 面對的恐懼
    tmp_dir2 = tempfile.TemporaryDirectory()
    db_path2 = Path(tmp_dir2.name) / 'cz_w2.db'
    json_path2 = Path(tmp_dir2.name) / 'cz_w2.json'
    payload2 = {
        'ChaoszeroSimulation': {
            'Scheduler': {'Enable': True},
            'ChaoszeroSimulation': {'TrainingChallenge': True, 'TrainingStage': 2},
        },
    }
    json_path2.write_text(json.dumps(payload2, ensure_ascii=False), encoding='utf-8')
    with patch.object(AlasioConfigDB, 'config_file', staticmethod(lambda _n: str(db_path2))):
        try:
            import_algs_json(json_path2, 'cz_w2')
            cfg2 = Config('cz_w2')
            assert cfg2.cross_get('ChaoszeroWeekly', 'Scheduler', 'Enable') is True
            assert cfg2.cross_get('ChaoszeroWeekly', 'ChaoszeroWeekly', 'Dungeon') == '面對的恐懼'
        finally:
            _cleanup_temp(tmp_dir2)

    # 3. Conflict guard: enabled ChaoszeroWeekly must NOT be overwritten
    tmp_dir3 = tempfile.TemporaryDirectory()
    db_path3 = Path(tmp_dir3.name) / 'cz_w3.db'
    json_path3 = Path(tmp_dir3.name) / 'cz_w3.json'
    payload3 = {
        'ChaoszeroSimulation': {
            'Scheduler': {'Enable': True},
            'ChaoszeroSimulation': {'TrainingTarget': '不刷', 'TrainingChallenge': '面對的恐懼'},
        },
        'ChaoszeroWeekly': {
            'Scheduler': {'Enable': True},
            'ChaoszeroWeekly': {'Dungeon': '嚎叫浪子'},
        },
    }
    json_path3.write_text(json.dumps(payload3, ensure_ascii=False), encoding='utf-8')
    with patch.object(AlasioConfigDB, 'config_file', staticmethod(lambda _n: str(db_path3))):
        try:
            import_algs_json(json_path3, 'cz_w3')
            cfg3 = Config('cz_w3')
            assert cfg3.cross_get('ChaoszeroWeekly', 'Scheduler', 'Enable') is True
            assert cfg3.cross_get('ChaoszeroWeekly', 'ChaoszeroWeekly', 'Dungeon') == '嚎叫浪子'
        finally:
            _cleanup_temp(tmp_dir3)

    # 4. Disabled ChaoszeroSimulation must NOT enable ChaoszeroWeekly
    tmp_dir4 = tempfile.TemporaryDirectory()
    db_path4 = Path(tmp_dir4.name) / 'cz_w4.db'
    json_path4 = Path(tmp_dir4.name) / 'cz_w4.json'
    payload4 = {
        'ChaoszeroSimulation': {
            'Scheduler': {'Enable': False},
            'ChaoszeroSimulation': {'TrainingTarget': '不刷', 'TrainingChallenge': '面對的恐懼'},
        },
    }
    json_path4.write_text(json.dumps(payload4, ensure_ascii=False), encoding='utf-8')
    with patch.object(AlasioConfigDB, 'config_file', staticmethod(lambda _n: str(db_path4))):
        try:
            import_algs_json(json_path4, 'cz_w4')
            cfg4 = Config('cz_w4')
            assert cfg4.cross_get('ChaoszeroWeekly', 'Scheduler', 'Enable') is False
        finally:
            _cleanup_temp(tmp_dir4)
