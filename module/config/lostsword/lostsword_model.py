import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

class LostswordTreasure(a.GroupBase):
    Claim: bool = True
    Quick: bool = True


class LostswordSummon(a.GroupBase):
    Draw: bool = True


class LostswordShop(a.GroupBase):
    ExchangeEnable: bool = True
    ConsumableFilter: str = '稀有灵魂 > 女王宝石箱 > 时间卷轴 > 领主召唤券：巨石阵 > 褪色的宝石箱10个 > 黄金指南针：巨石阵 > 4种强化秘典宝箱 > 金币券 > 紫色门票 > 初级经验书'
    RaidFilter: str = '灿烂的除夕钟声 > 精灵王的信物10个 > 村庄建筑材料箱 > 词条转换券 > 梅林的特制药水 > 领主召唤券：巨石阵 > 精炼石'
    GuildFilter: str = '10个角色召唤券 > 10个宠物召唤券 > 单人突袭门票 > 灵魂 > 神秘石 > 技能页面10个'
    ArenaFilter: str = '竞技场补给箱 > 稀有灵魂 > 除夕之钟 > 词条转换券 > 稀有级礼物盒 > 技能页面10个'
    EventFilter: str = '!初级经验书10个 > 全部'


LITERAL_LostswordAvalon_City = t.Literal['埃塞尔城', '爱尔亚城', '埃尔达利亚城', '卡美洛城', '廷塔哲城', '默西亚城']


class LostswordAvalon(a.GroupBase):
    City: LITERAL_LostswordAvalon_City = '埃塞尔城'
    City2: LITERAL_LostswordAvalon_City = '爱尔亚城'


class LostswordBoss(a.GroupBase):
    Sweep: bool = True


class LostswordAffection(a.GroupBase):
    Name1: str = ''
    Name2: str = ''
    Name3: str = ''
    Name4: str = ''
    Name5: str = ''
    Name6: str = ''
    Name7: str = ''


class LostswordTask(a.GroupBase):
    Claim: bool = True
