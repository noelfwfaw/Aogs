"""Phase 2 tests: typed GameState/TaskState, _skip_first_cached, loop_state regressions, and AST audit."""

import ast
import datetime
import time
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import numpy as np
import pytest
from alasio.base.state import TaskState

try:
    from alasio.base.cache import cached_on_game_state
except ImportError:
    cached_on_game_state = None

from module.base.base import ModuleBase
from module.base.decorator import has_cached_property
from module.base.state import (
    AogsGameState,
    GameStateBase,
    GlobalState,
    TaskRuntimeState,
)
from module.config import server
from module.exception import GameStuckError, TaskEnd, TaskStop
from module.scheduler.scheduler import AogsScheduler
from tests.helpers import PatchTime, ReplayScreenshotDevice

REPO_ROOT = Path(__file__).resolve().parents[1]
GAME_PACKAGES = (
    'hazeworld',
    'lostsword',
    'browndust',
    'chaoszero',
    'crosscore',
    'starsavior',
    'trickcal',
    'resonance',
    'promilia',
)
EXPECTED_INTENTIONAL_WHILE_LOOPS = {
    ('module/hazeworld/exercise.py', 'exercise_manual'),
    ('module/hazeworld/shop_base.py', 'shop_sweep'),
    ('module/lostsword/lostsword_ui.py', '_update_client'),
    ('module/browndust/browndust_ui.py', '_update_client'),
    ('module/chaoszero/rogue/events.py', '_is_equip_removal'),
    ('module/chaoszero/rogue/task.py', 'run'),
    ('module/starsavior/reroll/startup.py', 'wait_start_screen'),
    ('module/starsavior/reroll/task.py', 'run'),
    ('module/resonance/local_shop.py', 'buy_sweep_cargo'),
    ('module/resonance/trade.py', 'find_buy_card_slots'),
}


class _CustomTaskState(TaskState):
    flag: bool = False
    count: int = 0


if cached_on_game_state is not None:
    class _GameStateCacheProbe:
        def __init__(self):
            self.evals = 0

        @cached_on_game_state(AogsGameState)
        def token(self):
            self.evals += 1
            return (self.evals, AogsGameState.server, AogsGameState.lang)


class _TimeAdvancingReplayDevice(ReplayScreenshotDevice):
    """Replay device that advances a PatchTime clock on each screenshot."""

    def __init__(self, patch_ctx, step_seconds, image=None, frames=(), file=None):
        super().__init__(image=image, frames=frames, file=file)
        self._patch_ctx = patch_ctx
        self._step_seconds = step_seconds
        self.stuck_clears = 0

    def screenshot(self):
        self._patch_ctx.shift(self._step_seconds)
        return super().screenshot()

    def stuck_record_clear(self):
        self.stuck_clears += 1


def _find_infinite_while_loops(py_path: Path):
    tree = ast.parse(py_path.read_text(encoding='utf-8'), filename=str(py_path))
    rel = py_path.relative_to(REPO_ROOT).as_posix()
    hits = []

    def _visit(node, enclosing_func):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            enclosing_func = node.name
        elif isinstance(node, ast.While):
            test = node.test
            if (
                isinstance(test, ast.Constant)
                and isinstance(test.value, (bool, int))
                and test.value in (True, 1)
            ):
                hits.append((rel, enclosing_func, node.lineno))
        for child in ast.iter_child_nodes(node):
            _visit(child, enclosing_func)

    _visit(tree, '<module>')
    return hits


# ---------------------------------------------------------------------------
# 1. AogsGameState sync & @cached_on_game_state invalidation
# ---------------------------------------------------------------------------


class TestAogsGameState:
    def test_reexports_and_defaults(self):
        assert issubclass(AogsGameState, GameStateBase)
        assert issubclass(GameStateBase, GlobalState)
        assert issubclass(TaskRuntimeState, TaskState)
        assert server.server == 'hazeworld'
        assert AogsGameState.server == 'hazeworld'
        assert AogsGameState.lang == 'zh-CN'

    def test_set_server_and_match_server_sync(self):
        server.set_server('lostsword')
        assert server.server == 'lostsword'
        assert AogsGameState.server == 'lostsword'
        assert AogsGameState.match_server('lostsword', 'trickcal') is True
        assert AogsGameState.match_server('hazeworld') is False

        server.set_server('com.hermes.goda.bilibili')
        assert server.server == 'resonance'
        assert AogsGameState.server == 'resonance'
        assert AogsGameState.match_server('resonance') is True

    def test_patch_server_restores_on_exit_and_exception(self):
        server.set_server('trickcal')
        assert AogsGameState.server == 'trickcal'

        @AogsGameState.patch_server('promilia')
        def _inside_ok():
            assert AogsGameState.server == 'promilia'
            assert AogsGameState.match_server('promilia') is True
            return 'ok'

        assert _inside_ok() == 'ok'
        assert AogsGameState.server == 'trickcal'

        @AogsGameState.patch_server('crosscore')
        def _inside_boom():
            assert AogsGameState.server == 'crosscore'
            raise RuntimeError('boom')

        with pytest.raises(RuntimeError, match='boom'):
            _inside_boom()
        assert AogsGameState.server == 'trickcal'

    @pytest.mark.skipif(
        cached_on_game_state is None,
        reason='cached_on_game_state is not available in this alasio version',
    )
    def test_cached_on_game_state_invalidates_on_server_change_and_patch(self):
        server.set_server('hazeworld')
        probe = _GameStateCacheProbe()

        assert probe.token == (1, 'hazeworld', 'zh-CN')
        assert probe.token == (1, 'hazeworld', 'zh-CN')
        assert probe.evals == 1

        server.set_server('resonance')
        assert probe.token == (2, 'resonance', 'zh-CN')
        assert probe.token == (2, 'resonance', 'zh-CN')
        assert probe.evals == 2

        @AogsGameState.patch_server('browndust')
        def _patched():
            assert probe.token == (3, 'browndust', 'zh-CN')
            assert probe.token == (3, 'browndust', 'zh-CN')
            return probe.evals

        assert _patched() == 3
        assert probe.token == (4, 'resonance', 'zh-CN')
        assert probe.evals == 4


# ---------------------------------------------------------------------------
# 2. TaskRuntimeState auto-reset & AogsScheduler tracking
# ---------------------------------------------------------------------------


class TestTaskRuntimeStateAndScheduler:
    def test_defaults_and_task_switch_and_idle_resets(self):
        TaskState.reset_all_subclasses()
        assert TaskRuntimeState.current_task == ''
        assert TaskRuntimeState.current_game == ''
        assert TaskRuntimeState.boot_declined is False
        assert not hasattr(TaskRuntimeState, 'boot_download_started')
        assert not hasattr(TaskRuntimeState, 'boot_client_updated')

        sched = AogsScheduler('template')
        sched.game = 'lostsword'
        sched._send_scheduler_running = Mock()
        fake_dev = Mock()
        sched.__dict__['device'] = fake_dev

        TaskRuntimeState.boot_declined = True
        assert sched.boot_declined is TaskRuntimeState.boot_declined
        _CustomTaskState.flag = True
        _CustomTaskState.count = 7

        sched._on_task_switch('LostswordMail')
        assert TaskRuntimeState.current_task == 'LostswordMail'
        assert TaskRuntimeState.current_game == 'lostsword'
        assert TaskRuntimeState.boot_declined is False
        assert sched.boot_declined is TaskRuntimeState.boot_declined
        assert _CustomTaskState.flag is False
        assert _CustomTaskState.count == 0
        fake_dev.on_task_switch.assert_called_once_with()

        # Mutate via scheduler property then idle -> single source of truth resets cleanly.
        sched.boot_declined = True
        assert sched.boot_declined is TaskRuntimeState.boot_declined
        assert TaskRuntimeState.boot_declined is True
        _CustomTaskState.flag = True
        _CustomTaskState.count = 3
        sched._on_idle()
        assert TaskRuntimeState.current_task == ''
        assert TaskRuntimeState.current_game == ''
        assert TaskRuntimeState.boot_declined is False
        assert sched.boot_declined is TaskRuntimeState.boot_declined
        assert _CustomTaskState.flag is False
        assert _CustomTaskState.count == 0
        fake_dev.on_idle.assert_called_once_with()

    def test_switch_game_and_boot_declined_sync(self):
        TaskState.reset_all_subclasses()
        sched = AogsScheduler('template')
        sched.game = None
        sched.device = Mock(package='com.feimo.hazeworld.bilibili')
        sched.stop_games = Mock(return_value=True)
        sched.start = Mock()

        assert sched.switch_game('trickcal', boot=False) is True
        assert sched.game == 'trickcal'
        assert TaskRuntimeState.current_game == 'trickcal'
        assert AogsGameState.server == 'trickcal'

        # start() catches TaskEnd -> delegates through single TaskRuntimeState.boot_declined backing.
        sched_start = AogsScheduler('template')
        sched_start.game = 'chaoszero'
        sched_start.device = Mock()
        ui = Mock()
        ui.app_start.side_effect = TaskEnd('maintenance')
        sched_start.game_ui = Mock(return_value=ui)
        sched_start.start()
        assert sched_start.boot_declined is True
        assert sched_start.boot_declined is TaskRuntimeState.boot_declined

        # _run_task() clears boot_declined at entry and sets it again on RestartGame TaskStop.
        sched_start.RestartGame = Mock(side_effect=TaskStop('maintenance'))
        sched_start.switch_game = Mock()
        sched_start.peek_next_game = Mock(return_value='chaoszero')
        assert sched_start._run_task('RestartGame') is True
        assert sched_start.boot_declined is True
        assert sched_start.boot_declined is TaskRuntimeState.boot_declined

        # Running a normal task clears boot_declined.
        sched_start.FakeTask = Mock()
        assert sched_start._run_task('FakeTask') is True
        assert sched_start.boot_declined is False
        assert sched_start.boot_declined is TaskRuntimeState.boot_declined
        assert has_cached_property(sched_start, 'device')


# ---------------------------------------------------------------------------
# 3. ModuleBase._skip_first_cached() matrix
# ---------------------------------------------------------------------------


class TestSkipFirstCached:
    def test_matrix_skip_flag_has_cached_and_plain_device(self):
        frame = np.zeros((16, 16, 3), dtype=np.uint8)
        cases = [
            # (device, skip_first_screenshot, expected)
            (ReplayScreenshotDevice(image=frame), True, True),
            (ReplayScreenshotDevice(image=frame), False, False),
            (ReplayScreenshotDevice(image=None), True, False),
            (ReplayScreenshotDevice(image=None), False, False),
            (SimpleNamespace(has_cached_image=True, image=None), True, True),
            (SimpleNamespace(has_cached_image=False, image=frame), True, False),
            (SimpleNamespace(has_cached_image=True, image=None), False, False),
            (SimpleNamespace(image=frame), True, True),
            (SimpleNamespace(image=frame), False, False),
            (SimpleNamespace(image=None), True, False),
            (SimpleNamespace(image=None), False, False),
        ]
        for dev, skip_flag, expected in cases:
            mod = ModuleBase.__new__(ModuleBase)
            mod.device = dev
            assert mod._skip_first_cached(skip_flag) is expected


# ---------------------------------------------------------------------------
# 4. Behavioral loop_state regressions on migrated methods
# ---------------------------------------------------------------------------


class TestMigratedLoopStateRegressions:
    def test_hazeworld_claim_all_cached_none_and_timeout(self):
        server.set_server('hazeworld')
        from module.hazeworld.claim import CLAIM_UNKNOWN_TIMEOUT, Claim

        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        claim_btn = SimpleNamespace(name='CLAIM_BTN')
        disabled_btn = SimpleNamespace(name='CLAIM_DISABLED')

        def _make_claim(dev):
            obj = type('_ProbeClaim', (Claim, ModuleBase), {})(SimpleNamespace(), device=dev)
            obj.interval_timer = {}
            obj.handle_reward = Mock(return_value=False)
            return obj

        # 1) skip_first_screenshot=True with cached frame -> 0 extra screenshots.
        dev_cached = ReplayScreenshotDevice(image=frame, frames=())
        obj_cached = _make_claim(dev_cached)
        obj_cached.claim_state = Mock(return_value=False)
        assert obj_cached.claim_all(claim_btn, disabled=disabled_btn, skip_first_screenshot=True) == 0
        assert dev_cached.screenshot_calls == 0

        # 2) skip_first_screenshot=True with image=None -> captures 1 frame on frame 0.
        dev_none = ReplayScreenshotDevice(image=None, frames=(frame,))
        obj_none = _make_claim(dev_none)
        obj_none.claim_state = Mock(return_value=False)
        assert obj_none.claim_all(claim_btn, disabled=disabled_btn, skip_first_screenshot=True) == 0
        assert dev_none.screenshot_calls == 1

        # 3) Timeout exits cleanly under PatchTime when button stays unknown with disabled asset.
        anchor = datetime.datetime(2026, 12, 29, 12, 0, 0, tzinfo=datetime.timezone.utc)
        with PatchTime(anchor) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
            dev_to = _TimeAdvancingReplayDevice(
                pt,
                step_seconds=CLAIM_UNKNOWN_TIMEOUT + 1,
                image=None,
                frames=(frame,) * 5,
            )
            obj_to = _make_claim(dev_to)
            obj_to.claim_state = Mock(return_value=None)
            assert obj_to.claim_all(claim_btn, disabled=disabled_btn, skip_first_screenshot=True) == 0
            assert dev_to.screenshot_calls == 1

    def test_lostsword_mail_claim_all_cached_none_and_timeout(self):
        server.set_server('lostsword')
        from module.lostsword.mail import LostswordMail

        frame = np.zeros((720, 1280, 3), dtype=np.uint8)

        def _make_mail(dev):
            obj = LostswordMail.__new__(LostswordMail)
            obj.device = dev
            obj.interval_timer = {}
            obj.appear = Mock(return_value=False)
            obj.wait_until_still = Mock()
            return obj

        # 1) skip_first_screenshot=True with cached frame -> 0 extra screenshots.
        dev_cached = ReplayScreenshotDevice(image=frame, frames=())
        obj_cached = _make_mail(dev_cached)
        obj_cached.mail_badge_pixels = Mock(return_value=(0, 0))
        assert obj_cached.mail_claim_all(skip_first_screenshot=True) == 0
        assert dev_cached.screenshot_calls == 0

        # 2) skip_first_screenshot=True with image=None -> captures 1 frame on frame 0.
        dev_none = ReplayScreenshotDevice(image=None, frames=(frame,))
        obj_none = _make_mail(dev_none)
        obj_none.mail_badge_pixels = Mock(return_value=(0, 0))
        assert obj_none.mail_claim_all(skip_first_screenshot=True) == 0
        assert dev_none.screenshot_calls == 1

        # 3) Timeout exits cleanly under PatchTime when badge stays unread and button never clicks.
        anchor = datetime.datetime(2026, 12, 29, 12, 0, 0, tzinfo=datetime.timezone.utc)
        with PatchTime(anchor) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
            dev_to = _TimeAdvancingReplayDevice(
                pt,
                step_seconds=100,
                image=None,
                frames=(frame,) * 5,
            )
            obj_to = _make_mail(dev_to)
            obj_to.mail_badge_pixels = Mock(return_value=(500, 0))
            obj_to.appear_then_click = Mock(return_value=False)
            assert obj_to.mail_claim_all(skip_first_screenshot=True) == 0
            assert dev_to.screenshot_calls == 1

    def test_crosscore_handle_app_boot_cached_none_and_timeout(self):
        server.set_server('crosscore')
        from module.crosscore.crosscore_ui import CROSSCORE_BOOT_TIMEOUT, CrosscoreUI

        frame = np.zeros((720, 1280, 3), dtype=np.uint8)

        def _make_ui(dev, at_main=False):
            ui = CrosscoreUI.__new__(CrosscoreUI)
            ui.device = dev
            ui.interval_timer = {}
            ui.ui_page_appear = Mock(return_value=at_main)
            ui.handle_item_popup = Mock(return_value=False)
            ui.handle_lobby_popup = Mock(return_value=False)
            ui.handle_sign_in = Mock(return_value=False)
            ui.handle_exit_dialog = Mock(return_value=False)
            ui.handle_title_start = Mock(return_value=False)
            ui.handle_home = Mock(return_value=False)
            ui.handle_sub_page = Mock(return_value=False)
            return ui

        # 1) skip_first_screenshot=True with cached frame -> 0 extra screenshots.
        dev_cached = ReplayScreenshotDevice(image=frame, frames=())
        ui_cached = _make_ui(dev_cached, at_main=True)
        assert ui_cached.handle_app_boot(skip_first_screenshot=True) is True
        assert dev_cached.screenshot_calls == 0

        # 2) skip_first_screenshot=True with image=None -> captures 1 frame on frame 0.
        dev_none = ReplayScreenshotDevice(image=None, frames=(frame,))
        ui_none = _make_ui(dev_none, at_main=True)
        assert ui_none.handle_app_boot(skip_first_screenshot=True) is True
        assert dev_none.screenshot_calls == 1

        # 3) Timeout raises GameStuckError cleanly under PatchTime (count=3).
        anchor = datetime.datetime(2026, 12, 29, 12, 0, 0, tzinfo=datetime.timezone.utc)
        with PatchTime(anchor) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
            dev_to = _TimeAdvancingReplayDevice(
                pt,
                step_seconds=CROSSCORE_BOOT_TIMEOUT + 1,
                image=None,
                frames=(frame,) * 10,
            )
            ui_to = _make_ui(dev_to, at_main=False)
            with pytest.raises(GameStuckError):
                ui_to.handle_app_boot(skip_first_screenshot=True)
            assert dev_to.screenshot_calls == 4
            assert dev_to.stuck_clears == 4


# ---------------------------------------------------------------------------
# 5. Hazeworld Boot.handle_app_boot() timeout regressions
# ---------------------------------------------------------------------------


class TestHazeworldBootTimeouts:
    _ANCHOR = datetime.datetime(2026, 12, 29, 12, 0, 0, tzinfo=datetime.timezone.utc)

    def _make_boot(
        self,
        dev,
        *,
        ui_page_appear=None,
        appear=None,
        appear_then_click=None,
        boot_init_loading=None,
        boot_download_status=None,
    ):
        from module.hazeworld.boot import Boot

        class _ProbeBoot(Boot, ModuleBase):
            pass

        obj = _ProbeBoot(SimpleNamespace(), device=dev)
        obj.interval_timer = {}
        obj.ui_page_appear = Mock(side_effect=ui_page_appear) if callable(ui_page_appear) else Mock(return_value=bool(ui_page_appear))
        obj.handle_exit_confirm = Mock(return_value=False)
        obj.handle_reward = Mock(return_value=False)
        obj.handle_sign_in = Mock(return_value=False)
        obj.handle_download_notice = Mock(return_value=False)
        obj.appear = Mock(side_effect=appear) if callable(appear) else Mock(return_value=bool(appear))
        obj.appear_then_click = Mock(side_effect=appear_then_click) if callable(appear_then_click) else Mock(return_value=bool(appear_then_click))
        obj.boot_init_loading = Mock(side_effect=boot_init_loading) if callable(boot_init_loading) else Mock(return_value=bool(boot_init_loading))
        obj.boot_download_status = Mock(side_effect=boot_download_status) if callable(boot_download_status) else Mock(return_value=boot_download_status)
        return Boot, obj

    def test_persistent_login_announce_times_out(self):
        prev = server.server
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        try:
            server.set_server('hazeworld')
            with PatchTime(self._ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(pt, step_seconds=40, image=None, frames=(frame,) * 12)
                Boot, boot = self._make_boot(dev, appear=True)
                with pytest.raises(GameStuckError, match='did not reach page_main'):
                    boot.handle_app_boot(skip_first_screenshot=True)
                assert dev.screenshot_calls == 7
                assert dev.adb_commands
                assert all(cmd == ['input', 'keyevent', '4'] for cmd in dev.adb_commands)
                assert not Boot.INIT_LOADING_WAIT.started()
        finally:
            server.set_server(prev)

    def test_persistent_login_announce_cooldown_times_out(self):
        prev = server.server
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        try:
            server.set_server('hazeworld')
            with PatchTime(self._ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(pt, step_seconds=1, image=None, frames=(frame,) * 250)
                Boot, boot = self._make_boot(dev, appear=True)
                with pytest.raises(GameStuckError, match='did not reach page_main'):
                    boot.handle_app_boot(skip_first_screenshot=True)
                assert dev.screenshot_calls == 241
                assert len(dev.adb_commands) < dev.screenshot_calls
                assert not Boot.INIT_LOADING_WAIT.started()
        finally:
            server.set_server(prev)

    def test_login_announce_dismissed_then_page_main(self):
        prev = server.server
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        try:
            server.set_server('hazeworld')
            with PatchTime(self._ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(pt, step_seconds=5, image=None, frames=(frame,) * 5)
                Boot, boot = self._make_boot(
                    dev,
                    ui_page_appear=lambda _page: dev.screenshot_calls >= 2,
                    appear=lambda btn, offset=None: dev.screenshot_calls == 1,
                )
                assert boot.handle_app_boot(skip_first_screenshot=True) is True
                assert dev.screenshot_calls == 2
                assert dev.adb_commands == [['input', 'keyevent', '4']]
                assert not Boot.INIT_LOADING_WAIT.started()
        finally:
            server.set_server(prev)

    def test_persistent_login_touch_start_times_out(self):
        prev = server.server
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        try:
            server.set_server('hazeworld')
            with PatchTime(self._ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(pt, step_seconds=40, image=None, frames=(frame,) * 12)
                Boot, boot = self._make_boot(dev, appear_then_click=True)
                with pytest.raises(GameStuckError, match='did not reach page_main'):
                    boot.handle_app_boot(skip_first_screenshot=True)
                assert dev.screenshot_calls == 7
                assert not Boot.INIT_LOADING_WAIT.started()
        finally:
            server.set_server(prev)

    def test_slow_screenshots_respect_timeout_count(self):
        prev = server.server
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        try:
            server.set_server('hazeworld')
            with PatchTime(self._ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(pt, step_seconds=100, image=None, frames=(frame,) * 10)
                Boot, boot = self._make_boot(dev)
                with pytest.raises(GameStuckError, match='did not reach page_main'):
                    boot.handle_app_boot(skip_first_screenshot=True)
                assert dev.screenshot_calls == 4
                assert dev.stuck_clears == 4
                assert not Boot.INIT_LOADING_WAIT.started()
        finally:
            server.set_server(prev)

    def test_long_init_loading_succeeds_and_stuck_init_loading_times_out(self):
        prev = server.server
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        try:
            server.set_server('hazeworld')
            with PatchTime(self._ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                from module.hazeworld.boot import Boot

                # Seed a stale timer from a previous run; entry clear() must wipe it.
                Boot.INIT_LOADING_WAIT._start = time.time() - 599
                dev_ok = _TimeAdvancingReplayDevice(pt, step_seconds=60, image=None, frames=(frame,) * 15)
                Boot, boot_ok = self._make_boot(
                    dev_ok,
                    boot_init_loading=lambda: dev_ok.screenshot_calls <= 6,
                    appear_then_click=lambda btn, offset=None, interval=None: 7 <= dev_ok.screenshot_calls <= 9,
                    ui_page_appear=lambda _page: dev_ok.screenshot_calls >= 10,
                )
                assert boot_ok.handle_app_boot(skip_first_screenshot=True) is True
                assert dev_ok.screenshot_calls == 10
                assert not Boot.INIT_LOADING_WAIT.started()

            with PatchTime(self._ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev_stuck = _TimeAdvancingReplayDevice(pt, step_seconds=100, image=None, frames=(frame,) * 12)
                Boot, boot_stuck = self._make_boot(dev_stuck, boot_init_loading=True)
                with pytest.raises(GameStuckError, match='resource initialisation'):
                    boot_stuck.handle_app_boot(skip_first_screenshot=True)
                assert dev_stuck.screenshot_calls == 8
                assert not Boot.INIT_LOADING_WAIT.started()
        finally:
            server.set_server(prev)

    def test_long_downloading_with_progress_resets_boot_timer(self):
        prev = server.server
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        statuses = iter([
            (100, 1000),
            (300, 1000),
            (500, 1000),
            (700, 1000),
            None,
        ])
        try:
            server.set_server('hazeworld')
            with PatchTime(self._ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(pt, step_seconds=150, image=None, frames=(frame,) * 12)
                Boot, boot = self._make_boot(
                    dev,
                    boot_download_status=lambda: next(statuses, None),
                    appear_then_click=lambda btn, offset=None, interval=None: dev.screenshot_calls == 6,
                    ui_page_appear=lambda _page: dev.screenshot_calls >= 7,
                )
                assert boot.handle_app_boot(skip_first_screenshot=True) is True
                assert dev.screenshot_calls == 7
                assert not Boot.INIT_LOADING_WAIT.started()
        finally:
            server.set_server(prev)

    def test_stalled_downloading_raises_game_stuck_error(self):
        prev = server.server
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        try:
            server.set_server('hazeworld')
            with PatchTime(self._ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(pt, step_seconds=100, image=None, frames=(frame,) * 10)
                Boot, boot = self._make_boot(dev, boot_download_status=(100, 1000))
                with pytest.raises(GameStuckError, match='进度五分钟没动'):
                    boot.handle_app_boot(skip_first_screenshot=True)
                assert dev.screenshot_calls == 5
                assert not Boot.INIT_LOADING_WAIT.started()
        finally:
            server.set_server(prev)

    def test_downloading_single_frame_miss_repeats_raise_stall(self):
        from module.hazeworld import boot as boot_mod

        prev = server.server
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        try:
            server.set_server('hazeworld')
            with (
                PatchTime(self._ANCHOR) as pt,
                patch('module.base.timer.time', side_effect=lambda: time.time()),
                patch.object(boot_mod.logger, 'info', wraps=boot_mod.logger.info) as log_info,
            ):
                # Repeating 5x (100, 1000) + 1x None at 40s/frame.
                dev = _TimeAdvancingReplayDevice(pt, step_seconds=40, image=None, frames=(frame,) * 30)
                Boot, boot = self._make_boot(
                    dev,
                    boot_download_status=lambda: None if dev.screenshot_calls % 6 == 0 else (100, 1000),
                )
                with pytest.raises(GameStuckError, match='进度五分钟没动'):
                    boot.handle_app_boot(skip_first_screenshot=True)
                finished_logs = [
                    call.args[0] for call in log_info.call_args_list
                    if call.args and 'Download finished' in str(call.args[0])
                ]
                assert finished_logs == []
                assert dev.screenshot_calls == 9
                assert not Boot.INIT_LOADING_WAIT.started()
        finally:
            server.set_server(prev)

    def test_downloading_real_ocr_single_blank_replay_raises_stall(self):
        from PIL import Image, ImageDraw, ImageFont
        from module.hazeworld import boot as boot_mod

        font_candidates = (
            Path(r'C:\Windows\Fonts\msyh.ttc'),
            Path(r'C:\Windows\Fonts\simhei.ttf'),
            Path(r'C:\Windows\Fonts\simsun.ttc'),
        )
        font_path = next((p for p in font_candidates if p.exists()), None)
        if font_path is None:
            pytest.skip('No CJK font available for synthetic download OCR frame')

        blank_frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        canvas = Image.new('RGB', (1280, 720), (0, 0, 0))
        draw = ImageDraw.Draw(canvas)
        font = ImageFont.truetype(str(font_path), 22)
        x1, y1, _x2, _y2 = boot_mod.BOOT_DOWNLOAD_AREA
        draw.text((x1 + 12, y1 + 4), '正在下载资源(100MB/1000MB)', fill=(255, 255, 255), font=font)
        dl_frame = np.array(canvas)

        prev = server.server
        try:
            server.set_server('hazeworld')
            # First assert real ONNX OCR parses both frames directly.
            probe_dev = ReplayScreenshotDevice(image=dl_frame, frames=())
            _Boot, probe = self._make_boot(probe_dev)
            probe.boot_download_status = boot_mod.Boot.boot_download_status.__get__(probe, type(probe))
            assert probe.boot_download_status() == (100.0, 1000.0)
            probe_dev.image = blank_frame
            assert probe.boot_download_status() is None

            frames = tuple(blank_frame if (idx + 1) % 6 == 0 else dl_frame for idx in range(24))
            with (
                PatchTime(self._ANCHOR) as pt,
                patch('module.base.timer.time', side_effect=lambda: time.time()),
                patch.object(boot_mod.logger, 'info', wraps=boot_mod.logger.info) as log_info,
            ):
                dev = _TimeAdvancingReplayDevice(pt, step_seconds=40, image=None, frames=frames)
                Boot, boot = self._make_boot(dev)
                boot.boot_download_status = boot_mod.Boot.boot_download_status.__get__(boot, type(boot))
                start_ts = time.time()
                with pytest.raises(GameStuckError, match='进度五分钟没动'):
                    boot.handle_app_boot(skip_first_screenshot=True)
                elapsed = time.time() - start_ts
                finished_logs = [
                    call.args[0] for call in log_info.call_args_list
                    if call.args and 'Download finished' in str(call.args[0])
                ]
                assert finished_logs == []
                assert dev.screenshot_calls == 9
                assert elapsed == pytest.approx(360.0)
                assert not Boot.INIT_LOADING_WAIT.started()
        finally:
            server.set_server(prev)

    def test_downloading_unreadable_regression_recovery_and_pack_mismatch(self):
        prev = server.server
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        seq = iter([
            (100, 1000),  # frame 1 (t=40): start
            (200, 1000),  # frame 2 (t=80): progress -> last_progress_at=80, max_done=200
            (0, 0),       # frame 3 (t=120): unreadable numbers
            (150, 1000),  # frame 4 (t=160): regression
            (200, 1000),  # frame 5 (t=200): recovery to previous max (not new progress)
            (500, 2000),  # frame 6 (t=240): mismatched pack total (must not reset stall)
        ])
        try:
            server.set_server('hazeworld')
            with PatchTime(self._ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(pt, step_seconds=40, image=None, frames=(frame,) * 20)
                Boot, boot = self._make_boot(
                    dev,
                    boot_download_status=lambda: next(seq, (200, 1000)),
                )
                with pytest.raises(GameStuckError, match='进度五分钟没动'):
                    boot.handle_app_boot(skip_first_screenshot=True)
                # Last real progress was frame 2 (t=80); stall fires at frame 10 (t=400, dt=320 > 300).
                assert dev.screenshot_calls == 10
                assert not Boot.INIT_LOADING_WAIT.started()
        finally:
            server.set_server(prev)

    def test_downloading_multi_frame_missing_preserves_session_and_init_elapsed(self):
        from module.hazeworld import boot as boot_mod

        prev = server.server
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        try:
            server.set_server('hazeworld')
            # Part A: Repeating 5x (100, 1000) + 3x None at 40s/frame keeps download session across re-entry.
            with (
                PatchTime(self._ANCHOR) as pt,
                patch('module.base.timer.time', side_effect=lambda: time.time()),
                patch.object(boot_mod.logger, 'info', wraps=boot_mod.logger.info) as log_info,
            ):
                dev = _TimeAdvancingReplayDevice(pt, step_seconds=40, image=None, frames=(frame,) * 25)
                Boot, boot = self._make_boot(
                    dev,
                    boot_download_status=lambda: (100, 1000) if (dev.screenshot_calls - 1) % 8 < 5 else None,
                )
                with pytest.raises(GameStuckError, match='进度五分钟没动'):
                    boot.handle_app_boot(skip_first_screenshot=True)
                finished_logs = [
                    call.args[0] for call in log_info.call_args_list
                    if call.args and 'Download finished' in str(call.args[0])
                ]
                assert finished_logs == []
                # Frame 1..5 dl, 6..7 None (unconfirmed exit), 8 None (re-entry check), 9 dl (t=360, stall>300).
                assert dev.screenshot_calls == 9
                assert not Boot.INIT_LOADING_WAIT.started()

            # Part B: 14x init (520s) + 5x (100, 1000) + 3x None + init preserves init_elapsed.
            with PatchTime(self._ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev_init = _TimeAdvancingReplayDevice(pt, step_seconds=40, image=None, frames=(frame,) * 40)

                def _init_check():
                    n = dev_init.screenshot_calls
                    return n <= 14 or n >= 23

                def _dl_check():
                    n = dev_init.screenshot_calls
                    if 15 <= n <= 19:
                        return (100, 1000)
                    return None

                Boot, boot_init = self._make_boot(
                    dev_init,
                    boot_init_loading=_init_check,
                    boot_download_status=_dl_check,
                )
                with pytest.raises(GameStuckError, match='resource initialisation'):
                    boot_init.handle_app_boot(skip_first_screenshot=True)
                # init_elapsed reaches 640s > 600s on frame 25 (would be far later if cleared on frame 21).
                assert dev_init.screenshot_calls == 25
                assert not Boot.INIT_LOADING_WAIT.started()
        finally:
            server.set_server(prev)

    def test_downloading_continuous_progress_exceeds_total_timeout(self):
        from module.hazeworld.boot import BOOT_DOWNLOAD_TIMEOUT

        prev = server.server
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        try:
            server.set_server('hazeworld')
            with PatchTime(self._ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(pt, step_seconds=200, image=None, frames=(frame,) * 30)
                Boot, boot = self._make_boot(
                    dev,
                    boot_download_status=lambda: (100 + dev.screenshot_calls * 10, 10000),
                )
                start_ts = time.time()
                with pytest.raises(GameStuckError, match='超过一小时还没结束'):
                    boot.handle_app_boot(skip_first_screenshot=True)
                elapsed = time.time() - start_ts
                assert elapsed > BOOT_DOWNLOAD_TIMEOUT
                # Frame 1 starts at t=200; frame 20 reaches t=4000 (3800s > 3600s, total_checks=19 > 3).
                assert dev.screenshot_calls == 20
                assert not Boot.INIT_LOADING_WAIT.started()
        finally:
            server.set_server(prev)

    def test_downloading_exits_immediately_on_positive_post_screen(self):
        from module.hazeworld.assets import LOGIN_TOUCH_START

        prev = server.server
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        try:
            server.set_server('hazeworld')
            # Case 1: LOGIN_TOUCH_START appears right on the 1st missing frame after download.
            with PatchTime(self._ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                statuses = iter([(100, 1000), (300, 1000), None])
                dev = _TimeAdvancingReplayDevice(pt, step_seconds=40, image=None, frames=(frame,) * 10)
                Boot, boot = self._make_boot(
                    dev,
                    boot_download_status=lambda: next(statuses, None),
                    appear=lambda btn, offset=None: btn is LOGIN_TOUCH_START and dev.screenshot_calls == 3,
                    appear_then_click=lambda btn, offset=None, interval=None: btn is LOGIN_TOUCH_START and dev.screenshot_calls == 4,
                    ui_page_appear=lambda _page: dev.screenshot_calls >= 5,
                )
                assert boot.handle_app_boot(skip_first_screenshot=True) is True
                assert dev.screenshot_calls == 5
                assert not Boot.INIT_LOADING_WAIT.started()

            # Case 2: page_main appears right on the 1st missing frame -> returns immediately on frame 3.
            with PatchTime(self._ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                statuses_home = iter([(100, 1000), (300, 1000), None])
                dev_home = _TimeAdvancingReplayDevice(pt, step_seconds=40, image=None, frames=(frame,) * 10)
                Boot, boot_home = self._make_boot(
                    dev_home,
                    boot_download_status=lambda: next(statuses_home, None),
                    ui_page_appear=lambda _page: dev_home.screenshot_calls >= 3,
                )
                assert boot_home.handle_app_boot(skip_first_screenshot=True) is True
                assert dev_home.screenshot_calls == 3
                assert not Boot.INIT_LOADING_WAIT.started()
        finally:
            server.set_server(prev)

    def test_alternating_init_loading_and_login_announce_times_out(self):
        prev = server.server
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        try:
            server.set_server('hazeworld')
            with PatchTime(self._ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                # Repeating 5x BOOT_INIT_LOADING + 1x LOGIN_ANNOUNCE at 40s/frame.
                dev = _TimeAdvancingReplayDevice(pt, step_seconds=40, image=None, frames=(frame,) * 30)
                Boot, boot = self._make_boot(
                    dev,
                    appear=lambda btn, offset=None: dev.screenshot_calls % 6 == 0,
                    boot_init_loading=lambda: dev.screenshot_calls % 6 != 0,
                )
                with pytest.raises(GameStuckError, match='resource initialisation'):
                    boot.handle_app_boot(skip_first_screenshot=True)
                assert dev.screenshot_calls == 20
                assert not Boot.INIT_LOADING_WAIT.started()
        finally:
            server.set_server(prev)

    def test_alternating_init_loading_and_blank_times_out(self):
        prev = server.server
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        try:
            server.set_server('hazeworld')
            with PatchTime(self._ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                # Repeating 5x BOOT_INIT_LOADING + 1x blank at 40s/frame.
                dev = _TimeAdvancingReplayDevice(pt, step_seconds=40, image=None, frames=(frame,) * 30)
                Boot, boot = self._make_boot(
                    dev,
                    boot_init_loading=lambda: dev.screenshot_calls % 6 != 0,
                )
                with pytest.raises(GameStuckError, match='resource initialisation'):
                    boot.handle_app_boot(skip_first_screenshot=True)
                assert dev.screenshot_calls == 20
                assert not Boot.INIT_LOADING_WAIT.started()
        finally:
            server.set_server(prev)

    def test_init_loading_tolerates_single_blank_misread(self):
        prev = server.server
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        try:
            server.set_server('hazeworld')
            with PatchTime(self._ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                # 3x init + 1x blank + 3x init + title -> page_main at 40s/frame.
                dev = _TimeAdvancingReplayDevice(pt, step_seconds=40, image=None, frames=(frame,) * 15)
                init_wait_on_blank = []

                def _init_check():
                    if dev.screenshot_calls == 4:
                        return False
                    return dev.screenshot_calls <= 7

                def _download_check():
                    if dev.screenshot_calls == 4:
                        init_wait_on_blank.append(Boot.INIT_LOADING_WAIT.started())
                    return None

                Boot, boot = self._make_boot(
                    dev,
                    boot_init_loading=_init_check,
                    boot_download_status=_download_check,
                    appear_then_click=lambda btn, offset=None, interval=None: dev.screenshot_calls == 8,
                    ui_page_appear=lambda _page: dev.screenshot_calls >= 9,
                )
                assert boot.handle_app_boot(skip_first_screenshot=True) is True
                assert dev.screenshot_calls == 9
                assert init_wait_on_blank == [True]
                assert not Boot.INIT_LOADING_WAIT.started()
        finally:
            server.set_server(prev)

    def test_init_loading_repeated_multi_frame_misses_time_out(self):
        prev = server.server
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        try:
            server.set_server('hazeworld')
            for mode in ('announce', 'blank'):
                with PatchTime(self._ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                    # Repeating 3x init + 3x (announce or blank) at 40s/frame.
                    dev = _TimeAdvancingReplayDevice(pt, step_seconds=40, image=None, frames=(frame,) * 30)
                    is_init = lambda: (dev.screenshot_calls - 1) % 6 < 3
                    appear = (lambda btn, offset=None: (dev.screenshot_calls - 1) % 6 >= 3) if mode == 'announce' else False
                    Boot, boot = self._make_boot(
                        dev,
                        appear=appear,
                        boot_init_loading=is_init,
                    )
                    with pytest.raises(GameStuckError, match='did not reach page_main'):
                        boot.handle_app_boot(skip_first_screenshot=True)
                    assert dev.screenshot_calls == 16
                    assert not Boot.INIT_LOADING_WAIT.started()
        finally:
            server.set_server(prev)

    def test_downloading_announce_popup_raises_stall_without_finished_log(self):
        from module.hazeworld import boot as boot_mod
        from module.hazeworld.assets import LOGIN_ANNOUNCE

        prev = server.server
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        try:
            server.set_server('hazeworld')
            with (
                PatchTime(self._ANCHOR) as pt,
                patch('module.base.timer.time', side_effect=lambda: time.time()),
                patch.object(boot_mod.logger, 'info', wraps=boot_mod.logger.info) as log_info,
            ):
                # Repeating 5x (100, 1000) + 1x LOGIN_ANNOUNCE at 40s/frame.
                dev = _TimeAdvancingReplayDevice(pt, step_seconds=40, image=None, frames=(frame,) * 20)
                Boot, boot = self._make_boot(
                    dev,
                    appear=lambda btn, offset=None: btn is LOGIN_ANNOUNCE and dev.screenshot_calls % 6 == 0,
                    boot_download_status=lambda: None if dev.screenshot_calls % 6 == 0 else (100, 1000),
                )
                start_ts = time.time()
                with pytest.raises(GameStuckError, match='进度五分钟没动'):
                    boot.handle_app_boot(skip_first_screenshot=True)
                elapsed = time.time() - start_ts
                finished_logs = [
                    call.args[0] for call in log_info.call_args_list
                    if call.args and 'Download finished' in str(call.args[0])
                ]
                assert finished_logs == []
                assert dev.screenshot_calls == 9
                assert elapsed == pytest.approx(360.0)
                assert not Boot.INIT_LOADING_WAIT.started()
        finally:
            server.set_server(prev)

    def test_downloading_init_loading_yield_raises_stall_without_finished_log(self):
        from module.hazeworld import boot as boot_mod

        prev = server.server
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        try:
            server.set_server('hazeworld')
            with (
                PatchTime(self._ANCHOR) as pt,
                patch('module.base.timer.time', side_effect=lambda: time.time()),
                patch.object(boot_mod.logger, 'info', wraps=boot_mod.logger.info) as log_info,
            ):
                # Repeating 5x (100, 1000) + 1x BOOT_INIT_LOADING at 40s/frame.
                dev = _TimeAdvancingReplayDevice(pt, step_seconds=40, image=None, frames=(frame,) * 20)
                Boot, boot = self._make_boot(
                    dev,
                    boot_init_loading=lambda: dev.screenshot_calls % 6 == 0,
                    boot_download_status=lambda: None if dev.screenshot_calls % 6 == 0 else (100, 1000),
                )
                start_ts = time.time()
                with pytest.raises(GameStuckError, match='进度五分钟没动'):
                    boot.handle_app_boot(skip_first_screenshot=True)
                elapsed = time.time() - start_ts
                finished_logs = [
                    call.args[0] for call in log_info.call_args_list
                    if call.args and 'Download finished' in str(call.args[0])
                ]
                assert finished_logs == []
                assert dev.screenshot_calls == 9
                assert elapsed == pytest.approx(360.0)
                assert not Boot.INIT_LOADING_WAIT.started()
        finally:
            server.set_server(prev)

    def test_downloading_other_popups_and_single_title_stall_cleanly(self):
        from module.hazeworld import boot as boot_mod
        from module.hazeworld.assets import (
            EXIT_CONFIRM,
            LOGIN_DOWNLOAD_NOTICE,
            LOGIN_TOUCH_START,
        )

        prev = server.server
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        try:
            server.set_server('hazeworld')
            for target in (EXIT_CONFIRM, LOGIN_DOWNLOAD_NOTICE, LOGIN_TOUCH_START):
                with (
                    PatchTime(self._ANCHOR) as pt,
                    patch('module.base.timer.time', side_effect=lambda: time.time()),
                    patch.object(boot_mod.logger, 'info', wraps=boot_mod.logger.info) as log_info,
                ):
                    dev = _TimeAdvancingReplayDevice(pt, step_seconds=40, image=None, frames=(frame,) * 20)
                    Boot, boot = self._make_boot(
                        dev,
                        appear=lambda btn, offset=None, t=target: btn is t and dev.screenshot_calls % 6 == 0,
                        boot_download_status=lambda: None if dev.screenshot_calls % 6 == 0 else (100, 1000),
                    )
                    start_ts = time.time()
                    with pytest.raises(GameStuckError, match='进度五分钟没动'):
                        boot.handle_app_boot(skip_first_screenshot=True)
                    elapsed = time.time() - start_ts
                    finished_logs = [
                        call.args[0] for call in log_info.call_args_list
                        if call.args and 'Download finished' in str(call.args[0])
                    ]
                    assert finished_logs == []
                    assert dev.screenshot_calls == 9
                    assert elapsed == pytest.approx(360.0)
                    assert not Boot.INIT_LOADING_WAIT.started()
        finally:
            server.set_server(prev)

    def test_downloading_first_frame_bad_total_calibrates_without_false_stall(self):
        prev = server.server
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        schedule = [
            (40, (100, 100), False),
            (80, (110, 1000), False),
            (120, (120, 1000), False),
            (200, (140, 1000), False),
            (280, (160, 1000), False),
            (360, (180, 1000), False),
            (400, None, True),
        ]

        class _ScheduledReplayDevice(ReplayScreenshotDevice):
            def __init__(self, patch_ctx, timestamps, frames):
                super().__init__(image=None, frames=frames)
                self._patch_ctx = patch_ctx
                self._timestamps = list(timestamps)
                self._elapsed = 0
                self.stuck_clears = 0

            def screenshot(self):
                target_t = self._timestamps[self.screenshot_calls]
                self._patch_ctx.shift(target_t - self._elapsed)
                self._elapsed = target_t
                return super().screenshot()

            def stuck_record_clear(self):
                self.stuck_clears += 1

        try:
            server.set_server('hazeworld')
            with PatchTime(self._ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _ScheduledReplayDevice(
                    pt,
                    [item[0] for item in schedule],
                    (frame,) * len(schedule),
                )
                Boot, boot = self._make_boot(
                    dev,
                    boot_download_status=lambda: schedule[dev.screenshot_calls - 1][1],
                    ui_page_appear=lambda _page: schedule[dev.screenshot_calls - 1][2],
                )
                assert boot.handle_app_boot(skip_first_screenshot=True) is True
                assert dev.screenshot_calls == len(schedule)
                assert not Boot.INIT_LOADING_WAIT.started()
        finally:
            server.set_server(prev)

    def test_downloading_confirmed_bad_total_recalibrates_and_enforces_total_timeout(self):
        from module.hazeworld.boot import BOOT_DOWNLOAD_TIMEOUT

        prev = server.server
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        initial = [
            (100, 100),
            (100, 100),
            (110, 1000),
            (120, 1000),
            (130, 1000),
        ]
        try:
            server.set_server('hazeworld')
            with PatchTime(self._ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(pt, step_seconds=200, image=None, frames=(frame,) * 30)

                def _status():
                    idx = dev.screenshot_calls - 1
                    if idx < len(initial):
                        return initial[idx]
                    return (130 + (idx - len(initial) + 1) * 10, 1000)

                Boot, boot = self._make_boot(dev, boot_download_status=_status)
                start_ts = time.time()
                with pytest.raises(GameStuckError, match='超过一小时还没结束'):
                    boot.handle_app_boot(skip_first_screenshot=True)
                elapsed = time.time() - start_ts
                assert elapsed > BOOT_DOWNLOAD_TIMEOUT
                # Started at t=200; recalibrated at frame 5 (t=1000) without losing overall_started_at.
                assert dev.screenshot_calls == 20
                assert not Boot.INIT_LOADING_WAIT.started()

            # Direct cap check: at most BOOT_DOWNLOAD_MAX_RECALIBRATIONS (2) per boot.
            session = {
                'active': True,
                'overall_started_at': 0.0,
                'started_at': 0.0,
                'total_checks': 0,
                'last_progress_at': 0.0,
                'stall_checks': 0,
                'pack_total': 100.0,
                'max_done': 100.0,
                'candidate_total': 0.0,
                'candidate_streak': 0,
                'candidate_first_done': 0.0,
                'candidate_last_done': 0.0,
                'recalibrations': 0,
                'had_progress': False,
                'confirmed_finished': False,
                'post_reset_done': False,
                'phase_left': False,
                'notice_seen': False,
                'title_streak': 0,
            }
            for step, (done, total) in enumerate([
                (10, 500), (20, 500), (30, 500),
                (10, 900), (20, 900), (30, 900),
                (10, 1500), (20, 1500), (30, 1500),
            ], start=1):
                Boot._record_download_progress(session, done, total, float(step * 40))
            assert session['recalibrations'] == 2
            assert session['pack_total'] == 900.0
            assert session['last_progress_at'] == 240.0
        finally:
            server.set_server(prev)

    def test_downloading_new_pack_after_notice_succeeds_and_respects_total_timeout(self):
        from module.hazeworld.assets import LOGIN_DOWNLOAD_NOTICE
        from module.hazeworld.boot import BOOT_DOWNLOAD_TIMEOUT

        prev = server.server
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        try:
            server.set_server('hazeworld')
            # Part A: Pack 1 (100..500/500) -> notice -> Pack 2 (100/2000, 200/2000) -> page_main.
            with PatchTime(self._ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                pack_seq = [
                    (100, 500),
                    (200, 500),
                    (300, 500),
                    (400, 500),
                    (500, 500),
                    None,  # frame 6: notice yields from handle_downloading
                    None,  # frame 7: handle_app_boot handles notice -> notice_seen=True
                    (100, 2000),
                    (200, 2000),
                    (300, 2000),
                    None,  # frame 11: page_main
                ]
                dev = _TimeAdvancingReplayDevice(pt, step_seconds=40, image=None, frames=(frame,) * 15)
                Boot, boot = self._make_boot(
                    dev,
                    appear=lambda btn, offset=None: btn is LOGIN_DOWNLOAD_NOTICE and dev.screenshot_calls in (6, 7),
                    boot_download_status=lambda: pack_seq[dev.screenshot_calls - 1],
                    ui_page_appear=lambda _page: dev.screenshot_calls >= 11,
                )
                boot.handle_download_notice = Mock(side_effect=lambda: dev.screenshot_calls == 7)
                assert boot.handle_app_boot(skip_first_screenshot=True) is True
                assert dev.screenshot_calls == 11
                assert not Boot.INIT_LOADING_WAIT.started()

            # Part B: Switching to a new pack after notice still enforces 3600s overall_started_at.
            with PatchTime(self._ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev_to = _TimeAdvancingReplayDevice(pt, step_seconds=100, image=None, frames=(frame,) * 45)

                def _alt_status():
                    n = dev_to.screenshot_calls
                    if n <= 18:
                        return (n * 100, 2000)
                    if n in (19, 20):
                        return None
                    return ((n - 20) * 100, 3000)

                Boot, boot_to = self._make_boot(
                    dev_to,
                    appear=lambda btn, offset=None: btn is LOGIN_DOWNLOAD_NOTICE and dev_to.screenshot_calls in (19, 20),
                    boot_download_status=_alt_status,
                )
                boot_to.handle_download_notice = Mock(side_effect=lambda: dev_to.screenshot_calls == 20)
                start_ts = time.time()
                with pytest.raises(GameStuckError, match='超过一小时还没结束'):
                    boot_to.handle_app_boot(skip_first_screenshot=True)
                elapsed = time.time() - start_ts
                assert elapsed > BOOT_DOWNLOAD_TIMEOUT
                # Pack 1 started at t=100; pack 2 switched at frame 22 (t=2200) without resetting overall_started_at.
                assert dev_to.screenshot_calls == 38
                assert not Boot.INIT_LOADING_WAIT.started()
        finally:
            server.set_server(prev)

    def test_downloading_stable_title_then_same_stalled_pack_raises_stall(self):
        from module.hazeworld import boot as boot_mod
        from module.hazeworld.assets import LOGIN_TOUCH_START

        prev = server.server
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        try:
            server.set_server('hazeworld')
            with (
                PatchTime(self._ANCHOR) as pt,
                patch('module.base.timer.time', side_effect=lambda: time.time()),
                patch.object(boot_mod.logger, 'info', wraps=boot_mod.logger.info) as log_info,
            ):
                # 3x (100, 1000) -> 2x LOGIN_TOUCH_START (phase_left=True) -> same stalled (100, 1000).
                dev = _TimeAdvancingReplayDevice(pt, step_seconds=40, image=None, frames=(frame,) * 20)
                Boot, boot = self._make_boot(
                    dev,
                    appear=lambda btn, offset=None: btn is LOGIN_TOUCH_START and dev.screenshot_calls in (4, 5),
                    appear_then_click=lambda btn, offset=None, interval=None: btn is LOGIN_TOUCH_START and dev.screenshot_calls == 5,
                    boot_download_status=lambda: None if dev.screenshot_calls in (4, 5) else (100, 1000),
                )
                start_ts = time.time()
                with pytest.raises(GameStuckError, match='进度五分钟没动'):
                    boot.handle_app_boot(skip_first_screenshot=True)
                elapsed = time.time() - start_ts
                finished_logs = [
                    call.args[0] for call in log_info.call_args_list
                    if call.args and 'Download finished' in str(call.args[0])
                ]
                assert finished_logs == []
                assert dev.screenshot_calls == 9
                assert elapsed == pytest.approx(360.0)
                assert not Boot.INIT_LOADING_WAIT.started()
        finally:
            server.set_server(prev)

    def test_post_full_download_long_init_black_frame_matrix(self):
        from module.hazeworld.boot import BOOT_DOWNLOAD_TIMEOUT
        from module.hazeworld.assets import LOGIN_ANNOUNCE

        prev = server.server
        frame = np.zeros((720, 1280, 3), dtype=np.uint8)
        try:
            server.set_server('hazeworld')

            # Exact handoff matrix (10s/frame): 1x(900/1000), 4x(1000/1000), 36x init, frame 42 home vs black->home.
            for label, tail_home_frames in (('direct_home', {42}), ('black_then_home', {43})):
                with PatchTime(self._ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                    dev = _TimeAdvancingReplayDevice(pt, step_seconds=10, image=None, frames=(frame,) * 50)

                    def _dl():
                        n = dev.screenshot_calls
                        if n == 1:
                            return (900, 1000)
                        if 2 <= n <= 5:
                            return (1000, 1000)
                        return None

                    Boot, boot = self._make_boot(
                        dev,
                        boot_init_loading=lambda: 6 <= dev.screenshot_calls <= 41,
                        boot_download_status=_dl,
                        ui_page_appear=lambda _page: dev.screenshot_calls in tail_home_frames,
                    )
                    assert boot.handle_app_boot(skip_first_screenshot=True) is True, label
                    assert dev.screenshot_calls == max(tail_home_frames), label

            # Init exceeding 600s after full download raises init error, NOT download stall.
            with PatchTime(self._ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(pt, step_seconds=20, image=None, frames=(frame,) * 50)
                Boot, boot = self._make_boot(
                    dev,
                    boot_init_loading=lambda: dev.screenshot_calls >= 6,
                    boot_download_status=lambda: (900, 1000) if dev.screenshot_calls == 1 else (
                        (1000, 1000) if dev.screenshot_calls <= 5 else None
                    ),
                )
                with pytest.raises(GameStuckError, match='resource initialisation'):
                    boot.handle_app_boot(skip_first_screenshot=True)

            # 5 frames stalled (1000/1000) + 1 frame announce or init flash still raises download stall.
            for flash_kind in ('announce', 'init'):
                with PatchTime(self._ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                    dev = _TimeAdvancingReplayDevice(pt, step_seconds=40, image=None, frames=(frame,) * 20)
                    Boot, boot = self._make_boot(
                        dev,
                        appear=lambda btn, offset=None, fk=flash_kind: (
                            fk == 'announce' and btn is LOGIN_ANNOUNCE and dev.screenshot_calls % 6 == 0
                        ),
                        boot_init_loading=lambda fk=flash_kind: fk == 'init' and dev.screenshot_calls % 6 == 0,
                        boot_download_status=lambda: None if dev.screenshot_calls % 6 == 0 else (1000, 1000),
                    )
                    with pytest.raises(GameStuckError, match='进度五分钟没动'):
                        boot.handle_app_boot(skip_first_screenshot=True)
                    assert dev.screenshot_calls < 20

            # Same-pack regression & recovery after confirmed init preserves consumed stall budget.
            with PatchTime(self._ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(pt, step_seconds=10, image=None, frames=(frame,) * 90)

                def _reg_dl():
                    n = dev.screenshot_calls
                    if n == 1:
                        return (900, 1000)
                    if 2 <= n <= 5:
                        return (1000, 1000)
                    if 6 <= n <= 40:
                        return None  # 350s confirmed init
                    if n == 41:
                        return (950, 1000)  # regression
                    return (1000, 1000)  # back to previous max_done, still stalled

                Boot, boot = self._make_boot(
                    dev,
                    boot_init_loading=lambda: 6 <= dev.screenshot_calls <= 40,
                    boot_download_status=_reg_dl,
                )
                with pytest.raises(GameStuckError, match='进度五分钟没动'):
                    boot.handle_app_boot(skip_first_screenshot=True)
                assert dev.screenshot_calls < 90

            # Continuous forward progress after confirmed init still enforces 3600s overall limit.
            with PatchTime(self._ANCHOR) as pt, patch('module.base.timer.time', side_effect=lambda: time.time()):
                dev = _TimeAdvancingReplayDevice(pt, step_seconds=100, image=None, frames=(frame,) * 45)
                Boot, boot = self._make_boot(
                    dev,
                    boot_download_status=lambda: (min(2000, dev.screenshot_calls * 50), 2000),
                )
                start_ts = time.time()
                with pytest.raises(GameStuckError, match='超过一小时还没结束'):
                    boot.handle_app_boot(skip_first_screenshot=True)
                assert time.time() - start_ts > BOOT_DOWNLOAD_TIMEOUT
        finally:
            server.set_server(prev)


# ---------------------------------------------------------------------------
# 6. Structural AST audit across all 9 game packages
# ---------------------------------------------------------------------------


def test_only_intentional_while_loops_remain_in_game_packages():
    found = []
    for pkg in GAME_PACKAGES:
        pkg_dir = REPO_ROOT / 'module' / pkg
        for py_path in sorted(pkg_dir.rglob('*.py')):
            if py_path.name == 'assets.py':
                continue
            found.extend(_find_infinite_while_loops(py_path))

    found_keys = [(rel, func) for rel, func, _ in found]
    assert len(found_keys) == len(set(found_keys)), f'Duplicate intentional while loops found: {found}'
    assert set(found_keys) == EXPECTED_INTENTIONAL_WHILE_LOOPS, (
        f'Unexpected infinite while loops.\n'
        f'Extra: {sorted(set(found_keys) - EXPECTED_INTENTIONAL_WHILE_LOOPS)}\n'
        f'Missing: {sorted(EXPECTED_INTENTIONAL_WHILE_LOOPS - set(found_keys))}\n'
        f'Full list: {found}'
    )
