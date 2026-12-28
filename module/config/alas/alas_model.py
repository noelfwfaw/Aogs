import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

LITERAL_Game_PackageName = t.Literal[
    'auto', 'com.feimo.hazeworld.bilibili', 'com.wemadeconnect.aos.lostdgl', 'com.neowizgames.game.browndust2',
    'com.smilegate.chaoszero.stove.google', 'com.megagame.crosscore', 'com.studiobside.starMain',
    'com.bilibili.trickcalcn', 'com.hermes.goda.bilibili', 'com.manjuu.promilia.bilibili',
]
LITERAL_Game_ServerName = t.Literal['disabled']


class Game(a.GroupBase):
    PackageName: LITERAL_Game_PackageName = 'auto'
    ServerName: LITERAL_Game_ServerName = 'disabled'


class DropRecord(a.GroupBase):
    SaveFolder: str = './screenshots'


class Coupon(a.GroupBase):
    ClearRecord: bool = False


LITERAL_SchedulerU05_ServerUpdate = t.Literal['05:00']


class SchedulerU05(a.Scheduler):
    ServerUpdate: LITERAL_SchedulerU05_ServerUpdate = '05:00'
