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


class IdleOptimization(a.GroupBase):
    CloseEmulatorWhenEmpty: bool = False


LITERAL_AogsEmulatorInfo_Emulator = t.Literal[
    'auto', 'NoxPlayer', 'NoxPlayer64', 'BlueStacks4', 'BlueStacks5', 'BlueStacks4HyperV', 'BlueStacks5HyperV',
    'LDPlayer3', 'LDPlayer4', 'LDPlayer9', 'LDPlayer14', 'MuMuPlayer', 'MuMuPlayerX', 'MuMuPlayer12', 'MEmuPlayer',
]


class AogsEmulatorInfo(a.EmulatorInfo):
    Emulator: LITERAL_AogsEmulatorInfo_Emulator = 'auto'


LITERAL_SchedulerU05_ServerUpdate = t.Literal['05:00']


class SchedulerU05(a.Scheduler):
    ServerUpdate: LITERAL_SchedulerU05_ServerUpdate = '05:00'


LITERAL_SchedulerU08_ServerUpdate = t.Literal['08:00']


class SchedulerU08(a.Scheduler):
    ServerUpdate: LITERAL_SchedulerU08_ServerUpdate = '08:00'


LITERAL_SchedulerU0518_ServerUpdate = t.Literal['05:00, 18:00']


class SchedulerU0518(a.Scheduler):
    ServerUpdate: LITERAL_SchedulerU0518_ServerUpdate = '05:00, 18:00'


LITERAL_SchedulerU23_ServerUpdate = t.Literal['23:00']


class SchedulerU23(a.Scheduler):
    ServerUpdate: LITERAL_SchedulerU23_ServerUpdate = '23:00'
