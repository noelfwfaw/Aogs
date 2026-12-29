from alasio.base.scheduler.task_entry import alasio_task
from module.base.button import Button
from module.base.timer import Timer
from module.base.utils import crop, get_color
from module.exception import GameStuckError
from module.logger import logger
from module.lostsword.assets import (ARENA_BTN_CHALLENGE_1,
                                     ARENA_BTN_CHALLENGE_2,
                                     ARENA_BTN_CHALLENGE_3,
                                     ARENA_BTN_CLOSE, ARENA_BTN_ENTER,
                                     ARENA_BTN_QUICK_1, ARENA_BTN_QUICK_2,
                                     ARENA_BTN_QUICK_3, ARENA_BTN_SEASON,
                                     ARENA_BTN_SKIP, ARENA_BTN_TEAM,
                                     ARENA_CARD, ARENA_DEFEAT,
                                     ARENA_PROMO_TAG, ARENA_SEASON_CLAIM_ALL,
                                     ARENA_TITLE, ARENA_VICTORY,
                                     MAIN_BTN_BATTLE, REWARD_POPUP_TITLE)
from module.lostsword.lostsword_ui import (BOSS_RESULT_TAP,
                                           LostswordUI,
                                           page_arena,
                                           page_arena_preview,
                                           page_arena_season)

"""
竞技场 (arena).

Flow observed in game:

    page_main  --底栏「战斗」-->  page_battle  --「竞技场」卡-->  page_arena
    page_arena  --「快速战斗」-->  VICTORY / DEFEAT  --点屏幕-->  page_arena
    page_arena  --「挑战」-->  page_arena_preview  --「进入」-->  战斗  --Skip-->  VICTORY / DEFEAT  ->  page_arena
    page_arena  --右上圆 X-->  page_battle  --右上圆 X-->  page_main

Each opponent card stacks 「快速战斗」 (dark, top) above 「挑战」 (cream, bottom).
Quick battle opens the VICTORY or DEFEAT popup directly without the preview or
live battle screens; fought cards turn into WIN/LOSE until the list refreshes.
The 「挑战」 flow remains as a fallback when no quick-battle button is shown.

Tickets at the top right (10 max) gate the loop; promotion matches (red
「晋级赛」 tag on the left edge of a card) are picked first.
"""

ARENA_BTN_QUICKS = (ARENA_BTN_QUICK_1, ARENA_BTN_QUICK_2, ARENA_BTN_QUICK_3)
ARENA_BTN_CHALLENGES = (ARENA_BTN_CHALLENGE_1, ARENA_BTN_CHALLENGE_2,
                        ARENA_BTN_CHALLENGE_3)

# Red 「晋级赛」 tag (83x23 at x 357~440) searched across three non-overlapping y bands.
ARENA_PROMO_BANDS = ((130, 205), (310, 385), (490, 565))
ARENA_PROMO_SIMILARITY = 0.85

# Ticket counter, top right (1 digit under 10, 2 when full).
ARENA_TICKET_AREA = (1005, 15, 1035, 38)
ARENA_TICKET_COLOR = (255, 255, 255)

# Season mission panel tabs (lit 181~202, idle 57~92) and claim button (enabled 208, grey 125).
ARENA_SEASON_TABS = (  # alas-lint: allow - a click point on a blank part of a panel
    ('参与', Button(area=(36, 71, 190, 113), color=(0, 0, 0),
                  button=(36, 71, 190, 113), name='ARENA_SEASON_TAB_1')),
    ('资源', Button(area=(329, 71, 391, 107), color=(0, 0, 0),
                  button=(329, 71, 391, 107), name='ARENA_SEASON_TAB_2')),
    ('段位', Button(area=(563, 71, 616, 107), color=(0, 0, 0),
                  button=(563, 71, 616, 107), name='ARENA_SEASON_TAB_3')),
)
ARENA_SEASON_TAB_MEAN = 140
ARENA_SEASON_CLAIM_MEAN = 165

# A battle is about 10 seconds after the skip, on top of the loading page.
ARENA_BATTLE_TIMEOUT = 180
# Quick battle opens the VICTORY / DEFEAT popup straight from the list.
ARENA_QUICK_RESULT_TIMEOUT = 25
# Safety net: 10 tickets plus the two that may come back while fighting.
ARENA_MAX_BATTLES = 12

ARENA_TICKET = Button(area=ARENA_TICKET_AREA, color=ARENA_TICKET_COLOR,  # alas-lint: allow - a click point on a blank part of a panel
                      button=ARENA_TICKET_AREA, name='ARENA_TICKET')


class LostswordArena(LostswordUI):
    """
    Spend the arena tickets: one battle per ticket, promotion matches first.

    Pages:
        in: page_main
        out: page_main
    """

    @alasio_task('LostswordArena')
    def run(self):
        """
        Pages:
            in: page_main
            out: page_main
        """
        logger.hr('Arena', level=1)
        self.arena_goto_page()

        tickets = self.arena_ticket_count()
        logger.attr('Arena tickets', tickets)

        fought = 0
        while fought < ARENA_MAX_BATTLES:
            if tickets is not None and tickets <= 0:
                logger.info('No arena ticket left')
                break
            index = self.arena_pick()
            if index == 0:
                logger.warning('No challenge button on the arena list')
                break
            if not self.arena_fight(index):
                break
            fought += 1
            self.device.click_record_clear()
            tickets = self.arena_ticket_count()
            logger.attr('Arena tickets', tickets)

        logger.info(f'Arena battles: {fought}')
        claimed = self.arena_season_claim()
        logger.info(f'Season missions claimed: {claimed}')
        self.ui_goto_main()
        # A ticket refills every four hours; once a day spends the pile in one go.
        self.config.task_delay(server_update=True)

    def arena_goto_page(self):
        """
        Find the arena card on the battle tab, then confirm the arena list.

        Pages:
            in: any
            out: page_arena
        """
        self.battle_goto_card(
            ARENA_CARD,
            page_arena,
            close_to_dest=(page_arena_preview, page_arena_season),
            label='Arena',
        )

    def arena_season_claim(self):
        """
        Claim the season missions across all three tabs.

        Pages:
            in: page_arena
            out: page_arena

        Returns:
            int: How many tabs paid out.
        """
        logger.hr('Season missions', level=2)
        self.arena_goto_page()
        if self.wait_until_appear(ARENA_BTN_SEASON, offset=30, timeout=2):
            self.device.click(ARENA_BTN_SEASON)
        else:
            logger.warning('Season mission entry not found')
            return 0

        if not self.wait_overlay(ARENA_SEASON_CLAIM_ALL, timeout=10):
            logger.warning('Season mission panel did not open')
            return 0

        claimed = 0
        for name, tab in ARENA_SEASON_TABS:
            if not self.arena_season_tab(tab):
                continue
            if not self.arena_season_claimable():
                logger.info(f'{name}: nothing to claim')
                continue
            logger.info(f'{name}: claim all')
            # First press right after switching tabs can be swallowed during slide-in.
            for attempt in range(2):
                if self.appear(ARENA_SEASON_CLAIM_ALL, offset=30):
                    self.device.click(ARENA_SEASON_CLAIM_ALL)
                if self.wait_overlay(REWARD_POPUP_TITLE, timeout=6):
                    self.handle_reward_popup()
                    claimed += 1
                    break
                if attempt == 0:
                    logger.info(f'{name}: no popup, press 全部领取 again')
            else:
                logger.warning(f'{name}: no reward popup after 全部领取')

        if self.appear(ARENA_SEASON_CLAIM_ALL, offset=30):
            self.device.click(ARENA_BTN_CLOSE)
            self.wait_overlay_gone(ARENA_SEASON_CLAIM_ALL, timeout=8)
        return claimed

    def arena_season_tab(self, tab, timeout=6):
        """Open one tab of the season panel."""
        timeout = Timer(timeout).start()
        retry = Timer(1.5).start()

        for _ in self.loop():
            color = get_color(self.device.image, tab.area)
            if sum(color) / 3 > ARENA_SEASON_TAB_MEAN:
                self.wait_until_still(ARENA_SEASON_CLAIM_ALL.area, timeout=3)
                return True

            if retry.reached():
                retry.reset()
                if self.appear(ARENA_SEASON_CLAIM_ALL, offset=30):
                    self.device.click(tab)

            if timeout.reached():
                logger.warning(f'{tab.name} did not open')
                return False

    def arena_season_claimable(self):
        """Whether 「全部领取」 is enabled (drawn on the cream background)."""
        color = get_color(self.device.image, ARENA_SEASON_CLAIM_ALL.area)
        return sum(color) / 3 > ARENA_SEASON_CLAIM_MEAN

    def arena_ticket_count(self):
        """Read tickets left; confirm 0 on later frames before ending the run."""
        value = self._arena_ticket_ocr()
        if value:
            return value

        for _ in self.loop(skip_first=False, timeout=Timer(3)):
            value = self._arena_ticket_ocr()
            if value:
                return value
        return value

    def _arena_ticket_ocr(self):
        """One OCR read of the top-right ticket counter."""
        from module.ocr.ocr import Digit

        ocr = Digit(ARENA_TICKET, letter=ARENA_TICKET_COLOR, threshold=128,
                    name='ARENA_TICKET')
        value = ocr.ocr(self.device.image)
        if isinstance(value, tuple):
            value = value[0] if value else None
        return value

    def arena_promo_index(self):
        """Return 1..3 for the card carrying the red 「晋级赛」 tag, else 0."""
        ARENA_PROMO_TAG.ensure_template()
        for index, (y1, y2) in enumerate(ARENA_PROMO_BANDS, 1):
            region = crop(self.device.image, (354, y1, 443, y2))
            if region.shape[0] < ARENA_PROMO_TAG.image.shape[0]:
                continue
            import cv2
            res = cv2.matchTemplate(region, ARENA_PROMO_TAG.image, cv2.TM_CCOEFF_NORMED)
            _, similarity, _, _ = cv2.minMaxLoc(res)
            if similarity > ARENA_PROMO_SIMILARITY:
                logger.info(f'Promotion match on card {index} ({similarity:.2f})')
                return index
        return 0

    def _arena_card_button(self, index):
        """
        Return the fight button for card `index`, preferring 「快速战斗」.

        Returns:
            tuple[Button | None, bool]: (button, is_quick).
        """
        quick = ARENA_BTN_QUICKS[index - 1]
        if self.appear(quick, offset=30):
            return quick, True
        challenge = ARENA_BTN_CHALLENGES[index - 1]
        if self.appear(challenge, offset=30):
            return challenge, False
        return None, False

    def _record_picked_quick(self, index, is_quick):
        """Remember the button kind found on this exact frame and epoch."""
        self._picked_quick = (
            index,
            bool(is_quick),
            self.device.image,
            getattr(self.device, '_screenshot_epoch', None),
        )

    def _consume_picked_quick(self, index):
        """Return the cached button kind if the frame and epoch still match."""
        hint = getattr(self, '_picked_quick', None)
        self._picked_quick = None
        if hint is None or hint[0] != index:
            return None
        if hint[2] is self.device.image and hint[3] == getattr(self.device, '_screenshot_epoch', None):
            return hint[1]
        return None

    def arena_pick(self, timeout=4):
        """
        Pick a card: promotion match first, else the first fightable card.

        Loops briefly so a list that is still refreshing after a battle does
        not abort the run on a single empty frame.

        Returns:
            int: 1 to 3, or 0 when nothing can be fought.
        """
        self._picked_quick = None
        for _ in self.loop(skip_first=False, timeout=timeout):
            index = self.arena_promo_index()
            if index:
                btn, is_quick = self._arena_card_button(index)
                if btn is not None:
                    self._record_picked_quick(index, is_quick)
                    return index
            for index in (1, 2, 3):
                btn, is_quick = self._arena_card_button(index)
                if btn is not None:
                    self._record_picked_quick(index, is_quick)
                    return index
        return 0

    def arena_fight(self, index, is_quick=None):
        """
        Fight one arena battle and come back to the list.

        Pages:
            in: page_arena
            out: page_arena

        Args:
            index (int): Which card to fight, 1 to 3.
            is_quick (bool | None): Optional pre-resolved button kind for this frame.

        Returns:
            bool: If a battle was fought to the end.
        """
        logger.hr(f'Fight card {index}', level=2)
        if is_quick is None:
            is_quick = self._consume_picked_quick(index)
        else:
            self._picked_quick = None
        if is_quick is None:
            is_quick = self.appear(ARENA_BTN_QUICKS[index - 1], offset=30)
        if is_quick:
            return self.arena_quick_battle(index)

        # Fallback to 「挑战」 -> preview -> battle when quick battle is absent.
        if self.wait_until_appear(ARENA_BTN_CHALLENGES[index - 1], offset=30, timeout=3):
            self.device.click(ARENA_BTN_CHALLENGES[index - 1])
        else:
            logger.warning('The challenge button left the list')
            return False

        if not self.wait_overlay(ARENA_BTN_TEAM, timeout=8):
            logger.warning('Arena battle did not open')
            return False

        return self.arena_battle()

    def _handle_quick_result(self, timeout, result_seen):
        """Settle and tap through VICTORY / DEFEAT after a quick battle."""
        for result_btn, label in ((ARENA_VICTORY, 'won'), (ARENA_DEFEAT, 'lost')):
            if self.appear(result_btn, offset=30):
                if not result_seen:
                    result_seen = True
                    timeout.reset()
                    self.wait_overlay_settle(result_btn, frames=2, timeout=3)
                if self.appear(result_btn, offset=30, interval=2):
                    logger.info(f'Quick battle {label}, tap through the result page')
                    self.tap_asset(BOSS_RESULT_TAP)
                return True, result_seen
        return False, result_seen

    def arena_quick_battle(self, index, timeout=ARENA_QUICK_RESULT_TIMEOUT):
        """
        Tap 「快速战斗」, dismiss the VICTORY / DEFEAT popup, and return.

        Pages:
            in: page_arena
            out: page_arena

        Args:
            index (int): Which card to fight, 1 to 3.
            timeout (int, float): Seconds to wait for the popup / return.

        Returns:
            bool: If a quick battle completed and returned to the list.

        Raises:
            GameStuckError: If a shown result popup does not close in time.
        """
        quick = ARENA_BTN_QUICKS[index - 1]
        if not self.wait_overlay_settle(quick, frames=2, timeout=3):
            logger.warning('The quick battle button left the list')
            return False

        self.interval_clear([ARENA_VICTORY, ARENA_DEFEAT, REWARD_POPUP_TITLE])
        timeout = Timer(timeout).start()
        click_retry = Timer(6)
        click_tries = 0
        result_seen = False

        for _ in self.loop():
            self.device.stuck_record_clear()
            if timeout.reached():
                if result_seen:
                    raise GameStuckError('Arena quick battle result did not close in time')
                logger.warning('Arena quick battle result did not appear in time')
                return False

            matched, result_seen = self._handle_quick_result(timeout, result_seen)
            if matched:
                continue

            if self.appear(REWARD_POPUP_TITLE, offset=30):
                logger.info('Reward popup after quick battle, dismiss it')
                self.handle_reward_popup(button=BOSS_RESULT_TAP)
                continue

            if self.appear(ARENA_BTN_TEAM, offset=30):
                logger.info('Quick battle opened versus page, finish via battle loop')
                return self.arena_battle()

            if self.appear(MAIN_BTN_BATTLE, offset=30):
                logger.info('Quick battle ended back at the lobby, walk into the list')
                self.arena_goto_page()
                return True

            if result_seen and self.appear(ARENA_TITLE, offset=30):
                if self.wait_overlay_settle(ARENA_TITLE, timeout=5):
                    logger.info('Back at the arena list')
                    return True
                continue

            if not result_seen and self.appear(quick, offset=30):
                if click_retry.reached() and click_tries < 2:
                    click_retry.reset()
                    click_tries += 1
                    if click_tries == 1:
                        logger.info(f'Quick battle card {index}')
                        self.device.click(quick)
                    else:
                        logger.info('Quick battle popup not up yet, retry via adb tap')
                        self.tap_asset(quick)
                continue

    def arena_battle(self, timeout=ARENA_BATTLE_TIMEOUT):
        """
        Enter the battle, skip it, and tap through the victory/defeat page.

        Pages:
            in: page_arena_preview
            out: page_arena

        Args:
            timeout (int, float): Seconds to wait for the battle to end.

        Raises:
            GameStuckError: If the battle does not end in time.
        """
        timeout = Timer(timeout).start()
        report = Timer(30).start()
        enter_retry = Timer(5).start()
        enter_tries = 0
        skipped = False
        skip_retry = Timer(3).start()

        for _ in self.loop():
            self.device.stuck_record_clear()

            # VICTORY/DEFEAT ignore minitouch short taps on this game (measured
            # 2026-10-29), so tap via adb and wait for ARENA_TITLE or lobby.
            if self.appear(ARENA_VICTORY, offset=30, interval=2):
                logger.info('Battle won, tap through the result page')
                self.tap_asset(BOSS_RESULT_TAP)
                continue

            if self.appear(ARENA_DEFEAT, offset=30, interval=2):
                logger.info('Battle lost, tap through the result page')
                self.tap_asset(BOSS_RESULT_TAP)
                continue

            if self.appear(MAIN_BTN_BATTLE, offset=30):
                logger.info('Battle ended back at the lobby, walk into the list')
                self.arena_goto_page()
                return True

            if self.appear(ARENA_BTN_SKIP, offset=30):
                if skip_retry.reached():
                    skip_retry.reset()
                    if not skipped:
                        logger.info('Skip the battle')
                        skipped = True
                    self.device.click(ARENA_BTN_SKIP)
                continue

            if self.appear(ARENA_TITLE, offset=30):
                logger.info('Back at the arena list')
                return True

            if self.appear(ARENA_BTN_TEAM, offset=30):
                if enter_retry.reached() and enter_tries < 3:
                    enter_retry.reset()
                    enter_tries += 1
                    if enter_tries > 1:
                        logger.info('Versus page still up, press 进入 again')
                    self.device.click(ARENA_BTN_ENTER)

            if report.reached():
                report.reset()
                logger.info(f'Still in battle, {int(timeout.current_time())}s elapsed')
            if timeout.reached():
                logger.warning('Arena battle did not end in time')
                raise GameStuckError('Arena battle did not end in time')
