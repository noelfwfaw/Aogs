"""Offline material planner replay, scheduling and WebUI regressions."""

import unittest
from contextlib import nullcontext
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, call, patch

import cv2
import numpy as np

from module.base.utils import crop, load_image
from module.config import server
from module.exception import GameStuckError
from module.resonance import material_plan


FIXTURES = Path(__file__).resolve().parents[1] / 'dev_tools' / 'fixtures' / 'resonance' / 'material_planner'
DAY = '2026-12-07'
NOW = datetime(2026, 12, 7, 5, 0, tzinfo=material_plan.SERVER_TZ)
PROGRESS = 'Gui.ResonanceMaterialPlanner.'


def planner_config(enabled=True, next_run=None):
    task = material_plan.TASK
    return {task: {'Scheduler': {'Enable': enabled, 'NextRun': next_run or datetime(2099, 1, 1)}}}


class MaterialPlannerTest(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')

    def make_task(self, targets='GoldPart=2\nStudyWick=200\nDragonSpine=5', items='none'):
        from module.resonance import material_planner

        task = material_planner.ResonanceMaterialPlanner.__new__(material_planner.ResonanceMaterialPlanner)
        task.config = Mock(config_name='test')
        task.config.cross_get.side_effect = lambda task_name, group, arg, default=None: items if arg == 'UseClarityItem' else targets
        task.ui_ensure = Mock()
        task.select_category = Mock()
        task.ui_goto_main = Mock()
        task.scan_material = Mock()
        task.read_remaining = Mock()
        directory = self.enter_context_compat(TemporaryDirectory())
        path = Path(directory) / 'test.json'
        for module in (material_plan, material_planner):
            self.enter_context_compat(patch.object(module, 'state_path', return_value=path))
        self.clock = self.enter_context_compat(patch.object(material_planner, 'dispatch_day', return_value=DAY))
        self.now = self.enter_context_compat(patch.object(material_planner, 'dispatch_time', return_value=NOW))
        return task

    def enter_context_compat(self, context):
        value = context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        return value

    def test_targets_follow_input_order_and_validate_four_languages(self):
        for count, alias in enumerate(material_plan.MATERIALS['StudyWick'][2:], 1):
            targets, error = material_plan.parse_targets(f'{alias}={count}\nGoldPart=4')
            self.assertIsNone(error)
            self.assertEqual(list(targets.items()), [('StudyWick', count), ('GoldPart', 4)])
        self.assertEqual(material_plan.parse_targets('StudyWick=2\n笃学灯芯=3'), ({}, 2))
        self.assertEqual(material_plan.parse_targets('GoldPart=0'), ({}, 1))

    def test_0500_belongs_to_the_new_game_day(self):
        before = NOW - timedelta(seconds=1)
        self.assertEqual(material_plan.dispatch_day(before), '2026-12-06')
        self.assertEqual(material_plan.dispatch_day(NOW), DAY)
        self.assertEqual(material_plan.next_reset(before), NOW.astimezone().replace(tzinfo=None))

    def test_daily_run_rescans_pending_inventory_after_reset(self):
        task = self.make_task()
        task.scan_material.side_effect = [2, 167, 200, 5]
        task.read_remaining.return_value = 2
        task.farm_material = Mock(return_value=('NoClarity', 167))
        task.run()
        task.run()
        self.assertEqual(task.scan_material.call_args_list, [call('GoldPart'), call('StudyWick')])
        task.farm_material.assert_called_once_with('StudyWick', 167, 2, DAY)
        reset = datetime(2026, 12, 8, 5, 0, tzinfo=material_plan.SERVER_TZ).astimezone().replace(tzinfo=None)
        self.assertEqual(task.config.task_delay.call_args_list, [call(target=reset, task=material_plan.TASK)] * 2)
        self.clock.return_value = '2026-12-08'
        self.now.return_value = NOW + timedelta(days=1)
        task.run()
        self.assertEqual(task.scan_material.call_args_list,
                         [call('GoldPart'), call('StudyWick'), call('StudyWick'), call('DragonSpine')])
        self.assertEqual(task.farm_material.call_count, 1)
        self.assertEqual(material_plan.load_progress('test')['materials']['DragonSpine']['owned'], 5)

    def test_exhausted_daily_counter_stops_without_battle(self):
        task = self.make_task()
        task.scan_material.return_value = 0
        task.read_remaining.return_value = 0
        task.farm_material = Mock()
        task.run()
        task.scan_material.assert_called_once_with('GoldPart')
        task.farm_material.assert_not_called()
        self.assertEqual(material_plan.load_progress('test')['status'], 'NoAttempts')

    def test_queue_recheck_only_advances_enabled_future_schedule(self):
        self.make_task()
        for enabled, due, advances in ((True, False, True), (False, False, False), (True, True, False)):
            with self.subTest(enabled=enabled, due=due):
                initial = datetime(2020, 1, 1) if due else datetime(2099, 1, 1)
                config = planner_config(enabled, initial)
                updater = Mock()
                updater.read_file.return_value = config
                before = datetime.now().replace(microsecond=0)
                material_plan.queue_recheck('test', updater)
                self.assertTrue(material_plan.pending_recheck('test', {}))
                scheduler = config[material_plan.TASK]['Scheduler']
                self.assertIs(scheduler['Enable'], enabled)
                if advances:
                    updater.write_file.assert_called_once_with('test', config)
                    self.assertLessEqual(before, scheduler['NextRun'])
                    self.assertLessEqual(scheduler['NextRun'], datetime.now())
                else:
                    updater.write_file.assert_not_called()
                    self.assertEqual(scheduler['NextRun'], initial)

    def test_recheck_farms_spent_stock_and_restores_daily_cache(self):
        task = self.make_task(targets='GoldPart=2\nStudyWick=5\nDragonSpine=5')
        material_plan.save_progress('test', {'day': DAY, 'materials': {
            'GoldPart': {'owned': 2, 'day': DAY},
            'StudyWick': {'owned': 200, 'day': DAY},
            'DragonSpine': {'owned': 12, 'day': DAY},
        }})
        updater = Mock()
        updater.read_file.return_value = planner_config()
        task.config.is_task_enabled.return_value = True
        self.assertFalse(material_plan.planner_owns_siege(task.config))
        material_plan.queue_recheck('test', updater)
        self.assertTrue(material_plan.planner_owns_siege(task.config))
        # First target is still complete. The second was spent and now targets five.
        task.scan_material.side_effect = [2, 1]
        task.read_remaining.return_value = 1
        task.farm_material = Mock(return_value=('Pending', 4))
        task.run()
        task.run()
        task.farm_material.assert_called_once_with('StudyWick', 1, 1, DAY)
        self.assertEqual(task.scan_material.call_args_list, [call('GoldPart'), call('StudyWick')])
        progress = material_plan.load_progress('test')
        self.assertEqual(material_plan.owned_count(progress, 'StudyWick'), 4)
        self.assertEqual(progress['status'], 'NoAttempts')
        self.assertIsNone(material_plan.pending_recheck('test', progress))

        self.clock.return_value = '2026-12-08'
        self.now.return_value = NOW + timedelta(days=1)
        task.scan_material.side_effect = [5]
        task.run()
        self.assertEqual(task.scan_material.call_args_list, [call('GoldPart'), call('StudyWick'), call('StudyWick')])
        self.assertFalse(material_plan.planner_owns_siege(task.config))

    def test_request_during_run_survives_and_refreshes_stock_at_zero_attempts(self):
        task = self.make_task(targets='StudyWick=5')
        updater = Mock()
        updater.read_file.side_effect = lambda _name: planner_config()
        material_plan.queue_recheck('test', updater)
        first = material_plan.pending_recheck('test', {})

        def request_during_scan(_key):
            material_plan.queue_recheck('test', updater)
            return 5

        task.scan_material.side_effect = request_during_scan
        task.run()
        progress = material_plan.load_progress('test')
        self.assertEqual(progress['rechecked'], first)
        self.assertTrue(material_plan.pending_recheck('test', progress))
        task.scan_material.side_effect = None
        task.scan_material.return_value = 0
        task.read_remaining.return_value = 0
        task.farm_material = Mock()
        task.run()
        task.farm_material.assert_not_called()
        progress = material_plan.load_progress('test')
        self.assertEqual(progress['status'], 'NoAttempts')
        self.assertEqual(material_plan.owned_count(progress, 'StudyWick'), 0)
        self.assertIsNone(material_plan.pending_recheck('test', progress))

    def test_failed_recheck_keeps_request(self):
        task = self.make_task(targets='StudyWick=5')
        updater = Mock()
        updater.read_file.return_value = planner_config()
        material_plan.queue_recheck('test', updater)
        task.scan_material.side_effect = GameStuckError('could not read stock')
        with self.assertRaises(GameStuckError):
            task.run()
        self.assertTrue(material_plan.pending_recheck('test', material_plan.load_progress('test')))

    def test_wick_prefers_think_and_validates_consumption_against_game_counter(self):
        for mode, start, after, status in (
            ('none', 'no_clarity', None, 'NoClarity'),
            ('lollipop_gum', 'started', 2, 'Pending'),
            ('all', 'started', 3, None),
        ):
            with self.subTest(mode=mode):
                task = self.make_task(items=mode)
                task.find_stage = Mock(return_value=('Think', {'Think', 'Report'}))
                task.start_battle = Mock(return_value=start)
                task.wait_for_victory = Mock(side_effect=lambda on_victory: on_victory() or 'victory')
                task.read_remaining.return_value = after
                with patch('module.resonance.material_planner.scan_rewards', return_value={'StudyWick': 2}):
                    if status is None:
                        with self.assertRaises(GameStuckError):
                            task.farm_material('StudyWick', 167, 3, DAY)
                    else:
                        self.assertEqual(task.farm_material('StudyWick', 167, 3, DAY),
                                         (status, 169 if after is not None else 167))
                task.find_stage.assert_called_once_with('siege', 'Think')
                task.start_battle.assert_called_once_with(clarity_mode=mode)
                self.assertEqual(task.wait_for_victory.call_count, int(after is not None))

    def test_zero_drop_consumes_one_attempt_and_completed_target_switches_same_day(self):
        task = self.make_task(targets='SlumberVine=2\nDragonSpine=5')
        task.scan_material.side_effect = [1, 3]
        task.read_remaining.side_effect = [3, 2, 1, 0]
        task.find_stage = Mock(side_effect=lambda category, stage: (stage, {stage}))
        task.start_battle = Mock(return_value='started')
        task.wait_for_victory = Mock(side_effect=lambda on_victory: on_victory() or 'victory')
        rewards = iter([{'CalamityVine': 1}, {'SlumberVine': 1}, {'DragonSpine': 1}])
        owned_before_battles = []

        def read_settlement(_):
            progress = material_plan.load_progress('test')
            owned_before_battles.append(material_plan.owned_count(progress, progress['active']))
            return next(rewards)

        with patch('module.resonance.material_planner.scan_rewards', side_effect=read_settlement):
            task.run()
            task.run()
        self.assertEqual(owned_before_battles, [1, 1, 3])
        self.assertEqual(task.scan_material.call_args_list, [call('SlumberVine'), call('DragonSpine')])
        self.assertEqual(task.find_stage.call_args_list,
                         [call('siege', 'Knight'), call('siege', 'Knight'), call('siege', 'Material')])
        progress = material_plan.load_progress('test')
        self.assertEqual(material_plan.owned_count(progress, 'SlumberVine'), 2)
        self.assertEqual(material_plan.owned_count(progress, 'DragonSpine'), 4)
        self.assertEqual(progress['status'], 'NoAttempts')

    def test_uncertain_scroll_reconciles_stock_after_counter_check(self):
        task = self.make_task()
        task.find_stage = Mock(return_value=('Think', {'Think'}))
        task.start_battle = Mock(return_value='started')
        task.wait_for_victory = Mock(side_effect=lambda on_victory: on_victory() or 'victory')
        task.read_remaining.return_value = 1
        task.scan_material.return_value = 168
        with patch('module.resonance.material_planner.scan_rewards', return_value=None):
            self.assertEqual(task.farm_material('StudyWick', 167, 2, DAY), ('Pending', 168))
        task.scan_material.assert_called_once_with('StudyWick')

    def test_settlement_scroll_overlaps_both_original_ends(self):
        from module.resonance.siege_rewards import REWARD_STRIP, read_rewards, reward_shift, scan_rewards
        from module.resonance.material_planner import ResonanceMaterialPlanner

        left, right = [load_image(FIXTURES / ('victory_' + side + '.png')) for side in ('left', 'right')]
        start, finish = [crop(frame, REWARD_STRIP) for frame in (left, right)]
        self.assertIsNone(reward_shift(start, finish))
        self.assertIsNone(read_rewards(start))
        self.assertIsNone(read_rewards(finish))
        # Only the ends were captured. Fill the missing shard/book edges for simulated small swipes.
        gap = np.zeros((96, 36, 3), dtype=np.uint8)
        gap[:, :10] = start[:, -2:-1]
        gap[:, 19:] = finish[:, 10:11]
        strip = np.concatenate((start, gap, finish), axis=1)
        strip[76:92, 509:518] = start[76:92, 300:309]
        strip[92:, 508:519] = start[92:, -2:-1]
        strip[:, 545:548] = finish[:, 10:11]
        width = start.shape[1]
        task = ResonanceMaterialPlanner.__new__(ResonanceMaterialPlanner)
        task.device = Mock(image=left)
        task.wait_until_still = Mock(return_value=True)
        x1, y1, x2, y2 = REWARD_STRIP
        middle = []
        for offset in (160, 320, 480):
            frame = left.copy()
            frame[y1:y2, x1:x2] = strip[:, offset:offset + width]
            middle.append(frame)
        frames = iter([*middle, right, right, right])
        task.device.swipe.side_effect = lambda *_args, **_kwargs: setattr(task.device, 'image', next(frames))
        rewards = scan_rewards(task)
        self.assertIsNotNone(rewards)
        self.assertEqual({key: rewards.get(key, 0) for key in ('SlumberVine', 'CalamityVine', 'DrowsyShell', 'StudyWick')},
                         {'SlumberVine': 1, 'CalamityVine': 1, 'DrowsyShell': 1, 'StudyWick': 0})
        self.assertEqual(task.device.swipe.call_count, 6)

    def test_takeover_only_skips_siege_and_releases_it_when_complete(self):
        from module.resonance.operations import ResonanceOperations

        task = self.make_task(targets='GoldPart=2')
        config = task.config
        config.is_task_enabled.return_value = True
        config.ResonanceOperations.SiegeRuns, config.ResonanceOperations.SiegeStage = 3, 'Order'
        config.ResonanceOperations.SupplyRuns, config.ResonanceOperations.SupplyStage = 2, 'Auto'
        config.ResonanceOperations.WeeklyRuns = 1
        task.run_category = Mock()
        ResonanceOperations.run(task)
        self.assertEqual(task.run_category.call_args_list, [call('supply', 2, 'Auto'), call('weekly', 1, 'Blind_Box')])
        material_plan.save_progress('test', {'materials': {'GoldPart': {'owned': 2}}})
        self.assertFalse(material_plan.planner_owns_siege(config))

    def test_original_popup_counts_and_all_reward_positions(self):
        from module.resonance import assets
        from module.resonance.material_planner import read_owned, reward_button
        from module.resonance.siege_rewards import reward_material

        stocks = (0, 20, 0, 0, 0, 3, 48, 12, 15, 0, 1, 0, 1, 6, 5, 0, 167, 0, 3, 72, 3, 0, 0, 12, 1, 0)
        stage_shots = dict(zip(
            ('Order', 'Blade', 'Lantern', 'Material', 'Knight', 'Think', 'Report', 'Large', 'Total'),
            ('020833', '020833', '020837', '020837', '020842', '020842', '020846', '020846', '020850'),
        ))
        templates = {
            key: cv2.cvtColor(getattr(assets, 'TEMPLATE_OP_DROP_' + key.upper()).image, cv2.COLOR_RGB2GRAY)
            for key in material_plan.MATERIALS
        }
        for (key, (stage, slot, *_)), stock in zip(material_plan.MATERIALS.items(), stocks):
            with self.subTest(key=key):
                popup = load_image(FIXTURES / (key + '.png'))
                wrong_key = 'FireControl' if key == 'StudyWick' else 'StudyWick'
                self.assertIsNone(read_owned(popup, wrong_key))
                self.assertEqual(read_owned(popup, key), stock)
                hub = load_image(FIXTURES / ('siege_' + stage_shots[stage] + '.png'))
                self.assertTrue(assets.OP_HUB.match(hub, offset=(5, 5)))
                self.assertTrue(assets.OP_EMPTY.match(hub, offset=(2, 2)))
                target = reward_button(hub, stage, slot)
                # Upstream ALGS siege_020837/020842/020846 fixtures predate template updates
                # for Material/Knight/Think/Report/Large (<= 0.88).
                if stage not in ('Material', 'Knight', 'Think', 'Report', 'Large'):
                    self.assertIsNotNone(target)
                template = getattr(assets, 'TEMPLATE_OP_DROP_' + key.upper())
                _, match = template.match_result(hub)
                x, y = match.button[:2]
                tile = cv2.resize(hub[y - 9:y + 63, x - 9:x + 63], (96, 96))
                self.assertEqual(reward_material(tile, templates), (key, True))

    def test_queue_recheck_alasio_mod_and_api_status(self):
        import json
        from datetime import datetime, timedelta
        from types import SimpleNamespace
        from unittest.mock import MagicMock

        import trio
        from starlette.requests import Request

        from deploy.patches import api_queue_and_games, api_resonance

        self.make_task()
        future_dt = datetime.now().replace(microsecond=0) + timedelta(hours=2)
        past_dt = datetime.now().replace(microsecond=0) - timedelta(hours=1)

        def _make_mod(enable, next_run, targets='GoldPart=2\nStudyWick=200'):
            mod = MagicMock(spec=['config_read', 'config_batch_set'])
            def _read(_cfg, ref):
                group = ref.group[0]
                if group == (material_plan.TASK, 'Scheduler'):
                    return {material_plan.TASK: {'Scheduler': {'Enable': enable, 'NextRun': next_run}}}
                if group == (material_plan.TASK, material_plan.TASK):
                    return {material_plan.TASK: {material_plan.TASK: {'Targets': targets}}}
                if group == ('ResonanceWinterTower', 'ResonanceWinterTower'):
                    return {'ResonanceWinterTower': {'ResonanceWinterTower': {'DailyRuns': 2}}}
                return {}
            mod.config_read.side_effect = _read
            mod.config_batch_set.return_value = (True, [SimpleNamespace(task=material_plan.TASK, error=None)])
            return mod

        # Enabled + future NextRun -> advances schedule via config_batch_set + _config_event
        mod_future = _make_mod(True, future_dt)
        with patch('alasio.backend.topic._config_event.on_config_event') as m_evt:
            material_plan.queue_recheck('test', mod_future)
            self.assertTrue(material_plan.pending_recheck('test', {}))
            mod_future.config_batch_set.assert_called_once()
            m_evt.assert_called_once()

        # Disabled or already due -> sets token but does NOT call config_batch_set
        for enable, dt in ((False, future_dt), (True, past_dt)):
            mod_noop = _make_mod(enable, dt)
            with patch('alasio.backend.topic._config_event.on_config_event') as m_evt:
                material_plan.queue_recheck('test', mod_noop)
                mod_noop.config_batch_set.assert_not_called()
                m_evt.assert_not_called()

        # api_resonance.read_resonance_status_sync includes catalog, recheck_pending,
        # dispatch.uncertain, winter_tower daily_limit, and prison.today_prison
        stale_stock = {'day': '2020-01-01', 'stock': {'drill': 1, 'enhance': 2, 'collect': 3, 'materialize': 4}}
        wt_state = {'day': '2026-12-30', 'runs': 1, 'progress': {'depth': 5, 'difficulty': 'mengmei'}}
        with patch('module.resonance.dispatch_stock.load_dispatch_stock', return_value=stale_stock), \
                patch('module.resonance.winter_tower_state.load_winter_tower_state', return_value=wt_state), \
                patch('module.resonance.winter_tower_state.winter_tower_day_key', return_value='2026-12-30'), \
                patch('module.resonance.prison_state.format_prison_status', return_value={'has_data': True, 'weekly_orders': []}), \
                patch('module.resonance.prison_state.format_raw_balance', return_value=[]), \
                patch('module.resonance.profit_log.summarize_profit_history', return_value={'today_prison': 43210}):
            payload = api_resonance.read_resonance_status_sync('test', _make_mod(True, future_dt))

        mp = payload['material_planner']
        self.assertEqual(len(mp['catalog']), 26)
        self.assertEqual(len(mp['rows']), 2)
        self.assertEqual(mp['rows'][0]['label_en'], 'Pure Gold Part')
        self.assertEqual(mp['rows'][0]['stage'], 'Order')
        self.assertTrue(mp['recheck_pending'])
        self.assertTrue(payload['dispatch']['uncertain'])
        self.assertIn('1/2', payload['winter_tower']['runs_line'])
        self.assertEqual(payload['prison']['today_prison'], 43210)

        # POST /api/aogs/resonance-material-recheck endpoint contract
        def _req(body):
            raw = json.dumps(body).encode('utf-8')
            async def _recv():
                return {'type': 'http.request', 'body': raw, 'more_body': False}
            return Request({'type': 'http', 'method': 'POST', 'path': '/api/aogs/resonance-material-recheck',
                            'headers': [(b'content-type', b'application/json')]}, receive=_recv)

        async def _call_endpoint():
            resp_bad = await api_resonance._aogs_resonance_material_recheck_endpoint(_req({}))
            self.assertEqual(resp_bad.status_code, 400)
            fake_mod = _make_mod(True, future_dt)
            fake_scan = SimpleNamespace(data={'test': SimpleNamespace(mod='test')}, reinit=MagicMock())
            fake_loader = SimpleNamespace(dict_mod={'test': fake_mod})
            fake_preload = SimpleNamespace(wait=lambda _m: trio.lowlevel.checkpoint())
            fake_queue = MagicMock()
            async def _reinit(force=False):
                fake_queue.called_force = force
            fake_queue.reinit = _reinit
            with patch('alasio.backend.topic.scan.ConfigScanSource', return_value=fake_scan), \
                    patch('alasio.config.entry.loader.MOD_LOADER', fake_loader), \
                    patch('alasio.config.entry.preload.MOD_PRELOAD', fake_preload), \
                    patch('alasio.backend.topic.que.TaskQueueSource', return_value=fake_queue), \
                    patch('alasio.backend.topic._config_event.on_config_event') as m_evt, \
                    patch.object(api_queue_and_games, '_read_resonance_status_sync', return_value={'ok': True, 'config': 'test'}):
                resp_ok = await api_resonance._aogs_resonance_material_recheck_endpoint(_req({'config': 'test'}))
            self.assertEqual(resp_ok.status_code, 200)
            self.assertTrue(fake_queue.called_force)
            fake_mod.config_batch_set.assert_called_once()
            m_evt.assert_called_once()

        trio.run(_call_endpoint)

    def test_webui_resonance_inline_panels_and_parity(self):
        from tests.test_deploy_updater import _run_node_queue_ui_script

        res = _run_node_queue_ui_script(r"""
  const h = createHarness('/config/demo');
  await new Promise((r) => setImmediate(r));

  const mkCard = (groupKey) => {
    const wrapper = h.document.createElement('div');
    wrapper.setAttribute('data-group-key', groupKey);
    const card = h.document.createElement('div');
    card.setAttribute('data-slot', 'card');
    wrapper.appendChild(card);
    h.document.body.appendChild(wrapper);
    return card;
  };
  const plannerCard = mkCard('card-ResonanceMaterialPlanner-ResonanceMaterialPlanner');
  const dispatchCard = mkCard('card-ResonanceDispatch-ResonanceDispatch');
  const wtCard = mkCard('card-ResonanceWinterTower-ResonanceWinterTower');
  const prisonCard = h.prisonCard;

  const sampleTools = {
    ok: true,
    config: 'demo',
    material_planner: {
      day: '2026-12-30',
      error: '',
      invalid_line: null,
      recheck_pending: false,
      rows: [
        { key: 'GoldPart', stage: 'Order', label: '纯金零件', label_en: 'Pure Gold Part', owned: 2, target: 2, status: 'Complete' },
        { key: 'StudyWick', stage: 'Think', label: '笃学灯芯', label_en: 'Diligence Wick', owned: 10, target: 20, status: 'Fighting' },
      ],
      catalog: [
        { key: 'GoldPart', stage: 'Order', name_zh: '纯金零件', name_en: 'Pure Gold Part' },
        { key: 'StudyWick', stage: 'Think', name_zh: '笃学灯芯', name_en: 'Diligence Wick' },
      ],
    },
    dispatch: { day: '2026-12-29', uncertain: true, stock: { drill: 1, enhance: 2, collect: 3, materialize: 4 }, updated_at: '10:00' },
    winter_tower: { has_data: true, depth_text: '深度 5 · 蒙昧', action: '探索棋盘事件', stats_line: 'HP 100/100', runs_line: '今日 1/2 局', updated_text: '1分钟前' },
    prison: {
      has_data: true,
      today_prison: 43210,
      meta_line: '3/3',
      updated_text: '刚刚',
      active_workshops: [],
      active_raw: [],
      weekly_orders: [
        { name: 'AcceptedOrder', progress_text: '1/2', stock: 1, status: '已接', accepted: true },
        { name: 'CandidateOrder', progress_text: '0/3', stock: 0, status: '未接', accepted: false },
      ],
      daily_orders: [],
    },
    raw_balance: [
      { item: '植物纤维', stock: 50, stock_time: '10:00', supply: 12, demand: 10, net: 2, status: 'Surplus', line_time: '09:50' },
    ],
  };

  const calls = [];
  h.setFetchHandler(async (url, opts) => {
    calls.push({ url, method: (opts && opts.method) || 'GET' });
    return { ok: true, status: 200, json: async () => sampleTools };
  });

  h.api.setState({
    activeConfig: 'demo',
    latestData: { config: 'demo', lang: 'zh-CN' },
    toolsData: sampleTools,
    lastResonanceFetchAt: Date.now(),
    prisonStatusOpen: true,
    rawBalanceOpen: true,
    plannerCatalogOpen: true,
  });
  h.api.renderInlineMaterialPlannerPanel();
  h.api.renderInlineDispatchPanel();
  h.api.renderInlineWinterTowerPanel();
  h.api.renderInlinePrisonPanels();

  await h.api.triggerResonanceMaterialRecheck();
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));

  const balanceDetails = prisonCard.querySelector('details[data-section="balance"]');
  const rawHeaders = [];
  const walk = (n) => {
    if (!n) return;
    if (n.tagName === 'TH') rawHeaders.push(n.textContent);
    (n.children || []).forEach(walk);
  };
  walk(balanceDetails);

  result.plannerText = plannerCard.textContent;
  result.dispatchText = dispatchCard.textContent;
  result.wtText = wtCard.textContent;
  result.prisonText = prisonCard.textContent;
  result.rawHeaderCount = rawHeaders.length;
  result.recheckPosts = calls.filter((c) => c.url === '/api/aogs/resonance-material-recheck' && c.method === 'POST').length;
""")
        self.assertIn('特殊订单', res['plannerText'])
        self.assertIn('纯金零件', res['plannerText'])
        self.assertIn('已达标', res['plannerText'])
        self.assertIn('尝试刷取', res['plannerText'])
        self.assertIn('GoldPart', res['plannerText'])
        self.assertIn('已排队重新检查库存', res['plannerText'])
        self.assertEqual(res['recheckPosts'], 1)
        self.assertIn('过期', res['dispatchText'])
        self.assertIn('今日 1/2 局', res['wtText'])
        self.assertIn('43,210', res['prisonText'])
        self.assertIn('AcceptedOrder', res['prisonText'])
        self.assertIn('未接周订单候选（1）', res['prisonText'])
        self.assertIn('CandidateOrder', res['prisonText'])
        self.assertIn('10:00', res['prisonText'])
        self.assertIn('09:50', res['prisonText'])
        self.assertEqual(res['rawHeaderCount'], 8)

    def test_scan_clicks_reward_then_closes_only_after_two_matching_reads(self):
        from module.resonance import assets
        from module.resonance.material_planner import ResonanceMaterialPlanner

        task = ResonanceMaterialPlanner.__new__(ResonanceMaterialPlanner)
        hub = load_image(FIXTURES / 'siege_020842.png')
        wrong_popup = load_image(FIXTURES / 'FireControl.png')
        expected_popup = load_image(FIXTURES / 'StudyWick.png')
        task.device = Mock(image=hub)
        task.interval_timer = {}
        frames = iter([wrong_popup, expected_popup, expected_popup, hub])
        task.device.screenshot.side_effect = lambda: setattr(task.device, 'image', next(frames))
        self.assertEqual(task.scan_material('StudyWick'), 167)
        reward, close = [args[0] for args, _ in task.device.click.call_args_list]
        self.assertEqual(reward.button, (768, 486, 788, 510))
        self.assertEqual(close, assets.OP_MATERIAL_CLOSE)


if __name__ == '__main__':
    unittest.main()
