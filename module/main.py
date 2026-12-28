from module.config._index.task_entry import TaskEntryGenerated
from module.config.config import Config
from module.scheduler.scheduler import AogsScheduler


class Scheduler(TaskEntryGenerated, AogsScheduler):
    """Unified Aogs scheduler combining generated task entries with AogsScheduler."""

    def create_config(self):
        return Config(self.config_name)

    def create_device(self):
        from module.device.device import Device
        return Device(config=self.config)
