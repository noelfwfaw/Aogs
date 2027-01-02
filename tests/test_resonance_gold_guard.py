"""Unit tests for Resonance Gold Guard config card and `module.resonance.gold_guard`."""

import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import pytest

from module.config import server
from module.config.config import Config
from module.resonance import gold_guard, state_store
from tests.helpers import make_config

REPO_ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def isolated_state_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(state_store, 'STATE_DIR', tmp_path)
    return tmp_path


@pytest.fixture(autouse=True)
def resonance_server():
    saved = server.server
    server.set_server('resonance')
    try:
        yield
    finally:
        server.set_server(saved)


def _make_guard_config(*, enable=True, min_gold=10_000_000, config_name='gold-test', **overrides):
    group = {
        'Enable': enable,
        'MinGold': min_gold,
        'GuardAutoInvest': True,
        'GuardPrisonRawDeposit': True,
        'GuardBuyFishAtCape': True,
        'GuardInvestIslandAtCape': True,
        'GuardLocalShop': True,
        'GuardShop': True,
        'GuardExchange': False,
        'GuardPrisonTransfer': False,
        'GuardIslandGarbage': False,
        'GuardPassengerReprint': False,
    }
    group.update(overrides)
    cfg = make_config(tasks={'ResonanceGoldGuard': {'ResonanceGoldGuard': group}})
    cfg.config_name = config_name
    return cfg


def _make_ui(cfg):
    ui = SimpleNamespace(
        config=cfg,
        device=SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8), stuck_record_clear=Mock()),
        ui_ensure=Mock(),
        ui_goto_main=Mock(),
        ui_additional=Mock(return_value=False),
        appear=Mock(return_value=True),
        appear_then_click=Mock(return_value=False),
        loop=Mock(),
    )
    return ui


class TestParseGoldAmount:
    @pytest.mark.parametrize('raw, expected', [
        ('0', 0),
        (0, 0),
        ('10000000', 10_000_000),
        (519_754_255, 519_754_255),
        (' 12,345,678 ', 12_345_678),
        ('1，234，567', 1_234_567),
        ('00709098517', 709_098_517),
    ])
    def test_valid_inputs(self, raw, expected):
        assert gold_guard.parse_gold_amount(raw) == expected

    @pytest.mark.parametrize('raw', [
        None, '', '   ', ',', True, False, -1, '-100', '12.34', '100万', '12k', 'abc', '12a34',
    ])
    def test_invalid_inputs_return_none(self, raw):
        assert gold_guard.parse_gold_amount(raw) is None


class TestCardConfigAndSettings:
    def test_template_config_and_generated_nav_card(self):
        cfg = Config('template')
        settings = gold_guard.get_gold_guard_settings(cfg)
        assert settings['enable'] is False
        assert settings['min_gold'] == 10_000_000
        assert settings['features'] == {
            'auto_invest': True,
            'prison_raw_deposit': True,
            'buy_fish_at_cape': True,
            'invest_island_at_cape': True,
            'local_shop': True,
            'shop': True,
            'exchange': False,
            'prison_transfer': False,
            'island_garbage': False,
            'passenger_reprint': False,
        }
        assert gold_guard.is_feature_guarded(cfg, 'auto_invest') is False

        nav = json.loads((REPO_ROOT / 'module/config/_index/nav.index.json').read_text(encoding='utf-8'))
        card = nav['resonance']['card-ResonanceGoldGuard-ResonanceGoldGuard']
        assert 'scheduler' not in card
        assert card['i18n']['zh-CN'] == '雷索金币防破产'
        assert card['i18n']['en-US'] == 'Resonance: Gold Guard'

        queue = json.loads((REPO_ROOT / 'module/config/_index/queue.index.json').read_text(encoding='utf-8'))
        assert 'ResonanceGoldGuard' not in queue

    def test_is_feature_guarded_and_has_any(self):
        cfg_off = _make_guard_config(enable=False, min_gold=10_000_000)
        assert gold_guard.is_feature_guarded(cfg_off, 'auto_invest') is False
        assert gold_guard.has_any_guarded_feature(cfg_off, ('auto_invest', 'shop')) is False

        cfg_zero = _make_guard_config(enable=True, min_gold=0)
        assert gold_guard.is_feature_guarded(cfg_zero, 'auto_invest') is False

        cfg_on = _make_guard_config(enable=True, min_gold=5_000_000, GuardShop=False, GuardExchange=True)
        assert gold_guard.is_feature_guarded(cfg_on, 'auto_invest') is True
        assert gold_guard.is_feature_guarded(cfg_on, 'shop') is False
        assert gold_guard.is_feature_guarded(cfg_on, 'exchange') is True
        assert gold_guard.has_any_guarded_feature(cfg_on, ('shop', 'passenger_reprint')) is False
        assert gold_guard.has_any_guarded_feature(cfg_on, ('shop', 'exchange')) is True

        with pytest.raises(ValueError):
            gold_guard.is_feature_guarded(cfg_on, 'nonexistent')
        with pytest.raises(ValueError):
            gold_guard.has_any_guarded_feature(cfg_on, ('auto_invest', 'nonexistent'))

        # Positional-only cross_get lambdas (e.g. lambda t, g, a, d=None: d) must work
        pos_cfg = SimpleNamespace(cross_get=lambda t, g, a, d=None: d)
        assert gold_guard.is_feature_guarded(pos_cfg, 'auto_invest') is False


class TestStateCacheLifecycle:
    def test_record_ttl_spend_and_dirty(self, isolated_state_dir):
        name = 'acct_a'
        assert gold_guard.load_gold_state(name) == {}
        assert gold_guard.get_fresh_gold_balance(name, now=1000.0) is None

        saved = gold_guard.record_gold_balance(name, 20_000_000, source='shop', now=1000.0)
        assert saved == {'balance': 20_000_000, 'updated_at': 1000.0, 'source': 'shop', 'dirty': False}
        assert gold_guard.get_fresh_gold_balance(name, ttl=1800.0, now=2800.0) == 20_000_000
        assert gold_guard.get_fresh_gold_balance(name, ttl=1800.0, now=2800.1) is None
        assert gold_guard.get_fresh_gold_balance(name, ttl=1800.0, now=999.0) is None

        after_spend = gold_guard.record_gold_spend(name, 3_500_000, source='auto_invest', now=1100.0)
        assert after_spend['balance'] == 16_500_000
        assert after_spend['dirty'] is False
        assert gold_guard.get_fresh_gold_balance(name, now=1200.0) == 16_500_000

        # Spend larger than balance clamps at 0
        clamped = gold_guard.record_gold_spend(name, 99_000_000, source='big', now=1200.0)
        assert clamped['balance'] == 0
        assert gold_guard.get_fresh_gold_balance(name, now=1205.0) == 0

        # Dirty invalidates freshness while preserving last balance
        dirty = gold_guard.mark_gold_dirty(name, reason='trade_sell')
        assert dirty['dirty'] is True
        assert dirty['balance'] == 0
        assert dirty['dirty_reason'] == 'trade_sell'
        assert gold_guard.get_fresh_gold_balance(name, now=1206.0) is None

        # Spending while dirty or with amount <= 0 stays dirty
        still_dirty = gold_guard.record_gold_spend(name, 500_000, source='shop', now=1210.0)
        assert still_dirty['dirty'] is True

        gold_guard.record_gold_balance(name, 15_000_000, source='probe', now=1300.0)
        zero_spend = gold_guard.record_gold_spend(name, 0, source='unknown_cost', now=1310.0)
        assert zero_spend['dirty'] is True
        assert gold_guard.get_fresh_gold_balance(name, now=1315.0) is None

    def test_invalid_or_mock_config_name_does_not_touch_disk(self, isolated_state_dir):
        for bad_name in (None, '', '   ', Mock()):
            assert gold_guard.load_gold_state(bad_name) == {}
            assert gold_guard.get_fresh_gold_balance(bad_name) is None
            res = gold_guard.record_gold_balance(bad_name, 5_000_000, source='shop', now=100.0)
            assert res['balance'] == 5_000_000
            assert gold_guard.record_gold_spend(bad_name, 100_000, source='shop', now=101.0) == {}
            assert gold_guard.mark_gold_dirty(bad_name, reason='test') == {}
        assert list(isolated_state_dir.iterdir()) == []


class TestShouldBlockSpend:
    def test_bypass_when_disabled_zero_or_feature_off(self, isolated_state_dir):
        for cfg in (
            _make_guard_config(enable=False, min_gold=10_000_000),
            _make_guard_config(enable=True, min_gold=0),
            _make_guard_config(enable=True, min_gold=10_000_000, GuardShop=False),
            Mock(),
            None,
        ):
            ui = _make_ui(cfg)
            assert gold_guard.should_block_spend(ui, 'shop', balance=0, cost=500) == (False, '')
            assert gold_guard.ensure_gold_balance(ui, ('shop',), allow_probe=True) is None

        bare_ui = SimpleNamespace()
        assert gold_guard.should_block_spend(bare_ui, 'shop', balance=0, cost=500) == (False, '')
        assert gold_guard.ensure_gold_balance(bare_ui, ('shop',), allow_probe=True) is None

    def test_live_balance_and_cost_boundary(self, isolated_state_dir):
        cfg = _make_guard_config(enable=True, min_gold=10_000_000)
        ui = _make_ui(cfg)

        # Above floor and after spend == floor -> allowed, caches balance
        assert gold_guard.should_block_spend(ui, 'shop', balance=10_500_000, cost=500_000) == (False, '')
        assert gold_guard.load_gold_state(cfg.config_name)['balance'] == 10_500_000

        # Above floor, but after spend < floor -> blocked
        blocked, reason = gold_guard.should_block_spend(ui, 'shop', balance=10_500_000, cost=500_001)
        assert blocked is True
        assert 'after_spend=9999999 < min=10000000' in reason

        # Balance below floor (including 0) -> blocked
        blocked_low, reason_low = gold_guard.should_block_spend(ui, 'local_shop', balance=9_999_999)
        assert blocked_low is True
        assert 'balance=9999999 < min=10000000' in reason_low

        blocked_zero, reason_zero = gold_guard.should_block_spend(ui, 'local_shop', balance=0)
        assert blocked_zero is True
        assert 'balance=0 < min=10000000' in reason_zero

    def test_unknown_balance_fail_safe_and_probe_fallback(self, isolated_state_dir):
        cfg = _make_guard_config(enable=True, min_gold=10_000_000)
        ui = _make_ui(cfg)

        # No cache, allow_probe=False -> fail-safe block
        blocked, reason = gold_guard.should_block_spend(ui, 'auto_invest', allow_probe=False)
        assert blocked is True
        assert reason == 'balance_unknown(min=10000000)'

        # Probe returns sufficient balance -> allowed
        with patch.object(gold_guard, 'probe_gold_balance', return_value=12_000_000) as probe:
            assert gold_guard.should_block_spend(ui, 'auto_invest', cost=1_000_000, allow_probe=True) == (False, '')
            probe.assert_called_once_with(ui, return_to_main=True)

        # Probe returns None -> fail-safe block
        with patch.object(gold_guard, 'probe_gold_balance', return_value=None) as probe:
            blocked, reason = gold_guard.should_block_spend(
                ui, 'auto_invest', allow_probe=True, return_to_main=False,
            )
            assert blocked is True
            assert reason == 'balance_unknown(min=10000000)'
            probe.assert_called_once_with(ui, return_to_main=False)

    def test_ensure_gold_balance(self, isolated_state_dir):
        cfg = _make_guard_config(enable=True, min_gold=10_000_000)
        ui = _make_ui(cfg)

        # Unguarded features -> no-op
        with patch.object(gold_guard, 'probe_gold_balance') as probe:
            assert gold_guard.ensure_gold_balance(ui, ('exchange', 'passenger_reprint')) is None
            probe.assert_not_called()

        # Guarded feature, no cache, allow_probe=False -> None without probing
        with patch.object(gold_guard, 'probe_gold_balance') as probe:
            assert gold_guard.ensure_gold_balance(ui, ('auto_invest',), allow_probe=False) is None
            probe.assert_not_called()

        # Guarded feature, no cache, allow_probe=True -> probes once
        with patch.object(gold_guard, 'probe_gold_balance', return_value=25_000_000) as probe:
            assert gold_guard.ensure_gold_balance(ui, ('auto_invest',)) == 25_000_000
            probe.assert_called_once_with(ui, return_to_main=True)

        # Fresh cache present -> returns cached without probing
        gold_guard.record_gold_balance(cfg.config_name, 18_000_000, source='local_shop')
        with patch.object(gold_guard, 'probe_gold_balance') as probe:
            assert gold_guard.ensure_gold_balance(ui, ('auto_invest',)) == 18_000_000
            probe.assert_not_called()


class TestProbeGoldBalance:
    def test_read_hq_shop_gold_crops_and_parses(self):
        cfg = _make_guard_config()
        ui = _make_ui(cfg)
        with patch.object(gold_guard.HQ_SHOP_GOLD_OCR, 'ocr', return_value=['519754255']) as ocr:
            assert gold_guard.read_hq_shop_gold(ui) == 519_754_255
            crops = ocr.call_args[0][0]
            assert len(crops) == 1
            x1, y1, x2, y2 = gold_guard.HQ_SHOP_GOLD_AREA
            assert crops[0].shape[:2] == (y2 - y1, x2 - x1)

        ui.device.image = None
        assert gold_guard.read_hq_shop_gold(ui) is None

    def test_probe_switches_tab_confirms_two_frames_and_returns_main(self, isolated_state_dir):
        from module.resonance import assets
        from module.resonance.page import page_resonance_shop

        cfg = _make_guard_config(config_name='probe_ok')
        ui = _make_ui(cfg)
        frames = ['tab', 'popup', 'hq_1', 'hq_2', 'hq_3']
        state = {'cur': None}

        def fake_loop(skip_first=False, timeout=8.0):
            for tag in frames:
                state['cur'] = tag
                yield ui.device.image

        ui.loop.side_effect = fake_loop
        ui.ui_additional.side_effect = lambda: state['cur'] == 'popup'
        ui.appear.side_effect = lambda btn, **kw: btn is assets.SHOP_HQ and state['cur'].startswith('hq_')

        with patch.object(gold_guard, 'read_hq_shop_gold', side_effect=[12_345_678, 12_345_678]):
            bal = gold_guard.probe_gold_balance(ui, return_to_main=True, timeout=6.0)

        assert bal == 12_345_678
        ui.ui_ensure.assert_called_once_with(page_resonance_shop, skip_first_screenshot=False)
        ui.appear_then_click.assert_called_once_with(assets.SHOP_HQ_TAB, offset=gold_guard.OFFSET, interval=2)
        ui.ui_goto_main.assert_called_once_with()
        persisted = gold_guard.load_gold_state('probe_ok')
        assert persisted['balance'] == 12_345_678
        assert persisted['source'] == 'probe_hq_shop'
        assert persisted['dirty'] is False

    def test_probe_falls_back_to_single_valid_reading_and_respects_return_flag(self, isolated_state_dir):
        from module.resonance import assets

        cfg = _make_guard_config(config_name='probe_single')
        ui = _make_ui(cfg)
        ui.loop.side_effect = lambda skip_first=False, timeout=8.0: iter([ui.device.image, ui.device.image])
        ui.appear.side_effect = lambda btn, **kw: btn is assets.SHOP_HQ

        with patch.object(gold_guard, 'read_hq_shop_gold', side_effect=[None, 8_888_888]):
            bal = gold_guard.probe_gold_balance(ui, return_to_main=False)

        assert bal == 8_888_888
        ui.ui_goto_main.assert_not_called()
        assert gold_guard.load_gold_state('probe_single')['balance'] == 8_888_888

    def test_probe_returns_none_when_unreadable(self, isolated_state_dir):
        from module.resonance import assets

        cfg = _make_guard_config(config_name='probe_fail')
        ui = _make_ui(cfg)
        ui.loop.side_effect = lambda skip_first=False, timeout=8.0: iter([ui.device.image, ui.device.image])
        ui.appear.side_effect = lambda btn, **kw: btn is assets.SHOP_HQ

        with patch.object(gold_guard, 'read_hq_shop_gold', return_value=None):
            bal = gold_guard.probe_gold_balance(ui, return_to_main=True)

        assert bal is None
        ui.ui_goto_main.assert_called_once_with()
        assert gold_guard.load_gold_state('probe_fail') == {}
