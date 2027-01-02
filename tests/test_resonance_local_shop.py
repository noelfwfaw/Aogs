import os
import unittest
from copy import deepcopy
from datetime import datetime, timedelta
from itertools import permutations
from unittest.mock import Mock, call, patch

import numpy as np
from PIL import Image

from module.config import server

# Replay the user's sold-out shop screenshot without storing its local path in the test.
SOLD_OUT_SCREENSHOT = os.environ.get('RESONANCE_LOCAL_SHOP_SCREENSHOT')


class TestResonanceLocalShop(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)
        server.set_server('resonance')
        global local_shop
        from module.resonance import local_shop

    def test_week_resets_at_five_on_monday(self):
        reset = datetime(2026, 11, 30, 5, tzinfo=local_shop.CHINA_TIME)
        self.assertEqual(local_shop.week_reset(reset), reset)
        self.assertEqual(local_shop.week_reset(reset - timedelta(seconds=1)), reset - timedelta(days=7))

    def test_route_minimizes_fatigue_from_current_city(self):
        fatigue = local_shop.load_columba_data()['fatigue_map']
        cities = set(local_shop.CITIES)
        for current in ('海角城', '贡露城', '曼德矿场', '铁盟哨站'):
            with self.subTest(current=current):
                route = local_shop.plan_route(current, cities, fatigue)
                self.assertEqual(set(route), cities)
                if current in cities:
                    self.assertEqual(route[0], current)

                def cost(legs):
                    return sum(fatigue[frozenset((a, b))] for a, b in zip((current,) + legs, legs) if a != b)

                self.assertEqual(cost(route), min(cost(path) for path in permutations(cities)))

    def make_task(self):
        task = local_shop.ResonanceLocalShop.__new__(local_shop.ResonanceLocalShop)
        task.config = Mock(config_name='local-shop-test', ResonanceLocalShop=Mock(Rescan=False))
        task.device = Mock()
        task.device.image = None
        task.get_current_city = Mock(return_value='贡露城')
        task.ui_goto_main = Mock()
        task.open_local_shop = Mock()
        return task

    def test_resume_only_missing_city_and_record_only_confirmed_purchase(self):
        task = self.make_task()
        task.buy_local_stock = Mock(side_effect=[False, True])
        record = {'week': local_shop.week_reset().date().isoformat(),
                  'cities': [city for city in local_shop.CITIES if city != '贡露城']}
        with patch.object(local_shop, '_read_json_dict', return_value=record), \
                patch.object(local_shop, '_write_json_dict') as save:
            task.run()
            save.assert_not_called()
            task.run()
            save.assert_called_once()
        self.assertEqual(set(save.call_args[0][0]['cities']), set(local_shop.CITIES))
        self.assertEqual(task.open_local_shop.call_count, 2)

    def test_completed_week_skips_navigation_and_rescan_clears_record(self):
        task = self.make_task()
        task.buy_local_stock = Mock(return_value=False)
        record = {'week': local_shop.week_reset().date().isoformat(), 'cities': list(local_shop.CITIES)}
        with patch.object(local_shop, '_read_json_dict', return_value=record), \
                patch.object(local_shop, '_write_json_dict') as save:
            task.run()
            task.get_current_city.assert_not_called()
            task.config.ResonanceLocalShop.Rescan = True
            task.run()
            save.assert_called_once()
        self.assertEqual(save.call_args[0][0]['cities'], [])
        self.assertFalse(task.config.ResonanceLocalShop.Rescan)
        task.open_local_shop.assert_called_once()

    def test_fatigue_over_cap_delays_the_next_unfinished_city(self):
        task = self.make_task()
        task._open_profile_drawer = Mock()
        task._close_profile_drawer = Mock()
        task._read_drawer_bars = Mock(return_value=((993, 912), 400))
        task.travel_to = Mock()
        record = {'week': local_shop.week_reset().date().isoformat(),
                  'cities': [city for city in local_shop.CITIES if city != '海角城']}
        with patch.object(local_shop, '_read_json_dict', return_value=record):
            task.run()
        task.open_local_shop.assert_not_called()
        task.travel_to.assert_not_called()
        fatigue = local_shop.load_columba_data()['fatigue_map']
        travel = fatigue[frozenset(('贡露城', '海角城'))]
        self.assertEqual(task.config.task_delay.call_args[1]['minute'], (81 + travel) * 6 + 2)

    def test_batch_purchase_requires_local_tab_and_does_not_resubmit(self):
        all_items = call(local_shop.assets.LOCAL_SHOP_ALL)
        buy = call(local_shop.assets.LOCAL_SHOP_BUY)
        for ready, totals, balances, receipts, completed, expected in (
            (False, [], [], [], False, []),
            (True, [0, 100], ['50'], [], False, [all_items]),
            (True, [0, 100, 0], ['200', '200', '200'], [[False]], False, [all_items, buy]),
            (True, [0, 100], ['200'], [[True, False]], True, [all_items, buy]),
            (True, [0, 127820], ['709098517', '708970697'], [[False]], True, [all_items, buy]),
            (True, [0, 100], ['200', '150'], [[False]], False, [all_items, buy]),
            (True, [0, 100, 100], ['200', '200', '200', '100'], [[False], [False]],
             True, [all_items, buy, buy]),
            (True, [0, 100, 100], ['200', '200', '200', '200'], [[False], [False]],
             False, [all_items, buy, buy]),
        ):
            with self.subTest(ready=ready, balances=balances, receipts=receipts):
                task = self.make_task()
                task.local_batch_ready = Mock(return_value=ready)
                task.local_shop_empty = Mock(return_value=False)
                task.appear = Mock(return_value=True)
                task.appear_then_click = Mock(return_value=False)
                task.read_gold_total = Mock(side_effect=totals)
                task.loop = Mock(side_effect=[iter(range(2)), *(iter(phase) for phase in receipts)])
                task.handle_reward_popup = Mock(side_effect=[seen for phase in receipts for seen in phase])
                with patch.object(local_shop.BALANCE, 'ocr', side_effect=balances), \
                        patch.object(local_shop, 'Timer') as timer:
                    timer.return_value.start.return_value.reached.return_value = True
                    self.assertEqual(task.buy_local_stock(local_shop.week_reset()), completed)
                self.assertEqual(task.device.click.call_args_list, expected)

    def test_receipt_without_returning_to_shop_does_not_allow_retry(self):
        task = self.make_task()
        task.loop = Mock(return_value=iter((None, None)))
        task.handle_reward_popup = Mock(side_effect=[True, False])
        task.appear = Mock(return_value=False)
        self.assertIsNone(task.wait_for_local_purchase(200, 100))

    def test_select_all_waits_for_batch_and_accepts_the_unselected_footer(self):
        task = self.make_task()
        task.local_batch_ready = Mock(side_effect=[False, False, True, True, True])
        task.local_shop_empty = Mock(return_value=False)
        task.appear = Mock(side_effect=lambda button, **kw: button != local_shop.assets.LOCAL_SHOP_ALL)
        task.appear_then_click = Mock(side_effect=[True, False])
        task.read_gold_total = Mock(side_effect=[None, 0, 100])
        task.loop = Mock(return_value=iter(range(5)))
        with patch.object(local_shop, 'Timer') as timer:
            timer.return_value.start.return_value.reached.return_value = True
            self.assertEqual(task.select_all(), 100)
        task.device.click.assert_called_once_with(local_shop.assets.LOCAL_SHOP_ALL)

    def test_empty_local_stock_needs_no_confirmation(self):
        task = self.make_task()
        task.loop = Mock(return_value=iter(range(1)))
        task.local_shop_empty = Mock(return_value=True)
        with patch.object(local_shop, 'Timer') as timer:
            timer.return_value.start.return_value.reached.return_value = True
            self.assertTrue(task.buy_local_stock(local_shop.week_reset()))
        task.device.click.assert_not_called()

    def shop_image(self, sold_out):
        image = np.zeros((720, 1280, 3), dtype=np.uint8)
        for left, top, right, bottom in local_shop.SOLD_OUT_SLOTS[:sold_out]:
            image[top:bottom, left:right] = local_shop.SOLD_OUT_PLATE
        return image

    def shop_task(self, sold_out=8, local_tab=True, loaded=True):
        task = self.make_task()
        task.device.image = self.shop_image(sold_out)
        task.appear = Mock(side_effect=lambda button, **kwargs: loaded and (
            button is local_shop.assets.LOCAL_SHOP_CHECK
            or (local_tab and button is local_shop.assets.LOCAL_SHOP_SELECTED)
        ))
        return task

    def test_empty_local_stock_needs_every_sold_out_plate(self):
        for sold_out, expected in ((8, True), (7, False), (0, False)):
            with self.subTest(sold_out=sold_out):
                self.assertEqual(self.shop_task(sold_out).local_shop_empty(), expected)

    def test_empty_local_stock_requires_the_loaded_local_tab(self):
        for loaded, local_tab in ((True, False), (False, True), (False, False)):
            with self.subTest(loaded=loaded, local_tab=local_tab):
                self.assertFalse(self.shop_task(local_tab=local_tab, loaded=loaded).local_shop_empty())

    def test_mixed_stock_is_not_empty_and_keeps_the_purchase_guard(self):
        task = self.shop_task(sold_out=7)
        task.local_batch_ready = Mock(return_value=True)
        task.appear = Mock(side_effect=lambda button, **kwargs: button is not local_shop.assets.LOCAL_SHOP_ALL)
        task.read_gold_total = Mock(side_effect=[100, 100])
        task.loop = Mock(return_value=iter(range(2)))
        with patch.object(local_shop, 'Timer') as timer:
            timer.return_value.start.return_value.reached.return_value = True
            self.assertEqual(task.select_all(), 100)
        self.assertEqual(task.device.click.call_args_list, [call(local_shop.assets.LOCAL_SHOP_ALL)])
        task.read_gold_balance = Mock(return_value=99)
        task.select_all = Mock(return_value=100)
        self.assertFalse(task.buy_local_stock(local_shop.week_reset()))
        self.assertEqual(task.device.click.call_args_list, [call(local_shop.assets.LOCAL_SHOP_ALL)])

    @unittest.skipUnless(SOLD_OUT_SCREENSHOT, 'set RESONANCE_LOCAL_SHOP_SCREENSHOT to replay a sold-out shop')
    def test_sold_out_screenshot_records_the_city_without_purchase_or_amount_ocr(self):
        task = self.make_task()
        task.device.image = np.asarray(Image.open(SOLD_OUT_SCREENSHOT).convert('RGB'))
        task.get_current_city = Mock(return_value='修格里城')
        task.loop = Mock(return_value=iter((None,)))
        record = {'week': local_shop.week_reset().date().isoformat(),
                  'cities': [city for city in local_shop.CITIES if city != '修格里城']}
        with patch.object(local_shop, '_read_json_dict', return_value=record), \
                patch.object(local_shop, '_write_json_dict') as save, \
                patch.object(local_shop.BALANCE, 'ocr') as balance, \
                patch.object(local_shop.TOTAL, 'ocr') as total, \
                patch.object(local_shop.assets.TEMPLATE_LOCAL_SHOP_GOLD, 'match_multi') as gold, \
                patch.object(local_shop, 'Timer') as timer:
            timer.return_value.start.return_value.reached.return_value = True
            task.run()
        save.assert_called_once()
        self.assertEqual(save.call_args[0][0]['cities'], sorted(local_shop.CITIES))
        task.device.click.assert_not_called()
        task.ui_goto_main.assert_called_once()
        task.config.task_delay.assert_called_once()
        balance.assert_not_called()
        total.assert_not_called()
        gold.assert_not_called()

    def test_trade_plan_compares_total_profit_across_stops(self):
        first = {'profit': 90}
        later = {'profit': 120}
        matrix = {'A': {'B': {0: first}, 'C': {0: later}}, 'B': {'C': {0: {'profit': 50}}}}
        self.assertEqual(local_shop.plan_sweep_trade(('A', 'B', 'C'), matrix), ('B', first))
        matrix['B']['C'][0]['profit'] = 20
        self.assertEqual(local_shop.plan_sweep_trade(('A', 'B', 'C'), matrix), ('C', later))
        self.assertIsNone(local_shop.plan_sweep_trade(('A', 'C'), {'A': {'C': {0: {'profit': -1}, 1: later}}}))

    def test_zero_book_load_survives_intermediate_stop_and_resumes_at_its_sale_city(self):
        task = self.make_task()
        a, b, c = '贡露城', '曼德矿场', '修格里城'
        record = {'week': local_shop.week_reset().date().isoformat(),
                  'cities': list(set(local_shop.CITIES) - {a, b, c})}
        task.get_current_city = Mock(side_effect=[a, b, b, c])
        task._open_profile_drawer = Mock()
        task._close_profile_drawer = Mock()
        task._read_drawer_bars = Mock(return_value=((0, 912), 400))
        task.travel_to = Mock()
        task.buy_local_stock = Mock(side_effect=[True, False, True, True])
        task.enter_exchange = Mock()
        task.read_cargo = Mock(side_effect=[(0, 0, 400), (300, 0, 400), (380, 0, 400)])
        task.ensure_profile = Mock(return_value={'prestige': {}, 'roles': {}})
        leg = {'profit': 120, 'restock': 0}
        top_up = {'profit': 60, 'restock': 0}
        task.buy_plan = Mock(return_value=True)
        task.sell_all = Mock(side_effect=lambda **kwargs: kwargs['approve'](None))

        def save(state, _path):
            record.update(deepcopy(state))
            if 'cargo' not in state:
                record.pop('cargo', None)

        with patch.object(local_shop, '_read_json_dict', side_effect=lambda _: deepcopy(record)), \
                patch.object(local_shop, '_write_json_dict', side_effect=save), \
                patch.object(local_shop, 'fetch_prices'), \
                patch.object(local_shop, 'calc_direction_matrix',
                             return_value={a: {c: {0: leg}}, b: {c: {0: top_up}}}) as calculate, \
                patch.object(local_shop, 'read_sell_profit', return_value=120), \
                patch.object(local_shop, 'record_trade_profit') as profit:
            task.run()
            task.sell_all.assert_not_called()
            self.assertEqual(record['cargo'], {'bought_city': a, 'target_city': c, 'restock_used': 0})
            task.run()
            profit.assert_called_once_with('local-shop-test', 120, from_city=a, to_city=c, restock_used=0)
        self.assertEqual([args[0][1]['maxLot'] for args in calculate.call_args_list], [400, 100])
        self.assertTrue(all(args[1]['max_restock'] == 0 for args in calculate.call_args_list))
        self.assertEqual(task.buy_plan.call_args_list, [
            call(leg, restock_books=0, bargain_target=0), call(top_up, restock_books=0, bargain_target=0),
        ])
        self.assertEqual(task.travel_to.call_args_list, [call(b), call(c)])
        self.assertNotIn('cargo', record)

    def test_sweep_sale_keeps_legacy_restock_usage_unknown(self):
        task = self.make_task()
        task.enter_exchange = Mock()
        task.read_cargo = Mock(return_value=(300, 0, 400))
        task.ensure_max_mode = Mock()
        task._stage_sell_all = Mock(return_value=True)
        task.interval_timer = {}
        task.appear = Mock(return_value=True)
        task.loop = Mock(return_value=iter((None,)))
        task.wait_until_still = Mock(return_value=True)
        task.appear_then_click = Mock(return_value=True)
        task.wait_until_disappear = Mock(return_value=True)
        task._confirm_and_dismiss_report = Mock()
        task.sell_all = Mock(side_effect=lambda **kwargs: kwargs['approve'](None))
        state = {'cargo': {'bought_city': '贡露城', 'target_city': '修格里城'}}
        with patch.object(local_shop, 'read_sell_profit', return_value=120), \
                patch.object(local_shop, '_write_json_dict') as save, \
                patch.object(local_shop, 'record_trade_profit') as profit:
            self.assertTrue(task.sell_sweep_cargo('修格里城', state, 'unused'))
        profit.assert_called_once_with(
            'local-shop-test', 120, from_city='贡露城', to_city='修格里城', restock_used=None,
        )
        self.assertNotIn('cargo', state)
        save.assert_called_once()

    def test_buy_sweep_cargo_keeps_checkpoint_without_rebuying_on_partial_buy(self):
        task = self.make_task()
        a, b = '贡露城', '修格里城'
        task.read_sweep_cargo = Mock(return_value=(0, 0, 400))
        task.ensure_profile = Mock(return_value={'prestige': {}, 'roles': {}})
        task.ui_goto_main = Mock()
        leg = {'profit': 1000000, 'restock': 0, 'combinations': [{'name': 'A', 'buy_lot': 100}]}

        def partial_buy(*args, **kwargs):
            task._last_buy_partial = True
            return True

        task.buy_plan = Mock(side_effect=partial_buy)
        state = {}
        with patch.object(local_shop, 'fetch_prices', return_value={}), \
                patch.object(local_shop, 'calc_direction_matrix', return_value={a: {b: {0: leg}}}), \
                patch.object(local_shop, 'plan_sweep_trade', return_value=(b, leg)), \
                patch.object(local_shop, '_write_json_dict') as save:
            self.assertTrue(task.buy_sweep_cargo((a, b), {'cities': [a, b], 'resonance_skills': {}}, state, 'unused'))
        task.buy_plan.assert_called_once_with(leg, restock_books=0, bargain_target=0)
        self.assertEqual(state['cargo'], {'bought_city': a, 'target_city': b, 'restock_used': 0})
        save.assert_called_once()

    def test_negative_profit_cancels_staged_sale_and_keeps_checkpoint(self):
        task = self.make_task()
        task.enter_exchange = Mock()
        task.read_cargo = Mock(return_value=(300, 0, 400))
        task.ensure_max_mode = Mock()
        task._stage_sell_all = Mock(return_value=True)
        task.interval_timer = {}
        task.appear = Mock(return_value=True)
        task.loop = Mock(return_value=iter((None,)))
        task.wait_until_still = Mock(return_value=True)
        task.appear_then_click = Mock(return_value=True)
        task.wait_until_disappear = Mock(return_value=True)
        task._confirm_and_dismiss_report = Mock()
        record = {'cargo': {'bought_city': '贡露城', 'target_city': '修格里城'}}
        with patch.object(local_shop, 'read_sell_profit', return_value=-15), \
                patch.object(local_shop, '_write_json_dict') as save:
            self.assertFalse(task.sell_sweep_cargo('修格里城', record, 'unused'))
        self.assertIn('cargo', record)
        save.assert_not_called()
        task._confirm_and_dismiss_report.assert_not_called()
        task.appear_then_click.assert_called_once_with(local_shop.assets.TRADE_CANCEL_ALL, offset=(5, 5), interval=2)

    def test_regular_trading_waits_while_sweep_cargo_has_a_destination(self):
        from module.resonance.caravan import ResonanceCaravan
        from module.resonance import smart_state

        task = ResonanceCaravan.__new__(ResonanceCaravan)
        task.config = Mock(config_name='local-shop-test')
        task.config.cross_get.return_value = True
        task.ui_ensure = Mock()
        with patch.object(smart_state, '_read_json_dict', return_value={'cargo': {'target_city': '修格里城'}}):
            task.run()
        task.ui_ensure.assert_not_called()
        task.config.task_delay.assert_called_once_with(minute=15)

    def test_debit_with_sold_out_shop_confirms_purchase_despite_total_ocr_typo(self):
        for empty, expected in ((True, True), (False, None)):
            with self.subTest(empty=empty):
                task = self.make_task()
                task.loop = Mock(return_value=iter((None,)))
                task.handle_reward_popup = Mock(return_value=False)
                task.appear = Mock(return_value=True)
                task.local_shop_empty = Mock(return_value=empty)
                with patch.object(local_shop.BALANCE, 'ocr', return_value='535794216'), \
                        patch.object(local_shop, 'Timer') as timer:
                    timer.return_value.start.return_value.reached.return_value = True
                    self.assertEqual(task.wait_for_local_purchase(537387133, 159297), expected)

    def test_read_sweep_cargo_recovers_misread_slash_and_drawer_capacity(self):
        from module.resonance.trade import CARGO_OCR

        task = self.make_task()
        task.device.image = np.zeros((720, 1280, 3), dtype=np.uint8)
        task.enter_exchange = Mock()
        task._last_max_cargo = 934
        with patch.object(CARGO_OCR, 'ocr', return_value=['41934']):
            self.assertEqual(task.read_sweep_cargo(local_shop.page_resonance_trade_buy), (4, 0, 934))

    def test_sweep_sell_reconfirm_guard_matrix(self):
        from itertools import count
        from types import SimpleNamespace
        from PIL import Image, ImageDraw, ImageFont
        from alasio.device.base import DeviceBase
        from module.base.utils import load_image
        from module.exception import GameStuckError
        from module.resonance import assets
        from module.resonance.ocr import get_resonance_ocr
        from module.resonance.trade import CARGO_AREA

        def _combine(*buttons):
            acc = np.zeros_like(load_image(buttons[0].file), dtype=np.int16)
            for b in buttons:
                acc += load_image(b.file).astype(np.int16)
            return np.clip(acc, 0, 255).astype(np.uint8)

        sell_stocked = _combine(assets.TRADE_SELL_CHECK, assets.TRADE_SELL_ALL)
        sell_stocked[150:400, 484:496] = (230, 190, 40)
        sell_staged_base = _combine(assets.TRADE_SELL_CHECK, assets.TRADE_CANCEL_ALL, assets.TRADE_SELL_CONFIRM)
        sell_report = load_image(assets.TRADE_SELL_REPORT.file)
        disconnect_frame = sell_staged_base.copy()
        disconnect_frame = np.clip(
            disconnect_frame.astype(np.int16) + load_image(assets.NETWORK_RECONNECT_MODAL.file).astype(np.int16),
            0, 255,
        ).astype(np.uint8)

        font_path = next(
            (p for p in ('C:/Windows/Fonts/arial.ttf', 'C:/Windows/Fonts/msyh.ttc', 'C:/Windows/Fonts/simhei.ttf')
             if os.path.exists(p)),
            None,
        )
        profit_font = ImageFont.truetype(font_path, 26) if font_path else ImageFont.load_default()
        cargo_font = ImageFont.truetype(font_path, 20) if font_path else ImageFont.load_default()

        def make_sell_frame(cargo_text, profit_text, profit_color=(245, 245, 245)):
            pil = Image.fromarray(sell_staged_base.copy())
            draw = ImageDraw.Draw(pil)
            if cargo_text is not None:
                draw.rectangle(CARGO_AREA, fill=(24, 24, 28))
                draw.text((CARGO_AREA[0] + 6, CARGO_AREA[1] + 4), cargo_text, fill=(245, 245, 245), font=cargo_font)
            if profit_text is not None:
                draw.rectangle((1050, 534, 1255, 566), fill=(24, 24, 28))
                draw.text((1062, 535), profit_text, fill=profit_color, font=profit_font)
            return np.array(pil)

        class _ScriptedSweepDevice(DeviceBase):
            def __init__(self, initial, on_click=None, on_screenshot=None):
                super().__init__(SimpleNamespace(Error=SimpleNamespace(ScreenshotLength=5)))
                self.set_image(initial.copy())
                self.clicks = []
                self.shots = 0
                self._on_click = on_click
                self._on_screenshot = on_screenshot
                self.stuck_record_clear = Mock()
                self.stuck_record_add = Mock()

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

        def make_sweep_task(dev):
            task = self.make_task()
            task.device = dev
            task.interval_timer = {}
            task.enter_exchange = Mock()
            task.ensure_max_mode = Mock()
            task.wait_until_still = Mock(return_value=True)
            task.handle_reward_popup = Mock(return_value=False)
            task.read_sweep_cargo = Mock(return_value=(8, 0, 8))
            return task

        def count_clicks(dev, btn_name):
            return sum(1 for n, _ in dev.clicks if n == btn_name)

        f8_pos150 = make_sell_frame('8-8/8', '+150,000')
        f4_red75 = make_sell_frame('8-4/8', '75,000', profit_color=(240, 60, 60))
        f4_pos75 = make_sell_frame('8-4/8', '+75,000')
        f8_pos75 = make_sell_frame('8-8/8', '+75,000')
        f8_blank = make_sell_frame('8-8/8', None)

        # 1) Real ONNX OCR: 8-8/8 +150,000 -> swallowed 1st confirm -> 8-4/8 red loss -75,000 or +75,000
        if get_resonance_ocr().available():
            for label, second_frame, exp_status in (
                ('red_loss_batch_shift', f4_red75, 'reconfirm_batch_changed'),
                ('profit_drop_batch_shift', f4_pos75, 'reconfirm_batch_changed'),
                ('same_cargo_price_drop', f8_pos75, 'reconfirm_profit_changed'),
                ('blank_profit_on_reconfirm', f8_blank, 'reconfirm_profit_unverified'),
            ):
                with self.subTest(onnx_case=label):
                    def _on_click(d, btn, name, sf=second_frame):
                        if btn is assets.TRADE_SELL_ALL:
                            d.set_image(f8_pos150.copy())
                        elif btn is assets.TRADE_SELL_CONFIRM:
                            d.set_image(sf.copy())

                    dev = _ScriptedSweepDevice(sell_stocked, on_click=_on_click)
                    task = make_sweep_task(dev)
                    state = {'cargo': {'bought_city': '贡露城', 'target_city': '修格里城', 'restock_used': 0}}
                    with patch.object(local_shop, 'record_trade_profit') as rec, \
                            patch.object(local_shop, '_write_json_dict') as save, \
                            patch('module.base.timer.time', side_effect=count(100, 1.0)):
                        self.assertFalse(task.sell_sweep_cargo('修格里城', state, 'unused'))
                    self.assertEqual(count_clicks(dev, 'TRADE_SELL_CONFIRM'), 1)
                    self.assertEqual(task._last_sell_aborted['status'], exp_status)
                    rec.assert_not_called()
                    save.assert_not_called()
                    self.assertIn('cargo', state)

        # 2) Deterministic mocked OCR: same cargo + same profit but custom approve flips False -> abort
        dev = _ScriptedSweepDevice(sell_stocked, on_click=lambda d, btn, n: (
            d.set_image(f8_pos150.copy()) if btn is assets.TRADE_SELL_ALL else None
        ))
        task = make_sweep_task(dev)
        task.read_cargo = Mock(return_value=(8, -8, 8))
        approve_calls = {'n': 0}

        def flip_approve(img):
            approve_calls['n'] += 1
            return approve_calls['n'] == 1

        with patch.object(local_shop, 'read_sell_profit', return_value=150000), \
                patch('module.base.timer.time', side_effect=count(200, 1.0)):
            self.assertFalse(task.sell_all(raise_target=0, approve=flip_approve))
        self.assertEqual(count_clicks(dev, 'TRADE_SELL_CONFIRM'), 1)
        self.assertEqual(task._last_sell_aborted['status'], 'reconfirm_approve_rejected')

        # 3) Post-confirm disconnect modal: wait without double-selling, raises GameStuckError without recording
        def _on_click_disc(d, btn, name):
            if btn is assets.TRADE_SELL_ALL:
                d.set_image(f8_pos150.copy())
            elif btn is assets.TRADE_SELL_CONFIRM:
                d.set_image(disconnect_frame.copy())

        dev = _ScriptedSweepDevice(sell_stocked, on_click=_on_click_disc)
        task = make_sweep_task(dev)
        task.read_cargo = Mock(return_value=(8, -8, 8))
        state = {'cargo': {'bought_city': '贡露城', 'target_city': '修格里城', 'restock_used': 0}}
        with patch.object(local_shop, 'read_sell_profit', return_value=150000), \
                patch.object(local_shop, 'record_trade_profit') as rec, \
                patch.object(local_shop, '_write_json_dict') as save, \
                patch('module.base.timer.time', side_effect=count(300, 2.0)):
            with self.assertRaises(GameStuckError):
                task.sell_sweep_cargo('修格里城', state, 'unused')
        self.assertEqual(count_clicks(dev, 'TRADE_SELL_CONFIRM'), 1)
        rec.assert_not_called()
        save.assert_not_called()
        self.assertIn('cargo', state)

        # 4) Late report arrives on retry fresh frame -> settles once with 1 confirm and records approved profit once
        def _on_click_late(d, btn, name):
            if btn is assets.TRADE_SELL_ALL:
                d.set_image(f8_pos150.copy())
            elif btn is assets.TRADE_SELL_REPORT:
                d.set_image(sell_stocked.copy())

        def _on_shot_late(d, n):
            if count_clicks(d, 'TRADE_SELL_CONFIRM') == 1 and count_clicks(d, 'TRADE_SELL_REPORT') == 0 and n >= 4:
                return sell_report
            return None

        dev = _ScriptedSweepDevice(sell_stocked, on_click=_on_click_late, on_screenshot=_on_shot_late)
        task = make_sweep_task(dev)
        task.read_cargo = Mock(return_value=(8, -8, 8))
        state = {'cargo': {'bought_city': '贡露城', 'target_city': '修格里城', 'restock_used': 0}}
        with patch.object(local_shop, 'read_sell_profit', return_value=150000), \
                patch.object(local_shop, 'record_trade_profit') as rec, \
                patch.object(local_shop, '_write_json_dict') as save, \
                patch('module.base.timer.time', side_effect=count(400, 1.0)):
            self.assertTrue(task.sell_sweep_cargo('修格里城', state, 'unused'))
        self.assertEqual(count_clicks(dev, 'TRADE_SELL_CONFIRM'), 1)
        self.assertEqual(count_clicks(dev, 'TRADE_SELL_REPORT'), 1)
        rec.assert_called_once_with(
            'local-shop-test', 150000, from_city='贡露城', to_city='修格里城', restock_used=0,
        )
        save.assert_called_once()
        self.assertNotIn('cargo', state)

        # 5) Same batch genuinely unsubmitted on 1st click -> bounded 2nd confirm succeeds and records once
        def _on_click_same(d, btn, name):
            if btn is assets.TRADE_SELL_ALL:
                d.set_image(f8_pos150.copy())
            elif btn is assets.TRADE_SELL_CONFIRM:
                if count_clicks(d, 'TRADE_SELL_CONFIRM') >= 2:
                    d.set_image(sell_report.copy())
            elif btn is assets.TRADE_SELL_REPORT:
                d.set_image(sell_stocked.copy())

        dev = _ScriptedSweepDevice(sell_stocked, on_click=_on_click_same)
        task = make_sweep_task(dev)
        task.read_cargo = Mock(return_value=(8, -8, 8))
        state = {'cargo': {'bought_city': '贡露城', 'target_city': '修格里城', 'restock_used': 0}}
        with patch.object(local_shop, 'read_sell_profit', return_value=150000), \
                patch.object(local_shop, 'record_trade_profit') as rec, \
                patch.object(local_shop, '_write_json_dict') as save, \
                patch('module.base.timer.time', side_effect=count(500, 1.0)):
            self.assertTrue(task.sell_sweep_cargo('修格里城', state, 'unused'))
        self.assertEqual(count_clicks(dev, 'TRADE_SELL_CONFIRM'), 2)
        self.assertEqual(count_clicks(dev, 'TRADE_SELL_REPORT'), 1)
        rec.assert_called_once_with(
            'local-shop-test', 150000, from_city='贡露城', to_city='修格里城', restock_used=0,
        )
        save.assert_called_once()
        self.assertNotIn('cargo', state)


def test_sweep_sell_delayed_first_confirm_guard_and_disk_recovery(tmp_path):
    """Delayed first sell confirm must re-verify on frame change with 0 clicks on reject/unknown and preserve disk state."""
    from itertools import count
    from types import MappingProxyType, SimpleNamespace
    from PIL import ImageDraw, ImageFont
    from alasio.device.base import DeviceBase
    from module.base.utils import load_image
    from module.resonance import assets, local_shop, state_store
    from module.resonance.ocr import get_resonance_ocr
    from module.resonance.trade import CARGO_AREA

    prev_server = server.server
    server.set_server('resonance')
    try:
        def _combine(*buttons):
            acc = np.zeros_like(load_image(buttons[0].file), dtype=np.int16)
            for b in buttons:
                acc += load_image(b.file).astype(np.int16)
            return np.clip(acc, 0, 255).astype(np.uint8)

        sell_stocked = _combine(assets.TRADE_SELL_CHECK, assets.TRADE_SELL_ALL)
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

        class _DelayedSweepDevice(DeviceBase):
            def __init__(self, initial, delayed_frame, settle_on_confirm=True):
                super().__init__(SimpleNamespace(Error=SimpleNamespace(ScreenshotLength=5)))
                self.set_image(initial.copy())
                self.clicks = []
                self.staged_shots = 0
                self._staged = False
                self._delayed_frame = delayed_frame
                self._settle_on_confirm = settle_on_confirm
                self.stuck_record_clear = Mock()
                self.stuck_record_add = Mock()

            def screenshot(self):
                if self._staged:
                    self.staged_shots += 1
                    if self.staged_shots == 2 and self._delayed_frame is not None:
                        self.set_image(self._delayed_frame.copy())
                return self.image

            def click(self, button, *args, **kwargs):
                name = getattr(button, 'name', str(button))
                self.clicks.append((name, self.image.copy()))
                if button is assets.TRADE_SELL_ALL:
                    self._staged = True
                    self.staged_shots = 0
                    self.set_image(f0_no_confirm.copy())
                elif button is assets.TRADE_SELL_CONFIRM and self._settle_on_confirm:
                    self._staged = False
                    self.set_image(sell_report.copy())
                elif button is assets.TRADE_SELL_REPORT:
                    self._staged = False
                    self.set_image(sell_stocked.copy())

        def make_task(dev, cfg_name):
            task = local_shop.ResonanceLocalShop.__new__(local_shop.ResonanceLocalShop)
            task.config = Mock(config_name=cfg_name, ResonanceLocalShop=Mock(Rescan=False))
            task.device = dev
            task.interval_timer = {}
            task.get_current_city = Mock(return_value='修格里城')
            task.ui_goto_main = Mock()
            task.open_local_shop = Mock()
            task.buy_local_stock = Mock(return_value=True)
            task.enter_exchange = Mock()
            task.ensure_max_mode = Mock()
            task.wait_until_still = Mock(return_value=True)
            task.handle_reward_popup = Mock(return_value=False)
            task.read_sweep_cargo = Mock(return_value=(8, 0, 8))
            return task

        def count_clicks(dev, btn_name):
            return sum(1 for n, _ in dev.clicks if n == btn_name)

        f0_no_confirm = make_frame(sell_no_confirm, '8-8/8', '+150,000')
        f1_loss = make_frame(sell_with_confirm, '8-8/8', '75,000', profit_color=(240, 60, 60))
        f1_price_change = make_frame(sell_with_confirm, '8-8/8', '+75,000')
        f1_batch_change = make_frame(sell_with_confirm, '8-4/8', '75,000', profit_color=(240, 60, 60))
        f1_ocr_unknown = make_frame(sell_with_confirm, '8-8/8', None)
        f1_unchanged = make_frame(sell_with_confirm, '8-8/8', '+150,000')

        # 1-4) Mocked deterministic cases (0 confirm clicks, no ledger, temp disk preserved)
        cases = (
            ('delayed_loss', f1_loss, [(8, -8, 8), (8, -8, 8)], [150000, -75000], 'reconfirm_profit_changed'),
            ('same_qty_price_changed', f1_price_change, [(8, -8, 8), (8, -8, 8)], [150000, 75000], 'reconfirm_profit_changed'),
            ('batch_changed', f1_batch_change, [(8, -8, 8), (8, -4, 8)], [150000, -75000], 'reconfirm_batch_changed'),
            ('ocr_profit_unknown', f1_ocr_unknown, [(8, -8, 8), (8, -8, 8)], [150000, None], 'reconfirm_profit_unverified'),
            ('ocr_cargo_unknown', f1_ocr_unknown, [(8, -8, 8), None], [150000, 150000], 'reconfirm_cargo_unverified'),
        )
        week_str = local_shop.week_reset().date().isoformat()
        all_cities = sorted(local_shop.CITIES)

        with patch.object(state_store, 'STATE_DIR', tmp_path), \
                patch.object(local_shop, 'STATE_DIR', tmp_path), \
                patch('module.resonance.passenger_state.passenger_state', return_value={}):
            for idx, (label, delayed_frame, cargo_seq, profit_seq, exp_status) in enumerate(cases):
                cfg_name = f'local_shop_delay_{idx}'
                initial_state = {
                    'week': week_str,
                    'cities': all_cities,
                    'cargo': {'bought_city': '贡露城', 'target_city': '修格里城', 'restock_used': 0},
                }
                local_shop.save_local_shop_state(cfg_name, deepcopy(initial_state))
                assert local_shop.load_local_shop_state(cfg_name) == initial_state

                dev = _DelayedSweepDevice(sell_stocked, delayed_frame)
                task = make_task(dev, cfg_name)
                task.read_cargo = Mock(side_effect=cargo_seq)
                with patch.object(local_shop, 'read_sell_profit', side_effect=profit_seq), \
                        patch.object(local_shop, 'record_trade_profit') as rec, \
                        patch('module.base.timer.time', side_effect=count(100 + idx * 50, 1.0)):
                    task.run()

                assert count_clicks(dev, 'TRADE_SELL_CONFIRM') == 0, label
                assert task._last_sell_aborted['status'] == exp_status, label
                assert isinstance(task._last_sell_approval_snapshot, MappingProxyType)
                assert task._last_sell_approval_snapshot['profit'] == 150000
                rec.assert_not_called()
                task.ui_goto_main.assert_called()
                assert task.config.task_delay.call_args[1]['minute'] == 30
                reloaded = local_shop.load_local_shop_state(cfg_name)
                assert reloaded['cargo'] == initial_state['cargo'], label

                # Next recovery run on unchanged delayed frame succeeds and records once
                dev_rec = _DelayedSweepDevice(sell_stocked, f1_unchanged)
                task_rec = make_task(dev_rec, cfg_name)
                task_rec.read_cargo = Mock(return_value=(8, -8, 8))
                with patch.object(local_shop, 'read_sell_profit', side_effect=[150000, 150000]), \
                        patch.object(local_shop, 'record_trade_profit') as rec2, \
                        patch('module.base.timer.time', side_effect=count(500 + idx * 50, 1.0)):
                    task_rec.run()

                assert count_clicks(dev_rec, 'TRADE_SELL_CONFIRM') == 1, label
                assert count_clicks(dev_rec, 'TRADE_SELL_REPORT') == 1, label
                rec2.assert_called_once_with(
                    cfg_name, 150000, from_city='贡露城', to_city='修格里城', restock_used=0,
                )
                assert 'cargo' not in local_shop.load_local_shop_state(cfg_name), label

            # 6) Report arriving first before confirm button is ever clicked: 0 confirm clicks, records once
            cfg_report = 'local_shop_report_first'
            initial_report = {
                'week': week_str,
                'cities': all_cities,
                'cargo': {'bought_city': '贡露城', 'target_city': '修格里城', 'restock_used': 0},
            }
            local_shop.save_local_shop_state(cfg_report, deepcopy(initial_report))
            dev_rep = _DelayedSweepDevice(sell_stocked, sell_report)
            task_rep = make_task(dev_rep, cfg_report)
            task_rep.read_cargo = Mock(return_value=(8, -8, 8))
            with patch.object(local_shop, 'read_sell_profit', return_value=150000), \
                    patch.object(local_shop, 'record_trade_profit') as rec_rep, \
                    patch('module.base.timer.time', side_effect=count(900, 1.0)):
                task_rep.run()
            assert count_clicks(dev_rep, 'TRADE_SELL_CONFIRM') == 0
            assert count_clicks(dev_rep, 'TRADE_SELL_REPORT') == 1
            rec_rep.assert_called_once_with(
                cfg_report, 150000, from_city='贡露城', to_city='修格里城', restock_used=0,
            )
            assert 'cargo' not in local_shop.load_local_shop_state(cfg_report)

            # Real ONNX OCR verification on delayed loss (8-8/8 +150,000 -> 8-8/8 red -75,000) & batch shift
            if get_resonance_ocr().available():
                for onnx_label, delayed_frame, exp_status in (
                    ('onnx_delayed_loss', f1_loss, 'reconfirm_profit_changed'),
                    ('onnx_delayed_same_qty_price', f1_price_change, 'reconfirm_profit_changed'),
                    ('onnx_delayed_batch_change', f1_batch_change, 'reconfirm_batch_changed'),
                    ('onnx_delayed_ocr_unknown', f1_ocr_unknown, 'reconfirm_profit_unverified'),
                ):
                    cfg_onnx = f'local_shop_{onnx_label}'
                    st = {
                        'week': week_str,
                        'cities': all_cities,
                        'cargo': {'bought_city': '贡露城', 'target_city': '修格里城', 'restock_used': 0},
                    }
                    local_shop.save_local_shop_state(cfg_onnx, deepcopy(st))
                    dev_o = _DelayedSweepDevice(sell_stocked, delayed_frame)
                    task_o = make_task(dev_o, cfg_onnx)
                    with patch.object(local_shop, 'record_trade_profit') as rec_o, \
                            patch('module.base.timer.time', side_effect=count(1100, 1.0)):
                        task_o.run()
                    assert count_clicks(dev_o, 'TRADE_SELL_CONFIRM') == 0, onnx_label
                    assert task_o._last_sell_aborted['status'] == exp_status, onnx_label
                    rec_o.assert_not_called()
                    assert local_shop.load_local_shop_state(cfg_onnx)['cargo'] == st['cargo']

            # P1-1: Same-frame confirm with invalid cargo (None / 8/8) must block confirm and preserve state
            if get_resonance_ocr().available():
                f_confirm_none = make_frame(sell_with_confirm, None, '+150,000')
                f_confirm_unstaged = make_frame(sell_with_confirm, '8/8', '+150,000')
                f_confirm_full = make_frame(sell_with_confirm, '8-8/8', '+150,000')
                f_confirm_partial = make_frame(sell_with_confirm, '8-4/8', '+150,000')
                f_post_leftover = make_frame(sell_stocked, '4/8', None)

                class _ImmediateSellDevice(DeviceBase):
                    def __init__(self, initial, on_click=None):
                        super().__init__(SimpleNamespace(Error=SimpleNamespace(ScreenshotLength=5)))
                        self.set_image(initial.copy())
                        self.clicks = []
                        self._on_click = on_click
                        self.stuck_record_clear = Mock()
                        self.stuck_record_add = Mock()

                    def screenshot(self):
                        return self.image

                    def click(self, button, *args, **kwargs):
                        name = getattr(button, 'name', str(button))
                        self.clicks.append((name, self.image.copy()))
                        if self._on_click is not None:
                            self._on_click(self, button, name)

                for label, staged_frame in (
                    ('same_frame_cargo_none', f_confirm_none),
                    ('same_frame_cargo_unstaged', f_confirm_unstaged),
                ):
                    cfg_bad = f'local_shop_{label}'
                    st = {
                        'week': week_str,
                        'cities': all_cities,
                        'cargo': {'bought_city': '贡露城', 'target_city': '修格里城', 'restock_used': 0},
                    }
                    local_shop.save_local_shop_state(cfg_bad, deepcopy(st))
                    dev_b = _ImmediateSellDevice(
                        sell_stocked,
                        on_click=lambda d, b, n, sf=staged_frame: d.set_image(sf.copy()) if b is assets.TRADE_SELL_ALL else None,
                    )
                    task_b = make_task(dev_b, cfg_bad)
                    with patch.object(local_shop, 'record_trade_profit') as rec_b, \
                            patch('module.base.timer.time', side_effect=count(1400, 1.0)):
                        task_b.run()
                    assert count_clicks(dev_b, 'TRADE_SELL_CONFIRM') == 0, label
                    assert task_b._last_sell_aborted['status'] == 'reconfirm_cargo_unverified', label
                    rec_b.assert_not_called()
                    assert local_shop.load_local_shop_state(cfg_bad)['cargo'] == st['cargo']

                # First-entry residual selection (8-4/8): cancel succeeds -> re-stages 8-8/8 -> sells once
                cfg_res_ok = 'local_shop_residual_ok'
                st_res_ok = {
                    'week': week_str,
                    'cities': all_cities,
                    'cargo': {'bought_city': '贡露城', 'target_city': '修格里城', 'restock_used': 0},
                }
                local_shop.save_local_shop_state(cfg_res_ok, deepcopy(st_res_ok))

                def _click_res_ok(d, b, n):
                    if b is assets.TRADE_CANCEL_ALL:
                        d.set_image(sell_stocked.copy())
                    elif b is assets.TRADE_SELL_ALL:
                        d.set_image(f_confirm_full.copy())
                    elif b is assets.TRADE_SELL_CONFIRM:
                        d.set_image(sell_report.copy())
                    elif b is assets.TRADE_SELL_REPORT:
                        d.set_image(sell_stocked.copy())

                dev_res_ok = _ImmediateSellDevice(f_confirm_partial, on_click=_click_res_ok)
                task_res_ok = make_task(dev_res_ok, cfg_res_ok)
                with patch.object(local_shop, 'record_trade_profit') as rec_ro, \
                        patch('module.base.timer.time', side_effect=count(1500, 1.0)):
                    task_res_ok.run()
                assert [n for n, _ in dev_res_ok.clicks[:3]] == ['TRADE_CANCEL_ALL', 'TRADE_SELL_ALL', 'TRADE_SELL_CONFIRM']
                rec_ro.assert_called_once_with(
                    cfg_res_ok, 150000, from_city='贡露城', to_city='修格里城', restock_used=0,
                )
                assert 'cargo' not in local_shop.load_local_shop_state(cfg_res_ok)

                # First-entry residual selection where cancel is stuck -> 0 confirms, preserves disk cargo
                cfg_res_fail = 'local_shop_residual_fail'
                st_res_fail = {
                    'week': week_str,
                    'cities': all_cities,
                    'cargo': {'bought_city': '贡露城', 'target_city': '修格里城', 'restock_used': 0},
                }
                local_shop.save_local_shop_state(cfg_res_fail, deepcopy(st_res_fail))
                dev_res_fail = _ImmediateSellDevice(f_confirm_partial)
                task_res_fail = make_task(dev_res_fail, cfg_res_fail)
                with patch.object(local_shop, 'record_trade_profit') as rec_rf, \
                        patch('module.base.timer.time', side_effect=count(1600, 1.0)):
                    task_res_fail.run()
                assert count_clicks(dev_res_fail, 'TRADE_SELL_CONFIRM') == 0
                assert task_res_fail._last_sell_aborted['status'] == 'residual_selection'
                rec_rf.assert_not_called()
                assert local_shop.load_local_shop_state(cfg_res_fail)['cargo'] == st_res_fail['cargo']

                # Genuine partial sale (8-4/8) after active TRADE_SELL_ALL leaves 4/8 -> records once, preserves cargo
                cfg_part = 'local_shop_partial_leftover'
                st_part = {
                    'week': week_str,
                    'cities': all_cities,
                    'cargo': {'bought_city': '贡露城', 'target_city': '修格里城', 'restock_used': 2},
                }
                local_shop.save_local_shop_state(cfg_part, deepcopy(st_part))

                def _click_part(d, b, n):
                    if b is assets.TRADE_SELL_ALL:
                        d.set_image(f_confirm_partial.copy())
                    elif b is assets.TRADE_SELL_CONFIRM:
                        d.set_image(sell_report.copy())
                    elif b is assets.TRADE_SELL_REPORT:
                        d.set_image(f_post_leftover.copy())

                dev_part = _ImmediateSellDevice(sell_stocked, on_click=_click_part)
                task_part = make_task(dev_part, cfg_part)
                with patch.object(local_shop, 'record_trade_profit') as rec_p, \
                        patch('module.base.timer.time', side_effect=count(1700, 1.0)):
                    task_part.run()
                assert count_clicks(dev_part, 'TRADE_SELL_CONFIRM') == 1
                rec_p.assert_called_once_with(
                    cfg_part, 150000, from_city='贡露城', to_city='修格里城', restock_used=2,
                )
                saved_part = local_shop.load_local_shop_state(cfg_part)
                assert 'cargo' in saved_part
                assert saved_part['cargo']['target_city'] == '修格里城'
                assert saved_part['cargo']['restock_used'] == 0
    finally:
        server.set_server(prev_server)


def test_local_shop_gold_guard_precheck_and_cargo_delivery(tmp_path, monkeypatch):
    from module.resonance import gold_guard, local_shop, state_store
    from tests.helpers import make_config

    prev_server = server.server
    server.set_server('resonance')
    monkeypatch.setattr(state_store, 'STATE_DIR', tmp_path)
    try:
        # 1. No cargo & below floor -> skip sweep immediately with server_update=True
        cfg1 = make_config(
            ResonanceLocalShop={'Rescan': False},
            tasks={'ResonanceGoldGuard': {'ResonanceGoldGuard': {
                'Enable': True, 'MinGold': 10_000_000, 'GuardLocalShop': True,
            }}},
        )
        cfg1.config_name = 'ls-guard-empty'
        gold_guard.record_gold_balance(cfg1.config_name, 5_000_000, source='test')

        task1 = local_shop.ResonanceLocalShop.__new__(local_shop.ResonanceLocalShop)
        task1.config = cfg1
        task1.device = Mock(image=None)
        task1.get_current_city = Mock(return_value='修格里城')
        task1.open_local_shop = Mock()
        task1.ui_goto_main = Mock()
        task1.run()
        task1.get_current_city.assert_not_called()
        task1.open_local_shop.assert_not_called()
        cfg1.task_delay.assert_called_once_with(server_update=True)

        # 2. Has pending sweep cargo & below floor -> deliver/sell cargo ONLY, then delay server_update=True
        cfg2 = make_config(
            ResonanceLocalShop={'Rescan': False},
            tasks={'ResonanceGoldGuard': {'ResonanceGoldGuard': {
                'Enable': True, 'MinGold': 10_000_000, 'GuardLocalShop': True,
            }}},
        )
        cfg2.config_name = 'ls-guard-cargo'
        gold_guard.record_gold_balance(cfg2.config_name, 5_000_000, source='test')
        week_str = local_shop.week_reset().date().isoformat()
        local_shop.save_local_shop_state(cfg2.config_name, {
            'week': week_str,
            'cities': [],
            'cargo': {'bought_city': '贡露城', 'target_city': '修格里城', 'restock_used': 0},
        })

        task2 = local_shop.ResonanceLocalShop.__new__(local_shop.ResonanceLocalShop)
        task2.config = cfg2
        task2.device = Mock(image=None)
        task2.get_current_city = Mock(return_value='修格里城')
        task2.open_local_shop = Mock()
        task2.buy_sweep_cargo = Mock()
        task2.ui_goto_main = Mock()

        def fake_sell(city, state, path):
            state.pop('cargo', None)
            local_shop.save_local_shop_state(cfg2.config_name, state)
            gold_guard.mark_gold_dirty(cfg2.config_name, reason='local_shop_sell')
            return True

        task2.sell_sweep_cargo = Mock(side_effect=fake_sell)
        task2.run()
        task2.open_local_shop.assert_not_called()
        task2.buy_sweep_cargo.assert_not_called()
        task2.sell_sweep_cargo.assert_called_once()
        cfg2.task_delay.assert_called_once_with(server_update=True)
        assert gold_guard.load_gold_state(cfg2.config_name)['dirty'] is True

        # 3. Mid-sweep buy_local_stock triggers guard when balance - total < min_gold
        cfg3 = make_config(
            ResonanceLocalShop={'Rescan': False},
            tasks={'ResonanceGoldGuard': {'ResonanceGoldGuard': {
                'Enable': True, 'MinGold': 10_000_000, 'GuardLocalShop': True,
            }}},
        )
        cfg3.config_name = 'ls-guard-mid'
        task3 = local_shop.ResonanceLocalShop.__new__(local_shop.ResonanceLocalShop)
        task3.config = cfg3
        task3.device = Mock(image=None)
        task3._local_shop_gold_blocked = False
        task3.select_all = Mock(return_value=500_000)
        task3.read_gold_balance = Mock(return_value=10_200_000)
        assert task3.buy_local_stock(local_shop.week_reset()) is False
        assert task3._local_shop_gold_blocked is True
        task3.device.click.assert_not_called()
        assert gold_guard.load_gold_state(cfg3.config_name)['balance'] == 10_200_000
    finally:
        server.set_server(prev_server)
