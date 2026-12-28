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

    def ChaoszeroArk(self):
        from module.chaoszero.ark import ChaoszeroArk
        ChaoszeroArk(config=self.config, device=self.device).run()

    def ChaoszeroDaily(self):
        from module.chaoszero.daily import ChaoszeroDaily
        ChaoszeroDaily(config=self.config, device=self.device).run()

    def ChaoszeroMain(self):
        from module.chaoszero.main import ChaoszeroMain
        ChaoszeroMain(config=self.config, device=self.device).run()

    def ChaoszeroPass(self):
        from module.chaoszero.battle_pass import ChaoszeroPass
        ChaoszeroPass(config=self.config, device=self.device).run()

    def ChaoszeroRedeem(self):
        from module.chaoszero.redeem import ChaoszeroRedeem
        ChaoszeroRedeem(config=self.config, device=self.device).run()

    def ChaoszeroRogue(self):
        from module.chaoszero.rogue.task import ChaoszeroRogue
        ChaoszeroRogue(config=self.config, device=self.device).run()

    def ChaoszeroSimulation(self):
        from module.chaoszero.simulation import ChaoszeroSimulation
        ChaoszeroSimulation(config=self.config, device=self.device).run()

    def ChaoszeroTwilight(self):
        from module.chaoszero.twilight import ChaoszeroTwilight
        ChaoszeroTwilight(config=self.config, device=self.device).run()

    def ChaoszeroWeekly(self):
        from module.chaoszero.weekly import ChaoszeroWeekly
        ChaoszeroWeekly(config=self.config, device=self.device).run()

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

    def HazeworldArmor(self):
        from module.hazeworld.armor import HazeworldArmor
        HazeworldArmor(config=self.config, device=self.device).run()

    def HazeworldCore(self):
        from module.hazeworld.core import HazeworldCore
        HazeworldCore(config=self.config, device=self.device).run()

    def HazeworldExercise(self):
        from module.hazeworld.exercise import HazeworldExercise
        HazeworldExercise(config=self.config, device=self.device).run()

    def HazeworldFriend(self):
        from module.hazeworld.friend import HazeworldFriend
        HazeworldFriend(config=self.config, device=self.device).run()

    def HazeworldHonor(self):
        from module.hazeworld.honor import HazeworldHonor
        HazeworldHonor(config=self.config, device=self.device).run()

    def HazeworldLogistics(self):
        from module.hazeworld.logistics import HazeworldLogistics
        HazeworldLogistics(config=self.config, device=self.device).run()

    def HazeworldMail(self):
        from module.hazeworld.mail import HazeworldMail
        HazeworldMail(config=self.config, device=self.device).run()

    def HazeworldPass(self):
        from module.hazeworld.battle_pass import HazeworldPass
        HazeworldPass(config=self.config, device=self.device).run()

    def HazeworldRoom(self):
        from module.hazeworld.room import HazeworldRoom
        HazeworldRoom(config=self.config, device=self.device).run()

    def HazeworldShop(self):
        from module.hazeworld.shop import HazeworldShop
        HazeworldShop(config=self.config, device=self.device).run()

    def HazeworldSnowstorm(self):
        from module.hazeworld.snowstorm import HazeworldSnowstorm
        HazeworldSnowstorm(config=self.config, device=self.device).run()

    def HazeworldSupport(self):
        from module.hazeworld.support import HazeworldSupport
        HazeworldSupport(config=self.config, device=self.device).run()

    def HazeworldTask(self):
        from module.hazeworld.task import HazeworldTask
        HazeworldTask(config=self.config, device=self.device).run()

    def Hazeworldevent(self):
        from module.hazeworld.hazeworldevent import Hazeworldevent
        Hazeworldevent(config=self.config, device=self.device).run()

    def LostswordAffection(self):
        from module.lostsword.affection import LostswordAffection
        LostswordAffection(config=self.config, device=self.device).run()

    def LostswordArena(self):
        from module.lostsword.arena import LostswordArena
        LostswordArena(config=self.config, device=self.device).run()

    def LostswordAvalon(self):
        from module.lostsword.avalon import LostswordAvalon
        LostswordAvalon(config=self.config, device=self.device).run()

    def LostswordBoss(self):
        from module.lostsword.boss import LostswordBoss
        LostswordBoss(config=self.config, device=self.device).run()

    def LostswordCopy(self):
        from module.lostsword.copy import LostswordCopy
        LostswordCopy(config=self.config, device=self.device).run()

    def LostswordDungeon(self):
        from module.lostsword.dungeon import LostswordDungeon
        LostswordDungeon(config=self.config, device=self.device).run()

    def LostswordEvent(self):
        from module.lostsword.event import LostswordEvent
        LostswordEvent(config=self.config, device=self.device).run()

    def LostswordFriend(self):
        from module.lostsword.friend import LostswordFriend
        LostswordFriend(config=self.config, device=self.device).run()

    def LostswordGuild(self):
        from module.lostsword.guild import LostswordGuild
        LostswordGuild(config=self.config, device=self.device).run()

    def LostswordMail(self):
        from module.lostsword.mail import LostswordMail
        LostswordMail(config=self.config, device=self.device).run()

    def LostswordMain(self):
        from module.lostsword.main_story import LostswordMain
        LostswordMain(config=self.config, device=self.device).run()

    def LostswordMaze(self):
        from module.lostsword.maze import LostswordMaze
        LostswordMaze(config=self.config, device=self.device).run()

    def LostswordPass(self):
        from module.lostsword.battle_pass import LostswordBattlePass
        LostswordBattlePass(config=self.config, device=self.device).run()

    def LostswordRedeem(self):
        from module.lostsword.redeem import LostswordRedeem
        LostswordRedeem(config=self.config, device=self.device).run()

    def LostswordRoulette(self):
        from module.lostsword.roulette import LostswordRoulette
        LostswordRoulette(config=self.config, device=self.device).run()

    def LostswordRound(self):
        from module.lostsword.round_table import LostswordRoundTable
        LostswordRoundTable(config=self.config, device=self.device).run()

    def LostswordShop(self):
        from module.lostsword.shop import LostswordShop
        LostswordShop(config=self.config, device=self.device).run()

    def LostswordSlime(self):
        from module.lostsword.slime import LostswordSlime
        LostswordSlime(config=self.config, device=self.device).run()

    def LostswordStar(self):
        from module.lostsword.star import LostswordStar
        LostswordStar(config=self.config, device=self.device).run()

    def LostswordSummon(self):
        from module.lostsword.summon import LostswordSummon
        LostswordSummon(config=self.config, device=self.device).run()

    def LostswordTask(self):
        from module.lostsword.task import LostswordTask
        LostswordTask(config=self.config, device=self.device).run()

    def LostswordTreasure(self):
        from module.lostsword.treasure import LostswordTreasure
        LostswordTreasure(config=self.config, device=self.device).run()

    def LostswordWorldBoss(self):
        from module.lostsword.world_boss import LostswordWorldBoss
        LostswordWorldBoss(config=self.config, device=self.device).run()

    def PromiliaActivity(self):
        from module.promilia.activity import PromiliaActivity
        PromiliaActivity(config=self.config, device=self.device).run()

    def ResonanceBookMaze(self):
        from module.resonance.book_maze import ResonanceBookMaze
        ResonanceBookMaze(config=self.config, device=self.device).run()

    def ResonanceDaily(self):
        from module.resonance.daily import ResonanceDaily
        ResonanceDaily(config=self.config, device=self.device).run()

    def ResonanceDailyLike(self):
        from module.resonance.daily_like import ResonanceDailyLike
        ResonanceDailyLike(config=self.config, device=self.device).run()

    def ResonanceDeepDive(self):
        from module.resonance.deep_dive import ResonanceDeepDive
        ResonanceDeepDive(config=self.config, device=self.device).run()

    def ResonanceDispatch(self):
        from module.resonance.dispatch import ResonanceDispatch
        ResonanceDispatch(config=self.config, device=self.device).run()

    def ResonanceExchange(self):
        from module.resonance.exchange import ResonanceExchange
        ResonanceExchange(config=self.config, device=self.device).run()

    def ResonanceIsland(self):
        from module.resonance.island import ResonanceIsland
        ResonanceIsland(config=self.config, device=self.device).run()

    def ResonanceLocalShop(self):
        from module.resonance.local_shop import ResonanceLocalShop
        ResonanceLocalShop(config=self.config, device=self.device).run()

    def ResonanceMail(self):
        from module.resonance.mail import ResonanceMail
        ResonanceMail(config=self.config, device=self.device).run()

    def ResonanceMaterialPlanner(self):
        from module.resonance.material_planner import ResonanceMaterialPlanner
        ResonanceMaterialPlanner(config=self.config, device=self.device).run()

    def ResonanceOperations(self):
        from module.resonance.operations import ResonanceOperations
        ResonanceOperations(config=self.config, device=self.device).run()

    def ResonancePass(self):
        from module.resonance.battle_pass import ResonancePass
        ResonancePass(config=self.config, device=self.device).run()

    def ResonancePreparation(self):
        from module.resonance.preparation import ResonancePreparation
        ResonancePreparation(config=self.config, device=self.device).run()

    def ResonancePrison(self):
        from module.resonance.prison import ResonancePrison
        ResonancePrison(config=self.config, device=self.device).run()

    def ResonanceShop(self):
        from module.resonance.shop import ResonanceShop
        ResonanceShop(config=self.config, device=self.device).run()

    def ResonanceTrade(self):
        from module.resonance.caravan import ResonanceCaravan
        ResonanceCaravan(config=self.config, device=self.device).run()

    def ResonanceWinterTower(self):
        from module.resonance.winter_tower import ResonanceWinterTower
        ResonanceWinterTower(config=self.config, device=self.device).run()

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
