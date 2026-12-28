import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

class HazeworldTask(a.GroupBase):
    ClaimDaily: bool = True
    ClaimWeekly: bool = True
    ClaimMonthly: bool = True


class HazeworldPass(a.GroupBase):
    ClaimTask: bool = True
    ClaimAll: bool = True


class HazeworldFriend(a.GroupBase):
    LikeAll: bool = True


class HazeworldMail(a.GroupBase):
    ClaimAll: bool = True


LITERAL_HazeworldRoom_Team1Task = t.Literal['None', 'Training', 'Defense', 'Attack', 'Firepower', 'Support']
LITERAL_HazeworldRoom_Team1Hours = t.Literal[4, 8, 12]


class HazeworldRoom(a.GroupBase):
    CollectAll: bool = True
    Expedition: bool = True
    Team1Task: LITERAL_HazeworldRoom_Team1Task = 'Training'
    Team1Hours: LITERAL_HazeworldRoom_Team1Hours = 4
    Team2Task: LITERAL_HazeworldRoom_Team1Task = 'None'
    Team2Hours: LITERAL_HazeworldRoom_Team1Hours = 4


class HazeworldExercise(a.GroupBase):
    ProxyBattle: bool = True


class HazeworldSupport(a.GroupBase):
    ClaimAll: bool = True


LITERAL_HazeworldArmor_NiaiCount = t.Literal[0, 1, 2, 3, 4, 5]
LITERAL_HazeworldArmor_NiaiDifficulty = t.Literal['Easy', 'Normal', 'Hard', 'Nightmare', 'Hell']


class HazeworldArmor(a.GroupBase):
    NiaiCount: LITERAL_HazeworldArmor_NiaiCount = 2
    NiaiDifficulty: LITERAL_HazeworldArmor_NiaiDifficulty = 'Hell'
    SobekCount: LITERAL_HazeworldArmor_NiaiCount = 3
    SobekDifficulty: LITERAL_HazeworldArmor_NiaiDifficulty = 'Hell'
    LeviathanCount: LITERAL_HazeworldArmor_NiaiCount = 0
    LeviathanDifficulty: LITERAL_HazeworldArmor_NiaiDifficulty = 'Hell'


LITERAL_HazeworldCore_Monday = t.Literal['None', 'Life', 'Attack', 'Armor', 'Critical', 'Burst']


class HazeworldCore(a.GroupBase):
    Monday: LITERAL_HazeworldCore_Monday = 'Life'
    Tuesday: LITERAL_HazeworldCore_Monday = 'Attack'
    Wednesday: LITERAL_HazeworldCore_Monday = 'Armor'
    Thursday: LITERAL_HazeworldCore_Monday = 'Critical'
    Friday: LITERAL_HazeworldCore_Monday = 'Burst'
    Saturday: LITERAL_HazeworldCore_Monday = 'None'
    Sunday: LITERAL_HazeworldCore_Monday = 'None'
    SweepCount: int = 0


class HazeworldSnowstorm(a.GroupBase):
    Difficulty: LITERAL_HazeworldArmor_NiaiDifficulty = 'Hell'
    SweepCount: int = 0


LITERAL_HazeworldShop_Filter = t.Literal['全部', '自定义', '不买']


class HazeworldShop(a.GroupBase):
    Filter: LITERAL_HazeworldShop_Filter = '自定义'
    Purchases: str = '残响 > 调度券 > 自选水晶 > 核心 > 绝密报告 > 能量合剂\n!盾币\n!精英演习券'


class HazeworldLogistics(a.GroupBase):
    Filter: LITERAL_HazeworldShop_Filter = '全部'
    Purchases: str = '# 全部模式：除了下面排除的，货架上有什么买什么\n!盾币'


class HazeworldHonor(a.GroupBase):
    Filter: LITERAL_HazeworldShop_Filter = '自定义'
    Purchases: str = '# 只买货架第一格，正常是定向调度券；名字对不上就不买\n定向调度券'
