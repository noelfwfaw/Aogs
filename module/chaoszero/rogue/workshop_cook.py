# -*- coding: utf-8 -*-
"""Season Workshop cooking and unknown-dish auto-learning handlers.

Provides `RogueWorkshopCook` mixin methods shared by Workshop Cooking and
Rogue rest-point cooking (`rogue_cook_learn_unknown`), plus Workshop dish
crafting prioritizing unresearched dishes (`rogue_workshop_cook_dishes`).
"""

import numpy as np

from module.base.timer import Timer
from module.chaoszero.assets import (
    DIALOG_CONFIRM, ROGUE_CLICK_CLOSE, ROGUE_COOK_TITLE,
    WORKSHOP_COOK_LEARN_BTN, WORKSHOP_COOK_RESEARCH_DONE, WORKSHOP_COOK_UNLEARNED,
)
from module.chaoszero.chaoszero_ui import CLICK_CLOSE_POINT, REWARD_CLOSE_POINT
from module.chaoszero.rogue.cooking import (
    COOK_CRAFT_BTN_POINT, COOK_FILTER_BOX_AREA, COOK_FILTER_BOX_POINT,
    COOK_LIST_DRAG, COOK_ROW_CLICK_X, COOK_ROW_COUNT_X, COOK_ROW_NAME_X,
    COOK_ROW_SEL_X, ROW_SELECTED_GREEN_MIN, _row_selected_green, match_dish_name,
)
from module.chaoszero.rogue.workshop_missions import (
    COOK_VIEWPORT_BOTTOM, detect_cook_row_ys, is_unknown_dish_row,
    research_done_pixels, select_workshop_cook_dish,
)
from module.chaoszero.rogue.workshop_state import decrement_mission_dish, workshop_state_path
from module.logger import logger

# Workshop Cooking UI geometry (1280x720)
COOK_ALL_TAB_AREA = (49, 96, 113, 149)
COOK_ALL_TAB_POINT = (81, 122)
COOK_ALL_TAB_ACTIVE_G = 112.0
COOK_BOOK_ICON_AREA = (940, 12, 995, 58)
COOK_BOOK_ICON_BRIGHT_MIN = 500
COOK_BOOK_CURRENCY_AREA = (1040, 18, 1115, 52)
COOK_LEARN_COST_AREA = (1182, 636, 1238, 670)
COOK_LEARN_RED_DIFF = 45.0
COOK_LIST_DRAG_UP = ((215, 240), (215, 560))
COOK_LIST_VIEWPORT = (48, 210, 392, 618)

WORKSHOP_LEARN_MAX_SCROLLS = 4
WORKSHOP_LEARN_MAX_DISHES = 8
WORKSHOP_COOK_MAX_SCROLLS = 3
WORKSHOP_COOK_MAX_CRAFTS = 30
RESEARCH_TEMPLATE_BASE_Y = 320


def _cook_row_selected(image: np.ndarray, y0: int) -> bool:
    """Return whether dish row at `y0` is selected (handles learned and dark unknown rows)."""
    if image is None or image.ndim < 3:
        return False
    if _row_selected_green(image, COOK_ROW_SEL_X, y0) >= ROW_SELECTED_GREEN_MIN:
        return True
    top_border = image[max(0, y0):min(image.shape[0], y0 + 4), 60:380, 1]
    return bool(top_border.size and float(top_border.mean()) >= 120.0)


class RogueWorkshopCook:
    """Mixin for unknown-dish learning and Workshop Cooking crafting."""

    def _workshop_cfg_bool(self, attr: str, default: bool = True) -> bool:
        """Read a boolean ChaoszeroRogue config option safely."""
        if hasattr(self, '_cook_cfg_bool'):
            return self._cook_cfg_bool(attr, default)
        cfg = getattr(getattr(self, 'config', None), 'ChaoszeroRogue', None)
        val = getattr(cfg, attr, default) if cfg is not None else default
        return bool(val) if isinstance(val, (bool, int)) else default

    def _cook_has_book_counter(self, image: np.ndarray) -> bool:
        """Return whether the top-right recipe-book currency widget is visible."""
        if image is None or image.ndim < 3:
            return False
        x1, y1, x2, y2 = COOK_BOOK_ICON_AREA
        patch = image[y1:y2, x1:x2]
        return bool(patch.size and int(np.count_nonzero(patch.max(axis=2) > 130)) >= COOK_BOOK_ICON_BRIGHT_MIN)

    def _cook_read_int(self, image: np.ndarray, area: tuple[int, int, int, int]) -> int | None:
        """Read an integer from `area` via the shared CardReader OCR."""
        if image is None or image.ndim < 3:
            return None
        text = self._cook_reader().read_name(image, area, scale=2, raw=True) or ''
        digits = ''.join(ch for ch in text if ch.isdigit())
        return int(digits) if digits else None

    def _cook_learn_cost_is_red(self, image: np.ndarray) -> bool:
        """Return True when the learn cost digits are rendered in red (unaffordable)."""
        if image is None or image.ndim < 3:
            return True
        x1, y1, x2, y2 = COOK_LEARN_COST_AREA
        patch = image[y1:y2, x1:x2]
        if not patch.size:
            return True
        bright = patch[patch.max(axis=2) > 120]
        if len(bright) < 8:
            return False
        return float((bright[:, 0].astype(float) - bright[:, 1].astype(float)).mean()) > COOK_LEARN_RED_DIFF

    def _cook_is_all_tab_active(self, image: np.ndarray) -> bool:
        """Return whether the leftmost All category tab is highlighted."""
        if image is None or image.ndim < 3:
            return True
        x1, y1, x2, y2 = COOK_ALL_TAB_AREA
        return float(image[y1:y2, x1:x2, 1].mean()) >= COOK_ALL_TAB_ACTIVE_G

    def _cook_filter_checked(self, image: np.ndarray) -> bool:
        """Return whether the craftable-only checkbox is checked."""
        if hasattr(self, '_cook_filter_is_on'):
            return self._cook_filter_is_on(image)
        if image is None or image.ndim < 3:
            return False
        x1, y1, x2, y2 = COOK_FILTER_BOX_AREA
        return float(image[y1:y2, x1:x2, 1].mean()) >= 90.0

    def _cook_row_research_done(self, image: np.ndarray, y0: int) -> bool:
        """Check research-done badge via fast RGB gate with template fallback on borderline counts."""
        px = research_done_pixels(image, y0)
        if px >= 200:
            return True
        if px < 80:
            return False
        dy = y0 - RESEARCH_TEMPLATE_BASE_Y
        return bool(self.appear(WORKSHOP_COOK_RESEARCH_DONE, offset=(-10, dy - 10, 10, dy + 10), similarity=0.82))

    def _workshop_scan_cook_rows(self, image: np.ndarray) -> list[dict]:
        """Scan visible dish rows on `ROGUE_COOK_TITLE` with unknown and research flags."""
        reader, rows = self._cook_reader(), []
        for idx, y0 in enumerate(detect_cook_row_ys(image)):
            unknown = is_unknown_dish_row(image, y0)
            dish = match_dish_name(reader.read_name(
                image, (COOK_ROW_NAME_X[0], y0 + 2, COOK_ROW_NAME_X[1], min(COOK_VIEWPORT_BOTTOM, y0 + 38)),
                scale=2, raw=True,
            ))
            count = 0
            if not unknown:
                cnt_raw = reader.read_name(
                    image, (COOK_ROW_COUNT_X[0], y0 + 54, COOK_ROW_COUNT_X[1], min(COOK_VIEWPORT_BOTTOM, y0 + 88)),
                    scale=2, raw=True,
                ) or ''
                digits = ''.join(ch for ch in cnt_raw if ch.isdigit())
                count = int(digits) if digits else 0
            rows.append({
                'idx': idx, 'y0': y0, 'y': min(COOK_VIEWPORT_BOTTOM - 12, y0 + 46),
                'dish': dish, 'count': count, 'unknown': unknown,
                'selected': _cook_row_selected(image, y0),
                'research_done': False if unknown else self._cook_row_research_done(image, y0),
            })
        return rows

    def _cook_handle_common_popups(self, press: Timer) -> bool:
        """Dismiss shared cooking modals and reward popups based on current frame."""
        if self.rogue_cook_confirm_appear():
            return self.handle_rogue_cook_confirm(press)
        if self.appear_then_click(DIALOG_CONFIRM, offset=(20, 20), interval=2):
            return True
        if self.reward_appear():
            if press.reached():
                press.reset()
                self.reward_close()
            return True
        if self.appear(ROGUE_CLICK_CLOSE, offset=(20, 20), similarity=0.85):
            if press.reached():
                press.reset()
                self.device.click_record_clear()
                self.tap_point(*CLICK_CLOSE_POINT, name='WORKSHOP_COOK_CLICK_CLOSE')
            return True
        return bool(self.ui_additional())

    def _workshop_prepare_cook_list(self, want_filter: bool) -> bool:
        """Ensure All tab is active and craftable-only filter matches `want_filter`.

        Pages:
            in: ROGUE_COOK_TITLE
            out: ROGUE_COOK_TITLE
        """
        press = Timer(1.2, count=1)
        for _ in self.loop(skip_first=False, timeout=12):
            if self._cook_handle_common_popups(press):
                continue
            if self.appear(ROGUE_COOK_TITLE, offset=(20, 20), similarity=0.88):
                image = self.device.image
                all_active = self._cook_is_all_tab_active(image)
                if all_active and self._cook_filter_checked(image) == want_filter:
                    return True
                if not press.reached():
                    continue
                press.reset()
                self.device.click_record_clear()
                if not all_active:
                    self.tap_point(*COOK_ALL_TAB_POINT, name='WORKSHOP_COOK_TAB_ALL')
                elif hasattr(self, '_cook_toggle_filter'):
                    self._cook_toggle_filter(enable=want_filter, image=image)
                else:
                    self.tap_point(*COOK_FILTER_BOX_POINT, name='WORKSHOP_COOK_FILTER')
        logger.warning('Prepare cooking list filter=%s timed out' % want_filter)
        return False

    def _workshop_scroll_cook_list(self, drag_points, max_steps: int, tag: str) -> None:
        """Scroll the dish list up or down until stable or `max_steps` reached.

        Pages:
            in: ROGUE_COOK_TITLE
            out: ROGUE_COOK_TITLE
        """
        x1, y1, x2, y2 = COOK_LIST_VIEWPORT
        prev_patch, steps = None, 0
        drag_timer, popup_press = Timer(0.8, count=1), Timer(1.0, count=1)
        for _ in self.loop(skip_first=False, timeout=max_steps * 3 + 4):
            if self.appear(ROGUE_COOK_TITLE, offset=(20, 20), similarity=0.88):
                patch = self.device.image[y1:y2, x1:x2]
                if prev_patch is not None:
                    diff = int(np.count_nonzero(np.abs(patch.astype(int) - prev_patch.astype(int)).max(axis=2) > 20))
                    if diff < 120:
                        return
                if steps >= max_steps:
                    return
                if not drag_timer.reached():
                    continue
                drag_timer.reset()
                prev_patch, steps = patch.copy(), steps + 1
                self.device.stuck_record_clear()
                self.device.click_record_clear()
                self.device.drag(drag_points[0], drag_points[1], point_random=(0, 0, 0, 0), hold_duration=0.25, name=tag)
                continue
            self._cook_handle_common_popups(popup_press)

    def _workshop_try_learn_selected(self, currency: int | None) -> str:
        """Verify right panel for an unlearned dish and click Learn if affordable.

        Pages:
            in: ROGUE_COOK_TITLE (unknown row selected)
            out: ROGUE_COOK_TITLE
        """
        press, settle, idle_close = Timer(1.2, count=1), Timer(1.5, count=2), Timer(2.0, count=2)
        clicked_learn, saw_away = False, False
        for _ in self.loop(skip_first=False, timeout=14):
            if self._cook_handle_common_popups(press):
                if clicked_learn:
                    saw_away = True
                settle.reset()
                idle_close.reset()
                continue
            if self.appear(ROGUE_COOK_TITLE, offset=(20, 20), similarity=0.88):
                idle_close.reset()
                unlearned = self.appear(WORKSHOP_COOK_UNLEARNED, offset=(20, 20), similarity=0.85)
                learn_btn = self.appear(WORKSHOP_COOK_LEARN_BTN, offset=(20, 20), similarity=0.85)
                if clicked_learn:
                    if not unlearned and not learn_btn:
                        return 'learned'
                    if settle.reached():
                        return 'learned' if saw_away else 'unaffordable'
                    continue
                if not unlearned or not learn_btn:
                    if settle.reached():
                        return 'not_unlearned'
                    continue
                image = self.device.image
                cost = self._cook_read_int(image, COOK_LEARN_COST_AREA)
                if self._cook_learn_cost_is_red(image) or (currency is not None and cost and currency < cost):
                    return 'unaffordable'
                if press.reached():
                    press.reset()
                    settle.reset()
                    clicked_learn = True
                    self.device.stuck_record_clear()
                    self.device.click_record_clear()
                    logger.info('Click Learn unknown dish (currency=%s, cost=%s)' % (currency, cost))
                    self.tap_point(*COOK_CRAFT_BTN_POINT, name='WORKSHOP_COOK_LEARN')
                continue
            if clicked_learn:
                saw_away = True
            if idle_close.reached() and press.reached():
                press.reset()
                idle_close.reset()
                self.device.click_record_clear()
                self.tap_point(*REWARD_CLOSE_POINT, name='WORKSHOP_LEARN_DISMISS')
        return 'learned' if clicked_learn and saw_away else 'unaffordable'

    def _workshop_select_row_and_wait(self, row_y: int, row_idx: int) -> bool:
        """Tap dish row at `row_y` and wait until it becomes highlighted.

        Pages:
            in: ROGUE_COOK_TITLE
            out: ROGUE_COOK_TITLE
        """
        press = Timer(1.2, count=1)
        for _ in self.loop(skip_first=False, timeout=8):
            if self._cook_handle_common_popups(press):
                continue
            if self.appear(ROGUE_COOK_TITLE, offset=(20, 20), similarity=0.88):
                ys = detect_cook_row_ys(self.device.image)
                if 0 <= row_idx < len(ys) and _cook_row_selected(self.device.image, ys[row_idx]):
                    return True
                if press.reached():
                    press.reset()
                    self.device.click_record_clear()
                    self.tap_point(COOK_ROW_CLICK_X, row_y, name='WORKSHOP_COOK_ROW')
        return False

    def rogue_cook_learn_unknown(self, in_workshop: bool = False) -> int:
        """Auto-learn affordable unknown dishes on the cooking screen.

        Pages:
            in: ROGUE_COOK_TITLE
            out: ROGUE_COOK_TITLE
        """
        if not self._workshop_cfg_bool('RogueCookingAutoLearn', True) or not self.rogue_cook_page_appear():
            return 0
        image = self.device.image
        has_counter = self._cook_has_book_counter(image)
        if not has_counter and not in_workshop:
            return 0
        currency = self._cook_read_int(image, COOK_BOOK_CURRENCY_AREA) if has_counter else None
        if currency == 0 or not self._workshop_prepare_cook_list(want_filter=False):
            return 0

        learned, checked_indices = 0, set()
        self._workshop_scroll_cook_list(COOK_LIST_DRAG, WORKSHOP_LEARN_MAX_SCROLLS, 'WORKSHOP_LEARN_SCROLL_BOT')
        for _ in range(WORKSHOP_LEARN_MAX_DISHES):
            self.device.stuck_record_clear()
            rows = self._workshop_scan_cook_rows(self.device.image)
            unknown_rows = [r for r in rows if r['unknown'] and r['idx'] not in checked_indices]
            if not unknown_rows:
                break
            target = unknown_rows[0]
            self._workshop_select_row_and_wait(target['y'], target['idx'])
            outcome = self._workshop_try_learn_selected(currency)
            if outcome == 'learned':
                learned += 1
                checked_indices.clear()
                currency = self._cook_read_int(self.device.image, COOK_BOOK_CURRENCY_AREA) if has_counter else None
                logger.info('Learned unknown dish #%s (remaining currency=%s)' % (learned, currency))
                if currency == 0:
                    break
                self._workshop_scroll_cook_list(COOK_LIST_DRAG, 2, 'WORKSHOP_LEARN_SCROLL_BOT')
            else:
                checked_indices.add(target['idx'])
                if outcome == 'unaffordable' and len(checked_indices) >= len([r for r in rows if r['unknown']]):
                    logger.info('Remaining unknown dishes are unaffordable (currency=%s)' % currency)
                    break

        if not in_workshop:
            self._workshop_scroll_cook_list(COOK_LIST_DRAG_UP, WORKSHOP_LEARN_MAX_SCROLLS, 'WORKSHOP_LEARN_SCROLL_TOP')
        return learned

    def _workshop_craft_verified(self, rows: list[dict], row_idx: int, before_count: int, dish_name: str | None) -> bool:
        """Return True if craftable count dropped or `dish_name` disappeared under craftable filter."""
        if dish_name:
            matched = next((r for r in rows if r['dish'] == dish_name), None)
            if matched is None or matched['count'] < before_count:
                return True
        return 0 <= row_idx < len(rows) and rows[row_idx]['count'] < before_count

    def _workshop_craft_selected_once(self, row_idx: int, before_count: int, dish_name: str | None = None) -> bool:
        """Click Craft on the selected dish and wait for confirmation/result popups.

        Pages:
            in: ROGUE_COOK_TITLE (selected craftable dish)
            out: ROGUE_COOK_TITLE
        """
        press, idle_close = Timer(1.5, count=1), Timer(2.0, count=2)
        settle, retry_click = Timer(1.2, count=2), Timer(3.0, count=2)
        clicks, saw_transition = 0, False
        for _ in self.loop(skip_first=False, timeout=16):
            if self._cook_handle_common_popups(press):
                if clicks > 0:
                    saw_transition = True
                settle.reset()
                idle_close.reset()
                continue
            if self.appear(ROGUE_COOK_TITLE, offset=(20, 20), similarity=0.88):
                idle_close.reset()
                if self.appear(WORKSHOP_COOK_UNLEARNED, offset=(20, 20), similarity=0.85) or self.appear(
                    WORKSHOP_COOK_LEARN_BTN, offset=(20, 20), similarity=0.85
                ):
                    return False
                if clicks > 0 and saw_transition and settle.reached():
                    return True
                if clicks > 0 and retry_click.reached():
                    rows = self._workshop_scan_cook_rows(self.device.image)
                    if self._workshop_craft_verified(rows, row_idx, before_count, dish_name):
                        return True
                    if clicks >= 2:
                        return False
                if clicks == 0 or (retry_click.reached() and clicks < 2):
                    if not self._cook_craft_button_lit(self.device.image):
                        return False
                    if press.reached():
                        press.reset()
                        retry_click.reset()
                        settle.reset()
                        clicks += 1
                        self.device.stuck_record_clear()
                        self.device.click_record_clear()
                        self.tap_point(*COOK_CRAFT_BTN_POINT, name='WORKSHOP_COOK_CRAFT')
                continue
            if clicks > 0:
                saw_transition = True
            if idle_close.reached() and press.reached():
                press.reset()
                idle_close.reset()
                self.device.click_record_clear()
                self.tap_point(*REWARD_CLOSE_POINT, name='WORKSHOP_CRAFT_DISMISS')
        return clicks > 0 and saw_transition

    def _workshop_find_craft_pick(self, mission_names: list[str]):
        """Find best craftable dish, scrolling down if needed to prefer unresearched rows."""
        rows = self._workshop_scan_cook_rows(self.device.image)
        pick = select_workshop_cook_dish(rows, mission_dishes=mission_names)
        if pick is not None and not pick['research_done']:
            return pick
        scrolled = 0
        if len([r for r in rows if r['count'] > 0 and not r['unknown']]) >= 4:
            for _ in range(WORKSHOP_COOK_MAX_SCROLLS):
                self._workshop_scroll_cook_list(COOK_LIST_DRAG, 1, 'WORKSHOP_COOK_SCROLL')
                scrolled += 1
                cand = select_workshop_cook_dish(self._workshop_scan_cook_rows(self.device.image), mission_dishes=mission_names)
                if cand is not None and not cand['research_done']:
                    return cand
        if scrolled > 0:
            self._workshop_scroll_cook_list(COOK_LIST_DRAG_UP, scrolled + 1, 'WORKSHOP_COOK_SCROLL_TOP')
            pick = select_workshop_cook_dish(self._workshop_scan_cook_rows(self.device.image), mission_dishes=mission_names)
        return pick

    def rogue_workshop_cook_dishes(self, count: int, mission_dishes: list[str] | None = None) -> int:
        """Auto-learn unknown dishes and craft up to `count` dishes in Workshop Cooking.

        Pages:
            in: ROGUE_COOK_TITLE
            out: ROGUE_COOK_TITLE
        """
        self._workshop_last_learned = 0
        if self._workshop_cfg_bool('RogueCookingAutoLearn', True):
            self._workshop_last_learned = self.rogue_cook_learn_unknown(in_workshop=True)
        target_crafts = max(0, min(int(count or 0), WORKSHOP_COOK_MAX_CRAFTS))
        if target_crafts <= 0 or not self._workshop_prepare_cook_list(want_filter=True):
            return 0
        mission_names = [(d.get('dish') if isinstance(d, dict) else str(d)) for d in (mission_dishes or ()) if d]
        state_path, cooked = workshop_state_path(self.config), 0
        for craft_idx in range(target_crafts):
            self.device.stuck_record_clear()
            self.device.click_record_clear()
            pick = self._workshop_find_craft_pick(mission_names)
            if pick is None:
                logger.warning('Workshop cooking stopped early (%s/%s): no craftable dish' % (cooked, target_crafts))
                break
            if not pick['selected']:
                self._workshop_select_row_and_wait(pick['y'], pick['idx'])
            logger.info('Workshop craft %s/%s: %s (research_done=%s, count=%s)'
                        % (craft_idx + 1, target_crafts, pick['dish'] or '?', pick['research_done'], pick['count']))
            if not self._workshop_craft_selected_once(pick['idx'], pick['count'], dish_name=pick['dish']):
                logger.warning('Workshop craft failed to verify for %s, stop' % (pick['dish'] or '?'))
                break
            cooked += 1
            if pick['dish'] and pick['dish'] in mission_names:
                decrement_mission_dish(state_path, pick['dish'], count=1)
        return cooked
