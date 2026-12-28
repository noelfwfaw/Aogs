from alasio.base.scheduler.scheduler import AlasioScheduler


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

class TaskEntryGenerated(AlasioScheduler):
    """
    Task entry functions, generated from @alasio_task() markers
    """

    def GotoMain(self):
        from module.device.scheduler_tasks import DeviceSchedulerTasks
        DeviceSchedulerTasks(config=self.config, device=self.device).goto_main()

    def RestartDevice(self):
        from module.device.scheduler_tasks import DeviceSchedulerTasks
        DeviceSchedulerTasks(config=self.config, device=self.device).restart_device()

    def RestartGame(self):
        from module.device.scheduler_tasks import DeviceSchedulerTasks
        DeviceSchedulerTasks(config=self.config, device=self.device).restart_game()

    def StopDevice(self):
        from module.device.scheduler_tasks import DeviceSchedulerTasks
        DeviceSchedulerTasks(config=self.config, device=self.device).stop_device()

    def StopGame(self):
        from module.device.scheduler_tasks import DeviceSchedulerTasks
        DeviceSchedulerTasks(config=self.config, device=self.device).stop_game()

    """
    ========== normal tasks ==========
    """

    def PromiliaActivity(self):
        from module.promilia.activity import PromiliaActivity
        PromiliaActivity(config=self.config, device=self.device).run()

    def Starsavior2(self):
        from module.starsavior.reroll.task import Starsavior2
        Starsavior2(config=self.config, device=self.device).run()
