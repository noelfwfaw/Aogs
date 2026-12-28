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

from dev_tools.import_algs_config import import_algs_json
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
            Emulator_ScreenshotMethod='ADB',
            Emulator_ScreenshotDedithering=False,
            Error_SaveError=False,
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
        dev.config = SimpleNamespace(Emulator_ScreenshotMethod='ADB')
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
