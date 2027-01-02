import json
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

from module.config import server


def _sample_prices():
    """Return synthetic prices where 阿妮塔发射中心->岚心城 is best, 修格里城->阿妮塔发射中心 is profitable."""
    from module.resonance.columba import load_columba_data

    data = load_columba_data()
    prod_city = {p['name']: p for p in data['products']}
    prices = {}
    # Main best leg: 阿妮塔发射中心 -> 岚心城
    anita_prod = next(p['name'] for p in data['products_by_city']['阿妮塔发射中心'] if p.get('type') != 'Craft')
    prices[anita_prod] = {
        'buy': {'阿妮塔发射中心': {'price': 500, 'variation': 80, 'trend': 'down', 'time': 0}},
        'sell': {'岚心城': {'price': 4500, 'variation': 150, 'trend': 'up', 'time': 0}},
    }
    # Repositioning leg: 修格里城 -> 阿妮塔发射中心
    shug_prod = next(p['name'] for p in data['products_by_city']['修格里城'] if p.get('type') != 'Craft')
    prices[shug_prod] = {
        'buy': {'修格里城': {'price': 400, 'variation': 90, 'trend': 'down', 'time': 0}},
        'sell': {'阿妮塔发射中心': {'price': 1500, 'variation': 120, 'trend': 'up', 'time': 0}},
    }
    # Ensure base price > 0 sanity
    assert prod_city[anita_prod]['buyPrices']['阿妮塔发射中心'] > 0
    return prices


class TestResonanceCaravan(unittest.TestCase):
    def test_prison_stops_dispatch_from_outer_station_then_admit_at_base(self):
        from module.resonance.caravan import PRISON_CITY, ResonanceCaravan, ResonancePrison

        task = ResonanceCaravan.__new__(ResonanceCaravan)
        options = {'Admit': True, 'TransportPrisoners': True, 'PrisonerFilter': 'blue'}
        task.config = SimpleNamespace(
            cross_get=lambda t, g, a, d=None: options.get(a, d) if (t, g) == ('ResonancePrison', 'ResonancePrison') else d,
        )
        task.device = SimpleNamespace(image=None)
        task.get_current_city = Mock(side_effect=['七号自由港', PRISON_CITY])
        task.travel_to = Mock()
        prison = ResonancePrison.__new__(ResonancePrison)
        prison.config = SimpleNamespace()
        events = Mock()
        for name in ('goto_prison', 'open_transfer_center', 'read_transfer_routes', 'release_common_prisoners',
                     'transport_prisoners_from_city', 'admit_local_prisoners', 'ui_goto_main'):
            setattr(prison, name, getattr(events, name))
        events.read_transfer_routes.return_value = ({}, True)
        events.release_common_prisoners.return_value = 0
        events.transport_prisoners_from_city.return_value = True
        state = {'bought_city': '修格里城', 'target_city': PRISON_CITY}
        with patch('module.resonance.caravan.ResonancePrison', return_value=prison):
            with patch('module.resonance.caravan.RESIDENTS.ocr', return_value='130/132'):
                self.assertEqual(task._travel_transit(
                    '修格里城', state, ['七号自由港', PRISON_CITY], False, 'ut', {}, 'none', False,
                ), PRISON_CITY)
        self.assertEqual(events.mock_calls, [
            call.goto_prison(), call.open_transfer_center(), call.read_transfer_routes(),
            call.release_common_prisoners(retry_minutes=None),
            call.transport_prisoners_from_city('七号自由港', (130, 132), True), call.ui_goto_main(),
            call.goto_prison(), call.admit_local_prisoners((130, 132)), call.ui_goto_main(),
        ])
        self.assertEqual(state, {'bought_city': '修格里城', 'target_city': PRISON_CITY})
        options.update(Admit=False, TransportPrisoners=False)
        task._service_prison_stop('七号自由港')
        task._service_prison_stop(PRISON_CITY)
        self.assertEqual(task.get_current_city.call_count, 2)

    def test_prison_stops_share_only_confirmed_empty_cities_with_standalone_task(self):
        from module.resonance.caravan import ResonanceCaravan, ResonancePrison
        from module.resonance.prison_state import load_prison_state

        task = ResonanceCaravan.__new__(ResonanceCaravan)
        prison_opts = {'TransportPrisoners': True, 'PrisonerFilter': 'none'}
        task.config = SimpleNamespace(
            config_name='caravan',
            cross_get=lambda t, g, a, d=None: prison_opts.get(a, d) if (t, g) == ('ResonancePrison', 'ResonancePrison') else d,
        )
        task.device = SimpleNamespace(image=None)
        task.get_current_city = Mock(side_effect=['岚心城', '岚心城', '海角城', '海角城'])
        prison = ResonancePrison.__new__(ResonancePrison)
        prison.config = task.config
        prison.goto_prison = Mock(return_value=True)
        prison.ui_goto_main = Mock()
        prison.open_transfer_center = Mock(return_value=True)
        prison.read_transfer_routes = Mock(return_value=({}, True))
        prison.release_common_prisoners = Mock()
        prison.transport_prisoners_from_city = Mock(side_effect=[False, None, True])
        with tempfile.TemporaryDirectory() as root, \
                patch('module.resonance.prison_state.prison_state_path', return_value=Path(root) / 'ledger.json'), \
                patch('module.resonance.caravan.ResonancePrison', return_value=prison), \
                patch('module.resonance.caravan.RESIDENTS.ocr', return_value='110/132'):
            for city in ('岚心城', '岚心城', '海角城', '海角城'):
                task._service_prison_stop(city)
            self.assertEqual(prison.goto_prison.call_count, 3)
            prison.release_common_prisoners.assert_not_called()
            self.assertEqual(set(load_prison_state('caravan')['prisoner_transfer_empty_until']), {'岚心城'})
            standalone = ResonancePrison.__new__(ResonancePrison)
            standalone.config = SimpleNamespace(config_name='caravan', ResonancePrison=SimpleNamespace(PrisonerFilter='blue'))
            standalone.load_prison_ledger()
            standalone.open_transfer_center = Mock()
            standalone._run_transfer_center('岚心城', (110, 132), False, False, 'none')
            standalone.open_transfer_center.assert_not_called()

    def test_prison_stops_skip_prisoner_actions_when_live_count_is_full(self):
        from module.resonance.caravan import PRISON_CITY, ResonanceCaravan

        task = ResonanceCaravan.__new__(ResonanceCaravan)
        task.config = SimpleNamespace(cross_get=Mock(return_value=True))
        task.device = SimpleNamespace(image=None)
        for city in ('七号自由港', PRISON_CITY):
            with self.subTest(city=city):
                task.get_current_city = Mock(return_value=city)
                prison = Mock()
                prison.prisoner_transfer_on_cooldown.return_value = False
                with patch('module.resonance.caravan.ResonancePrison', return_value=prison), \
                        patch('module.resonance.caravan.RESIDENTS.ocr', return_value='132/132'):
                    task._service_prison_stop(city)
                prison.goto_prison.assert_called_once()
                prison.ui_goto_main.assert_called_once()
                prison.open_transfer_center.assert_not_called()
                prison.admit_local_prisoners.assert_not_called()

    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')
        state_dir = tempfile.TemporaryDirectory()
        self.addCleanup(state_dir.cleanup)
        trade_state_patcher = patch('module.resonance.trade_state.TRADE_STATE_PATH',
                                    os.path.join(state_dir.name, 'trade.json'))
        trade_state_patcher.start()
        self.addCleanup(trade_state_patcher.stop)
        patcher = patch('module.resonance.caravan.save_market_status')
        self.mock_save_market_status = patcher.start()
        self.addCleanup(patcher.stop)
        planned_patcher = patch('module.resonance.caravan.update_market_planned_leg')
        self.mock_update_market_planned_leg = planned_patcher.start()
        self.addCleanup(planned_patcher.stop)
        profit_patcher = patch('module.resonance.caravan.record_trade_profit')
        self.mock_record_trade_profit = profit_patcher.start()
        self.addCleanup(profit_patcher.stop)
        restock_patcher = patch('module.resonance.caravan.record_restock_usage')
        restock_patcher.start()
        self.addCleanup(restock_patcher.stop)
        live_fatigue_patcher = patch('module.resonance.caravan.record_live_fatigue')
        self.mock_record_live_fatigue = live_fatigue_patcher.start()
        self.addCleanup(live_fatigue_patcher.stop)
        clear_fatigue_patcher = patch('module.resonance.caravan.clear_fatigue_snapshot')
        self.mock_clear_fatigue_snapshot = clear_fatigue_patcher.start()
        self.addCleanup(clear_fatigue_patcher.stop)
        hist_patcher = patch('module.resonance.caravan.record_market_history', return_value=[])
        self.mock_record_market_history = hist_patcher.start()
        self.addCleanup(hist_patcher.stop)
        bento_done_patcher = patch('module.resonance.caravan.is_bento_done_for_slot', return_value=True)
        self.mock_is_bento_done = bento_done_patcher.start()
        self.addCleanup(bento_done_patcher.stop)
        mark_bento_patcher = patch('module.resonance.caravan.mark_bento_done')
        self.mock_mark_bento_done = mark_bento_patcher.start()
        self.addCleanup(mark_bento_patcher.stop)

    def test_committed_leg_retains_failure_reason_through_restart_and_sale(self):
        from module.exception import GameStuckError
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.trade_state import load_trade_state

        for message, reason in (
            ('Resonance exchange hub did not open after 3 MAP_EXCHANGE clicks', 'exchange_open_failed'),
            ('Resonance train did not arrive at 岚心城', 'timeout'),
        ):
            with self.subTest(reason=reason), tempfile.TemporaryDirectory() as tmp:
                task = ResonanceCaravan.__new__(ResonanceCaravan)
                task.config = SimpleNamespace(config_name='TEST')
                task._trade_state_file = Mock(return_value=os.path.join(tmp, 'trade.json'))
                task._last_restock_used = 2
                task._last_buy_fatigue = (100, 900)
                task.sell_all = Mock(return_value=True)
                task.observe_trade_fatigue = Mock(return_value=(200, 900))
                plan = {'to_city': '岚心城', 'leg': {'profit': 1000, 'restock': 2}}

                def fail_after_buy(state):
                    task._finish_bought_leg('海角城', plan, state, 0, False, 0, 'smart_cycle', 'TEST')
                    raise GameStuckError(message)

                task._run_trading = fail_after_buy
                with patch('module.resonance.caravan.passenger_state', return_value={}):
                    with self.assertRaises(GameStuckError):
                        task.run()
                    pending = load_trade_state(task._trade_state_file())
                    self.assertEqual(pending['leg']['reasons'], [reason])
                    self.assertIn(message, pending['leg']['error'])
                    task._run_trading = lambda state: task._sell_and_record_profit('岚心城', state)
                    with patch('module.resonance.caravan.read_sell_profit', return_value=800):
                        task.run()
                sale = self.mock_record_trade_profit.call_args[1]
                self.assertEqual(sale['restock_used'], 2)
                self.assertEqual(sale['leg']['status'], 'abnormal')
                self.assertEqual(sale['leg']['reasons'], [reason, 'resumed'])
                self.assertEqual(sale['leg']['expected_profit'], 1000)
                self.assertNotIn('fatigue_used', sale['leg'])
                task.observe_trade_fatigue.assert_not_called()

    def test_direct_sale_observes_fatigue_and_diverted_sale_is_tagged(self):
        from module.resonance.caravan import ResonanceCaravan

        task = ResonanceCaravan.__new__(ResonanceCaravan)
        task.config = SimpleNamespace(config_name='TEST')
        task.sell_all = Mock(return_value=True)
        task._last_sell_image = object()
        task.observe_trade_fatigue = Mock(return_value=(201, 900))
        state = {'bought_city': '海角城', 'target_city': '岚心城', 'restock_used': 2,
                 'leg': {'fatigue_before': [100, 900], 'route_mode': 'smart_cycle', 'expected_profit': 900}}
        with patch('module.resonance.caravan.read_sell_profit', return_value=1000):
            self.assertTrue(task._sell_and_record_profit('岚心城', state))
            normal_leg = self.mock_record_trade_profit.call_args[1]['leg']
            self.assertEqual(normal_leg, {'status': 'normal', 'reasons': [], 'planned_to_city': '岚心城',
                                          'route_mode': 'smart_cycle', 'expected_profit': 900,
                                          'fatigue_used': 101, 'fatigue_source': 'counter_delta'})
            task.observe_trade_fatigue.reset_mock()
            self.assertTrue(task._sell_and_record_profit('汇流塔', state))
            abnormal_leg = self.mock_record_trade_profit.call_args[1]['leg']
            self.assertEqual(abnormal_leg['status'], 'abnormal')
            self.assertEqual(abnormal_leg['reasons'], ['diverted_unload'])
            self.assertEqual(abnormal_leg['planned_to_city'], '岚心城')
            self.assertNotIn('fatigue_used', abnormal_leg)
            task.observe_trade_fatigue.assert_not_called()

    def test_diverted_split_unload_records_restock_once_without_unknown_count(self):
        from datetime import datetime
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.profit_log import (
            load_profit_days, record_restock_usage as real_record_restock,
            record_trade_profit as real_record_profit, summarize_profit_history,
        )
        from module.resonance.trade_state import load_trade_state, save_trade_state

        now = datetime(2026, 12, 10, 14, 0)
        for first_profit in (500, None):
            with self.subTest(first_profit=first_profit), tempfile.TemporaryDirectory() as tmp:
                state_path = os.path.join(tmp, 'trade.json')
                profit_path = os.path.join(tmp, 'profit.json')
                save_trade_state('海角城', '岚心城', expected_profit=1000, restock_used=2, path=state_path)
                state = load_trade_state(state_path)

                task = ResonanceCaravan.__new__(ResonanceCaravan)
                task.config = SimpleNamespace(
                    config_name='TEST',
                    ResonanceTrade=SimpleNamespace(RaisePercent=20, RouteMode='smart_cycle'),
                )
                task._trade_state_file = Mock(return_value=state_path)
                task._last_sell_image = object()
                task.observe_trade_fatigue = Mock(return_value=(180, 900))
                task.get_current_city = Mock(side_effect=['阿妮塔发射中心', '岚心城'])
                task.sell_all = Mock(return_value=True)
                task.formation_overview = Mock(side_effect=[
                    ((36400, 39060), (0, 64), (10, 800)),
                    ((36400, 39060), (0, 64), (0, 800)),
                ])

                with patch('module.resonance.caravan.record_trade_profit',
                           side_effect=lambda *a, **kw: real_record_profit(*a, path=profit_path, now=now, **kw)), \
                        patch('module.resonance.caravan.record_restock_usage',
                              side_effect=lambda *a, **kw: real_record_restock(*a, path=profit_path, now=now, **kw)), \
                        patch('module.resonance.caravan.read_sell_profit', side_effect=[first_profit, 400]):
                    self.assertTrue(task._sell_formation_cargo(state))
                    reloaded = load_trade_state(state_path)
                    self.assertEqual(reloaded['restock_used'], 0)
                    self.assertIn('diverted_unload', reloaded['leg']['reasons'])

                    self.assertTrue(task._sell_formation_cargo(reloaded))

                self.assertFalse(os.path.exists(state_path))
                row = summarize_profit_history('TEST', path=profit_path, now=now)['daily_rows'][0]
                self.assertEqual(row['caravan_restock']['total'], 2)
                self.assertEqual(row['caravan_restock']['unknown_count'], 0)
                day_entry = load_profit_days('TEST', path=profit_path)[row['date']]
                trades = day_entry['trades']
                self.assertEqual(trades[-1]['restock_used'], 0)
                self.assertEqual(trades[-1]['leg']['status'], 'abnormal')
                self.assertIn('diverted_unload', trades[-1]['leg']['reasons'])
                if first_profit is None:
                    self.assertEqual(len(trades), 1)
                    self.assertEqual([ev['used'] for ev in day_entry['restock_events']], [2])
                else:
                    self.assertEqual(len(trades), 2)
                    self.assertEqual(trades[0]['restock_used'], 2)

    def test_empty_formation_unload_flushes_unrecorded_restock_before_clearing(self):
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.trade_state import load_trade_state, save_trade_state

        with tempfile.TemporaryDirectory() as tmp:
            state_path = os.path.join(tmp, 'trade.json')
            save_trade_state('海角城', '岚心城', expected_profit=1000, restock_used=2, path=state_path)
            state = load_trade_state(state_path)

            task = ResonanceCaravan.__new__(ResonanceCaravan)
            task.config = SimpleNamespace(
                config_name='TEST',
                ResonanceTrade=SimpleNamespace(RaisePercent=20, RouteMode='auto'),
            )
            task._trade_state_file = Mock(return_value=state_path)
            task.get_current_city = Mock(return_value='阿妮塔发射中心')
            task.sell_all = Mock(return_value=False)
            task.formation_overview = Mock(return_value=((36400, 39060), (0, 64), (0, 800)))

            with patch('module.resonance.caravan.record_restock_usage') as record_usage:
                self.assertTrue(task._sell_formation_cargo(state))

            record_usage.assert_called_once_with('TEST', 2, from_city='海角城', to_city='阿妮塔发射中心')
            self.assertFalse(os.path.exists(state_path))
            self.assertEqual(state, {})

    def test_passenger_recovery_preserves_loaded_freight_destination(self):
        from module.resonance.caravan import ResonanceCaravan

        task = ResonanceCaravan.__new__(ResonanceCaravan)
        task._passenger = {'leg': 0, 'origin': '岚心城', 'target': '汇流塔', 'ready': True}
        task.formation_overview = Mock(return_value=((34500, 39060), (192, 192), (300, 839)))
        task.recruit_passengers = Mock()
        task.ui_goto_main = Mock()
        task._resume_pending_transit = Mock(return_value=('汇流塔', True))
        task._verify_transit_arrival = Mock(return_value='汇流塔')
        task._finish_passenger_leg = Mock()
        state = {'bought_city': '岚心城', 'target_city': '汇流塔', 'expected_profit': 10000}
        actual = task._resume_passenger_leg('岚心城', state, False, 'none', False, {}, {})
        self.assertEqual(actual, ('汇流塔', True))
        task.recruit_passengers.assert_not_called()
        self.assertIs(task._resume_pending_transit.call_args[0][1], state)
        task._verify_transit_arrival.assert_called_once_with('汇流塔')
        task._finish_passenger_leg.assert_called_once_with('汇流塔', state)

    def test_passenger_recovery_defers_empty_or_unfinished_departure(self):
        from module.resonance.caravan import ResonanceCaravan

        for city, passengers, ready in (('岚心城', 0, False), ('岚心城', 0, True),
                                        ('岚心城', 12, False), ('汇流塔', 0, False)):
            with self.subTest(city=city, passengers=passengers, ready=ready):
                task = ResonanceCaravan.__new__(ResonanceCaravan)
                journal = task._passenger = {
                    'leg': 1, 'first_origin': '海角城', 'origin': '岚心城', 'target': '汇流塔',
                    'ready': ready, 'formation': {'slot': 5},
                }
                task.config = Mock()
                task.formation_overview = Mock(return_value=(None, (passengers, 192), None))
                task.recruit_passengers = Mock(return_value=False)
                task.restore_passenger_formation = Mock()
                task.save_passenger = Mock()
                task.ui_goto_main = Mock()
                task._resume_pending_transit = Mock()
                freight = {'bought_city': '岚心城', 'target_city': '汇流塔'}
                result = task._resume_passenger_leg(city, freight, False, 'none', False, {}, {})
                self.assertEqual(journal['leg'], 1)
                self.assertEqual(journal['first_origin'], '海角城')
                self.assertEqual(freight['target_city'], '汇流塔')
                self.assertEqual(task.recruit_passengers.call_count, int(city == '岚心城' and not ready))
                task._resume_pending_transit.assert_not_called()
                if passengers:
                    self.assertEqual(result, (None, False))
                    self.assertEqual(journal['target'], '汇流塔')
                    task.config.task_delay.assert_called_once_with(minute=30)
                    task.restore_passenger_formation.assert_not_called()
                else:
                    self.assertEqual(result, (city, False))
                    self.assertNotIn('target', journal)
                    self.assertTrue(task._passenger_unavailable)
                    task.restore_passenger_formation.assert_called_once_with(journal, freight)

    def test_restart_passenger_via_wilderness_settles_freight_before_second_leg(self):
        from module.resonance.caravan import ResonanceCaravan, load_trade_state
        from module.resonance.columba import PRESTIGE_CITIES
        from module.resonance.fatigue import server_day_key

        for first_dock in ('荒原站', '汇流塔'):
            with self.subTest(first_dock=first_dock), tempfile.TemporaryDirectory() as directory:
                task = self._wilderness_caravan()
                task.config.ResonanceTrade.Passenger = True
                task.config.ResonanceTrade.RouteMode = 'smart_cycle'
                task.config.ResonanceTrade.ExcludedCities = '武林源'
                task.config.cross_get = lambda task_name, group, arg, default=None: False
                task.device = Mock()
                task.appear = Mock(return_value=False)
                task.ui_any_page_appear = Mock(return_value=False)
                task.ui_ensure = Mock()
                task.wait_until_docked = Mock()
                task.ensure_profile = Mock()
                task._trade_state_file = Mock(return_value=os.path.join(directory, 'trade.json'))
                journal = dict(day=server_day_key(), leg=0, origin='岚心城', target='汇流塔',
                               via=True, ad_done=True, ready=True, formation={'seat_limit': 64, 'cargo_limit': 955})
                state = dict(bought_city='岚心城', target_city='汇流塔', via_wilderness=True,
                             wilderness_done=True, sell_raise_target=20, negotiate_sell=True,
                             expected_profit=1311220, restock_used=1)
                task._persist_transit_state(state)
                events = []
                city = [first_dock]

                def travel(destination, **kwargs):
                    events.append(('travel', destination))
                    city[0] = destination

                def recruit(checkpoint):
                    events.append(('recruit', checkpoint['origin'], checkpoint['target']))
                    return True

                def sell(raise_target=0):
                    events.append(('sell', city[0], raise_target))
                    return city[0] == '汇流塔'

                task.get_current_city = Mock(side_effect=lambda: city[0])
                task.travel_to = Mock(side_effect=travel)
                task.recruit_passengers = Mock(side_effect=recruit)
                task.sell_all = Mock(side_effect=sell)
                task._sell_private_warehouse_at = Mock(return_value=False)
                task.save_passenger = Mock()
                def mount(checkpoint, _):
                    checkpoint['formation'] = {'seat_limit': 64, 'cargo_limit': 955}
                    return 0, 815

                task.mount_passenger_formation = Mock(side_effect=mount)
                task.restore_passenger_formation = Mock(side_effect=lambda checkpoint, _: checkpoint.pop('formation'))
                loads = [
                    ((35600, 39060), (0, 192), (935, 815)),
                    ((35600, 39060), (192, 192), (0, 815)),
                    ((35600, 39060), (0, 192), (0, 815)),
                ]
                if first_dock == '荒原站':
                    loads.insert(0, ((35600, 39060), (192, 192), (935, 815)))
                task.formation_overview = Mock(side_effect=loads)
                profile = {'maxLot': 955, 'prestige': {c: 20 for c in PRESTIGE_CITIES}, 'roles': {}}
                with patch('module.resonance.caravan.passenger_state', return_value=journal), \
                        patch('module.resonance.caravan.load_profile', return_value=profile), \
                        patch('module.resonance.caravan.fetch_prices', return_value=None), \
                        patch('module.resonance.caravan.maybe_buy_aquarium'), \
                        patch('module.webui.emulator_queue.should_yield_emulator', return_value=False):
                    task.run()

                self.assertEqual(events, ([('travel', '汇流塔')] if first_dock == '荒原站' else []) + [
                    ('sell', '汇流塔', 20), ('travel', '海角城'), ('sell', '海角城', 0),
                    ('recruit', '海角城', '岚心城'),
                    ('travel', '荒原站'), ('travel', '岚心城'), ('sell', '岚心城', 0),
                ])
                task.wait_until_docked.assert_called_once()
                task.ensure_profile.assert_not_called()
                task.buy_plan.assert_not_called()
                task.recycle_wilderness_garbage.assert_called_once_with()
                self.assertEqual(task.restore_passenger_formation.call_count, 2)
                self.assertEqual(journal, {'day': server_day_key(), 'leg': 2})
                self.assertEqual(load_trade_state(task._trade_state_file()), {})

    def test_legacy_passenger_route_cannot_recruit_or_depart(self):
        from module.exception import TaskFailed
        from module.resonance.caravan import ResonanceCaravan

        for city, seats in (('汇流塔', 0), ('汇流塔', 192), ('荒原站', 192)):
            with self.subTest(city=city, seats=seats):
                task = ResonanceCaravan.__new__(ResonanceCaravan)
                task.config = SimpleNamespace(task_delay=Mock())
                task._passenger = dict(leg=1, origin='汇流塔', target='岚心城', via=True,
                                       action={'kind': 'magazine'}, formation={'slot': 5})
                task.formation_overview = Mock(return_value=(None, (seats, 192), (300, 839)))
                task.recruit_passengers = Mock()
                task._resume_pending_transit = Mock()
                task.save_passenger = Mock()
                task.ui_goto_main = Mock()
                task.restore_passenger_formation = Mock()
                state = dict(bought_city='汇流塔', target_city='岚心城', expected_profit=10000)
                args = (city, state, False, 'none', False, {}, {})
                if seats:
                    with self.assertRaises(TaskFailed):
                        task._resume_passenger_leg(*args)
                    self.assertEqual(task._passenger['target'], '岚心城')
                    task.config.task_delay.assert_called_once_with(minute=30)
                    task.save_passenger.assert_not_called()
                    task.restore_passenger_formation.assert_not_called()
                else:
                    self.assertEqual(task._resume_passenger_leg(*args), (city, False))
                    self.assertEqual(task._passenger, {'leg': 1, 'formation': {'slot': 5}})
                    task.restore_passenger_formation.assert_called_once_with(task._passenger, state)
                task.recruit_passengers.assert_not_called()
                task._resume_pending_transit.assert_not_called()
                self.assertEqual(state, dict(bought_city='汇流塔', target_city='岚心城', expected_profit=10000))

    def _formation_caravan(self):
        from module.resonance.caravan import ResonanceCaravan

        flow = Mock()
        task = ResonanceCaravan.__new__(ResonanceCaravan)
        task.config = SimpleNamespace(config_name='test', task_delay=Mock())
        task.device = Mock()
        task.appear = Mock(return_value=False)
        task.get_current_city = Mock(return_value='汇流塔')
        task.ui_goto_main = Mock()
        task.formation_overview = flow.overview
        task.sell_all = flow.sell
        task.stage_tail_carriages = flow.stage
        task.apply_formation_edit = flow.apply
        task.discard_formation_edit = flow.discard
        task.save_passenger = Mock()
        task._passenger = {'leg': 1, 'target': '汇流塔', 'formation': {
            'slot': 9, 'before': ['重型货厢1', '重型货厢2'], 'after': ['标准客厢', '标准客厢'],
            'seat_limit': 64, 'cargo_limit': 915,
        }}
        return task, flow

    def test_last_passenger_arrival_sells_overload_before_restoring_freight(self):
        task, flow = self._formation_caravan()
        overloaded = ((37700, 39060), (0, 192), (915, 795))
        flow.overview.side_effect = [overloaded, overloaded,
                                     ((37700, 39060), (0, 192), (8, 795)),
                                     ((37700, 39060), (0, 64), (8, 915))]
        state = {'bought_city': '岚心城', 'target_city': '汇流塔', 'expected_profit': 9200,
                 'sell_raise_target': 15, 'restock_used': 1}
        with patch('module.resonance.caravan.clear_trade_state') as clear_state:
            task._finish_passenger_leg('汇流塔', state)

        self.assertEqual(flow.mock_calls, [call.overview(), call.overview(), call.sell(raise_target=15),
                                          call.overview(), call.stage(9, ['标准客厢'] * 2, ['重型货厢1', '重型货厢2']),
                                          call.apply(), call.overview()])
        self.mock_record_trade_profit.assert_called_once_with(
            'test', 9200, from_city='岚心城', to_city='汇流塔', estimated=True, restock_used=1,
            leg={'status': 'normal', 'reasons': [], 'planned_to_city': '汇流塔', 'expected_profit': 9200},
        )
        clear_state.assert_called_once_with(task._trade_state_file())
        self.assertEqual(state, {})
        self.assertEqual(task._passenger, {'leg': 2})

    def test_startup_restores_passenger_cars_with_nonzero_cargo_without_selling(self):
        from module.resonance.fatigue import server_day_key

        for load in (8, 28, 815):
            with self.subTest(load=load):
                task, flow = self._formation_caravan()
                journal = task._passenger
                journal.pop('target')
                journal.update(day=server_day_key(), leg=2)
                journal['formation']['cargo_limit'] = 935
                flow.overview.side_effect = [((35600, 39060), (0, 192), (load, 815)),
                                             ((36400, 39060), (0, 64), (load, 955))]
                task._run_trading = flow.trade
                state = {'bought_city': '岚心城', 'target_city': '汇流塔'}
                with patch('module.resonance.caravan.passenger_state', return_value=journal), \
                        patch('module.resonance.caravan.load_trade_state', return_value=state):
                    task.run()
                self.assertEqual(flow.mock_calls, [
                    call.overview(), call.stage(9, ['标准客厢'] * 2, ['重型货厢1', '重型货厢2']),
                    call.apply(), call.overview(), call.trade(state),
                ])
                self.assertNotIn('formation', journal)
                self.assertEqual(state['target_city'], '汇流塔')
                task.config.task_delay.assert_not_called()

    def test_startup_confirms_manually_restored_freight_and_rewrites_the_checkpoint(self):
        from module.resonance.fatigue import server_day_key

        task, flow = self._formation_caravan()
        flow.overview.return_value = ((36400, 39060), (0, 64), (28, 955))
        task.inspect_formation_tail = flow.inspect
        flow.inspect.return_value = (9, ['重型货厢1', '重型货厢2'], None)
        task._run_trading = flow.trade
        del task.save_passenger
        day = server_day_key()
        journal = {'day': day, 'leg': 2, 'formation': {
            'slot': 9, 'before': ['重型货厢2', '重型货厢1'], 'after': ['标准客厢'] * 2,
            'seat_limit': 64, 'cargo_limit': 935,
        }}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'passenger.json'
            path.write_text(json.dumps(journal, ensure_ascii=False), encoding='utf8')
            with patch('module.resonance.passenger_state.passenger_path', return_value=path), \
                    patch('module.resonance.passenger.passenger_path', return_value=path), \
                    patch('module.resonance.caravan.load_trade_state', return_value={}):
                task.run()
                task.run()
            self.assertEqual(json.loads(path.read_text(encoding='utf8')), {'day': day, 'leg': 2})
        self.assertEqual(flow.mock_calls, [call.overview(), call.inspect(include_garage=False),
                                          call.discard(), call.trade({}), call.trade({})])
        task.config.task_delay.assert_not_called()

    def test_manual_recovery_keeps_checkpoint_if_original_freight_cars_are_missing(self):
        from module.exception import GameStuckError

        task, flow = self._formation_caravan()
        flow.overview.return_value = ((36400, 39060), (0, 64), (28, 955))
        task.inspect_formation_tail = Mock(return_value=(9, ['标准货厢', '重型货厢2'], None))
        with self.assertRaises(GameStuckError):
            task.restore_passenger_formation(task._passenger, {})
        self.assertIn('formation', task._passenger)
        task.save_passenger.assert_not_called()
        flow.stage.assert_not_called()
        flow.discard.assert_called_once()

    def test_unreadable_garage_saves_only_editor_crop_before_discard(self):
        from module.resonance import assets

        task, flow = self._formation_caravan()
        task._passenger = {'leg': 0}
        flow.overview.return_value = ((44300, 45360), (0, 64), (0, 1095))
        task.inspect_formation_tail = Mock(return_value=None)
        task.appear = Mock(side_effect=lambda button, **kw: button is assets.TRAIN_FORMATION_APPLY)
        task._save_passenger_diagnostic = flow.diagnostic
        self.assertIsNone(task.mount_passenger_formation(task._passenger, {}))
        self.assertEqual(flow.mock_calls, [call.overview(), call.diagnostic('garage', (0, 475, 1280, 710)),
                                           call.discard()])
        self.assertEqual(task._passenger, {'leg': 0})

    def test_mount_attempts_unload_after_selling_even_with_nonzero_cargo(self):
        task, flow = self._formation_caravan()
        task.inspect_formation_tail = Mock(return_value=(9, ['重型货厢1', '重型货厢2'], ['标准客厢'] * 2))
        flow.overview.side_effect = [((37700, 39060), (0, 64), (31, 915)),
                                     ((37700, 39060), (0, 64), (8, 915)),
                                     ((37700, 39060), (0, 192), (8, 795))]
        self.assertEqual(task.mount_passenger_formation({}, {}), (8, 795))
        self.assertEqual([entry[0] for entry in flow.mock_calls],
                         ['overview', 'discard', 'sell', 'overview', 'stage', 'apply', 'overview'])

    def test_mount_retries_only_once_after_a_real_unload_warning(self):
        from module.resonance.train_formation import FormationCargoBlocked

        task, flow = self._formation_caravan()
        task.inspect_formation_tail = Mock(return_value=(9, ['重型货厢1', '重型货厢2'], ['标准客厢'] * 2))
        flow.overview.return_value = ((36400, 39060), (0, 64), (8, 955))
        flow.sell.return_value = False
        flow.stage.side_effect = FormationCargoBlocked('blocked')
        journal = {}

        with self.assertRaises(FormationCargoBlocked):
            task.mount_passenger_formation(journal, {})
        self.assertEqual([entry[0] for entry in flow.mock_calls], [
            'overview', 'discard', 'sell', 'overview', 'stage', 'discard', 'sell', 'overview', 'stage', 'discard',
        ])
        self.assertIn('formation', journal)
        task.config.task_delay.assert_called_once_with(minute=10)

    def test_formation_keeps_checkpoints_when_cargo_cannot_be_cleared(self):
        from module.exception import GameStuckError, TaskFailed

        for sold in (GameStuckError('No exchange at this station'), False, True):
            with self.subTest(sold=sold):
                task, flow = self._formation_caravan()
                flow.overview.side_effect = [((37700, 39060), (0, 192), (915, 795)),
                                             ((37700, 39060), (0, 192), (915, 795))]
                flow.sell.side_effect = [sold]
                state = {'bought_city': '岚心城', 'target_city': '汇流塔'}
                with patch('module.resonance.caravan.clear_trade_state') as clear_state:
                    with self.assertRaises(TaskFailed):
                        task.restore_passenger_formation(task._passenger, state)
                flow.sell.assert_called_once_with(raise_target=0)
                flow.stage.assert_not_called()
                clear_state.assert_not_called()
                self.assertEqual(state['target_city'], '汇流塔')
                self.assertIn('formation', task._passenger)
                task.config.task_delay.assert_called_once_with(minute=10)

    def test_local_unsellable_cargo_allows_edit_and_preserves_pending_destination(self):
        task, flow = self._formation_caravan()
        flow.sell.return_value = False
        flow.overview.return_value = ((35600, 39060), (0, 192), (8, 815))
        state = {'bought_city': '岚心城', 'target_city': '阿妮塔发射中心'}
        with patch('module.resonance.caravan.clear_trade_state') as clear_state:
            self.assertTrue(task._sell_formation_cargo(state))
        clear_state.assert_not_called()
        self.assertEqual(state['target_city'], '阿妮塔发射中心')

    def test_unload_warning_retries_once_and_skips_final_cleanup_if_still_blocked(self):
        from module.resonance.train_formation import FormationCargoBlocked

        for still_blocked in (False, True):
            with self.subTest(still_blocked=still_blocked):
                task, flow = self._formation_caravan()
                journal = task._passenger
                task._run_trading = lambda state: task._finish_passenger_leg('汇流塔', state)
                warning = FormationCargoBlocked('blocked')
                flow.stage.side_effect = [warning, warning if still_blocked else True]
                flow.overview.side_effect = [((37700, 39060), (0, 192), (0, 795))] * 3 + [
                    ((37700, 39060), (0, 64), (0, 915)),
                ]
                with patch('module.resonance.caravan.passenger_state', return_value=journal), \
                        patch('module.resonance.caravan.load_trade_state', return_value={}):
                    if still_blocked:
                        with self.assertRaises(FormationCargoBlocked):
                            task.run()
                    else:
                        task.run()
                calls = ['overview', 'overview', 'stage', 'discard', 'sell', 'overview', 'stage']
                calls += ['discard'] if still_blocked else ['apply', 'overview']
                self.assertEqual([entry[0] for entry in flow.mock_calls], calls)
                self.assertEqual('formation' in journal, still_blocked)
                self.assertEqual(task.config.task_delay.call_count, int(still_blocked))

    def test_passenger_reprices_for_available_capacity_on_same_destination(self):
        from module.resonance.caravan import ResonanceCaravan, build_player_config
        from module.resonance.columba import PRESTIGE_CITIES, load_columba_data

        task = ResonanceCaravan.__new__(ResonanceCaravan)
        data = load_columba_data()
        cfg = build_player_config({'maxLot': 939, 'prestige': {city: 20 for city in PRESTIGE_CITIES}},
                                  SimpleNamespace(), data)
        plan = {'from_city': '阿妮塔发射中心', 'to_city': '岚心城', 'is_return': False, 'is_reposition': False}
        actual = task._passenger_reprice(plan, _sample_prices(), cfg, data, 10, 'profit')
        self.assertEqual(actual['to_city'], '岚心城')
        self.assertGreater(actual['leg']['profit'], 0)
        self.assertLessEqual(actual['leg']['used_lot'], 10)
        self.assertEqual(cfg['maxLot'], 939)

    def test_trade_leg_books_passengers_and_uses_repriced_freight_before_departure(self):
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.fatigue import server_day_key

        city, target = '海角城', '岚心城'
        leg = {'combinations': ['example'], 'restock': 0, 'profit': 15000, 'fatigue': 49}
        original_plan = {'from_city': city, 'to_city': target,
                         'leg': {'combinations': [], 'restock': 0, 'fatigue': 49},
                         'is_reposition': True, 'is_return': False, 'is_passenger': True}
        repriced = dict(original_plan, leg=leg)
        task = ResonanceCaravan.__new__(ResonanceCaravan)
        task.config = SimpleNamespace(config_name='test', ResonanceTrade=SimpleNamespace(Passenger=True))
        task._passenger = {'day': server_day_key(), 'leg': 0}
        task._sell_and_record_profit = Mock(return_value=False)
        task._island_invest_enabled = Mock(return_value=False)
        task._read_current_fatigue = Mock(return_value=(100, 900))
        task._check_market_gate = Mock(return_value=True)
        task._plan_leg_for_mode = Mock()
        task._passenger_empty_plan = Mock(return_value=original_plan)
        task._wilderness_stop_for_plan = Mock(return_value=False)
        task._plan_needed_fatigue = Mock(return_value=49)
        task._has_or_recover_fatigue = Mock(return_value=True)
        task._leg_drive_fatigue = Mock(return_value=49)
        task._log_planned_leg = Mock(return_value=(0, False, None))
        task.mount_passenger_formation = Mock(return_value=(31, 839))
        task._plan_passenger_cargo = Mock(return_value=repriced)
        task.formation_overview = Mock(return_value=((34500, 39060), (192, 192), (31, 839)))
        task.ui_goto_main = Mock()
        task.save_passenger = Mock()
        task._finish_bought_leg = Mock()
        task._verify_transit_arrival = Mock(return_value=target)
        flow = Mock()
        task.recruit_passengers = flow.recruit
        task.buy_plan = flow.buy
        task._travel_transit = flow.depart
        task._finish_passenger_leg = flow.finish
        flow.buy.return_value = True
        flow.depart.return_value = target
        data = {}
        cfg = {'roles': {}}
        prices = {}
        opts = ('profit', 0, 0, False, False, 'none', False, False, False, {'city': None},
                'auto', None, False, ('all', False, 30), data)
        with patch('module.resonance.caravan.clear_trade_state'):
            self.assertEqual(task._execute_one_leg(city, prices, cfg, {}, opts), (target, True))
        task._plan_leg_for_mode.assert_not_called()
        task._passenger_empty_plan.assert_called_once_with(city, cfg, data, 900, prices)
        task._plan_passenger_cargo.assert_called_once()
        self.assertEqual([item[0] for item in flow.mock_calls], ['recruit', 'buy', 'depart', 'finish'])
        self.assertIs(flow.buy.call_args[0][0], leg)

        task._passenger = {'day': server_day_key(), 'leg': 0}
        task._plan_leg_for_mode.return_value = None
        task.formation_overview.return_value = ((34500, 39060), (0, 192), (31, 839))
        task.restore_passenger_formation = Mock()
        task.config.task_delay = Mock()
        flow.reset_mock()
        with patch('module.resonance.caravan.clear_trade_state'):
            self.assertEqual(task._execute_one_leg(city, prices, cfg, {}, opts), (None, False))
        self.assertEqual([item[0] for item in flow.mock_calls], ['recruit'])
        self.assertEqual(task._passenger, {'day': server_day_key(), 'leg': 0})
        task._plan_leg_for_mode.assert_called_once()
        task.restore_passenger_formation.assert_called_once()

    def test_passenger_transfers_then_runs_both_directed_routes(self):
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.columba import load_columba_data
        from module.resonance.fatigue import server_day_key
        from module.resonance.smart_cycle import DRIVE_FATIGUE_BUFFER
        from module.resonance.trade_state import load_trade_state

        data = load_columba_data()
        cases = (
            (False, [('岚心城', 61), ('汇流塔', 78), ('海角城', 23), ('岚心城', 75)]),
            (True, [('海角城', 63), ('岚心城', 88), ('汇流塔', 92)]),
        )
        for via, steps in cases:
            with self.subTest(via=via):
                cfg = {'roles': {'波克士': {'resonance': 1}}, 'excludedCities': ['岚心城', '海角城', '武林源']}
                task = ResonanceCaravan.__new__(ResonanceCaravan)
                task.config = SimpleNamespace(
                    config_name='TEST',
                    ResonanceTrade=SimpleNamespace(Passenger=True, RecycleAtWilderness=via),
                )
                journal = task._passenger = {'day': server_day_key(), 'leg': 0}
                task.save_passenger = Mock()
                task._sell_and_record_profit = Mock(return_value=False)
                task._read_current_fatigue = Mock(return_value=(0, 912))
                task._has_or_recover_fatigue = Mock(return_value=True)
                task._check_market_gate = Mock()
                task._plan_leg_for_mode = Mock()

                def mount(journal, _state):
                    journal['formation'] = {'slot': 5}
                    return 0, 0

                def ad(mode, target, checkpoint):
                    checkpoint['ad_done'] = True
                    ads.append((mode, checkpoint['origin'], target))
                    return True

                ads = []
                task.mount_passenger_formation = Mock(side_effect=mount)
                task.restore_passenger_formation = Mock(side_effect=lambda journal, _: journal.pop('formation'))
                task.passenger_ad = Mock(side_effect=ad)
                task.passenger_leaflets = Mock(return_value=True)
                task.formation_overview = Mock(side_effect=[(None, (192, 192), None), (None, (0, 192), None)] * 2)
                task.ui_ensure = Mock()
                task.ui_goto_main = Mock()
                task.buy_plan = Mock(return_value=True)
                task._travel_transit = Mock(side_effect=lambda _src, _state, stops, *_args, **_kw: stops[-1])
                task._verify_transit_arrival = Mock(side_effect=lambda city: city)
                opts = ('profit', 20, 20, False, False, 'none', False, False, False, {},
                        'manual', ('贡露城', '修格里城'), False, ('all', False, 30), data)
                state = {}
                start = '贡露城'
                for index, (target, _) in enumerate(steps):
                    self.assertEqual(task._execute_one_leg(start, None, cfg, state, opts), (target, True))
                    checkpoint = load_trade_state(task._trade_state_file())
                    self.assertEqual((checkpoint['bought_city'], checkpoint['target_city']), (start, target))
                    if index == 0:
                        task.mount_passenger_formation.assert_not_called()
                        task.passenger_ad.assert_not_called()
                        self.assertEqual(journal['leg'], 0)
                    if index == 1:
                        self.assertEqual(journal['leg'], 1)
                        self.assertEqual(journal['first_origin'], start)
                        task.restore_passenger_formation.assert_not_called()
                    start = target

                expected_ads = ([('channel', '海角城', '岚心城'), ('magazine', '岚心城', '汇流塔')] if via
                                else [('channel', '岚心城', '汇流塔'), ('magazine', '海角城', '岚心城')])
                self.assertEqual(ads, expected_ads)
                self.assertEqual(
                    [item[0][0] for item in task.passenger_leaflets.call_args_list],
                    [expected_ads[0][2], expected_ads[1][2]],
                )
                self.assertEqual(journal, {'day': server_day_key(), 'leg': 2})
                self.assertEqual(task.restore_passenger_formation.call_count, 1 if via else 2)
                task._check_market_gate.assert_not_called()
                task._plan_leg_for_mode.assert_not_called()
                task.buy_plan.assert_not_called()
                self.assertEqual([item[0][2] for item in task._travel_transit.call_args_list],
                                 [['海角城'], ['荒原站', '岚心城'], ['荒原站', '汇流塔']] if via
                                 else [[target] for target, _ in steps])
                self.assertEqual([item[0][2] - DRIVE_FATIGUE_BUFFER
                                  for item in task._has_or_recover_fatigue.call_args_list],
                                 [cost for _, cost in steps])

    def test_passenger_mount_failure_falls_back_without_another_transfer(self):
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.columba import load_columba_data
        from module.resonance.fatigue import server_day_key

        data = load_columba_data()
        task = ResonanceCaravan.__new__(ResonanceCaravan)
        task.config = SimpleNamespace(config_name='test', ResonanceTrade=SimpleNamespace(Passenger=True))
        cfg = {'roles': {}, 'excludedCities': ['武林源']}
        normal_plan = {'leg': {'combinations': [], 'restock': 0, 'profit': 0, 'fatigue': 37},
                       'is_reposition': False, 'is_return': False}
        task._passenger = {'day': server_day_key(), 'leg': 0}
        task._sell_and_record_profit = Mock(return_value=False)
        task._island_invest_enabled = Mock(return_value=False)
        task._read_current_fatigue = Mock(return_value=(0, 900))
        task._check_market_gate = Mock(return_value=True)
        task._wilderness_stop_for_plan = Mock(return_value=False)
        task._has_or_recover_fatigue = Mock(return_value=True)
        task.mount_passenger_formation = Mock(return_value=None)
        task._plan_leg_for_mode = Mock(side_effect=lambda city, *_: dict(
            normal_plan, from_city=city, to_city='修格里城' if city == '贡露城' else '贡露城'))
        task._travel_transit = Mock(side_effect=lambda _src, _state, stops, *_args, **_kw: stops[-1])
        task._verify_transit_arrival = Mock(side_effect=lambda city: city)
        state = {}
        task.ui_goto_main = Mock()
        opts = self._wilderness_leg_opts(data)
        self.assertEqual(task._execute_one_leg('修格里城', {}, cfg, state, opts), ('海角城', True))
        task.mount_passenger_formation.assert_not_called()
        self.assertEqual(task._execute_one_leg('海角城', {}, cfg, state, opts), ('贡露城', True))
        task._plan_leg_for_mode.assert_called_once()
        self.assertEqual(task._execute_one_leg('贡露城', {}, cfg, {}, opts), ('修格里城', True))
        self.assertEqual(task._plan_leg_for_mode.call_count, 2)
        task.mount_passenger_formation.assert_called_once()
        self.assertEqual(task._passenger['leg'], 0)

        task._passenger_unavailable = False
        task._passenger = {'day': server_day_key(), 'leg': 2}
        task._passenger_empty_plan = Mock()
        task._plan_leg_for_mode.reset_mock()
        self.assertEqual(task._execute_one_leg('修格里城', {}, cfg, {}, opts), ('贡露城', True))
        task._passenger_empty_plan.assert_not_called()
        task._plan_leg_for_mode.assert_called_once()

    def test_passenger_replans_legacy_second_leg_and_respects_fatigue_cap(self):
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.columba import load_columba_data

        data = load_columba_data()
        task = ResonanceCaravan.__new__(ResonanceCaravan)
        task.config = SimpleNamespace(ResonanceTrade=SimpleNamespace(RecycleAtWilderness=True))
        task._passenger = {'leg': 1}
        cfg = {'roles': {'波克士': {'resonance': 1}}, 'excludedCities': ['武林源']}

        legacy = task._passenger_empty_plan('汇流塔', cfg, data, 912)
        self.assertTrue(legacy['is_reposition'])
        self.assertEqual(legacy['to_city'], '海角城')
        task._passenger['first_origin'] = '海角城'
        self.assertIsNone(task._passenger_empty_plan('岚心城', cfg, data, 90))
        task.config.ResonanceTrade.RecycleAtWilderness = False
        direct = task._passenger_empty_plan('岚心城', cfg, data, 90)
        self.assertTrue(direct['is_passenger'])
        self.assertEqual((direct['to_city'], direct['leg']['fatigue']), ('汇流塔', 78))

    def test_passenger_cargo_upgrades_only_when_above_threshold_and_budget(self):
        from module.resonance.caravan import ResonanceCaravan

        task = ResonanceCaravan.__new__(ResonanceCaravan)
        task.config = SimpleNamespace(config_name='test')
        task._restock_reserve_books = Mock(return_value=50)
        task._sync_planned_leg_status = Mock()
        task._leg_drive_fatigue = Mock(return_value=49)
        free_plan = {'from_city': '修格里城', 'to_city': '岚心城',
                     'leg': {'combinations': ['c'], 'restock': 0, 'profit': 50000, 'fatigue': 49},
                     'is_reposition': True, 'is_return': False, 'is_passenger': True}
        task._passenger_reprice = Mock(return_value=free_plan)

        # 1. Auto mode: index below threshold (good=25) -> stays 0-book/no-neg
        plan_in = {'from_city': '修格里城', 'to_city': '岚心城', 'leg': {'fatigue': 49},
                   'is_reposition': True, 'is_return': False, 'is_passenger': True}
        base_r = [{'go': {'profit': 40000, 'restock': 0}, 'general_profit_index': 1000}]
        good_r = [{'go': {'profit': 140000, 'restock': 2}, 'general_profit_index': 2000}]
        low_r = [{'go': {'profit': 60000, 'restock': 1, 'fatigue': 49}, 'general_profit_index': 1100}]
        high_r = [{'go': {'profit': 160000, 'restock': 2, 'fatigue': 49}, 'general_profit_index': 1600}]
        with patch('module.resonance.caravan.build_scaled_prices', return_value={}), \
                patch('module.resonance.caravan.recommend_routes', side_effect=[low_r, base_r, good_r]):
            out = task._plan_passenger_cargo(
                plan_in, {'x': 1}, {}, {}, 800, 'general_profit_index', 'auto', 'test', 'good', 20, 20, (0, 900), False,
            )
        self.assertTrue(out['is_reposition'])
        self.assertFalse(out.get('passenger_upgraded', False))
        self.assertEqual(task._log_planned_leg(out, 20, 20, False), (0, False, None))

        # 2. Auto mode: index above threshold & enough fatigue -> upgrades
        with patch('module.resonance.caravan.build_scaled_prices', return_value={}), \
                patch('module.resonance.caravan.recommend_routes', side_effect=[high_r, base_r, good_r]):
            out = task._plan_passenger_cargo(
                plan_in, {'x': 1}, {}, {}, 800, 'general_profit_index', 'auto', 'test', 'good', 20, 20, (0, 900), False,
            )
        self.assertTrue(out.get('passenger_upgraded'))
        self.assertFalse(out['is_reposition'])
        self.assertEqual(task._log_planned_leg(out, 20, 20, False), (20, True, 20))

        # 3. Smart-cycle mode: marginal efficiency check + fatigue/book caps
        edges = {('修格里城', '岚心城'): [
            {'restock': 0, 'bargain_pct': 0, 'raise_pct': 0, 'neg_fatigue': 0.0, 'profit': 50000, 'leg': free_plan['leg']},
            {'restock': 1, 'bargain_pct': 20, 'raise_pct': 20, 'neg_fatigue': 20.0, 'profit': 90000,
             'leg': {'combinations': ['u'], 'restock': 1, 'profit': 90000, 'fatigue': 49}},
            {'restock': 2, 'bargain_pct': 20, 'raise_pct': 20, 'neg_fatigue': 20.0, 'profit': 230000,
             'leg': {'combinations': ['u2'], 'restock': 2, 'profit': 230000, 'fatigue': 49}},
        ]}
        mq_good = {'eval_mode': 'cycle_efficiency', 'sort_by': 'smart_cycle', 'base': 2500, 'good': 4500, 'live': 4000,
                   'efficiency_thresholds': {'good': 3500}}
        # Extra profit (230k-50k)=180k for cost (20 + 2*12)=44 => marginal ~4091 >= 3500, restock 2 fits spendable (60-50=10)
        with patch('module.resonance.caravan.load_smart_state', return_value={'owned_books': 60}), \
                patch('module.resonance.caravan.compute_book_weight', return_value=(12.0, 2)), \
                patch('module.resonance.caravan.load_market_history', return_value=[]), \
                patch('module.resonance.caravan.evaluate_market_quality', return_value=mq_good), \
                patch('module.resonance.caravan.build_edge_options', return_value=(['修格里城', '岚心城'], edges)):
            out_ok = task._plan_passenger_cargo(
                plan_in, {'x': 1}, {}, {}, 800, 'smart_cycle', 'smart_cycle', 'test', 'good', 20, 20, (0, 900), False,
            )
            self.assertTrue(out_ok.get('passenger_upgraded'))
            self.assertEqual(out_ok['leg']['restock'], 2)

            # High threshold (5000) rejects both options -> stays 0-book
            mq_strict = dict(mq_good, efficiency_thresholds={'good': 5000})
            with patch('module.resonance.caravan.evaluate_market_quality', return_value=mq_strict):
                out_low = task._plan_passenger_cargo(
                    plan_in, {'x': 1}, {}, {}, 800, 'smart_cycle', 'smart_cycle', 'test', 'good', 20, 20, (0, 900), False,
                )
            self.assertFalse(out_low.get('passenger_upgraded', False))
            self.assertEqual(out_low['leg']['restock'], 0)

        # Spendable books = 1 (owned 51, reserve 50) blocks restock=2 and picks restock=1 when threshold=1000
        mq_loose = dict(mq_good, efficiency_thresholds={'good': 1000})
        with patch('module.resonance.caravan.load_smart_state', return_value={'owned_books': 51}), \
                patch('module.resonance.caravan.compute_book_weight', return_value=(12.0, 2)), \
                patch('module.resonance.caravan.load_market_history', return_value=[]), \
                patch('module.resonance.caravan.evaluate_market_quality', return_value=mq_loose), \
                patch('module.resonance.caravan.build_edge_options', return_value=(['修格里城', '岚心城'], edges)):
            out_book_cap = task._plan_passenger_cargo(
                plan_in, {'x': 1}, {}, {}, 800, 'smart_cycle', 'smart_cycle', 'test', 'good', 20, 20, (0, 900), False,
            )
            self.assertTrue(out_book_cap.get('passenger_upgraded'))
            self.assertEqual(out_book_cap['leg']['restock'], 1)

    def test_plan_next_leg_reposition_uses_zero_restock(self):
        from module.resonance.caravan import build_player_config, plan_next_leg
        from module.resonance.columba import PRESTIGE_CITIES, load_columba_data

        data = load_columba_data()
        profile = {'maxLot': 994, 'prestige': {c: 20 for c in PRESTIGE_CITIES}, 'roles': {}}
        cfg = SimpleNamespace(
            ResonanceTrade=SimpleNamespace(
                SortBy='profit',
                RoundTrip=False,
                RestockBooks=3,
                BargainPercent=20,
                RaisePercent=20,
                ReturnBargain=False,
                ExcludedCities='武林源',
            ),
        )
        player_cfg = build_player_config(profile, cfg, data)
        self.assertIn('武林源', player_cfg['excludedCities'])
        self.assertFalse(player_cfg['bargain']['disabled'])
        self.assertTrue(player_cfg['returnBargain']['disabled'])

        cfg_ret = SimpleNamespace(
            ResonanceTrade=SimpleNamespace(**{**cfg.ResonanceTrade.__dict__, 'ReturnBargain': True}),
        )
        self.assertFalse(build_player_config(profile, cfg_ret, data)['returnBargain']['disabled'])

        prices = _sample_prices()

        # Starting in 修格里城 while global best is 阿妮塔发射中心 -> 岚心城
        repo = plan_next_leg('修格里城', prices, player_cfg, 'profit', data)
        self.assertIsNotNone(repo)
        self.assertTrue(repo['is_reposition'])
        self.assertEqual((repo['from_city'], repo['to_city']), ('修格里城', '阿妮塔发射中心'))
        self.assertEqual(repo['leg']['restock'], 0)
        self.assertGreater(repo['leg']['profit'], 0)

        # Already at best origin 阿妮塔发射中心 -> main leg with configured 3 restock books
        main_leg = plan_next_leg('阿妮塔发射中心', prices, player_cfg, 'profit', data)
        self.assertFalse(main_leg['is_reposition'])
        self.assertEqual((main_leg['from_city'], main_leg['to_city']), ('阿妮塔发射中心', '岚心城'))
        self.assertEqual(main_leg['leg']['restock'], 3)

        # No profitable cargo for repositioning -> empty leg fallback still moves to best origin
        no_repo_prices = {
            k: v for k, v in prices.items()
            if '阿妮塔发射中心' in v.get('buy', {})
        }
        empty_repo = plan_next_leg('修格里城', no_repo_prices, player_cfg, 'profit', data)
        self.assertTrue(empty_repo['is_reposition'])
        self.assertEqual(empty_repo['to_city'], '阿妮塔发射中心')
        self.assertEqual(empty_repo['leg']['combinations'], [])

    def test_caravan_same_city_crash_recovery_skips_sell_and_departs(self):
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.columba import PRESTIGE_CITIES

        prices = _sample_prices()
        profile = {'maxLot': 994, 'prestige': {c: 20 for c in PRESTIGE_CITIES}, 'roles': {}}

        with tempfile.TemporaryDirectory() as tmp:
            state_path = os.path.join(tmp, 'trade_state.json')
            with open(state_path, 'w', encoding='utf-8') as f:
                json.dump({'bought_city': '阿妮塔发射中心', 'target_city': '岚心城', 'negotiate_sell': True}, f)

            caravan = ResonanceCaravan.__new__(ResonanceCaravan)
            caravan.device = Mock()
            caravan.config = SimpleNamespace(
                task_delay=Mock(),
                ResonanceTrade=SimpleNamespace(
                    SortBy='profit_per_fatigue',
                    RoundTrip=False,
                    RestockBooks=2,
                    BargainPercent=20,
                    RaisePercent=20,
                    ReturnBargain=False,
                    UseRamming=False,
                    UseFatigueItem=False,
                    ExcludedCities='武林源',
                    RefreshProfile=False,
                ),
            )
            caravan.ui_ensure = Mock()
            caravan.ui_any_page_appear = Mock(return_value=False)
            caravan.wait_until_docked = Mock()
            caravan.ensure_profile = Mock(return_value=profile)
            caravan.get_current_city = Mock(return_value='阿妮塔发射中心')
            # Fatigue checks: 1) before resume travel (enough), 2) after arrival sell in 岚心城 (exhausted)
            caravan._read_current_fatigue = Mock(side_effect=[(0, 912), (890, 912)])
            caravan.travel_to = Mock(return_value=True)
            caravan.sell_all = Mock(return_value=True)
            caravan.buy_plan = Mock()
            caravan.ui_goto_main = Mock()

            with patch.object(caravan, '_trade_state_file', return_value=state_path), \
                    patch('module.resonance.caravan.fetch_prices', return_value=prices):
                caravan.run()

            # First action traveled straight to 岚心城 without selling back in 阿妮塔发射中心
            caravan.ui_ensure.assert_not_called()
            caravan.wait_until_docked.assert_called_once()
            caravan.travel_to.assert_called_once_with('岚心城', use_ramming=False, configure_assist=True)
            caravan.sell_all.assert_called_once_with(raise_target=20)
            caravan.buy_plan.assert_not_called()
            self.assertTrue(caravan.config.task_delay.called)
            self.assertGreater(caravan.config.task_delay.call_args[1]['minute'], 0)

    def test_buy_checkpoint_survives_new_object_and_records_actual_book_usage(self):
        from module.resonance.caravan import ResonanceCaravan, load_trade_state

        with tempfile.TemporaryDirectory() as tmp:
            state_path = os.path.join(tmp, 'trade_state.json')
            buyer = ResonanceCaravan.__new__(ResonanceCaravan)
            buyer.config = SimpleNamespace(config_name='TEST')
            buyer._last_restock_used = 1
            state = {}
            plan = {'to_city': 'B', 'leg': {'profit': 120, 'restock': 3}}
            with patch.object(buyer, '_trade_state_file', return_value=state_path):
                buyer._finish_bought_leg('A', plan, state, 0, False, None, 'auto', 'TEST')

            pending = load_trade_state(state_path)
            self.assertEqual(pending['restock_used'], 1)
            self.assertEqual(state['restock_used'], 1)

            seller = ResonanceCaravan.__new__(ResonanceCaravan)
            seller.config = SimpleNamespace(config_name='TEST')
            seller.sell_all = Mock(return_value=True)
            seller._last_sell_image = object()
            with patch('module.resonance.caravan.read_sell_profit', side_effect=[120, None]):
                self.assertTrue(seller._sell_and_record_profit('B', pending, raise_target=0))
                self.assertTrue(seller._sell_and_record_profit('B', pending, raise_target=0))

            leg = {'route_mode': 'auto', 'expected_profit': 120, 'status': 'normal', 'reasons': [],
                   'planned_to_city': 'B'}
            self.assertEqual(self.mock_record_trade_profit.call_args_list, [
                call('TEST', 120, from_city='A', to_city='B', estimated=False, restock_used=1, leg=leg),
                call('TEST', 120, from_city='A', to_city='B', estimated=True, restock_used=1, leg=leg),
            ])

    def test_buy_failure_keeps_confirmed_restock_consumption(self):
        """Books spent in the restock modal must be recorded even if the buy leg then fails."""
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.columba import load_columba_data

        data = load_columba_data()
        caravan = ResonanceCaravan.__new__(ResonanceCaravan)
        caravan.config = SimpleNamespace(
            config_name='TEST',
            task_delay=Mock(),
            ResonanceTrade=SimpleNamespace(RecycleAtWilderness=False, RaisePercent=20),
        )
        caravan.sell_all = Mock(return_value=False)
        caravan._last_restock_used = 0
        caravan._last_restock_owned = None
        caravan._open_restock_modal = Mock()
        caravan._adjust_restock_quantity = Mock(
            side_effect=lambda qty: setattr(caravan, '_last_restock_owned', 8) or 2)

        def fail_buy(*args, **kwargs):
            caravan.use_restock_books(kwargs.get('restock_books', 0))
            return False

        caravan.buy_plan = Mock(side_effect=fail_buy)
        caravan._read_current_fatigue = Mock(return_value=(0, 912))
        caravan._check_market_gate = Mock(return_value=True)
        caravan._plan_leg_for_mode = Mock(return_value=self._wilderness_plan())
        caravan._garbage_cleaned_today = Mock(return_value=True)
        caravan.get_current_city = Mock(return_value='阿妮塔发射中心')
        caravan.travel_to = Mock(return_value=True)
        state = {}

        with patch('module.resonance.caravan.clear_trade_state'), \
                patch('module.resonance.caravan.save_trade_state') as save_state, \
                patch('module.resonance.caravan.update_smart_books') as m_books, \
                patch('module.resonance.caravan.record_restock_usage') as record_usage:
            next_city, ok = caravan._execute_one_leg(
                '阿妮塔发射中心', {}, {'roles': {}}, state, self._wilderness_leg_opts(data))

        self.assertEqual((next_city, ok), ('岚心城', True))
        m_books.assert_called_once_with('TEST', 8)
        record_usage.assert_called_once_with('TEST', 2, from_city='阿妮塔发射中心', to_city='岚心城')
        self.assertEqual(caravan._last_restock_used, 2)
        self.assertIsNone(caravan._last_restock_owned)
        save_state.assert_not_called()  # a failed buy without a wilderness stop writes no checkpoint

    def test_pending_checkpoint_distinguishes_legacy_unknown_from_zero_books(self):
        from module.resonance.caravan import ResonanceCaravan

        seller = ResonanceCaravan.__new__(ResonanceCaravan)
        seller.config = SimpleNamespace(config_name='TEST')
        seller.sell_all = Mock(return_value=True)
        seller._last_sell_image = object()
        legacy = {'bought_city': 'A', 'target_city': 'B', 'expected_profit': 120}
        zero = dict(legacy, restock_used=0)

        for state, expected in ((legacy, None), (zero, 0)):
            with self.subTest(restock_used=expected):
                self.mock_record_trade_profit.reset_mock()
                with patch('module.resonance.caravan.read_sell_profit', return_value=None):
                    self.assertTrue(seller._sell_and_record_profit('B', state, raise_target=0))
                self.mock_record_trade_profit.assert_called_once_with(
                    'TEST', 120, from_city='A', to_city='B', estimated=True, restock_used=expected,
                    leg={'status': 'normal', 'reasons': [], 'planned_to_city': 'B', 'expected_profit': 120},
                )

    def test_caravan_recovers_fatigue_with_item_and_continues(self):
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.columba import PRESTIGE_CITIES

        prices = _sample_prices()
        profile = {'maxLot': 994, 'prestige': {c: 20 for c in PRESTIGE_CITIES}, 'roles': {}}

        caravan = ResonanceCaravan.__new__(ResonanceCaravan)
        caravan.device = Mock()
        caravan.config = SimpleNamespace(
            task_delay=Mock(),
            ResonanceTrade=SimpleNamespace(
                SortBy='profit',
                RoundTrip=False,
                RestockBooks=0,
                BargainPercent=0,
                RaisePercent=0,
                UseRamming=True,
                UseFatigueItem=True,
                ExcludedCities='武林源',
                RefreshProfile=False,
            ),
        )
        caravan.ui_ensure = Mock()
        caravan.wait_until_docked = Mock()
        caravan.ensure_profile = Mock(return_value=profile)
        caravan.get_current_city = Mock(return_value='阿妮塔发射中心')
        caravan.sell_all = Mock(return_value=False)
        caravan.buy_plan = Mock(return_value=True)
        caravan.travel_to = Mock(return_value=True)
        caravan.ui_goto_main = Mock()
        # First leg in 阿妮塔发射中心: fatigue 880/912 (only 32 left < needed 70+), recover_fatigue succeeds once,
        # second leg in 岚心城: fatigue 900/912 and recover_fatigue returns False -> schedules delay.
        caravan._read_current_fatigue = Mock(side_effect=[(880, 912), (900, 912)])
        caravan.recover_fatigue = Mock(side_effect=[True, False])

        with patch('module.resonance.caravan.load_trade_state', return_value={}), \
                patch('module.resonance.caravan.save_trade_state'), \
                patch('module.resonance.caravan.clear_trade_state'), \
                patch('module.resonance.caravan.fetch_prices', return_value=prices):
            caravan.run()

        self.assertEqual(caravan.recover_fatigue.call_count, 2)
        caravan.buy_plan.assert_called_once()
        caravan.travel_to.assert_called_once_with('岚心城', use_ramming=True, configure_assist=True)
        caravan.config.task_delay.assert_called_once()
        self.assertEqual(caravan.sell_all.call_args_list, [call(raise_target=0), call(raise_target=0)])

    def test_negotiation_policy_skips_misc_and_reposition_only_best_go(self):
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.columba import PRESTIGE_CITIES

        prices = _sample_prices()
        profile = {'maxLot': 994, 'prestige': {c: 20 for c in PRESTIGE_CITIES}, 'roles': {}}

        caravan = ResonanceCaravan.__new__(ResonanceCaravan)
        caravan.device = Mock()
        caravan.config = SimpleNamespace(
            task_delay=Mock(),
            ResonanceTrade=SimpleNamespace(
                SortBy='profit',
                RoundTrip=False,
                RestockBooks=2,
                BargainPercent=20,
                RaisePercent=20,
                ReturnBargain=False,
                UseRamming=False,
                UseFatigueItem=False,
                ExcludedCities='武林源',
                RefreshProfile=False,
            ),
        )
        caravan.ui_ensure = Mock()
        caravan.wait_until_docked = Mock()
        caravan.ensure_profile = Mock(return_value=profile)
        caravan.get_current_city = Mock(return_value='修格里城')
        caravan.sell_all = Mock(return_value=True)
        caravan.buy_plan = Mock(return_value=True)
        caravan.travel_to = Mock(return_value=True)
        caravan.ui_goto_main = Mock()
        # Leg 1 (reposition 修格里城->阿妮塔发射中心), Leg 2 (best go 阿妮塔发射中心->岚心城), Leg 3 (exhausted at 岚心城)
        caravan._read_current_fatigue = Mock(side_effect=[(0, 912), (200, 912), (890, 912)])

        with patch('module.resonance.caravan.load_trade_state', return_value={}), \
                patch('module.resonance.caravan.save_trade_state'), \
                patch('module.resonance.caravan.clear_trade_state'), \
                patch('module.resonance.caravan.fetch_prices', return_value=prices):
            caravan.run()

        # Sell calls: 1) initial misc cargo -> 0, 2) arrived reposition cargo -> 0, 3) arrived best go cargo -> 20
        self.assertEqual(caravan.sell_all.call_args_list, [
            call(raise_target=0),
            call(raise_target=0),
            call(raise_target=20),
        ])
        # Buy calls: 1) reposition buy -> 0, 2) best go buy -> 20
        self.assertEqual([c[1]['bargain_target'] for c in caravan.buy_plan.call_args_list], [0, 20])

    def test_manual_two_city_shuttle_and_rest_area_threshold(self):
        from module.resonance.caravan import ResonanceCaravan, plan_next_leg
        from module.resonance.columba import PRESTIGE_CITIES, load_columba_data

        data = load_columba_data()
        profile = {'maxLot': 994, 'prestige': {c: 20 for c in PRESTIGE_CITIES}, 'roles': {}}
        prices = _sample_prices()
        player_cfg = {
            'maxLot': 994,
            'prestige': profile['prestige'],
            'roles': {},
            'onegraph': {'maxRestock': 2, 'goAndReturn': False},
            'bargain': {'bargainPercent': 20, 'raisePercent': 20, 'disabled': False},
            'returnBargain': {'bargainPercent': 0, 'raisePercent': 0, 'disabled': True},
            'excludedCities': ['阿妮塔发射中心'],
        }

        # From outside city -> 0-restock reposition to closer of (阿妮塔发射中心, 岚心城)
        repo = plan_next_leg('修格里城', prices, player_cfg, 'profit', data, manual_cities=('阿妮塔发射中心', '岚心城'))
        self.assertTrue(repo['is_reposition'])
        self.assertEqual((repo['from_city'], repo['to_city']), ('修格里城', '阿妮塔发射中心'))
        self.assertEqual(repo['leg']['restock'], 0)

        # At city A -> buys profitable goods directly toward city B
        leg_a = plan_next_leg('阿妮塔发射中心', prices, player_cfg, 'profit', data, manual_cities=('阿妮塔发射中心', '岚心城'))
        self.assertFalse(leg_a['is_reposition'])
        self.assertFalse(leg_a['is_return'])
        self.assertEqual((leg_a['from_city'], leg_a['to_city']), ('阿妮塔发射中心', '岚心城'))
        self.assertGreater(leg_a['leg']['profit'], 0)

        # At city B -> goes back to city A respecting returnBargain
        leg_b = plan_next_leg('岚心城', prices, player_cfg, 'profit', data, manual_cities=('阿妮塔发射中心', '岚心城'))
        self.assertFalse(leg_b['is_reposition'])
        self.assertTrue(leg_b['is_return'])
        self.assertEqual((leg_b['from_city'], leg_b['to_city']), ('岚心城', '阿妮塔发射中心'))

        # Rest area check: skips below 300, travels to nearest rest area when >= 300
        caravan = ResonanceCaravan.__new__(ResonanceCaravan)
        caravan.config = SimpleNamespace(config_name='TEST')
        caravan.device = Mock()
        caravan._read_current_fatigue = Mock(side_effect=[(299, 912), (350, 912)])
        caravan.sell_all = Mock()
        caravan.travel_to = Mock(return_value=True)
        caravan.drink_rest_area_soda = Mock(return_value=(6, False, (50, 912)))

        with patch('module.resonance.caravan.is_rest_area_done_today', return_value=False), \
                patch('module.resonance.caravan.clear_trade_state'), \
                patch('module.resonance.caravan.mark_rest_area_done') as mark_done:
            c1, a1 = caravan._maybe_drink_rest_area('阿妮塔战备工厂', player_cfg, {}, False, False, data)
            self.assertEqual((c1, a1), ('阿妮塔战备工厂', False))
            caravan.drink_rest_area_soda.assert_not_called()

            c2, a2 = caravan._maybe_drink_rest_area('阿妮塔战备工厂', player_cfg, {}, False, False, data)
            self.assertEqual((c2, a2), ('七号自由港', True))
            caravan.travel_to.assert_called_once_with('七号自由港', use_ramming=False, configure_assist=True)
            caravan.drink_rest_area_soda.assert_called_once_with(max_drinks=6)
            mark_done.assert_called_once()

    def test_passenger_keeps_rest_area_visits_at_the_departure_station(self):
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.columba import load_columba_data
        from module.resonance.fatigue import nearest_rest_area_city, server_day_key

        task = ResonanceCaravan.__new__(ResonanceCaravan)
        task.config = SimpleNamespace(config_name='TEST', ResonanceTrade=SimpleNamespace(Passenger=True))
        task._passenger = {'day': server_day_key(), 'leg': 1, 'formation': {'slot': 5}}
        task._read_current_fatigue = Mock(return_value=(400, 912))
        task.travel_to = Mock()
        task.drink_rest_area_soda = Mock(return_value=(1, False, (350, 912)))
        task._sell_and_record_profit = Mock()
        data = load_columba_data()
        player_cfg = {'roles': {}, 'excludedCities': ['武林源']}
        self.assertEqual(nearest_rest_area_city('汇流塔', {}, data)[0], '海角城')
        with patch('module.resonance.caravan.is_rest_area_done_today', return_value=False), \
                patch('module.resonance.caravan.clear_fatigue_snapshot'):
            self.assertEqual(task._maybe_drink_rest_area('汇流塔', player_cfg, {}, False, False, data),
                             ('汇流塔', False))
            task._passenger.pop('formation')
            self.assertEqual(task._maybe_drink_rest_area('汇流塔', player_cfg, {}, False, False, data),
                             ('汇流塔', False))
            task.travel_to.assert_not_called()
            task._sell_and_record_profit.assert_not_called()
            task.drink_rest_area_soda.assert_not_called()
            task._passenger['formation'] = {'slot': 5}
            self.assertEqual(task._maybe_drink_rest_area('岚心城', player_cfg, {}, False, False, data),
                             ('岚心城', False))
            task.drink_rest_area_soda.assert_called_once_with(max_drinks=6)

    def test_rest_area_uses_silver_branch_after_free_sodas(self):
        from types import SimpleNamespace
        from module.resonance.caravan import ResonanceCaravan

        def make(use_silver):
            caravan = ResonanceCaravan.__new__(ResonanceCaravan)
            caravan.device = Mock()
            caravan.config = SimpleNamespace(config_name='t', ResonanceTrade=SimpleNamespace(UseSilverBranch=use_silver))
            caravan._read_current_fatigue = Mock(return_value=(400, 912))
            caravan.drink_rest_area_soda = Mock(return_value=(3, True, (250, 912)))
            return caravan

        player_cfg = {'roles': {}}
        # Free sodas already done today: option off -> no visit; option on -> keeps drinking with silver
        with patch('module.resonance.caravan.is_rest_area_done_today', return_value=True), \
                patch('module.resonance.caravan.is_silver_branch_exhausted_today', return_value=False), \
                patch('module.resonance.caravan.nearest_rest_area_city', return_value=('海角城', 0)), \
                patch('module.resonance.caravan.clear_fatigue_snapshot'), \
                patch('module.resonance.caravan.mark_rest_area_done') as mark_done:
            off = make(False)
            off._maybe_drink_rest_area('海角城', player_cfg, {}, False, False, {})
            off.drink_rest_area_soda.assert_not_called()

            on = make(True)
            on._maybe_drink_rest_area('海角城', player_cfg, {}, False, False, {})
            on.drink_rest_area_soda.assert_called_once_with(
                max_drinks=6, use_silver=True, start_fatigue=(400, 912))
            mark_done.assert_called_once()

        # Silver already declared empty today -> no more trips even when option is on
        with patch('module.resonance.caravan.is_rest_area_done_today', return_value=True), \
                patch('module.resonance.caravan.is_silver_branch_exhausted_today', return_value=True):
            empty = make(True)
            empty._maybe_drink_rest_area('海角城', player_cfg, {}, False, False, {})
            empty.drink_rest_area_soda.assert_not_called()

    def test_proactive_bento_thresholds_and_slot_marking(self):
        from module.resonance.caravan import ResonanceCaravan

        caravan = ResonanceCaravan.__new__(ResonanceCaravan)
        caravan.device = Mock()
        caravan.config = SimpleNamespace(config_name='TEST')
        caravan.ui_ensure = Mock()
        caravan.ui_goto_main = Mock()
        caravan.use_bento_cabinet = Mock(side_effect=[(95, 912), (20, 912)])

        # 1) Before 18:00 with soda pending -> threshold 480 skips 400; once soda is done -> 180 runs on 400.
        caravan._read_current_fatigue = Mock(return_value=(400, 912))
        with patch('module.resonance.caravan.is_bento_done_for_slot', return_value=False), \
                patch('module.resonance.caravan.is_rest_area_done_today', return_value=False), \
                patch('module.resonance.caravan.bento_min_fatigue', side_effect=lambda soda_pending=False: 480 if soda_pending else 180), \
                patch('module.resonance.caravan.bento_slot_key', return_value='2026-12-03:12'), \
                patch('module.resonance.caravan.mark_bento_done') as mark_bento:
            self.assertFalse(caravan._maybe_use_bento({}, {}, use_rest_area=True))
            caravan.use_bento_cabinet.assert_not_called()
            mark_bento.assert_not_called()

        with patch('module.resonance.caravan.is_bento_done_for_slot', return_value=False), \
                patch('module.resonance.caravan.is_rest_area_done_today', return_value=True), \
                patch('module.resonance.caravan.bento_min_fatigue', side_effect=lambda soda_pending=False: 480 if soda_pending else 180), \
                patch('module.resonance.caravan.bento_slot_key', return_value='2026-12-03:12'), \
                patch('module.resonance.caravan.mark_bento_done') as mark_bento:
            self.assertTrue(caravan._maybe_use_bento({}, {}, use_rest_area=True))
            caravan.use_bento_cabinet.assert_called_once_with()
            caravan.ui_goto_main.assert_called_once_with()
            self.mock_clear_fatigue_snapshot.assert_called_with('TEST')
            self.mock_record_live_fatigue.assert_called_with('TEST', 95)
            mark_bento.assert_called_once_with(config_name='TEST')

        # 2) Evening 18:00 slot with fatigue 80 >= 60 eats bento and records updated fatigue + slot.
        caravan._read_current_fatigue = Mock(return_value=(80, 912))
        caravan.use_bento_cabinet.reset_mock()
        caravan.ui_goto_main.reset_mock()
        with patch('module.resonance.caravan.is_bento_done_for_slot', return_value=False), \
                patch('module.resonance.caravan.is_rest_area_done_today', return_value=True), \
                patch('module.resonance.caravan.bento_min_fatigue', return_value=60), \
                patch('module.resonance.caravan.bento_slot_key', return_value='2026-12-03:18'), \
                patch('module.resonance.caravan.mark_bento_done') as mark_bento:
            self.assertTrue(caravan._maybe_use_bento({}, {}, use_rest_area=True))
            caravan.use_bento_cabinet.assert_called_once_with()
            self.mock_record_live_fatigue.assert_called_with('TEST', 20)
            mark_bento.assert_called_once_with(config_name='TEST')

    def test_caravan_market_filter_and_overflow_protection(self):
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.columba import PRESTIGE_CITIES

        prices = _sample_prices()
        profile = {'maxLot': 994, 'prestige': {c: 20 for c in PRESTIGE_CITIES}, 'roles': {}}

        def make_caravan(market_filter, overflow_protect, wait_min, cur_fatigue):
            caravan = ResonanceCaravan.__new__(ResonanceCaravan)
            caravan.device = Mock()
            caravan.config = SimpleNamespace(
                task_delay=Mock(),
                ResonanceTrade=SimpleNamespace(
                    SortBy='profit',
                    RoundTrip=False,
                    RestockBooks=0,
                    BargainPercent=0,
                    RaisePercent=0,
                    UseRamming=False,
                    UseFatigueItem='none',
                    UseBento=False,
                    ExcludedCities='武林源',
                    RefreshProfile=False,
                    MarketFilter=market_filter,
                    MarketOverflowProtect=overflow_protect,
                    MarketWaitMinutes=wait_min,
                ),
            )
            caravan.ui_ensure = Mock()
            caravan.wait_until_docked = Mock()
            caravan.ensure_profile = Mock(return_value=profile)
            caravan.get_current_city = Mock(return_value='阿妮塔发射中心')
            caravan.sell_all = Mock(return_value=True)
            caravan.buy_plan = Mock(return_value=True)
            caravan.travel_to = Mock(return_value=True)
            caravan.ui_goto_main = Mock()
            caravan._read_current_fatigue = Mock(side_effect=[(cur_fatigue, 912), (900, 912)])
            return caravan

        # 1) Cold market (<25), fatigue=200 -> sells arrived cargo first, then delays without buying
        c1 = make_caravan('good', True, 25, 200)
        with patch('module.resonance.caravan.load_trade_state', return_value={}), \
                patch('module.resonance.caravan.clear_trade_state'), \
                patch('module.resonance.caravan.fetch_prices', return_value=prices), \
                patch('module.resonance.caravan.evaluate_market_quality',
                      return_value={'index': 10.0, 'live': 12000, 'base': 11000, 'good': 21000, 'sort_by': 'profit', 'route': '阿妮塔发射中心 -> 岚心城'}):
            c1.run()
        c1.sell_all.assert_called_once()
        c1.buy_plan.assert_not_called()
        c1.travel_to.assert_not_called()
        c1.ui_goto_main.assert_called_once()
        c1.config.task_delay.assert_called_once_with(minute=25)
        self.assertEqual(self.mock_save_market_status.call_args[0][1]['status'], 'wait')
        self.assertTrue(self.mock_save_market_status.call_args[0][1]['next_check'])

        # 2) Cold market (<25), fatigue=50 <= 60, OverflowProtect=True -> runs to prevent fatigue overflow
        c2 = make_caravan('good', True, 25, 50)
        with patch('module.resonance.caravan.load_trade_state', return_value={}), \
                patch('module.resonance.caravan.save_trade_state'), \
                patch('module.resonance.caravan.clear_trade_state'), \
                patch('module.resonance.caravan.fetch_prices', return_value=prices), \
                patch('module.resonance.caravan.evaluate_market_quality',
                      return_value={'index': 10.0, 'live': 12000, 'base': 11000, 'good': 21000, 'sort_by': 'profit', 'route': '阿妮塔发射中心 -> 岚心城'}):
            c2.run()
        c2.buy_plan.assert_called_once()
        c2.travel_to.assert_called_once()
        self.assertEqual(self.mock_save_market_status.call_args_list[-2][0][1]['status'], 'overflow')

        # 3) Cold market (<25), fatigue=50 <= 60, OverflowProtect=False -> still delays
        c3 = make_caravan('good', False, 45, 50)
        with patch('module.resonance.caravan.load_trade_state', return_value={}), \
                patch('module.resonance.caravan.clear_trade_state'), \
                patch('module.resonance.caravan.fetch_prices', return_value=prices), \
                patch('module.resonance.caravan.evaluate_market_quality',
                      return_value={'index': 10.0, 'live': 12000, 'base': 11000, 'good': 21000, 'sort_by': 'profit', 'route': '阿妮塔发射中心 -> 岚心城'}):
            c3.run()
        c3.buy_plan.assert_not_called()
        c3.config.task_delay.assert_called_once_with(minute=45)
        self.assertEqual(self.mock_save_market_status.call_args[0][1]['status'], 'wait')

        # 4) Good market (>=25), fatigue=200 -> proceeds normally
        c4 = make_caravan('good', True, 25, 200)
        with patch('module.resonance.caravan.load_trade_state', return_value={}), \
                patch('module.resonance.caravan.save_trade_state'), \
                patch('module.resonance.caravan.clear_trade_state'), \
                patch('module.resonance.caravan.fetch_prices', return_value=prices), \
                patch('module.resonance.caravan.evaluate_market_quality',
                      return_value={'index': 32.5, 'live': 14250, 'base': 11000, 'good': 21000, 'sort_by': 'profit', 'route': '阿妮塔发射中心 -> 岚心城'}):
            c4.run()
        c4.buy_plan.assert_called_once()
        c4.travel_to.assert_called_once()
        self.assertEqual(self.mock_save_market_status.call_args_list[-1][0][1]['status'], 'pass')

    def test_reposition_excludes_negotiation_only_goods(self):
        from module.resonance.caravan import build_player_config, plan_next_leg
        from module.resonance.columba import PRESTIGE_CITIES, load_columba_data

        data = load_columba_data()
        profile = {'maxLot': 994, 'prestige': {c: 20 for c in PRESTIGE_CITIES}, 'roles': {}}
        cfg = SimpleNamespace(
            ResonanceTrade=SimpleNamespace(
                SortBy='profit',
                RoundTrip=False,
                RestockBooks=2,
                BargainPercent=20,
                RaisePercent=20,
                ReturnBargain=False,
                ExcludedCities='武林源',
            ),
        )
        player_cfg = build_player_config(profile, cfg, data)

        anita_prod = next(p['name'] for p in data['products_by_city']['阿妮塔发射中心'] if p.get('type') != 'Craft')
        shug_prods = [p['name'] for p in data['products_by_city']['修格里城'] if p.get('type') != 'Craft']
        neg_only_good, safe_good = shug_prods[0], shug_prods[1]
        prices = {
            anita_prod: {
                'buy': {'阿妮塔发射中心': {'price': 500, 'variation': 80, 'trend': 'down', 'time': 0}},
                'sell': {'岚心城': {'price': 15000, 'variation': 150, 'trend': 'up', 'time': 0}},
            },
            # Profitable only under 20% bargain + 20% raise, money-losing at 0% + 0%
            neg_only_good: {
                'buy': {'修格里城': {'price': 1000, 'variation': 100, 'trend': 'same', 'time': 0}},
                'sell': {'阿妮塔发射中心': {'price': 1000, 'variation': 100, 'trend': 'same', 'time': 0}},
            },
            # Still profitable at 0% + 0%
            safe_good: {
                'buy': {'修格里城': {'price': 400, 'variation': 90, 'trend': 'down', 'time': 0}},
                'sell': {'阿妮塔发射中心': {'price': 900, 'variation': 120, 'trend': 'up', 'time': 0}},
            },
        }

        repo = plan_next_leg('修格里城', prices, player_cfg, 'profit', data)
        self.assertTrue(repo['is_reposition'])
        self.assertEqual((repo['from_city'], repo['to_city']), ('修格里城', '阿妮塔发射中心'))
        bought_names = [item['name'] for item in repo['leg']['combinations']]
        self.assertEqual(bought_names, [safe_good])
        self.assertNotIn(neg_only_good, bought_names)
        self.assertLess(repo['leg']['combinations'][0]['single_profit'], 600)

    def test_unreadable_fatigue_delays_without_overflow_bypass_or_buying(self):
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.columba import PRESTIGE_CITIES

        prices = _sample_prices()
        profile = {'maxLot': 994, 'prestige': {c: 20 for c in PRESTIGE_CITIES}, 'roles': {}}

        probe = ResonanceCaravan.__new__(ResonanceCaravan)
        probe.device = Mock()
        probe.enter_exchange = Mock()
        probe.read_fatigue = Mock(return_value=None)
        self.assertIsNone(probe._read_current_fatigue({}))
        probe.enter_exchange.assert_called_once()
        self.assertEqual(probe.read_fatigue.call_count, 4)
        self.assertEqual(probe.device.screenshot.call_count, 2)

        caravan = ResonanceCaravan.__new__(ResonanceCaravan)
        caravan.device = Mock()
        caravan.config = SimpleNamespace(
            task_delay=Mock(),
            ResonanceTrade=SimpleNamespace(
                SortBy='profit',
                RoundTrip=False,
                RestockBooks=0,
                BargainPercent=0,
                RaisePercent=0,
                UseRamming=False,
                UseFatigueItem='none',
                UseBento=False,
                ExcludedCities='武林源',
                RefreshProfile=False,
                MarketFilter='good',
                MarketOverflowProtect=True,
                MarketWaitMinutes=30,
            ),
        )
        caravan.ui_ensure = Mock()
        caravan.wait_until_docked = Mock()
        caravan.ensure_profile = Mock(return_value=profile)
        caravan.get_current_city = Mock(return_value='阿妮塔发射中心')
        caravan.sell_all = Mock(return_value=False)
        caravan.buy_plan = Mock()
        caravan.travel_to = Mock()
        caravan.ui_goto_main = Mock()
        caravan._read_current_fatigue = Mock(return_value=None)

        with patch('module.resonance.caravan.load_trade_state', return_value={}), \
                patch('module.resonance.caravan.clear_trade_state'), \
                patch('module.resonance.caravan.fetch_prices', return_value=prices):
            caravan.run()

        caravan.buy_plan.assert_not_called()
        caravan.travel_to.assert_not_called()
        caravan.ui_goto_main.assert_called_once()
        caravan.config.task_delay.assert_called_once_with(minute=10)

    def test_atomic_fatigue_gate_blocks_before_buying_and_reserves_drive_plus_sell(self):
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.columba import PRESTIGE_CITIES

        prices = _sample_prices()
        profile = {'maxLot': 994, 'prestige': {c: 20 for c in PRESTIGE_CITIES}, 'roles': {}}

        def make_caravan(fatigue_seq):
            caravan = ResonanceCaravan.__new__(ResonanceCaravan)
            caravan.device = Mock()
            caravan.config = SimpleNamespace(
                task_delay=Mock(),
                ResonanceTrade=SimpleNamespace(
                    SortBy='profit',
                    RoundTrip=False,
                    RestockBooks=2,
                    BargainPercent=20,
                    RaisePercent=20,
                    ReturnBargain=False,
                    UseRamming=False,
                    UseFatigueItem='none',
                    UseBento=False,
                    ExcludedCities='武林源',
                    RefreshProfile=False,
                ),
            )
            caravan.ui_ensure = Mock()
            caravan.wait_until_docked = Mock()
            caravan.ensure_profile = Mock(return_value=profile)
            caravan.get_current_city = Mock(return_value='阿妮塔发射中心')
            caravan.sell_all = Mock(return_value=False)
            caravan.buy_plan = Mock(return_value=True)
            caravan.travel_to = Mock(return_value=True)
            caravan.ui_goto_main = Mock()
            caravan._read_current_fatigue = Mock(side_effect=fatigue_seq)
            return caravan

        # remaining=100 (< atomic 71+44+44+4=163) must stop BEFORE buying or using restock books
        c_low = make_caravan([(812, 912)])
        with patch('module.resonance.caravan.load_trade_state', return_value={}), \
                patch('module.resonance.caravan.clear_trade_state'), \
                patch('module.resonance.caravan.fetch_prices', return_value=prices):
            c_low.run()
        c_low.buy_plan.assert_not_called()
        c_low.travel_to.assert_not_called()
        c_low.config.task_delay.assert_called_once()

        # remaining=200 (>= 163) runs leg and passes reserve_fatigue = drive(71) + sell(44) + buf(4) = 119
        c_ok = make_caravan([(712, 912), (890, 912)])
        with patch('module.resonance.caravan.load_trade_state', return_value={}), \
                patch('module.resonance.caravan.save_trade_state'), \
                patch('module.resonance.caravan.clear_trade_state'), \
                patch('module.resonance.caravan.fetch_prices', return_value=prices):
            c_ok.run()
        c_ok.buy_plan.assert_called_once()
        self.assertEqual(c_ok.buy_plan.call_args[1]['reserve_fatigue'], 119)
        c_ok.travel_to.assert_called_once()

    def _wilderness_leg_opts(self, data, route_mode='auto'):
        return (
            'profit', 20, 20, False, False, 'none', False, False, False, {}, route_mode, None, False,
            ('all', False, 30), data,
        )

    def _wilderness_plan(self, origin='阿妮塔发射中心', target='岚心城', combinations=None):
        return {
            'from_city': origin, 'to_city': target,
            'leg': {'fatigue': 71, 'profit': 120, 'restock': 2,
                    'combinations': [{'name': 'test_good'}] if combinations is None else combinations},
            'is_reposition': False, 'is_return': False,
        }

    def test_manual_crossing_stops_once_and_preserves_original_trade_state(self):
        from module.resonance.caravan import ResonanceCaravan, _calc_fatigue, safe_negotiation_budget
        from module.resonance.columba import load_columba_data

        data = load_columba_data()
        caravan = ResonanceCaravan.__new__(ResonanceCaravan)
        caravan.config = SimpleNamespace(
            config_name='TEST',
            task_delay=Mock(),
            ResonanceTrade=SimpleNamespace(RecycleAtWilderness=True, RaisePercent=20),
        )
        caravan.sell_all = Mock(return_value=False)
        caravan.buy_plan = Mock(return_value=True)
        caravan._last_restock_used = 1
        caravan._read_current_fatigue = Mock(return_value=(0, 912))
        caravan._check_market_gate = Mock(return_value=True)
        caravan._plan_leg_for_mode = Mock(return_value=self._wilderness_plan())
        caravan._garbage_cleaned_today = Mock(return_value=False)
        caravan.recycle_wilderness_garbage = Mock(return_value=True)
        caravan._clean_island_friends_at_wilderness = Mock(return_value=2)
        caravan._mark_garbage_cleaned = Mock()
        caravan.get_current_city = Mock(side_effect=['荒原站', '荒原站', '岚心城'])
        caravan.travel_to = Mock(return_value=True)
        caravan.ui_goto_main = Mock()
        state = {}

        with patch('module.resonance.caravan.save_trade_state') as save_state:
            next_city, _ = caravan._execute_one_leg('阿妮塔发射中心', {}, {'roles': {}}, state,
                                                    self._wilderness_leg_opts(data, route_mode='manual'))

        self.assertEqual(next_city, '岚心城')
        self.assertEqual(caravan.travel_to.call_args_list, [
            call('荒原站', use_ramming=False, configure_assist=True),
            call('岚心城', use_ramming=False, configure_assist=False),
        ])
        caravan.sell_all.assert_called_once_with(raise_target=0)  # only the initial dock sale
        caravan.buy_plan.assert_called_once()
        self.assertEqual(caravan.recycle_wilderness_garbage.call_count, 2)
        caravan._clean_island_friends_at_wilderness.assert_called_once_with()
        caravan._mark_garbage_cleaned.assert_called_once_with('TEST')
        split_drive = (_calc_fatigue('阿妮塔发射中心', '荒原站', {}, data)
                       + _calc_fatigue('荒原站', '岚心城', {}, data))
        self.assertEqual(caravan.buy_plan.call_args[1]['reserve_fatigue'],
                         split_drive + safe_negotiation_budget(20) + 4)
        self.assertEqual(state, {
            'bought_city': '阿妮塔发射中心', 'target_city': '岚心城', 'negotiate_sell': True,
            'expected_profit': 120, 'sell_raise_target': 20, 'restock_used': 1,
            'via_wilderness': True, 'wilderness_done': True,
            'leg': {'route_mode': 'manual', 'expected_profit': 120, 'fatigue_before': None},
        })
        self.assertEqual(save_state.call_count, 2)  # post-buy checkpoint, then completed wilderness stop
        self.assertTrue(save_state.call_args_list[-1][1]['wilderness_done'])

    def test_wilderness_split_fatigue_blocks_before_buy_when_direct_leg_would_fit(self):
        from module.resonance.caravan import ResonanceCaravan, _calc_fatigue
        from module.resonance.columba import load_columba_data

        data = load_columba_data()
        split_drive = (_calc_fatigue('阿妮塔发射中心', '荒原站', {}, data)
                       + _calc_fatigue('荒原站', '岚心城', {}, data))
        self.assertGreater(split_drive, 71)
        caravan = ResonanceCaravan.__new__(ResonanceCaravan)
        caravan.config = SimpleNamespace(
            config_name='TEST',
            task_delay=Mock(),
            ResonanceTrade=SimpleNamespace(RecycleAtWilderness=True, RaisePercent=20),
        )
        caravan.sell_all = Mock(return_value=False)
        caravan.buy_plan = Mock(return_value=True)
        caravan._read_current_fatigue = Mock(return_value=(737, 912))  # 175: direct needs 163, split needs 182
        caravan._check_market_gate = Mock(return_value=True)
        caravan._plan_leg_for_mode = Mock(return_value=self._wilderness_plan())
        caravan._garbage_cleaned_today = Mock(return_value=False)
        caravan._schedule_fatigue_wait = Mock()
        caravan.travel_to = Mock()

        with patch('module.resonance.caravan.save_trade_state'):
            result = caravan._execute_one_leg('阿妮塔发射中心', {}, {'roles': {}}, {},
                                              self._wilderness_leg_opts(data))

        self.assertEqual(result, (None, False))
        caravan.buy_plan.assert_not_called()
        caravan.travel_to.assert_not_called()
        self.assertEqual(caravan._schedule_fatigue_wait.call_args[0][2], split_drive + 44 + 44 + 4)

    def test_switch_off_skips_cleanup_and_keeps_direct_travel(self):
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.columba import load_columba_data

        data = load_columba_data()
        caravan = ResonanceCaravan.__new__(ResonanceCaravan)
        caravan.config = SimpleNamespace(
            config_name='TEST',
            task_delay=Mock(),
            ResonanceTrade=SimpleNamespace(RecycleAtWilderness=False, RaisePercent=20),
        )
        caravan.sell_all = Mock(return_value=False)
        caravan.buy_plan = Mock(return_value=False)
        caravan._read_current_fatigue = Mock(return_value=(0, 912))
        caravan._check_market_gate = Mock(return_value=True)
        caravan._plan_leg_for_mode = Mock(return_value=self._wilderness_plan(combinations=[]))
        caravan._garbage_cleaned_today = Mock()
        caravan.recycle_wilderness_garbage = Mock()
        caravan.get_current_city = Mock()
        caravan.travel_to = Mock(return_value=True)
        state = {}

        with patch('module.resonance.caravan.save_trade_state') as save_state:
            next_city, _ = caravan._execute_one_leg('阿妮塔发射中心', {}, {'roles': {}}, state,
                                                    self._wilderness_leg_opts(data))

        self.assertEqual(next_city, '岚心城')
        caravan.travel_to.assert_called_once_with('岚心城', use_ramming=False, configure_assist=True)
        caravan._garbage_cleaned_today.assert_not_called()
        caravan.recycle_wilderness_garbage.assert_not_called()
        caravan.get_current_city.assert_not_called()
        self.assertEqual(state, {})
        save_state.assert_not_called()

    def test_already_docked_at_wilderness_cleans_before_empty_departure(self):
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.columba import load_columba_data

        data = load_columba_data()
        events = []
        caravan = ResonanceCaravan.__new__(ResonanceCaravan)
        caravan.config = SimpleNamespace(
            config_name='TEST',
            task_delay=Mock(),
            ResonanceTrade=SimpleNamespace(RecycleAtWilderness=True, RaisePercent=20),
        )
        caravan.sell_all = Mock(return_value=False)
        caravan.buy_plan = Mock()
        caravan._read_current_fatigue = Mock(return_value=(0, 912))
        caravan._check_market_gate = Mock(return_value=True)
        caravan._plan_leg_for_mode = Mock(return_value=self._wilderness_plan('荒原站', '岚心城', combinations=[]))
        caravan._garbage_cleaned_today = Mock(return_value=False)
        caravan.recycle_wilderness_garbage = Mock(side_effect=lambda: events.append('clean') or True)
        caravan._clean_island_friends_at_wilderness = Mock(side_effect=lambda: events.append('island_clean') or 1)
        caravan._mark_garbage_cleaned = Mock()
        caravan.get_current_city = Mock(return_value='荒原站')
        caravan.travel_to = Mock(side_effect=lambda city, **kw: events.append(city) or True)
        state = {}

        with patch('module.resonance.caravan.save_trade_state') as save_state:
            next_city, _ = caravan._execute_one_leg('荒原站', {}, {'roles': {}}, state,
                                                    self._wilderness_leg_opts(data))

        self.assertEqual(next_city, '岚心城')
        self.assertEqual(events, ['clean', 'island_clean', 'clean', '岚心城'])
        self.assertEqual(state, {})
        self.assertEqual(save_state.call_count, 0)
        caravan._mark_garbage_cleaned.assert_called_once_with('TEST')

    def test_wilderness_cleanup_failure_retries_without_marking_or_losing_pending_state(self):
        from module.exception import TaskFailed
        from module.resonance.caravan import ResonanceCaravan, load_trade_state, save_trade_state

        with tempfile.TemporaryDirectory() as tmp:
            state_path = os.path.join(tmp, 'trade_state.json')
            save_trade_state('阿妮塔发射中心', '岚心城', negotiate_sell=True, expected_profit=120,
                             sell_raise_target=20, restock_used=2, path=state_path, via_wilderness=True)
            pending = load_trade_state(state_path)
            caravan = ResonanceCaravan.__new__(ResonanceCaravan)
            caravan.config = SimpleNamespace(
                config_name='TEST',
                task_delay=Mock(),
                ResonanceTrade=SimpleNamespace(RecycleAtWilderness=True),
            )
            caravan._garbage_cleaned_today = Mock(return_value=False)
            caravan.recycle_wilderness_garbage = Mock(return_value=False)
            caravan._mark_garbage_cleaned = Mock()
            caravan.get_current_city = Mock(return_value='荒原站')
            caravan.ui_goto_main = Mock()

            with patch.object(caravan, '_trade_state_file', return_value=state_path), \
                    self.assertRaises(TaskFailed):
                caravan._finish_wilderness_stop(pending, 'TEST')

            self.assertEqual(caravan.recycle_wilderness_garbage.call_count, 2)
            caravan._mark_garbage_cleaned.assert_not_called()
            caravan.config.task_delay.assert_called_once_with(minute=10)
            reloaded = load_trade_state(state_path)
            self.assertTrue(reloaded['via_wilderness'])
            self.assertFalse(reloaded['wilderness_done'])
            self.assertEqual(reloaded['restock_used'], 2)
            self.assertEqual(reloaded['target_city'], '岚心城')

    def test_pending_empty_transit_resumes_from_wilderness_without_reselling_or_recleaning(self):
        from module.resonance.caravan import ResonanceCaravan, load_trade_state, save_trade_state
        from module.resonance.columba import load_columba_data

        data = load_columba_data()
        with tempfile.TemporaryDirectory() as tmp:
            state_path = os.path.join(tmp, 'trade_state.json')
            save_trade_state('阿妮塔发射中心', '岚心城', path=state_path, via_wilderness=True)
            pending = load_trade_state(state_path)
            caravan = ResonanceCaravan.__new__(ResonanceCaravan)
            caravan.config = SimpleNamespace(
                config_name='TEST',
                task_delay=Mock(),
                ResonanceTrade=SimpleNamespace(RecycleAtWilderness=False, RaisePercent=20),
            )
            caravan._read_current_fatigue = Mock(return_value=(0, 912))
            caravan.recycle_wilderness_garbage = Mock()
            caravan._mark_garbage_cleaned = Mock()
            caravan.get_current_city = Mock(side_effect=['荒原站', '岚心城'])
            caravan.travel_to = Mock(return_value=True)
            caravan.sell_all = Mock()
            caravan.buy_plan = Mock()

            with patch.object(caravan, '_trade_state_file', return_value=state_path):
                result = caravan._resume_pending_transit('荒原站', pending, False, 'none', False, data)

            self.assertEqual(result, ('岚心城', True))
            caravan.travel_to.assert_called_once_with('岚心城', use_ramming=False, configure_assist=True)
            caravan.sell_all.assert_not_called()
            caravan.buy_plan.assert_not_called()
            caravan.recycle_wilderness_garbage.assert_not_called()
            reloaded = load_trade_state(state_path)
            self.assertTrue(reloaded['wilderness_done'])
            self.assertEqual(reloaded['target_city'], '岚心城')

            caravan.recycle_wilderness_garbage.reset_mock()
            caravan.travel_to.reset_mock()
            caravan.get_current_city.reset_mock(side_effect=True)
            caravan.get_current_city.side_effect = ['岚心城']
            caravan._resume_pending_transit('荒原站', reloaded, False, 'none', False, data)
            caravan.recycle_wilderness_garbage.assert_not_called()
            caravan.travel_to.assert_called_once_with('岚心城', use_ramming=False, configure_assist=True)

            legacy_direct = dict(reloaded, via_wilderness=False, wilderness_done=False)
            caravan.travel_to.reset_mock()
            caravan.get_current_city.reset_mock()
            with patch('module.resonance.caravan.save_trade_state') as save_state:
                self.assertEqual(caravan._resume_pending_transit('荒原站', legacy_direct, False, 'none', False, data),
                                 ('荒原站', False))
            caravan.sell_all.assert_not_called()
            caravan.travel_to.assert_not_called()
            caravan.get_current_city.assert_not_called()
            save_state.assert_not_called()

            wilderness_target = dict(reloaded, target_city='荒原站', via_wilderness=False, wilderness_done=False)
            with patch('module.resonance.caravan.save_trade_state') as save_state:
                self.assertEqual(caravan._resume_pending_transit('荒原站', wilderness_target, False, 'none', False, data),
                                 ('荒原站', False))
            caravan.travel_to.assert_not_called()
            caravan.get_current_city.assert_not_called()
            save_state.assert_not_called()

    def test_pending_committed_transit_keeps_wilderness_after_switch_off(self):
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.columba import load_columba_data
        from module.resonance.route import _calc_fatigue
        from module.resonance.smart_state import DRIVE_FATIGUE_BUFFER, safe_negotiation_budget

        data = load_columba_data()
        caravan = ResonanceCaravan.__new__(ResonanceCaravan)
        caravan.config = SimpleNamespace(
            config_name='TEST',
            task_delay=Mock(),
            ResonanceTrade=SimpleNamespace(RecycleAtWilderness=False, RaisePercent=20),
        )
        caravan._read_current_fatigue = Mock(return_value=(0, 912))
        caravan._ensure_fatigue_for_leg = Mock(return_value=True)
        caravan.get_current_city = Mock(side_effect=['荒原站', '岚心城'])
        caravan.travel_to = Mock(return_value=True)
        caravan.sell_all = Mock()
        caravan.buy_plan = Mock()
        caravan.recycle_wilderness_garbage = Mock()
        caravan._garbage_cleaned_today = Mock()
        state = {'bought_city': '阿妮塔发射中心', 'target_city': '岚心城', 'negotiate_sell': True,
                 'expected_profit': 120, 'sell_raise_target': 20, 'restock_used': 2,
                 'via_wilderness': True, 'wilderness_done': False}

        with patch('module.resonance.caravan.save_trade_state') as save_state:
            result = caravan._resume_pending_transit('阿妮塔发射中心', state, True, 'none', False, data)

        self.assertEqual(result, ('岚心城', True))
        self.assertEqual(caravan.travel_to.call_args_list, [
            call('荒原站', use_ramming=True, configure_assist=True),
            call('岚心城', use_ramming=True, configure_assist=False),
        ])
        split_drive = (_calc_fatigue('阿妮塔发射中心', '荒原站', {}, data)
                       + _calc_fatigue('荒原站', '岚心城', {}, data))
        self.assertEqual(caravan._ensure_fatigue_for_leg.call_args_list[0], call(
            0, 912, split_drive + safe_negotiation_budget(20) + DRIVE_FATIGUE_BUFFER, 'none', False))
        self.assertEqual(caravan._ensure_fatigue_for_leg.call_count, 2)
        caravan.sell_all.assert_not_called()
        caravan.buy_plan.assert_not_called()
        caravan.recycle_wilderness_garbage.assert_not_called()
        caravan._garbage_cleaned_today.assert_not_called()
        self.assertEqual(state['target_city'], '岚心城')
        self.assertEqual(state['restock_used'], 2)
        self.assertTrue(save_state.call_args[1]['via_wilderness'])
        self.assertTrue(save_state.call_args[1]['wilderness_done'])

    def test_pending_direct_legacy_resume_keeps_old_gate_without_arrival_ocr_or_state_write(self):
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.columba import load_columba_data
        from module.resonance.route import _calc_fatigue
        from module.resonance.smart_state import DRIVE_FATIGUE_BUFFER

        data = load_columba_data()
        caravan = ResonanceCaravan.__new__(ResonanceCaravan)
        caravan.config = SimpleNamespace(
            config_name='TEST',
            task_delay=Mock(),
            ResonanceTrade=SimpleNamespace(RecycleAtWilderness=False, RaisePercent=20),
        )
        caravan._read_current_fatigue = Mock(return_value=(0, 912))
        caravan._ensure_fatigue_for_leg = Mock(return_value=True)
        caravan.get_current_city = Mock()
        caravan.travel_to = Mock(return_value=True)
        state = {'bought_city': '阿妮塔发射中心', 'target_city': '岚心城', 'negotiate_sell': True,
                 'expected_profit': 120, 'sell_raise_target': 20, 'restock_used': 2,
                 'via_wilderness': False, 'wilderness_done': False}

        with patch('module.resonance.caravan.save_trade_state') as save_state:
            result = caravan._resume_pending_transit('阿妮塔发射中心', state, True, 'none', False, data,
                                                     player_cfg={'roles': {}})

        self.assertEqual(result, ('岚心城', True))
        caravan.travel_to.assert_called_once_with('岚心城', use_ramming=True, configure_assist=True)
        caravan._ensure_fatigue_for_leg.assert_called_once_with(
            0, 912, _calc_fatigue('阿妮塔发射中心', '岚心城', {}, data) + DRIVE_FATIGUE_BUFFER,
            'none', False)
        caravan.get_current_city.assert_not_called()
        save_state.assert_not_called()
        self.assertEqual(state['restock_used'], 2)
        self.assertFalse(state['via_wilderness'])

    def test_pending_cargo_at_unexpected_city_is_not_sold(self):
        from module.exception import TaskFailed
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.columba import load_columba_data

        caravan = ResonanceCaravan.__new__(ResonanceCaravan)
        caravan.config = SimpleNamespace(config_name='TEST', task_delay=Mock())
        caravan.ui_goto_main = Mock()
        caravan.sell_all = Mock()
        state = {'bought_city': '阿妮塔发射中心', 'target_city': '岚心城', 'expected_profit': 120}
        with self.assertRaises(TaskFailed):
            caravan._execute_one_leg('曼德矿场', {}, {'roles': {}}, state,
                                     self._wilderness_leg_opts(load_columba_data()))
        caravan.sell_all.assert_not_called()
        caravan.config.task_delay.assert_called_once_with(minute=10)
        self.assertEqual(state['target_city'], '岚心城')

    def test_wilderness_as_real_destination_cleans_before_selling(self):
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.columba import load_columba_data

        data = load_columba_data()
        events = []
        caravan = ResonanceCaravan.__new__(ResonanceCaravan)
        caravan.config = SimpleNamespace(
            config_name='TEST',
            task_delay=Mock(),
            ResonanceTrade=SimpleNamespace(RecycleAtWilderness=True, RaisePercent=20),
        )
        caravan._garbage_cleaned_today = Mock(return_value=False)
        caravan.recycle_wilderness_garbage = Mock(side_effect=lambda: events.append('clean') or True)
        caravan._clean_island_friends_at_wilderness = Mock(side_effect=lambda: events.append('island_clean') or 2)
        caravan._mark_garbage_cleaned = Mock()
        caravan.get_current_city = Mock(return_value='荒原站')
        caravan.sell_all = Mock(side_effect=lambda **kw: events.append('sell') or True)
        caravan._last_sell_image = object()
        caravan._read_current_fatigue = Mock(return_value=(0, 912))
        caravan._check_market_gate = Mock(return_value=False)
        caravan.buy_plan = Mock()
        caravan.travel_to = Mock()
        state = {'bought_city': '阿妮塔发射中心', 'target_city': '荒原站', 'negotiate_sell': True,
                 'expected_profit': 120, 'sell_raise_target': 20, 'restock_used': 2}

        with patch('module.resonance.caravan.read_sell_profit', return_value=120), \
                patch('module.resonance.caravan.clear_trade_state'):
            result = caravan._execute_one_leg('荒原站', {}, {'roles': {}}, state,
                                              self._wilderness_leg_opts(data))

        self.assertEqual(result, (None, False))
        self.assertEqual(events, ['clean', 'island_clean', 'clean', 'sell'])
        caravan.sell_all.assert_called_once_with(raise_target=20)
        caravan.buy_plan.assert_not_called()
        caravan.travel_to.assert_not_called()
        self.assertEqual(state, {})

    def test_smart_endgame_rechecks_crossing_and_uses_split_fatigue_budget(self):
        from module.resonance.caravan import ResonanceCaravan, _calc_fatigue, leg_atomic_fatigue_budget
        from module.resonance.columba import load_columba_data

        data = load_columba_data()
        initial = self._wilderness_plan('阿妮塔发射中心', '曼德矿场')
        initial.update({'is_smart_cycle': True, 'bargain_target': 0, 'raise_target': 0,
                        'atomic_fatigue': leg_atomic_fatigue_budget(71, 0, 0),
                        'cycle': {'book_weight': 30, 'neg_fatigue': None}})
        endgame = self._wilderness_plan()
        endgame.update({'is_smart_cycle': True, 'bargain_target': 20, 'raise_target': 20,
                        'expected_neg_fatigue': 1, 'atomic_fatigue': leg_atomic_fatigue_budget(71, 20, 20),
                        'cycle': {'book_weight': 30, 'neg_fatigue': None}})
        caravan = ResonanceCaravan.__new__(ResonanceCaravan)
        caravan.config = SimpleNamespace(
            config_name='TEST',
            task_delay=Mock(),
            ResonanceTrade=SimpleNamespace(RecycleAtWilderness=True, RaisePercent=20),
        )
        caravan.sell_all = Mock(return_value=False)
        caravan.buy_plan = Mock(return_value=True)
        caravan._last_restock_used = 1
        caravan._read_current_fatigue = Mock(return_value=(0, 912))
        caravan._check_market_gate = Mock(return_value=True)
        caravan._plan_leg_for_mode = Mock(return_value=initial)
        caravan._garbage_cleaned_today = Mock(return_value=False)
        caravan.recycle_wilderness_garbage = Mock(return_value=True)
        caravan._clean_island_friends_at_wilderness = Mock(return_value=1)
        caravan._mark_garbage_cleaned = Mock()
        caravan.get_current_city = Mock(side_effect=['荒原站', '荒原站', '岚心城'])
        caravan.travel_to = Mock(return_value=True)
        caravan._has_or_recover_fatigue = Mock(side_effect=[False, True, True])
        state = {}

        with patch('module.resonance.caravan.plan_smart_endgame_leg', return_value=endgame), \
                patch('module.resonance.caravan.save_trade_state'):
            next_city, _ = caravan._execute_one_leg('阿妮塔发射中心', {}, {'roles': {}}, state,
                                                    self._wilderness_leg_opts(data, route_mode='smart_cycle'))

        self.assertEqual(next_city, '岚心城')
        split_drive = (_calc_fatigue('阿妮塔发射中心', '荒原站', {}, data)
                       + _calc_fatigue('荒原站', '岚心城', {}, data))
        self.assertEqual(caravan._has_or_recover_fatigue.call_args_list[1][0][2],
                         leg_atomic_fatigue_budget(split_drive, 20, 20))
        self.assertTrue(state['via_wilderness'])
        self.assertEqual([c[0][0] for c in caravan.travel_to.call_args_list], ['荒原站', '岚心城'])

    def _wilderness_caravan(self):
        from module.resonance.caravan import ResonanceCaravan

        caravan = ResonanceCaravan.__new__(ResonanceCaravan)
        caravan.config = SimpleNamespace(
            config_name='TEST',
            task_delay=Mock(),
            ResonanceTrade=SimpleNamespace(RecycleAtWilderness=True, RaisePercent=20),
        )
        caravan.sell_all = Mock(return_value=False)
        caravan.buy_plan = Mock(return_value=True)
        caravan._last_restock_used = 1
        caravan._read_current_fatigue = Mock(return_value=(0, 912))
        caravan._check_market_gate = Mock(return_value=True)
        caravan._plan_leg_for_mode = Mock(return_value=self._wilderness_plan())
        caravan._garbage_cleaned_today = Mock(return_value=False)
        caravan.recycle_wilderness_garbage = Mock(return_value=True)
        caravan._clean_island_friends_at_wilderness = Mock(return_value=1)
        caravan._mark_garbage_cleaned = Mock()
        caravan.get_current_city = Mock(side_effect=['荒原站', '荒原站', '岚心城'])
        caravan.travel_to = Mock(return_value=True)
        caravan.ui_goto_main = Mock()
        return caravan

    def test_run_cleans_initial_wilderness_before_rest_area_departure(self):
        from module.exception import TaskFailed
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.columba import PRESTIGE_CITIES, load_columba_data
        from module.resonance.fatigue import nearest_rest_area_city

        data = load_columba_data()
        profile = {'maxLot': 994, 'prestige': {c: 20 for c in PRESTIGE_CITIES}, 'roles': {}}
        rest_city = nearest_rest_area_city('荒原站', {}, data)[0]

        for cleanup_ok in (True, False):
            with self.subTest(cleanup_ok=cleanup_ok):
                events = []
                caravan = ResonanceCaravan.__new__(ResonanceCaravan)
                caravan.config = SimpleNamespace(
                    config_name='TEST',
                    task_delay=Mock(),
                    ResonanceTrade=SimpleNamespace(
                        RecycleAtWilderness=True,
                        UseRestArea=True,
                        UseFatigueItem='none',
                        UseBento=False,
                        RefreshProfile=False,
                        MarketFilter='all',
                        MarketOverflowProtect=False,
                        MarketWaitMinutes=30,
                        RaisePercent=20,
                    ),
                )
                caravan.ui_ensure = Mock()
                caravan.wait_until_docked = Mock()
                caravan.ensure_profile = Mock(return_value=profile)
                caravan.get_current_city = Mock(return_value='荒原站')
                caravan._garbage_cleaned_today = Mock(return_value=False)
                caravan.recycle_wilderness_garbage = Mock(side_effect=lambda: events.append('clean') or cleanup_ok)
                caravan._clean_island_friends_at_wilderness = Mock(side_effect=lambda: events.append('island_clean') or 1)
                caravan._mark_garbage_cleaned = Mock()
                caravan._read_current_fatigue = Mock(side_effect=[(350, 912), (350, 912)])
                caravan.sell_all = Mock(return_value=False)
                caravan.travel_to = Mock(side_effect=lambda city, **kw: events.append(city) or True)
                caravan.drink_rest_area_soda = Mock(return_value=(6, False, (50, 912)))
                caravan._check_market_gate = Mock(return_value=False)
                caravan.ui_goto_main = Mock()

                with patch('module.resonance.caravan.load_trade_state', return_value={}), \
                        patch('module.resonance.caravan.clear_trade_state'), \
                        patch('module.resonance.caravan.fetch_prices', return_value=_sample_prices()), \
                        patch('module.resonance.caravan.is_rest_area_done_today', side_effect=[False, True]), \
                        patch('module.resonance.caravan.mark_rest_area_done'):
                    if cleanup_ok:
                        caravan.run()
                        self.assertEqual(events, ['clean', 'island_clean', 'clean', rest_city])
                        caravan._mark_garbage_cleaned.assert_called_once_with('TEST')
                        caravan.drink_rest_area_soda.assert_called_once_with(max_drinks=6)
                    else:
                        with self.assertRaises(TaskFailed):
                            caravan.run()
                        self.assertEqual(events, ['clean', 'clean'])
                        caravan._clean_island_friends_at_wilderness.assert_not_called()
                        caravan._mark_garbage_cleaned.assert_not_called()
                        caravan.travel_to.assert_not_called()
                        caravan.drink_rest_area_soda.assert_not_called()
                        caravan.config.task_delay.assert_called_once_with(minute=10)

    def test_run_pending_via_wrong_city_never_sells_during_rest_area_recovery(self):
        from module.exception import TaskFailed
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.columba import PRESTIGE_CITIES, load_columba_data

        profile = {'maxLot': 994, 'prestige': {c: 20 for c in PRESTIGE_CITIES}, 'roles': {}}
        pending = {'bought_city': '阿妮塔发射中心', 'target_city': '岚心城', 'negotiate_sell': True,
                   'expected_profit': 120, 'restock_used': 1, 'via_wilderness': True,
                   'wilderness_done': True}
        caravan = ResonanceCaravan.__new__(ResonanceCaravan)
        caravan.device = Mock()
        caravan.ui_any_page_appear = Mock(return_value=True)
        caravan.config = SimpleNamespace(
            config_name='TEST',
            task_delay=Mock(),
            ResonanceTrade=SimpleNamespace(
                RecycleAtWilderness=False,
                UseRestArea=True,
                UseFatigueItem='none',
                UseBento=False,
                RefreshProfile=False,
            ),
        )
        caravan.ui_ensure = Mock()
        caravan.wait_until_docked = Mock()
        caravan.ensure_profile = Mock(return_value=profile)
        caravan.get_current_city = Mock(return_value='曼德矿场')
        caravan._maybe_drink_rest_area = Mock()
        caravan.travel_to = Mock()
        caravan.sell_all = Mock()
        caravan.ui_goto_main = Mock()

        with patch('module.resonance.caravan.load_trade_state', return_value=dict(pending)), \
                patch('module.resonance.caravan.clear_trade_state') as clear_state, \
                patch('module.resonance.caravan.fetch_prices', return_value=_sample_prices()), \
                self.assertRaises(TaskFailed):
            caravan.run()

        caravan._maybe_drink_rest_area.assert_not_called()
        caravan.travel_to.assert_not_called()
        caravan.sell_all.assert_not_called()
        clear_state.assert_not_called()
        caravan.config.task_delay.assert_called_once_with(minute=10)
        self.assertEqual(pending['target_city'], '岚心城')
        self.assertEqual(pending['restock_used'], 1)
        self.assertTrue(pending['via_wilderness'])

    def test_smart_atomic_budget_priority_and_crossing_extra_drive(self):
        from module.resonance.caravan import ResonanceCaravan, _calc_fatigue
        from module.resonance.columba import load_columba_data

        data = load_columba_data()
        caravan = self._wilderness_caravan()
        plan = self._wilderness_plan()
        plan.update({'is_smart_cycle': True, 'bargain_target': 20, 'raise_target': 20, 'atomic_fatigue': 321})
        split_drive = (_calc_fatigue('阿妮塔发射中心', '荒原站', {}, data)
                       + _calc_fatigue('荒原站', '岚心城', {}, data))

        self.assertEqual(caravan._plan_needed_fatigue(plan, {'roles': {}}, data, False, 20, 20, False), 321)
        self.assertEqual(caravan._plan_needed_fatigue(plan, {'roles': {}}, data, True, 20, 20, False),
                         321 + split_drive - 71)

    def test_crossing_wrong_arrival_never_sells_and_preserves_pending_state(self):
        from module.exception import TaskFailed
        from module.resonance.caravan import load_trade_state
        from module.resonance.columba import load_columba_data

        data = load_columba_data()
        with tempfile.TemporaryDirectory() as tmp:
            state_path = os.path.join(tmp, 'trade_state.json')
            caravan = self._wilderness_caravan()
            caravan.get_current_city = Mock(side_effect=['荒原站', '荒原站', '曼德矿场'])

            with patch('module.resonance.caravan.clear_trade_state') as clear_state, \
                    patch.object(caravan, '_trade_state_file', return_value=state_path), \
                    self.assertRaises(TaskFailed):
                caravan._execute_one_leg('阿妮塔发射中心', {}, {'roles': {}}, {},
                                         self._wilderness_leg_opts(data))

            self.assertEqual([c[0][0] for c in caravan.travel_to.call_args_list], ['荒原站', '岚心城'])
            self.assertEqual(caravan.get_current_city.call_args_list, [call(), call(), call()])
            caravan.sell_all.assert_called_once_with(raise_target=0)
            caravan.buy_plan.assert_called_once()
            clear_state.assert_called_once_with(state_path)
            caravan.config.task_delay.assert_called_once_with(minute=10)
            reloaded = load_trade_state(state_path)
            self.assertEqual(reloaded['target_city'], '岚心城')
            self.assertEqual(reloaded['restock_used'], 1)
            self.assertTrue(reloaded['negotiate_sell'])
            self.assertTrue(reloaded['via_wilderness'])
            self.assertTrue(reloaded['wilderness_done'])

    def test_crossing_wilderness_exit_rechecks_unreadable_or_exhausted_fatigue(self):
        from module.resonance.caravan import load_trade_state
        from module.resonance.columba import load_columba_data
        from module.resonance.route import _calc_fatigue
        from module.resonance.smart_state import DRIVE_FATIGUE_BUFFER, safe_negotiation_budget

        data = load_columba_data()
        for exit_fatigue in (None, (900, 912)):
            with self.subTest(exit_fatigue=exit_fatigue), tempfile.TemporaryDirectory() as tmp:
                state_path = os.path.join(tmp, 'trade_state.json')
                caravan = self._wilderness_caravan()
                caravan._read_current_fatigue = Mock(side_effect=[(0, 912), exit_fatigue])
                caravan._ensure_fatigue_for_leg = Mock(wraps=caravan._ensure_fatigue_for_leg)
                caravan.get_current_city = Mock(return_value='荒原站')

                with patch('module.resonance.caravan.clear_trade_state'), \
                        patch.object(caravan, '_trade_state_file', return_value=state_path):
                    result = caravan._execute_one_leg('阿妮塔发射中心', {}, {'roles': {}}, {},
                                                      self._wilderness_leg_opts(data))

                self.assertEqual(result, (None, False))
                caravan.travel_to.assert_called_once_with('荒原站', use_ramming=False, configure_assist=True)
                caravan.sell_all.assert_called_once_with(raise_target=0)
                caravan.buy_plan.assert_called_once()
                self.assertEqual(caravan._read_current_fatigue.call_count, 2)
                if exit_fatigue is not None:
                    self.assertEqual(caravan._ensure_fatigue_for_leg.call_count, 1)
                    self.assertEqual(
                        caravan._ensure_fatigue_for_leg.call_args_list[0][0][2],
                        _calc_fatigue('荒原站', '岚心城', {}, data)
                        + safe_negotiation_budget(20) + DRIVE_FATIGUE_BUFFER,
                    )
                caravan.config.task_delay.assert_called_once()
                self.assertGreater(caravan.config.task_delay.call_args[1]['minute'], 0)
                reloaded = load_trade_state(state_path)
                self.assertEqual(reloaded['target_city'], '岚心城')
                self.assertEqual(reloaded['restock_used'], 1)
                self.assertTrue(reloaded['via_wilderness'])
                self.assertTrue(reloaded['wilderness_done'])

    def test_crossing_empty_leg_persists_only_confirmed_transit_checkpoint(self):
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.columba import load_columba_data

        data = load_columba_data()
        caravan = self._wilderness_caravan()
        caravan._plan_leg_for_mode = Mock(return_value=self._wilderness_plan(combinations=[]))
        state = {}

        with patch('module.resonance.caravan.clear_trade_state'), \
                patch('module.resonance.caravan.save_trade_state') as save_state:
            next_city, ok = caravan._execute_one_leg('阿妮塔发射中心', {}, {'roles': {}}, state,
                                                     self._wilderness_leg_opts(data))

        self.assertEqual((next_city, ok), ('岚心城', True))
        caravan.buy_plan.assert_not_called()
        self.assertEqual(save_state.call_count, 2)
        self.assertTrue(save_state.call_args_list[0][1]['via_wilderness'])
        self.assertEqual(save_state.call_args_list[0][1]['expected_profit'], 0)
        self.assertEqual(state, {'bought_city': '阿妮塔发射中心', 'target_city': '岚心城',
                                 'expected_profit': 0, 'via_wilderness': True, 'wilderness_done': True})

    def test_wilderness_runs_every_crossing_same_day_and_skips_second_dump_when_no_friends(self):
        from module.resonance.columba import load_columba_data

        data = load_columba_data()
        events = []
        caravan = self._wilderness_caravan()
        caravan._garbage_cleaned_today = Mock(return_value=True)
        caravan.recycle_wilderness_garbage = Mock(side_effect=lambda: events.append('dump') or True)
        friend_results = iter([2, 0])
        caravan._clean_island_friends_at_wilderness = Mock(
            side_effect=lambda: events.append('island_clean') or next(friend_results))
        caravan.get_current_city = Mock(side_effect=['荒原站', '荒原站', '岚心城', '荒原站', '阿妮塔发射中心'])
        caravan.travel_to = Mock(side_effect=lambda city, **kw: events.append(city) or True)

        state1 = {}
        with patch('module.resonance.caravan.save_trade_state'):
            caravan._execute_one_leg('阿妮塔发射中心', {}, {'roles': {}}, state1,
                                     self._wilderness_leg_opts(data))
        caravan._plan_leg_for_mode = Mock(return_value=self._wilderness_plan('岚心城', '阿妮塔发射中心'))
        caravan._wilderness_dock_cleaned = False
        state2 = {}
        with patch('module.resonance.caravan.save_trade_state'):
            caravan._execute_one_leg('岚心城', {}, {'roles': {}}, state2,
                                     self._wilderness_leg_opts(data))

        self.assertEqual(events, [
            '荒原站', 'dump', 'island_clean', 'dump', '岚心城',
            '荒原站', 'dump', 'island_clean', '阿妮塔发射中心',
        ])

    def test_wilderness_skips_island_friend_clean_and_second_dump_when_friend_clean_disabled(self):
        from module.resonance.caravan import ResonanceCaravan

        caravan = ResonanceCaravan.__new__(ResonanceCaravan)
        caravan.config = SimpleNamespace(
            config_name='TEST',
            ResonanceTrade=SimpleNamespace(RecycleAtWilderness=True),
            cross_get=Mock(
                side_effect=lambda task_name, group, arg, default=None:
                    False if (task_name, group, arg) == ('ResonanceIsland', 'ResonanceIsland', 'FriendClean') else default
            ),
        )
        caravan.get_current_city = Mock(return_value='荒原站')
        caravan.recycle_wilderness_garbage = Mock(return_value=True)
        caravan._mark_garbage_cleaned = Mock()
        caravan._clean_island_friends_at_wilderness = Mock(return_value=1)

        self.assertTrue(caravan._clean_at_wilderness('TEST', city_verified=True))
        caravan.recycle_wilderness_garbage.assert_called_once_with()
        caravan._mark_garbage_cleaned.assert_called_once_with('TEST')
        caravan._clean_island_friends_at_wilderness.assert_not_called()
        caravan.config.cross_get.assert_called_once_with('ResonanceIsland', 'ResonanceIsland', 'FriendClean', True)

    def test_wilderness_second_dump_failure_raises_task_failed_and_keeps_pending_state(self):
        from module.exception import TaskFailed
        from module.resonance.caravan import ResonanceCaravan, load_trade_state, save_trade_state

        with tempfile.TemporaryDirectory() as tmp:
            state_path = os.path.join(tmp, 'trade_state.json')
            save_trade_state('阿妮塔发射中心', '岚心城', negotiate_sell=True, expected_profit=120,
                             sell_raise_target=20, restock_used=2, path=state_path, via_wilderness=True)
            pending = load_trade_state(state_path)
            caravan = ResonanceCaravan.__new__(ResonanceCaravan)
            caravan.config = SimpleNamespace(
                config_name='TEST',
                task_delay=Mock(),
                ResonanceTrade=SimpleNamespace(RecycleAtWilderness=True),
            )
            caravan.recycle_wilderness_garbage = Mock(side_effect=[True, False, False])
            caravan._clean_island_friends_at_wilderness = Mock(return_value=1)
            caravan._mark_garbage_cleaned = Mock()
            caravan.get_current_city = Mock(return_value='荒原站')
            caravan.ui_goto_main = Mock()

            with patch.object(caravan, '_trade_state_file', return_value=state_path), \
                    self.assertRaises(TaskFailed):
                caravan._finish_wilderness_stop(pending, 'TEST', city_verified=True)

            self.assertEqual(caravan.recycle_wilderness_garbage.call_count, 3)
            caravan._clean_island_friends_at_wilderness.assert_called_once_with()
            caravan.config.task_delay.assert_called_once_with(minute=10)
            reloaded = load_trade_state(state_path)
            self.assertTrue(reloaded['via_wilderness'])
            self.assertFalse(reloaded['wilderness_done'])

    def test_wilderness_initial_dock_dedup_and_resume_when_done(self):
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.columba import PRESTIGE_CITIES

        profile = {'maxLot': 994, 'prestige': {c: 20 for c in PRESTIGE_CITIES}, 'roles': {}}

        # Case 1: Fresh start docked at 荒原站 -> cleans once in run(), _execute_one_leg skips duplicate clean
        events = []
        c_fresh = ResonanceCaravan.__new__(ResonanceCaravan)
        c_fresh.config = SimpleNamespace(
            config_name='TEST',
            task_delay=Mock(),
            ResonanceTrade=SimpleNamespace(
                RecycleAtWilderness=True,
                UseRestArea=False,
                UseFatigueItem='none',
                UseBento=False,
                RefreshProfile=False,
                MarketFilter='all',
                MarketOverflowProtect=False,
                MarketWaitMinutes=30,
                RaisePercent=20,
            ),
        )
        c_fresh.ui_ensure = Mock()
        c_fresh.wait_until_docked = Mock()
        c_fresh.ensure_profile = Mock(return_value=profile)
        c_fresh.get_current_city = Mock(return_value='荒原站')
        c_fresh.recycle_wilderness_garbage = Mock(side_effect=lambda: events.append('dump') or True)
        c_fresh._clean_island_friends_at_wilderness = Mock(side_effect=lambda: events.append('island_clean') or 1)
        c_fresh._mark_garbage_cleaned = Mock()
        c_fresh._read_current_fatigue = Mock(return_value=(0, 912))
        c_fresh.sell_all = Mock(return_value=False)
        c_fresh._check_market_gate = Mock(return_value=False)
        with patch('module.resonance.caravan.load_trade_state', return_value={}), \
                patch('module.resonance.caravan.clear_trade_state'), \
                patch('module.resonance.caravan.fetch_prices', return_value=_sample_prices()):
            c_fresh.run()
        self.assertEqual(events, ['dump', 'island_clean', 'dump'])

        # Case 2: Resuming at 荒原站 with wilderness_done=True skips cleaning and departs straight to target
        c_done = ResonanceCaravan.__new__(ResonanceCaravan)
        c_done.config = SimpleNamespace(**vars(c_fresh.config))
        c_done.device = Mock()
        c_done.ui_any_page_appear = Mock(return_value=True)
        c_done.ui_ensure = Mock()
        c_done.wait_until_docked = Mock()
        c_done.ensure_profile = Mock(return_value=profile)
        c_done.get_current_city = Mock(side_effect=['荒原站', '岚心城'])
        c_done.recycle_wilderness_garbage = Mock()
        c_done._clean_island_friends_at_wilderness = Mock()
        c_done._read_current_fatigue = Mock(return_value=(0, 912))
        c_done.travel_to = Mock(return_value=True)
        c_done.sell_all = Mock(return_value=False)
        c_done._check_market_gate = Mock(return_value=False)
        done_state = {'bought_city': '阿妮塔发射中心', 'target_city': '岚心城',
                      'via_wilderness': True, 'wilderness_done': True}
        with patch('module.resonance.caravan.load_trade_state', return_value=done_state), \
                patch('module.resonance.caravan.clear_trade_state'), \
                patch('module.resonance.caravan.fetch_prices', return_value=_sample_prices()):
            c_done.run()
        c_done.recycle_wilderness_garbage.assert_not_called()
        c_done._clean_island_friends_at_wilderness.assert_not_called()
        c_done.travel_to.assert_called_once_with('岚心城', use_ramming=False, configure_assist=True)

    def test_full_cargo_skip_buy_preserves_sell_raise_target(self):
        """Skipping buy_plan because cargo is already full must still preserve sell_raise_target."""
        from module.resonance.columba import load_columba_data

        data = load_columba_data()
        for via_wilderness, get_cities in ((False, ['岚心城']), (True, ['荒原站', '岚心城'])):
            caravan = self._wilderness_caravan()
            caravan.config.ResonanceTrade.RecycleAtWilderness = via_wilderness
            caravan._garbage_cleaned_today = Mock(return_value=True)
            caravan.recycle_wilderness_garbage = Mock(return_value=True)
            caravan._clean_island_friends_at_wilderness = Mock(return_value=0)
            caravan._plan_leg_for_mode = Mock(return_value=self._wilderness_plan())
            caravan.get_current_city = Mock(side_effect=get_cities)
            caravan.buy_plan = Mock(
                side_effect=lambda *a, **kw: setattr(caravan, '_last_buy_cargo_full', True) or False
            )
            state = {}

            with patch('module.resonance.caravan.clear_trade_state'), \
                    patch('module.resonance.caravan.save_trade_state') as save_state:
                next_city, ok = caravan._execute_one_leg(
                    '阿妮塔发射中心', {}, {'roles': {}}, state, self._wilderness_leg_opts(data),
                )

            self.assertEqual((next_city, ok), ('岚心城', True), via_wilderness)
            self.assertTrue(state.get('negotiate_sell'), via_wilderness)
            self.assertEqual(state.get('sell_raise_target'), 20, via_wilderness)
            self.assertEqual(state.get('via_wilderness'), via_wilderness)
            self.assertTrue(any(c[1].get('sell_raise_target') == 20 and c[1].get('negotiate_sell')
                                for c in save_state.call_args_list), via_wilderness)

            # Next leg arriving at 岚心城 sells existing full cargo with raise_target=20
            caravan._check_market_gate = Mock(return_value=False)
            with patch('module.resonance.caravan.clear_trade_state'), \
                    patch('module.resonance.caravan.save_trade_state'):
                caravan._execute_one_leg('岚心城', {}, {'roles': {}}, state, self._wilderness_leg_opts(data))
            caravan.sell_all.assert_called_with(raise_target=20)

    def test_log_planned_leg_syncs_market_status(self):
        """_log_planned_leg must mirror both smart-cycle and regular plans into market status."""
        from module.resonance.caravan import ResonanceCaravan

        caravan = ResonanceCaravan.__new__(ResonanceCaravan)
        caravan.config = SimpleNamespace(config_name='雷索纳斯')
        cycle = {
            'cities': ['阿妮塔发射中心', '岚心城', '阿妮塔发射中心'],
            'legs': [
                {'from_city': '阿妮塔发射中心', 'to_city': '岚心城', 'restock': 5, 'bargain_pct': 20, 'raise_pct': 20},
                {'from_city': '岚心城', 'to_city': '阿妮塔发射中心', 'restock': 2, 'bargain_pct': 20, 'raise_pct': 20},
            ],
        }
        smart_plan = {
            'is_smart_cycle': True,
            'from_city': '汇流塔',
            'to_city': '阿妮塔发射中心',
            'bargain_target': 0,
            'raise_target': 0,
            'expected_neg_fatigue': 0,
            'leg': {'restock': 0, 'profit': 103132, 'fatigue': 35},
            'cycle': cycle,
        }
        res = caravan._log_planned_leg(smart_plan, 20, 20, False)
        self.assertEqual(res, (0, False, 0))
        self.mock_update_market_planned_leg.assert_called_once_with(
            '雷索纳斯',
            '汇流塔 -> 阿妮塔发射中心 (书=0, 砍0/抬0, 预计利润=103132, 疲劳=35+0)',
            cycle_detail='阿妮塔发射中心(5书·20/20) → 岚心城(2书·20/20) → 阿妮塔发射中心',
            route='2城环: 阿妮塔发射中心→岚心城',
        )

        self.mock_update_market_planned_leg.reset_mock()
        regular_plan = {
            'is_smart_cycle': False,
            'is_reposition': False,
            'is_return': False,
            'from_city': '岚心城',
            'to_city': '阿妮塔发射中心',
            'leg': {'restock': 2, 'profit': 250000, 'fatigue': 40},
        }
        res2 = caravan._log_planned_leg(regular_plan, 20, 20, False)
        self.assertEqual(res2, (20, True, None))
        self.mock_update_market_planned_leg.assert_called_once_with(
            '雷索纳斯',
            '[主路线] 岚心城 -> 阿妮塔发射中心 (进货书=2, 预计利润=250000, 路程疲劳=40)',
            cycle_detail=None,
            route=None,
        )

    def test_route_restock_books_and_reserve_forwarding(self):
        from module.resonance.caravan import _route_restock_books
        from module.resonance.columba import load_columba_data

        # Smart cycle on ring leg vs entry leg
        ring_plan = {
            'is_smart_cycle': True,
            'from_city': '阿妮塔发射中心',
            'leg': {'restock': 1},
            'cycle': {'cities': ['阿妮塔发射中心', '岚心城', '阿妮塔发射中心'], 'total_restock': 4},
        }
        self.assertEqual(_route_restock_books(ring_plan), 4)
        entry_plan = {
            'is_smart_cycle': True,
            'from_city': '汇流塔',
            'leg': {'restock': 1},
            'cycle': {'cities': ['阿妮塔发射中心', '岚心城', '阿妮塔发射中心'], 'total_restock': 4},
        }
        self.assertEqual(_route_restock_books(entry_plan), 5)

        # Auto single-way vs round-trip
        rt_plan = {
            'is_smart_cycle': False, 'is_reposition': False, 'is_return': False,
            'leg': {'restock': 2},
            'best_route': {'go_and_return': True, 'go': {'restock': 2}, 'ret': {'restock': 2}},
        }
        self.assertEqual(_route_restock_books(rt_plan), 4)
        one_way = {
            'is_smart_cycle': False, 'is_reposition': False, 'is_return': False,
            'leg': {'restock': 2},
            'best_route': {'go_and_return': False, 'go': {'restock': 2}, 'ret': None},
        }
        self.assertEqual(_route_restock_books(one_way), 2)

        # Caravan forwards reserve_books and route_restock_books to buy_plan and persists observed owned books
        data = load_columba_data()
        caravan = self._wilderness_caravan()
        caravan.config.ResonanceTrade.RecycleAtWilderness = False
        caravan.config.ResonanceTrade.RestockReserveBooks = 50
        caravan._plan_leg_for_mode = Mock(return_value={
            'from_city': '阿妮塔发射中心', 'to_city': '岚心城',
            'leg': {'restock': 2, 'profit': 120000, 'fatigue': 30, 'combinations': [{'name': '货'}]},
            'is_reposition': False, 'is_return': False,
            'best_route': {'go_and_return': True, 'go': {'restock': 2}, 'ret': {'restock': 2}},
        })
        caravan.buy_plan = Mock(side_effect=lambda *a, **kw: setattr(caravan, '_last_restock_owned', 3) or True)
        state = {}
        with patch('module.resonance.caravan.clear_trade_state'), \
                patch('module.resonance.caravan.save_trade_state'), \
                patch('module.resonance.caravan.update_smart_books') as mock_books:
            caravan._execute_one_leg('阿妮塔发射中心', {}, {'roles': {}}, state, self._wilderness_leg_opts(data))
        self.assertEqual(caravan.buy_plan.call_args[1]['reserve_books'], 50)
        self.assertEqual(caravan.buy_plan.call_args[1]['route_restock_books'], 4)
        mock_books.assert_called_once_with('TEST', 3)

    def test_passenger_sub_options_respect_config_flags(self):
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.columba import load_columba_data
        from module.resonance.fatigue import server_day_key
        from module.resonance.passenger import ResonancePassenger

        passenger = ResonancePassenger.__new__(ResonancePassenger)
        passenger.config = SimpleNamespace(config_name='TEST', ResonanceTrade=SimpleNamespace(PassengerReprint=False))
        passenger.passenger_mode = lambda mode: 'dest'
        passenger.passenger_leaflet_numbers = lambda: ((0, 500), (100, 192), 250)
        passenger.passenger_print = Mock()
        passenger.save_passenger = Mock()
        self.assertTrue(passenger.passenger_leaflets('岚心城', {}))
        passenger.passenger_print.assert_not_called()

        data = load_columba_data()
        caravan2 = self._wilderness_caravan()
        caravan2.config.ResonanceTrade.Passenger = True
        caravan2.config.ResonanceTrade.PassengerAllowEmpty = False
        caravan2._passenger = {'day': server_day_key(), 'leg': 0}
        caravan2._check_market_gate = Mock(return_value=False)
        caravan2._passenger_empty_plan = Mock()
        next_city, drove = caravan2._execute_one_leg(
            '阿妮塔发射中心', {}, {'roles': {}}, {}, self._wilderness_leg_opts(data),
        )
        self.assertIsNone(next_city)
        self.assertFalse(drove)
        caravan2._passenger_empty_plan.assert_not_called()
        self.assertEqual(caravan2._execute_one_leg(
            '阿妮塔发射中心', None, {'roles': {}}, {}, self._wilderness_leg_opts(data),
        ), (None, False))
        caravan2.config.task_delay.assert_called_once_with(minute=30)
        caravan2._passenger_empty_plan.assert_not_called()

    def test_sell_private_warehouse_at_cities(self):
        from module.resonance.caravan import ResonanceCaravan, should_sell_warehouse_at

        self.assertFalse(should_sell_warehouse_at('海角城', ''))
        self.assertTrue(should_sell_warehouse_at('修格里城', '全部'))
        self.assertTrue(should_sell_warehouse_at('海角城', 'all'))
        self.assertTrue(should_sell_warehouse_at('海角城', '监狱', prison_transport_sell='cape'))
        self.assertFalse(should_sell_warehouse_at('岚心城', '监狱', prison_transport_sell='cape'))
        self.assertTrue(should_sell_warehouse_at('岚心城', '监狱', prison_transport_sell='auto'))
        self.assertFalse(should_sell_warehouse_at('修格里城', '海角城, 岚心城'))
        self.assertTrue(should_sell_warehouse_at('海角城', '海角城，岚心城'))

        c = ResonanceCaravan.__new__(ResonanceCaravan)
        c.config = SimpleNamespace(
            config_name='TEST',
            cross_get=lambda task_name, group, arg, default=None: 'none',
            ResonanceTrade=SimpleNamespace(SellWarehouseCities='海角城'),
        )
        c.withdraw_private_warehouse = Mock(side_effect=[2, 0])
        c.sell_all = Mock(return_value=True)
        c._last_sell_image = None
        self.assertTrue(c._sell_private_warehouse_at('海角城', raise_pct=20))
        self.assertEqual(c.withdraw_private_warehouse.call_count, 2)
        c.sell_all.assert_called_once_with(raise_target=20)

        # Stops cleanly when withdrawn goods cannot be sold
        c2 = ResonanceCaravan.__new__(ResonanceCaravan)
        c2.config = SimpleNamespace(
            config_name='TEST',
            cross_get=lambda task_name, group, arg, default=None: 'none',
            ResonanceTrade=SimpleNamespace(SellWarehouseCities='修格里城'),
        )
        c2.withdraw_private_warehouse = Mock(return_value=1)
        c2.sell_all = Mock(return_value=False)
        self.assertFalse(c2._sell_private_warehouse_at('修格里城', raise_pct=20))
        c2.withdraw_private_warehouse.assert_called_once_with(city_name='修格里城')

    def test_should_yield_to_due_prison_after_unloading(self):
        from datetime import datetime, timedelta
        from module.resonance.caravan import ResonanceCaravan

        now = datetime.now()
        due_str = (now - timedelta(minutes=1)).strftime('%Y-%m-%d %H:%M:%S')
        due_dt = now - timedelta(seconds=30)
        future_str = (now + timedelta(minutes=5)).strftime('%Y-%m-%d %H:%M:%S')

        def make_task(enabled=True, next_run=due_str, passenger=None, sold=True, yield_ready=False, state=None):
            t = ResonanceCaravan.__new__(ResonanceCaravan)
            t._passenger = passenger
            t._yield_check_ready = yield_ready
            t.config = SimpleNamespace(
                config_name='TEST',
                _serial_yielded=False,
                cross_get=Mock(side_effect=lambda task_name, group, arg, default=None: {
                    ('ResonancePrison', 'Scheduler', 'Enable'): enabled,
                    ('ResonancePrison', 'Scheduler', 'NextRun'): next_run,
                }.get((task_name, group, arg), default)),
                task_delay=Mock(),
            )
            t.ui_goto_main = Mock()
            t._sell_and_record_profit = Mock(return_value=sold)
            t._sell_private_warehouse_at = Mock(return_value=False)
            t._clean_at_wilderness = Mock(return_value=True)
            t._read_current_fatigue = Mock(return_value=None)
            return t

        # 1) Unit checks for _should_yield_to_prison across str/datetime, disabled, future, and passenger states
        self.assertTrue(make_task(next_run=due_str)._should_yield_to_prison())
        self.assertTrue(make_task(next_run=due_dt)._should_yield_to_prison())
        self.assertFalse(make_task(enabled=False, next_run=due_str)._should_yield_to_prison())
        self.assertFalse(make_task(next_run=future_str)._should_yield_to_prison())
        self.assertFalse(make_task(next_run=None)._should_yield_to_prison())
        self.assertFalse(make_task(passenger={'target': '岚心城'})._should_yield_to_prison())
        self.assertFalse(make_task(passenger={'formation': {'preset': 1}})._should_yield_to_prison())

        opts = ('profit_per_fatigue', 20, 20, False, False, 'none', False, False, False, {'city': None},
                'auto', None, False, ('all', True, 30), {})

        # 2) _execute_one_leg yields cleanly after selling cargo when ResonancePrison is due (without _serial_yielded)
        t_sold = make_task(next_run=due_str, sold=True)
        with patch('module.webui.emulator_queue.should_yield_emulator', return_value=False), \
                patch('module.resonance.caravan.clear_trade_state'):
            res_city, _ = t_sold._execute_one_leg(
                '岚心城', {}, {'roles': {}}, {'bought_city': '修格里城', 'target_city': '岚心城'}, opts,
            )
        self.assertIsNone(res_city)
        t_sold.ui_goto_main.assert_called_once_with()
        t_sold.config.task_delay.assert_called_once_with(minute=0)
        self.assertFalse(t_sold.config._serial_yielded)
        t_sold._read_current_fatigue.assert_not_called()

        # 3) _execute_one_leg yields cleanly on subsequent empty leg when _yield_check_ready=True
        t_ready = make_task(next_run=due_dt, sold=False, yield_ready=True)
        with patch('module.webui.emulator_queue.should_yield_emulator', return_value=False):
            res_city2, _ = t_ready._execute_one_leg('岚心城', {}, {'roles': {}}, {}, opts)
        self.assertIsNone(res_city2)
        t_ready.ui_goto_main.assert_called_once_with()
        t_ready.config.task_delay.assert_called_once_with(minute=0)
        self.assertFalse(t_ready.config._serial_yielded)

        # 4) Does NOT yield on initial leg 0 before any trade/travel (sold=False, _yield_check_ready=False)
        t_init = make_task(next_run=due_str, sold=False, yield_ready=False)
        t_init._delay_unreadable_fatigue = Mock()
        with patch('module.webui.emulator_queue.should_yield_emulator', return_value=False):
            t_init._execute_one_leg('岚心城', {}, {'roles': {}}, {}, opts)
        t_init.ui_goto_main.assert_not_called()
        t_init.config.task_delay.assert_not_called()
        t_init._read_current_fatigue.assert_called_once()

        # 5) Does NOT yield when state still holds cargo (bought_city == current_city, cargo pending)
        t_cargo = make_task(next_run=due_str, sold=True, yield_ready=True)
        t_cargo._delay_unreadable_fatigue = Mock()
        with patch('module.webui.emulator_queue.should_yield_emulator', return_value=False):
            t_cargo._execute_one_leg('岚心城', {}, {'roles': {}}, {'bought_city': '岚心城', 'target_city': '海角城'}, opts)
        t_cargo.ui_goto_main.assert_not_called()
        t_cargo.config.task_delay.assert_not_called()

    def test_wulinyuan_passenger_roundtrip_currency_and_locked_goods_replan(self):
        from module.resonance.caravan import ResonanceCaravan, build_player_config, passenger_routes_for_config
        from module.resonance.columba import PRESTIGE_CITIES, load_columba_data
        from module.resonance.market import _build_webui_player_config
        from module.resonance.route import recommend_routes
        from module.resonance.smart_cycle import plan_smart_cycle_leg

        data = load_columba_data()
        # 1) Passenger routes switch to 武林源 <-> 岚心城 when 武林源 is enabled, legacy when excluded
        self.assertEqual(passenger_routes_for_config({'excludedCities': []}), {'武林源': '岚心城', '岚心城': '武林源'})
        self.assertEqual(passenger_routes_for_config({'excludedCities': ['武林源']}), {'岚心城': '汇流塔', '海角城': '岚心城'})

        p_task = ResonanceCaravan.__new__(ResonanceCaravan)
        p_task.config = SimpleNamespace(ResonanceTrade=SimpleNamespace(RecycleAtWilderness=True))
        p_task._passenger = {'leg': 0}
        plan_w = p_task._passenger_empty_plan('武林源', {'roles': {}, 'excludedCities': []}, data, 912)
        self.assertTrue(plan_w['is_passenger'])
        self.assertEqual((plan_w['from_city'], plan_w['to_city'], plan_w['leg']['fatigue']), ('武林源', '岚心城', 95))
        p_task._passenger = {'leg': 1, 'first_origin': '武林源'}
        plan_l = p_task._passenger_empty_plan('岚心城', {'roles': {}, 'excludedCities': []}, data, 912)
        self.assertTrue(plan_l['is_passenger'])
        self.assertEqual((plan_l['from_city'], plan_l['to_city']), ('岚心城', '武林源'))

        # 2) productUnlockStatus forwards cleanly through caravan and market builders and filters locked 武林源 goods
        profile = {'maxLot': 500, 'prestige': {c: 1 for c in PRESTIGE_CITIES}, 'roles': {},
                   'productUnlockStatus': {'龙井茶': False}}
        cfg_obj = SimpleNamespace(
            ResonanceTrade=SimpleNamespace(
                ExcludedCities='',
                BargainPercent=0,
                RaisePercent=0,
                ReturnBargain=False,
                RestockBooks=0,
                RoundTrip=False,
            ),
        )
        caravan_cfg = build_player_config(profile, cfg_obj, data)
        webui_cfg = _build_webui_player_config(profile, {'ExcludedCities': ''}, data)
        self.assertEqual(caravan_cfg['productUnlockStatus'], {'龙井茶': False})
        self.assertEqual(webui_cfg['productUnlockStatus'], {'龙井茶': False})

        prices = {
            '龙井茶': {'buy': {'武林源': {'price': 1000, 'variation': 80}},
                       'sell': {'修格里城': {'price': 5000, 'variation': 120}}},
            '明前龙井': {'buy': {'武林源': {'price': 2000, 'variation': 100}},
                         'sell': {'修格里城': {'price': 2500, 'variation': 100}}},
        }
        auto_routes = recommend_routes(prices, player_config=caravan_cfg, data=data, from_city='武林源', to_city='修格里城')
        self.assertTrue(auto_routes)
        bought_names = [c['name'] for c in auto_routes[0]['go']['combinations']]
        self.assertEqual(bought_names, ['明前龙井'])
        smart = plan_smart_cycle_leg('武林源', prices, caravan_cfg, data, smart_state={'owned_books': 0})
        self.assertNotIn('龙井茶', [c['name'] for c in smart['leg'].get('combinations', ())])

        # 3) Selling at 武林源 scales min_raise_total / 20 and OCR profit * 20, without scaling expected fallback
        seller = ResonanceCaravan.__new__(ResonanceCaravan)
        seller.config = SimpleNamespace(config_name='WULIN_TEST')
        seller._last_sell_image = object()
        seller.sell_all = Mock(return_value=True)
        with patch('module.resonance.caravan.read_sell_profit', return_value=15000), \
                patch('module.resonance.caravan.record_trade_profit') as rec_mock:
            self.assertTrue(seller._sell_and_record_profit(
                '武林源', {'bought_city': '岚心城', 'target_city': '武林源', 'expected_profit': 280000}, raise_target=20))
        seller.sell_all.assert_called_once_with(raise_target=20, min_raise_total=15000)
        self.assertEqual(rec_mock.call_args[0][1], 300000)

        with patch('module.resonance.caravan.read_sell_profit', return_value=None), \
                patch('module.resonance.caravan.record_trade_profit') as rec_mock2:
            self.assertTrue(seller._sell_and_record_profit(
                '武林源', {'bought_city': '岚心城', 'target_city': '武林源', 'expected_profit': 280000}, raise_target=0))
        self.assertEqual(rec_mock2.call_args[0][1], 280000)

        # 4) _execute_one_leg aborts departure and returns current_city when buy_plan discovers a locked good
        replan = ResonanceCaravan.__new__(ResonanceCaravan)
        replan.config = SimpleNamespace(
            config_name='WULIN_TEST',
            cross_get=None,
            ResonanceTrade=SimpleNamespace(
                RecycleAtWilderness=False,
                InvestIslandAtCape=False,
                Passenger=False,
                PassengerAllowEmpty=True,
                RestockReserveBooks=0,
            ),
        )
        replan._passenger = None
        replan._sell_and_record_profit = Mock(return_value=False)
        replan._sell_private_warehouse_at = Mock(return_value=False)
        replan._read_current_fatigue = Mock(return_value=(100, 912))
        replan._check_market_gate = Mock(return_value=True)
        replan._plan_leg_for_mode = Mock(return_value={
            'from_city': '武林源', 'to_city': '修格里城',
            'leg': {'combinations': [{'name': '龙井茶', 'buy_lot': 40}], 'restock': 0, 'fatigue': 60, 'profit': 100000},
            'is_reposition': False, 'is_return': False,
        })
        replan.buy_plan = Mock(side_effect=lambda *a, **kw: setattr(replan, '_last_buy_unlock_updates', {'龙井茶': False}) or False)
        replan._travel_transit = Mock()
        replan._sync_planned_leg_status = Mock()
        opts = ('profit_per_fatigue', 0, 0, False, False, 'none', False, False, False, {'city': None},
                'auto', None, False, ('all', True, 30), data)
        p_cfg = {'roles': {}, 'productUnlockStatus': {}}
        with patch('module.webui.emulator_queue.should_yield_emulator', return_value=False), \
                patch('module.resonance.caravan.update_profile_unlock_status') as upd_mock:
            nxt, _ = replan._execute_one_leg('武林源', prices, p_cfg, {}, opts)
        self.assertEqual(nxt, '武林源')
        self.assertEqual(p_cfg['productUnlockStatus'], {'龙井茶': False})
        upd_mock.assert_called_once_with({'龙井茶': False}, config_name='WULIN_TEST')
        replan._travel_transit.assert_not_called()

    def test_schedule_fatigue_wait_caps_at_next_reset_or_bento_slot(self):
        from datetime import datetime
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance.fatigue import next_fatigue_refresh_minutes

        # 20:26 -> next 05:01 is 515m (prevents 944m wait to next-day 12:10 missing 05:00-12:00 bento)
        mins, target = next_fatigue_refresh_minutes(datetime(2026, 12, 22, 20, 26, 44), use_bento=True)
        self.assertEqual((target.hour, target.minute), (5, 1))
        self.assertEqual(mins, 515)

        # 09:00 with bento enabled -> caps at 12:01 (181m); without bento -> caps at next 05:01
        mins_b, tgt_b = next_fatigue_refresh_minutes(datetime(2026, 12, 23, 9, 0, 0), use_bento=True)
        self.assertEqual((tgt_b.hour, tgt_b.minute, mins_b), (12, 1, 181))
        mins_nb, tgt_nb = next_fatigue_refresh_minutes(datetime(2026, 12, 23, 9, 0, 0), use_bento=False)
        self.assertEqual((tgt_nb.hour, tgt_nb.minute, mins_nb), (5, 1, 1201))

        task = ResonanceCaravan.__new__(ResonanceCaravan)
        task.config = SimpleNamespace(config_name='TEST', task_delay=Mock(), ResonanceTrade=SimpleNamespace(UseBento=True))
        task.ui_goto_main = Mock()
        with patch('module.resonance.caravan.next_fatigue_refresh_minutes',
                   return_value=(515, datetime(2026, 12, 23, 5, 1))):
            task._schedule_fatigue_wait(870, 912, 199)
        task.config.task_delay.assert_called_once_with(minute=515)

    def test_sell_profit_drop_digit_falls_back_to_expected(self):
        import numpy as np
        from module.resonance.caravan import ResonanceCaravan

        task = ResonanceCaravan.__new__(ResonanceCaravan)
        task.config = SimpleNamespace(config_name='TEST')
        task.sell_all = Mock(return_value=True)
        task._last_sell_image = np.zeros((720, 1280, 3), dtype=np.uint8)
        state = {'bought_city': '武林源', 'target_city': '岚心城', 'expected_profit': 2731892, 'restock_used': 1}
        # Mocked sell_all has no pre-confirm recheck: keep actual reading instead of blind overwrite.
        with patch('module.resonance.caravan.read_sell_profit', return_value=250623), \
                patch('module.resonance.caravan.record_trade_profit') as rec:
            self.assertTrue(task._sell_and_record_profit('岚心城', state))
        self.assertEqual(rec.call_args[0][1], 250623)
        self.assertFalse(rec.call_args[1]['estimated'])
        self.assertEqual(rec.call_args[1]['leg']['status'], 'normal')
        self.assertEqual(rec.call_args[1]['leg']['profit_check']['status'], 'unreadable')
        self.assertEqual(rec.call_args[1]['leg']['profit_check']['reason'], 'no_pre_confirm_check')

        # Legitimate normal profit (2,525,824 vs 2,907,918) -> recorded directly (estimated=False)
        with patch('module.resonance.caravan.read_sell_profit', return_value=2525824), \
                patch('module.resonance.caravan.record_trade_profit') as rec2:
            self.assertTrue(task._sell_and_record_profit('岚心城', state))
        self.assertEqual(rec2.call_args[0][1], 2525824)
        self.assertFalse(rec2.call_args[1]['estimated'])
        self.assertNotIn('profit_check', rec2.call_args[1]['leg'])

    def test_passenger_recovery_at_origin_buys_cargo_before_departure(self):
        from module.resonance.caravan import ResonanceCaravan

        task = ResonanceCaravan.__new__(ResonanceCaravan)
        task.config = SimpleNamespace(config_name='TEST', task_delay=Mock())
        task._passenger = {'leg': 1, 'origin': '岚心城', 'target': '武林源', 'via': True, 'ready': False}
        task.recruit_passengers = Mock(return_value=True)
        task.formation_overview = Mock(return_value=((35000, 39060), (192, 192), (15, 955)))
        task.save_passenger = Mock()
        task.ui_goto_main = Mock()
        task._read_current_fatigue = Mock(return_value=(100, 912))
        task._plan_passenger_cargo = Mock(return_value={
            'from_city': '岚心城', 'to_city': '武林源', 'is_passenger': True,
            'passenger_upgraded': True, 'bargain_target': 20, 'raise_target': 20,
            'leg': {'combinations': [{'name': '玉器', 'buy_lot': 200}], 'restock': 1, 'fatigue': 60, 'profit': 2408751},
        })
        task._log_planned_leg = Mock(return_value=(20, True, 20))
        task._leg_drive_fatigue = Mock(return_value=60)
        task._restock_reserve_books = Mock(return_value=0)
        task.buy_plan = Mock(return_value=True)
        task._persist_transit_state = Mock()
        task._resume_pending_transit = Mock(return_value=('武林源', True))
        task._verify_transit_arrival = Mock(return_value='武林源')
        task._finish_passenger_leg = Mock()

        state = {}
        with patch('module.resonance.caravan.fetch_prices', return_value={'dummy': 1}):
            city, drove = task._resume_passenger_leg(
                '岚心城', state, False, 'none', False, {'products_by_city': {}}, {},
                player_cfg={'roles': {}, 'maxLot': 955},
                buy_opts=('profit_per_fatigue', 20, 20, 'smart_cycle', 'normal'),
            )
        self.assertEqual((city, drove), ('武林源', True))
        task.buy_plan.assert_called_once()
        self.assertEqual(state['expected_profit'], 2408751)
        self.assertEqual(state['target_city'], '武林源')

    def test_market_gate_cycle_efficiency_uses_format_market_gate(self):
        from module.resonance.caravan import ResonanceCaravan

        task = ResonanceCaravan.__new__(ResonanceCaravan)
        task.config = SimpleNamespace(config_name='TEST', task_delay=Mock())
        task._restock_reserve_books = Mock(return_value=0)
        mq = {'sort_by': 'smart_cycle', 'eval_mode': 'cycle_efficiency', 'index': -12.0,
              'live': 12345, 'base': 13000, 'good': 16000, 'history_count': 50}
        with patch('module.resonance.caravan.load_smart_state', return_value={}), \
                patch('module.resonance.caravan.evaluate_market_quality', return_value=mq), \
                patch('module.resonance.caravan.record_market_history', return_value=[]), \
                patch('module.resonance.caravan.attach_market_history_percentile'), \
                patch('module.resonance.caravan.evaluate_market_gate', return_value=(True, 11719)), \
                patch('module.resonance.caravan.save_market_status'), \
                patch('module.resonance.caravan.logger') as mock_logger:
            self.assertTrue(task._check_market_gate({}, {}, 'profit_per_fatigue', None, 200,
                                                    'normal', True, 30, {}, route_mode='smart_cycle'))
        logged = ' '.join(str(a) for call in mock_logger.info.call_args_list for a in call[0])
        self.assertIn('每点折算疲劳预计赚 12,345', logged)
        self.assertNotIn('当前行情指数 -12.0 >= 门槛 11719', logged)

    def test_partial_buy_checkpoint_and_settlement_accounting(self):
        from module.resonance.caravan import ResonanceCaravan, load_trade_state

        def make_buyer(state_path, partial=False, staged=None, staged_lots=None, unconfirmed=None,
                       missing=None, initial_cargo=None, cargo_full_early=False, restock_used=0):
            buyer = ResonanceCaravan.__new__(ResonanceCaravan)
            buyer.config = SimpleNamespace(config_name='TEST')
            buyer._last_buy_partial = partial
            buyer._last_buy_staged = set(staged or ())
            buyer._last_buy_staged_lots = dict(staged_lots or {})
            buyer._last_buy_unconfirmed = set(unconfirmed or ())
            buyer._last_buy_missing = set(missing or ())
            buyer._last_buy_initial_cargo = initial_cargo
            buyer._last_buy_cargo_full_early = cargo_full_early
            buyer._last_restock_used = restock_used
            buyer._last_buy_fatigue = None
            buyer._trade_state_file = Mock(return_value=state_path)
            return buyer

        def make_seller():
            seller = ResonanceCaravan.__new__(ResonanceCaravan)
            seller.config = SimpleNamespace(config_name='TEST')
            seller.sell_all = Mock(return_value=True)
            seller._last_sell_image = object()
            return seller

        plan = {
            'from_city': 'A',
            'to_city': 'B',
            'leg': {
                'profit': 1000000,
                'restock': 2,
                'combinations': [
                    {'name': '明前龙井', 'buy_lot': 100, 'available_lot': 100, 'single_profit': 6000, 'profit': 600000},
                    {'name': '叫化童鸡', 'buy_lot': 100, 'available_lot': 100, 'single_profit': 4000, 'profit': 400000},
                ],
            },
        }

        with tempfile.TemporaryDirectory() as tmp:
            state_path = os.path.join(tmp, 'trade_state.json')

            # 1) Partial buy (1 confirmed, 1 uncertain, restock=2) + real sell OCR 100,000 -> records 100,000, NOT 1,000,000.
            buyer = make_buyer(
                state_path, partial=True, staged={'明前龙井'}, staged_lots={'明前龙井': 100},
                unconfirmed={'叫化童鸡'}, initial_cargo=(0, 0, 500), restock_used=2,
            )
            state = {}
            buyer._finish_bought_leg('A', plan, state, 0, False, None, 'auto', 'TEST')
            reloaded = load_trade_state(state_path)
            self.assertEqual(reloaded['expected_profit'], 0)
            self.assertEqual(reloaded['leg']['expected_profit'], 0)
            self.assertEqual(reloaded['leg']['planned_expected_profit'], 1000000)
            self.assertTrue(reloaded['leg']['partial_buy'])
            self.assertFalse(reloaded['leg']['expected_profit_reliable'])
            self.assertEqual(reloaded['leg']['reasons'], ['partial_buy'])
            self.assertEqual(reloaded['restock_used'], 2)

            seller = make_seller()
            with patch('module.resonance.caravan.read_sell_profit', return_value=100000), \
                    patch('module.resonance.caravan.record_trade_profit') as rec_profit:
                self.assertTrue(seller._sell_and_record_profit('B', reloaded))
            rec_profit.assert_called_once()
            self.assertEqual(rec_profit.call_args[0][1], 100000)
            self.assertFalse(rec_profit.call_args[1]['estimated'])
            self.assertEqual(rec_profit.call_args[1]['restock_used'], 2)
            self.assertEqual(rec_profit.call_args[1]['leg']['status'], 'abnormal')
            self.assertEqual(rec_profit.call_args[1]['leg']['reasons'], ['partial_buy'])
            self.assertEqual(rec_profit.call_args[1]['leg']['planned_expected_profit'], 1000000)

            # 2) Same partial buy + empty OCR -> no fabricated profit, restock_used=2 still recorded.
            with patch('module.resonance.caravan.read_sell_profit', return_value=None), \
                    patch('module.resonance.caravan.record_trade_profit') as rec_profit, \
                    patch('module.resonance.caravan.record_restock_usage') as rec_restock:
                self.assertTrue(seller._sell_and_record_profit('B', reloaded))
            rec_profit.assert_not_called()
            rec_restock.assert_called_once_with('TEST', 2, from_city='A', to_city='B')

            # 3) Full-cargo early stop -> unreliable expected=0, reasons=['partial_buy', 'cargo_full_early'].
            full_early_buyer = make_buyer(
                state_path, partial=True, staged={'明前龙井'}, staged_lots={'明前龙井': 100},
                missing={'叫化童鸡'}, initial_cargo=(0, 0, 500), cargo_full_early=True, restock_used=1,
            )
            full_early_buyer._finish_bought_leg('A', plan, {}, 0, False, None, 'auto', 'TEST')
            fe_state = load_trade_state(state_path)
            self.assertEqual(fe_state['expected_profit'], 0)
            self.assertTrue(fe_state['leg']['partial_buy'])
            self.assertFalse(fe_state['leg']['expected_profit_reliable'])
            self.assertEqual(fe_state['leg']['reasons'], ['partial_buy', 'cargo_full_early'])
            with patch('module.resonance.caravan.read_sell_profit', return_value=100000), \
                    patch('module.resonance.caravan.record_trade_profit') as rec_profit:
                self.assertTrue(seller._sell_and_record_profit('B', fe_state))
            self.assertEqual(rec_profit.call_args[0][1], 100000)
            self.assertFalse(rec_profit.call_args[1]['estimated'])
            self.assertEqual(rec_profit.call_args[1]['leg']['status'], 'abnormal')
            self.assertEqual(rec_profit.call_args[1]['leg']['reasons'], ['partial_buy', 'cargo_full_early'])

            # 4) Partial buy with confirmed variety + lot count on empty train -> re-estimated 600,000.
            reest_buyer = make_buyer(
                state_path, partial=True, staged={'明前龙井'}, staged_lots={'明前龙井': 100},
                missing={'叫化童鸡'}, initial_cargo=(0, 0, 500), restock_used=0,
            )
            reest_buyer._finish_bought_leg('A', plan, {}, 0, False, None, 'auto', 'TEST')
            reest_state = load_trade_state(state_path)
            self.assertEqual(reest_state['expected_profit'], 600000)
            self.assertEqual(reest_state['leg']['expected_profit'], 600000)
            self.assertEqual(reest_state['leg']['planned_expected_profit'], 1000000)
            self.assertTrue(reest_state['leg']['partial_buy'])
            self.assertTrue(reest_state['leg']['expected_profit_reliable'])
            with patch('module.resonance.caravan.read_sell_profit', return_value=580000), \
                    patch('module.resonance.caravan.record_trade_profit') as rec_profit:
                self.assertTrue(seller._sell_and_record_profit('B', reest_state))
            self.assertEqual(rec_profit.call_args[0][1], 580000)
            self.assertFalse(rec_profit.call_args[1]['estimated'])
            self.assertEqual(rec_profit.call_args[1]['leg']['status'], 'abnormal')
            self.assertEqual(rec_profit.call_args[1]['leg']['reasons'], ['partial_buy'])

            # 5) Complete buy -> suspect low without pre-confirm check keeps raw reading with diagnostics.
            complete_buyer = make_buyer(state_path, partial=False, restock_used=2)
            complete_buyer._finish_bought_leg('A', plan, {}, 0, False, None, 'auto', 'TEST')
            comp_state = load_trade_state(state_path)
            self.assertEqual(comp_state['expected_profit'], 1000000)
            self.assertNotIn('partial_buy', comp_state['leg'])
            with patch('module.resonance.caravan.read_sell_profit', return_value=100000), \
                    patch('module.resonance.caravan.record_trade_profit') as rec_profit:
                self.assertTrue(seller._sell_and_record_profit('B', comp_state))
            self.assertEqual(rec_profit.call_args[0][1], 100000)
            self.assertFalse(rec_profit.call_args[1]['estimated'])
            self.assertEqual(rec_profit.call_args[1]['leg']['status'], 'normal')
            self.assertEqual(rec_profit.call_args[1]['leg']['profit_check']['status'], 'unreadable')
            with patch('module.resonance.caravan.read_sell_profit', return_value=920000), \
                    patch('module.resonance.caravan.record_trade_profit') as rec_profit:
                self.assertTrue(seller._sell_and_record_profit('B', comp_state))
            self.assertEqual(rec_profit.call_args[0][1], 920000)
            self.assertFalse(rec_profit.call_args[1]['estimated'])
            self.assertEqual(rec_profit.call_args[1]['leg']['status'], 'normal')

            # 6) Legacy checkpoint (no partial_buy key) keeps raw reading without blind overwrite and keeps empty fallback.
            legacy_state = {'bought_city': 'A', 'target_city': 'B', 'expected_profit': 1000000, 'restock_used': 1}
            with patch('module.resonance.caravan.read_sell_profit', return_value=100000), \
                    patch('module.resonance.caravan.record_trade_profit') as rec_profit:
                self.assertTrue(seller._sell_and_record_profit('B', legacy_state))
            self.assertEqual(rec_profit.call_args[0][1], 100000)
            self.assertFalse(rec_profit.call_args[1]['estimated'])
            self.assertEqual(rec_profit.call_args[1]['leg']['status'], 'normal')
            self.assertEqual(rec_profit.call_args[1]['leg']['profit_check']['status'], 'unreadable')
            with patch('module.resonance.caravan.read_sell_profit', return_value=None), \
                    patch('module.resonance.caravan.record_trade_profit') as rec_profit:
                self.assertTrue(seller._sell_and_record_profit('B', legacy_state))
            self.assertEqual(rec_profit.call_args[0][1], 1000000)
            self.assertTrue(rec_profit.call_args[1]['estimated'])
            self.assertEqual(rec_profit.call_args[1]['restock_used'], 1)

            # 7a) _execute_one_leg: partial buy returns bought=True, buys once, persists expected=0 and departs.
            exec_task = ResonanceCaravan.__new__(ResonanceCaravan)
            exec_task.config = SimpleNamespace(
                config_name='TEST',
                task_delay=Mock(),
                ResonanceTrade=SimpleNamespace(RecycleAtWilderness=False, RaisePercent=20),
            )
            exec_task.sell_all = Mock(return_value=False)
            exec_task._read_current_fatigue = Mock(return_value=(0, 912))
            exec_task._check_market_gate = Mock(return_value=True)
            exec_task._plan_leg_for_mode = Mock(return_value={
                'from_city': 'A', 'to_city': 'B', 'is_reposition': False, 'is_return': False,
                'leg': dict(plan['leg'], fatigue=20),
            })
            exec_task._log_planned_leg = Mock(return_value=(0, False, None))
            exec_task._leg_drive_fatigue = Mock(return_value=20)
            exec_task._restock_reserve_books = Mock(return_value=0)
            exec_task._trade_state_file = Mock(return_value=state_path)
            exec_task.travel_to = Mock(return_value=True)
            exec_task._service_prison_stop = Mock()
            exec_task.get_current_city = Mock(return_value='A')

            def partial_buy_side_effect(*args, **kwargs):
                exec_task._last_buy_partial = True
                exec_task._last_buy_staged = {'明前龙井'}
                exec_task._last_buy_staged_lots = {'明前龙井': 100}
                exec_task._last_buy_unconfirmed = {'叫化童鸡'}
                exec_task._last_buy_initial_cargo = (0, 0, 500)
                exec_task._last_buy_cargo_full_early = False
                exec_task._last_restock_used = 2
                exec_task._last_buy_unlock_updates = {}
                exec_task._last_buy_cargo_full = False
                return True

            exec_task.buy_plan = Mock(side_effect=partial_buy_side_effect)
            exec_state = {}
            with patch('module.resonance.caravan.clear_trade_state'):
                next_city, _ = exec_task._execute_one_leg(
                    'A', {}, {'roles': {}}, exec_state,
                    ('profit_per_fatigue', 0, 0, False, False, 'none', False, False, False, {}, 'auto', None, False,
                     ('all', True, 30), {'products_by_city': {}}),
                )
            self.assertEqual(next_city, 'B')
            exec_task.buy_plan.assert_called_once()
            self.assertEqual(exec_state['expected_profit'], 0)
            self.assertTrue(exec_state['leg']['partial_buy'])

            # 7b) _buy_recovered_passenger_cargo: partial buy buys once and persists expected=0.
            pax_task = ResonanceCaravan.__new__(ResonanceCaravan)
            pax_task.config = SimpleNamespace(config_name='TEST', task_delay=Mock())
            pax_task.formation_overview = Mock(return_value=((35000, 39060), (192, 192), (15, 955)))
            pax_task.ui_goto_main = Mock()
            pax_task._read_current_fatigue = Mock(return_value=(100, 912))
            pax_task._plan_passenger_cargo = Mock(return_value={
                'from_city': 'A', 'to_city': 'B', 'is_passenger': True,
                'leg': dict(plan['leg'], fatigue=20),
            })
            pax_task._log_planned_leg = Mock(return_value=(0, False, None))
            pax_task._leg_drive_fatigue = Mock(return_value=20)
            pax_task._restock_reserve_books = Mock(return_value=0)
            pax_task._trade_state_file = Mock(return_value=state_path)

            def pax_partial_side_effect(*args, **kwargs):
                pax_task._last_buy_partial = True
                pax_task._last_buy_staged = {'明前龙井'}
                pax_task._last_buy_staged_lots = {'明前龙井': 100}
                pax_task._last_buy_unconfirmed = {'叫化童鸡'}
                pax_task._last_buy_initial_cargo = (15, 0, 955)
                pax_task._last_buy_cargo_full_early = False
                pax_task._last_restock_used = 2
                return True

            pax_task.buy_plan = Mock(side_effect=pax_partial_side_effect)
            pax_state = {}
            with patch('module.resonance.caravan.fetch_prices', return_value={'dummy': 1}):
                self.assertTrue(pax_task._buy_recovered_passenger_cargo(
                    'A', 'B', False, pax_state, {'products_by_city': {}},
                    {'roles': {}, 'maxLot': 955}, 'profit_per_fatigue', 0, 0, 'auto', 'all',
                ))
            pax_task.buy_plan.assert_called_once()
            self.assertEqual(pax_state['expected_profit'], 0)
            self.assertTrue(pax_state['leg']['partial_buy'])

    def test_single_item_lot_completeness_end_to_end(self):
        from itertools import count
        from alasio.device.base import DeviceBase
        from module.base.button import Button
        from module.base.utils import load_image
        from module.resonance import assets
        from module.resonance.caravan import ResonanceCaravan, load_trade_state
        from module.resonance.trade import CARGO_OCR

        class _ReplayBuyDevice(DeviceBase):
            def __init__(self, frames):
                super().__init__(SimpleNamespace(Error=SimpleNamespace(ScreenshotLength=5)))
                self._frames = list(frames)
                self.screenshot_calls = 0
                self.click = Mock()
                self.stuck_record_clear = Mock()
                self.stuck_record_add = Mock()

            def screenshot(self):
                self.screenshot_calls += 1
                idx = min(self.screenshot_calls - 1, len(self._frames) - 1)
                self.set_image(self._frames[idx].copy())
                return self.image

        buy_base = load_image(assets.TRADE_BUY_CHECK.file)
        buy_staged = buy_base + load_image(assets.TRADE_CANCEL_ALL.file) + load_image(assets.TRADE_BUY_CONFIRM.file)
        btn_a = Button(area=(500, 145, 852, 258), color=(0, 0, 0), button=(660, 170, 830, 233), name='CARD_A')
        cards = [[('明前龙井', btn_a, 145, 258)]] * 6
        plan = {
            'from_city': 'A',
            'to_city': 'B',
            'leg': {
                'restock': 1,
                'profit': 1000000,
                'combinations': [
                    {'name': '明前龙井', 'buy_lot': 10, 'available_lot': 10, 'single_profit': 100000, 'profit': 1000000},
                ],
            },
        }

        def run_buy_and_persist(state_path, frames, cargo_seq, restock_used=1):
            dev = _ReplayBuyDevice(frames)
            dev.set_image(frames[0].copy())
            buyer = ResonanceCaravan.__new__(ResonanceCaravan)
            buyer.config = SimpleNamespace(config_name='TEST')
            buyer.device = dev
            buyer.interval_timer = {}
            buyer.enter_exchange = Mock()
            buyer.ensure_max_mode = Mock()
            buyer.scroll_buy_list = Mock(return_value=False)
            buyer.negotiate = Mock()
            buyer._confirm_and_dismiss_report = Mock()
            buyer.visible_buy_cards = Mock(side_effect=cards)
            buyer.use_restock_books = Mock(return_value=restock_used)
            buyer._trade_state_file = Mock(return_value=state_path)
            with patch.object(CARGO_OCR, 'ocr', side_effect=cargo_seq), \
                    patch('module.base.timer.time', side_effect=count(100, 0.5)):
                self.assertTrue(buyer.buy_plan(plan['leg']))
            buyer._finish_bought_leg('A', plan, {}, 0, False, None, 'auto', 'TEST')
            return load_trade_state(state_path)

        def make_seller():
            seller = ResonanceCaravan.__new__(ResonanceCaravan)
            seller.config = SimpleNamespace(config_name='TEST')
            seller.sell_all = Mock(return_value=True)
            seller._last_sell_image = object()
            return seller

        with tempfile.TemporaryDirectory() as tmp:
            state_path = os.path.join(tmp, 'trade_state.json')

            # 1) Exact handoff repro: 0/500 -> 0+1/500 re-estimates expected_profit=100000 (not 1000000)
            short_state = run_buy_and_persist(state_path, [buy_staged] * 4, ['0+0/500', '0+1/500'], restock_used=1)
            self.assertEqual(short_state['expected_profit'], 100000)
            self.assertEqual(short_state['leg']['expected_profit'], 100000)
            self.assertEqual(short_state['leg']['planned_expected_profit'], 1000000)
            self.assertTrue(short_state['leg']['partial_buy'])
            self.assertTrue(short_state['leg']['expected_profit_reliable'])
            self.assertIn('short_lot', short_state['leg']['reasons'])

            seller = make_seller()
            with patch('module.resonance.caravan.read_sell_profit', return_value=100000), \
                    patch('module.resonance.caravan.record_trade_profit') as rec_profit:
                self.assertTrue(seller._sell_and_record_profit('B', short_state))
            self.assertEqual(rec_profit.call_args[0][1], 100000)
            self.assertFalse(rec_profit.call_args[1]['estimated'])

            with patch('module.resonance.caravan.read_sell_profit', return_value=None), \
                    patch('module.resonance.caravan.record_trade_profit') as rec_profit:
                self.assertTrue(seller._sell_and_record_profit('B', short_state))
            self.assertEqual(rec_profit.call_args[0][1], 100000)
            self.assertTrue(rec_profit.call_args[1]['estimated'])

            # 2) Unreliable lot evidence: unknown qty, over-available qty, full-cargo short buy
            unreliable_cases = [
                ('unknown_lot', [buy_base, buy_staged], [''] * 4, 'unknown_lot'),
                ('over_available_lot', [buy_staged] * 4, ['0+0/500', '0+15/500'], 'over_available_lot'),
                ('cargo_full_early', [buy_staged] * 4, ['495+0/500', '495+5/500'], 'cargo_full_early'),
            ]
            for label, frames, cargo_seq, exp_reason in unreliable_cases:
                with self.subTest(case=label):
                    st = run_buy_and_persist(state_path, frames, cargo_seq, restock_used=1)
                    self.assertEqual(st['expected_profit'], 0)
                    self.assertTrue(st['leg']['partial_buy'])
                    self.assertFalse(st['leg']['expected_profit_reliable'])
                    self.assertIn(exp_reason, st['leg']['reasons'])
                    s = make_seller()
                    with patch('module.resonance.caravan.read_sell_profit', return_value=100000), \
                            patch('module.resonance.caravan.record_trade_profit') as rec_profit:
                        self.assertTrue(s._sell_and_record_profit('B', st))
                    self.assertEqual(rec_profit.call_args[0][1], 100000)
                    self.assertFalse(rec_profit.call_args[1]['estimated'])
                    with patch('module.resonance.caravan.read_sell_profit', return_value=None), \
                            patch('module.resonance.caravan.record_trade_profit') as rec_profit, \
                            patch('module.resonance.caravan.record_restock_usage') as rec_restock:
                        self.assertTrue(s._sell_and_record_profit('B', st))
                    rec_profit.assert_not_called()
                    rec_restock.assert_called_once_with('TEST', 1, from_city='A', to_city='B')

            # 3) Complete buy (0/500 -> 0+10/500): no partial_buy, mocked sell keeps raw reading with diagnostics
            comp_state = run_buy_and_persist(state_path, [buy_staged] * 4, ['0+0/500', '0+10/500'], restock_used=1)
            self.assertEqual(comp_state['expected_profit'], 1000000)
            self.assertNotIn('partial_buy', comp_state['leg'])
            s_comp = make_seller()
            with patch('module.resonance.caravan.read_sell_profit', return_value=100000), \
                    patch('module.resonance.caravan.record_trade_profit') as rec_profit:
                self.assertTrue(s_comp._sell_and_record_profit('B', comp_state))
            self.assertEqual(rec_profit.call_args[0][1], 100000)
            self.assertFalse(rec_profit.call_args[1]['estimated'])
            self.assertEqual(rec_profit.call_args[1]['leg']['status'], 'normal')
            self.assertEqual(rec_profit.call_args[1]['leg']['profit_check']['status'], 'unreadable')

    def test_tail_item_over_plan_buy_end_to_end(self):
        from itertools import count
        from alasio.device.base import DeviceBase
        from module.base.button import Button
        from module.base.utils import load_image
        from module.resonance import assets
        from module.resonance.caravan import ResonanceCaravan, load_trade_state
        from module.resonance.trade import CARGO_OCR

        class _ReplayBuyDevice(DeviceBase):
            def __init__(self, frames):
                super().__init__(SimpleNamespace(Error=SimpleNamespace(ScreenshotLength=5)))
                self._frames = list(frames)
                self.screenshot_calls = 0
                self.click = Mock()
                self.stuck_record_clear = Mock()
                self.stuck_record_add = Mock()

            def screenshot(self):
                self.screenshot_calls += 1
                idx = min(self.screenshot_calls - 1, len(self._frames) - 1)
                self.set_image(self._frames[idx].copy())
                return self.image

        buy_base = load_image(assets.TRADE_BUY_CHECK.file)
        buy_staged = buy_base + load_image(assets.TRADE_CANCEL_ALL.file) + load_image(assets.TRADE_BUY_CONFIRM.file)
        btn_a = Button(area=(500, 145, 852, 258), color=(0, 0, 0), button=(660, 170, 830, 233), name='CARD_A')
        cards = [[('明前龙井', btn_a, 145, 258)]] * 6
        plan = {
            'from_city': 'A',
            'to_city': 'B',
            'leg': {
                'restock': 1,
                'profit': 500000,
                'combinations': [
                    {'name': '明前龙井', 'buy_lot': 5, 'available_lot': 10, 'single_profit': 100000, 'profit': 500000},
                ],
            },
        }

        def run_buy_and_persist(state_path, frames, cargo_seq, restock_used=1):
            dev = _ReplayBuyDevice(frames)
            dev.set_image(frames[0].copy())
            buyer = ResonanceCaravan.__new__(ResonanceCaravan)
            buyer.config = SimpleNamespace(config_name='TEST')
            buyer.device = dev
            buyer.interval_timer = {}
            buyer.enter_exchange = Mock()
            buyer.ensure_max_mode = Mock()
            buyer.scroll_buy_list = Mock(return_value=False)
            buyer.negotiate = Mock()
            buyer._confirm_and_dismiss_report = Mock()
            buyer.visible_buy_cards = Mock(side_effect=cards)
            buyer.use_restock_books = Mock(return_value=restock_used)
            buyer._trade_state_file = Mock(return_value=state_path)
            with patch.object(CARGO_OCR, 'ocr', side_effect=cargo_seq), \
                    patch('module.base.timer.time', side_effect=count(100, 0.5)):
                self.assertTrue(buyer.buy_plan(plan['leg']))
            buyer._confirm_and_dismiss_report.assert_called_once()
            buyer._finish_bought_leg('A', plan, {}, 0, False, None, 'auto', 'TEST')
            return buyer, load_trade_state(state_path)

        def make_seller():
            seller = ResonanceCaravan.__new__(ResonanceCaravan)
            seller.config = SimpleNamespace(config_name='TEST')
            seller.sell_all = Mock(return_value=True)
            seller._last_sell_image = object()
            return seller

        with tempfile.TemporaryDirectory() as tmp:
            state_path = os.path.join(tmp, 'trade_state.json')

            # Tail matrix: buy_lot=5, available_lot=10, single_profit=100000, planned_profit=500000
            matrix = [
                ('qty_3_short', [buy_staged] * 4, ['0+0/8', '0+3/8'],
                 True, 300000, True, 'short_lot', 310000, False),
                ('qty_5_exact', [buy_staged] * 4, ['0+0/8', '0+5/8'],
                 False, 500000, None, None, 510000, False),
                ('qty_8_over_plan_fills_cargo', [buy_staged] * 4, ['0+0/8', '0+8/8'],
                 True, 800000, True, 'over_plan_lot', 790000, False),
                ('qty_10_over_plan_avail', [buy_staged] * 4, ['0+0/500', '0+10/500'],
                 True, 1000000, True, 'over_plan_lot', 990000, False),
                ('qty_12_over_avail', [buy_staged] * 4, ['0+0/500', '0+12/500'],
                 True, 0, False, 'over_available_lot', 1150000, False),
                ('qty_unknown', [buy_base, buy_staged], [''] * 4,
                 True, 0, False, 'unknown_lot', 480000, False),
                ('qty_8_nonempty_initial', [buy_staged] * 4, ['1+0/9', '1+8/9'],
                 True, 0, False, 'over_plan_lot', 810000, False),
            ]
            for (label, frames, cargo_seq, exp_partial, exp_profit, exp_reliable,
                 exp_reason, real_ocr, _unused) in matrix:
                with self.subTest(case=label):
                    buyer, st = run_buy_and_persist(state_path, frames, cargo_seq, restock_used=1)
                    self.assertEqual(st['expected_profit'], exp_profit)
                    self.assertEqual(st['leg']['expected_profit'], exp_profit)
                    if exp_partial:
                        self.assertTrue(st['leg']['partial_buy'])
                        self.assertEqual(st['leg']['planned_expected_profit'], 500000)
                        self.assertEqual(st['leg']['expected_profit_reliable'], exp_reliable)
                        self.assertIn(exp_reason, st['leg']['reasons'])
                        if label == 'qty_8_over_plan_fills_cargo':
                            self.assertFalse(buyer._last_buy_cargo_full_early)
                            self.assertNotIn('cargo_full_early', st['leg']['reasons'])
                    else:
                        self.assertNotIn('partial_buy', st['leg'])

                    # Real sell OCR preserved as-is with estimated=False
                    s_real = make_seller()
                    with patch('module.resonance.caravan.read_sell_profit', return_value=real_ocr), \
                            patch('module.resonance.caravan.record_trade_profit') as rec_profit:
                        self.assertTrue(s_real._sell_and_record_profit('B', st))
                    self.assertEqual(rec_profit.call_args[0][1], real_ocr)
                    self.assertFalse(rec_profit.call_args[1]['estimated'])
                    self.assertEqual(
                        rec_profit.call_args[1]['leg']['status'],
                        'abnormal' if exp_partial else 'normal',
                    )

                    # Empty sell OCR
                    s_empty = make_seller()
                    with patch('module.resonance.caravan.read_sell_profit', return_value=None), \
                            patch('module.resonance.caravan.record_trade_profit') as rec_profit, \
                            patch('module.resonance.caravan.record_restock_usage') as rec_restock:
                        self.assertTrue(s_empty._sell_and_record_profit('B', st))
                    if exp_profit > 0:
                        self.assertEqual(rec_profit.call_args[0][1], exp_profit)
                        self.assertTrue(rec_profit.call_args[1]['estimated'])
                        rec_restock.assert_not_called()
                    else:
                        rec_profit.assert_not_called()
                        rec_restock.assert_called_once_with('TEST', 1, from_city='A', to_city='B')

                    # Complete order without pre-confirm recheck keeps raw reading with diagnostics
                    if label == 'qty_5_exact':
                        s_drop = make_seller()
                        with patch('module.resonance.caravan.read_sell_profit', return_value=50000), \
                                patch('module.resonance.caravan.record_trade_profit') as rec_profit:
                            self.assertTrue(s_drop._sell_and_record_profit('B', st))
                        self.assertEqual(rec_profit.call_args[0][1], 50000)
                        self.assertFalse(rec_profit.call_args[1]['estimated'])
                        self.assertEqual(rec_profit.call_args[1]['leg']['status'], 'normal')
                        self.assertEqual(rec_profit.call_args[1]['leg']['profit_check']['status'], 'unreadable')

            # Direct _estimate_partial_buy_profit() checks: missing single_profit returns (0, False)
            est_task = ResonanceCaravan.__new__(ResonanceCaravan)
            est_task._last_buy_staged = {'明前龙井'}
            est_task._last_buy_staged_lots = {'明前龙井': 8}
            est_task._last_buy_unconfirmed = set()
            est_task._last_buy_unknown_lots = set()
            est_task._last_buy_over_lots = {}
            est_task._last_buy_cargo_full_early = False
            est_task._last_buy_initial_cargo = (0, 0, 8)
            self.assertEqual(est_task._estimate_partial_buy_profit(plan['leg']), (800000, True))
            no_single_leg = {
                'combinations': [{'name': '明前龙井', 'buy_lot': 5, 'available_lot': 10, 'profit': 500000}],
            }
            self.assertEqual(est_task._estimate_partial_buy_profit(no_single_leg), (0, False))

            # Legacy checkpoint (no partial_buy key) keeps raw reading without blind overwrite & keeps empty fallback
            legacy_state = {'bought_city': 'A', 'target_city': 'B', 'expected_profit': 500000, 'restock_used': 1}
            s_legacy = make_seller()
            with patch('module.resonance.caravan.read_sell_profit', return_value=50000), \
                    patch('module.resonance.caravan.record_trade_profit') as rec_profit:
                self.assertTrue(s_legacy._sell_and_record_profit('B', legacy_state))
            self.assertEqual(rec_profit.call_args[0][1], 50000)
            self.assertFalse(rec_profit.call_args[1]['estimated'])
            self.assertEqual(rec_profit.call_args[1]['leg']['status'], 'normal')
            self.assertEqual(rec_profit.call_args[1]['leg']['profit_check']['status'], 'unreadable')
            with patch('module.resonance.caravan.read_sell_profit', return_value=None), \
                    patch('module.resonance.caravan.record_trade_profit') as rec_profit:
                self.assertTrue(s_legacy._sell_and_record_profit('B', legacy_state))
            self.assertEqual(rec_profit.call_args[0][1], 500000)
            self.assertTrue(rec_profit.call_args[1]['estimated'])
            self.assertEqual(rec_profit.call_args[1]['restock_used'], 1)

    def test_sell_profit_pre_confirm_verification_matrix(self):
        from itertools import count
        import numpy as np
        from PIL import Image, ImageDraw, ImageFont
        from alasio.device.base import DeviceBase
        from module.base.utils import load_image
        from module.resonance import assets
        from module.resonance.caravan import PROFIT_OCR, ResonanceCaravan, read_sell_profit
        from module.resonance.ocr import get_resonance_ocr
        from module.resonance.trade import WULIN_CITY, is_suspect_low_sell_profit

        class _ReplaySellDevice(DeviceBase):
            def __init__(self, frames):
                super().__init__(SimpleNamespace(Error=SimpleNamespace(ScreenshotLength=5)))
                self._frames = list(frames)
                self.screenshot_calls = 0
                self.click = Mock()
                self.stuck_record_clear = Mock()
                self.stuck_record_add = Mock()

            def screenshot(self):
                self.screenshot_calls += 1
                idx = min(self.screenshot_calls, len(self._frames) - 1)
                self.set_image(self._frames[idx].copy())
                return self.image

        sell_staged = load_image(assets.TRADE_SELL_CHECK.file) + load_image(assets.TRADE_CANCEL_ALL.file)
        other_page = np.zeros_like(sell_staged)

        def make_task(frames, cargo_seq=None):
            dev = _ReplaySellDevice(frames)
            dev.set_image(frames[0].copy())
            task = ResonanceCaravan.__new__(ResonanceCaravan)
            task.config = SimpleNamespace(config_name='TEST')
            task.device = dev
            task.interval_timer = {}
            task.enter_exchange = Mock()
            task.ensure_max_mode = Mock()
            task._stage_sell_all = Mock(return_value=True)
            task.wait_until_still = Mock(return_value=True)
            task._should_raise_sell = Mock(return_value=False)
            task.negotiate = Mock()
            task._confirm_and_dismiss_report = Mock()
            task.observe_trade_fatigue = Mock(return_value=None)
            if cargo_seq is not None:
                task.read_cargo = Mock(side_effect=cargo_seq)
            else:
                task.read_cargo = Mock(return_value=(100, -100, 500))
            return task, dev

        # Direct helper boundary checks
        self.assertFalse(is_suspect_low_sell_profit(200000, 800000))  # exact 25%
        self.assertTrue(is_suspect_low_sell_profit(199999, 800000))
        self.assertFalse(is_suspect_low_sell_profit(150000, 199999))  # expected < 200k
        self.assertFalse(is_suspect_low_sell_profit(0, 800000))
        self.assertFalse(is_suspect_low_sell_profit(-50000, 800000))
        self.assertFalse(is_suspect_low_sell_profit(None, 800000))

        # 1) Dropped digit recovered on fresh pre-confirm frames -> records recovered figure
        task, dev = make_task([sell_staged] * 4)
        state = {'bought_city': 'A', 'target_city': 'B', 'expected_profit': 2731892, 'restock_used': 2}
        with patch.object(PROFIT_OCR, 'ocr', side_effect=[['+250,623'], ['+2,250,623'], ['+2,250,623']]), \
                patch('module.resonance.caravan.record_trade_profit') as rec, \
                patch('module.base.timer.time', side_effect=count(10, 0.2)):
            self.assertTrue(task._sell_and_record_profit('B', state))
        self.assertEqual(dev.screenshot_calls, 2)
        self.assertIsNone(task._pending_sell_profit_ctx)
        task._confirm_and_dismiss_report.assert_called_once()
        self.assertEqual(rec.call_args[0][1], 2250623)
        self.assertFalse(rec.call_args[1]['estimated'])
        self.assertEqual(rec.call_args[1]['leg']['status'], 'normal')
        self.assertEqual(rec.call_args[1]['leg']['profit_check']['status'], 'recovered')
        self.assertEqual(rec.call_args[1]['leg']['profit_check']['initial_profit'], 250623)
        self.assertEqual(rec.call_args[1]['leg']['profit_check']['frames'], 2)

        # 2) Stable real low profit (150,000 on 800,000 8-lot tail buy) with mocked OCR
        tail_state = {
            'bought_city': 'A', 'target_city': 'B', 'expected_profit': 800000, 'restock_used': 1,
            'leg': {
                'partial_buy': True, 'expected_profit_reliable': True,
                'expected_profit': 800000, 'planned_expected_profit': 500000,
                'reasons': ['partial_buy', 'over_plan_lot'],
            },
        }
        task, dev = make_task([sell_staged] * 4)
        with patch.object(PROFIT_OCR, 'ocr', side_effect=[['+150,000'], ['+150,000'], ['+150,000']]), \
                patch('module.resonance.caravan.record_trade_profit') as rec, \
                patch('module.base.timer.time', side_effect=count(20, 0.2)):
            self.assertTrue(task._sell_and_record_profit('B', tail_state))
        self.assertEqual(dev.screenshot_calls, 2)
        self.assertEqual(rec.call_args[0][1], 150000)
        self.assertFalse(rec.call_args[1]['estimated'])
        self.assertEqual(rec.call_args[1]['restock_used'], 1)
        self.assertEqual(rec.call_args[1]['leg']['reasons'], ['partial_buy', 'over_plan_lot'])
        self.assertEqual(rec.call_args[1]['leg']['profit_check']['status'], 'confirmed_low')

        # 2b) Real ONNX OCR synthetic '+150,000' frame replay for the 8-lot tail buy
        if get_resonance_ocr().available():
            synth = sell_staged.copy()
            pil = Image.fromarray(synth)
            draw = ImageDraw.Draw(pil)
            draw.rectangle((1050, 534, 1255, 566), fill=(24, 24, 28))
            font = None
            for font_path in ('C:/Windows/Fonts/arial.ttf', 'C:/Windows/Fonts/msyh.ttc', 'C:/Windows/Fonts/simhei.ttf'):
                if os.path.exists(font_path):
                    font = ImageFont.truetype(font_path, 26)
                    break
            if font is None:
                font = ImageFont.load_default()
            draw.text((1062, 535), '+150,000', fill=(245, 245, 245), font=font)
            synth_frame = np.array(pil)
            self.assertEqual(read_sell_profit(synth_frame), 150000)
            task, dev = make_task([synth_frame] * 4)
            with patch('module.resonance.caravan.record_trade_profit') as rec, \
                    patch('module.base.timer.time', side_effect=count(30, 0.2)):
                self.assertTrue(task._sell_and_record_profit('B', tail_state))
            self.assertEqual(dev.screenshot_calls, 2)
            self.assertEqual(rec.call_args[0][1], 150000)
            self.assertFalse(rec.call_args[1]['estimated'])
            self.assertEqual(rec.call_args[1]['leg']['profit_check']['status'], 'confirmed_low')

        # 3) Conflicting fresh frames keep initial raw reading without overwriting
        for seq_name, ocr_seq in (
            ('disagreeing_values', [['+250,623'], ['+2,250,623'], ['+180,000']]),
            ('one_recovered_one_blank', [['+250,623'], ['+2,250,623'], ['']]),
        ):
            with self.subTest(conflict=seq_name):
                task, dev = make_task([sell_staged] * 4)
                with patch.object(PROFIT_OCR, 'ocr', side_effect=ocr_seq), \
                        patch('module.resonance.caravan.record_trade_profit') as rec, \
                        patch('module.base.timer.time', side_effect=count(40, 0.2)):
                    self.assertTrue(task._sell_and_record_profit('B', state))
                self.assertEqual(dev.screenshot_calls, 2)
                self.assertEqual(rec.call_args[0][1], 250623)
                self.assertFalse(rec.call_args[1]['estimated'])
                self.assertEqual(rec.call_args[1]['leg']['status'], 'normal')
                self.assertEqual(rec.call_args[1]['leg']['profit_check']['status'], 'conflict')

        # 4) Exact 25% boundary, negative, and zero -> status='direct' with 0 recheck frames
        b_state = {'bought_city': 'A', 'target_city': 'B', 'expected_profit': 800000}
        for label, ocr_text, exp_val in (
            ('exact_25_pct', '+200,000', 200000),
            ('zero_profit', '0', 0),
            ('negative_profit', '-50,000', -50000),
        ):
            with self.subTest(direct_case=label):
                task, dev = make_task([sell_staged])
                with patch.object(PROFIT_OCR, 'ocr', return_value=[ocr_text]), \
                        patch('module.resonance.caravan.record_trade_profit') as rec:
                    self.assertTrue(task._sell_and_record_profit('B', b_state))
                self.assertEqual(dev.screenshot_calls, 0)
                self.assertEqual(rec.call_args[0][1], exp_val)
                self.assertFalse(rec.call_args[1]['estimated'])
                self.assertNotIn('profit_check', rec.call_args[1]['leg'])

        # 5) Empty OCR: recovered_from_blank (even if low), unreadable w/ reliable expected, unreadable w/o expected
        task, dev = make_task([sell_staged] * 3)
        with patch.object(PROFIT_OCR, 'ocr', side_effect=[[''], ['+150,000']]), \
                patch('module.resonance.caravan.record_trade_profit') as rec, \
                patch('module.base.timer.time', side_effect=count(50, 0.2)):
            self.assertTrue(task._sell_and_record_profit('B', b_state))
        self.assertEqual(dev.screenshot_calls, 1)
        self.assertEqual(rec.call_args[0][1], 150000)
        self.assertFalse(rec.call_args[1]['estimated'])
        self.assertEqual(rec.call_args[1]['leg']['profit_check']['status'], 'recovered_from_blank')

        task, dev = make_task([sell_staged] * 3)
        with patch.object(PROFIT_OCR, 'ocr', side_effect=[[''], ['']]), \
                patch('module.resonance.caravan.record_trade_profit') as rec, \
                patch('module.base.timer.time', side_effect=count(60, 0.2)):
            self.assertTrue(task._sell_and_record_profit('B', b_state))
        self.assertEqual(dev.screenshot_calls, 1)
        self.assertEqual(rec.call_args[0][1], 800000)
        self.assertTrue(rec.call_args[1]['estimated'])
        self.assertEqual(rec.call_args[1]['leg']['profit_check']['status'], 'unreadable')

        unrel_state = {
            'bought_city': 'A', 'target_city': 'B', 'expected_profit': 0, 'restock_used': 2,
            'leg': {'partial_buy': True, 'expected_profit_reliable': False, 'reasons': ['partial_buy']},
        }
        task, dev = make_task([sell_staged] * 3)
        with patch.object(PROFIT_OCR, 'ocr', side_effect=[[''], ['']]), \
                patch('module.resonance.caravan.record_trade_profit') as rec, \
                patch('module.resonance.caravan.record_restock_usage') as rec_restock, \
                patch('module.base.timer.time', side_effect=count(70, 0.2)):
            self.assertTrue(task._sell_and_record_profit('B', unrel_state))
        self.assertEqual(dev.screenshot_calls, 1)
        rec.assert_not_called()
        rec_restock.assert_called_once_with('TEST', 2, from_city='A', to_city='B')

        # 6) Foreign currency (WULIN_CITY, rate 20) compares & scales in iron coins
        wulin_state = {'bought_city': '岚心城', 'target_city': WULIN_CITY, 'expected_profit': 2000000}
        task, dev = make_task([sell_staged] * 4)
        with patch.object(PROFIT_OCR, 'ocr', side_effect=[['+10,000'], ['+90,000'], ['+90,000']]), \
                patch('module.resonance.caravan.record_trade_profit') as rec, \
                patch('module.base.timer.time', side_effect=count(80, 0.2)):
            self.assertTrue(task._sell_and_record_profit(WULIN_CITY, wulin_state))
        self.assertEqual(rec.call_args[0][1], 1800000)
        self.assertFalse(rec.call_args[1]['estimated'])
        self.assertEqual(rec.call_args[1]['leg']['profit_check']['status'], 'recovered')
        self.assertEqual(rec.call_args[1]['leg']['profit_check']['currency_rate'], 20)
        self.assertEqual(rec.call_args[1]['leg']['profit_check']['initial_raw'], 10000)
        self.assertEqual(rec.call_args[1]['leg']['profit_check']['raw_profit'], 90000)

        task, dev = make_task([sell_staged] * 4)
        with patch.object(PROFIT_OCR, 'ocr', side_effect=[['+10,000'], ['+10,000'], ['+10,000']]), \
                patch('module.resonance.caravan.record_trade_profit') as rec, \
                patch('module.base.timer.time', side_effect=count(90, 0.2)):
            self.assertTrue(task._sell_and_record_profit(WULIN_CITY, wulin_state))
        self.assertEqual(rec.call_args[0][1], 200000)
        self.assertFalse(rec.call_args[1]['estimated'])
        self.assertEqual(rec.call_args[1]['leg']['profit_check']['status'], 'confirmed_low')

        task, dev = make_task([sell_staged])
        with patch.object(PROFIT_OCR, 'ocr', return_value=['+30,000']), \
                patch('module.resonance.caravan.record_trade_profit') as rec:
            self.assertTrue(task._sell_and_record_profit(WULIN_CITY, wulin_state))
        self.assertEqual(dev.screenshot_calls, 0)
        self.assertEqual(rec.call_args[0][1], 600000)
        self.assertNotIn('profit_check', rec.call_args[1]['leg'])

        # 7) Legacy checkpoint (no leg dict) confirms low profit without blind overwrite
        legacy_state = {'bought_city': 'A', 'target_city': 'B', 'expected_profit': 800000, 'restock_used': 1}
        task, dev = make_task([sell_staged] * 4)
        with patch.object(PROFIT_OCR, 'ocr', side_effect=[['+150,000'], ['+150,000'], ['+150,000']]), \
                patch('module.resonance.caravan.record_trade_profit') as rec, \
                patch('module.base.timer.time', side_effect=count(100, 0.2)):
            self.assertTrue(task._sell_and_record_profit('B', legacy_state))
        self.assertEqual(rec.call_args[0][1], 150000)
        self.assertFalse(rec.call_args[1]['estimated'])
        self.assertEqual(rec.call_args[1]['leg']['status'], 'normal')
        self.assertEqual(rec.call_args[1]['leg']['profit_check']['status'], 'confirmed_low')

        # 8) Page change, batch change, and unverified cargo refuse confirm and trigger retry/TaskFailed
        from module.exception import TaskFailed
        from module.resonance.trade import is_valid_sell_cargo

        self.assertTrue(is_valid_sell_cargo((100, -100, 500)))
        self.assertTrue(is_valid_sell_cargo((915, -120, 795)))  # overloaded train unloading allowed
        self.assertFalse(is_valid_sell_cargo(None))
        self.assertFalse(is_valid_sell_cargo((0, 0, 500)))
        self.assertFalse(is_valid_sell_cargo((8, 8, 500)))
        self.assertFalse(is_valid_sell_cargo((8, -9, 500)))
        self.assertFalse(is_valid_sell_cargo((8, -8, 0)))

        for abort_label, frames_seq, cargo_seq in (
            ('page_changed', [sell_staged, other_page, sell_staged, other_page], None),
            ('batch_changed', [sell_staged] * 6, [(100, -100, 500), (100, -50, 500),
                                                  (100, -100, 500), (100, -50, 500)]),
            ('cargo_unverified', [sell_staged] * 6, [None, None]),
        ):
            with self.subTest(abort=abort_label):
                task, dev = make_task(frames_seq, cargo_seq=cargo_seq)
                task.ui_goto_main = Mock()
                task.config = SimpleNamespace(config_name='TEST', task_delay=Mock())
                task._cancel_staged_sell = Mock(return_value=True)
                task._stage_sell_all = Mock(return_value=True)
                with patch.object(PROFIT_OCR, 'ocr', return_value=['+150,000']), \
                        patch('module.resonance.caravan.record_trade_profit') as rec, \
                        patch('module.base.timer.time', side_effect=count(110, 0.2)):
                    with self.assertRaises(TaskFailed):
                        task._sell_and_record_profit('B', b_state)
                task._confirm_and_dismiss_report.assert_not_called()
                rec.assert_not_called()
                task.ui_goto_main.assert_called_once()
                task.config.task_delay.assert_called_once_with(minute=10)
                self.assertEqual(task._last_sell_aborted['status'], abort_label)
                self.assertFalse(task._last_sell_aborted['allow_confirm'])
                self.assertEqual(task.enter_exchange.call_count, 2)

        # 9) Pending context is cleared even if sell_all raises
        err_task = ResonanceCaravan.__new__(ResonanceCaravan)
        err_task.config = SimpleNamespace(config_name='TEST')
        err_task.sell_all = Mock(side_effect=RuntimeError('boom'))
        with self.assertRaises(RuntimeError):
            err_task._sell_and_record_profit('B', b_state)
        self.assertIsNone(err_task._pending_sell_profit_ctx)

    def test_sell_pre_confirm_batch_guard_end_to_end(self):
        from itertools import count
        import numpy as np
        from PIL import Image, ImageDraw, ImageFont
        from alasio.device.base import DeviceBase
        from module.base.utils import load_image
        from module.exception import TaskFailed
        from module.resonance import assets
        from module.resonance.caravan import PROFIT_OCR, ResonanceCaravan, read_sell_profit
        from module.resonance.ocr import get_resonance_ocr
        from module.resonance.trade import CARGO_AREA
        from module.resonance.trade_state import load_trade_state, save_trade_state

        def _combine(*buttons):
            acc = np.zeros_like(load_image(buttons[0].file), dtype=np.int16)
            for b in buttons:
                acc += load_image(b.file).astype(np.int16)
            return np.clip(acc, 0, 255).astype(np.uint8)

        sell_empty = _combine(assets.TRADE_SELL_CHECK, assets.TRADE_SELL_ALL)
        sell_empty[150:400, 484:496] = (230, 190, 40)  # yellow bar -> has_sell_cargo() is True
        sell_staged_base = _combine(assets.TRADE_SELL_CHECK, assets.TRADE_CANCEL_ALL, assets.TRADE_SELL_CONFIRM)
        sell_report = load_image(assets.TRADE_SELL_REPORT.file)
        other_page = np.zeros_like(sell_empty)

        font_path = next(
            (p for p in ('C:/Windows/Fonts/arial.ttf', 'C:/Windows/Fonts/msyh.ttc', 'C:/Windows/Fonts/simhei.ttf')
             if os.path.exists(p)),
            None,
        )
        profit_font = ImageFont.truetype(font_path, 26) if font_path else ImageFont.load_default()
        cargo_font = ImageFont.truetype(font_path, 20) if font_path else ImageFont.load_default()

        def make_sell_frame(cargo_text, profit_text):
            pil = Image.fromarray(sell_staged_base.copy())
            draw = ImageDraw.Draw(pil)
            if cargo_text is not None:
                draw.rectangle(CARGO_AREA, fill=(24, 24, 28))
                draw.text((CARGO_AREA[0] + 6, CARGO_AREA[1] + 4), cargo_text, fill=(245, 245, 245), font=cargo_font)
            if profit_text is not None:
                draw.rectangle((1050, 534, 1255, 566), fill=(24, 24, 28))
                draw.text((1062, 535), profit_text, fill=(245, 245, 245), font=profit_font)
            return np.array(pil)

        class _SellFlowDevice(DeviceBase):
            def __init__(self, attempts):
                super().__init__(SimpleNamespace(Error=SimpleNamespace(ScreenshotLength=5)))
                self._attempts = list(attempts)  # list of lists of frames per stage
                self._stage_idx = -1
                self._frame_idx = 0
                self._mode = 'empty'
                self.set_image(sell_empty.copy())
                self.clicks = []
                self.stuck_record_clear = Mock()
                self.stuck_record_add = Mock()

            def _cur_frame(self):
                if self._mode == 'empty':
                    return sell_empty
                if self._mode == 'report':
                    return sell_report
                seq = self._attempts[min(self._stage_idx, len(self._attempts) - 1)]
                return seq[min(self._frame_idx, len(seq) - 1)]

            def screenshot(self):
                if self._mode == 'staged':
                    self._frame_idx += 1
                    self.set_image(self._cur_frame().copy())
                return self.image

            def reset_to_sell_empty(self):
                self._mode = 'empty'
                self.set_image(sell_empty.copy())

            def click(self, button, *args, **kwargs):
                name = getattr(button, 'name', str(button))
                self.clicks.append((name, self.image.copy()))
                if button is assets.TRADE_SELL_ALL:
                    self._stage_idx += 1
                    self._frame_idx = 0
                    self._mode = 'staged'
                    self.set_image(self._cur_frame().copy())
                elif button is assets.TRADE_CANCEL_ALL:
                    self.reset_to_sell_empty()
                elif button is assets.TRADE_SELL_CONFIRM:
                    self._mode = 'report'
                    self.set_image(sell_report.copy())
                elif button is assets.TRADE_SELL_REPORT:
                    self.reset_to_sell_empty()

        def make_e2e_task(attempts, state_path=None):
            dev = _SellFlowDevice(attempts)
            task = ResonanceCaravan.__new__(ResonanceCaravan)
            task.config = SimpleNamespace(config_name='TEST', task_delay=Mock())
            task.device = dev
            task.interval_timer = {}
            task.enter_exchange = Mock(side_effect=lambda *a, **kw: dev.reset_to_sell_empty())
            task.ensure_max_mode = Mock()
            task.wait_until_still = Mock(return_value=True)
            task._should_raise_sell = Mock(return_value=True)
            task.negotiate = Mock()
            task.observe_trade_fatigue = Mock(return_value=None)
            task.ui_goto_main = Mock()
            task.ui_current = None
            task.handle_reward_popup = Mock(return_value=False)
            if state_path is not None:
                task._trade_state_file = Mock(return_value=state_path)
            return task, dev

        def confirm_clicks(dev):
            return [(n, f) for n, f in dev.clicks if n == 'TRADE_SELL_CONFIRM']

        def cancel_clicks(dev):
            return [(n, f) for n, f in dev.clicks if n == 'TRADE_CANCEL_ALL']

        def report_clicks(dev):
            return [(n, f) for n, f in dev.clicks if n == 'TRADE_SELL_REPORT']

        # 1) batch_changed recovery (real _confirm_and_dismiss_report, mocked OCR for determinism)
        f8_150 = make_sell_frame('8-8/500', '+150,000')
        f4_75 = make_sell_frame('4-4/500', '+75,000')
        task, dev = make_e2e_task([[f8_150, f8_150, f4_75], [f4_75, f4_75, f4_75]])
        state = {'bought_city': 'A', 'target_city': 'B', 'expected_profit': 800000, 'restock_used': 1}
        task.read_cargo = Mock(side_effect=[
            (8, -8, 500),  # attempt 0 before
            (4, -4, 500),  # attempt 0 recheck -> batch_changed!
            (4, -4, 500),  # attempt 1 before
            (4, -4, 500),  # attempt 1 recheck 1
            (4, -4, 500),  # attempt 1 recheck 2
        ])
        with patch.object(PROFIT_OCR, 'ocr', side_effect=[
            ['+150,000'],  # attempt 0 initial
            ['+75,000'],   # attempt 1 initial
            ['+75,000'],   # attempt 1 recheck 1
            ['+75,000'],   # attempt 1 recheck 2
        ]), patch('module.resonance.caravan.record_trade_profit') as rec, \
                patch('module.base.timer.time', side_effect=count(100, 0.2)):
            self.assertTrue(task._sell_and_record_profit('B', state, raise_target=20))

        self.assertEqual(task.enter_exchange.call_count, 2)
        task.negotiate.assert_called_once()  # never double-spends fatigue on retry
        self.assertEqual(len(cancel_clicks(dev)), 1)
        self.assertEqual(len(confirm_clicks(dev)), 1)
        self.assertEqual(len(report_clicks(dev)), 1)
        # Verify the click order: stage0 -> cancel -> stage1 -> confirm -> report
        click_names = [n for n, _ in dev.clicks]
        self.assertEqual(click_names, [
            'TRADE_SELL_ALL', 'TRADE_CANCEL_ALL', 'TRADE_SELL_ALL', 'TRADE_SELL_CONFIRM', 'TRADE_SELL_REPORT',
        ])
        self.assertEqual(rec.call_args[0][1], 75000)
        self.assertFalse(rec.call_args[1]['estimated'])
        pc = rec.call_args[1]['leg']['profit_check']
        self.assertTrue(pc['reverified'])
        self.assertEqual(pc['previous_abort'], 'batch_changed')
        self.assertEqual(pc['status'], 'confirmed_low')
        self.assertEqual(pc['cargo'], [4, -4, 500])

        # 2) Persistent batch_changed through _execute_one_leg(): preserves in-memory & on-disk checkpoint
        # 3) Persistent page_changed through _execute_one_leg(): 0 confirm & 0 cancel clicks, preserves checkpoint
        # 4) Unreadable cargo ((None, None) & ((8,-8,500), None)) through _execute_one_leg(): cargo_unverified
        opts = ('profit_per_fatigue', 0, 0, False, False, 'none', False, False, False, {}, 'auto', None, False,
                ('all', False, 30), {'products_by_city': {}})
        with tempfile.TemporaryDirectory() as tmp:
            state_path = os.path.join(tmp, 'trade_state.json')
            for label, attempts, cargo_seq, exp_status, exp_cancels in (
                ('persistent_batch_changed',
                 [[f8_150, f8_150, f4_75], [f8_150, f8_150, f4_75]],
                 [(8, -8, 500), (4, -4, 500), (8, -8, 500), (4, -4, 500)],
                 'batch_changed', 2),
                ('persistent_page_changed',
                 [[f8_150, f8_150, other_page], [f8_150, f8_150, other_page]],
                 [(8, -8, 500), (8, -8, 500)],
                 'page_changed', 0),
                ('unreadable_cargo_both_none',
                 [[f8_150, f8_150, f8_150], [f8_150, f8_150, f8_150]],
                 [None, None],
                 'cargo_unverified', 2),
                ('unreadable_cargo_on_recheck',
                 [[f8_150, f8_150, f8_150], [f8_150, f8_150, f8_150]],
                 [(8, -8, 500), None, (8, -8, 500), None],
                 'cargo_unverified', 2),
            ):
                with self.subTest(case=label):
                    save_trade_state('A', 'B', expected_profit=800000, restock_used=2, path=state_path)
                    disk_before = load_trade_state(state_path)
                    mem_state = dict(disk_before)
                    task, dev = make_e2e_task(attempts, state_path=state_path)
                    task.read_cargo = Mock(side_effect=cargo_seq)
                    with patch.object(PROFIT_OCR, 'ocr', return_value=['+150,000']), \
                            patch('module.resonance.caravan.record_trade_profit') as rec, \
                            patch('module.resonance.caravan.record_restock_usage') as rec_restock, \
                            patch('module.base.timer.time', side_effect=count(200, 0.2)):
                        with self.assertRaises(TaskFailed):
                            task._execute_one_leg('B', {}, {'roles': {}}, mem_state, opts)
                    self.assertEqual(len(confirm_clicks(dev)), 0)
                    self.assertEqual(len(cancel_clicks(dev)), exp_cancels)
                    rec.assert_not_called()
                    rec_restock.assert_not_called()
                    task.ui_goto_main.assert_called_once()
                    task.config.task_delay.assert_called_once_with(minute=10)
                    self.assertEqual(task._last_sell_aborted['status'], exp_status)
                    self.assertEqual(mem_state, disk_before)
                    self.assertEqual(load_trade_state(state_path), disk_before)

        # 5) Real ONNX OCR + real _confirm_and_dismiss_report + real template matching
        if not get_resonance_ocr().available():
            self.skipTest('Resonance ONNX OCR unavailable')
        task, dev = make_e2e_task([[f8_150, f8_150, f4_75], [f4_75, f4_75, f4_75]])
        state = {'bought_city': 'A', 'target_city': 'B', 'expected_profit': 800000, 'restock_used': 1}
        with patch('module.resonance.caravan.record_trade_profit') as rec, \
                patch('module.base.timer.time', side_effect=count(300, 0.2)):
            self.assertTrue(task._sell_and_record_profit('B', state))
        self.assertEqual(len(cancel_clicks(dev)), 1)
        confirms = confirm_clicks(dev)
        self.assertEqual(len(confirms), 1)
        confirmed_frame = confirms[0][1]
        probe = ResonanceCaravan.__new__(ResonanceCaravan)
        probe.device = SimpleNamespace(image=confirmed_frame)
        self.assertEqual(probe.read_cargo(), (4, -4, 500))
        self.assertEqual(read_sell_profit(confirmed_frame), 75000)
        self.assertEqual(len(report_clicks(dev)), 1)
        self.assertEqual(rec.call_args[0][1], 75000)
        self.assertFalse(rec.call_args[1]['estimated'])
        pc = rec.call_args[1]['leg']['profit_check']
        self.assertTrue(pc['reverified'])
        self.assertEqual(pc['previous_abort'], 'batch_changed')
        self.assertEqual(pc['cargo'], [4, -4, 500])

    def test_sell_reconfirm_cancel_and_reentry_safety_regressions(self):
        from itertools import count
        import numpy as np
        from PIL import Image, ImageDraw, ImageFont
        from alasio.device.base import DeviceBase
        from module.base.utils import load_image
        from module.exception import TaskFailed
        from module.resonance import assets
        from module.resonance.caravan import PROFIT_OCR, ResonanceCaravan, read_sell_profit
        from module.resonance.ocr import get_resonance_ocr
        from module.resonance.trade import CARGO_AREA
        from module.resonance.trade_state import load_trade_state, save_trade_state

        def _combine(*buttons):
            acc = np.zeros_like(load_image(buttons[0].file), dtype=np.int16)
            for b in buttons:
                acc += load_image(b.file).astype(np.int16)
            return np.clip(acc, 0, 255).astype(np.uint8)

        sell_blank = _combine(assets.TRADE_SELL_CHECK, assets.TRADE_SELL_ALL)
        sell_stocked = sell_blank.copy()
        sell_stocked[150:400, 484:496] = (230, 190, 40)
        sell_staged_base = _combine(assets.TRADE_SELL_CHECK, assets.TRADE_CANCEL_ALL, assets.TRADE_SELL_CONFIRM)
        sell_report = load_image(assets.TRADE_SELL_REPORT.file)
        other_page = np.zeros_like(sell_stocked)

        font_path = next(
            (p for p in ('C:/Windows/Fonts/arial.ttf', 'C:/Windows/Fonts/msyh.ttc', 'C:/Windows/Fonts/simhei.ttf')
             if os.path.exists(p)),
            None,
        )
        profit_font = ImageFont.truetype(font_path, 26) if font_path else ImageFont.load_default()
        cargo_font = ImageFont.truetype(font_path, 20) if font_path else ImageFont.load_default()

        def make_sell_frame(cargo_text, profit_text):
            pil = Image.fromarray(sell_staged_base.copy())
            draw = ImageDraw.Draw(pil)
            if cargo_text is not None:
                draw.rectangle(CARGO_AREA, fill=(24, 24, 28))
                draw.text((CARGO_AREA[0] + 6, CARGO_AREA[1] + 4), cargo_text, fill=(245, 245, 245), font=cargo_font)
            if profit_text is not None:
                draw.rectangle((1050, 534, 1255, 566), fill=(24, 24, 28))
                draw.text((1062, 535), profit_text, fill=(245, 245, 245), font=profit_font)
            return np.array(pil)

        class _ScriptedSellDevice(DeviceBase):
            def __init__(self, on_click=None, on_screenshot=None):
                super().__init__(SimpleNamespace(Error=SimpleNamespace(ScreenshotLength=5)))
                self.set_image(sell_stocked.copy())
                self.clicks = []
                self.stuck_record_clear = Mock()
                self.stuck_record_add = Mock()
                self._on_click = on_click
                self._on_screenshot = on_screenshot
                self.shots = 0

            def screenshot(self):
                self.shots += 1
                if self._on_screenshot is not None:
                    frame = self._on_screenshot(self, self.shots)
                    if frame is not None:
                        self.set_image(frame.copy())
                return self.image

            def click(self, button, *args, **kwargs):
                name = getattr(button, 'name', str(button))
                self.clicks.append((name, self.image.copy()))
                if self._on_click is not None:
                    self._on_click(self, button, name)

        def make_task(dev, state_path=None):
            task = ResonanceCaravan.__new__(ResonanceCaravan)
            task.config = SimpleNamespace(config_name='TEST', task_delay=Mock())
            task.device = dev
            task.interval_timer = {}
            task.enter_exchange = Mock()
            task.ensure_max_mode = Mock()
            task.wait_until_still = Mock(return_value=True)
            task._should_raise_sell = Mock(return_value=False)
            task.negotiate = Mock()
            task.observe_trade_fatigue = Mock(return_value=None)
            task.ui_goto_main = Mock()
            task.ui_current = None
            task.handle_reward_popup = Mock(return_value=False)
            if state_path is not None:
                task._trade_state_file = Mock(return_value=state_path)
            return task

        def count_clicks(dev, btn_name):
            return sum(1 for n, _ in dev.clicks if n == btn_name)

        opts = ('profit_per_fatigue', 0, 0, False, False, 'none', False, False, False, {}, 'auto', None, False,
                ('all', False, 30), {'products_by_city': {}})
        f8_150 = make_sell_frame('8-8/500', '+150,000')
        f8_120 = make_sell_frame('8-8/500', '+120,000')
        f4_75 = make_sell_frame('4-4/500', '+75,000')
        f8_500 = make_sell_frame('8-8/500', '+500,000')

        # P1-1a: Swallowed 1st confirm -> batch changes 8-8/+150k -> 4-4/+75k (real ONNX OCR)
        if get_resonance_ocr().available():
            def on_click_batch_shift(d, btn, name):
                if btn is assets.TRADE_SELL_ALL:
                    d.set_image(f8_150.copy())
                elif btn is assets.TRADE_SELL_CONFIRM:
                    d.set_image(f4_75.copy())

            with tempfile.TemporaryDirectory() as tmp:
                sp = os.path.join(tmp, 'trade_state.json')
                save_trade_state('A', 'B', expected_profit=800000, restock_used=2, path=sp)
                before = load_trade_state(sp)
                mem = dict(before)
                dev = _ScriptedSellDevice(on_click=on_click_batch_shift)
                task = make_task(dev, state_path=sp)
                with patch('module.resonance.caravan.record_trade_profit') as rec, \
                        patch('module.resonance.caravan.record_restock_usage') as rec_restock, \
                        patch('module.base.timer.time', side_effect=count(100, 1.0)):
                    with self.assertRaises(TaskFailed):
                        task._execute_one_leg('B', {}, {'roles': {}}, mem, opts)
                self.assertEqual(count_clicks(dev, 'TRADE_SELL_CONFIRM'), 1)
                rec.assert_not_called()
                rec_restock.assert_not_called()
                self.assertEqual(task._last_sell_aborted['status'], 'reconfirm_batch_changed')
                self.assertEqual(mem, before)
                self.assertEqual(load_trade_state(sp), before)

        # P1-1b: Same cargo 8-8/500, profit changes +150k -> +120k before retry confirm
        def on_click_profit_shift(d, btn, name):
            if btn is assets.TRADE_SELL_ALL:
                d.set_image(f8_150.copy())
            elif btn is assets.TRADE_SELL_CONFIRM:
                d.set_image(f8_120.copy())

        dev = _ScriptedSellDevice(on_click=on_click_profit_shift)
        task = make_task(dev)
        task.read_cargo = Mock(return_value=(8, -8, 500))
        with patch.object(PROFIT_OCR, 'ocr', side_effect=[
            ['+150,000'], ['+150,000'], ['+150,000'], ['+120,000'],
        ]), patch('module.resonance.caravan.record_trade_profit') as rec, \
                patch('module.base.timer.time', side_effect=count(200, 1.0)):
            with self.assertRaises(TaskFailed):
                task._sell_and_record_profit('B', {'bought_city': 'A', 'target_city': 'B', 'expected_profit': 800000})
        self.assertEqual(count_clicks(dev, 'TRADE_SELL_CONFIRM'), 1)
        self.assertEqual(task._last_sell_aborted['status'], 'reconfirm_profit_changed')
        rec.assert_not_called()

        # P1-1c: Direct (normal profit) path also guards batch change before retry confirm
        def on_click_direct_shift(d, btn, name):
            if btn is assets.TRADE_SELL_ALL:
                d.set_image(f8_500.copy())
            elif btn is assets.TRADE_SELL_CONFIRM:
                d.set_image(f4_75.copy())

        dev = _ScriptedSellDevice(on_click=on_click_direct_shift)
        task = make_task(dev)
        task.read_cargo = Mock(side_effect=[(8, -8, 500), (4, -4, 500)])
        with patch.object(PROFIT_OCR, 'ocr', return_value=['+500,000']), \
                patch('module.resonance.caravan.record_trade_profit') as rec, \
                patch('module.base.timer.time', side_effect=count(250, 1.0)):
            with self.assertRaises(TaskFailed):
                task._sell_and_record_profit('B', {'bought_city': 'A', 'target_city': 'B', 'expected_profit': 500000})
        self.assertEqual(count_clicks(dev, 'TRADE_SELL_CONFIRM'), 1)
        self.assertEqual(task._last_sell_aborted['status'], 'reconfirm_batch_changed')
        rec.assert_not_called()

        # P1-1d: Late report arrives when re-confirm fresh frame is taken -> settles once with 1 confirm
        def on_click_late_report(d, btn, name):
            if btn is assets.TRADE_SELL_ALL:
                d.set_image(f8_500.copy())
            elif btn is assets.TRADE_SELL_REPORT:
                d.set_image(sell_stocked.copy())

        def on_shot_late_report(d, n):
            if count_clicks(d, 'TRADE_SELL_CONFIRM') == 1 and count_clicks(d, 'TRADE_SELL_REPORT') == 0 and n >= 4:
                return sell_report
            return None

        dev = _ScriptedSellDevice(on_click=on_click_late_report, on_screenshot=on_shot_late_report)
        task = make_task(dev)
        task.read_cargo = Mock(return_value=(8, -8, 500))
        with patch.object(PROFIT_OCR, 'ocr', return_value=['+500,000']), \
                patch('module.resonance.caravan.record_trade_profit') as rec, \
                patch('module.base.timer.time', side_effect=count(300, 1.0)):
            self.assertTrue(task._sell_and_record_profit(
                'B', {'bought_city': 'A', 'target_city': 'B', 'expected_profit': 500000}
            ))
        self.assertEqual(count_clicks(dev, 'TRADE_SELL_CONFIRM'), 1)
        self.assertEqual(count_clicks(dev, 'TRADE_SELL_REPORT'), 1)
        rec.assert_called_once()

        # P1-1e: Same batch genuinely unsubmitted on retry -> bounded 2nd confirm succeeds and records once
        def on_click_same_batch_retry(d, btn, name):
            if btn is assets.TRADE_SELL_ALL:
                d.set_image(f8_500.copy())
            elif btn is assets.TRADE_SELL_CONFIRM:
                if count_clicks(d, 'TRADE_SELL_CONFIRM') >= 2:
                    d.set_image(sell_report.copy())
            elif btn is assets.TRADE_SELL_REPORT:
                d.set_image(sell_stocked.copy())

        dev = _ScriptedSellDevice(on_click=on_click_same_batch_retry)
        task = make_task(dev)
        task.read_cargo = Mock(return_value=(8, -8, 500))
        with patch.object(PROFIT_OCR, 'ocr', return_value=['+500,000']), \
                patch('module.resonance.caravan.record_trade_profit') as rec, \
                patch('module.base.timer.time', side_effect=count(350, 1.0)):
            self.assertTrue(task._sell_and_record_profit(
                'B', {'bought_city': 'A', 'target_city': 'B', 'expected_profit': 500000}
            ))
        self.assertEqual(count_clicks(dev, 'TRADE_SELL_CONFIRM'), 2)
        self.assertEqual(count_clicks(dev, 'TRADE_SELL_REPORT'), 1)
        rec.assert_called_once()
        self.assertEqual(rec.call_args[0][1], 500000)

        # P1-2: Cancel timeout, brief disappear/reappear flicker, page switch, and residual selection
        for case, on_cancel_shot, expected_status in (
            ('stuck_cancel', lambda d, n: f8_150, 'cancel_unverified'),
            ('flicker_cancel', lambda d, n: sell_stocked if count_clicks(d, 'TRADE_CANCEL_ALL') and d._cancel_step == 1 else f4_75, 'cancel_unverified'),
            ('page_switch_cancel', lambda d, n: other_page, 'cancel_unverified'),
        ):
            with self.subTest(cancel_case=case):
                cancel_shots = {'n': 0}

                def _click(d, btn, name):
                    if btn is assets.TRADE_SELL_ALL:
                        d.set_image(f8_150.copy())
                    elif btn is assets.TRADE_CANCEL_ALL:
                        cancel_shots['n'] = 0

                def _shot(d, n):
                    if count_clicks(d, 'TRADE_CANCEL_ALL') > 0:
                        cancel_shots['n'] += 1
                        d._cancel_step = cancel_shots['n']
                        if case == 'flicker_cancel':
                            return sell_stocked if cancel_shots['n'] <= 2 else f4_75
                        return on_cancel_shot(d, n)
                    return None

                dev = _ScriptedSellDevice(on_click=_click, on_screenshot=_shot)
                task = make_task(dev)
                task.read_cargo = Mock(side_effect=[(8, -8, 500), (4, -4, 500)])
                with patch.object(PROFIT_OCR, 'ocr', return_value=['+150,000']), \
                        patch('module.resonance.caravan.record_trade_profit') as rec, \
                        patch('module.base.timer.time', side_effect=count(400, 0.5)):
                    with self.assertRaises(TaskFailed):
                        task._sell_and_record_profit('B', {'bought_city': 'A', 'target_city': 'B', 'expected_profit': 800000})
                self.assertEqual(count_clicks(dev, 'TRADE_SELL_CONFIRM'), 0)
                self.assertEqual(task._last_sell_aborted['status'], expected_status)
                rec.assert_not_called()

        # Residual selection present immediately on attempt 1 re-entry
        enter_calls = {'n': 0}

        def _click_res(d, btn, name):
            if btn is assets.TRADE_SELL_ALL:
                d.set_image(f8_150.copy())
            elif btn is assets.TRADE_CANCEL_ALL:
                d.set_image(sell_stocked.copy())

        dev = _ScriptedSellDevice(on_click=_click_res)
        task = make_task(dev)
        def _enter(*a, **kw):
            enter_calls['n'] += 1
            if enter_calls['n'] == 2:
                dev.set_image(f4_75.copy())
        task.enter_exchange = Mock(side_effect=_enter)
        task.read_cargo = Mock(side_effect=[(8, -8, 500), (4, -4, 500)])
        with patch.object(PROFIT_OCR, 'ocr', return_value=['+150,000']), \
                patch('module.resonance.caravan.record_trade_profit') as rec, \
                patch('module.base.timer.time', side_effect=count(450, 0.5)):
            with self.assertRaises(TaskFailed):
                task._sell_and_record_profit('B', {'bought_city': 'A', 'target_city': 'B', 'expected_profit': 800000})
        self.assertEqual(count_clicks(dev, 'TRADE_SELL_CONFIRM'), 0)
        self.assertEqual(task._last_sell_aborted['status'], 'residual_selection')
        rec.assert_not_called()

        # P1-3a: First re-entry frame has unloaded yellow bar, 2nd frame loads -> recovers and settles once
        blank_seen = {'n': 0}

        def _click_reentry_load(d, btn, name):
            if btn is assets.TRADE_SELL_ALL:
                d.set_image(f8_150.copy() if count_clicks(d, 'TRADE_SELL_ALL') == 1 else f4_75.copy())
            elif btn is assets.TRADE_CANCEL_ALL:
                d.set_image(sell_stocked.copy())
            elif btn is assets.TRADE_SELL_CONFIRM:
                d.set_image(sell_report.copy())
            elif btn is assets.TRADE_SELL_REPORT:
                d.set_image(sell_stocked.copy())

        def _shot_reentry_load(d, n):
            if count_clicks(d, 'TRADE_CANCEL_ALL') == 1 and count_clicks(d, 'TRADE_SELL_ALL') == 1 and blank_seen['n'] == 1:
                blank_seen['n'] += 1
                return sell_stocked
            return None

        dev = _ScriptedSellDevice(on_click=_click_reentry_load, on_screenshot=_shot_reentry_load)
        task = make_task(dev)
        enter_n = {'n': 0}
        def _enter_blank_then_load(*a, **kw):
            enter_n['n'] += 1
            if enter_n['n'] == 2:
                blank_seen['n'] = 1
                dev.set_image(sell_blank.copy())
        task.enter_exchange = Mock(side_effect=_enter_blank_then_load)
        task.read_cargo = Mock(side_effect=[
            (8, -8, 500), (4, -4, 500),  # attempt 0 batch_changed
            (4, -4, 500), (4, -4, 500), (4, -4, 500),  # attempt 1 confirmed_low
        ])
        with patch.object(PROFIT_OCR, 'ocr', side_effect=[
            ['+150,000'], ['+75,000'], ['+75,000'], ['+75,000'],
        ]), patch('module.resonance.caravan.record_trade_profit') as rec, \
                patch('module.base.timer.time', side_effect=count(500, 0.5)):
            self.assertTrue(task._sell_and_record_profit(
                'B', {'bought_city': 'A', 'target_city': 'B', 'expected_profit': 800000}
            ))
        self.assertEqual(count_clicks(dev, 'TRADE_SELL_CONFIRM'), 1)
        self.assertEqual(rec.call_args[0][1], 75000)

        # P1-3b: Persistent unloaded/unknown sell list preserves leg across all 3 callers
        for caller in ('execute_one_leg', 'rest_area', 'formation'):
            with self.subTest(caller=caller), tempfile.TemporaryDirectory() as tmp:
                sp = os.path.join(tmp, 'trade_state.json')
                save_trade_state('A', 'B', expected_profit=800000, restock_used=3, path=sp)
                before = load_trade_state(sp)
                mem = dict(before)
                dev = _ScriptedSellDevice()
                dev.set_image(sell_blank.copy())
                task = make_task(dev, state_path=sp)
                task.read_cargo = Mock(return_value=None)
                with patch('module.resonance.caravan.record_trade_profit') as rec, \
                        patch('module.resonance.caravan.record_restock_usage') as rec_restock, \
                        patch('module.base.timer.time', side_effect=count(550, 0.5)):
                    if caller == 'execute_one_leg':
                        with self.assertRaises(TaskFailed):
                            task._execute_one_leg('B', {}, {'roles': {}}, mem, opts)
                    elif caller == 'rest_area':
                        task.travel_to = Mock()
                        task._read_current_fatigue = Mock(return_value=(350, 500))
                        task._passenger_enabled_today = Mock(return_value=False)
                        with patch('module.resonance.caravan.is_rest_area_done_today', return_value=False), \
                                patch('module.resonance.caravan.nearest_rest_area_city', return_value=('C', 10)):
                            with self.assertRaises(TaskFailed):
                                task._maybe_drink_rest_area('B', {'roles': {}}, mem, False, False, {})
                        task.travel_to.assert_not_called()
                    else:
                        task.get_current_city = Mock(return_value='B')
                        task.formation_overview = Mock(return_value=((100, 100), (0, 100), (8, 500)))
                        with self.assertRaises(TaskFailed):
                            task._sell_formation_cargo(mem)
                rec.assert_not_called()
                rec_restock.assert_not_called()
                self.assertEqual(task._last_sell_aborted['status'], 'sell_cargo_unknown')
                self.assertEqual(mem, before)
                self.assertEqual(load_trade_state(sp), before)

        # P1-3c: Truly empty cargo (0, 0, 500) returns False cleanly without TaskFailed
        dev = _ScriptedSellDevice()
        dev.set_image(sell_blank.copy())
        task = make_task(dev)
        task.read_cargo = Mock(return_value=(0, 0, 500))
        with patch('module.base.timer.time', side_effect=count(600, 0.5)):
            self.assertFalse(task._sell_and_record_profit(
                'B', {'bought_city': 'A', 'target_city': 'B', 'expected_profit': 800000}
            ))
        self.assertIsNone(task._last_sell_aborted)

        # P1-3d: Confirmed local-only unsellable goods (loaded cards all marked unsellable + valid unstaged cargo)
        # finishes cleanly without TaskFailed or infinite retry.
        from module.resonance.trade import GOODS_NAME_OCR

        dev = _ScriptedSellDevice()
        task = make_task(dev)
        task.read_cargo = Mock(return_value=(8, 0, 500))
        with patch.object(GOODS_NAME_OCR, 'ocr', return_value=['本地特产不可出售', '无法出售']), \
                patch('module.base.timer.time', side_effect=count(650, 1.0)):
            self.assertFalse(task._sell_and_record_profit(
                'B', {'bought_city': 'A', 'target_city': 'B', 'expected_profit': 800000}
            ))
        self.assertIsNone(task._last_sell_aborted)
        self.assertEqual(count_clicks(dev, 'TRADE_SELL_ALL'), 2)

        # P1-3e: First-entry 2x TRADE_SELL_ALL with no response and no unsellable evidence (cargo (8, 0, 8))
        # MUST abort with stage_sell_unverified, preserving checkpoint across execute_one_leg, rest_area, formation,
        # and restart recovery (and NOT recording restock usage or clearing state!).
        for caller in ('execute_one_leg', 'rest_area', 'formation', 'restart_recovery'):
            with self.subTest(unverified_stage_caller=caller), tempfile.TemporaryDirectory() as tmp:
                sp = os.path.join(tmp, 'trade_state.json')
                save_trade_state('A', 'B', expected_profit=800000, restock_used=2, path=sp)
                before = load_trade_state(sp)
                self.assertEqual(before['bought_city'], 'A')
                self.assertEqual(before['target_city'], 'B')
                self.assertEqual(before['expected_profit'], 800000)
                self.assertEqual(before['restock_used'], 2)
                mem = dict(before)
                dev = _ScriptedSellDevice()
                task = make_task(dev, state_path=sp)
                task.read_cargo = Mock(return_value=(8, 0, 8))
                with patch.object(GOODS_NAME_OCR, 'ocr', return_value=['明前龙井', '100%']), \
                        patch('module.resonance.caravan.record_trade_profit') as rec, \
                        patch('module.resonance.caravan.record_restock_usage') as rec_restock, \
                        patch('module.base.timer.time', side_effect=count(700, 1.0)):
                    if caller == 'execute_one_leg':
                        with self.assertRaises(TaskFailed):
                            task._execute_one_leg('B', {}, {'roles': {}}, mem, opts)
                    elif caller == 'rest_area':
                        task.travel_to = Mock()
                        task._read_current_fatigue = Mock(return_value=(350, 500))
                        task._passenger_enabled_today = Mock(return_value=False)
                        with patch('module.resonance.caravan.is_rest_area_done_today', return_value=False), \
                                patch('module.resonance.caravan.nearest_rest_area_city', return_value=('C', 10)):
                            with self.assertRaises(TaskFailed):
                                task._maybe_drink_rest_area('B', {'roles': {}}, mem, False, False, {})
                        task.travel_to.assert_not_called()
                    elif caller == 'formation':
                        task.get_current_city = Mock(return_value='B')
                        task.formation_overview = Mock(return_value=((100, 100), (0, 100), (8, 500)))
                        with self.assertRaises(TaskFailed):
                            task._sell_formation_cargo(mem)
                    else:
                        # Restart recovery: first run fails with stage_sell_unverified, preserving on-disk leg;
                        # fresh reloaded caravan resumes from the intact state and settles cleanly.
                        with self.assertRaises(TaskFailed):
                            task._execute_one_leg('B', {}, {'roles': {}}, mem, opts)
                        self.assertEqual(load_trade_state(sp), before)
                        reloaded = load_trade_state(sp)
                        self.assertEqual(reloaded, before)

                        def _click_recover(d, btn, name):
                            if btn is assets.TRADE_SELL_ALL:
                                d.set_image(f8_500.copy())
                            elif btn is assets.TRADE_SELL_CONFIRM:
                                d.set_image(sell_report.copy())
                            elif btn is assets.TRADE_SELL_REPORT:
                                d.set_image(sell_blank.copy())

                        dev2 = _ScriptedSellDevice(on_click=_click_recover)
                        task2 = make_task(dev2, state_path=sp)
                        task2.read_cargo = Mock(return_value=(8, -8, 8))
                        with patch.object(PROFIT_OCR, 'ocr', return_value=['+500,000']):
                            self.assertTrue(task2._sell_and_record_profit('B', reloaded))
                        self.assertEqual(count_clicks(dev2, 'TRADE_SELL_CONFIRM'), 1)
                        rec.assert_called_once()
                        self.assertEqual(rec.call_args[0][1], 500000)
                        self.assertEqual(rec.call_args[1]['restock_used'], 2)
                        rec_restock.assert_not_called()
                        continue

                self.assertEqual(count_clicks(dev, 'TRADE_SELL_ALL'), 2)
                self.assertEqual(count_clicks(dev, 'TRADE_SELL_CONFIRM'), 0)
                rec.assert_not_called()
                rec_restock.assert_not_called()
                task.ui_goto_main.assert_called_once()
                task.config.task_delay.assert_called_once_with(minute=10)
                self.assertEqual(task._last_sell_aborted['status'], 'stage_sell_unverified')
                self.assertEqual(mem, before)
                self.assertEqual(load_trade_state(sp), before)

        # P1-3f: After cancel/re-entry, 2x TRADE_SELL_ALL no response still aborts with restage_failed
        # and preserves the pending trade leg.
        with tempfile.TemporaryDirectory() as tmp:
            sp = os.path.join(tmp, 'trade_state.json')
            save_trade_state('A', 'B', expected_profit=800000, restock_used=2, path=sp)
            before = load_trade_state(sp)
            mem = dict(before)

            def _click_restage_fail(d, btn, name):
                if btn is assets.TRADE_SELL_ALL and count_clicks(d, 'TRADE_SELL_ALL') == 1:
                    d.set_image(f8_150.copy())
                elif btn is assets.TRADE_CANCEL_ALL:
                    d.set_image(sell_stocked.copy())

            dev = _ScriptedSellDevice(on_click=_click_restage_fail)
            task = make_task(dev, state_path=sp)
            task.read_cargo = Mock(side_effect=[(8, -8, 500), (4, -4, 500), (8, 0, 500)])
            with patch.object(PROFIT_OCR, 'ocr', return_value=['+150,000']), \
                    patch('module.resonance.caravan.record_trade_profit') as rec, \
                    patch('module.resonance.caravan.record_restock_usage') as rec_restock, \
                    patch('module.base.timer.time', side_effect=count(800, 1.0)):
                with self.assertRaises(TaskFailed):
                    task._execute_one_leg('B', {}, {'roles': {}}, mem, opts)
            self.assertEqual(count_clicks(dev, 'TRADE_SELL_CONFIRM'), 0)
            self.assertEqual(task._last_sell_aborted['status'], 'restage_failed')
            rec.assert_not_called()
            rec_restock.assert_not_called()
            self.assertEqual(mem, before)
            self.assertEqual(load_trade_state(sp), before)


def test_caravan_sell_delayed_first_confirm_guard_and_disk_recovery(tmp_path):
    """Caravan sell path guards delayed first confirm with 0 clicks on change/unknown and preserves temp disk state."""
    from itertools import count
    from types import MappingProxyType, SimpleNamespace
    import numpy as np
    from PIL import Image, ImageDraw, ImageFont
    from alasio.device.base import DeviceBase
    from module.base.utils import load_image
    from module.config import server
    from module.exception import TaskFailed
    from module.resonance import assets
    from module.resonance.caravan import PROFIT_OCR, ResonanceCaravan
    from module.resonance.ocr import get_resonance_ocr
    from module.resonance.trade import CARGO_AREA
    from module.resonance.trade_state import load_trade_state, save_trade_state

    prev_server = server.server
    server.set_server('resonance')
    try:
        def _combine(*buttons):
            acc = np.zeros_like(load_image(buttons[0].file), dtype=np.int16)
            for b in buttons:
                acc += load_image(b.file).astype(np.int16)
            return np.clip(acc, 0, 255).astype(np.uint8)

        sell_blank = _combine(assets.TRADE_SELL_CHECK, assets.TRADE_SELL_ALL)
        sell_stocked = sell_blank.copy()
        sell_stocked[150:400, 484:496] = (230, 190, 40)
        sell_no_confirm = _combine(assets.TRADE_SELL_CHECK, assets.TRADE_CANCEL_ALL)
        sell_with_confirm = _combine(assets.TRADE_SELL_CHECK, assets.TRADE_CANCEL_ALL, assets.TRADE_SELL_CONFIRM)
        sell_report = load_image(assets.TRADE_SELL_REPORT.file)

        font_path = next(
            (p for p in ('C:/Windows/Fonts/arial.ttf', 'C:/Windows/Fonts/msyh.ttc', 'C:/Windows/Fonts/simhei.ttf')
             if os.path.exists(p)),
            None,
        )
        profit_font = ImageFont.truetype(font_path, 26) if font_path else ImageFont.load_default()
        cargo_font = ImageFont.truetype(font_path, 20) if font_path else ImageFont.load_default()

        def make_frame(base, cargo_text, profit_text, profit_color=(245, 245, 245)):
            pil = Image.fromarray(base.copy())
            draw = ImageDraw.Draw(pil)
            if cargo_text is not None:
                draw.rectangle(CARGO_AREA, fill=(24, 24, 28))
                draw.text((CARGO_AREA[0] + 6, CARGO_AREA[1] + 4), cargo_text, fill=(245, 245, 245), font=cargo_font)
            if profit_text is not None:
                draw.rectangle((1050, 534, 1255, 566), fill=(24, 24, 28))
                draw.text((1062, 535), profit_text, fill=profit_color, font=profit_font)
            return np.array(pil)

        f0_no_confirm = make_frame(sell_no_confirm, '8-8/8', '+500,000')
        f1_loss = make_frame(sell_with_confirm, '8-8/8', '75,000', profit_color=(240, 60, 60))
        f1_price_change = make_frame(sell_with_confirm, '8-8/8', '+320,000')
        f1_batch_change = make_frame(sell_with_confirm, '8-4/8', '75,000', profit_color=(240, 60, 60))
        f1_ocr_unknown = make_frame(sell_with_confirm, '8-8/8', None)
        f1_unchanged = make_frame(sell_with_confirm, '8-8/8', '+500,000')

        class _DelayedCaravanDevice(DeviceBase):
            def __init__(self, delayed_frame):
                super().__init__(SimpleNamespace(Error=SimpleNamespace(ScreenshotLength=5)))
                self.set_image(sell_stocked.copy())
                self.clicks = []
                self._staged = False
                self._shots_after_stage = 0
                self._delayed_frame = delayed_frame
                self.stuck_record_clear = Mock()
                self.stuck_record_add = Mock()

            def screenshot(self):
                if self._staged:
                    self._shots_after_stage += 1
                    if self._shots_after_stage == 2 and self._delayed_frame is not None:
                        self.set_image(self._delayed_frame.copy())
                return self.image

            def click(self, button, *args, **kwargs):
                name = getattr(button, 'name', str(button))
                self.clicks.append((name, self.image.copy()))
                if button is assets.TRADE_SELL_ALL:
                    self._staged = True
                    self._shots_after_stage = 0
                    self.set_image(f0_no_confirm.copy())
                elif button is assets.TRADE_SELL_CONFIRM:
                    self._staged = False
                    self.set_image(sell_report.copy())
                elif button is assets.TRADE_SELL_REPORT:
                    self._staged = False
                    self.set_image(sell_blank.copy())

        def make_task(dev, state_path):
            task = ResonanceCaravan.__new__(ResonanceCaravan)
            task.config = SimpleNamespace(config_name='TEST_DELAY', task_delay=Mock())
            task.device = dev
            task.interval_timer = {}
            task.enter_exchange = Mock()
            task.ensure_max_mode = Mock()
            task.wait_until_still = Mock(return_value=True)
            task._should_raise_sell = Mock(return_value=False)
            task.negotiate = Mock()
            task.observe_trade_fatigue = Mock(return_value=None)
            task.ui_goto_main = Mock()
            task.ui_current = None
            task.handle_reward_popup = Mock(return_value=False)
            task._trade_state_file = Mock(return_value=str(state_path))
            return task

        def count_clicks(dev, btn_name):
            return sum(1 for n, _ in dev.clicks if n == btn_name)

        opts = ('profit_per_fatigue', 0, 0, False, False, 'none', False, False, False, {}, 'auto', None, False,
                ('all', False, 30), {'products_by_city': {}})

        # 1-4) Failure matrix: 0 confirm clicks, no ledger, no restock burn, temp disk state preserved, next run recovers
        for idx, (label, delayed_frame, cargo_seq, ocr_seq, exp_status) in enumerate((
            ('delayed_loss', f1_loss, [(8, -8, 8), (8, -8, 8)], [['+500,000'], ['-75,000']], 'reconfirm_profit_changed'),
            ('same_qty_price_changed', f1_price_change, [(8, -8, 8), (8, -8, 8)], [['+500,000'], ['+320,000']], 'reconfirm_profit_changed'),
            ('batch_changed', f1_batch_change, [(8, -8, 8), (8, -4, 8)], [['+500,000'], ['-75,000']], 'reconfirm_batch_changed'),
            ('ocr_profit_unknown', f1_ocr_unknown, [(8, -8, 8), (8, -8, 8)], [['+500,000'], ['']], 'reconfirm_profit_unverified'),
            ('ocr_cargo_unknown', f1_ocr_unknown, [(8, -8, 8), None], [['+500,000'], ['+500,000']], 'reconfirm_cargo_unverified'),
        )):
            sp = tmp_path / f'trade_state_{idx}.json'
            save_trade_state('A', 'B', expected_profit=500000, restock_used=2, path=str(sp))
            before = load_trade_state(str(sp))
            assert before['restock_used'] == 2
            mem = dict(before)

            dev = _DelayedCaravanDevice(delayed_frame)
            task = make_task(dev, sp)
            task.read_cargo = Mock(side_effect=cargo_seq)
            with patch.object(PROFIT_OCR, 'ocr', side_effect=ocr_seq), \
                    patch('module.resonance.caravan.record_trade_profit') as rec, \
                    patch('module.resonance.caravan.record_restock_usage') as rec_restock, \
                    patch('module.base.timer.time', side_effect=count(100 + idx * 50, 1.0)):
                try:
                    task._execute_one_leg('B', {}, {'roles': {}}, mem, opts)
                    raise AssertionError(f'Expected TaskFailed for {label}')
                except TaskFailed:
                    pass

            assert count_clicks(dev, 'TRADE_SELL_CONFIRM') == 0, label
            assert task._last_sell_aborted['status'] == exp_status, label
            assert isinstance(task._last_sell_approval_snapshot, MappingProxyType)
            assert task._last_sell_approval_snapshot['profit'] == 500000
            rec.assert_not_called()
            rec_restock.assert_not_called()
            task.ui_goto_main.assert_called_once()
            task.config.task_delay.assert_called_once_with(minute=10)
            assert mem == before, label
            reloaded = load_trade_state(str(sp))
            assert reloaded == before, label
            assert reloaded['restock_used'] == 2

            # 5) Recovery run from intact temp disk state with unchanged delayed frame settles once
            dev_rec = _DelayedCaravanDevice(f1_unchanged)
            task_rec = make_task(dev_rec, sp)
            task_rec.read_cargo = Mock(return_value=(8, -8, 8))
            task_rec._read_current_fatigue = Mock(return_value=None)
            task_rec._delay_unreadable_fatigue = Mock()
            rec_mem = dict(reloaded)
            with patch.object(PROFIT_OCR, 'ocr', side_effect=[['+500,000'], ['+500,000']]), \
                    patch('module.resonance.caravan.record_trade_profit') as rec2, \
                    patch('module.resonance.caravan.record_restock_usage') as rec_restock2, \
                    patch('module.resonance.caravan.maybe_buy_aquarium'), \
                    patch('module.webui.emulator_queue.should_yield_emulator', return_value=False), \
                    patch('module.base.timer.time', side_effect=count(500 + idx * 50, 1.0)):
                task_rec._execute_one_leg('B', {}, {'roles': {}}, rec_mem, opts)

            assert count_clicks(dev_rec, 'TRADE_SELL_CONFIRM') == 1, label
            assert count_clicks(dev_rec, 'TRADE_SELL_REPORT') == 1, label
            rec2.assert_called_once()
            assert rec2.call_args[0][1] == 500000
            assert rec2.call_args[1]['restock_used'] == 2
            rec_restock2.assert_not_called()
            assert rec_mem == {}
            assert load_trade_state(str(sp)) == {}

        # 6) Report arriving first before confirm button appears: 0 confirm clicks, records once, clears temp disk state
        sp_rep = tmp_path / 'trade_state_report_first.json'
        save_trade_state('A', 'B', expected_profit=500000, restock_used=2, path=str(sp_rep))
        rep_mem = load_trade_state(str(sp_rep))
        dev_rep = _DelayedCaravanDevice(sell_report)
        task_rep = make_task(dev_rep, sp_rep)
        task_rep.read_cargo = Mock(return_value=(8, -8, 8))
        task_rep._read_current_fatigue = Mock(return_value=None)
        task_rep._delay_unreadable_fatigue = Mock()
        with patch.object(PROFIT_OCR, 'ocr', return_value=['+500,000']), \
                patch('module.resonance.caravan.record_trade_profit') as rec_rep, \
                patch('module.resonance.caravan.record_restock_usage') as rec_restock_rep, \
                patch('module.resonance.caravan.maybe_buy_aquarium'), \
                patch('module.webui.emulator_queue.should_yield_emulator', return_value=False), \
                patch('module.base.timer.time', side_effect=count(900, 1.0)):
            task_rep._execute_one_leg('B', {}, {'roles': {}}, rep_mem, opts)

        assert count_clicks(dev_rep, 'TRADE_SELL_CONFIRM') == 0
        assert count_clicks(dev_rep, 'TRADE_SELL_REPORT') == 1
        rec_rep.assert_called_once()
        assert rec_rep.call_args[0][1] == 500000
        assert rec_rep.call_args[1]['restock_used'] == 2
        rec_restock_rep.assert_not_called()
        assert rep_mem == {}
        assert load_trade_state(str(sp_rep)) == {}

        # Real ONNX OCR end-to-end check on caravan delayed loss / batch shift / OCR unknown
        if get_resonance_ocr().available():
            for o_idx, (o_label, delayed_frame, exp_status) in enumerate((
                ('onnx_delayed_loss', f1_loss, 'reconfirm_profit_changed'),
                ('onnx_delayed_price_change', f1_price_change, 'reconfirm_profit_changed'),
                ('onnx_delayed_batch_change', f1_batch_change, 'reconfirm_batch_changed'),
                ('onnx_delayed_ocr_unknown', f1_ocr_unknown, 'reconfirm_profit_unverified'),
            )):
                sp_o = tmp_path / f'trade_state_onnx_{o_idx}.json'
                save_trade_state('A', 'B', expected_profit=500000, restock_used=3, path=str(sp_o))
                before_o = load_trade_state(str(sp_o))
                mem_o = dict(before_o)
                dev_o = _DelayedCaravanDevice(delayed_frame)
                task_o = make_task(dev_o, sp_o)
                with patch('module.resonance.caravan.record_trade_profit') as rec_o, \
                        patch('module.resonance.caravan.record_restock_usage') as rec_restock_o, \
                        patch('module.base.timer.time', side_effect=count(1100 + o_idx * 50, 1.0)):
                    try:
                        task_o._execute_one_leg('B', {}, {'roles': {}}, mem_o, opts)
                        raise AssertionError(f'Expected TaskFailed for {o_label}')
                    except TaskFailed:
                        pass
                assert count_clicks(dev_o, 'TRADE_SELL_CONFIRM') == 0, o_label
                assert task_o._last_sell_aborted['status'] == exp_status, o_label
                rec_o.assert_not_called()
                rec_restock_o.assert_not_called()
                assert load_trade_state(str(sp_o)) == before_o

        # P1-1: Direct-status profit check with invalid cargo (None / unstaged 8/8) aborts safely
        for c_idx, bad_cargo in enumerate((None, (8, 0, 8))):
            sp_c = tmp_path / f'trade_state_direct_bad_cargo_{c_idx}.json'
            save_trade_state('A', 'B', expected_profit=500000, restock_used=2, path=str(sp_c))
            before_c = load_trade_state(str(sp_c))
            mem_c = dict(before_c)

            def _click_bad(d, btn, name):
                if btn is assets.TRADE_SELL_ALL:
                    d.set_image(sell_with_confirm.copy())
                elif btn is assets.TRADE_CANCEL_ALL:
                    d.set_image(sell_stocked.copy())

            dev_c = _DelayedCaravanDevice(None)
            dev_c.click = Mock(side_effect=lambda btn, *a, **kw: (
                dev_c.clicks.append((getattr(btn, 'name', str(btn)), dev_c.image.copy())),
                _click_bad(dev_c, btn, getattr(btn, 'name', str(btn))),
            ))
            task_c = make_task(dev_c, sp_c)
            task_c.read_cargo = Mock(return_value=bad_cargo)
            with patch.object(PROFIT_OCR, 'ocr', return_value=['+500,000']), \
                    patch('module.resonance.caravan.record_trade_profit') as rec_c, \
                    patch('module.resonance.caravan.record_restock_usage') as rec_rc, \
                    patch('module.base.timer.time', side_effect=count(1400 + c_idx * 50, 1.0)):
                try:
                    task_c._execute_one_leg('B', {}, {'roles': {}}, mem_c, opts)
                    raise AssertionError(f'Expected TaskFailed for bad_cargo={bad_cargo}')
                except TaskFailed:
                    pass
            assert count_clicks(dev_c, 'TRADE_SELL_CONFIRM') == 0
            assert task_c._last_sell_aborted['status'] == 'cargo_unverified'
            rec_c.assert_not_called()
            rec_rc.assert_not_called()
            assert load_trade_state(str(sp_c)) == before_c

        # P1-1: First-entry residual selection stuck on TRADE_CANCEL_ALL aborts with TaskFailed & keeps leg
        sp_res = tmp_path / 'trade_state_residual_stuck.json'
        save_trade_state('A', 'B', expected_profit=500000, restock_used=2, path=str(sp_res))
        before_res = load_trade_state(str(sp_res))
        mem_res = dict(before_res)
        dev_res = _DelayedCaravanDevice(None)
        dev_res.set_image(f1_batch_change.copy())
        task_res = make_task(dev_res, sp_res)
        with patch.object(PROFIT_OCR, 'ocr', return_value=['+500,000']), \
                patch('module.resonance.caravan.record_trade_profit') as rec_res, \
                patch('module.resonance.caravan.record_restock_usage') as rec_rres, \
                patch('module.base.timer.time', side_effect=count(1600, 1.0)):
            try:
                task_res._execute_one_leg('B', {}, {'roles': {}}, mem_res, opts)
                raise AssertionError('Expected TaskFailed for stuck residual selection')
            except TaskFailed:
                pass
        assert count_clicks(dev_res, 'TRADE_SELL_CONFIRM') == 0
        assert task_res._last_sell_aborted['status'] == 'residual_selection'
        task_res.config.task_delay.assert_called_once_with(minute=10)
        rec_res.assert_not_called()
        rec_rres.assert_not_called()
        assert load_trade_state(str(sp_res)) == before_res
    finally:
        server.set_server(prev_server)


def test_caravan_gold_guard_hooks_and_recovery_dirty_flags(tmp_path):
    from module.resonance import state_store
    from module.resonance.caravan import PRISON_CITY, ResonanceCaravan
    from module.resonance.columba import load_columba_data
    from module.resonance.gold_guard import get_fresh_gold_balance, load_gold_state, record_gold_balance

    prev_server = server.server
    server.set_server('resonance')
    try:
        with patch.object(state_store, 'STATE_DIR', tmp_path):
            guard_opts = {
                'Enable': True,
                'MinGold': 10000000,
                'GuardAutoInvest': True,
                'GuardPassengerReprint': True,
                'GuardPrisonTransfer': True,
            }
            prison_opts = {'TransportPrisoners': True, 'Admit': True, 'PrisonerFilter': 'none'}

            def cross_get(t, g, a, d=None):
                if (t, g) == ('ResonanceGoldGuard', 'ResonanceGoldGuard'):
                    return guard_opts.get(a, d)
                if (t, g) == ('ResonancePrison', 'ResonancePrison'):
                    return prison_opts.get(a, d)
                return d

            # 1. AutoInvest blocked in _execute_one_leg when cached balance < MinGold
            record_gold_balance('caravan_guard_ut', 9000000, source='ut')
            c = ResonanceCaravan.__new__(ResonanceCaravan)
            c.config = SimpleNamespace(
                config_name='caravan_guard_ut',
                cross_get=cross_get,
                ResonanceTrade=SimpleNamespace(
                    RecycleAtWilderness=False, InvestIslandAtCape=False, AutoInvest=True, RestockReserveBooks=0,
                ),
            )
            c._cape_island_invested = False
            c._wilderness_dock_cleaned = False
            c.invest_current_city = Mock(return_value=1)
            c.sell_all = Mock(return_value=False)
            c._read_current_fatigue = Mock(return_value=(0, 912))
            c._check_market_gate = Mock(return_value=False)
            opts = ('profit', 20, 20, False, False, 'none', False, False, True, {}, 'auto', None, False, ('all', False, 30), load_columba_data())
            with patch('module.resonance.caravan.clear_trade_state'):
                c._execute_one_leg('修格里城', {}, {'roles': {}}, {}, opts)
            c.invest_current_city.assert_not_called()

            # 2. PassengerReprint blocked -> skips passenger_print and falls back to existing leaflet stock
            record_gold_balance('caravan_guard_ut', 10002000, source='ut')
            p = ResonanceCaravan.__new__(ResonanceCaravan)
            p.config = SimpleNamespace(
                config_name='caravan_guard_ut',
                cross_get=cross_get,
                ResonanceTrade=SimpleNamespace(PassengerReprint=True),
            )
            p.passenger_mode = Mock(return_value=True)
            p.passenger_leaflet_numbers = Mock(return_value=((5, 100), (100, 192), 250))
            p.passenger_print = Mock(return_value=True)
            p.passenger_select_destination = Mock(return_value=False)
            journal = {}
            assert p.passenger_leaflets('岚心城', journal) is True
            p.passenger_print.assert_not_called()
            p.passenger_select_destination.assert_called_once_with('leaflet', '岚心城')

            # PassengerReprint allowed -> prints and decrements cached balance by 300 * amount
            record_gold_balance('caravan_guard_ut', 12000000, source='ut')
            p.passenger_print.reset_mock()
            assert p.passenger_leaflets('岚心城', journal) is False
            p.passenger_print.assert_called_once()
            reprint_amount = p.passenger_print.call_args[0][0]
            assert get_fresh_gold_balance('caravan_guard_ut') == 12000000 - 300 * reprint_amount

            # 3. _service_prison_stop skips outer city when blocked & PrisonerFilter == 'none',
            #    but still enters when PrisonerFilter == 'blue' (free release) or at PRISON_CITY (free admit)
            record_gold_balance('caravan_guard_ut', 9000000, source='ut')
            cs = ResonanceCaravan.__new__(ResonanceCaravan)
            cs.config = SimpleNamespace(config_name='caravan_guard_ut', cross_get=cross_get)
            cs.device = SimpleNamespace(image=None)
            cs.get_current_city = Mock(return_value='海角城')
            fake_prison = Mock()
            fake_prison.prisoner_transfer_on_cooldown.return_value = False
            fake_prison.goto_prison.return_value = False
            with patch('module.resonance.caravan.ResonancePrison', return_value=fake_prison):
                cs._service_prison_stop('海角城')
                fake_prison.goto_prison.assert_not_called()
                prison_opts['PrisonerFilter'] = 'blue'
                cs._service_prison_stop('海角城')
                fake_prison.goto_prison.assert_called_once()
                fake_prison.goto_prison.reset_mock()
                cs.get_current_city.return_value = PRISON_CITY
                cs._service_prison_stop(PRISON_CITY)
                fake_prison.goto_prison.assert_called_once()

            # 4. Gold-earning hooks mark cache dirty (non-Wulin trade sell & passenger arrival), Wulin does not
            record_gold_balance('caravan_guard_ut', 9000000, source='ut')
            seller = ResonanceCaravan.__new__(ResonanceCaravan)
            seller.config = SimpleNamespace(config_name='caravan_guard_ut', cross_get=cross_get)
            seller.sell_all = Mock(return_value=True)
            seller._last_sell_profit_check = {'raw_profit': 1000, 'profit': 20000}
            with patch('module.resonance.caravan.record_trade_profit'):
                assert seller._sell_and_record_profit('武林源', {}) is True
                assert load_gold_state('caravan_guard_ut').get('dirty') is False
                assert seller._sell_and_record_profit('海角城', {}) is True
                assert load_gold_state('caravan_guard_ut').get('dirty') is True

            record_gold_balance('caravan_guard_ut', 9000000, source='ut')
            seller._passenger = {'target': '岚心城', 'leg': 0}
            seller.formation_overview = Mock(return_value=(None, (0, 192), (0, 500)))
            seller._advance_passenger_leg = Mock()
            seller._finish_passenger_leg('岚心城', {})
            assert load_gold_state('caravan_guard_ut').get('dirty') is True
    finally:
        server.set_server(prev_server)
