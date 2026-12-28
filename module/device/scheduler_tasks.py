from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger


class DeviceSchedulerTasks:
    """
    Scheduler tasks that control the device and game lifecycle.

    Named `DeviceSchedulerTasks` rather than `Device` to avoid colliding with
    the Layer 1 `module.device.device.Device` driver class.
    """

    def __init__(self, config, device):
        self.config = config
        self.device = device

    @alasio_task('RestartDevice')
    def restart_device(self):
        logger.info('Restart device (placeholder)')
        self.config.task_delay(server_update=True)

    @alasio_task('RestartGame')
    def restart_game(self):
        logger.info('Restart game (placeholder)')
        self.config.task_delay(server_update=True)

    @alasio_task('StopDevice')
    def stop_device(self):
        logger.info('Stop device (placeholder)')

    @alasio_task('StopGame')
    def stop_game(self):
        logger.info('Stop game (placeholder)')

    @alasio_task('GotoMain')
    def goto_main(self):
        logger.info('Goto main (placeholder)')
