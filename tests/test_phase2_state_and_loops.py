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
        reason='cached_on_game_state is not available in alasio==2.0.10',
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
        assert TaskRuntimeState.current_task == ''
        assert TaskRuntimeState.current_game == ''
        assert TaskRuntimeState.boot_declined is False
        assert TaskRuntimeState.boot_download_started is False
        assert TaskRuntimeState.boot_client_updated is False

        sched = AogsScheduler('template')
        sched.game = 'lostsword'
        sched._send_scheduler_running = Mock()
        fake_dev = Mock()
        sched.__dict__['device'] = fake_dev

        TaskRuntimeState.boot_declined = True
        TaskRuntimeState.boot_download_started = True
        TaskRuntimeState.boot_client_updated = True
        _CustomTaskState.flag = True
        _CustomTaskState.count = 7

        sched._on_task_switch('LostswordMail')
        assert TaskRuntimeState.current_task == 'LostswordMail'
        assert TaskRuntimeState.current_game == 'lostsword'
        assert TaskRuntimeState.boot_declined is False
        assert TaskRuntimeState.boot_download_started is False
        assert TaskRuntimeState.boot_client_updated is False
        assert _CustomTaskState.flag is False
        assert _CustomTaskState.count == 0
        fake_dev.on_task_switch.assert_called_once_with()

        # Mutate again then idle -> everything resets back to static defaults.
        TaskRuntimeState.boot_declined = True
        _CustomTaskState.flag = True
        _CustomTaskState.count = 3
        sched._on_idle()
        assert TaskRuntimeState.current_task == ''
        assert TaskRuntimeState.current_game == ''
        assert TaskRuntimeState.boot_declined is False
        assert TaskRuntimeState.boot_download_started is False
        assert TaskRuntimeState.boot_client_updated is False
        assert _CustomTaskState.flag is False
        assert _CustomTaskState.count == 0
        fake_dev.on_idle.assert_called_once_with()

    def test_switch_game_and_boot_declined_sync(self):
        sched = AogsScheduler('template')
        sched.game = None
        sched.device = Mock(package='com.feimo.hazeworld.bilibili')
        sched.stop_games = Mock(return_value=True)
        sched.start = Mock()

        assert sched.switch_game('trickcal', boot=False) is True
        assert sched.game == 'trickcal'
        assert TaskRuntimeState.current_game == 'trickcal'
        assert AogsGameState.server == 'trickcal'

        # start() catches TaskEnd -> sets both sched.boot_declined and TaskRuntimeState.boot_declined.
        sched_start = AogsScheduler('template')
        sched_start.game = 'chaoszero'
        sched_start.device = Mock()
        ui = Mock()
        ui.app_start.side_effect = TaskEnd('maintenance')
        sched_start.game_ui = Mock(return_value=ui)
        sched_start.start()
        assert sched_start.boot_declined is True
        assert TaskRuntimeState.boot_declined is True

        # _run_task() clears boot_declined at entry and sets it again on RestartGame TaskStop.
        sched_start.RestartGame = Mock(side_effect=TaskStop('maintenance'))
        sched_start.switch_game = Mock()
        sched_start.peek_next_game = Mock(return_value='chaoszero')
        assert sched_start._run_task('RestartGame') is True
        assert sched_start.boot_declined is True
        assert TaskRuntimeState.boot_declined is True

        # Running a normal task clears boot_declined.
        sched_start.FakeTask = Mock()
        assert sched_start._run_task('FakeTask') is True
        assert sched_start.boot_declined is False
        assert TaskRuntimeState.boot_declined is False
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
# 5. Structural AST audit across all 9 game packages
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
