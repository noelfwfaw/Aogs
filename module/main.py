from module.config._index.task_entry import TaskEntryGenerated
from module.config.config import Config


class Scheduler(TaskEntryGenerated):
    def create_config(self):
        return Config(self.config_name)

    def create_device(self):
        from module.device.device import Device
        return Device(config=self.config)
