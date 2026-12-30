"""
Row locator, difficulty/cave modal selector, and stepper helpers for Brown Dust II
每日结算 (`BrowndustManager`).

All coordinates were measured on real 1280×720 screenshots (2026-12-31):
- Row card search strip: `x=196..360, y=75..645`. Row templates start at `y0 + 10`,
  so card top `y0 = match_y - 10`.
- Active vs completed rows: active row title has 754~1191 pixels with luma > 150,
  completed row (dimmed and moved to bottom) has 0.
- Tall modals (field, cave): difficulty y=173..209, buttons y=566..606,
  4 visible cave slots at cy=(266, 346, 426, 506), pitch 80px.
- Compact modals (coin, slime): difficulty y=338..374, buttons y=404..439.
- Selected difficulty button: blue fill (B=98~103, B-R=39~41 vs unselected B=46, B-R=7.5).
- Enabled 确认 button: 5205~5341 pixels with luma > 200; locked/disabled: 0.
"""
import re

import cv2
import numpy as np

from module.base.timer import Timer
from module.base.utils import crop
from module.browndust.assets import (MANAGER_MODAL_CAVE, MANAGER_MODAL_COIN,
                                     MANAGER_MODAL_FIELD, MANAGER_MODAL_SLIME,
                                     MANAGER_ROW_CAVE, MANAGER_ROW_COIN,
                                     MANAGER_ROW_FIELD, MANAGER_ROW_SLIME)
from module.browndust.page import page_manager
from module.exception import RequestHumanTakeover
from module.logger import logger
from module.ocr.models import OCR_MODEL

MANAGER_HUNT_CAP = 15
MANAGER_CAVE_CAP = 20

MANAGER_ROW_SEARCH_AREA = (196, 75, 360, 645)
MANAGER_ROW_MATCH_THRESHOLD = 0.85
MANAGER_ROW_TEMPLATE_Y_OFFSET = 10
MANAGER_ROW_TITLE_LUMA = 150
MANAGER_ROW_TITLE_PIXELS = 300

MANAGER_ROW_SPECS = {
    'field': (MANAGER_ROW_FIELD, MANAGER_MODAL_FIELD, '狩猎场', True),
    'coin': (MANAGER_ROW_COIN, MANAGER_MODAL_COIN, '哥布林遗迹', False),
    'slime': (MANAGER_ROW_SLIME, MANAGER_MODAL_SLIME, '史莱姆王国', False),
    'cave': (MANAGER_ROW_CAVE, MANAGER_MODAL_CAVE, '圣石洞穴', True),
}

MANAGER_DIFF_LABELS = (
    ('Normal', '普通'),
    ('Hard', '困难'),
    ('VeryHard', '极难'),
)
MANAGER_DIFF_FALLBACKS = {
    'VeryHard': ('VeryHard', 'Hard', 'Normal'),
    'Hard': ('Hard', 'Normal'),
    'Normal': ('Normal',),
}
MANAGER_DIFF_X = {
    'Normal': (505, 640, 572),
    'Hard': (648, 784, 716),
    'VeryHard': (792, 928, 860),
}
MANAGER_DIFF_Y = {
    True: (173, 209, 191),
    False: (338, 374, 356),
}
MANAGER_MODAL_BTN_Y = {
    True: (566, 606, 586),
    False: (404, 439, 421),
}
MANAGER_MODAL_CANCEL_X = (465, 635, 550)
MANAGER_MODAL_OK_X = (645, 815, 730)
MANAGER_MODAL_OK_LUMA = 200
MANAGER_MODAL_OK_PIXELS = 500

MANAGER_CAVE_ORDER = ('fire', 'water', 'wind', 'light', 'dark')
MANAGER_CAVE_SPECS = {
    'fire': ('火之洞穴', ('火',)),
    'water': ('水之洞穴', ('水',)),
    'wind': ('风之洞穴', ('风', '風')),
    'light': ('光明洞穴', ('光',)),
    'dark': ('黑暗洞穴', ('黑', '暗')),
}
MANAGER_CAVE_ROW_YS = (266, 346, 426, 506)
MANAGER_CAVE_RADIO_LUMA = 180
MANAGER_CAVE_RADIO_PIXELS = 80
MANAGER_CAVE_SWIPE_TOP = (640, 280)
MANAGER_CAVE_SWIPE_BOTTOM = (640, 500)
MANAGER_CAVE_SCROLL_TRIES = 4

MANAGER_LIST_SCROLL_TOP_START = (640, 220)
MANAGER_LIST_SCROLL_TOP_END = (640, 580)
MANAGER_MODAL_OPEN_TRIES = 2
MANAGER_MODAL_OPEN_TIMEOUT = 6
MANAGER_MODAL_CLOSE_TIMEOUT = 5
MANAGER_STEP_TIMEOUT = 2
MANAGER_STEP_NO_CHANGE_MAX = 2
MANAGER_CLICK_BURST = 5
MANAGER_MAX_STEP_EXTRA = 4

_COUNT_RE = re.compile(r'(\d+)')


class ManagerHuntMixin:
    """Helpers for configuring hunt rows and steppers inside 每日结算."""

    def manager_plan(self):
        """
        Validate and split `BrowndustManager` config into shared and cave plans.

        Returns:
            tuple[list[tuple], list[tuple]]:
                `(shared_plan, cave_plan)` where shared items are
                `(key, difficulty, times)` and cave items are
                `(cave, difficulty, times)`, containing only `times > 0`.

        Raises:
            RequestHumanTakeover: On negative counts or over-cap budgets.
        """
        cfg = self.config.BrowndustManager
        field_diff = getattr(cfg, 'HuntFieldDifficulty', 'Normal')
        coin_diff = getattr(cfg, 'HuntCoinDifficulty', 'Normal')
        slime_diff = getattr(cfg, 'HuntSlimeDifficulty', 'VeryHard')
        cave_diff = getattr(cfg, 'CaveDifficulty', 'Hard')
        field = int(getattr(cfg, 'HuntField', 0))
        coin = int(getattr(cfg, 'HuntCoin', 0))
        slime = int(getattr(cfg, 'HuntSlime', 0))
        caves = [
            ('fire', int(getattr(cfg, 'CaveFire', 0))),
            ('water', int(getattr(cfg, 'CaveWater', 0))),
            ('wind', int(getattr(cfg, 'CaveWind', 0))),
            ('light', int(getattr(cfg, 'CaveLight', 0))),
            ('dark', int(getattr(cfg, 'CaveDark', 0))),
        ]
        all_counts = [field, coin, slime] + [n for _, n in caves]
        if any(n < 0 for n in all_counts):
            logger.critical(f'Negative hunt count in BrowndustManager config: {all_counts}')
            raise RequestHumanTakeover

        shared_total = field + coin + slime
        if shared_total > MANAGER_HUNT_CAP:
            logger.critical(
                f'狩猎场+哥布林遗迹+史莱姆王国 = {shared_total} runs, '
                f'exceeds shared daily cap {MANAGER_HUNT_CAP}'
            )
            raise RequestHumanTakeover
        cave_total = sum(n for _, n in caves)
        if cave_total > MANAGER_CAVE_CAP:
            logger.critical(
                f'圣石洞穴 total = {cave_total} runs, '
                f'exceeds shared daily cap {MANAGER_CAVE_CAP}'
            )
            raise RequestHumanTakeover

        shared_plan = [
            (key, diff, times)
            for key, diff, times in (
                ('field', field_diff, field),
                ('coin', coin_diff, coin),
                ('slime', slime_diff, slime),
            )
            if times > 0
        ]
        cave_plan = [(cave, cave_diff, times) for cave, times in caves if times > 0]
        return shared_plan, cave_plan

    def manager_ocr_line(self, area):
        """
        Read a single text line via pure ONNX OCR with fault tolerance.

        Args:
            area (tuple): `(x1, y1, x2, y2)`.

        Returns:
            str: Recognized text, or empty string on failure.
        """
        try:
            image = self.image_crop(area)
            result = OCR_MODEL.cnocr.atomic_ocr_for_single_lines([image])
            if not result or not result[0]:
                return ''
            return ''.join(result[0]).strip()
        except Exception as exc:
            logger.warning(f'OCR failed for area {area}: {exc}')
            return ''

    @staticmethod
    def manager_parse_count(text):
        """
        Extract the first integer from a stepper count label.

        Args:
            text (str): Raw OCR text such as `'5次'`.

        Returns:
            int | None: Parsed count, or `None` if no digits exist.
        """
        match = _COUNT_RE.search(text or '')
        return int(match.group(1)) if match else None

    def manager_find_row_once(self, key):
        """
        Locate a row card on the current frame without scrolling.

        Args:
            key (str): `'field'` / `'coin'` / `'slime'` / `'cave'`.

        Returns:
            tuple[int | None, bool]: `(y0, active)` where `y0` is the card top.
        """
        image = self.device.image
        if image is None:
            return None, False
        row_tpl = MANAGER_ROW_SPECS[key][0]
        row_tpl.ensure_template()
        tpl = row_tpl.image
        x1, y1, x2, y2 = MANAGER_ROW_SEARCH_AREA
        roi = image[y1:y2, x1:x2]
        if roi.shape[0] < tpl.shape[0] or roi.shape[1] < tpl.shape[1]:
            return None, False
        res = cv2.matchTemplate(roi, tpl, cv2.TM_CCOEFF_NORMED)
        _, max_val, _, max_loc = cv2.minMaxLoc(res)
        if max_val < MANAGER_ROW_MATCH_THRESHOLD:
            return None, False
        y0 = y1 + int(max_loc[1]) - MANAGER_ROW_TEMPLATE_Y_OFFSET
        title_box = (206, max(0, y0 + 8), 360, min(image.shape[0], y0 + 38))
        active = self.ui_bright_count(title_box, MANAGER_ROW_TITLE_LUMA) >= MANAGER_ROW_TITLE_PIXELS
        return y0, active

    def manager_find_row(self, key, allow_scroll=True):
        """
        Locate a row card, optionally scrolling back to the list top once.

        Pages:
            in: page_manager
            out: page_manager

        Args:
            key (str): `'field'` / `'coin'` / `'slime'` / `'cave'`.
            allow_scroll (bool): Scroll up once if not visible on current view.

        Returns:
            tuple[int | None, bool]: `(y0, active)`.
        """
        y0, active = self.manager_find_row_once(key)
        if y0 is not None or not allow_scroll:
            return y0, active
        logger.info(f'Row {key} not visible, scroll up to list top')
        self.device.swipe_vector(
            (MANAGER_LIST_SCROLL_TOP_END[0] - MANAGER_LIST_SCROLL_TOP_START[0],
             MANAGER_LIST_SCROLL_TOP_END[1] - MANAGER_LIST_SCROLL_TOP_START[1]),
            box=(200, 120, 1180, 620),
            random_range=(0, 0, 0, 0),
        )
        self.wait_until_still((200, 100, 1100, 620), timeout=2)
        return self.manager_find_row_once(key)

    def manager_row_matches_target(self, y0, difficulty, cave=None):
        """
        Check whether a row's subtitle already shows the target difficulty and cave.

        Args:
            y0 (int): Card top y.
            difficulty (str): `'Normal'` / `'Hard'` / `'VeryHard'`.
            cave (str | None): Optional cave key for `'cave'`.

        Returns:
            bool: True if subtitle matches.
        """
        sub = self.manager_ocr_line((204, y0 + 46, 530, y0 + 74))
        matched_diff = None
        for diff_key, zh_label in (('VeryHard', '极难'), ('Hard', '困难'), ('Normal', '普通')):
            if zh_label in sub:
                matched_diff = diff_key
                break
        if matched_diff != difficulty:
            return False
        if cave is not None:
            keywords = MANAGER_CAVE_SPECS[cave][1]
            if not any(kw in sub for kw in keywords):
                return False
        return True

    def manager_modal_diff_selected(self, diff, is_tall):
        """
        Check whether a difficulty button inside the settings modal is blue (selected).

        Args:
            diff (str): `'Normal'` / `'Hard'` / `'VeryHard'`.
            is_tall (bool): True for field/cave tall modal.

        Returns:
            bool: True if selected.
        """
        x1, x2, _ = MANAGER_DIFF_X[diff]
        y1, y2, _ = MANAGER_DIFF_Y[is_tall]
        patch = self.image_crop((x1, y1, x2, y2))
        mean_rgb = patch.mean(axis=(0, 1))
        return float(mean_rgb[2]) >= 85.0 and float(mean_rgb[2] - mean_rgb[0]) >= 25.0

    def manager_modal_ok_enabled(self, is_tall):
        """
        Check whether the modal's 确认 button is enabled (bright).

        Args:
            is_tall (bool): True for field/cave tall modal.

        Returns:
            bool: True if clickable.
        """
        y1, y2, _ = MANAGER_MODAL_BTN_Y[is_tall]
        area = (MANAGER_MODAL_OK_X[0], y1, MANAGER_MODAL_OK_X[1], y2)
        return self.ui_bright_count(area, MANAGER_MODAL_OK_LUMA) >= MANAGER_MODAL_OK_PIXELS

    def manager_click_modal_cancel(self, modal_asset, is_tall):
        """
        Click 取消 on an open settings modal and wait for it to close.

        Args:
            modal_asset (Button): Modal title template.
            is_tall (bool): True for field/cave tall modal.
        """
        cy = MANAGER_MODAL_BTN_Y[is_tall][2]
        cx = MANAGER_MODAL_CANCEL_X[2]
        if self.appear(modal_asset, offset=(20, 20)):
            self.device.click_minitouch(cx, cy)  # alas-lint: allow - guarded by modal_asset appear() above
            self.wait_until_disappear(modal_asset, offset=(20, 20),
                                      timeout=MANAGER_MODAL_CLOSE_TIMEOUT, settle=2)

    def manager_select_diff_in_modal(self, diff, is_tall):
        """
        Select a difficulty tab inside the settings modal and verify blue highlight.

        Args:
            diff (str): `'Normal'` / `'Hard'` / `'VeryHard'`.
            is_tall (bool): True for field/cave tall modal.

        Returns:
            bool: True if blue highlight is active.
        """
        if self.manager_modal_diff_selected(diff, is_tall):
            return True
        cx = MANAGER_DIFF_X[diff][2]
        cy = MANAGER_DIFF_Y[is_tall][2]
        press = Timer(2)
        for _ in self.loop(timeout=6):
            if self.manager_modal_diff_selected(diff, is_tall):
                return True
            if press.reached():
                press.reset()
                self.device.click_minitouch(cx, cy)  # alas-lint: allow - verified by blue highlight on next round
        return False

    def manager_cave_radio_selected(self, cy):
        """Whether the cave radio dot at row center `cy` is lit white."""
        return self.ui_bright_count((350, cy - 15, 380, cy + 15),
                                    MANAGER_CAVE_RADIO_LUMA) >= MANAGER_CAVE_RADIO_PIXELS

    def manager_find_cave_slot(self, cave):
        """
        Find the visible slot center y matching `cave` inside the cave modal.

        Args:
            cave (str): Cave key.

        Returns:
            int | None: Center y of matching row, or None.
        """
        keywords = MANAGER_CAVE_SPECS[cave][1]
        for cy in MANAGER_CAVE_ROW_YS:
            text = self.manager_ocr_line((380, cy - 16, 520, cy + 16))
            if any(kw in text for kw in keywords):
                return cy
        return None

    def manager_select_cave_in_modal(self, cave):
        """
        Scroll and select the requested cave element inside the cave settings modal.

        Args:
            cave (str): `'fire'` / `'water'` / `'wind'` / `'light'` / `'dark'`.

        Returns:
            bool: True if the cave's radio dot is selected.
        """
        target_idx = MANAGER_CAVE_ORDER.index(cave)
        scroll_up_content = target_idx <= 1
        for attempt in range(MANAGER_CAVE_SCROLL_TRIES + 1):
            cy = self.manager_find_cave_slot(cave)
            if cy is not None:
                if self.manager_cave_radio_selected(cy):
                    return True
                press = Timer(2)
                for _ in self.loop(timeout=5):
                    if self.manager_cave_radio_selected(cy):
                        return True
                    if press.reached():
                        press.reset()
                        self.device.click_minitouch(440, cy)  # alas-lint: allow - verified by radio brightness check
                return False
            if attempt >= MANAGER_CAVE_SCROLL_TRIES:
                break
            start = MANAGER_CAVE_SWIPE_TOP if scroll_up_content else MANAGER_CAVE_SWIPE_BOTTOM
            end = MANAGER_CAVE_SWIPE_BOTTOM if scroll_up_content else MANAGER_CAVE_SWIPE_TOP
            self.device.swipe_vector(
                (end[0] - start[0], end[1] - start[1]),
                box=(340, 230, 920, 540),
                random_range=(0, 0, 0, 0),
            )
            self.wait_until_still((340, 230, 920, 540), timeout=2)
        logger.warning(f'Could not find {MANAGER_CAVE_SPECS[cave][0]} in cave modal')
        return False

    def manager_configure_row(self, key, y0, difficulty, cave=None):
        """
        Open a row's settings modal, pick difficulty (with fallback) and cave, confirm.

        Pages:
            in: page_manager
            out: page_manager

        Args:
            key (str): `'field'` / `'coin'` / `'slime'` / `'cave'`.
            y0 (int): Card top y.
            difficulty (str): Desired difficulty.
            cave (str | None): Cave key when `key == 'cave'`.

        Returns:
            bool: True if confirmed successfully.
        """
        _, modal_asset, label, is_tall = MANAGER_ROW_SPECS[key]
        opened = False
        for _ in range(MANAGER_MODAL_OPEN_TRIES):
            if self.appear(modal_asset, offset=(20, 20)):
                opened = True
                break
            self.device.click_minitouch(380, y0 + 60)  # alas-lint: allow - verified by modal_asset appear below
            if self.wait_until_appear(modal_asset, offset=(20, 20),
                                      timeout=MANAGER_MODAL_OPEN_TIMEOUT, settle=2):
                opened = True
                break
        if not opened:
            logger.warning(f'{label} settings modal did not open')
            return False

        candidates = MANAGER_DIFF_FALLBACKS.get(difficulty, ('Normal',))
        ok_cy = MANAGER_MODAL_BTN_Y[is_tall][2]
        ok_cx = MANAGER_MODAL_OK_X[2]
        for cand in candidates:
            if not self.manager_select_diff_in_modal(cand, is_tall):
                continue
            if cave is not None and not self.manager_select_cave_in_modal(cave):
                self.manager_click_modal_cancel(modal_asset, is_tall)
                return False
            self.wait_until_still((MANAGER_MODAL_OK_X[0], ok_cy - 18,
                                   MANAGER_MODAL_OK_X[1], ok_cy + 18), timeout=1)
            if self.manager_modal_ok_enabled(is_tall):
                if cand != difficulty:
                    logger.warning(f'{label}: {difficulty} locked, falling back to {cand}')
                self.device.click_minitouch(ok_cx, ok_cy)  # alas-lint: allow - verified by modal disappear below
                return self.wait_until_disappear(modal_asset, offset=(20, 20),
                                                 timeout=MANAGER_MODAL_CLOSE_TIMEOUT, settle=2)
            logger.warning(f'{label}: {cand} is locked (确认 disabled)')

        logger.warning(f'{label}: no unlocked difficulty available, cancel')
        self.manager_click_modal_cancel(modal_asset, is_tall)
        return False

    def manager_press_stepper(self, y0, x, cy_offset):
        """
        Press a row stepper button and wait until the count area changes.

        Args:
            y0 (int): Card top y.
            x (int): Button x.
            cy_offset (int): Button y offset from `y0`.

        Returns:
            bool: True if the count area visually redrew.
        """
        count_area = (920, y0 + 10, 985, y0 + 36)
        if self.device.image is None:
            return False
        before = crop(self.device.image, count_area, copy=False).astype(np.int16)
        self.device.click_minitouch(x, y0 + cy_offset)  # alas-lint: allow - verified by pixel change in count area
        for _ in self.loop(timeout=MANAGER_STEP_TIMEOUT):
            after = crop(self.device.image, count_area, copy=False).astype(np.int16)
            if np.abs(after - before).max() > 8:
                self.wait_until_still(count_area, timeout=1)
                return True
        return False

    def manager_read_row_count(self, y0):
        """Read the numeric run count displayed on row `y0`."""
        return self.manager_parse_count(self.manager_ocr_line((920, y0 + 10, 985, y0 + 36)))

    def manager_clear_row_times(self, y0):
        """Reset row `y0` count to 0 using MIN if needed."""
        current = self.manager_read_row_count(y0)
        if current == 0:
            return True
        self.manager_press_stepper(y0, 837, 63)
        return self.manager_read_row_count(y0) in (0, None)

    def manager_set_row_times(self, y0, target):
        """
        Adjust a row's stepper to `target`, detecting resource caps cleanly.

        Pages:
            in: page_manager
            out: page_manager

        Args:
            y0 (int): Card top y.
            target (int): Desired run count (>= 0).

        Returns:
            tuple[int, bool]: `(reached_count, capped)`.
        """
        if target <= 0:
            self.manager_clear_row_times(y0)
            return 0, False

        current = self.manager_read_row_count(y0)
        if current is None or current > target:
            self.manager_press_stepper(y0, 837, 63)
            current = self.manager_read_row_count(y0) or 0
        if current == target:
            return current, False

        no_change = 0
        clicks = 0
        for _ in range(target + MANAGER_MAX_STEP_EXTRA):
            if current >= target:
                return current, False
            if clicks and clicks % MANAGER_CLICK_BURST == 0:
                self.device.click_record_clear()
            clicks += 1
            diff = target - current
            changed = self.manager_press_stepper(y0, 989, 63) if diff >= 10 else self.manager_press_stepper(y0, 1089, 24)
            if self.ui_page_appear(page_manager, offset=(20, 20)):
                new_val = self.manager_read_row_count(y0)
                if changed and new_val is not None and new_val != current:
                    current = new_val
                    no_change = 0
                    continue
                if changed and new_val is None:
                    current = current + (10 if diff >= 10 else 1)
                    no_change = 0
                    continue
                no_change += 1
                if no_change >= MANAGER_STEP_NO_CHANGE_MAX:
                    logger.info(f'Row stepper capped at {current} (wanted {target})')
                    return current, True
                continue
            logger.warning('Left 每日结算 while stepping row count')
            return 0, False

        return current, current < target
