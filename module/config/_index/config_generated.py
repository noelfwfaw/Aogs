import typing as t

from alasio.config.base import AlasioConfigBase

from .mod_entry import MOD_ENTRY

if t.TYPE_CHECKING:
    from ..alas import alas_model as alas
    from ..browndust import browndust_model as browndust
    from ..crosscore import crosscore_model as crosscore
    from ..hazeworld import hazeworld_model as hazeworld
    from ..lostsword import lostsword_model as lostsword
    from ..starsavior import starsavior_model as starsavior
    from ..trickcal import trickcal_model as trickcal


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

class ConfigGenerated(AlasioConfigBase):
    """
    A generated config struct to fool IDE's type-predict and auto-complete
    """
    entry = MOD_ENTRY

    """
    ========== nav: alas ==========
    """
    # ----- Alas -----
    Game: "alas.Game"
    DropRecord: "alas.DropRecord"
    Coupon: "alas.Coupon"

    """
    ========== nav: promilia ==========
    """
    # ----- PromiliaActivity -----
    # Scheduler: "alas.SchedulerU05"

    """
    ========== nav: starsavior ==========
    """
    # ----- Starsavior2 -----
    Starsavior2: "starsavior.Starsavior2"

    """
    ========== nav: browndust ==========
    """
    # ----- BrowndustSummon -----
    # Scheduler: "alas.SchedulerU08"
    BrowndustSummon: "browndust.BrowndustSummon"

    # ----- BrowndustHunt -----
    # Scheduler: "alas.SchedulerU08"
    BrowndustHunt: "browndust.BrowndustHunt"

    # ----- BrowndustManager -----
    # Scheduler: "alas.SchedulerU08"

    # ----- BrowndustMail -----
    # Scheduler: "alas.SchedulerU08"

    # ----- BrowndustTask -----
    # Scheduler: "alas.SchedulerU08"

    # ----- BrowndustEvent -----
    # Scheduler: "alas.SchedulerU08"
    BrowndustEvent: "browndust.BrowndustEvent"

    # ----- BrowndustPass -----
    # Scheduler: "alas.SchedulerU08"

    # ----- BrowndustRedeem -----
    # Scheduler: "alas.SchedulerU08"

    """
    ========== nav: crosscore ==========
    """
    # ----- CrosscoreMain -----
    # Scheduler: "alas.SchedulerU05"

    # ----- CrosscoreRedeem -----
    # Scheduler: "alas.SchedulerU05"

    # ----- CrosscoreMail -----
    # Scheduler: "alas.SchedulerU05"

    # ----- CrosscoreTask -----
    # Scheduler: "alas.SchedulerU05"

    # ----- CrosscorePass -----
    # Scheduler: "alas.SchedulerU05"

    # ----- CrosscoreEvent -----
    # Scheduler: "alas.SchedulerU05"
    CrosscoreEvent: "crosscore.CrosscoreEvent"

    # ----- CrosscoreExplore -----
    # Scheduler: "alas.SchedulerU05"
    CrosscoreExplore: "crosscore.CrosscoreExplore"

    # ----- CrosscoreChip -----
    # Scheduler: "alas.SchedulerU05"
    CrosscoreChip: "crosscore.CrosscoreChip"

    # ----- CrosscoreExercise -----
    # Scheduler: "alas.SchedulerU05"

    # ----- CrosscoreWeekly -----
    # Scheduler: "alas.SchedulerU05"
    CrosscoreWeekly: "crosscore.CrosscoreWeekly"

    # ----- CrosscoreBase -----
    # Scheduler: "alas.SchedulerU05"
    CrosscoreBase: "crosscore.CrosscoreBase"

    """
    ========== nav: trickcal ==========
    """
    # ----- TrickcalLogin -----
    # Scheduler: "alas.SchedulerU05"

    # ----- TrickcalMail -----
    # Scheduler: "alas.SchedulerU0518"

    # ----- TrickcalFriend -----
    # Scheduler: "alas.SchedulerU0518"

    # ----- TrickcalOrder -----
    # Scheduler: "alas.SchedulerU0518"

    # ----- TrickcalDoll -----
    # Scheduler: "alas.SchedulerU05"
    TrickcalDoll: "trickcal.TrickcalDoll"

    # ----- TrickcalEvent -----
    # Scheduler: "alas.SchedulerU0518"
    TrickcalEvent: "trickcal.TrickcalEvent"

    # ----- TrickcalDungeon -----
    # Scheduler: "alas.SchedulerU0518"
    TrickcalDungeon: "trickcal.TrickcalDungeon"

    # ----- TrickcalClass -----
    # Scheduler: "alas.SchedulerU05"
    TrickcalClass: "trickcal.TrickcalClass"

    # ----- TrickcalPvp -----
    # Scheduler: "alas.SchedulerU05"
    TrickcalPvp: "trickcal.TrickcalPvp"

    # ----- TrickcalTask -----
    # Scheduler: "alas.SchedulerU0518"

    # ----- TrickcalShop -----
    # Scheduler: "alas.SchedulerU05"

    # ----- TrickcalNormalShop -----
    # Scheduler: "alas.SchedulerU05"

    # ----- TrickcalPass -----
    # Scheduler: "alas.SchedulerU0518"

    """
    ========== nav: hazeworld ==========
    """
    # ----- HazeworldMail -----
    # Scheduler: "alas.SchedulerU05"
    HazeworldMail: "hazeworld.HazeworldMail"

    # ----- HazeworldRoom -----
    # Scheduler: "alas.SchedulerU05"
    HazeworldRoom: "hazeworld.HazeworldRoom"

    # ----- HazeworldExercise -----
    # Scheduler: "alas.SchedulerU05"
    HazeworldExercise: "hazeworld.HazeworldExercise"

    # ----- HazeworldFriend -----
    # Scheduler: "alas.SchedulerU05"
    HazeworldFriend: "hazeworld.HazeworldFriend"

    # ----- HazeworldTask -----
    # Scheduler: "alas.SchedulerU05"
    HazeworldTask: "hazeworld.HazeworldTask"

    # ----- HazeworldPass -----
    # Scheduler: "alas.SchedulerU05"
    HazeworldPass: "hazeworld.HazeworldPass"

    # ----- HazeworldSupport -----
    # Scheduler: "alas.SchedulerU05"
    HazeworldSupport: "hazeworld.HazeworldSupport"

    # ----- HazeworldArmor -----
    # Scheduler: "alas.SchedulerU05"
    HazeworldArmor: "hazeworld.HazeworldArmor"

    # ----- HazeworldCore -----
    # Scheduler: "alas.SchedulerU05"
    HazeworldCore: "hazeworld.HazeworldCore"

    # ----- HazeworldSnowstorm -----
    # Scheduler: "alas.SchedulerU05"
    HazeworldSnowstorm: "hazeworld.HazeworldSnowstorm"

    # ----- HazeworldShop -----
    # Scheduler: "alas.SchedulerU05"
    HazeworldShop: "hazeworld.HazeworldShop"

    # ----- HazeworldLogistics -----
    # Scheduler: "alas.SchedulerU05"
    HazeworldLogistics: "hazeworld.HazeworldLogistics"

    # ----- HazeworldHonor -----
    # Scheduler: "alas.SchedulerU05"
    HazeworldHonor: "hazeworld.HazeworldHonor"

    """
    ========== nav: lostsword ==========
    """
    # ----- LostswordTreasure -----
    # Scheduler: "alas.SchedulerU23"
    LostswordTreasure: "lostsword.LostswordTreasure"

    # ----- LostswordSummon -----
    # Scheduler: "alas.SchedulerU23"
    LostswordSummon: "lostsword.LostswordSummon"

    # ----- LostswordShop -----
    # Scheduler: "alas.SchedulerU23"
    LostswordShop: "lostsword.LostswordShop"

    # ----- LostswordMail -----
    # Scheduler: "alas.SchedulerU23"

    # ----- LostswordGuild -----
    # Scheduler: "alas.SchedulerU23"

    # ----- LostswordFriend -----
    # Scheduler: "alas.SchedulerU23"

    # ----- LostswordAvalon -----
    # Scheduler: "alas.SchedulerU23"
    LostswordAvalon: "lostsword.LostswordAvalon"

    # ----- LostswordBoss -----
    # Scheduler: "alas.SchedulerU23"
    LostswordBoss: "lostsword.LostswordBoss"

    # ----- LostswordDungeon -----
    # Scheduler: "alas.SchedulerU23"

    # ----- LostswordCopy -----
    # Scheduler: "alas.SchedulerU23"

    # ----- LostswordEvent -----
    # Scheduler: "alas.SchedulerU23"

    # ----- LostswordStar -----
    # Scheduler: "alas.SchedulerU23"

    # ----- LostswordWorldBoss -----
    # Scheduler: "alas.SchedulerU23"

    # ----- LostswordArena -----
    # Scheduler: "alas.SchedulerU23"

    # ----- LostswordMaze -----
    # Scheduler: "alas.SchedulerU23"

    # ----- LostswordMain -----
    # Scheduler: "alas.SchedulerU23"

    # ----- LostswordRound -----
    # Scheduler: "alas.SchedulerU23"

    # ----- LostswordAffection -----
    # Scheduler: "alas.SchedulerU23"
    LostswordAffection: "lostsword.LostswordAffection"

    # ----- LostswordTask -----
    # Scheduler: "alas.SchedulerU23"
    LostswordTask: "lostsword.LostswordTask"

    # ----- LostswordRoulette -----
    # Scheduler: "alas.SchedulerU23"

    # ----- LostswordSlime -----
    # Scheduler: "alas.SchedulerU23"

    # ----- LostswordPass -----
    # Scheduler: "alas.SchedulerU23"

    # ----- LostswordRedeem -----
    # Scheduler: "alas.SchedulerU23"
