from alasio.base.scheduler.task_entry import alasio_task
from alasio.logger import logger


class DeviceSchedulerTasks:
    """
    Scheduler tasks that control the device and game lifecycle.

    Named `DeviceSchedulerTasks` rather than `Device` to avoid colliding with
    the `module.device.device.Device` driver class.
    """

    def __init__(self, config, device):
        self.config = config
        self.device = device

    @alasio_task('RestartDevice')
    def restart_device(self):
        logger.info('Restart device')
        self.config.task_delay(server_update=True)

    @alasio_task('RestartGame')
    def restart_game(self):
        logger.info('Restart game')
        if self.device is not None and hasattr(self.device, 'app_stop'):
            try:
                self.device.app_stop()
            except Exception as e:
                logger.warning(f'RestartGame app_stop warning: {e}')
        self.config.task_delay(server_update=True)

    @alasio_task('StopDevice')
    def stop_device(self):
        logger.info('Stop device')
        if self.device is not None and hasattr(self.device, 'emulator_stop_and_wait'):
            try:
                self.device.emulator_stop_and_wait()
            except Exception as e:
                logger.warning(f'StopDevice warning: {e}')

    @alasio_task('StopGame')
    def stop_game(self):
        logger.info('Stop game')
        if self.device is not None and hasattr(self.device, 'app_stop'):
            try:
                self.device.app_stop()
            except Exception as e:
                logger.warning(f'StopGame warning: {e}')

    @alasio_task('GotoMain')
    def goto_main(self):
        logger.info('Goto main')
