import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

class BrowndustSummon(a.GroupBase):
    Draw: bool = True


class BrowndustHunt(a.GroupBase):
    HuntField: int = 5
    HuntCoin: int = 5
    HuntSlime: int = 5
    CaveFire: int = 2
    CaveWater: int = 2
    CaveWind: int = 2
    CaveLight: int = 2
    CaveDark: int = 2


LITERAL_BrowndustEvent_BattleMode = t.Literal['Normal', 'Challenge', 'Both']
LITERAL_BrowndustEvent_BuyAmount = t.Literal['max', 'one']


class BrowndustEvent(a.GroupBase):
    BattleMode: LITERAL_BrowndustEvent_BattleMode = 'Normal'
    Times: e.Annotated[int, m.Meta(ge=1, le=5)] = 3
    ShopFilter: a.T_TUPLE_STR = (
        'GachaTicket', 'GoddessTear', 'EquipUR', 'EquipSR', 'EquipMaterial', 'AncientCrystal', 'Essence',
        'RefineCrystal', 'Star4',
    )
    BuyAmount: LITERAL_BrowndustEvent_BuyAmount = 'max'
