from module.config._index.task_entry import TaskEntryGenerated
from module.scheduler.scheduler import AogsScheduler


class Scheduler(TaskEntryGenerated, AogsScheduler):
    """Unified Aogs scheduler combining generated task entries with AogsScheduler."""
