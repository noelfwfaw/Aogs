# -*- coding: utf-8 -*-
"""Season Workshop post-rogue automation mixin.

Runs after each completed Season Chaos run:
1. Enters Season Workshop from Season Hub / team / lobby.
2. Runs daily Material Dispatch (once per 02:00 reset day).
3. Scans and claims Workshop Progress missions, persisting dish targets.
4. Crafts Workshop cooking missions (preferring unresearched dishes) and
   auto-learns unknown dishes.
5. Syncs in-game bookmarks when mission dishes change, then exits to Season Hub.
"""

from module.base.timer import Timer
from module.chaoszero.assets import (
    DIALOG_CONFIRM, ROGUE_CLICK_CLOSE, ROGUE_COOK_BOOKMARK_TITLE, ROGUE_COOK_TITLE,
    ROGUE_MODE_ENTRY, ROGUE_SEASON_HUB_S6, WORKSHOP_COOK_BTN, WORKSHOP_DISPATCH_BTN,
    WORKSHOP_DISPATCH_IN_PROGRESS, WORKSHOP_DISPATCH_TITLE, WORKSHOP_ENTRY,
    WORKSHOP_PROGRESS_BTN, WORKSHOP_PROGRESS_TITLE, WORKSHOP_TITLE,
)
from module.chaoszero.chaoszero_ui import CLICK_CLOSE_POINT, REWARD_CLOSE_POINT
from module.chaoszero.page import page_main
from module.chaoszero.rogue.cooking import (
    BOOKMARK_DRAWER_CLOSE_POINT, BOTTOM_ORANGE_MIN, BOTTOM_RIGHT_ORANGE_AREA,
    PRIMARY_CONFIRM_POINT, _orange_pixels,
)
from module.chaoszero.rogue.entry import LOBBY_SEASON, WORLD_BACK_POINT
from module.chaoszero.rogue.workshop_cook import RogueWorkshopCook
from module.chaoszero.rogue.workshop_missions import (
    PROGRESS_BOTTOM_ROW_YS, PROGRESS_COUNT_X, PROGRESS_MILESTONE_BTN_AREA,
    PROGRESS_TITLE_X, PROGRESS_TOP_ROW_YS, WorkshopPlan, build_workshop_plan,
    classify_milestone_button, classify_mission_row_status, parse_mission_row,
)
from module.chaoszero.rogue.workshop_state import (
    get_mission_dishes, mark_dispatch_done, set_mission_dishes,
    should_check_dispatch, workshop_state_path,
)
from module.logger import logger

# Season Hub / Workshop Hub fallback tap coordinates (1280x720)
WORKSHOP_ENTRY_POINT = (1210, 120)
WORKSHOP_DISPATCH_POINT = (391, 335)
WORKSHOP_COOK_POINT = (798, 357)
WORKSHOP_PROGRESS_POINT = (78, 651)
WORKSHOP_BOOKMARK_POINT = (1020, 660)

# Material Dispatch slots (`y=132..272`, `284..424`, `436..576`)
DISPATCH_SLOT_YS = (132, 284, 436)
DISPATCH_SLOT_CLICK_X = 395
DISPATCH_SLOT_TEXT_X = (285, 535)
DISPATCH_ORANGE_BTN_AREA = (850, 610, 1250, 705)
DISPATCH_ORANGE_BTN_POINT = (1060, 660)
DISPATCH_ORANGE_MIN = 1200
DISPATCH_MAX_SLOT_TRIES = 4
DISPATCH_LOCKED_KEYWORDS = ('獲得研究', '获得研究', '研究資料', '研究资料', '解鎖', '解锁', '資料', '资料', '研究')
DISPATCH_ACTION_KEYWORDS = ('領取', '领取', '派遣', '確認', '确认', '全部')

# Workshop Progress layout (1280x720)
PROGRESS_MILESTONE_POINT = (204, 642)
PROGRESS_ROW_CLAIM_X = 1190
PROGRESS_SCROLL_DOWN = ((800, 560), (800, 260))
PROGRESS_SCROLL_UP = ((800, 260), (800, 560))
PROGRESS_MAX_ROUNDS = 10


class RogueWorkshop(RogueWorkshopCook):
    """Mixin implementing Season Workshop post-rogue automation."""

    def workshop_appear(self) -> bool:
        """Return whether the Workshop Main Hub is on screen."""
        return bool(self.appear(WORKSHOP_TITLE, offset=(20, 20), similarity=0.88))

    def workshop_any_page_appear(self) -> bool:
        """Return whether any Season Workshop screen is currently visible."""
        return bool(
            self.workshop_appear()
            or self.appear(WORKSHOP_DISPATCH_TITLE, offset=(20, 20), similarity=0.88)
            or self.appear(WORKSHOP_PROGRESS_TITLE, offset=(20, 20), similarity=0.88)
            or self.appear(ROGUE_COOK_TITLE, offset=(20, 20), similarity=0.88)
            or self.appear(ROGUE_COOK_BOOKMARK_TITLE, offset=(20, 20), similarity=0.88)
        )

    def _workshop_handle_popups(self, press: Timer) -> bool:
        """Handle reward popups, click-close overlays, and shared UI modals."""
        if self.reward_appear():
            if press.reached():
                press.reset()
                self.reward_close()
            return True
        if self.appear(ROGUE_CLICK_CLOSE, offset=(20, 20), similarity=0.85):
            if press.reached():
                press.reset()
                self.device.click_record_clear()
                self.tap_point(*CLICK_CLOSE_POINT, name='WORKSHOP_CLICK_CLOSE')
            return True
        if self.appear_then_click(DIALOG_CONFIRM, offset=(20, 20), interval=2):
            return True
        return bool(self.ui_additional())

    def _workshop_tap_throttled(self, press: Timer, point: tuple[int, int], name: str) -> None:
        """Clear click history and tap `point` when `press` cooldown has elapsed."""
        if press.reached():
            press.reset()
            self.device.click_record_clear()
            self.tap_point(*point, name=name)

    def _workshop_enter(self) -> bool:
        """Navigate from outside rogue screens into the Season Workshop Hub.

        Pages:
            in: team / season-diff / season-hub / page_main / workshop
            out: WORKSHOP_TITLE
        """
        press = Timer(2.0, count=1)
        for _ in self.loop(skip_first=False, timeout=30):
            if self.appear(WORKSHOP_TITLE, offset=(20, 20), similarity=0.88):
                return True
            if self._workshop_handle_popups(press):
                continue
            if self.appear(ROGUE_SEASON_HUB_S6, offset=(20, 20), similarity=0.88) or self.rogue_season_hub_appear():
                if self.appear_then_click(WORKSHOP_ENTRY, offset=(20, 20), similarity=0.85, interval=2):
                    continue
                self._workshop_tap_throttled(press, WORKSHOP_ENTRY_POINT, 'WORKSHOP_ENTRY_FALLBACK')
            elif (
                self.rogue_team_appear()
                or self.rogue_season_diff_appear()
                or self.appear(ROGUE_MODE_ENTRY, offset=(20, 20), similarity=0.92)
            ):
                self._workshop_tap_throttled(press, WORLD_BACK_POINT, 'WORKSHOP_TO_SEASON_HUB')
            elif self.ui_page_appear(page_main):
                self._workshop_tap_throttled(press, LOBBY_SEASON, 'WORKSHOP_LOBBY_SEASON')
            elif self.workshop_any_page_appear():
                self._workshop_tap_throttled(press, WORLD_BACK_POINT, 'WORKSHOP_SUBPAGE_BACK')
        logger.warning('Failed to enter Season Workshop within timeout')
        return False

    def _workshop_close_bookmark_screen(self, press: Timer) -> None:
        """Close the Bookmark drawer if open, else confirm or back out safely."""
        image = self.device.image
        if hasattr(self, '_bookmark_drawer_state') and self._bookmark_drawer_state(image) != 'closed':
            self._workshop_tap_throttled(press, BOOKMARK_DRAWER_CLOSE_POINT, 'WORKSHOP_BOOKMARK_DRAWER_CLOSE')
        elif _orange_pixels(image, BOTTOM_RIGHT_ORANGE_AREA) >= BOTTOM_ORANGE_MIN:
            self._workshop_tap_throttled(press, PRIMARY_CONFIRM_POINT, 'WORKSHOP_BOOKMARK_OK')
        else:
            self._workshop_tap_throttled(press, WORLD_BACK_POINT, 'WORKSHOP_BOOKMARK_BACK')

    def _workshop_back_to_hub(self, timeout: int = 18) -> bool:
        """Return from any Workshop sub-screen back to `WORKSHOP_TITLE`.

        Pages:
            in: Workshop sub-screen
            out: WORKSHOP_TITLE
        """
        press = Timer(1.8, count=1)
        for _ in self.loop(skip_first=False, timeout=timeout):
            if self.appear(WORKSHOP_TITLE, offset=(20, 20), similarity=0.88):
                return True
            if self._workshop_handle_popups(press):
                continue
            if self.appear(ROGUE_COOK_BOOKMARK_TITLE, offset=(20, 20), similarity=0.88):
                self._workshop_close_bookmark_screen(press)
            else:
                self._workshop_tap_throttled(press, WORLD_BACK_POINT, 'WORKSHOP_BACK_TO_HUB')
        logger.warning('Failed to return to Workshop Hub within timeout')
        return False

    def _workshop_open_subpage(self, entry_btn, fallback_point, target_title, tag: str) -> bool:
        """Open a sub-screen from Workshop Hub until `target_title` appears.

        Pages:
            in: WORKSHOP_TITLE
            out: target_title
        """
        press = Timer(2.0, count=1)
        for _ in self.loop(skip_first=False, timeout=18):
            if self.appear(target_title, offset=(20, 20), similarity=0.88):
                return True
            if self._workshop_handle_popups(press):
                continue
            if self.appear(WORKSHOP_TITLE, offset=(20, 20), similarity=0.88):
                if entry_btn is not None and self.appear_then_click(entry_btn, offset=(20, 20), similarity=0.85, interval=2):
                    continue
                self._workshop_tap_throttled(press, fallback_point, tag)
        logger.warning('Failed to open Workshop subpage %s' % tag)
        return False

    def _dispatch_slot_state(self, image, slot_idx: int) -> str:
        """Classify a Material Dispatch slot as `'in_progress'`, `'locked'`, or `'actionable'`."""
        y0 = DISPATCH_SLOT_YS[slot_idx]
        dy = y0 - DISPATCH_SLOT_YS[0]
        if self.appear(WORKSHOP_DISPATCH_IN_PROGRESS, offset=(-20, dy - 20, 20, dy + 20), similarity=0.85):
            return 'in_progress'
        text = self._cook_reader().read_name(
            image, (DISPATCH_SLOT_TEXT_X[0], y0 + 20, DISPATCH_SLOT_TEXT_X[1], y0 + 65), scale=2, raw=True
        ) or ''
        return 'locked' if any(kw in text for kw in DISPATCH_LOCKED_KEYWORDS) else 'actionable'

    def _dispatch_click_action_button(self, image) -> bool:
        """Tap an active orange or OCR-matched claim/dispatch confirmation button if shown."""
        if _orange_pixels(image, DISPATCH_ORANGE_BTN_AREA) >= DISPATCH_ORANGE_MIN:
            self.device.click_record_clear()
            self.tap_point(*DISPATCH_ORANGE_BTN_POINT, name='WORKSHOP_DISPATCH_CONFIRM')
            return True
        text = self._cook_reader().read_name(image, DISPATCH_ORANGE_BTN_AREA, scale=2, raw=True) or ''
        if any(kw in text for kw in DISPATCH_ACTION_KEYWORDS):
            self.device.click_record_clear()
            self.tap_point(*DISPATCH_ORANGE_BTN_POINT, name='WORKSHOP_DISPATCH_ACTION')
            return True
        return False

    def _workshop_handle_dispatch(self, state_path: str) -> bool:
        """Run daily Material Dispatch (claim & dispatch) and mark done only on verification.

        Pages:
            in: WORKSHOP_TITLE
            out: WORKSHOP_TITLE
        """
        if not self._workshop_cfg_bool('RogueWorkshopDispatch', True) or not should_check_dispatch(state_path):
            return False
        if not self._workshop_open_subpage(
            WORKSHOP_DISPATCH_BTN, WORKSHOP_DISPATCH_POINT, WORKSHOP_DISPATCH_TITLE, 'WORKSHOP_DISPATCH_OPEN'
        ):
            self._workshop_back_to_hub()
            return False

        verified, slot_tries = False, {0: 0, 1: 0, 2: 0}
        press, confirm = Timer(1.5, count=1), Timer(1.2, count=2)
        for _ in self.loop(skip_first=False, timeout=45):
            if self._workshop_handle_popups(press):
                confirm.reset()
                continue
            if self.appear(WORKSHOP_DISPATCH_TITLE, offset=(20, 20), similarity=0.88):
                image = self.device.image
                if press.reached() and self._dispatch_click_action_button(image):
                    press.reset()
                    confirm.reset()
                    continue
                states = [self._dispatch_slot_state(image, i) for i in range(len(DISPATCH_SLOT_YS))]
                actionable = [i for i, st in enumerate(states) if st == 'actionable']
                if not actionable and sum(1 for st in states if st == 'in_progress') >= 1:
                    if confirm.reached():
                        verified = True
                        break
                    continue
                confirm.reset()
                pending = [i for i in actionable if slot_tries[i] < DISPATCH_MAX_SLOT_TRIES]
                if not pending:
                    logger.warning('Material Dispatch slots remained unresolved: %s' % states)
                    break
                if press.reached():
                    press.reset()
                    slot = pending[0]
                    slot_tries[slot] += 1
                    self.device.stuck_record_clear()
                    self.device.click_record_clear()
                    logger.info('Tap Material Dispatch slot %s (%s/%s)' % (slot + 1, slot_tries[slot], DISPATCH_MAX_SLOT_TRIES))
                    self.tap_point(DISPATCH_SLOT_CLICK_X, DISPATCH_SLOT_YS[slot] + 70, name=f'WORKSHOP_DISPATCH_SLOT_{slot + 1}')
                continue
            if press.reached():
                press.reset()
                if not self._dispatch_click_action_button(self.device.image):
                    self.tap_point(*REWARD_CLOSE_POINT, name='WORKSHOP_DISPATCH_OVERLAY_CLOSE')

        if verified:
            mark_dispatch_done(state_path)
            logger.info('Daily Material Dispatch verified in progress -> marked done')
        else:
            logger.warning('Material Dispatch not verified complete; will retry next run')
        self._workshop_back_to_hub()
        return verified

    def _progress_dismiss_after_claim(self) -> None:
        """Dismiss reward or level-up popups until Workshop Progress returns.

        Pages:
            in: WORKSHOP_PROGRESS_TITLE or reward popup
            out: WORKSHOP_PROGRESS_TITLE
        """
        press, settle, idle_close = Timer(1.2, count=1), Timer(1.2, count=2), Timer(2.0, count=2)
        for _ in self.loop(skip_first=False, timeout=12):
            if self._workshop_handle_popups(press):
                settle.reset()
                idle_close.reset()
                continue
            if self.appear(WORKSHOP_PROGRESS_TITLE, offset=(20, 20), similarity=0.88):
                idle_close.reset()
                if settle.reached():
                    return
                continue
            if idle_close.reached() and press.reached():
                press.reset()
                idle_close.reset()
                self.device.click_record_clear()
                self.tap_point(*REWARD_CLOSE_POINT, name='WORKSHOP_PROGRESS_CLAIM_DISMISS')

    def _progress_scroll(self, drag_points, tag: str) -> None:
        """Drag the Workshop Progress mission list once and capture a fresh frame.

        Pages:
            in: WORKSHOP_PROGRESS_TITLE
            out: WORKSHOP_PROGRESS_TITLE
        """
        dragged, settle, popup_press = False, Timer(0.8, count=1), Timer(1.0, count=1)
        for _ in self.loop(skip_first=False, timeout=6):
            if self.appear(WORKSHOP_PROGRESS_TITLE, offset=(20, 20), similarity=0.88):
                if dragged and settle.reached():
                    return
                if not dragged:
                    dragged = True
                    settle.reset()
                    self.device.stuck_record_clear()
                    self.device.click_record_clear()
                    self.device.drag(drag_points[0], drag_points[1], point_random=(0, 0, 0, 0), hold_duration=0.25, name=tag)
                continue
            self._workshop_handle_popups(popup_press)

    def _progress_read_view(self, row_ys: tuple[int, ...], base_idx: int) -> tuple[list, bool]:
        """OCR and classify one viewport of mission rows, claiming any claimable row."""
        image, reader, missions = self.device.image, self._cook_reader(), []
        for offset_i, y0 in enumerate(row_ys):
            title = reader.read_name(image, (PROGRESS_TITLE_X[0], y0 + 8, PROGRESS_TITLE_X[1], min(720, y0 + 44)), scale=2, raw=True) or ''
            prog = reader.read_name(image, (PROGRESS_COUNT_X[0], y0 + 55, PROGRESS_COUNT_X[1], min(720, y0 + 88)), scale=2, raw=True) or ''
            prelim = parse_mission_row(title, prog, status='incomplete', row_index=base_idx + offset_i, y_top=y0)
            status = classify_mission_row_status(image, y0, prelim.current, prelim.target)
            if status == 'claimable':
                logger.info('Claim Workshop Progress mission row %s (%s)' % (base_idx + offset_i + 1, prelim.title))
                self.device.click_record_clear()
                self.tap_point(PROGRESS_ROW_CLAIM_X, min(690, y0 + 47), name='WORKSHOP_PROGRESS_CLAIM_ROW')
                self._progress_dismiss_after_claim()
                return [], True
            missions.append(parse_mission_row(title, prog, status=status, row_index=base_idx + offset_i, y_top=y0))
        return missions, False

    def _workshop_handle_progress(self, state_path: str) -> WorkshopPlan:
        """Scan Workshop Progress, claim available rewards, and persist active missions.

        Pages:
            in: WORKSHOP_TITLE
            out: WORKSHOP_TITLE
        """
        plan = WorkshopPlan()
        if not self._workshop_open_subpage(
            WORKSHOP_PROGRESS_BTN, WORKSHOP_PROGRESS_POINT, WORKSHOP_PROGRESS_TITLE, 'WORKSHOP_PROGRESS_OPEN'
        ):
            self._workshop_back_to_hub()
            return plan

        scanned = False
        for round_idx in range(PROGRESS_MAX_ROUNDS):
            self.device.stuck_record_clear()
            if round_idx > 0:
                self._progress_scroll(PROGRESS_SCROLL_UP, 'WORKSHOP_PROGRESS_SCROLL_TOP')
            btn_text = self._cook_reader().read_name(self.device.image, PROGRESS_MILESTONE_BTN_AREA, scale=2, raw=True) or ''
            if classify_milestone_button(self.device.image, btn_text) == 'claimable':
                logger.info('Claim Workshop Progress level milestone (%s)' % btn_text)
                self.device.click_record_clear()
                self.tap_point(*PROGRESS_MILESTONE_POINT, name='WORKSHOP_PROGRESS_MILESTONE')
                self._progress_dismiss_after_claim()
                continue
            top_missions, claimed_top = self._progress_read_view(PROGRESS_TOP_ROW_YS, base_idx=0)
            if claimed_top:
                continue
            self._progress_scroll(PROGRESS_SCROLL_DOWN, 'WORKSHOP_PROGRESS_SCROLL_BOT')
            bot_missions, claimed_bot = self._progress_read_view(PROGRESS_BOTTOM_ROW_YS, base_idx=1)
            if claimed_bot:
                continue
            plan = build_workshop_plan(top_missions + bot_missions)
            scanned = True
            break

        if scanned:
            set_mission_dishes(state_path, plan.mission_dishes, workshop_cook_remaining=plan.workshop_cook_remaining)
            logger.info('Workshop Progress plan: cook_remaining=%s, mission_dishes=%s, unlock=%s'
                        % (plan.workshop_cook_remaining, plan.mission_dishes, plan.unlock_dishes))
        else:
            logger.warning('Workshop Progress scan did not complete after %s rounds; preserving persisted missions'
                           % PROGRESS_MAX_ROUNDS)
        self._workshop_back_to_hub()
        return plan

    def _workshop_sync_bookmarks(self, prev_dishes: list[dict], plan: WorkshopPlan) -> None:
        """Open Workshop Bookmark screen to sync in-game bookmarks when dish targets change.

        Pages:
            in: WORKSHOP_TITLE
            out: WORKSHOP_TITLE
        """
        targets = self.rogue_cooking_targets() if hasattr(self, 'rogue_cooking_targets') else []
        prev_names, cur_names = [d['dish'] for d in prev_dishes], [d['dish'] for d in plan.mission_dishes]
        active = list(getattr(self, 'cook_active_dishes', []) or [])
        need_sync = bool(targets) and (
            cur_names != prev_names
            or (bool(active) and set(active) != set(targets))
            or (bool(cur_names) and not active)
        )
        if not need_sync:
            return
        if not self._workshop_open_subpage(None, WORKSHOP_BOOKMARK_POINT, ROGUE_COOK_BOOKMARK_TITLE, 'WORKSHOP_BOOKMARK_OPEN'):
            self._workshop_back_to_hub()
            return
        press, idle_after_done = Timer(1.2, count=1), Timer(3.0, count=2)
        for _ in self.loop(skip_first=False, timeout=25):
            if self.appear(WORKSHOP_TITLE, offset=(20, 20), similarity=0.88):
                return
            if self._workshop_handle_popups(press):
                continue
            if self.appear(ROGUE_COOK_BOOKMARK_TITLE, offset=(20, 20), similarity=0.88):
                if not getattr(self, 'cook_bookmark_done', False):
                    idle_after_done.reset()
                elif idle_after_done.reached():
                    self._workshop_close_bookmark_screen(press)
                    idle_after_done.reset()
                    continue
                self.handle_rogue_cook_bookmark(press)
        self._workshop_back_to_hub()

    def _workshop_exit(self) -> bool:
        """Exit Workshop Hub back to Season Hub (`ROGUE_SEASON_HUB_S6`).

        Pages:
            in: WORKSHOP_TITLE
            out: ROGUE_SEASON_HUB_S6
        """
        press = Timer(2.0, count=1)
        for _ in self.loop(skip_first=False, timeout=20):
            if self.appear(ROGUE_SEASON_HUB_S6, offset=(20, 20), similarity=0.88) or self.rogue_season_hub_appear():
                return True
            if self._workshop_handle_popups(press):
                continue
            if self.workshop_any_page_appear():
                self._workshop_tap_throttled(press, WORLD_BACK_POINT, 'WORKSHOP_EXIT_BACK')
        logger.warning('Failed to exit Season Workshop back to Season Hub')
        return False

    def rogue_workshop_run(self) -> bool:
        """Execute post-rogue Season Workshop automation flow.

        Pages:
            in: team / season-diff / season-hub / page_main
            out: ROGUE_SEASON_HUB_S6
        """
        if not self._workshop_cfg_bool('RogueWorkshopEnable', True):
            return False
        if not (self.rogue_outside_appear() or self.workshop_any_page_appear()):
            logger.warning('Skip Season Workshop: not on an outside rogue screen')
            return False

        logger.hr('Season Workshop', level=2)
        state_path = workshop_state_path(self.config)
        prev_dishes = get_mission_dishes(state_path)
        if not self._workshop_enter():
            return False

        self._workshop_handle_dispatch(state_path)
        plan = self._workshop_handle_progress(state_path)

        cooked, learned = 0, 0
        if plan.workshop_cook_remaining > 0 or self._workshop_cfg_bool('RogueCookingAutoLearn', True):
            if self._workshop_open_subpage(WORKSHOP_COOK_BTN, WORKSHOP_COOK_POINT, ROGUE_COOK_TITLE, 'WORKSHOP_COOK_OPEN'):
                cooked = self.rogue_workshop_cook_dishes(
                    count=plan.workshop_cook_remaining, mission_dishes=[d['dish'] for d in plan.mission_dishes],
                )
                learned = getattr(self, '_workshop_last_learned', 0)
            self._workshop_back_to_hub()

        if cooked > 0 or learned > 0:
            logger.info('Re-check Workshop Progress after cooking=%s, learned=%s' % (cooked, learned))
            plan = self._workshop_handle_progress(state_path)

        self._workshop_sync_bookmarks(prev_dishes, plan)
        self._workshop_exit()
        return True
