import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

LITERAL_TrickcalDoll_Race = t.Literal['dragon', 'elf', 'ghost', 'fairy', 'witch', 'elemental', 'mystic', 'beast']


class TrickcalDoll(a.GroupBase):
    Race: LITERAL_TrickcalDoll_Race = 'dragon'


class TrickcalEvent(a.GroupBase):
    SweepStamina: bool = True


LITERAL_TrickcalDungeon_Dungeon = t.Literal[
    'none', 'gold', 'bakery_macaron', 'bakery_cream', 'candy_red', 'candy_blue', 'candy_green', 'crayon',
]


class TrickcalDungeon(a.GroupBase):
    CloneFactory: bool = True
    CloneFactoryStage: int = 5
    Dungeon: LITERAL_TrickcalDungeon_Dungeon = 'gold'
    DungeonStage: int = 1


LITERAL_TrickcalClass_SaturdaySubject = t.Literal['green', 'blue', 'red']
LITERAL_TrickcalClass_SundaySubject = t.Literal['yellow', 'purple']


class TrickcalClass(a.GroupBase):
    SaturdaySubject: LITERAL_TrickcalClass_SaturdaySubject = 'green'
    SundaySubject: LITERAL_TrickcalClass_SundaySubject = 'yellow'
    GreenLesson: int = 0
    BlueLesson: int = 0
    RedLesson: int = 0
    YellowLesson: int = 0
    PurpleLesson: int = 0


LITERAL_TrickcalPvp_Opponent = t.Literal[1, 2, 3]


class TrickcalPvp(a.GroupBase):
    Opponent: LITERAL_TrickcalPvp_Opponent = 1
