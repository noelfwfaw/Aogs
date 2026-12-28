import typing as t

from alasio.config.base import AlasioConfigBase

from .mod_entry import MOD_ENTRY

if t.TYPE_CHECKING:
    from ..alas import alas_model as alas
    from ..browndust import browndust_model as browndust
    from ..crosscore import crosscore_model as crosscore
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
