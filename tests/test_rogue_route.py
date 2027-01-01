import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import cv2
import numpy as np

from module.config.server import set_server

set_server('chaoszero')
from module.chaoszero import chaoszero_ui as ui
from module.chaoszero import assets
from module.chaoszero.rogue import task as rogue, entry as rogue_entry
from module.chaoszero.rogue import route
from module.chaoszero.rogue.task import ChaoszeroRogue


FIXTURES = Path(__file__).resolve().parents[1] / 'dev_tools' / 'fixtures' / 'chaoszero'


def capture(name):
    path = FIXTURES / name
    if not path.is_file():
        raise unittest.SkipTest(f'{path.name} is missing')
    return cv2.cvtColor(cv2.imread(str(path)), cv2.COLOR_BGR2RGB)


class TestRogueEntry(unittest.TestCase):
    def boot_task(self, command, image):
        task = ui.ChaoszeroUI.__new__(ui.ChaoszeroUI)
        task.config = SimpleNamespace(task=SimpleNamespace(command=command))
        task.interval_timer = {}
        task.device = Mock(image=image, has_cached_image=True)
        task.device.screenshot.side_effect = AssertionError('Unexpected boot loop')
        return task

    def test_rogue_boot_hands_off_both_entry_pages_without_back_or_wake(self):
        for button in (assets.ROGUE_TEAM_ENTER, ui.ROGUE_MODE_ENTRY):
            with self.subTest(page=button.name):
                frame = cv2.cvtColor(cv2.imread(button.file), cv2.COLOR_BGR2RGB)
                task = self.boot_task('ChaoszeroRogue', frame)
                task.app_start()
                task.device.click.assert_not_called()
                task.device.adb_shell.assert_not_called()
                task.device.screenshot.assert_not_called()

    def test_unlimited_runs_restart_from_dark_team_page_without_dream_switch(self):
        frame = cv2.cvtColor(cv2.imread(ui.TEAM_TITLE.file), cv2.COLOR_BGR2RGB)
        label = cv2.cvtColor(cv2.imread(ui.ROGUE_TEAM_MODE_DARK.file), cv2.COLOR_BGR2RGB)
        x1, y1, x2, y2 = ui.ROGUE_TEAM_MODE_DARK.area
        frame[y1:y2, x1:x2] = label[y1:y2, x1:x2]
        task = ChaoszeroRogue.__new__(ChaoszeroRogue)
        task.config = Mock(
            ChaoszeroRogue=SimpleNamespace(RogueRuns=0, RogueLoop=True, RogueCure=False),
        )
        task.device = Mock(image=frame)
        task.rogue_enter = Mock(return_value=True)
        task.rogue_state_save = Mock()
        task.stopped_by_beacon = False
        task.stopped_by_stuck = False

        def finish(fresh_run):
            self.assertTrue(fresh_run)
            if task.rogue_run.call_count == 2:
                task.stopped_by_beacon = True
                task.waypoints = 1

        task.rogue_run = Mock(side_effect=finish)
        self.assertFalse(task.appear(ui.ROGUE_DREAM_ON, offset=(20, 20), similarity=0.9))
        task.run()
        self.assertEqual(task.rogue_enter.call_count, 2)
        self.assertEqual(task.rogue_enter.call_args_list,
                         [call(reselect_world=True), call(reselect_world=False)])
        self.assertEqual(task.rogue_run.call_count, 2)
        task.config.task_delay.assert_called_once_with(minute=1)

    def test_same_entry_pages_finish_retreat_and_normal_run(self):
        for button, expected in (
            (ui.page_main.check_button, True), (ui.ROGUE_MODE_ENTRY, True),
            (assets.ROGUE_TEAM_ENTER, True), (ui.TEAM_TITLE, False),
        ):
            with self.subTest(page=button.name):
                frame = cv2.cvtColor(cv2.imread(button.file), cv2.COLOR_BGR2RGB)
                task = ChaoszeroRogue.__new__(ChaoszeroRogue)
                task.config = SimpleNamespace(ChaoszeroRogue=SimpleNamespace())
                task.device = Mock(image=frame)
                task.tap_point = Mock()
                task.loop = Mock(return_value=range(1))
                task.rogue_state_load = lambda key, default: default
                task.rogue_stuck_check = Mock(side_effect=AssertionError('Entry page handled as in-run'))

                self.assertEqual(task.rogue_outside_appear(), expected)
                self.assertEqual(task.rogue_quit(discard_saves=True), expected)
                task.rogue_run()
                self.assertEqual(task.stopped_by_stuck, not expected)
                task.device.click.assert_not_called()
                task.tap_point.assert_not_called()

    def test_boot_for_other_tasks_backs_out_of_mode_page(self):
        frame = cv2.cvtColor(cv2.imread(ui.ROGUE_MODE_ENTRY.file), cv2.COLOR_BGR2RGB)
        task = self.boot_task('ChaoszeroMain', frame)
        task.ui_page_appear = Mock(
            side_effect=lambda page, **kwargs: page is ui.page_main and task.ui_page_appear.call_count > 1)
        task.device.screenshot.side_effect = None
        task.app_start()
        task.device.click.assert_called_once_with(ui.CHAOSZERO_BACK)
        task.device.adb_shell.assert_not_called()

    def test_rogue_boot_backs_out_of_a_team_page_without_rogue_markers(self):
        frame = cv2.cvtColor(cv2.imread(ui.TEAM_TITLE.file), cv2.COLOR_BGR2RGB)
        task = self.boot_task('ChaoszeroRogue', frame)
        task.ui_page_appear = Mock(
            side_effect=lambda page, **kwargs: page is ui.page_main and task.ui_page_appear.call_count > 1)
        task.device.screenshot.side_effect = None
        task.app_start()
        task.device.adb_shell.assert_called_once_with(['input', 'keyevent', '4'])
        task.device.click.assert_not_called()

    def test_rogue_navigation_clicks_left_mode_card_then_enters_from_team(self):
        mode = cv2.cvtColor(cv2.imread(ui.ROGUE_MODE_ENTRY.file), cv2.COLOR_BGR2RGB)
        team = cv2.cvtColor(cv2.imread(assets.ROGUE_TEAM_ENTER.file), cv2.COLOR_BGR2RGB)
        task = ChaoszeroRogue.__new__(ChaoszeroRogue)
        task.config = SimpleNamespace(
            ChaoszeroRogue=SimpleNamespace(RogueWorld='', RogueDreamMode=''),
        )
        task.device = Mock()
        task.interval_timer = {}
        task.tap_point = Mock()
        task.rogue_resume_appear = Mock(return_value=False)
        task.rogue_primary_point = Mock(return_value=True)
        for name in ('rogue_story_appear', 'rogue_choice_appear', 'rogue_battle_appear',
                     'rogue_herald_appear', 'rogue_option_points', 'rogue_equip_appear',
                     'rogue_rest_appear', 'rogue_copy_appear', 'rogue_remove_appear', 'rogue_map_appear'):
            setattr(task, name, Mock(return_value=False))

        def replay(frames):
            for frame in frames:
                task.device.image = frame
                yield

        in_run = team * 0
        for entry in ([mode, team], [team]):
            with self.subTest(from_mode=len(entry) > 1):
                task.tap_point.reset_mock()
                task.loop = Mock(side_effect=[replay(entry), replay([team, in_run])])
                with patch.object(rogue_entry, 'Timer'):
                    self.assertTrue(task.rogue_enter())
                names = [call[1]['name'] for call in task.tap_point.call_args_list]
                self.assertEqual(names, ['ROGUE_MODE', 'ROGUE_TEAM_ENTER']
                                 if len(entry) > 1 else ['ROGUE_TEAM_ENTER'])

    def test_rogue_reselects_configured_world_before_accepting_team_page(self):
        team = capture(Path(assets.ROGUE_TEAM_ENTER.file).resolve())
        detail = capture(Path(assets.ROGUE_WORLD_ENTER.file).resolve())
        world_list = capture(Path(assets.ROGUE_WORLD_LANHU.file).resolve())
        task = ChaoszeroRogue.__new__(ChaoszeroRogue)
        task.config = SimpleNamespace(
            ChaoszeroRogue=SimpleNamespace(RogueWorld='藍壺', RogueDreamMode='開啟'),
        )
        task.device = Mock()
        task.interval_timer = {}
        task.rogue_resume_appear = Mock(return_value=False)
        actions = Mock()
        task.tap_point = actions.tap
        task.device.click = actions.click
        task.rogue_dream_set = actions.dream

        def replay(frames):
            for frame in frames:
                task.device.image = frame
                yield

        task.loop = Mock(side_effect=[replay((team, detail, world_list, detail, team)),
                                     replay((world_list, detail))])
        with patch.object(rogue_entry, 'Timer'):
            self.assertTrue(task.rogue_enter_team())
        self.assertEqual(actions.mock_calls, [
            call.tap(*rogue_entry.WORLD_BACK_POINT, name='ROGUE_WORLD_BACK'),
            call.tap(*rogue_entry.WORLD_BACK_POINT, name='ROGUE_WORLD_BACK'),
            call.tap(147, 485, name='ROGUE_WORLD_PICK'),
            call.click(assets.ROGUE_WORLD_ENTER),
            call.dream(True),
        ])

    def test_next_run_keeps_the_world_the_game_remembers(self):
        team = capture(Path(assets.ROGUE_TEAM_ENTER.file).resolve())
        detail = capture(Path(assets.ROGUE_WORLD_ENTER.file).resolve())
        task = ChaoszeroRogue.__new__(ChaoszeroRogue)
        task.config = SimpleNamespace(
            ChaoszeroRogue=SimpleNamespace(RogueWorld='藍壺', RogueDreamMode='開啟'),
        )
        task.device = Mock()
        task.interval_timer = {}
        task.rogue_resume_appear = Mock(return_value=False)
        actions = Mock()
        task.tap_point = actions.tap
        task.device.click = actions.click
        task.rogue_dream_set = actions.dream

        def replay(frames):
            for frame in frames:
                task.device.image = frame
                yield

        # 刚打完一局的下一轮：队伍页 / 世界详情页都直接沿用，不退回列表重选。
        for frames, expected in (
            ((team,), [call.dream(True)]),
            ((detail, team), [call.click(assets.ROGUE_WORLD_ENTER), call.dream(True)]),
        ):
            with self.subTest(frames=len(frames)):
                actions.reset_mock()
                task.loop = Mock(side_effect=[replay(frames)])
                with patch.object(rogue_entry, 'Timer'):
                    self.assertTrue(task.rogue_enter_team(reselect_world=False))
                self.assertEqual(actions.mock_calls, expected)


class TestRogueState(unittest.TestCase):
    def test_run_state_is_profile_specific_and_leaves_legacy_state_alone(self):
        first = ChaoszeroRogue.__new__(ChaoszeroRogue)
        second = ChaoszeroRogue.__new__(ChaoszeroRogue)
        first.config = SimpleNamespace(config_name='profile-a')
        second.config = SimpleNamespace(config_name='profile-b')

        with TemporaryDirectory() as folder, patch.object(rogue, 'ROGUE_STATE_DIR', folder):
            legacy = Path(folder) / 'rogue_state.json'
            old_state = '{"remove_done": 99, "core_started": true}'
            legacy.write_text(old_state, encoding='utf-8-sig')
            self.assertEqual(first.rogue_state_load('remove_done', 0), 0)
            self.assertFalse(second.rogue_state_load('core_started', False))

            first.rogue_state_save(remove_done=3)
            first.rogue_state_save(core_started=True)
            second.rogue_state_save(remove_done=0, core_started=False)
            self.assertEqual(first.rogue_state_load('remove_done'), 3)
            self.assertTrue(first.rogue_state_load('core_started'))
            self.assertEqual(second.rogue_state_load('remove_done'), 0)
            self.assertFalse(second.rogue_state_load('core_started'))
            self.assertEqual(legacy.read_text(encoding='utf-8-sig'), old_state)


class TestRoute(unittest.TestCase):
    def test_beacon_uses_title_and_requires_confirmation_arrow(self):
        task = ChaoszeroRogue.__new__(ChaoszeroRogue)
        task.device = Mock()
        collapsed = capture(Path(rogue.ROGUE_BEACON_PROMPT.file).resolve())
        expanded = capture(Path(rogue.ROGUE_BEACON_PROMPT2.file).resolve())
        # Equipment art and text can change independently of the waypoint title.
        collapsed[591:617, 499:790] = 40
        expanded[547:573, 499:790] = 40
        for expected, image in ((1, collapsed), (2, expanded), (0, capture('rogue_route_opening.png'))):
            with self.subTest(stage=expected):
                task.device.image = image
                self.assertEqual(task.rogue_beacon_stage(), expected)
        expanded[660:706, 615:665] = 40
        task.device.image = expanded
        self.assertEqual(task.rogue_beacon_stage(), 0)

    def test_grey_start_keeps_first_column_and_selects_top_branch(self):
        image = capture('rogue_route_opening.png')
        nodes = route.read_nodes(image)
        self.assertEqual(route.LAST_PIN_X, 178)
        first = [node for node in nodes if node.tier == 0]
        self.assertEqual([(node.x, node.kind) for node in first], [(341, 'battle')] * 3)
        plan = route.plan(nodes, edges=route.read_edges(image, nodes))
        self.assertEqual([entry[0]['kind'] for entry in plan],
                         ['battle', 'event', 'rest', 'battle', 'event', 'battle'])
        cards = route.read_cards(capture('rogue_route_platforms.png'))
        self.assertIs(route.planned_card(cards, plan[0][0]), min(cards, key=lambda card: card.y))
        self.assertIsNone(route.planned_card(cards[:2], plan[0][0]))
        self.assertEqual(plan[1][0]['choices'], ['event', 'event'])

    def test_missing_pin_does_not_guess_first_column(self):
        image = capture('rogue_route_opening.png')
        image[310:355, 155:201] = 0
        self.assertEqual(route.read_nodes(image), [])
        self.assertIsNone(route.LAST_PIN_X)

    def test_neighboring_horizontal_line_is_not_a_diagonal_edge(self):
        image = capture('rogue_route_opening.png')
        nodes = route.read_nodes(image)
        edges = set(route.read_edges(image, nodes))
        middle_event = min(range(len(nodes)), key=lambda i: abs(nodes[i].x - 505) + abs(nodes[i].y - 258))
        lower_event = min(range(len(nodes)), key=lambda i: abs(nodes[i].x - 505) + abs(nodes[i].y - 366))
        rest = min(range(len(nodes)), key=lambda i: abs(nodes[i].x - 669) + abs(nodes[i].y - 258))
        self.assertIn((middle_event, rest), edges)
        self.assertNotIn((lower_event, rest), edges)

    def test_glow_does_not_hide_the_event_diamond_or_elite_platform(self):
        image = capture('rogue_route_glowing_preview.png')
        nodes = route.read_nodes(image)
        entry = route.plan(nodes, state={'avoid_elite': True},
                           edges=route.read_edges(image, nodes))[0][0]
        self.assertEqual(entry['choices'], ['event', 'elite', 'event'])
        cards = route.read_cards(capture('rogue_route_glowing_platforms.png'))
        self.assertEqual([card.kind for card in sorted(cards, key=lambda card: card.y)],
                         entry['choices'])
        self.assertIs(route.planned_card(cards, entry), max(cards, key=lambda card: card.y))

    def test_only_confirmed_entry_advances_counters_once(self):
        task = Mock(spec=ChaoszeroRogue)
        task.node_pending = object()
        plan = [[{'kind': 'rest'}] for _ in range(6)]
        task.route_plan = plan
        task.route_reads = rogue.ROUTE_READS
        task.route_step, task.plan_index = 4, 4
        task.event_visit = {'old': 1}
        for name in (
                'rogue_map_appear', 'rogue_map_preview_appear', 'rogue_battle_appear',
                'rogue_prompt_appear', 'rogue_rest_appear', 'rogue_story_appear',
                'rogue_choice_appear', 'rogue_beacon_stage', 'rogue_treasure_card_appear',
                'rogue_dice_appear', 'rogue_dice_result_appear', 'rogue_card_reward_appear',
                'rogue_flash_appear', 'rogue_god_appear', 'rogue_option_points',
                'rogue_primary_point'):
            getattr(task, name).return_value = False
        confirm = lambda: ChaoszeroRogue.rogue_route_confirm_move(task)
        task.rogue_battle_appear.return_value = True
        task.rogue_map_appear.return_value = True
        self.assertFalse(confirm())
        self.assertFalse(confirm())
        task.rogue_map_appear.return_value = False
        task.rogue_map_preview_appear.return_value = True
        self.assertFalse(confirm())
        task.rogue_map_preview_appear.return_value = False
        task.rogue_battle_appear.return_value = False
        self.assertFalse(confirm())
        task.rogue_prompt_appear.return_value = True
        task.rogue_primary_point.return_value = True
        self.assertFalse(confirm())
        task.rogue_prompt_appear.return_value = False
        task.rogue_primary_point.return_value = False
        self.assertEqual((task.route_step, task.plan_index), (4, 4))
        self.assertIs(task.route_plan, plan)
        self.assertEqual(task.event_visit, {'old': 1})
        task.rogue_rest_appear.return_value = True
        self.assertTrue(confirm())
        self.assertFalse(confirm())
        self.assertEqual((task.route_step, task.plan_index), (5, 5))
        self.assertIs(task.route_plan, plan)
        self.assertEqual(task.route_reads, rogue.ROUTE_READS)
        self.assertEqual(task.event_visit, {})

        for end_step, segment in ((6, plan), (12, plan), (15, plan[:3])):
            with self.subTest(end_step=end_step):
                task.route_step, task.plan_index = end_step - 1, len(segment) - 1
                task.node_pending = object()
                task.route_plan, task.route_reads = segment, rogue.ROUTE_READS
                self.assertTrue(confirm())
                self.assertIsNone(task.route_plan)
                self.assertEqual((task.route_step, task.route_reads), (end_step, 0))
                self.assertFalse(confirm())

    def test_route_plan_waits_for_preview_settle_before_reading_and_closing(self):
        task = ChaoszeroRogue.__new__(ChaoszeroRogue)
        task.rogue_map_preview_appear = Mock(side_effect=[False, True])
        task.tap_point = Mock()
        task.wait_until_appear = Mock(return_value=True)
        task.wait_until_disappear = Mock(side_effect=[False, True])
        task.rogue_route_read = Mock(return_value=[])
        task.rogue_route_style = Mock(return_value=route.ROUTE_EVENT)
        task.rogue_route_state = Mock(return_value={})

        self.assertFalse(task.rogue_route_plan())
        task.wait_until_appear.assert_called_once_with(
            rogue.ROGUE_PREVIEW, offset=(10, 8), timeout=rogue.ROUTE_OPEN_TIMEOUT, settle=3)
        self.assertEqual(
            [c[1]['name'] for c in task.tap_point.call_args_list],
            ['ROGUE_ROUTE_OPEN', 'ROGUE_ROUTE_CLOSE', 'ROGUE_ROUTE_CLOSE'],
        )
        self.assertEqual(task.wait_until_disappear.call_count, 2)

    def test_empty_map_cards_presses_fallback_without_discarding_single_branch_plan(self):
        task = ChaoszeroRogue.__new__(ChaoszeroRogue)
        task.tap_point = Mock()
        task.node_pending = None
        task.plan_index = 0
        # Single-choice planned node (e.g. mid-floor safe area rest): falls back at try 3
        task.route_plan = [[{'kind': 'rest', 'choices': ['rest']}]]
        for tries, tapped in ((1, False), (2, False), (3, True)):
            task.node_tries = tries
            self.assertEqual(task.rogue_map_fallback(), tapped)
        task.tap_point.assert_called_once_with(*rogue.NODE_FALLBACK, name='ROGUE_NODE')

        # Multi-branch planned node: waits 3 tries before falling back at try 4
        task.tap_point.reset_mock()
        task.route_plan = [[{'kind': 'event', 'choices': ['battle', 'event']}]]
        for tries, tapped in ((1, False), (2, False), (3, False), (4, True)):
            task.node_tries = tries
            self.assertEqual(task.rogue_map_fallback(), tapped)
        task.tap_point.assert_called_once_with(*rogue.NODE_FALLBACK, name='ROGUE_NODE')

    def test_dream_notice_ticks_hide_box_before_confirm(self):
        normal = cv2.cvtColor(cv2.imread(assets.ROGUE_DREAM_NOTICE.file), cv2.COLOR_BGR2RGB)
        task = ChaoszeroRogue.__new__(ChaoszeroRogue)
        task.interval_timer = {}
        task.tap_point = Mock()
        task.device = Mock(image=normal.copy(), has_cached_image=True)
        press = Mock()
        press.reached.return_value = True

        # Unchecked white checkbox present: ticks 一週內不再顯示 before clicking confirm
        self.assertTrue(task.rogue_handle_dream_notice(press))
        task.tap_point.assert_called_once_with(*rogue_entry.DREAM_HIDE_POINT, name='ROGUE_DREAM_HIDE')
        task.device.click.assert_not_called()

        # Checked (orange box): closes with ROGUE_DREAM_OK
        task.tap_point.reset_mock()
        task.device.click.reset_mock()
        x1, y1, x2, y2 = rogue_entry.DREAM_HIDE_BOX
        task.device.image[y1:y2, x1:x2] = (239, 130, 50)
        self.assertTrue(task.rogue_handle_dream_notice(press))
        task.tap_point.assert_not_called()
        task.device.click.assert_called_once_with(assets.ROGUE_DREAM_OK)

        # Forced-trauma notice (no checkbox at all): confirms directly without tapping blank space
        task.tap_point.reset_mock()
        task.device.click.reset_mock()
        task.device.image = capture('dream_notice_trauma.png')
        self.assertTrue(task.rogue_handle_dream_notice(press))
        task.tap_point.assert_not_called()
        task.device.click.assert_called_once_with(assets.ROGUE_DREAM_OK)

    def test_dialog_confirm_ticks_hide_checkbox_once_before_confirming(self):
        for confirm_y in (454, 481, 488):
            frame = np.zeros((720, 1280, 3), dtype=np.uint8)
            # Orange confirm button + grey 23x24 checkbox 71px above it
            frame[confirm_y - 25:confirm_y + 25, 680:1010] = (239, 130, 50)
            frame[confirm_y - 83:confirm_y - 59, 529:552] = (192, 192, 192)
            task = ChaoszeroRogue.__new__(ChaoszeroRogue)
            task.device = SimpleNamespace(image=frame)
            task.tap_point = Mock()
            pt = task.rogue_dialog_point()
            self.assertIsNotNone(pt)
            # First call checks the checkbox without confirming
            self.assertFalse(task.rogue_confirm_dialog(pt))
            cx, cy = task.tap_point.call_args[0]
            self.assertAlmostEqual(cx, 540, delta=2)
            self.assertAlmostEqual(cy, pt[1] - 71, delta=2)
            self.assertEqual(task.tap_point.call_args[1]['name'], 'ROGUE_DIALOG_HIDE')
            # Second call confirms at pt even if checkbox box stays grey (anti-toggle guard)
            task.tap_point.reset_mock()
            self.assertTrue(task.rogue_confirm_dialog(pt))
            task.tap_point.assert_called_once_with(pt[0], pt[1], name='ROGUE_DIALOG')

        # Tall white dialog (e.g. 治療中心「消除記憶」 at y=478..534, center ~504)
        cure_dlg = np.zeros((720, 1280, 3), dtype=np.uint8)
        cure_dlg[478:534, 649:1038] = (239, 130, 50)
        cure_task = ChaoszeroRogue.__new__(ChaoszeroRogue)
        cure_task.device = SimpleNamespace(image=cure_dlg)
        self.assertEqual(cure_task.rogue_dialog_point(), (843, 505))

        # Fixture dialogs without checkboxes confirm immediately
        for fixture in (
            'rogue_equipment_refresh_confirm.png',
            'rogue_equipment_salvage_confirm.png',
            'rogue_equipment_spark_limit_confirm.png',
        ):
            task = ChaoszeroRogue.__new__(ChaoszeroRogue)
            task.device = SimpleNamespace(image=capture(fixture))
            task.tap_point = Mock()
            pt = task.rogue_dialog_point()
            self.assertIsNotNone(pt, fixture)
            self.assertIsNone(task.rogue_dialog_hide_point(pt), fixture)
            self.assertTrue(task.rogue_confirm_dialog(pt))
            task.tap_point.assert_called_once_with(pt[0], pt[1], name='ROGUE_DIALOG')

        # Tall white dialog (e.g. 治療中心「消除記憶」 at y=478..534, center ~504)
        cure_dlg = np.zeros((720, 1280, 3), dtype=np.uint8)
        cure_dlg[478:534, 649:1038] = (239, 130, 50)
        cure_task = ChaoszeroRogue.__new__(ChaoszeroRogue)
        cure_task.device = SimpleNamespace(image=cure_dlg)
        self.assertEqual(cure_task.rogue_dialog_point(), (843, 505))

    def test_route_rejects_dimmed_nodes_plans_small_maps_and_resolves_unique_kind(self):
        image = capture('rogue_route_glowing_preview.png')
        # Simulate dimmed unreachable rest (dark orange V<=115) & elite (dark purple V<=115) in col 1.
        cv2.rectangle(image, (305, 130), (380, 180), (110, 62, 24), -1)
        cv2.rectangle(image, (305, 240), (380, 290), (85, 42, 112), -1)
        nodes = route.read_nodes(image)
        tier0 = [n for n in nodes if n.tier == 0]
        self.assertEqual(len(tier0), 3)

        # Edge check preserves real diagonal t4(476)->t5(584) and rejects absent diagonal t4(584)->t5(476).
        opening = capture('rogue_route_opening.png')
        op_nodes = route.read_nodes(opening)
        op_edges = set(route.read_edges(opening, op_nodes))
        t4_mid = min(range(len(op_nodes)), key=lambda i: abs(op_nodes[i].x - 997) + abs(op_nodes[i].y - 476))
        t4_bot = min(range(len(op_nodes)), key=lambda i: abs(op_nodes[i].x - 997) + abs(op_nodes[i].y - 584))
        t5_elite = min(range(len(op_nodes)), key=lambda i: abs(op_nodes[i].x - 1161) + abs(op_nodes[i].y - 476))
        t5_bot = min(range(len(op_nodes)), key=lambda i: abs(op_nodes[i].x - 1161) + abs(op_nodes[i].y - 584))
        self.assertIn((t4_mid, t5_bot), op_edges)
        self.assertNotIn((t4_bot, t5_elite), op_edges)

        # Small 2-node (1-edge) and 1-tier (0-edge) Floor 3 maps still produce valid plans.
        n0 = route.RouteNode(340, 370, route.KIND_EVENT)
        n1 = route.RouteNode(504, 370, route.KIND_REST)
        n0.tier, n1.tier = 0, 1
        two_plan = route.plan([n0, n1], style=route.ROUTE_EVENT, edges=[(0, 1)])
        self.assertEqual([e[0]['kind'] for e in two_plan], ['event', 'rest'])
        single_plan = route.plan([n0], style=route.ROUTE_EVENT, edges=[])
        self.assertEqual([e[0]['kind'] for e in single_plan], ['event'])

        # Unambiguous unique kind resolves when an extra branch differs, while ambiguous copies stay None.
        rest_card = route.RouteCard(970, 114, route.KIND_REST, 60, 100)
        ev_card = route.RouteCard(1150, 312, route.KIND_EVENT, 60, 100)
        unique_entry = {'kind': route.KIND_REST, 'choices': [route.KIND_REST, route.KIND_EVENT, route.KIND_EVENT],
                        'choice_index': 0}
        self.assertIs(route.planned_card([rest_card, ev_card], unique_entry), rest_card)
        ambig_entry = {'kind': route.KIND_REST, 'choices': [route.KIND_REST, route.KIND_REST, route.KIND_EVENT],
                       'choice_index': 0}
        self.assertIsNone(route.planned_card([rest_card, ev_card], ambig_entry))

        # Platform glow bordering an orange rest card (308x247 merged) is opened away cleanly.
        glow = np.zeros((720, 1280, 3), dtype=np.uint8)
        glow[255:371, 1129:1175] = (230, 145, 50)
        glow[340:344, 860:1150] = (230, 145, 50)
        glow[340:470, 860:864] = (230, 145, 50)
        glow_cards = route.read_cards(glow)
        self.assertEqual([(c.kind, c.x, c.y) for c in glow_cards], [('rest', 1152, 312)])

        # Mismatch dump safely saves 2d/3d frames without KeyError on log_retention.
        with TemporaryDirectory() as folder:
            dump_task = ChaoszeroRogue.__new__(ChaoszeroRogue)
            dump_task.device = SimpleNamespace(image=glow)
            dump_task.route_last_preview = glow
            with patch.object(rogue, 'prune_diagnostics') as mock_prune:
                dump_task.rogue_dump_route_mismatch()
                mock_prune.assert_called_once()
            # Also call real prune_diagnostics on 'route' directly.
            rogue.prune_diagnostics(folder, 'route')

    def test_grid_recovers_top_left_event_under_cyan_highlight_strip(self):
        image = capture('rogue_route_glowing_preview.png')
        # Add a bright cyan event diamond at top-left (341, 152) merged into a vertical cyan highlight band,
        # plus a white connector from the pin (178, 473) -> (341, 152), mimicking live 041606/043751/233439.
        cv2.rectangle(image, (285, 92), (398, 225), (28, 128, 155), -1)
        diamond = np.array([[341, 130], [385, 152], [341, 174], [297, 152]], dtype=np.int32)
        cv2.fillConvexPoly(image, diamond, (42, 195, 225))
        cv2.putText(image, '?', (333, 162), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (245, 245, 245), 3)
        cv2.line(image, (178 + route.EDGE_TIP_X, 473 + route.EDGE_TIP_Y),
                 (341 - route.EDGE_TIP_X, 152 + route.EDGE_TIP_Y), (235, 235, 235), 2)

        nodes = route.read_nodes(image)
        tier0 = sorted((n for n in nodes if n.tier == 0), key=lambda n: n.y)
        self.assertEqual([(n.x, n.y, n.kind) for n in tier0], [
            (341, 152, route.KIND_EVENT),
            (341, 368, route.KIND_EVENT),
            (341, 476, route.KIND_ELITE),
            (341, 584, route.KIND_EVENT),
        ])

    def test_read_cards_distinguishes_beacon_from_rest_and_clipped_top_cards(self):
        rest_tpl = cv2.cvtColor(cv2.imread(route.ICON_REST_FILE), cv2.COLOR_BGR2RGB)
        beacon_tpl = cv2.cvtColor(cv2.imread(route.ICON_BEACON_FILE), cv2.COLOR_BGR2RGB)
        canvas = np.zeros((720, 1280, 3), dtype=np.uint8)

        # Clipped top-slot beacon card (y1=82..159 -> h=77) and full-height rest card at right slot.
        # Paint only bright icon pixels onto solid orange so the card area stays above CARD_AREA_MIN.
        canvas[82:159, 948:993] = (220, 125, 45)
        bmask = beacon_tpl > 165
        canvas[98:142, 949:993][bmask] = beacon_tpl[bmask]
        canvas[255:371, 1129:1175] = (220, 125, 45)
        rmask = rest_tpl > 165
        canvas[291:335, 1130:1174][rmask] = rest_tpl[rmask]

        cards = route.read_cards(canvas)
        self.assertEqual(
            [(c.kind, c.x) for c in sorted(cards, key=lambda c: c.y)],
            [(route.KIND_BEACON, 970), (route.KIND_REST, 1152)],
        )

    def test_route_mismatch_rereads_once_per_step_then_falls_back(self):
        task = ChaoszeroRogue.__new__(ChaoszeroRogue)
        task.device = SimpleNamespace(image=np.zeros((720, 1280, 3), dtype=np.uint8))
        task.core_started = False
        task.route_step = 3
        task.plan_index = 0
        task.route_reads = 1
        task.route_mismatch = None
        task.route_reread_step = None
        task.route_plan = [[{'kind': route.KIND_EVENT, 'choices': [route.KIND_EVENT, route.KIND_EVENT],
                             'choice_index': 0}]]
        task.rogue_dump_route_mismatch = Mock()
        task.rogue_route_style = Mock(return_value=route.ROUTE_EVENT)
        task.rogue_route_state = Mock(return_value={})

        live = [
            route.RouteCard(971, 115, route.KIND_REST, 46, 116),
            route.RouteCard(1152, 311, route.KIND_BATTLE, 46, 116),
        ]

        # First sight records mismatch for 1-frame debounce.
        self.assertEqual(task.rogue_route_choose_card(live), (None, True))
        task.rogue_dump_route_mismatch.assert_not_called()

        # Second sight confirms mismatch, triggers ONE re-read for (core_started=False, route_step=3).
        self.assertEqual(task.rogue_route_choose_card(live), (None, True))
        task.rogue_dump_route_mismatch.assert_called_once()
        self.assertIsNone(task.route_plan)
        self.assertEqual(task.route_reread_step, (False, 3))

        # Suppose re-reading still produced a mismatched plan on the same step with route_reads < ROUTE_READS:
        # must NOT discard & re-read a second time in place — should fall back to best_card.
        task.route_plan = [[{'kind': route.KIND_EVENT, 'choices': [route.KIND_EVENT], 'choice_index': 0}]]
        self.assertEqual(task.rogue_route_choose_card(live), (None, True))  # 1-frame debounce
        chosen, reread = task.rogue_route_choose_card(live)
        self.assertFalse(reread)
        self.assertIs(chosen, live[0])
        self.assertIsNone(task.route_plan)

    def test_boss_platform_without_cards_does_not_open_2d_route_preview(self):
        # 1. Facing BOSS on 3D map (read_cards == []): skips 2D preview and taps NODE_FALLBACK.
        task = ChaoszeroRogue.__new__(ChaoszeroRogue)
        task.config = SimpleNamespace(
            ChaoszeroRogue=SimpleNamespace(
                RogueCure=False,
                RogueSave=False,
                RogueAvoidElite=True,
                RogueMeditate=False,
            ),
        )
        blank = np.zeros((720, 1280, 3), dtype=np.uint8)
        task.device = Mock(image=blank, click_record=[])
        task.loop = Mock(return_value=range(3))
        task.tap_point = Mock()
        task.rogue_state_load = lambda key, default: default
        task.rogue_stuck_check = Mock(return_value=False)
        task.rogue_outside_appear = Mock(return_value=False)
        task.rogue_route_confirm_move = Mock(return_value=False)
        task.rogue_cook_reset_visit = Mock()
        task.rogue_spark_confirm = Mock()
        task.rogue_spark_restart_on_core_map = Mock(return_value=False)
        task.rogue_update_credits = Mock()
        task.rogue_route_plan = Mock(side_effect=AssertionError('Should not open 2D map before boss'))
        for name in (
            'rogue_handle_save_prompt', 'rogue_handle_cook_save_materials', 'rogue_handle_equip',
            'rogue_handle_cook_upgrade', 'rogue_handle_cook_gather', 'rogue_handle_cook_dispatch',
            'rogue_handle_cook_recipe_modal', 'rogue_handle_cook_modal', 'rogue_handle_cook_dish_pick',
            'rogue_handle_battle_settings', 'rogue_handle_battle_auto', 'rogue_handle_card_select',
            'rogue_handle_event_option', 'rogue_handle_rest_area', 'rogue_handle_copy_card',
            'rogue_handle_remove_card', 'rogue_handle_meditate', 'rogue_handle_memory_choose',
            'rogue_handle_sculpt', 'rogue_handle_herald', 'rogue_handle_flash',
            'rogue_handle_god_card', 'rogue_handle_fate', 'rogue_handle_dice',
            'rogue_handle_treasure', 'rogue_handle_story', 'rogue_handle_shop',
            'rogue_popup_appear', 'rogue_dialog_point', 'rogue_reward_appear',
            'rogue_primary_point', 'rogue_prompt_appear', 'rogue_map_preview_appear',
            'rogue_battle_appear', 'rogue_rest_appear', 'rogue_copy_appear',
            'rogue_remove_appear', 'rogue_choice_appear', 'rogue_story_appear',
            'rogue_herald_appear', 'rogue_option_points', 'rogue_equip_appear',
            'rogue_beacon_stage', 'rogue_beacon_transition', 'rogue_engrave_stage',
            'rogue_spark_appear', 'rogue_dice_appear', 'rogue_dice_result_appear',
            'rogue_treasure_card_appear', 'rogue_card_reward_appear', 'rogue_flash_appear',
            'rogue_god_appear', 'rogue_settlement_point', 'rogue_loot_appear',
            'rogue_loading_appear', 'rogue_confirm_point', 'rogue_handle_dream_notice',
            'appear',
        ):
            if hasattr(task, name):
                setattr(task, name, Mock(return_value=False))
        task.rogue_map_appear = Mock(return_value=True)
        task.rogue_primary_point = Mock(return_value=None)
        task.rogue_dialog_point = Mock(return_value=None)
        task.rogue_confirm_point = Mock(return_value=None)
        task.rogue_settlement_point = Mock(return_value=None)
        task.rogue_option_points = Mock(return_value=[])
        task.rogue_beacon_stage = Mock(return_value=0)
        task.rogue_engrave_stage = Mock(return_value=0)

        real_timer = rogue.Timer
        with patch.object(
                rogue, 'Timer',
                side_effect=lambda limit, count=0: (
                    real_timer(0, count=0) if limit == 1.2 else real_timer(limit, count=count)
                )), \
                patch.object(route, 'read_cards', return_value=[]):
            task.rogue_run()

        task.rogue_route_plan.assert_not_called()
        task.tap_point.assert_called_once_with(*rogue.NODE_FALLBACK, name='ROGUE_NODE')

        # 2. If 2D preview IS opened and pin was rendered with 0 nodes ahead, stop retrying immediately.
        for pin_x, expected_retry in ((178, rogue.ROUTE_RETRY), (None, 1)):
            with self.subTest(pin_x=pin_x):
                plan_task = ChaoszeroRogue.__new__(ChaoszeroRogue)
                plan_task.device = Mock(image=blank)
                plan_task.route_retry = 1
                plan_task.rogue_map_preview_appear = Mock(return_value=True)
                plan_task.tap_point = Mock()
                plan_task.wait_until_disappear = Mock(return_value=True)
                plan_task.rogue_route_style = Mock(return_value=route.ROUTE_EVENT)
                plan_task.rogue_route_state = Mock(return_value={})
                def fake_read_nodes(_img, px=pin_x):
                    route.LAST_PIN_X = px
                    return []
                with patch.object(route, 'read_nodes', side_effect=fake_read_nodes):
                    self.assertFalse(plan_task.rogue_route_plan())
                self.assertEqual(plan_task.route_retry, expected_retry)

    def test_rogue_quit_treats_crash_page_before_clicking_purple_next(self):
        for cure_enabled in (True, False):
            with self.subTest(cure_enabled=cure_enabled):
                step = {'i': 0}
                events = []
                task = ChaoszeroRogue.__new__(ChaoszeroRogue)
                task.config = SimpleNamespace(ChaoszeroRogue=SimpleNamespace(RogueCure=cure_enabled))
                task.interval_timer = {}
                task.device = Mock(image=np.zeros((720, 1280, 3), dtype=np.uint8), has_cached_image=True)
                task.tap_point = Mock(side_effect=lambda *_a, name=None, **_kw: events.append(name))
                task.rogue_crash_handle = Mock(side_effect=lambda: events.append('CURE') or True)
                task.rogue_outside_appear = lambda: step['i'] >= 2
                task.appear = Mock(return_value=False)
                task.rogue_item_appear = Mock(return_value=False)
                task.rogue_handle_dream_notice = Mock(return_value=False)
                task.rogue_dialog_point = Mock(return_value=None)
                task.rogue_crash_appear = lambda: step['i'] == 0
                task.rogue_purple_point = lambda: (1130, 660) if step['i'] < 2 else None
                task.rogue_settlement_page = Mock(return_value='result')
                task.rogue_primary_point = Mock(return_value=None)

                def fake_loop(**_kwargs):
                    for idx in range(3):
                        step['i'] = idx
                        yield None

                task.loop = fake_loop
                real_timer = rogue.Timer
                with patch.object(
                        rogue, 'Timer',
                        side_effect=lambda limit, count=0: (
                            real_timer(0, count=0) if limit == 2 else real_timer(limit, count=count)
                        )):
                    self.assertTrue(task.rogue_quit(discard_saves=True))

                if cure_enabled:
                    task.rogue_crash_handle.assert_called_once()
                    self.assertEqual(events, ['CURE', 'ROGUE_PURPLE'])
                else:
                    task.rogue_crash_handle.assert_not_called()
                    self.assertEqual(events, ['ROGUE_PURPLE', 'ROGUE_PURPLE'])

    def test_rogue_enter_treats_forced_trauma_notice_when_cure_enabled(self):
        trauma = capture('dream_notice_trauma.png')
        in_run = np.zeros((720, 1280, 3), dtype=np.uint8)
        for cure_enabled in (True, False):
            with self.subTest(cure_enabled=cure_enabled):
                frames = [trauma.copy(), in_run]
                task = ChaoszeroRogue.__new__(ChaoszeroRogue)
                task.config = SimpleNamespace(ChaoszeroRogue=SimpleNamespace(RogueCure=cure_enabled))
                task.interval_timer = {}
                task.device = Mock(image=frames[0], has_cached_image=True)
                task.tap_point = Mock()
                task.rogue_enter_team = Mock(return_value=True)
                task.rogue_crash_handle = Mock(return_value=True)
                task.rogue_outside_appear = Mock(return_value=False)
                task.rogue_primary_point = Mock(side_effect=lambda: (1180, 660) if task.device.image is in_run else None)
                for name in (
                    'rogue_story_appear', 'rogue_choice_appear', 'rogue_battle_appear',
                    'rogue_herald_appear', 'rogue_option_points', 'rogue_equip_appear',
                    'rogue_rest_appear', 'rogue_copy_appear', 'rogue_remove_appear',
                    'rogue_season_popup_appear', 'rogue_guide_appear', 'rogue_cooking_appear',
                    'rogue_map_appear',
                ):
                    setattr(task, name, Mock(return_value=False))

                def fake_loop(**_kwargs):
                    for img in frames:
                        task.device.image = img
                        yield img

                task.loop = fake_loop
                real_timer = rogue_entry.Timer
                with patch.object(
                        rogue_entry, 'Timer',
                        side_effect=lambda limit, count=0: (
                            real_timer(0, count=0) if limit == 2 else real_timer(limit, count=count)
                        )):
                    self.assertTrue(task.rogue_enter())

                if cure_enabled:
                    task.rogue_crash_handle.assert_called_once()
                    self.assertEqual(task.rogue_enter_team.call_args_list[-1], call(reselect_world=False))
                    task.device.click.assert_not_called()
                else:
                    task.rogue_crash_handle.assert_not_called()
                    task.device.click.assert_called_once_with(assets.ROGUE_DREAM_OK)

    def test_run_captures_initial_screenshot_when_device_image_is_none(self):
        task = ChaoszeroRogue.__new__(ChaoszeroRogue)
        task.config = SimpleNamespace(
            ChaoszeroRogue=SimpleNamespace(RogueRuns=1, RogueCure=False, RogueLoop=False),
            task_delay=Mock(),
        )
        task.device = Mock(image=None, has_cached_image=False)
        task.device.screenshot.side_effect = lambda: setattr(
            task.device, 'image', np.zeros((720, 1280, 3), dtype=np.uint8)
        )
        task.rogue_outside_appear = Mock(return_value=True)
        task.rogue_enter = Mock(return_value=True)
        task.rogue_state_save = Mock()
        task.rogue_run = Mock()
        task.stopped_by_beacon = False
        task.stopped_by_stuck = False

        task.run()

        task.device.screenshot.assert_called_once_with()
        task.rogue_outside_appear.assert_called()

    def test_run_refreshes_cached_screenshot_on_retry(self):
        call_order = []
        task = ChaoszeroRogue.__new__(ChaoszeroRogue)
        task.config = SimpleNamespace(
            ChaoszeroRogue=SimpleNamespace(RogueRuns=1, RogueCure=False, RogueLoop=False),
            task_delay=Mock(),
        )
        stale_image = np.full((720, 1280, 3), 42, dtype=np.uint8)
        task.device = Mock(image=stale_image, has_cached_image=True)
        task.device.screenshot.side_effect = lambda: call_order.append('screenshot')
        task.rogue_outside_appear = Mock(
            side_effect=lambda: (call_order.append('outside'), True)[1]
        )
        task.rogue_enter = Mock(return_value=True)
        task.rogue_state_save = Mock()
        task.rogue_run = Mock()
        task.stopped_by_beacon = False
        task.stopped_by_stuck = False

        task.run()

        task.device.screenshot.assert_called_once_with()
        self.assertEqual(call_order[0], 'screenshot')
        self.assertEqual(call_order[1], 'outside')

    def test_cure_run_retries_back_until_leaving_consult_and_quit_handles_lingering_cure(self):
        # 1) cure_run() must keep tapping ROGUE_CURE_BACK until rogue_cure_appear() turns False.
        state = {'i': 0}
        cure_task = ChaoszeroRogue.__new__(ChaoszeroRogue)
        cure_task.device = Mock(image=np.zeros((720, 1280, 3), dtype=np.uint8), has_cached_image=True)
        cure_task.interval_timer = {}
        cure_task.tap_point = Mock()
        cure_task.rogue_crash_appear = Mock(return_value=False)
        cure_task.appear = Mock(return_value=False)
        cure_task.rogue_cure_appear = lambda: state['i'] < 2
        cure_task.rogue_cure_none = Mock(return_value=True)

        def fake_loop(**_kwargs):
            for idx in range(3):
                state['i'] = idx
                yield None

        cure_task.loop = fake_loop
        real_timer = rogue.Timer
        with patch('module.chaoszero.rogue.treatment.Timer',
                   side_effect=lambda limit, count=0: (
                       real_timer(0, count=0) if limit == 2 else real_timer(limit, count=count)
                   )):
            self.assertTrue(cure_task.cure_run())
        self.assertEqual(cure_task.tap_point.call_count, 2)
        self.assertTrue(all(c.kwargs.get('name') == 'ROGUE_CURE_BACK' for c in cure_task.tap_point.call_args_list))

        # 2) rogue_quit() taps ROGUE_CURE_BACK if lingering on 諮商紀錄 with nobody waiting.
        qstate = {'i': 0}
        qtask = ChaoszeroRogue.__new__(ChaoszeroRogue)
        qtask.config = SimpleNamespace(ChaoszeroRogue=SimpleNamespace(RogueCure=True))
        qtask.interval_timer = {}
        qtask.device = Mock(image=np.zeros((720, 1280, 3), dtype=np.uint8), has_cached_image=True)
        qtask.tap_point = Mock()
        qtask.rogue_outside_appear = lambda: qstate['i'] >= 1
        qtask.appear = Mock(return_value=False)
        qtask.rogue_item_appear = Mock(return_value=False)
        qtask.rogue_crash_appear = Mock(return_value=False)
        qtask.rogue_cure_appear = lambda: qstate['i'] == 0
        qtask.rogue_cure_none = Mock(return_value=True)
        qtask.rogue_handle_dream_notice = Mock(return_value=False)
        qtask.rogue_dialog_point = Mock(return_value=None)
        qtask.rogue_purple_point = Mock(return_value=None)
        qtask.rogue_primary_point = Mock(return_value=None)

        def fake_qloop(**_kwargs):
            for idx in range(2):
                qstate['i'] = idx
                yield None

        qtask.loop = fake_qloop
        with patch.object(rogue, 'Timer',
                          side_effect=lambda limit, count=0: (
                              real_timer(0, count=0) if limit == 2 else real_timer(limit, count=count)
                          )):
            self.assertTrue(qtask.rogue_quit(discard_saves=True))
        qtask.tap_point.assert_called_once_with(
            rogue.CURE_BACK_POINT[0], rogue.CURE_BACK_POINT[1], name='ROGUE_CURE_BACK'
        )

    def test_planned_card_refuses_ambiguous_same_kind_and_accepts_row_order_sibling(self):
        b1 = route.RouteCard(1152, 311, route.KIND_BATTLE, 46, 113)
        ambig = {'kind': route.KIND_BATTLE, 'choices': [route.KIND_BATTLE, route.KIND_BATTLE], 'choice_index': 0}
        self.assertIsNone(route.planned_card([b1], ambig))

        # When live count matches planned count and target slot matches, tolerate a misclassified sibling.
        e0 = route.RouteCard(971, 115, route.KIND_EVENT, 45, 112)
        e1 = route.RouteCard(1151, 314, route.KIND_EVENT, 45, 112)
        r2 = route.RouteCard(970, 523, route.KIND_REST, 45, 112)
        sibling_entry = {'kind': route.KIND_EVENT, 'choices': [route.KIND_EVENT, route.KIND_EVENT, route.KIND_BEACON],
                         'choice_index': 0}
        self.assertIs(route.planned_card([e0, e1, r2], sibling_entry), e0)

    def test_read_cards_rejects_background_and_monster_blobs_keeps_real_flags(self):
        canvas = np.zeros((720, 1280, 3), dtype=np.uint8)
        # Background cyan truck blob at x=624 (outside CARD_AREA left=910).
        canvas[140:250, 600:650] = (40, 195, 220)
        # Wide purple monster glow blob (w=94 > CARD_WIDTH max=70).
        canvas[490:618, 920:1014] = (140, 70, 210)
        # Low-fill purple blob (w=50, h=110, thin L-shape fill < 0.50).
        canvas[100:210, 940:955] = (140, 70, 210)
        canvas[195:210, 940:990] = (140, 70, 210)
        # Real standing battle flag (46x113 solid red, fill=1.0).
        canvas[255:368, 1129:1175] = (225, 70, 105)
        cards = route.read_cards(canvas)
        self.assertEqual([(c.kind, c.x, c.y) for c in cards], [(route.KIND_BATTLE, 1152, 311)])

    def test_read_pin_detects_right_half_and_scroll_stitch_matches_shift(self):
        preview = cv2.cvtColor(cv2.imread(str(Path(assets.ROGUE_PREVIEW.file))), cv2.COLOR_BGR2RGB)
        # Shift pin to x=750 (past old x=440 cutoff).
        shifted = np.zeros_like(preview)
        dx = 572
        shifted[:, dx:] = preview[:, :-dx]
        pin = route.read_pin(shifted)
        self.assertIsNotNone(pin)
        self.assertAlmostEqual(pin.x, 178 + dx, delta=4)

        # Synthetic 164px horizontal scroll on ROGUE_PREVIEW.png recovers exact shift_x=164.
        scrolled = np.zeros_like(preview)
        scrolled[:, :-164] = preview[:, 164:]
        shift_x, nodes, _edges = route.read_scrolled_screen(preview, scrolled, 178)
        self.assertAlmostEqual(shift_x, 164, delta=2)
        self.assertGreater(len(nodes), 0)
        # Synthetic 656px (4-tier, real ROUTE_SCROLL distance) horizontal scroll is also recovered.
        scrolled_4 = np.zeros_like(preview)
        scrolled_4[:, :-656] = preview[:, 656:]
        shift_4, _nodes_4, _edges_4 = route.read_scrolled_screen(preview, scrolled_4, 178)
        self.assertAlmostEqual(shift_4, 656, delta=2)
        # Unshifted frame returns (0, [], []).
        self.assertEqual(route.read_scrolled_screen(preview, preview, 178), (0, [], []))

    def test_floor2_event_maximization_and_no_elite_detour_for_shop(self):
        def make_node(x, y, kind, tier, row, shop=False):
            n = route.RouteNode(x, y, kind)
            n.tier, n.row, n.shop = tier, row, shop
            return n

        # Branch A: elite -> rest+shop; Branch B: event -> event.
        nodes = [
            make_node(341, 260, route.KIND_ELITE, 0, 0),
            make_node(341, 476, route.KIND_EVENT, 0, 1),
            make_node(505, 260, route.KIND_REST, 1, 0, shop=True),
            make_node(505, 476, route.KIND_EVENT, 1, 1),
        ]
        edges = [(0, 2), (1, 3)]
        for state in (
            {'core': False, 'avoid_elite': True, 'junk': True, 'need_shop': True, 'need_spark': True},
            {'core': True, 'avoid_elite': True, 'junk': True, 'need_shop': True, 'need_spark': True},
            {'core': True, 'avoid_elite': True, 'junk': False, 'need_shop': False, 'need_spark': True},
        ):
            path = route.best_path(nodes, route.ROUTE_EVENT, state, edges)
            self.assertEqual([n.kind for n in path], [route.KIND_EVENT, route.KIND_EVENT])

        # Even on Floor 2 without elite, event strictly beats rest+shop.
        f2_nodes = [
            make_node(341, 260, route.KIND_REST, 0, 0, shop=True),
            make_node(341, 476, route.KIND_EVENT, 0, 1),
        ]
        f2_path = route.best_path(
            f2_nodes, route.ROUTE_EVENT,
            {'core': True, 'avoid_elite': True, 'need_shop': False, 'need_spark': True}, [],
        )
        self.assertEqual([n.kind for n in f2_path], [route.KIND_EVENT])

        # ROUTE_BALANCE also never detours through an avoided elite for a shop.
        bal_path = route.best_path(
            nodes, route.ROUTE_BALANCE,
            {'core': False, 'avoid_elite': True, 'need_shop': True}, edges,
        )
        self.assertEqual([n.kind for n in bal_path], [route.KIND_EVENT, route.KIND_EVENT])

    def test_floor2_junk_removal_boosts_safe_shop_rest_and_reverts_when_clean(self):
        def make_node(x, y, kind, tier, row, shop=False):
            n = route.RouteNode(x, y, kind)
            n.tier = tier
            n.row = row
            n.shop = shop
            return n

        # 1-step safe choice on Floor 2: rest+shop vs event.
        one_step = [
            make_node(341, 260, route.KIND_REST, 0, 0, shop=True),
            make_node(341, 476, route.KIND_EVENT, 0, 1),
        ]
        # With remaining junk cards on Floor 2, safe rest+shop beats event so junk gets cleared.
        junk_state = {
            'core': True, 'avoid_elite': True, 'junk': True,
            'need_shop': True, 'need_spark': True, 'credits': 100,
        }
        self.assertEqual(
            [n.kind for n in route.best_path(one_step, route.ROUTE_EVENT, junk_state, [])],
            [route.KIND_REST],
        )
        # Shop-less rest still loses to event.
        no_shop = [
            make_node(341, 260, route.KIND_REST, 0, 0, shop=False),
            make_node(341, 476, route.KIND_EVENT, 0, 1),
        ]
        self.assertEqual(
            [n.kind for n in route.best_path(no_shop, route.ROUTE_EVENT, junk_state, [])],
            [route.KIND_EVENT],
        )
        # Once junk is cleared, Floor 2 immediately snaps back to pure `?` event hunting.
        clean_state = {
            'core': True, 'avoid_elite': True, 'junk': False,
            'need_shop': False, 'need_spark': True, 'credits': 100,
        }
        self.assertEqual(
            [n.kind for n in route.best_path(one_step, route.ROUTE_EVENT, clean_state, [])],
            [route.KIND_EVENT],
        )
        # 2-step safeguard: elite -> rest+shop STILL loses to event -> event even with junk=True.
        two_step = [
            make_node(341, 260, route.KIND_ELITE, 0, 0),
            make_node(341, 476, route.KIND_EVENT, 0, 1),
            make_node(505, 260, route.KIND_REST, 1, 0, shop=True),
            make_node(505, 476, route.KIND_EVENT, 1, 1),
        ]
        self.assertEqual(
            [n.kind for n in route.best_path(two_step, route.ROUTE_EVENT, junk_state, [(0, 2), (1, 3)])],
            [route.KIND_EVENT, route.KIND_EVENT],
        )


if __name__ == '__main__':
    unittest.main()
