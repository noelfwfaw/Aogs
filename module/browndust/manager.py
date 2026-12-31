"""
每日结算 (Brown Dust II).

Combines daily free gacha, quick hunt, and management into one task on the
full-screen 每日结算 page (`page_manager`):

    page_main    --左侧竖栏「每日结算」图标-->  page_manager
    Phase 1:     set 狩猎场 / 哥布林遗迹 / 史莱姆王国 difficulties & counts
                 (keep 圣石洞穴 at 0), press 「一键进行」 once — this also
                 claims 餐馆营业额, 格鲁菲餐厅, 免费抽抽乐 (服装/装备),
                 玩法奖励, and 任务奖励.
    Phase 2:     for each configured 圣石洞穴 element (fire/water/wind/light/dark),
                 relocate the 圣石洞穴 row (it shifts to slot 0 once Phase 1
                 finishes), set difficulty & element & count, press 「一键进行」.
    Wrap-up:     if any reward remains claimable with no pending hunts, run one
                 final 0-hunt 「一键进行」, then return to page_main.

Key measured quirks (2026-12-31, 1280×720):
1. When any hunt count > 0, the right side of the bottom pill shows stamina or
   torch cost and 「一键进行」 shifts 65px left (x=992 -> x=927). Matching uses
   `offset=(80, 20)` and checks brightness on the matched `MANAGER_CLAIM.button`.
2. While executing, a translucent 「正在进行每日结算。」 overlay appears and the
   right half of the bottom pill shows a bright 「停止」 button (x>=1039). Never
   click the right half or mistake that state for finished.
3. After Phase 1 completes, finished hunt rows dim and sink to the bottom, so
   rows are always located dynamically by template.
"""
from alasio.base.scheduler.task_entry import alasio_task

from module.base.button import Button
from module.base.timer import Timer
from module.browndust.assets import HUNT_REWARD, MANAGER_CLAIM, MANAGER_RUNNING
from module.browndust.browndust_ui import (BROWNDUST_CLAIM_SETTLE,
                                           BrowndustUI, page_manager)
from module.browndust.manager_hunt import (MANAGER_CAVE_SPECS,
                                           MANAGER_ROW_SPECS,
                                           ManagerHuntMixin)
from module.logger import logger

# 「一键进行」可不可点。实测可点 1163~1756 个 luma>200 的像素，灰态与遮罩下 0。
MANAGER_CLAIM_LUMA = 200
MANAGER_CLAIM_PIXELS = 100
# 有狩猎次数时按钮右侧出现消耗数字，「一键进行」文字从 x=992 左移到 x=927。
MANAGER_CLAIM_OFFSET = (80, 20)

# 运行中「停止」态：左半灰、右半亮。
MANAGER_PILL_LEFT_AREA = (885, 655, 1015, 695)
MANAGER_PILL_RIGHT_AREA = (1055, 655, 1185, 695)
MANAGER_PILL_BRIGHT_PIXELS = 1000

# 结算页的点击点：底部「点击画面即可返回。」下方空白带。
MANAGER_REWARD_TAP = Button(area=(600, 660, 640, 700), color=(0, 0, 0),  # alas-lint: allow - the reward screen says 点击画面即可返回, there is no button to match
                            button=(620, 680, 620, 680), name='MANAGER_REWARD_TAP')

MANAGER_BUTTON_TIMEOUT = 5
MANAGER_REWARD_TIMEOUT = 15
MANAGER_POST_RUN_TIMEOUT = 10
MANAGER_RUN_TIMEOUT = 180
MANAGER_TAP_INTERVAL = 2
MANAGER_RESULT_TIMEOUT = 30
MANAGER_RETRY_INTERVAL = 6
MANAGER_EXECUTE_RETRIES = 3


class BrowndustManager(ManagerHuntMixin, BrowndustUI):
    """
    Run the combined 每日结算 flow (gacha + quick hunt + management).

    Pages:
        in: page_main
        out: page_main
    """

    @alasio_task('BrowndustManager')
    def run(self):
        """
        Pages:
            in: page_main
            out: page_main
        """
        shared_plan, cave_plan = self.manager_plan()
        self.ui_goto(page_manager)
        self.manager_prepare_page()

        runs = 0
        shared_spent = self._run_shared_phase(shared_plan)
        runs += shared_spent

        cave_spent = self._run_cave_phase(cave_plan)
        runs += cave_spent

        # 圣石洞穴刚完成新日常任务时，做一次 0 狩猎补领。
        if not cave_plan and shared_spent == 0:
            pass
        elif self.manager_claim_available():
            logger.info('Extra rewards available after cave phase, claim once more')
            self.manager_execute_once()

        logger.info(f'[Manager done] {runs} batch(es)')
        self.ui_goto_main()
        self.config.task_delay(server_update=True)

    def manager_is_running(self):
        """
        Whether 每日结算 is currently executing (「正在进行每日结算。」 or 「停止」 pill).

        Returns:
            bool: True if in progress.
        """
        if self.appear(MANAGER_RUNNING, offset=(20, 20)):
            return True
        left_b = self.ui_bright_count(MANAGER_PILL_LEFT_AREA, MANAGER_CLAIM_LUMA)
        right_b = self.ui_bright_count(MANAGER_PILL_RIGHT_AREA, MANAGER_CLAIM_LUMA)
        return right_b >= MANAGER_PILL_BRIGHT_PIXELS and left_b < MANAGER_CLAIM_PIXELS

    def manager_close_any_modal(self):
        """Close any leftover row settings modal before interacting with the page."""
        for key, (_, modal_asset, _, is_tall) in MANAGER_ROW_SPECS.items():
            if self.appear(modal_asset, offset=(20, 20)):
                logger.info(f'Close leftover {key} settings modal')
                self.manager_click_modal_cancel(modal_asset, is_tall)

    def manager_prepare_page(self):
        """Clear leftover modals, wait out an in-progress run, and dismiss rewards."""
        self.manager_close_any_modal()
        if self.manager_is_running() or self.appear(HUNT_REWARD, offset=(20, 20)):
            logger.info('Leftover run or reward overlay detected, wait for clean page')
            self.manager_close_reward()

    def manager_claim_available(self):
        """
        Whether 「一键进行」 is drawn in its enabled (bright) state.

        Matches with `offset=(80, 20)` so both the centered idle button and the
        left-shifted button (when stamina/torch cost is shown) are handled.

        Returns:
            bool: True if there is something to claim or run.
        """
        if self.manager_is_running():
            return False
        if self.appear(MANAGER_CLAIM, offset=MANAGER_CLAIM_OFFSET):
            return self.ui_bright_settled(MANAGER_CLAIM.button, MANAGER_CLAIM_LUMA,
                                          MANAGER_CLAIM_PIXELS,
                                          timeout=BROWNDUST_CLAIM_SETTLE)
        return False

    def manager_claim_all(self):
        """
        Legacy helper: press 「一键进行」 until the button turns grey.

        Pages:
            in: page_manager
            out: page_manager

        Returns:
            int: How many batches went through.
        """
        if not self.wait_until_appear(MANAGER_CLAIM, offset=MANAGER_CLAIM_OFFSET,
                                      timeout=MANAGER_BUTTON_TIMEOUT):
            logger.warning('The 一键进行 button did not appear')
            return 0

        claimed = 0
        pressed = False
        for i in range(MANAGER_EXECUTE_RETRIES):
            if not self.manager_claim_available():
                break
            pressed = True
            logger.info(f'Claim all in 每日结算 ({i + 1})')
            self.device.click(MANAGER_CLAIM)  # alas-lint: allow - matched and verified bright right above
            claimed += 1
            if not self.manager_close_reward():
                logger.warning('The claim did not come back to 每日结算')
                break

        if not claimed and not pressed:
            logger.info('Nothing to claim in 每日结算')
        return claimed

    def manager_execute_once(self):
        """
        Click 「一键进行」 once and wait through progress overlay and REWARD.

        Pages:
            in: page_manager
            out: page_manager

        Returns:
            bool: True if the run finished and returned cleanly to 每日结算.
        """
        if self.manager_is_running():
            logger.info('每日结算 is already running, wait for completion')
        elif self.appear(MANAGER_CLAIM, offset=MANAGER_CLAIM_OFFSET):
            logger.info('Press 一键进行')
            self.device.click(MANAGER_CLAIM)  # alas-lint: allow - matched right above with offset covering shift
        else:
            logger.warning('The 一键进行 button did not appear')
            return False

        return self._wait_execution_done()

    def _wait_execution_done(self):
        """Single bounded state loop waiting for running overlay -> reward -> clean page."""
        reward_seen = False
        running_seen = False
        clicks = 1
        tap = Timer(MANAGER_TAP_INTERVAL).start()
        retry = Timer(MANAGER_RETRY_INTERVAL).start()
        dimmed = Timer(MANAGER_REWARD_TIMEOUT, count=5)
        post_run = Timer(MANAGER_POST_RUN_TIMEOUT, count=5)

        for _ in self.loop(skip_first=False, timeout=MANAGER_RUN_TIMEOUT):
            if self.handle_payment_error() or self.handle_abnormal_battle():
                dimmed.clear()
                post_run.clear()
                continue
            if self.appear(HUNT_REWARD, offset=(20, 20)):
                reward_seen = True
                dimmed.clear()
                post_run.clear()
                self.device.stuck_record_clear()
                if tap.reached():
                    tap.reset()
                    logger.info('Reward screen, tap to go back')
                    self.device.click(MANAGER_REWARD_TAP)  # alas-lint: allow - reward screen says 点击画面即可返回
                continue
            if self.manager_is_running():
                running_seen = True
                dimmed.clear()
                post_run.clear()
                self.device.stuck_record_clear()
                retry.reset()
                continue
            if self.ui_page_appear(page_manager, offset=(20, 20)):
                if reward_seen:
                    self.wait_until_still(MANAGER_PILL_LEFT_AREA, timeout=1)
                    if self.manager_is_running() or self.appear(HUNT_REWARD, offset=(20, 20)):
                        continue
                    return True
                if running_seen:
                    post_run.start()
                    if post_run.reached():
                        logger.info('No reward screen after 每日结算 finished running')
                        return True
                    continue
                if (
                    self.appear(MANAGER_CLAIM, offset=MANAGER_CLAIM_OFFSET)
                    and self.ui_bright_count(MANAGER_CLAIM.button, MANAGER_CLAIM_LUMA) >= MANAGER_CLAIM_PIXELS
                ):
                    dimmed.clear()
                    if retry.reached():
                        if clicks >= MANAGER_EXECUTE_RETRIES:
                            logger.warning('一键进行 did not take effect after retries')
                            return False
                        clicks += 1
                        retry.reset()
                        logger.info(f'Retry pressing 一键进行 ({clicks}/{MANAGER_EXECUTE_RETRIES})')
                        self.device.click(MANAGER_CLAIM)  # alas-lint: allow - button is still bright on clean page
                    continue
                dimmed.start()
                retry.reset()
                if dimmed.reached():
                    logger.info('No reward screen, 一键进行 dimmed after click')
                    return True

        logger.warning('Timed out waiting for 每日结算 to finish')
        return False

    def manager_close_reward(self):
        """
        Dismiss the REWARD screen and wait until 每日结算 is back cleanly.

        Pages:
            in: page_manager (reward screen opening)
            out: page_manager

        Returns:
            bool: If 每日结算 is back.
        """
        if not self.wait_until_appear(HUNT_REWARD, offset=(20, 20),
                                      timeout=MANAGER_REWARD_TIMEOUT, settle=2):
            if self.manager_is_running():
                return self._wait_execution_done()
            if self.ui_page_appear(page_manager, offset=(20, 20)):
                logger.info('No reward screen, 每日结算 refreshed itself')
                return True
            logger.warning('Neither the reward screen nor 每日结算 came back')
            return False

        tap = Timer(MANAGER_TAP_INTERVAL).start()
        for _ in self.loop(timeout=MANAGER_RESULT_TIMEOUT):
            if self.appear(HUNT_REWARD, offset=(20, 20)):
                if tap.reached():
                    tap.reset()
                    logger.info('Reward screen, tap to go back')
                    self.device.click(MANAGER_REWARD_TAP)  # alas-lint: allow - the reward screen has no button, it says 点击画面即可返回
                continue
            if self.ui_page_appear(page_manager, offset=(20, 20)):
                return True

        logger.warning('The reward screen did not go away')
        return False

    def _run_shared_phase(self, shared_plan):
        """Configure Field/Goblin/Slime with Cave=0 and press 一键进行 once."""
        cave_y0, cave_active = self.manager_find_row('cave', allow_scroll=False)
        if cave_y0 is not None and cave_active:
            self.manager_clear_row_times(cave_y0)

        for key, diff, times in shared_plan:
            y0, active = self.manager_find_row(key)
            if y0 is None or not active:
                logger.info(f'Skip {MANAGER_ROW_SPECS[key][2]} (not visible or already done)')
                continue
            if not self.manager_row_matches_target(y0, diff):
                if not self.manager_configure_row(key, y0, diff):
                    logger.warning(f'Skip {MANAGER_ROW_SPECS[key][2]}, failed to set difficulty')
                    continue
            reached, capped = self.manager_set_row_times(y0, times)
            logger.info(f'{MANAGER_ROW_SPECS[key][2]} set to {reached}/{times} (capped={capped})')
            if reached <= 0 or capped:
                logger.info('Shared stamina budget reached cap, stop setting remaining shared rows')
                break

        if not self.manager_claim_available():
            logger.info('Nothing to claim in 每日结算 (phase 1)')
            return 0
        logger.hr('每日结算 Phase 1', level=2)
        return 1 if self.manager_execute_once() else 0

    def _run_cave_phase(self, cave_plan):
        """Run each configured Sacred Stone Cave element in its own 一键进行 batch."""
        if not cave_plan:
            return 0

        # 体力没耗尽时仍可能残留非零次数，先清零避免在圣石阶段重复扫荡。
        for key in ('field', 'coin', 'slime'):
            y0, active = self.manager_find_row(key, allow_scroll=False)
            if y0 is not None and active:
                self.manager_clear_row_times(y0)

        batches = 0
        for cave, diff, times in cave_plan:
            cave_name = MANAGER_CAVE_SPECS[cave][0]
            y0, active = self.manager_find_row('cave')
            if y0 is None or not active:
                logger.info(f'圣石洞穴 already finished or unavailable, stop before {cave_name}')
                break

            logger.hr(f'圣石洞穴 {cave_name} x{times}', level=2)
            if not self.manager_row_matches_target(y0, diff, cave=cave):
                if not self.manager_configure_row('cave', y0, diff, cave=cave):
                    logger.warning(f'Skip {cave_name}, failed to configure modal')
                    continue
            reached, capped = self.manager_set_row_times(y0, times)
            logger.info(f'{cave_name} set to {reached}/{times} (capped={capped})')
            if reached <= 0:
                logger.info('Torch budget exhausted, stop cave phase')
                break
            if not self.manager_execute_once():
                logger.warning(f'{cave_name} execution failed, stop cave phase')
                break
            batches += 1
            if capped:
                logger.info('Torch budget reached cap, stop remaining cave elements')
                break
        return batches
