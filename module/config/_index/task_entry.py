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

    def BrowndustEvent(self):
        from module.browndust.event import BrowndustEvent
        BrowndustEvent(config=self.config, device=self.device).run()

    def BrowndustHunt(self):
        from module.browndust.hunt import BrowndustHunt
        BrowndustHunt(config=self.config, device=self.device).run()

    def BrowndustMail(self):
        from module.browndust.mail import BrowndustMail
        BrowndustMail(config=self.config, device=self.device).run()

    def BrowndustManager(self):
        from module.browndust.manager import BrowndustManager
        BrowndustManager(config=self.config, device=self.device).run()

    def BrowndustPass(self):
        from module.browndust.battle_pass import BrowndustPass
        BrowndustPass(config=self.config, device=self.device).run()

    def BrowndustRedeem(self):
        from module.browndust.redeem import BrowndustRedeem
        BrowndustRedeem(config=self.config, device=self.device).run()

    def BrowndustSummon(self):
        from module.browndust.summon import BrowndustSummon
        BrowndustSummon(config=self.config, device=self.device).run()

    def BrowndustTask(self):
        from module.browndust.task import BrowndustTask
        BrowndustTask(config=self.config, device=self.device).run()

    def CrosscoreBase(self):
        from module.crosscore.base import CrosscoreBase
        CrosscoreBase(config=self.config, device=self.device).run()

    def CrosscoreChip(self):
        from module.crosscore.chip import CrosscoreChip
        CrosscoreChip(config=self.config, device=self.device).run()

    def CrosscoreEvent(self):
        from module.crosscore.event import CrosscoreEvent
        CrosscoreEvent(config=self.config, device=self.device).run()

    def CrosscoreExercise(self):
        from module.crosscore.exercise import CrosscoreExercise
        CrosscoreExercise(config=self.config, device=self.device).run()

    def CrosscoreExplore(self):
        from module.crosscore.explore import CrosscoreExplore
        CrosscoreExplore(config=self.config, device=self.device).run()

    def CrosscoreMail(self):
        from module.crosscore.mail import CrosscoreMail
        CrosscoreMail(config=self.config, device=self.device).run()

    def CrosscoreMain(self):
        from module.crosscore.main import CrosscoreMain
        CrosscoreMain(config=self.config, device=self.device).run()

    def CrosscorePass(self):
        from module.crosscore.battle_pass import CrosscorePass
        CrosscorePass(config=self.config, device=self.device).run()

    def CrosscoreRedeem(self):
        from module.crosscore.redeem import CrosscoreRedeem
        CrosscoreRedeem(config=self.config, device=self.device).run()

    def CrosscoreStory(self):
        from module.crosscore.story import CrosscoreStory
        CrosscoreStory(config=self.config, device=self.device).run()

    def CrosscoreTask(self):
        from module.crosscore.task import CrosscoreTask
        CrosscoreTask(config=self.config, device=self.device).run()

    def CrosscoreWeekly(self):
        from module.crosscore.weekly import CrosscoreWeekly
        CrosscoreWeekly(config=self.config, device=self.device).run()

    def PromiliaActivity(self):
        from module.promilia.activity import PromiliaActivity
        PromiliaActivity(config=self.config, device=self.device).run()

    def Starsavior2(self):
        from module.starsavior.reroll.task import Starsavior2
        Starsavior2(config=self.config, device=self.device).run()

    def TrickcalClass(self):
        from module.trickcal.class_task import TrickcalClass
        TrickcalClass(config=self.config, device=self.device).run()

    def TrickcalDoll(self):
        from module.trickcal.doll import TrickcalDoll
        TrickcalDoll(config=self.config, device=self.device).run()

    def TrickcalDungeon(self):
        from module.trickcal.dungeon import TrickcalDungeon
        TrickcalDungeon(config=self.config, device=self.device).run()

    def TrickcalEvent(self):
        from module.trickcal.event import TrickcalEvent
        TrickcalEvent(config=self.config, device=self.device).run()

    def TrickcalFriend(self):
        from module.trickcal.friend import TrickcalFriend
        TrickcalFriend(config=self.config, device=self.device).run()

    def TrickcalLogin(self):
        from module.trickcal.trickcal_login import TrickcalLogin
        TrickcalLogin(config=self.config, device=self.device).run()

    def TrickcalMail(self):
        from module.trickcal.mail import TrickcalMail
        TrickcalMail(config=self.config, device=self.device).run()

    def TrickcalNormalShop(self):
        from module.trickcal.normal_shop import TrickcalNormalShop
        TrickcalNormalShop(config=self.config, device=self.device).run()

    def TrickcalOrder(self):
        from module.trickcal.order import TrickcalOrder
        TrickcalOrder(config=self.config, device=self.device).run()

    def TrickcalPass(self):
        from module.trickcal.pass_task import TrickcalPass
        TrickcalPass(config=self.config, device=self.device).run()

    def TrickcalPvp(self):
        from module.trickcal.pvp import TrickcalPvp
        TrickcalPvp(config=self.config, device=self.device).run()

    def TrickcalShop(self):
        from module.trickcal.shop import TrickcalShop
        TrickcalShop(config=self.config, device=self.device).run()

    def TrickcalTask(self):
        from module.trickcal.task import TrickcalTask
        TrickcalTask(config=self.config, device=self.device).run()
