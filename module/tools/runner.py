"""On-demand runner for standalone tools excluded from auto-scheduling."""

import sys

from alasio.backend.worker.bridge import BackendBridge
from alasio.base.scheduler.scheduler import SchedulerStop

from module.exception import (
    EmulatorNotRunningError,
    GameBugError,
    GameNotRunningError,
    GamePageUnknownError,
    GameStuckError,
    GameTooManyClickError,
    RequestHumanTakeover,
    ScriptError,
    TaskEnd,
    TaskFailed,
    TaskStop,
)
from module.logger import logger
from module.main import Scheduler as MainScheduler

# Tools that operate directly on whatever screen is currently shown without
# booting through the game's UI lobby flow.
_IN_PLACE_TOOLS = frozenset(('CrosscoreStory',))


class ToolScheduler(MainScheduler):
    """Run a single standalone tool from `TOOL_TASKS` without scheduling side effects."""

    tool_name: str = ''

    def _is_serial_enabled(self):
        # Standalone tools are manual/interactive and bypass the serial emulator queue.
        return False

    def _run_standalone_tool(self, task: str) -> bool:
        if task not in self.tool_tasks:
            logger.critical(f'Task `{task}` is not registered in TOOL_TASKS')
            return False

        try:
            func = getattr(self, task)
        except AttributeError:
            logger.critical(f'Standalone tool entry not defined: "{task}"')
            return False

        if not self._acquire_device_lease(task):
            logger.warning(f'Could not acquire device lease for standalone tool `{task}`')
            return False

        try:
            game = self.task_game(task)
            if game is not None:
                boot = task not in _IN_PLACE_TOOLS
                self.switch_game(game, boot=boot)
            func()
            return True
        except (TaskStop, TaskEnd):
            return True
        except (SchedulerStop, KeyboardInterrupt):
            raise SchedulerStop
        except (TaskFailed, EmulatorNotRunningError, GameNotRunningError, GameBugError) as e:
            logger.warning(f'Standalone tool `{task}` stopped: {e}')
            return False
        except (GameStuckError, GameTooManyClickError, GamePageUnknownError) as e:
            logger.error(e)
            self._save_error_log()
            return False
        except (RequestHumanTakeover, ScriptError) as e:
            logger.critical(e)
            return False
        except Exception as e:
            logger.exception(e)
            self._save_error_log()
            return False

    def run(self):
        task = self.tool_name
        backend = BackendBridge()
        self.stop_event = backend.scheduler_stopping
        self._in_loop = True
        ok = False
        stopped_by_user = False

        if task not in self.tool_tasks:
            logger.critical(f'Standalone tool `{task}` is not registered in TOOL_TASKS')
            if backend.inited:
                backend.send_worker_state('error')
            self._in_loop = False
            sys.exit(1)

        try:
            self.config.stop_event = backend.scheduler_stopping
            self.config.task = task
            self.config.init_task()
            self._on_task_switch(task)
            logger.hr0(task)
            ok = self._run_standalone_tool(task)
        except (SchedulerStop, KeyboardInterrupt):
            logger.info(f'Standalone tool `{task}` stopped by user')
            stopped_by_user = True
        finally:
            self._in_loop = False
            try:
                self._on_game_stop()
            except Exception as e:
                logger.warning(f'Failed to stop preview after tool `{task}`: {e}')
            self._release_device_lease()
            self._on_task_switch(None)
            self._on_idle()

        if not ok and not stopped_by_user and backend.inited and not backend.scheduler_stopping.is_set():
            backend.send_worker_state('error')
            sys.exit(1)

