import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

LITERAL_BrowndustManager_HuntFieldDifficulty = t.Literal['Normal', 'Hard', 'VeryHard']


class BrowndustManager(a.GroupBase):
    HuntFieldDifficulty: LITERAL_BrowndustManager_HuntFieldDifficulty = 'Normal'
    HuntField: int = 5
    HuntCoinDifficulty: LITERAL_BrowndustManager_HuntFieldDifficulty = 'Normal'
    HuntCoin: int = 5
    HuntSlimeDifficulty: LITERAL_BrowndustManager_HuntFieldDifficulty = 'VeryHard'
    HuntSlime: int = 5
    CaveDifficulty: LITERAL_BrowndustManager_HuntFieldDifficulty = 'Hard'
    CaveFire: int = 4
    CaveWater: int = 4
    CaveWind: int = 4
    CaveLight: int = 4
    CaveDark: int = 4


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
