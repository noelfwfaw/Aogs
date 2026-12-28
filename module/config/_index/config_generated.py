import typing as t

from alasio.config.base import AlasioConfigBase

from .mod_entry import MOD_ENTRY

if t.TYPE_CHECKING:
    from ..alas import alas_model as alas
    from ..starsavior import starsavior_model as starsavior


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
