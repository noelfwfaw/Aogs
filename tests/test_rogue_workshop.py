# -*- coding: utf-8 -*-
"""Comprehensive offline and real-screenshot regression tests for Season Workshop."""

from datetime import datetime
import json
import os
from pathlib import Path
from unittest.mock import MagicMock, patch

import cv2
import numpy as np
import pytest

import module.config.server as server

server.server = 'chaoszero'

from module.base.timer import Timer
from module.chaoszero.assets import (
    DIALOG_CONFIRM, ROGUE_CLICK_CLOSE, ROGUE_COOK_BOOKMARK_TITLE,
    ROGUE_COOK_CONFIRM, ROGUE_COOK_TITLE, ROGUE_MODE_ENTRY, ROGUE_SEASON_HUB_S6,
    WORKSHOP_COOK_BTN, WORKSHOP_COOK_LEARN_BTN, WORKSHOP_COOK_RESEARCH_DONE,
    WORKSHOP_COOK_UNLEARNED, WORKSHOP_DISPATCH_BTN, WORKSHOP_DISPATCH_IN_PROGRESS,
    WORKSHOP_DISPATCH_TITLE, WORKSHOP_ENTRY, WORKSHOP_PROGRESS_BTN,
    WORKSHOP_PROGRESS_TITLE, WORKSHOP_TITLE,
)
from module.chaoszero.chaoszero_ui import CHAOSZERO_BACK, ChaoszeroUI
from module.chaoszero.page import page_main
from module.chaoszero.rogue import (
    cooking as rogue_cooking,
    workshop as rogue_workshop,
    workshop_cook as rogue_workshop_cook,
    workshop_missions as wm,
    workshop_state as ws,
)
from module.chaoszero.rogue.entry import LOBBY_SEASON, WORLD_BACK_POINT
from module.chaoszero.rogue.task import ChaoszeroRogue
from module.exception import GameStuckError, RequestHumanTakeover

FIXTURES = os.path.join('dev_tools', 'fixtures', 'chaoszero', 'season_cooking')
NAS_SCREENSHOTS = r'\\192.168.31.192\Screenshots'
_HAS_NAS_SCREENSHOTS = (
    not os.environ.get('CI')
    and os.path.isfile(os.path.join(NAS_SCREENSHOTS, 'MuMu-20270102-135943-540.png'))
)


def _load_fixture(name: str) -> np.ndarray:
    path = os.path.join(FIXTURES, name)
    bgr = cv2.imread(path)
    assert bgr is not None, f'Missing fixture: {path}'
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)


def _load_nas(name: str) -> np.ndarray:
    path = os.path.join(NAS_SCREENSHOTS, name)
    bgr = cv2.imread(path)
    assert bgr is not None, f'Missing NAS screenshot: {path}'
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)


def _blank_frame(rgb=(20, 40, 35)) -> np.ndarray:
    img = np.zeros((720, 1280, 3), dtype=np.uint8)
    img[:, :] = rgb
    return img


def _make_task(
    tmp_path: Path | None = None,
    *,
    world='賽季卡厄思',
    dish1='自動',
    dish2='自動',
    priority='1 > 2 > 3',
    slot1='兩者都要',
    slot2='兩者都要',
    slot3='兩者都要',
    workshop_enable=True,
    workshop_dispatch=True,
    auto_learn=True,
):
    task = ChaoszeroRogue.__new__(ChaoszeroRogue)
    task.config = MagicMock()
    task.config.config_name = None
    task.config.ChaoszeroRogue = MagicMock(
        RogueWorld=world,
        RogueCookingDish1=dish1,
        RogueCookingDish2=dish2,
        RogueCookingPriority=priority,
        RogueCookingSlot1=slot1,
        RogueCookingSlot2=slot2,
        RogueCookingSlot3=slot3,
        RogueWorkshopEnable=workshop_enable,
        RogueWorkshopDispatch=workshop_dispatch,
        RogueCookingAutoLearn=auto_learn,
    )
    task.device = MagicMock()
    task.device.image = _blank_frame()
    task.taps = []
    task.drags = []
    task.tap_point = lambda x, y, name='': task.taps.append((name, int(x), int(y)))
    task.device.drag = lambda p1, p2, **kw: task.drags.append((kw.get('name', ''), p1, p2))
    task.core_started = False
    task.route_step = 0
    task.event_page = None
    task._spark_restarted = False
    if tmp_path is not None:
        task._state_file = str(tmp_path / 'workshop_state.json')
    task.rogue_cook_reset_run()
    return task


class _FakeReader:
    """Deterministic OCR stub keyed by approximate area or callback."""

    def __init__(self, handler):
        self._handler = handler

    def read_name(self, image, area, scale=2, raw=True):
        return self._handler(image, area)


class _ScriptedLoop:
    """Drive `self.loop(...)` deterministically over a sequence of frames/callbacks."""

    def __init__(self, task, frames_or_fn, max_iters=30):
        self.task = task
        self.frames_or_fn = frames_or_fn
        self.max_iters = max_iters
        self.step = 0

    def __call__(self, *args, **kwargs):
        for i in range(self.max_iters):
            self.step = i
            if callable(self.frames_or_fn):
                frame = self.frames_or_fn(i)
            else:
                idx = min(i, len(self.frames_or_fn) - 1)
                frame = self.frames_or_fn[idx]
            if frame is None:
                return
            self.task.device.image = frame
            yield frame


def _paint_cook_frame(
    rows_spec,
    *,
    all_tab=True,
    filter_on=False,
    has_book_counter=True,
    craft_lit=False,
    cost_red=False,
    bottom_aligned=False,
):
    """Synthesize a 1280x720 RGB cooking screen matching visual gates."""
    img = _blank_frame((18, 46, 38))
    # All tab active/inactive
    ax1, ay1, ax2, ay2 = rogue_workshop_cook.COOK_ALL_TAB_AREA
    img[ay1:ay2, ax1:ax2] = (66, 142, 119) if all_tab else (31, 84, 68)
    # Craftable-only filter box
    fx1, fy1, fx2, fy2 = rogue_cooking.COOK_FILTER_BOX_AREA
    img[fy1:fy2, fx1:fx2] = (80, 150, 130) if filter_on else (30, 55, 50)
    # Book currency icon widget
    if has_book_counter:
        bx1, by1, bx2, by2 = rogue_workshop_cook.COOK_BOOK_ICON_AREA
        img[by1:by2, bx1:bx2] = (180, 190, 185)
    # Craft button lit (`COOK_CRAFT_LIT_MEAN = 180.0`)
    if craft_lit:
        cx1, cy1, cx2, cy2 = rogue_cooking.COOK_CRAFT_BTN_AREA
        img[cy1:cy2, cx1:cx2] = (205, 220, 210)
    # Learn cost text color
    lx1, ly1, lx2, ly2 = rogue_workshop_cook.COOK_LEARN_COST_AREA
    if cost_red:
        img[ly1 + 5:ly2 - 5, lx1 + 5:lx2 - 5] = (200, 100, 90)
    else:
        img[ly1 + 5:ly2 - 5, lx1 + 5:lx2 - 5] = (220, 225, 220)

    # Gap bands so detect_cook_row_ys picks top vs bottom alignment cleanly
    ys = wm.COOK_BOTTOM_ROW_YS if bottom_aligned else wm.COOK_TOP_ROW_YS
    for gy in (310, 416, 522) if bottom_aligned else (223, 329, 435):
        img[gy:gy + 6, 60:200, 1] = 160
        img[gy:gy + 6, 200:370, 1] = 40
    for gy in (223, 329, 435) if bottom_aligned else (310, 416, 522):
        img[gy:gy + 6, 60:370] = (18, 46, 38)

    for idx, spec in enumerate(rows_spec[:4]):
        y0 = ys[idx]
        # Card title & icon (make non-blank so is_unknown_dish_row sees a real card)
        img[y0 + 10:y0 + 28, 160:300] = (200, 210, 205)
        img[y0 + 15:y0 + 75, 62:130] = (80, 100, 95)
        img[y0 + 25:y0 + 60, 75:115] = (150, 160, 155)
        if spec.get('selected'):
            sx = rogue_cooking.COOK_ROW_SEL_X
            if spec.get('unknown'):
                # Matches real screenshot 140851: dim sel_g (~65), bright top border (~155)
                img[y0 + 30:y0 + 55, sx:sx + 180] = (45, 66, 60)
                img[y0:y0 + 4, 60:380] = (100, 155, 140)
            else:
                # Selected learned row: real teal interior (R<75 so it never mimics grey-green 研究完成 pill)
                img[y0 + 30:y0 + 55, sx:sx + 180] = (50, 130, 115)
                img[y0:y0 + 4, 60:380] = (140, 200, 180)
        if spec.get('research_done'):
            px1, px2 = wm.RESEARCH_PILL_X
            py1, py2 = y0 + wm.RESEARCH_PILL_Y_OFFSET[0], y0 + wm.RESEARCH_PILL_Y_OFFSET[1]
            img[py1:py2, px1:px2] = (98, 122, 98)
        if not spec.get('unknown'):
            # Learned card has bright craftable count line
            cx1, cx2 = wm.CRAFTABLE_LINE_X
            cy1, cy2 = y0 + wm.CRAFTABLE_LINE_Y_OFFSET[0], y0 + wm.CRAFTABLE_LINE_Y_OFFSET[1]
            img[cy1 + 4:cy2 - 4, cx1 + 4:cx1 + 80] = (190, 200, 195)
    return img


# =====================================================================
# 1. workshop_state.py
# =====================================================================


class TestWorkshopState:
    def test_state_path_derivation(self):
        cfg = MagicMock(config_name='aogs.db')
        assert ws.workshop_state_path(cfg).replace('\\', '/') == 'config/state/chaoszero_workshop_aogs.json'
        cfg_none = MagicMock(config_name=None)
        assert ws.workshop_state_path(cfg_none).replace('\\', '/') == 'config/state/chaoszero_workshop_default.json'
        cfg_path = MagicMock(config_name='config/my_inst.db')
        assert ws.workshop_state_path(cfg_path).replace('\\', '/') == 'config/state/chaoszero_workshop_my_inst.json'

    def test_atomic_roundtrip_and_corrupt_recovery(self, tmp_path):
        path = str(tmp_path / 'sub' / 'state.json')
        # Missing file -> default state
        assert ws.load_workshop_state(path)['dispatch_day'] == ''
        assert ws.get_mission_dishes(path) == []

        ws.save_workshop_state(path, {
            'dispatch_day': '2027-01-02',
            'mission_dishes': [
                {'dish': '杜拉漢角跳牆', 'remaining': 4},
                {'dish': '杜拉漢角跳牆', 'remaining': 2},  # dedup keeps max
                {'dish': '無效料理', 'remaining': 0},
                {'dish': '', 'remaining': 3},
            ],
            'workshop_cook_remaining': 10,
        })
        loaded = ws.load_workshop_state(path)
        assert loaded['dispatch_day'] == '2027-01-02'
        assert loaded['mission_dishes'] == [{'dish': '杜拉漢角跳牆', 'remaining': 4}]
        assert loaded['workshop_cook_remaining'] == 10
        assert loaded['updated_at']

        # Corrupt JSON recovers cleanly
        Path(path).write_text('{bad json', encoding='utf-8')
        assert ws.load_workshop_state(path)['mission_dishes'] == []

    def test_dispatch_0200_reset_boundary(self, tmp_path):
        path = str(tmp_path / 'state.json')
        # Simulate 01:59 vs 02:00:01 boundary using get_server_last_update('02:00')
        with patch('module.config.utils.datetime') as mock_dt:
            mock_dt.now.return_value = datetime(2027, 1, 2, 1, 59, 0)
            mock_dt.side_effect = lambda *a, **k: datetime(*a, **k)
            day_before = ws.workshop_dispatch_day('02:00')
            mock_dt.now.return_value = datetime(2027, 1, 2, 2, 0, 1)
            day_after = ws.workshop_dispatch_day('02:00')
        assert day_before == '2027-01-01'
        assert day_after == '2027-01-02'

        assert ws.should_check_dispatch(path, today=day_before) is True
        ws.mark_dispatch_done(path, today=day_before)
        assert ws.should_check_dispatch(path, today=day_before) is False
        # After 02:00 reset, needs checking again
        assert ws.should_check_dispatch(path, today=day_after) is True

    def test_set_and_decrement_mission_dishes_preserves_dispatch_day(self, tmp_path):
        path = str(tmp_path / 'state.json')
        ws.mark_dispatch_done(path, today='2027-01-02')
        ws.set_mission_dishes(
            path,
            [{'dish': '凱福克斯漢堡排', 'remaining': 1}, {'dish': '杜拉漢角跳牆', 'remaining': 3}],
            workshop_cook_remaining=7,
        )
        assert ws.load_workshop_state(path)['dispatch_day'] == '2027-01-02'
        assert ws.load_workshop_state(path)['workshop_cook_remaining'] == 7

        rem = ws.decrement_mission_dish(path, '凱福克斯漢堡排', 1)
        assert rem == [{'dish': '杜拉漢角跳牆', 'remaining': 3}]
        rem = ws.decrement_mission_dish(path, '杜拉漢角跳牆', 2)
        assert rem == [{'dish': '杜拉漢角跳牆', 'remaining': 1}]
        rem = ws.decrement_mission_dish(path, '杜拉漢角跳牆', 5)
        assert rem == []
        assert ws.load_workshop_state(path)['dispatch_day'] == '2027-01-02'


# =====================================================================
# 2. workshop_missions.py
# =====================================================================


class TestWorkshopMissions:
    def test_parse_mission_progress_variants(self):
        assert wm.parse_mission_progress('5/15', 15) == (5, 15)
        assert wm.parse_mission_progress('0/ 1', 1) == (0, 1)
        assert wm.parse_mission_progress('5/75', 5) == (5, 5)
        assert wm.parse_mission_progress('272', 2) == (2, 2)
        assert wm.parse_mission_progress('4007400', 400) == (400, 400)
        assert wm.parse_mission_progress('300/ 30', 300) == (300, 300)
        assert wm.parse_mission_progress('3／10', 10) == (3, 10)
        assert wm.parse_mission_progress('', 10) == (0, 10)
        assert wm.parse_mission_progress('garbage', 0) == (0, 0)

    def test_parse_mission_rows_all_lv01_to_lv04_variants(self):
        m_wc = wm.parse_mission_row('在工坊烹+15次', '5/15', status='incomplete')
        assert m_wc.kind == 'workshop_cook' and m_wc.remaining == 10

        m_wc2 = wm.parse_mission_row('在工坊烹餌5次', '5/75', status='claimed')
        assert m_wc2.kind == 'workshop_cook' and m_wc2.remaining == 0

        m_rc = wm.parse_mission_row('在卡厄思烹飪15次', '3/15', status='incomplete')
        assert m_rc.kind == 'rogue_cook' and m_rc.remaining == 12

        m_rp = wm.parse_mission_row('獲得研究資料600', '580/ 600', status='incomplete')
        assert m_rp.kind == 'research_points' and m_rp.remaining == 20

        m_single = wm.parse_mission_row('製作凱福克斯演電排1次', '0/ 1', status='incomplete')
        assert m_single.kind == 'craft_dish' and m_single.dishes == ('凱福克斯漢堡排',) and m_single.remaining == 1

        m_combo = wm.parse_mission_row('製作播種之三明治、暗星式早餐合計5次', '2/5', status='incomplete')
        assert m_combo.kind == 'craft_dish'
        assert m_combo.dishes == ('播種之籽三明治', '暗星式早午餐')
        assert m_combo.remaining == 3

        m_unlock = wm.parse_mission_row('解鎖料理一播種之料沙拉、火斯場布丁', '1/2', status='incomplete')
        assert m_unlock.kind == 'unlock_dish'
        assert m_unlock.dishes == ('播種之籽沙拉', '火蜥蜴布丁')
        assert m_unlock.remaining == 1

    def test_build_workshop_plan_dedup_and_passive_exclusion(self):
        rows = [
            wm.parse_mission_row('獲得研究資料600', '580/600', status='incomplete', row_index=0),
            wm.parse_mission_row('在卡厄思烹飪15次', '2/15', status='incomplete', row_index=1),
            wm.parse_mission_row('在工坊烹+15次', '5/15', status='incomplete', row_index=2),
            wm.parse_mission_row('製作凱福克斯演電排1次', '0/1', status='incomplete', row_index=3),
            # Overlapping scroll duplicate with same/higher progress
            wm.parse_mission_row('在工坊烹+15次', '6/15', status='incomplete', row_index=2),
            wm.parse_mission_row('製作播種之三明治、暗星式早餐合計5次', '3/5', status='incomplete', row_index=4),
            wm.parse_mission_row('製作清蒸百威菌5次', '5/5', status='claimed', row_index=5),
            wm.parse_mission_row('解鎖料理一火斯場布丁', '0/1', status='incomplete', row_index=6),
        ]
        plan = wm.build_workshop_plan(rows)
        assert plan.workshop_cook_remaining == 9
        assert plan.mission_dishes == [
            {'dish': '凱福克斯漢堡排', 'remaining': 1},
            {'dish': '播種之籽三明治', 'remaining': 2},
            {'dish': '暗星式早午餐', 'remaining': 2},
        ]
        assert plan.unlock_dishes == ['火蜥蜴布丁']
        assert plan.claimable_rows == []

    def test_select_workshop_cook_dish_priority(self):
        rows = [
            {'idx': 0, 'dish': '杜拉漢角跳牆', 'count': 3, 'unknown': False, 'research_done': True},
            {'idx': 1, 'dish': '火蜥蜴布丁', 'count': 2, 'unknown': False, 'research_done': False},
            {'idx': 2, 'dish': '凱福克斯漢堡排', 'count': 1, 'unknown': False, 'research_done': False},
            {'idx': 3, 'dish': '甲蟲拌飯', 'count': 5, 'unknown': True, 'research_done': False},
        ]
        # Prefer unresearched + mission dish over unresearched non-mission & researched mission
        pick = wm.select_workshop_cook_dish(rows, mission_dishes=['杜拉漢角跳牆', '凱福克斯漢堡排'])
        assert pick['dish'] == '凱福克斯漢堡排'

        # Unresearched non-mission STILL beats researched mission!
        pick2 = wm.select_workshop_cook_dish(rows, mission_dishes=['杜拉漢角跳牆'])
        assert pick2['dish'] == '火蜥蜴布丁'

        # Fallback to researched craftable when all craftable are researched
        only_researched = [
            {'idx': 0, 'dish': '播種之籽沙拉', 'count': 3, 'unknown': False, 'research_done': True},
            {'idx': 1, 'dish': '杜拉漢角跳牆', 'count': 2, 'unknown': False, 'research_done': True},
        ]
        pick3 = wm.select_workshop_cook_dish(only_researched, mission_dishes=['杜拉漢角跳牆'])
        assert pick3['dish'] == '杜拉漢角跳牆'

        # Empty when no craftable learned rows
        assert wm.select_workshop_cook_dish([
            {'idx': 0, 'dish': '火蜥蜴布丁', 'count': 0, 'unknown': False, 'research_done': False},
            {'idx': 1, 'dish': '甲蟲拌飯', 'count': 2, 'unknown': True, 'research_done': False},
        ]) is None

    def test_classify_milestone_and_mission_row_status(self):
        img = _blank_frame((20, 95, 80))
        assert wm.classify_milestone_button(img, '完成') == 'done'
        assert wm.classify_milestone_button(img, '進行中') == 'in_progress'
        assert wm.classify_milestone_button(img, '領取獎勵') == 'claimable'

        # Warm orange milestone highlight without text -> claimable
        img_warm = _blank_frame((20, 95, 80))
        x1, y1, x2, y2 = wm.PROGRESS_MILESTONE_BTN_AREA
        img_warm[y1:y2, x1:x2] = (230, 140, 40)
        assert wm.classify_milestone_button(img_warm, '') == 'claimable'

        # Mission row status: claimed (dark) vs incomplete (current < target) vs claimable (warm)
        dark = _blank_frame((25, 55, 50))
        assert wm.classify_mission_row_status(dark, 94, 5, 5) == 'claimed'

        teal = _blank_frame((35, 100, 88))
        teal[110:170, 1150:1220] = (200, 210, 200)
        assert wm.classify_mission_row_status(teal, 94, 3, 10) == 'incomplete'

        claimable = _blank_frame((35, 100, 88))
        claimable[110:170, 1150:1220] = (235, 140, 45)
        assert wm.classify_mission_row_status(claimable, 94, 10, 10) == 'claimable'


# =====================================================================
# 3. cooking.py integration with Workshop missions
# =====================================================================


class TestCookingWorkshopIntegration:
    def test_dish_catalog_and_mission_override_targets_and_needed(self, tmp_path):
        catalog = rogue_cooking.load_dish_catalog()
        assert len(catalog) == 15
        assert all('name' in item and 'category' in item for item in catalog)

        state_path = str(tmp_path / 'ws.json')
        ws.set_mission_dishes(state_path, [{'dish': '凱福克斯漢堡排', 'remaining': 2}])

        with patch('module.chaoszero.rogue.cooking.workshop_state_path', return_value=state_path):
            # 1) 1 mission dish + user Dish1/Dish2 -> mission dish first, user Dish1 fills slot 2
            task = _make_task(dish1='暗星式早午餐', dish2='播種之籽三明治')
            assert task.rogue_cooking_targets() == ['凱福克斯漢堡排', '暗星式早午餐']
            assert task.rogue_cooking_needed_dishes()[0] == '凱福克斯漢堡排'
            # User SQLite config values untouched!
            assert task.config.ChaoszeroRogue.RogueCookingDish1 == '暗星式早午餐'
            assert task.config.ChaoszeroRogue.RogueCookingDish2 == '播種之籽三明治'

            # 2) All slots 不要 -> mission dish STILL overrides targets, needed, and any_wanted!
            task_none = _make_task(
                dish1='暗星式早午餐', dish2='播種之籽三明治',
                slot1='不要', slot2='不要', slot3='不要',
            )
            assert task_none.rogue_cooking_any_slot_wanted() is False
            assert task_none.rogue_cooking_any_wanted() is True
            assert task_none.rogue_cooking_targets() == ['凱福克斯漢堡排']
            assert task_none.rogue_cooking_needed_dishes() == ['凱福克斯漢堡排']
            task_none.device.image = _load_fixture('rest_before.jpg')
            assert task_none.rogue_visit_rest_cook(Timer(0, count=0)) is True

            # 3) All wanted slots already Mythic -> mission dish STILL bypasses Mythic stop!
            task_mythic = _make_task(
                dish1='暗星式早午餐', dish2='無',
                slot1='料理1', slot2='不要', slot3='不要',
            )
            task_mythic.cook_slot_dishes[1]['暗星式早午餐'] = rogue_cooking.RARITY_MYTHIC
            assert task_mythic.rogue_cooking_needed_dishes() == ['凱福克斯漢堡排']
            task_mythic.device.image = _load_fixture('rest_before.jpg')
            assert task_mythic.rogue_visit_rest_cook(Timer(0, count=0)) is True

            # 4) RogueWorkshopEnable=False ignores persisted mission dishes
            task_off = _make_task(
                dish1='暗星式早午餐', dish2='無',
                slot1='不要', slot2='不要', slot3='不要',
                workshop_enable=False,
            )
            assert task_off.rogue_cooking_targets() == []
            assert task_off.rogue_cooking_any_wanted() is False

            # 5) Clearing missions restores user config cleanly
            ws.set_mission_dishes(state_path, [])
            assert task.rogue_cooking_targets() == ['暗星式早午餐', '播種之籽三明治']
            assert task_none.rogue_cooking_any_wanted() is False

    def test_assign_deck_protection_and_verified_craft_decrement(self, tmp_path):
        state_path = str(tmp_path / 'ws.json')
        ws.set_mission_dishes(state_path, [{'dish': '播種之籽三明治', 'remaining': 2}])
        press = Timer(0, count=0)

        with patch('module.chaoszero.rogue.cooking.workshop_state_path', return_value=state_path):
            # Slot 1 only wants Dish1 (暗星式早午餐); Slot 2/3 are 不要.
            # Workshop mission wants 播種之籽三明治!
            task = _make_task(
                dish1='暗星式早午餐', dish2='無',
                slot1='料理1', slot2='不要', slot3='不要',
                auto_learn=False,
            )
            task.cook_filter_toggled = True
            # Craftable fixture has row 1 = 播種之籽三明治 (selected, lit, count=1)
            task.device.image = _load_fixture('cook_craftable.jpg')
            assert task.handle_rogue_cook_page(press) is True
            assert task.taps[-1] == ('ROGUE_COOK_CRAFT', *rogue_cooking.COOK_CRAFT_BTN_POINT)
            assert task.cook_mission_craft_pending == ('播種之籽三明治', 1)
            # Not decremented BEFORE confirmation (R13)!
            assert ws.get_mission_dishes(state_path) == [{'dish': '播種之籽三明治', 'remaining': 2}]

            # Confirm on 新增料理 (cook_assign_pick.jpg = Rare 播種之籽三明治):
            # 1) Decrements mission count 2 -> 1
            # 2) Protects unwanted save-data deck by tapping SKIP (never assigns to slot 1/2/3!)
            task.device.image = _load_fixture('cook_assign_pick.jpg')
            assert task.handle_rogue_cook_assign(press) is True
            assert ws.get_mission_dishes(state_path) == [{'dish': '播種之籽三明治', 'remaining': 1}]
            assert task.taps[-1] == ('ROGUE_COOK_ASSIGN_SKIP', *rogue_cooking.SECONDARY_SKIP_POINT)
            assert task.cook_mission_craft_pending is None

            # Swallowed tap: return to 製作料理 with unchanged count -> NO decrement!
            task.cook_mission_craft_pending = ('播種之籽三明治', 1)
            task._cook_reconcile_pending_craft([{'dish': '播種之籽三明治', 'count': 1}])
            assert ws.get_mission_dishes(state_path) == [{'dish': '播種之籽三明治', 'remaining': 1}]
            assert task.cook_mission_craft_pending is None

            # Verified direct return with decreased count -> DOES decrement 1 -> 0!
            task.cook_mission_craft_pending = ('播種之籽三明治', 1)
            task._cook_reconcile_pending_craft([])
            assert ws.get_mission_dishes(state_path) == []

            # Upgrade screen with all slots 不要 still skips even when mission is active
            ws.set_mission_dishes(state_path, [{'dish': '播種之籽三明治', 'remaining': 1}])
            task_no = _make_task(slot1='不要', slot2='不要', slot3='不要')
            task_no.device.image = _load_fixture('cook_upgrade_pick.jpg')
            assert task_no.handle_rogue_cook_upgrade(press) is True
            assert task_no.taps[-1] == ('ROGUE_COOK_UPGRADE_SKIP', *rogue_cooking.SECONDARY_SKIP_POINT)


# =====================================================================
# 4. Scripted state-loop replay: workshop.py, workshop_cook.py, task.py, ui
# =====================================================================


class TestWorkshopStateLoops:
    @pytest.mark.parametrize('start_screen,expected_tap', [
        ('season_hub', 'WORKSHOP_ENTRY_FALLBACK'),
        ('team', 'WORKSHOP_TO_SEASON_HUB'),
        ('season_diff', 'WORKSHOP_TO_SEASON_HUB'),
        ('mode_entry', 'WORKSHOP_TO_SEASON_HUB'),
        ('page_main', 'WORKSHOP_LOBBY_SEASON'),
    ])
    def test_workshop_enter_from_every_outside_screen(self, start_screen, expected_tap):
        task = _make_task()
        state = {'screen': start_screen}

        def fake_appear(btn, *args, **kwargs):
            s = state['screen']
            if btn is WORKSHOP_TITLE:
                return s == 'workshop'
            if btn is ROGUE_SEASON_HUB_S6:
                return s == 'season_hub'
            if btn is ROGUE_MODE_ENTRY:
                return s == 'mode_entry'
            return False

        def fake_tap(x, y, name=''):
            task.taps.append((name, int(x), int(y)))
            if state['screen'] in ('team', 'season_diff'):
                state['screen'] = 'season_hub'
            elif state['screen'] == 'mode_entry':
                state['screen'] = 'page_main'
            elif state['screen'] == 'page_main':
                state['screen'] = 'season_hub'
            elif state['screen'] == 'season_hub':
                state['screen'] = 'workshop'

        task.appear = fake_appear
        task.appear_then_click = lambda *a, **k: False
        task.reward_appear = lambda: False
        task.ui_additional = lambda: False
        task.rogue_season_hub_appear = lambda: state['screen'] == 'season_hub'
        task.rogue_team_appear = lambda: state['screen'] == 'team'
        task.rogue_season_diff_appear = lambda: state['screen'] == 'season_diff'
        task.ui_page_appear = lambda p: p is page_main and state['screen'] == 'page_main'
        task.tap_point = fake_tap
        task.loop = _ScriptedLoop(task, lambda i: _blank_frame(), max_iters=12)

        with patch('module.chaoszero.rogue.workshop.Timer', lambda *a, **k: Timer(0, count=0)):
            assert task._workshop_enter() is True
        assert state['screen'] == 'workshop'
        assert any(name == expected_tap for name, _, _ in task.taps)

    def test_dispatch_skip_verify_and_failure_no_mark_done(self, tmp_path):
        state_path = str(tmp_path / 'ws.json')
        today = ws.workshop_dispatch_day()

        # 1) Already marked done today -> skips completely (0 taps)
        ws.mark_dispatch_done(state_path, today=today)
        task = _make_task()
        assert task._workshop_handle_dispatch(state_path) is False
        assert task.taps == []

        # 2) Verified 2 in_progress + 1 locked ('資料700') -> marks dispatch_day done!
        state_path2 = str(tmp_path / 'ws2.json')
        task2 = _make_task()
        task2._workshop_open_subpage = lambda *a, **k: True
        task2._workshop_back_to_hub = lambda *a, **k: True
        task2._workshop_handle_popups = lambda p: False
        task2.card_reader = _FakeReader(lambda img, area: '資料700' if area[1] > 400 else '')

        def fake_appear_ok(btn, offset=None, **kw):
            if btn is WORKSHOP_DISPATCH_TITLE:
                return True
            if btn is WORKSHOP_DISPATCH_IN_PROGRESS:
                # Slots 0 (dy=0) and 1 (dy=152) in progress; slot 2 (dy=304) locked
                return isinstance(offset, tuple) and offset[1] < 200
            return False

        task2.appear = fake_appear_ok
        task2.loop = _ScriptedLoop(task2, lambda i: _blank_frame(), max_iters=10)
        with patch('module.chaoszero.rogue.workshop.Timer', lambda *a, **k: Timer(0, count=0)):
            assert task2._workshop_handle_dispatch(state_path2) is True
        assert ws.should_check_dispatch(state_path2, today=today) is False

        # 3) Unresolved slots -> returns False and NEVER marks dispatch_day done!
        state_path3 = str(tmp_path / 'ws3.json')
        task3 = _make_task()
        task3._workshop_open_subpage = lambda *a, **k: True
        task3._workshop_back_to_hub = lambda *a, **k: True
        task3._workshop_handle_popups = lambda p: False
        task3.card_reader = _FakeReader(lambda img, area: '')
        task3.appear = lambda btn, **kw: btn is WORKSHOP_DISPATCH_TITLE
        task3.loop = _ScriptedLoop(task3, lambda i: _blank_frame(), max_iters=20)
        with patch('module.chaoszero.rogue.workshop.Timer', lambda *a, **k: Timer(0, count=0)):
            assert task3._workshop_handle_dispatch(state_path3) is False
        assert ws.should_check_dispatch(state_path3, today=today) is True

    def test_progress_claims_more_than_3_rewards_and_no_wipe_on_exhaust(self, tmp_path):
        state_path = str(tmp_path / 'ws.json')
        ws.set_mission_dishes(state_path, [{'dish': '火蜥蜴布丁', 'remaining': 2}])

        # Part A: 4 claimable milestones/rows followed by clean scan succeeds
        task = _make_task()
        task._workshop_open_subpage = lambda *a, **k: True
        task._workshop_back_to_hub = lambda *a, **k: True
        task._progress_dismiss_after_claim = lambda: None
        task._progress_scroll = lambda *a, **k: None
        claims_left = {'n': 4}

        def read_text(img, area):
            if area == wm.PROGRESS_MILESTONE_BTN_AREA:
                if claims_left['n'] > 0:
                    claims_left['n'] -= 1
                    return '領取'
                return '進行中'
            if area[0] == wm.PROGRESS_TITLE_X[0] and area[2] == wm.PROGRESS_TITLE_X[1]:
                if area[1] < 150:
                    return '在工坊烹+15次'
                if area[1] < 260:
                    return '製作杜拉漢角跳牆5次'
                return ''
            if area[0] == wm.PROGRESS_COUNT_X[0]:
                if area[1] < 200:
                    return '5/15'
                if area[1] < 310:
                    return '1/5'
                return ''
            return ''

        task.card_reader = _FakeReader(read_text)
        task.device.image = _blank_frame((35, 100, 88))
        plan = task._workshop_handle_progress(state_path)
        assert plan.workshop_cook_remaining == 10
        assert plan.mission_dishes == [{'dish': '杜拉漢角跳牆', 'remaining': 4}]
        assert ws.get_mission_dishes(state_path) == [{'dish': '杜拉漢角跳牆', 'remaining': 4}]

        # Part B: If claiming never finishes within PROGRESS_MAX_ROUNDS, persisted missions are NOT wiped!
        task2 = _make_task()
        task2._workshop_open_subpage = lambda *a, **k: True
        task2._workshop_back_to_hub = lambda *a, **k: True
        task2._progress_dismiss_after_claim = lambda: None
        task2._progress_scroll = lambda *a, **k: None
        task2.card_reader = _FakeReader(lambda img, area: '領取' if area == wm.PROGRESS_MILESTONE_BTN_AREA else '')
        task2.device.image = _blank_frame((35, 100, 88))
        task2._workshop_handle_progress(state_path)
        assert ws.get_mission_dishes(state_path) == [{'dish': '杜拉漢角跳牆', 'remaining': 4}]

    def test_workshop_cook_prefers_unresearched_and_verifies_craft(self, tmp_path):
        state_path = str(tmp_path / 'ws.json')
        ws.set_mission_dishes(state_path, [{'dish': '火蜥蜴布丁', 'remaining': 2}])
        task = _make_task(auto_learn=False)

        # Row 0: researched 杜拉漢角跳牆 (count 3); Row 1: unresearched 火蜥蜴布丁 (count 1, selected)
        counts = {'杜拉漢角跳牆': 3, '火蜥蜴布丁': 1}
        state = {'selected': 1, 'popup': False}

        def build_frame():
            rows = []
            if counts['杜拉漢角跳牆'] > 0:
                rows.append({'dish': '杜拉漢角跳牆', 'research_done': True, 'selected': state['selected'] == 0})
            if counts['火蜥蜴布丁'] > 0:
                rows.append({'dish': '火蜥蜴布丁', 'research_done': False, 'selected': state['selected'] == len(rows)})
            return _paint_cook_frame(rows, all_tab=True, filter_on=True, craft_lit=bool(rows))

        def ocr(img, area):
            y1 = area[1]
            row_idx = min(range(4), key=lambda i: abs(wm.COOK_TOP_ROW_YS[i] - (y1 - 2)))
            names = [n for n in ('杜拉漢角跳牆', '火蜥蜴布丁') if counts[n] > 0]
            if row_idx >= len(names):
                return ''
            if area[0] == rogue_cooking.COOK_ROW_NAME_X[0]:
                return names[row_idx]
            if area[0] == rogue_cooking.COOK_ROW_COUNT_X[0]:
                return str(counts[names[row_idx]])
            return ''

        def fake_tap(x, y, name=''):
            task.taps.append((name, int(x), int(y)))
            if name == 'WORKSHOP_COOK_ROW':
                state['selected'] = 0 if y < 310 else 1
            elif name == 'WORKSHOP_COOK_CRAFT':
                names = [n for n in ('杜拉漢角跳牆', '火蜥蜴布丁') if counts[n] > 0]
                if 0 <= state['selected'] < len(names):
                    counts[names[state['selected']]] -= 1
                    state['popup'] = True
                    state['selected'] = 0

        def fake_appear(btn, **kw):
            if btn is ROGUE_COOK_TITLE:
                return not state['popup']
            if btn is ROGUE_CLICK_CLOSE:
                return state['popup']
            return False

        def fake_close_tap(x, y, name=''):
            fake_tap(x, y, name)
            if name == 'WORKSHOP_COOK_CLICK_CLOSE':
                state['popup'] = False

        task.card_reader = _FakeReader(ocr)
        task.appear = fake_appear
        task.appear_then_click = lambda *a, **k: False
        task.rogue_cook_confirm_appear = lambda: False
        task.reward_appear = lambda: False
        task.ui_additional = lambda: False
        task.tap_point = fake_close_tap
        task.device.image = build_frame()
        task.loop = _ScriptedLoop(task, lambda i: build_frame(), max_iters=15)

        with patch('module.chaoszero.rogue.workshop_cook.workshop_state_path', return_value=state_path), \
             patch('module.chaoszero.rogue.workshop_cook.Timer', lambda *a, **k: Timer(0, count=0)):
            cooked = task.rogue_workshop_cook_dishes(count=2, mission_dishes=['火蜥蜴布丁'])

        assert cooked == 2
        # Unresearched 火蜥蜴布丁 crafted first (1->0), then fell back to researched 杜拉漢角跳牆 (3->2)!
        assert counts['火蜥蜴布丁'] == 0
        assert counts['杜拉漢角跳牆'] == 2
        assert ws.get_mission_dishes(state_path) == [{'dish': '火蜥蜴布丁', 'remaining': 1}]

        # Verify `_workshop_craft_verified` when count==1 dish disappears and another dish slides into row_idx
        assert task._workshop_craft_verified(
            [{'dish': '杜拉漢角跳牆', 'count': 3}], row_idx=0, before_count=1, dish_name='火蜥蜴布丁',
        ) is True
        assert task._workshop_craft_verified(
            [{'dish': '火蜥蜴布丁', 'count': 1}], row_idx=0, before_count=1, dish_name='火蜥蜴布丁',
        ) is False

    def test_stray_popup_before_craft_click_does_not_fake_success(self):
        task = _make_task()
        frame_count = {'i': 0}

        def fake_appear(btn, **kw):
            if btn is DIALOG_CONFIRM:
                return frame_count['i'] == 0
            if btn is ROGUE_COOK_TITLE:
                return frame_count['i'] > 0
            return False

        def frame_gen(i):
            frame_count['i'] = i
            # Craft button NOT lit -> must return False, NOT True from stray popup at i=0!
            return _paint_cook_frame([{'dish': '火蜥蜴布丁', 'selected': True}], filter_on=True, craft_lit=False)

        task.appear = fake_appear
        task.appear_then_click = lambda btn, **kw: (btn is DIALOG_CONFIRM and frame_count['i'] == 0)
        task.rogue_cook_confirm_appear = lambda: False
        task.reward_appear = lambda: False
        task.ui_additional = lambda: False
        task.loop = _ScriptedLoop(task, frame_gen, max_iters=8)

        with patch('module.chaoszero.rogue.workshop_cook.Timer', lambda *a, **k: Timer(0, count=0)):
            assert task._workshop_craft_selected_once(0, 1) is False

        # Stray popup before clicking Learn also must not fake 'learned'
        task_learn = _make_task()
        fc2 = {'i': 0}

        def learn_appear(btn, **kw):
            if btn is DIALOG_CONFIRM:
                return fc2['i'] == 0
            if btn is ROGUE_COOK_TITLE:
                return fc2['i'] > 0
            return False

        def learn_frame(i):
            fc2['i'] = i
            return _paint_cook_frame([{'unknown': True, 'selected': True}], filter_on=False, cost_red=True)

        task_learn.appear = learn_appear
        task_learn.appear_then_click = lambda btn, **kw: (btn is DIALOG_CONFIRM and fc2['i'] == 0)
        task_learn.rogue_cook_confirm_appear = lambda: False
        task_learn.reward_appear = lambda: False
        task_learn.ui_additional = lambda: False
        task_learn.loop = _ScriptedLoop(task_learn, learn_frame, max_iters=6)

        with patch('module.chaoszero.rogue.workshop_cook.Timer', lambda *a, **k: Timer(0, count=0)):
            assert task_learn._workshop_try_learn_selected(currency=60) == 'not_unlearned'

    def test_auto_learn_affordable_vs_unaffordable_and_rest_fast_exit(self):
        # 1) Rogue rest-point fast-exit when no book counter widget is shown
        task_rest = _make_task(auto_learn=True)
        task_rest.device.image = _load_fixture('cook_craftable.jpg')
        assert task_rest.rogue_cook_learn_unknown(in_workshop=False) == 0
        assert task_rest.taps == []

        # 2) Workshop unaffordable (currency 60, red cost 100) -> never clicks Learn, selects unknown cleanly
        task_poor = _make_task(auto_learn=True)
        poor_img = _paint_cook_frame(
            [{'unknown': True, 'selected': True}],
            all_tab=True, filter_on=False, has_book_counter=True, cost_red=True, bottom_aligned=True,
        )
        task_poor.device.image = poor_img
        task_poor.card_reader = _FakeReader(lambda img, area: '60' if area == rogue_workshop_cook.COOK_BOOK_CURRENCY_AREA else '100')
        task_poor.appear = lambda btn, **kw: btn in (ROGUE_COOK_TITLE, WORKSHOP_COOK_UNLEARNED, WORKSHOP_COOK_LEARN_BTN)
        task_poor.appear_then_click = lambda *a, **k: False
        task_poor.rogue_cook_confirm_appear = lambda: False
        task_poor.reward_appear = lambda: False
        task_poor.ui_additional = lambda: False
        task_poor._workshop_scroll_cook_list = lambda *a, **k: None
        task_poor.loop = _ScriptedLoop(task_poor, lambda i: poor_img, max_iters=10)

        with patch('module.chaoszero.rogue.workshop_cook.Timer', lambda *a, **k: Timer(0, count=0)):
            assert task_poor.rogue_cook_learn_unknown(in_workshop=True) == 0
        assert not any(name == 'WORKSHOP_COOK_LEARN' for name, _, _ in task_poor.taps)
        # Selected unknown row recognized immediately -> 0 wasted row taps!
        assert not any(name == 'WORKSHOP_COOK_ROW' for name, _, _ in task_poor.taps)

        # 3) Workshop affordable (currency 120, white cost 100) -> clicks Learn & returns 1
        task_rich = _make_task(auto_learn=True)
        state = {'learned': False, 'currency': 120}

        def rich_frame(i):
            rows = [{'unknown': not state['learned'], 'selected': True}]
            return _paint_cook_frame(rows, all_tab=True, filter_on=False, has_book_counter=True, cost_red=False, bottom_aligned=True)

        def rich_tap(x, y, name=''):
            task_rich.taps.append((name, int(x), int(y)))
            if name == 'WORKSHOP_COOK_LEARN':
                state['learned'] = True
                state['currency'] = 20

        task_rich.device.image = rich_frame(0)
        task_rich.card_reader = _FakeReader(
            lambda img, area: str(state['currency']) if area == rogue_workshop_cook.COOK_BOOK_CURRENCY_AREA else '100'
        )
        task_rich.appear = lambda btn, **kw: (
            btn is ROGUE_COOK_TITLE
            or (not state['learned'] and btn in (WORKSHOP_COOK_UNLEARNED, WORKSHOP_COOK_LEARN_BTN))
        )
        task_rich.appear_then_click = lambda *a, **k: False
        task_rich.rogue_cook_confirm_appear = lambda: False
        task_rich.reward_appear = lambda: False
        task_rich.ui_additional = lambda: False
        task_rich._workshop_scroll_cook_list = lambda *a, **k: None
        task_rich.tap_point = rich_tap
        task_rich.loop = _ScriptedLoop(task_rich, rich_frame, max_iters=10)

        with patch('module.chaoszero.rogue.workshop_cook.Timer', lambda *a, **k: Timer(0, count=0)):
            assert task_rich.rogue_cook_learn_unknown(in_workshop=True) == 1
        assert any(name == 'WORKSHOP_COOK_LEARN' for name, _, _ in task_rich.taps)

    def test_bookmark_sync_restores_user_config_after_inrun_decrement_and_back_out(self, tmp_path):
        state_path = str(tmp_path / 'ws.json')
        ws.set_mission_dishes(state_path, [])  # Already decremented to 0 in-run!

        task = _make_task(dish1='暗星式早午餐', dish2='播種之籽三明治')
        # Active bookmarks still show old mission dish from the run just ended!
        task.cook_active_dishes = ['火蜥蜴布丁', '暗星式早午餐']
        opened = {'sync_called': False}

        def fake_open(entry_btn, fallback_point, target_title, tag):
            if target_title is ROGUE_COOK_BOOKMARK_TITLE:
                opened['sync_called'] = True
                return True
            return False

        task._workshop_open_subpage = fake_open
        task._workshop_back_to_hub = lambda *a, **k: True
        task.appear = lambda btn, **kw: btn is WORKSHOP_TITLE
        task.loop = _ScriptedLoop(task, lambda i: _blank_frame(), max_iters=5)

        with patch('module.chaoszero.rogue.cooking.workshop_state_path', return_value=state_path):
            task._workshop_sync_bookmarks(prev_dishes=[], plan=wm.WorkshopPlan())
        assert opened['sync_called'] is True

        # Verify _workshop_back_to_hub on closed-drawer bookmark screen taps 決定 / WORLD_BACK_POINT, NOT (1235, 50)
        task2 = _make_task()
        closed_bookmark = _load_fixture('bookmark_ready.jpg')
        step = {'n': 0}

        def fake_appear2(btn, **kw):
            if btn is WORKSHOP_TITLE:
                return step['n'] > 0
            if btn is ROGUE_COOK_BOOKMARK_TITLE:
                return step['n'] == 0
            return False

        def fake_tap2(x, y, name=''):
            task2.taps.append((name, int(x), int(y)))
            step['n'] += 1

        task2.appear = fake_appear2
        task2._workshop_handle_popups = lambda p: False
        task2.tap_point = fake_tap2
        task2.loop = _ScriptedLoop(task2, lambda i: closed_bookmark, max_iters=6)

        with patch('module.chaoszero.rogue.workshop.Timer', lambda *a, **k: Timer(0, count=0)):
            assert task2._workshop_back_to_hub() is True
        assert task2.taps
        assert (task2.taps[0][1], task2.taps[0][2]) != rogue_cooking.BOOKMARK_DRAWER_CLOSE_POINT

    def test_rogue_workshop_run_revisits_progress_after_cook(self, tmp_path):
        state_path = str(tmp_path / 'ws.json')
        task = _make_task()
        calls = []
        plans = [
            wm.WorkshopPlan(workshop_cook_remaining=2, mission_dishes=[{'dish': '火蜥蜴布丁', 'remaining': 1}]),
            wm.WorkshopPlan(workshop_cook_remaining=0, mission_dishes=[]),
        ]

        task.rogue_outside_appear = lambda: True
        task._workshop_enter = lambda: (calls.append('enter') or True)
        task._workshop_handle_dispatch = lambda p: calls.append('dispatch')
        task._workshop_handle_progress = lambda p: (calls.append('progress') or plans.pop(0))
        task._workshop_open_subpage = lambda *a, **k: (calls.append('open_cook') or True)
        task.rogue_workshop_cook_dishes = lambda count, mission_dishes=None: (calls.append(f'cook:{count}') or 2)
        task._workshop_back_to_hub = lambda *a, **k: True
        task._workshop_sync_bookmarks = lambda prev, pl: calls.append('sync')
        task._workshop_exit = lambda: (calls.append('exit') or True)

        with patch('module.chaoszero.rogue.workshop.workshop_state_path', return_value=state_path):
            assert task.rogue_workshop_run() is True
        assert calls == ['enter', 'dispatch', 'progress', 'open_cook', 'cook:2', 'progress', 'sync', 'exit']

    def test_post_rogue_hook_gating_and_error_handling(self):
        # 1) Normal Season Chaos completion -> runs rogue_workshop_run
        task = _make_task(world='賽季卡厄思', workshop_enable=True)
        task.rogue_workshop_run = MagicMock(return_value=True)
        task._run_post_rogue_workshop()
        task.rogue_workshop_run.assert_called_once()

        # 2) Non-season world -> skips
        task_non = _make_task(world='霧之城市', workshop_enable=True)
        task_non.rogue_workshop_run = MagicMock()
        task_non._run_post_rogue_workshop()
        task_non.rogue_workshop_run.assert_not_called()

        # 3) RogueWorkshopEnable=False -> skips
        task_off = _make_task(world='賽季卡厄思', workshop_enable=False)
        task_off.rogue_workshop_run = MagicMock()
        task_off._run_post_rogue_workshop()
        task_off.rogue_workshop_run.assert_not_called()

        # 4) Floor-1 spark-check early abort -> skips
        task_spark = _make_task(world='賽季卡厄思', workshop_enable=True)
        task_spark._spark_restarted = True
        task_spark.rogue_workshop_run = MagicMock()
        task_spark._run_post_rogue_workshop()
        task_spark.rogue_workshop_run.assert_not_called()

        # 5) GameStuckError & RequestHumanTakeover propagate per R18
        for exc_cls in (GameStuckError, RequestHumanTakeover):
            task_err = _make_task()
            task_err.rogue_workshop_run = MagicMock(side_effect=exc_cls('boom'))
            with pytest.raises(exc_cls):
                task_err._run_post_rogue_workshop()

        # 6) Transient exception falls back to handle_app_boot when not outside
        task_tr = _make_task()
        task_tr.rogue_workshop_run = MagicMock(side_effect=RuntimeError('transient'))
        task_tr.rogue_outside_appear = MagicMock(return_value=False)
        task_tr.handle_app_boot = MagicMock()
        task_tr._run_post_rogue_workshop()
        task_tr.handle_app_boot.assert_called_once_with(allow_rogue_entry=True)

    @pytest.mark.parametrize('ws_btn', [WORKSHOP_TITLE, WORKSHOP_DISPATCH_TITLE, WORKSHOP_PROGRESS_TITLE])
    def test_chaoszero_ui_boot_backs_out_of_workshop(self, ws_btn):
        ui = ChaoszeroUI.__new__(ChaoszeroUI)
        ui.device = MagicMock()
        ui.config = MagicMock()
        clicked = []
        state = {'in_ws': True}

        def fake_appear(btn, *args, **kwargs):
            return state['in_ws'] and btn is ws_btn

        def fake_click(btn):
            clicked.append(btn)
            if btn is CHAOSZERO_BACK:
                state['in_ws'] = False

        ui.appear = fake_appear
        ui.appear_then_click = lambda *a, **k: False
        ui.ui_page_appear = lambda p: (p is page_main and not state['in_ws'])
        ui.handle_maintenance = lambda: False
        ui.ui_additional = lambda: False
        ui.reward_appear = lambda: False
        ui.device.image = _blank_frame()
        ui.device.click = fake_click
        ui.device.screenshot = lambda: _blank_frame()
        ui.loop = _ScriptedLoop(ui, lambda i: _blank_frame(), max_iters=6)

        def _boot_timer(limit, count=0):
            return Timer(0, count=0) if limit <= 10 else Timer(limit, count=count)

        with patch('module.chaoszero.chaoszero_ui.Timer', _boot_timer):
            assert ui.handle_app_boot(skip_first_screenshot=False) is True
        assert CHAOSZERO_BACK in clicked


# =====================================================================
# 5. Real-screenshot validation (skipped cleanly in CI when NAS absent)
# =====================================================================


@pytest.mark.skipif(not _HAS_NAS_SCREENSHOTS, reason='NAS screenshots not mounted or CI offline mode')
class TestWorkshopRealScreenshots:
    def test_templates_match_real_20270102_screens(self):
        hub = _load_nas('MuMu-20270102-135943-540.png')
        ws_main = _load_nas('MuMu-20270102-135948-879.png')
        dispatch = _load_nas('MuMu-20270102-135954-990.png')
        progress = _load_nas('MuMu-20270102-140054-095.png')
        cook_top = _load_nas('MuMu-20270102-140006-914.png')
        cook_bot = _load_nas('MuMu-20270102-140851-079.png')

        assert ROGUE_SEASON_HUB_S6.match(hub, offset=(20, 20), similarity=0.88)
        assert WORKSHOP_ENTRY.match(hub, offset=(20, 20), similarity=0.85)
        assert WORKSHOP_TITLE.match(ws_main, offset=(20, 20), similarity=0.88)
        assert WORKSHOP_DISPATCH_BTN.match(ws_main, offset=(20, 20), similarity=0.85)
        assert WORKSHOP_COOK_BTN.match(ws_main, offset=(20, 20), similarity=0.85)
        assert WORKSHOP_PROGRESS_BTN.match(ws_main, offset=(20, 20), similarity=0.85)
        assert not WORKSHOP_TITLE.match(progress, offset=(20, 20), similarity=0.88)
        assert WORKSHOP_DISPATCH_TITLE.match(dispatch, offset=(20, 20), similarity=0.88)
        assert WORKSHOP_PROGRESS_TITLE.match(progress, offset=(20, 20), similarity=0.88)
        assert ROGUE_COOK_TITLE.match(cook_top, offset=(20, 20), similarity=0.88)
        assert WORKSHOP_COOK_UNLEARNED.match(cook_bot, offset=(20, 20), similarity=0.85)
        assert WORKSHOP_COOK_LEARN_BTN.match(cook_bot, offset=(20, 20), similarity=0.85)

    def test_dispatch_real_slot_classification(self):
        task = _make_task()
        img = _load_nas('MuMu-20270102-135954-990.png')
        task.device.image = img
        states = [task._dispatch_slot_state(img, i) for i in range(3)]
        assert states == ['in_progress', 'in_progress', 'locked']

    def test_progress_lv01_to_lv04_ocr_and_plan(self):
        task = _make_task()
        reader = task._cook_reader()

        def read_pair(top_file, bot_file):
            missions = []
            for fname, rys, base in ((top_file, wm.PROGRESS_TOP_ROW_YS, 0), (bot_file, wm.PROGRESS_BOTTOM_ROW_YS, 1)):
                img = _load_nas(fname)
                for idx, y0 in enumerate(rys):
                    t = reader.read_name(img, (wm.PROGRESS_TITLE_X[0], y0 + 8, wm.PROGRESS_TITLE_X[1], min(720, y0 + 44)), scale=2, raw=True) or ''
                    pr = reader.read_name(img, (wm.PROGRESS_COUNT_X[0], y0 + 55, wm.PROGRESS_COUNT_X[1], min(720, y0 + 88)), scale=2, raw=True) or ''
                    prelim = wm.parse_mission_row(t, pr, status='incomplete', row_index=base + idx, y_top=y0)
                    st = wm.classify_mission_row_status(img, y0, prelim.current, prelim.target)
                    missions.append(wm.parse_mission_row(t, pr, status=st, row_index=base + idx, y_top=y0))
            return wm.build_workshop_plan(missions), missions

        # LV04 active level
        lv04_plan, _ = read_pair('MuMu-20270102-140054-095.png', 'MuMu-20270102-140940-291.png')
        assert lv04_plan.workshop_cook_remaining == 10
        assert lv04_plan.mission_dishes == [
            {'dish': '凱福克斯漢堡排', 'remaining': 1},
            {'dish': '杜拉漢角跳牆', 'remaining': 4},
        ]

        # LV01..LV03 completed levels -> empty active plan; LV01 combined multi-dish parsed cleanly
        lv01_plan, lv01_rows = read_pair('MuMu-20270102-140957-371.png', 'MuMu-20270102-140959-530.png')
        assert lv01_plan.workshop_cook_remaining == 0
        assert lv01_plan.mission_dishes == []
        assert any(m.dishes == ('播種之籽三明治', '暗星式早午餐') for m in lv01_rows)

        lv03_plan, _ = read_pair('MuMu-20270102-140945-832.png', 'MuMu-20270102-140948-258.png')
        assert lv03_plan.workshop_cook_remaining == 0 and lv03_plan.mission_dishes == []

    def test_cook_top_bottom_research_and_unlearned_red_cost(self):
        task = _make_task()
        top_img = _load_nas('MuMu-20270102-140006-914.png')
        task.device.image = top_img
        assert wm.detect_cook_row_ys(top_img) == wm.COOK_TOP_ROW_YS
        top_rows = task._workshop_scan_cook_rows(top_img)
        assert [r['research_done'] for r in top_rows] == [False, True, True, True]
        assert top_rows[0]['dish'] == '火蜥蜴布丁'
        assert top_rows[2]['dish'] == '播種之籽沙拉' and top_rows[2]['count'] == 3
        assert task._cook_has_book_counter(top_img) is True
        assert task._cook_read_int(top_img, rogue_workshop_cook.COOK_BOOK_CURRENCY_AREA) == 60

        bot_img = _load_nas('MuMu-20270102-140851-079.png')
        task.device.image = bot_img
        assert wm.detect_cook_row_ys(bot_img) == wm.COOK_BOTTOM_ROW_YS
        bot_rows = task._workshop_scan_cook_rows(bot_img)
        assert all(r['unknown'] for r in bot_rows)
        assert bot_rows[0]['selected'] is True
        assert all(not r['selected'] for r in bot_rows[1:])
        assert task._cook_learn_cost_is_red(bot_img) is True
        assert task._cook_read_int(bot_img, rogue_workshop_cook.COOK_LEARN_COST_AREA) == 100
