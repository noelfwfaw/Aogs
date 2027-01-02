import os

if os.environ.get('ALASIO_APP_ELECTRON_PID', ''):
    try:
        from deploy.patches.electron_auth import redirect_process_stdout_to_devnull

        redirect_process_stdout_to_devnull()
    except Exception:
        pass

from module.config._index.task_entry import TaskEntryGenerated
from module.scheduler.scheduler import AogsScheduler


class Scheduler(TaskEntryGenerated, AogsScheduler):
    """Unified Aogs scheduler combining generated task entries with AogsScheduler."""
