import json
from datetime import datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import pytest
from PIL import Image, ImageDraw, ImageFont

from alasio.base.base import ModuleBase as AlasioModuleBase
from alasio.device.base import DeviceBase
from alasio.ext import env

from dev_tools.import_algs_config import ConfigImportError, import_algs_json
from module.base.base import ModuleBase
from module.base.button import Button
from module.base.resource import release_resources
from module.config.config import AlasConfig, Config, TaskEnd
from module.coupon.codes import CodeBook, REDEEMED
from module.device.device import Device
from module.device.platform.platform_windows import DataProcessInfo
from module.device.screenshot import Screenshot
from module.exception import TaskStop
from module.log_retention import prune_diagnostics
from module.notify.notify import load_onepush_conf
from module.ocr import Digit, DigitCounter, Duration, Ocr
from module.ui.page import Page
from tests.helpers import make_config

REPO_ROOT = Path(__file__).resolve().parent.parent


def _load_font(size=32, cjk=False):
    candidates = (
        ['C:/Windows/Fonts/msyh.ttc', 'C:/Windows/Fonts/simhei.ttf', 'C:/Windows/Fonts/simsun.ttc']
        if cjk
        else ['C:/Windows/Fonts/arial.ttf', 'C:/Windows/Fonts/consola.ttf', 'C:/Windows/Fonts/msyh.ttc']
    )
    for path in candidates:
        if Path(path).exists():
            return ImageFont.truetype(path, size=size)
    return ImageFont.load_default()


def _render_text(text, size=36, cjk=False, bg=(0, 0, 0), fg=(255, 255, 255), pad=14):
    font = _load_font(size=size, cjk=cjk)
    dummy = Image.new('RGB', (600, 120), bg)
    draw = ImageDraw.Draw(dummy)
    bbox = draw.textbbox((0, 0), text, font=font)
    w = max(80, bbox[2] - bbox[0] + pad * 2)
    h = max(48, bbox[3] - bbox[1] + pad * 2)
    img = Image.new('RGB', (w, h), bg)
    draw = ImageDraw.Draw(img)
    draw.text((pad - bbox[0], pad - bbox[1]), text, font=font, fill=fg)
    return np.array(img)


class TestConfigCompatBridge:
    def test_aliases_and_group_arg_read(self):
        assert AlasConfig is Config
        assert TaskEnd is TaskStop
        cfg = Config('template')
        assert cfg.Game_PackageName == 'auto'
        assert cfg.Emulator_PackageName == 'auto'
        assert cfg.Emulator_ServerName == 'disabled'
        assert cfg.Emulator_Serial == 'auto'
        assert cfg.EmulatorInfo_name == ''
        assert cfg.EmulatorInfo_path == ''
        assert cfg.DropRecord_SaveFolder == './screenshots'
        assert cfg.Coupon_ClearRecord is False
        assert cfg.SERVER == 'hazeworld'

    def test_override_legacy_alias(self):
        cfg = Config('template')
        cfg.override(Emulator_PackageName='com.megagame.crosscore', EmulatorInfo_name='MuMu-0')
        assert cfg.Game.PackageName == 'com.megagame.crosscore'
        assert cfg.Emulator_PackageName == 'com.megagame.crosscore'
        assert cfg.EmulatorInfo.Name == 'MuMu-0'
        assert cfg.EmulatorInfo_name == 'MuMu-0'
        cfg.override_clear()
        assert cfg.Game.PackageName == 'auto'

    def test_cross_get_and_set_signatures(self):
        cfg = Config('template')
        with patch.object(Config.__mro__[2], 'cross_get', return_value='ok') as mock_get:
            assert cfg.cross_get('Alas.Emulator.PackageName', default='x') == 'ok'
            mock_get.assert_called_with('Alas', 'Game', 'PackageName', default='x')
            assert cfg.cross_get(keys=['Alas', 'EmulatorInfo', 'name'], default='') == 'ok'
            mock_get.assert_called_with('Device', 'EmulatorInfo', 'Name', default='')
            assert cfg.cross_get('Device', 'Emulator', 'Serial', default='auto') == 'ok'
            mock_get.assert_called_with('Device', 'Emulator', 'Serial', default='auto')

        with patch.object(Config.__mro__[2], 'cross_set', return_value=None) as mock_set:
            cfg.cross_set('Alas.Emulator.Serial', '127.0.0.1:16384')
            mock_set.assert_called_with('Device', 'Emulator', 'Serial', '127.0.0.1:16384')
            cfg.cross_set('Device', 'Emulator', 'Serial', 'auto')
            mock_set.assert_called_with('Device', 'Emulator', 'Serial', 'auto')

    def test_task_delay_compat(self):
        cfg = Config('template')
        naive_target = datetime.now() + timedelta(hours=1)
        with patch.object(Config.__mro__[2], 'task_delay') as mock_delay:
            cfg.task_delay(success=False)
            mock_delay.assert_called_with(minute=120, server_update=None, target=None, task=None)

            cfg.task_delay(success=True)
            mock_delay.assert_called_with(minute=0, server_update=None, target=None, task=None)

            cfg.task_delay(success=False, target=naive_target)
            called_target = mock_delay.call_args.kwargs['target']
            assert called_target.tzinfo is not None
            assert mock_delay.call_args.kwargs['minute'] is None

            cfg.task_delay(target=naive_target)
            called_target = mock_delay.call_args.kwargs['target']
            assert called_target.tzinfo is not None

            cfg.task_delay(server_update=True, task='RestartGame')
            mock_delay.assert_called_with(minute=None, server_update=True, target=None, task='RestartGame')

    def test_import_algs_json_roundtrip(self, tmp_path):
        src = tmp_path / 'algs_sample.json'
        src.write_text(
            json.dumps({
                'Alas': {
                    'Emulator': {
                        'Serial': '127.0.0.1:16384',
                        'PackageName': 'com.megagame.crosscore',
                    },
                    'EmulatorInfo': {
                        'name': 'MuMuPlayer-12.0-0',
                        'path': 'E:/MuMu/MuMuNxMain.exe',
                    },
                    'UnknownGroup': {'Foo': 'bar'},
                }
            }),
            encoding='utf-8',
        )
        config_name = '_tmp_test_import'
        db_path = REPO_ROOT / 'config' / f'{config_name}.db'
        for p in (db_path, db_path.with_suffix('.db-wal'), db_path.with_suffix('.db-shm')):
            p.unlink(missing_ok=True)
        try:
            env.set_project_root(str(REPO_ROOT))
            imported, skipped = import_algs_json(src, config_name, mod_root=REPO_ROOT)
            assert imported == 4
            assert skipped == ['Alas.UnknownGroup.Foo']

            reloaded = Config(config_name)
            assert reloaded.Emulator.Serial == '127.0.0.1:16384'
            assert reloaded.Game.PackageName == 'com.megagame.crosscore'
            assert reloaded.EmulatorInfo.Name == 'MuMuPlayer-12.0-0'
            assert reloaded.EmulatorInfo.Path == 'E:/MuMu/MuMuNxMain.exe'
        finally:
            from alasio.db.conn import SQLITE_POOL
            SQLITE_POOL.release_all()
            for p in (db_path, db_path.with_suffix('.db-wal'), db_path.with_suffix('.db-shm')):
                p.unlink(missing_ok=True)

    def test_import_algs_json_minimal_naive_datetime_repro(self, tmp_path):
        src = tmp_path / 'minimal.json'
        src.write_text(
            json.dumps({
                'LostswordShop': {
                    'Scheduler': {
                        'Enable': True,
                        'NextRun': '2020-01-01 00:00:00',
                    }
                }
            }),
            encoding='utf-8',
        )
        mod_root = tmp_path / 'root'
        (mod_root / 'config').mkdir(parents=True)
        orig_root = env.PROJECT_ROOT
        try:
            imported, skipped = import_algs_json(src, 'probe', mod_root=mod_root)
            assert imported == 2
            assert skipped == []

            reloaded = Config('probe')
            assert reloaded.cross_get('LostswordShop.Scheduler.Enable') is True
            next_run = reloaded.cross_get('LostswordShop.Scheduler.NextRun')
            assert isinstance(next_run, datetime)
            assert next_run.tzinfo is not None
            assert next_run.astimezone().replace(tzinfo=None) == datetime(2020, 1, 1, 0, 0, 0)

            pending, _ = reloaded.get_task_schedule()
            assert 'LostswordShop' in [item.TaskName for item in pending]
        finally:
            from alasio.db.conn import SQLITE_POOL
            SQLITE_POOL.release_all()
            env.set_project_root(str(orig_root))

    def test_import_algs_json_multi_legacy_types(self, tmp_path):
        src = tmp_path / 'multi.json'
        src.write_text(
            json.dumps({
                'Alas': {
                    'EmulatorInfo': {'name': None, 'path': 'E:/MuMu/MuMuNxMain.exe'},
                    'Optimization': {'WhenTaskQueueEmpty': 'close_emulator'},
                },
                'LostswordAffection': {
                    'LostswordAffection': {'Name1': None},
                },
                'LostswordShop': {
                    'Scheduler': {'Enable': True, 'NextRun': '2020-01-02 03:04:05'},
                },
                'BrowndustEvent': {
                    'BrowndustEvent': {'ShopFilter': 'GachaTicket > GoddessTear ＞ EquipUR'},
                },
                'ChaoszeroRogue': {
                    'ChaoszeroRogue': {'RogueSparkFilter': None},
                },
                'ChaoszeroArk': {
                    'Storage': {'Storage': {'day': '2026-12-28', 'approved': 2}},
                },
                'CrosscoreBase': {
                    'Storage': {'Storage': {'team': 1, 'last': '2026-12-28T05:00:00'}},
                },
                'DeprecatedTask': {
                    'Scheduler': {'Enable': True},
                },
            }),
            encoding='utf-8',
        )
        config_name = '_tmp_test_import_multi'
        db_path = REPO_ROOT / 'config' / f'{config_name}.db'
        for p in (db_path, db_path.with_suffix('.db-wal'), db_path.with_suffix('.db-shm')):
            p.unlink(missing_ok=True)
        orig_root = env.PROJECT_ROOT
        try:
            imported, skipped = import_algs_json(src, config_name, mod_root=REPO_ROOT)
            assert imported == 11
            assert skipped == ['DeprecatedTask.Scheduler.Enable']

            reloaded = Config(config_name)
            assert reloaded.EmulatorInfo.Name == ''
            assert reloaded.Optimization.WhenTaskQueueEmpty == 'stop_game'
            assert reloaded.IdleOptimization.CloseEmulatorWhenEmpty is True
            assert reloaded.cross_get('LostswordAffection.LostswordAffection.Name1') == ''
            assert reloaded.cross_get('ChaoszeroRogue.ChaoszeroRogue.RogueSparkFilter') == ''
            assert reloaded.cross_get('BrowndustEvent.BrowndustEvent.ShopFilter') == (
                'GachaTicket', 'GoddessTear', 'EquipUR',
            )
            assert reloaded.cross_get('ChaoszeroArk.Storage.Storage') == {
                'day': '2026-12-28', 'approved': 2,
            }
            assert reloaded.cross_get('CrosscoreBase.Storage.Storage') == {
                'team': 1, 'last': '2026-12-28T05:00:00',
            }
            assert reloaded.cross_get('LostswordShop.Scheduler.Enable') is True
            pending, _ = reloaded.get_task_schedule()
            assert 'LostswordShop' in [item.TaskName for item in pending]
        finally:
            from alasio.db.conn import SQLITE_POOL
            SQLITE_POOL.release_all()
            env.set_project_root(str(orig_root))
            for p in (db_path, db_path.with_suffix('.db-wal'), db_path.with_suffix('.db-shm')):
                p.unlink(missing_ok=True)

    def test_import_algs_json_validation_error_preserves_db_and_cli_exits_nonzero(self, tmp_path):
        import subprocess
        import sys

        config_name = '_tmp_test_import_fail'
        db_path = REPO_ROOT / 'config' / f'{config_name}.db'
        for p in (db_path, db_path.with_suffix('.db-wal'), db_path.with_suffix('.db-shm')):
            p.unlink(missing_ok=True)
        orig_root = env.PROJECT_ROOT
        try:
            seed = tmp_path / 'seed.json'
            seed.write_text(
                json.dumps({'Alas': {'Emulator': {'Serial': '127.0.0.1:16384'}}}),
                encoding='utf-8',
            )
            imported, _ = import_algs_json(seed, config_name, mod_root=REPO_ROOT)
            assert imported == 1

            bad = tmp_path / 'bad.json'
            bad.write_text(
                json.dumps({
                    'Alas': {'Emulator': {'Serial': '127.0.0.1:16416'}},
                    'LostswordShop': {'Scheduler': {'NextRun': 'not-a-date'}},
                    'BrowndustEvent': {'BrowndustEvent': {'Times': 99}},
                    'DeprecatedTask': {'Scheduler': {'Enable': True}},
                }),
                encoding='utf-8',
            )
            with pytest.raises(ConfigImportError) as exc_info:
                import_algs_json(bad, config_name, mod_root=REPO_ROOT)
            err = exc_info.value
            failed_keys = [raw for raw, _, _ in err.errors]
            assert 'LostswordShop.Scheduler.NextRun' in failed_keys
            assert 'BrowndustEvent.BrowndustEvent.Times' in failed_keys
            assert err.skipped == ['DeprecatedTask.Scheduler.Enable']

            reloaded = Config(config_name)
            assert reloaded.Emulator.Serial == '127.0.0.1:16384'

            from alasio.db.conn import SQLITE_POOL
            SQLITE_POOL.release_all()

            cli = subprocess.run(
                [
                    sys.executable, '-m', 'dev_tools.import_algs_config',
                    '--json', str(bad), '--name', config_name,
                ],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
            )
            assert cli.returncode != 0
            assert 'LostswordShop.Scheduler.NextRun' in (cli.stderr + cli.stdout)
            assert 'deprecated/skipped' in (cli.stderr + cli.stdout)
        finally:
            from alasio.db.conn import SQLITE_POOL
            SQLITE_POOL.release_all()
            env.set_project_root(str(orig_root))
            for p in (db_path, db_path.with_suffix('.db-wal'), db_path.with_suffix('.db-shm')):
                p.unlink(missing_ok=True)

    def test_cross_set_four_arg_storage_and_data_view_items(self):
        config_name = '_tmp_test_storage_4arg'
        db_path = REPO_ROOT / 'config' / f'{config_name}.db'
        for p in (db_path, db_path.with_suffix('.db-wal'), db_path.with_suffix('.db-shm')):
            p.unlink(missing_ok=True)
        try:
            env.set_project_root(str(REPO_ROOT))
            cfg = Config(config_name)
            cfg.cross_set('ChaoszeroArk', 'Storage', 'Storage', {'day': '2026-12-28', 'approved': 1})
            cfg.cross_set('CrosscoreBase', 'Storage', 'Storage', {'team': 2})

            reloaded = Config(config_name)
            assert reloaded.cross_get('ChaoszeroArk.Storage.Storage') == {
                'day': '2026-12-28', 'approved': 1,
            }
            assert reloaded.cross_get('CrosscoreBase.Storage.Storage') == {'team': 2}

            items = dict(reloaded.data.items())
            assert 'LostswordShop' in items
            assert 'Scheduler' in items['LostswordShop']
            assert 'Enable' in items['LostswordShop'].get('Scheduler', {})
        finally:
            from alasio.db.conn import SQLITE_POOL
            SQLITE_POOL.release_all()
            for p in (db_path, db_path.with_suffix('.db-wal'), db_path.with_suffix('.db-shm')):
                p.unlink(missing_ok=True)

    def test_tz_aware_next_run_comparisons_and_chaoszero_task_str(self):
        from module.config import server

        orig_server = server.server
        future_aware = datetime.now().astimezone() + timedelta(hours=3)
        past_aware = datetime.now().astimezone() - timedelta(hours=1)
        try:
            # LostswordUI._delay_for_maintenance
            server.set_server('lostsword')
            from module.lostsword.lostsword_ui import LostswordUI
            ls = LostswordUI.__new__(LostswordUI)
            ls.config = make_config(
                tasks={
                    'LostswordShop': {'Scheduler': {'Enable': True, 'NextRun': past_aware}},
                    'LostswordMail': {'Scheduler': {'Enable': True, 'NextRun': future_aware}},
                },
                scheduler_priority='LostswordShop > LostswordMail',
            )
            ls.config.task_stop.side_effect = TaskStop('maintenance')
            with pytest.raises(TaskStop):
                ls._delay_for_maintenance()
            ls.config.task_delay.assert_called_once()
            assert ls.config.task_delay.call_args.kwargs['task'] == 'LostswordShop'

            # HazeworldArmor.armor_defer_lower_priority & HazeworldRoom
            server.set_server('hazeworld')
            from module.hazeworld.armor import HazeworldArmor
            from module.hazeworld.room import HazeworldRoom
            armor = HazeworldArmor.__new__(HazeworldArmor)
            armor.config = make_config(
                tasks={
                    'HazeworldCore': {'Scheduler': {'Enable': True, 'NextRun': past_aware}},
                    'HazeworldSnowstorm': {'Scheduler': {'Enable': True, 'NextRun': future_aware}},
                },
            )
            armor.armor_defer_lower_priority(datetime.now() + timedelta(minutes=10))
            armor.config.task_delay.assert_called_once()
            assert armor.config.task_delay.call_args.kwargs['task'] == 'HazeworldCore'

            room = HazeworldRoom.__new__(HazeworldRoom)
            room.config = make_config(
                tasks={
                    'HazeworldTask': {'Scheduler': {'Enable': True, 'NextRun': future_aware}},
                    'HazeworldPass': {'Scheduler': {'Enable': True, 'NextRun': past_aware}},
                    'HazeworldArmor': {
                        'Scheduler': {'Enable': True, 'NextRun': past_aware},
                        'HazeworldArmor': {'NiaiCount': 2, 'SobekCount': 0, 'LeviathanCount': 0},
                    },
                },
            )
            room.room_pull_claim_tasks()
            room.config.task_delay.assert_called_once()
            assert room.config.task_delay.call_args.kwargs['task'] == 'HazeworldTask'
            assert room._armor_pending_this_week() is True

            # ResonanceCaravan._should_yield_to_prison
            server.set_server('resonance')
            from module.resonance.caravan import ResonanceCaravan
            caravan = ResonanceCaravan.__new__(ResonanceCaravan)
            caravan._passenger = {}
            caravan.config = make_config(
                tasks={
                    'ResonancePrison': {'Scheduler': {'Enable': True, 'NextRun': past_aware}},
                },
            )
            assert caravan._should_yield_to_prison() is True

            # ChaoszeroUI.app_start reads string config.task
            server.set_server('chaoszero')
            from module.chaoszero.chaoszero_ui import ChaoszeroUI
            cz = ChaoszeroUI.__new__(ChaoszeroUI)
            cz.config = SimpleNamespace(task='ChaoszeroRogue')
            cz.device = Mock(app_is_running=Mock(return_value=True))
            cz.handle_app_boot = Mock()
            cz.app_start()
            cz.handle_app_boot.assert_called_once_with(allow_rogue_entry=True)
        finally:
            server.set_server(orig_server)

    def test_onepush_config_redacted_in_logs_single_batch_and_validation_failure(self, tmp_path, capsys):
        import subprocess
        import sys

        from alasio.db.conn import SQLITE_POOL
        from alasio.logger import logger as alasio_logger

        from module.logger import install_log_redaction, redact_sensitive_log_text

        install_log_redaction()
        assert 'TOK_UNIT' not in redact_sensitive_log_text(
            "config_set \"x\": Device.Error.OnePushConfig='provider: custom\\nurl: https://example.invalid/TOK_UNIT'"
        )
        assert "Device.Error.OnePushConfig='<redacted>'" in redact_sensitive_log_text(
            "config_set \"x\": Device.Error.OnePushConfig='provider: custom\\nurl: https://example.invalid/TOK_UNIT', Device.Emulator.Serial='127.0.0.1:16384'"
        )
        assert "Device.Emulator.Serial='127.0.0.1:16384'" in redact_sensitive_log_text(
            "config_set \"x\": Device.Error.OnePushConfig='provider: custom\\nurl: https://example.invalid/TOK_UNIT', Device.Emulator.Serial='127.0.0.1:16384'"
        )

        token_single = 'SYNTHETIC_ONEPUSH_TOKEN_SINGLE_9f8e7d'
        token_batch = 'SYNTHETIC_ONEPUSH_TOKEN_BATCH_1a2b3c'
        token_fail_valid = 'SYNTHETIC_ONEPUSH_TOKEN_FAILVALID_4d5e6f'
        token_fail_dict = 'SYNTHETIC_ONEPUSH_TOKEN_FAILDICT_7g8h9i'

        raw_single = f"provider: custom\nurl: https://example.invalid/hook?t={token_single}"
        raw_batch = (
            f"provider: custom\n"
            f"url: \"https://example.invalid/hook?a=1,b=2&t={token_batch}\"\n"
            f"note: 'hello, world'"
        )
        raw_fail_valid = f"provider: custom\ntoken: {token_fail_valid}"

        mod_root = tmp_path / 'root'
        (mod_root / 'config').mkdir(parents=True)
        orig_root = env.PROJECT_ROOT
        try:
            env.set_project_root(str(mod_root))
            alasio_logger._writer.close()

            # 1) Single-field import
            single_json = tmp_path / 'single.json'
            single_json.write_text(
                json.dumps({'Alas': {'Error': {'OnePushConfig': raw_single}}}),
                encoding='utf-8',
            )
            imported, skipped = import_algs_json(single_json, 'p1_single', mod_root=mod_root)
            assert imported == 1 and skipped == []
            assert Config('p1_single').Error.OnePushConfig == raw_single

            # 2) Batch import (with commas, quotes, newlines + sibling field)
            batch_json = tmp_path / 'batch.json'
            batch_json.write_text(
                json.dumps({
                    'Alas': {
                        'Error': {'OnePushConfig': raw_batch},
                        'Emulator': {'Serial': '127.0.0.1:16384'},
                    }
                }),
                encoding='utf-8',
            )
            imported, skipped = import_algs_json(batch_json, 'p1_batch', mod_root=mod_root)
            assert imported == 2 and skipped == []
            reloaded_batch = Config('p1_batch')
            assert reloaded_batch.Error.OnePushConfig == raw_batch
            assert reloaded_batch.Emulator.Serial == '127.0.0.1:16384'

            # 3) Validation failure: valid OnePushConfig + invalid sibling field
            fail_valid_json = tmp_path / 'fail_valid.json'
            fail_valid_json.write_text(
                json.dumps({
                    'Alas': {'Error': {'OnePushConfig': raw_fail_valid}},
                    'LostswordShop': {'Scheduler': {'NextRun': 'not-a-date'}},
                }),
                encoding='utf-8',
            )
            with pytest.raises(ConfigImportError) as exc1:
                import_algs_json(fail_valid_json, 'p1_fail_valid', mod_root=mod_root)
            assert token_fail_valid not in str(exc1.value)

            # 4) Validation failure: invalid dict OnePushConfig containing token
            fail_dict_json = tmp_path / 'fail_dict.json'
            fail_dict_json.write_text(
                json.dumps({
                    'Alas': {'Error': {'OnePushConfig': {'token': token_fail_dict}}},
                }),
                encoding='utf-8',
            )
            with pytest.raises(ConfigImportError) as exc2:
                import_algs_json(fail_dict_json, 'p1_fail_dict', mod_root=mod_root)
            assert token_fail_dict not in str(exc2.value)

            # Flush and inspect captured stdout, stderr, and all log/*.txt files
            captured = capsys.readouterr()
            alasio_logger._writer.close()
            log_texts = [
                p.read_text(encoding='utf-8', errors='replace')
                for p in (mod_root / 'log').glob('*.txt')
            ]
            assert log_texts, 'Expected log/*.txt to be created'
            combined_logs = '\n'.join([captured.out, captured.err, *log_texts])
            for tok in (token_single, token_batch, token_fail_valid, token_fail_dict):
                assert tok not in combined_logs, f'Synthetic token leaked into logs: {tok}'
            assert "Device.Error.OnePushConfig='<redacted>'" in combined_logs
            assert "Device.Emulator.Serial='127.0.0.1:16384'" in combined_logs
        finally:
            SQLITE_POOL.release_all()
            alasio_logger._writer.close()
            env.set_project_root(str(orig_root))

        # 5) CLI subprocess validation-failure path against temporary config under REPO_ROOT
        cli_name = '_tmp_test_p1_cli'
        cli_db = REPO_ROOT / 'config' / f'{cli_name}.db'
        for p in (cli_db, cli_db.with_suffix('.db-wal'), cli_db.with_suffix('.db-shm')):
            p.unlink(missing_ok=True)
        try:
            cli_json = tmp_path / 'cli_fail.json'
            cli_token = 'SYNTHETIC_ONEPUSH_TOKEN_CLI_0z9y8x'
            cli_json.write_text(
                json.dumps({
                    'Alas': {'Error': {'OnePushConfig': {'token': cli_token}}},
                    'LostswordShop': {'Scheduler': {'NextRun': 'bad-date'}},
                }),
                encoding='utf-8',
            )
            res = subprocess.run(
                [
                    sys.executable, '-m', 'dev_tools.import_algs_config',
                    '--json', str(cli_json), '--name', cli_name,
                ],
                cwd=str(REPO_ROOT),
                capture_output=True,
                text=True,
            )
            assert res.returncode != 0
            assert cli_token not in (res.stdout + res.stderr)
        finally:
            SQLITE_POOL.release_all()
            for p in (cli_db, cli_db.with_suffix('.db-wal'), cli_db.with_suffix('.db-shm')):
                p.unlink(missing_ok=True)

    def test_idle_emulator_shutdown_config_import_persistence_and_webui(self, tmp_path):
        from alasio.config.entry.loader import ModLoader
        from alasio.db.conn import SQLITE_POOL

        config_name = '_tmp_test_p2_idle'
        db_path = REPO_ROOT / 'config' / f'{config_name}.db'
        for p in (db_path, db_path.with_suffix('.db-wal'), db_path.with_suffix('.db-shm')):
            p.unlink(missing_ok=True)
        orig_root = env.PROJECT_ROOT
        try:
            env.set_project_root(str(REPO_ROOT))
            # 1) Legacy close_emulator enables CloseEmulatorWhenEmpty and keeps WhenTaskQueueEmpty='stop_game'
            src_close_emu = tmp_path / 'close_emu.json'
            src_close_emu.write_text(
                json.dumps({'Alas': {'Optimization': {'WhenTaskQueueEmpty': 'close_emulator'}}}),
                encoding='utf-8',
            )
            import_algs_json(src_close_emu, config_name, mod_root=REPO_ROOT)
            cfg = Config(config_name)
            assert cfg.Optimization.WhenTaskQueueEmpty == 'stop_game'
            assert cfg.IdleOptimization.CloseEmulatorWhenEmpty is True

            # 2) Legacy close_game sets stop_game and disables CloseEmulatorWhenEmpty
            src_close_game = tmp_path / 'close_game.json'
            src_close_game.write_text(
                json.dumps({'Alas': {'Optimization': {'WhenTaskQueueEmpty': 'close_game'}}}),
                encoding='utf-8',
            )
            import_algs_json(src_close_game, config_name, mod_root=REPO_ROOT)
            cfg = Config(config_name)
            assert cfg.Optimization.WhenTaskQueueEmpty == 'stop_game'
            assert cfg.IdleOptimization.CloseEmulatorWhenEmpty is False

            # 3) WebUI edit persists across reload and renders i18n in card-Alas-Optimization
            loader = ModLoader(env.PROJECT_ROOT)
            ok, _ = loader.gui_config_set(
                'aogs', config_name, 'Alas', 'IdleOptimization', 'CloseEmulatorWhenEmpty', True
            )
            assert ok is True
            assert Config(config_name).IdleOptimization.CloseEmulatorWhenEmpty is True

            zh_view = loader.get_gui_config('aogs', config_name, 'alas', 'zh-CN')
            zh_item = zh_view['card-Alas-Optimization']['IdleOptimization']['CloseEmulatorWhenEmpty']
            assert zh_item['value'] is True
            assert '关闭模拟器' in zh_item['name']
            assert '串行' in zh_item['help']

            en_view = loader.get_gui_config('aogs', config_name, 'alas', 'en-US')
            en_item = en_view['card-Alas-Optimization']['IdleOptimization']['CloseEmulatorWhenEmpty']
            assert en_item['value'] is True
            assert 'Close Emulator' in en_item['name']

            # 4) Already-downgraded instance with only stop_game keeps CloseEmulatorWhenEmpty=False
            downgraded_name = '_tmp_test_p2_downgraded'
            downgraded_db = REPO_ROOT / 'config' / f'{downgraded_name}.db'
            for p in (downgraded_db, downgraded_db.with_suffix('.db-wal'), downgraded_db.with_suffix('.db-shm')):
                p.unlink(missing_ok=True)
            try:
                d_cfg = Config(downgraded_name)
                d_cfg.cross_set('Device', 'Optimization', 'WhenTaskQueueEmpty', 'stop_game')
                d_reloaded = Config(downgraded_name)
                assert d_reloaded.Optimization.WhenTaskQueueEmpty == 'stop_game'
                assert d_reloaded.IdleOptimization.CloseEmulatorWhenEmpty is False
            finally:
                SQLITE_POOL.release_all()
                for p in (downgraded_db, downgraded_db.with_suffix('.db-wal'), downgraded_db.with_suffix('.db-shm')):
                    p.unlink(missing_ok=True)
        finally:
            SQLITE_POOL.release_all()
            env.set_project_root(str(orig_root))
            for p in (db_path, db_path.with_suffix('.db-wal'), db_path.with_suffix('.db-shm')):
                p.unlink(missing_ok=True)


class TestBaseAndUI:
    def test_inheritance_and_release_resources(self):
        assert issubclass(ModuleBase, AlasioModuleBase)
        assert issubclass(Device, DeviceBase)
        release_resources()

    def test_page_init_connection_isolation(self):
        p1 = Page(None)
        p2 = Page(None)
        p1.name = 'syn_a'
        p2.name = 'syn_b'
        p1.link(Button(area=(0, 0, 10, 10), color=(0, 0, 0), button=(0, 0, 10, 10)), p2)

        q1 = Page(None)
        q2 = Page(None)
        q1.name = 'syn_a'
        q2.name = 'syn_b'
        q1.link(Button(area=(0, 0, 10, 10), color=(0, 0, 0), button=(0, 0, 10, 10)), q2)

        try:
            Page.init_connection(p2, pages=(p1, p2))
            assert p1.parent is p2
            assert q1.parent is None
        finally:
            Page.clear_connection()


class TestDeviceIntegration:
    def test_screenshot_updates_epoch_and_sends_preview(self):
        dev = Device.__new__(Device)
        dev.config = SimpleNamespace(
            Emulator=SimpleNamespace(
                ScreenshotMethod='ADB',
                ScreenshotDedithering=False,
            ),
            Error=SimpleNamespace(SaveError=False),
        )
        dev._screenshot_interval = SimpleNamespace(wait=lambda: None, reset=lambda: None)
        dev._screenshot_epoch = 0
        dev._screenshot_caches = {}
        dev._hierarchy_caches = {}
        import threading
        dev._cache_lock = threading.Lock()
        dev._screen_size_checked = True
        dev._screen_black_checked = True
        dev._image_time = 0.0
        dev.orientation = 0
        fake_frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        dev.screenshot_adb = Mock(return_value=fake_frame)
        dev.__dict__['screenshot_methods'] = {'ADB': dev.screenshot_adb}
        dev.backend_send_preview = Mock()

        out = Screenshot.screenshot(dev)
        assert out is fake_frame
        assert dev._screenshot_epoch == 1
        assert dev._image_time > 0.0
        dev.backend_send_preview.assert_called_once_with()

    def test_on_idle_and_on_task_switch(self):
        dev = Device.__new__(Device)
        dev.config = SimpleNamespace(Emulator=SimpleNamespace(ScreenshotMethod='ADB'))
        dev.image = np.zeros((10, 10, 3), dtype=np.uint8)
        dev._image_time = 123.0
        dev._screenshot_epoch = 0
        dev._screenshot_caches = {}
        import threading
        dev._cache_lock = threading.Lock()
        dev.stuck_record_clear = Mock()
        dev.click_record_clear = Mock()

        dev.on_task_switch()
        dev.stuck_record_clear.assert_called_once_with()
        dev.click_record_clear.assert_called_once_with()

        dev.on_idle()
        assert dev.image is None
        assert dev._image_time == 0.0
        assert dev._screenshot_epoch == 1

    def test_data_process_info(self):
        fake_proc = Mock()
        fake_proc.name.return_value = 'MuMu.exe'
        fake_proc.cmdline.return_value = ['E:\\MuMu\\MuMu.exe', '-v', '0']
        info = DataProcessInfo(proc=fake_proc, pid=42)
        assert info.name == 'MuMu.exe'
        assert info.cmdline == 'E:/MuMu/MuMu.exe -v 0'


class TestPureOnnxOcr:
    def test_digit_recognition(self):
        img = _render_text('12345', size=36)
        ocr = Digit((0, 0, img.shape[1], img.shape[0]), name='TEST_DIGIT')
        ocr.SHOW_LOG = False
        assert ocr.ocr(img) == 12345

    def test_digit_counter_recognition(self):
        img = _render_text('14/15', size=36)
        ocr = DigitCounter((0, 0, img.shape[1], img.shape[0]), name='TEST_COUNTER')
        ocr.SHOW_LOG = False
        assert ocr.ocr(img) == (14, 1, 15)

    def test_duration_recognition(self):
        img = _render_text('01:30:00', size=36)
        ocr = Duration((0, 0, img.shape[1], img.shape[0]), name='TEST_DURATION')
        ocr.SHOW_LOG = False
        assert ocr.ocr(img) == timedelta(hours=1, minutes=30, seconds=0)

    def test_chinese_text_recognition(self):
        img = _render_text('确认领取', size=36, cjk=True)
        ocr = Ocr((0, 0, img.shape[1], img.shape[0]), lang='cnocr', name='TEST_CJK')
        ocr.SHOW_LOG = False
        result = ocr.ocr(img)
        assert '确认' in result and '领取' in result


class TestSharedServices:
    def test_load_onepush_conf_indented_yaml(self):
        raw = 'provider: custom\n url: https://example.com/hook\n method: post'
        data, normalized = load_onepush_conf(raw)
        assert data['provider'] == 'custom'
        assert data['url'] == 'https://example.com/hook'
        assert '\nurl:' in normalized

    def test_codebook_ledger(self, tmp_path):
        ledger = tmp_path / 'codes.json'
        book = CodeBook(str(ledger))
        book.codes['ABC123'] = {'status': REDEEMED}
        book.save()

        reloaded = CodeBook(str(ledger))
        assert reloaded.codes['ABC123']['status'] == REDEEMED

    def test_prune_diagnostics_empty_dir(self, tmp_path):
        assert prune_diagnostics(str(tmp_path), 'screenshot') == 0

    def test_ui_import_does_not_eagerly_import_scipy(self):
        import subprocess
        import sys

        code = (
            "import sys\n"
            "import module.base.points\n"
            "import module.ui.scroll\n"
            "import module.hazeworld.hazeworld_ui\n"
            "assert 'scipy' not in sys.modules, 'scipy was imported eagerly'\n"
            "import numpy as np\n"
            "pt = module.base.points.fit_points(np.array([[10, 20], [10, 20]]), mod=(100, 100))\n"
            "assert pt.shape == (2,)\n"
            "assert 'scipy' in sys.modules\n"
        )
        res = subprocess.run(
            [sys.executable, '-B', '-c', code],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            timeout=30,
        )
        assert res.returncode == 0, res.stdout + res.stderr

    def test_nav_index_has_no_split_or_duplicate_cards(self):
        from alasio.config.entry.loader import ModLoader
        from module.config.gen import QUEUE_GAME_PREFIX

        nav_index = json.loads(
            (REPO_ROOT / 'module' / 'config' / '_index' / 'nav.index.json').read_text(encoding='utf-8')
        )
        for nav_name, cards in nav_index.items():
            real_cards = {k: v for k, v in cards.items() if k != '_info'}
            splits = [k for k in real_cards if k.endswith('2') and k[:-1] in real_cards]
            assert not splits, f'Split cards in {nav_name}: {splits}'
            for lang in ('zh-CN', 'en-US'):
                seen = {}
                for k, v in real_cards.items():
                    title = v['i18n'][lang]
                    seen.setdefault(title, []).append(k)
                dups = {t: ks for t, ks in seen.items() if len(ks) > 1}
                assert not dups, f'Duplicate {lang} titles in {nav_name}: {dups}'
            if nav_name != 'alas':
                zh_prefix = QUEUE_GAME_PREFIX[nav_name]['zh-CN']
                en_prefix = QUEUE_GAME_PREFIX[nav_name]['en-US']
                for k, v in real_cards.items():
                    zh_title = v['i18n']['zh-CN']
                    en_title = v['i18n']['en-US']
                    assert zh_title.startswith(zh_prefix), (
                        f'{nav_name}:{k} zh-CN title {zh_title!r} missing prefix {zh_prefix!r}'
                    )
                    assert not zh_title.endswith('设置'), (
                        f'{nav_name}:{k} zh-CN title {zh_title!r} should not end with 设置'
                    )
                    assert en_title.startswith(f'{en_prefix}: '), (
                        f'{nav_name}:{k} en-US title {en_title!r} missing prefix {en_prefix + ": "!r}'
                    )
                    assert not en_title.lower().endswith('settings'), (
                        f'{nav_name}:{k} en-US title {en_title!r} should not end with settings'
                    )
        assert (
            nav_index['resonance']['card-ResonanceLocalShop-ResonanceLocalShop']['i18n']['zh-CN']
            == '雷索本地黑月商店'
        )

        loader = ModLoader(str(REPO_ROOT))
        hz_view = loader.get_gui_config('aogs', 'template', 'hazeworld', 'zh-CN')
        assert 'Scheduler' in hz_view['card-HazeworldMail-HazeworldMail']
        assert 'HazeworldMail' in hz_view['card-HazeworldMail-HazeworldMail']

        alas_view = loader.get_gui_config('aogs', 'template', 'alas', 'zh-CN')
        assert 'Emulator' in alas_view['card-Alas-Emulator']
        assert 'EmulatorInfo' in alas_view['card-Alas-Emulator']

        for rel in (
            'module/config/chaoszero/chaoszero_config.json',
            'module/config/crosscore/crosscore_config.json',
        ):
            data = json.loads((REPO_ROOT / rel).read_text(encoding='utf-8'))
            for card_name, groups in data.items():
                assert 'Storage' not in groups, f'Storage exposed in {rel}:{card_name}'

    def test_queue_index_has_readable_i18n_for_all_tasks(self):
        from module.config.gen import QUEUE_GAME_PREFIX

        queue_index = json.loads(
            (REPO_ROOT / 'module' / 'config' / '_index' / 'queue.index.json').read_text(encoding='utf-8')
        )
        assert len(queue_index) == 93
        for task_name, langs in queue_index.items():
            for lang in ('zh-CN', 'en-US'):
                label = langs.get(lang, '')
                assert label, f'Missing {lang} label for {task_name}'
                assert label != task_name, f'Raw key leaked as {lang} label for {task_name}'
            for ns, prefixes in QUEUE_GAME_PREFIX.items():
                if ns == 'alas':
                    continue
                zh_p = prefixes['zh-CN']
                en_p = prefixes['en-US']
                assert not langs['zh-CN'].startswith(f'{zh_p}·{zh_p}'), (
                    f'Double zh-CN prefix in queue label for {task_name}: {langs["zh-CN"]!r}'
                )
                assert not langs['en-US'].startswith(f'{en_p}: {en_p}'), (
                    f'Double en-US prefix in queue label for {task_name}: {langs["en-US"]!r}'
                )
        assert queue_index['RestartDevice']['zh-CN'] == '重启设备'
        assert queue_index['HazeworldMail']['zh-CN'] == '苍雾·邮件'
        assert queue_index['LostswordTreasure']['zh-CN'] == '失落·宝藏探索'
        assert queue_index['ResonanceTrade']['zh-CN'] == '雷索·跑商'
        assert queue_index['BrowndustManager']['zh-CN'] == '棕尘·每日结算'
        assert queue_index['ResonanceLocalShop']['zh-CN'] == '雷索·本地黑月商店'


class TestConfigDataViewAndContracts:
    def test_config_data_view_missing_task_semantics(self):
        from module.config.config import Config
        from module.config.deep import deep_get

        cfg = Config('template')
        sentinel = object()
        assert cfg.data.get('NonExistentTask', sentinel) is sentinel
        assert cfg.data.get('NonExistentTask', {}) == {}
        assert not bool(cfg.data.get('NonExistentTask', {}))
        assert deep_get(cfg.data, 'NonExistentTask.Scheduler.Enable', default=False) is False
        try:
            _ = cfg.data['NonExistentTask']
            raise AssertionError('Expected KeyError for missing task')
        except KeyError:
            pass
        assert bool(cfg.data.get('ChaoszeroRogue')) is True
        assert 'ChaoszeroRogue' in cfg.data

    def test_device_base_cache_invalidation_and_decorator_exports(self):
        import numpy as np
        from alasio.device.base import DeviceBase

        from module.base.base import ModuleBase
        from module.base.decorator import cached_on_hierarchy, cached_on_screenshot
        from module.device.app_control import AppControl
        from module.device.device import Device

        class _DummyDevice(Device):
            def __init__(self):
                DeviceBase.__init__(self, SimpleNamespace(
                    Error=SimpleNamespace(
                        ScreenshotLength=5,
                        HandleError=True,
                    ),
                    Emulator=SimpleNamespace(ControlMethod='ADB'),
                ))
                self._stuck = 0
                self._clicks = 0

            def stuck_record_clear(self):
                self._stuck += 1

            def click_record_clear(self):
                self._clicks += 1

            def app_start_adb(self):
                pass

            def app_stop_adb(self):
                pass

            def dump_hierarchy_adb(self):
                return object()

            def release_during_wait(self):
                pass

            def app_start(self):
                super().app_start()

            def app_stop(self):
                super().app_stop()

        class _Holder:
            def __init__(self, device):
                self.device = device
                self.img_calls = 0
                self.tree_calls = 0

            @cached_on_screenshot
            def frame_tag(self):
                self.img_calls += 1
                return self.img_calls

            @cached_on_hierarchy
            def tree_tag(self):
                self.tree_calls += 1
                return self.tree_calls

        dev = _DummyDevice()
        holder = _Holder(dev)
        dev.set_image(np.zeros((10, 10, 3), dtype=np.uint8))
        assert holder.frame_tag == 1
        assert holder.frame_tag == 1

        # ModuleBase.image_file setter must invalidate @cached_on_screenshot
        mod_obj = object.__new__(ModuleBase)
        mod_obj.device = dev
        mod_obj.image_file = np.ones((10, 10, 3), dtype=np.uint8)
        assert holder.frame_tag == 2

        # Device.app_start / app_stop / on_idle must invalidate @cached_on_screenshot
        Device.on_idle(dev)
        assert holder.frame_tag == 3
        with patch('module.device.app_control.AppControl.app_start', lambda s: None):
            Device.app_start(dev)
        assert holder.frame_tag == 4
        with patch('module.device.app_control.AppControl.app_stop', lambda s: None):
            Device.app_stop(dev)
        assert holder.frame_tag == 5

        # AppControl.dump_hierarchy must invalidate @cached_on_hierarchy
        dev._hierarchy_interval = SimpleNamespace(wait=lambda: None, reset=lambda: None)
        assert holder.tree_tag == 1
        assert holder.tree_tag == 1
        AppControl.dump_hierarchy(dev)
        assert holder.tree_tag == 2

    def test_onnx_line_model_to_bgr_converts_rgb_and_gray(self):
        import numpy as np

        from module.ocr.models import OnnxLineModel

        rgb = np.full((8, 12, 3), (10, 20, 30), dtype=np.uint8)
        bgr = OnnxLineModel._to_bgr(rgb)
        assert bgr.shape == (8, 12, 3)
        assert tuple(int(x) for x in bgr[0, 0]) == (30, 20, 10)

        gray = np.full((8, 12), 128, dtype=np.uint8)
        gray_bgr = OnnxLineModel._to_bgr(gray)
        assert gray_bgr.shape == (8, 12, 3)
        assert tuple(int(x) for x in gray_bgr[0, 0]) == (128, 128, 128)

    def test_onnx_line_model_trim_white_margin(self):
        from unittest.mock import MagicMock
        import numpy as np

        from module.ocr.models import OnnxLineModel

        # 1. Trims wide pure-white margins (keeping 12px horizontal / 4px vertical pad)
        #    and ignores faint >= 220 bleed rows when < 220 ink exists.
        wide = np.full((32, 248), 255, dtype=np.uint8)
        wide[6:18, 90:158] = 32  # real ink
        wide[29:31, 60:190] = 228  # faint subtitle bleed
        trimmed = OnnxLineModel._trim_white_margin(wide)
        assert trimmed.shape == (20, 92)  # y: 2..22, x: 78..170

        # 2. Pure-white crop returns None and skips recognizer invocation.
        blank = np.full((24, 248), 255, dtype=np.uint8)
        assert OnnxLineModel._trim_white_margin(blank) is None
        model = OnnxLineModel(name='test_blank')
        model._ensure_recognizer = MagicMock()
        assert model.atomic_ocr_for_single_lines([blank]) == [[]]
        model._ensure_recognizer.assert_not_called()

        # 3. Falls back to < 245 when only faint 225..240 ink exists on white background.
        faint = np.full((24, 160), 255, dtype=np.uint8)
        faint[8:16, 60:100] = 230
        trimmed_faint = OnnxLineModel._trim_white_margin(faint)
        assert trimmed_faint is not None
        assert trimmed_faint.shape == (16, 64)  # y: 4..20, x: 48..112

        # 4. Leaves dark-background 2D and 3D RGB arrays untouched.
        dark = np.full((24, 120), 40, dtype=np.uint8)
        dark[8:16, 40:80] = 235
        assert OnnxLineModel._trim_white_margin(dark).shape == (24, 120)
        rgb = np.full((24, 120, 3), 255, dtype=np.uint8)
        assert OnnxLineModel._trim_white_margin(rgb).shape == (24, 120, 3)

        # 5. Intentional padding (4, 4, 6, 6) and (4, 4, 12, 12) are preserved pixel-for-pixel.
        for pad_x in (6, 12):
            tight = np.full((14 + 8, 24 + 2 * pad_x), 255, dtype=np.uint8)
            tight[4:18, pad_x:pad_x + 24] = 30
            padded_out = OnnxLineModel._trim_white_margin(tight)
            assert padded_out is not None
            assert padded_out.shape == tight.shape

    def test_onnx_line_model_legacy_single_line_shims(self):
        from unittest.mock import MagicMock
        import numpy as np

        from module.ocr.models import OnnxLineModel

        model = OnnxLineModel(name='test_legacy_shims')
        fake_rec = MagicMock(return_value=([('3A/4', 0.99)], 0.01))
        model._ensure_recognizer = MagicMock(return_value=fake_rec)
        crop = np.full((24, 64), 40, dtype=np.uint8)

        model.set_cand_alphabet('0123456789/')
        assert model.ocr_for_single_line(crop) == list('3/4')

        fake_rec.return_value = ([('3A/4', 0.99), ('0B/4', 0.99)], 0.01)
        assert model.ocr_for_single_lines([crop, crop]) == [list('3/4'), list('0/4')]

        model.set_cand_alphabet(None)
        fake_rec.return_value = ([('3A/4', 0.99)], 0.01)
        assert model.ocr_for_single_line(crop) == list('3A/4')
