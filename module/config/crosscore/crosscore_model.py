import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

LITERAL_CrosscoreEvent_Mode = t.Literal['普通模式', '困难模式', '挑战模式']
LITERAL_CrosscoreEvent_Stage = t.Literal['第1关', '第2关', '第3关', '第4关', '第5关', '第6关', '第7关', '第8关', '第9关', '第10关']


class CrosscoreEvent(a.GroupBase):
    Mode: LITERAL_CrosscoreEvent_Mode = '困难模式'
    Stage: LITERAL_CrosscoreEvent_Stage = '第3关'


LITERAL_CrosscoreExplore_Explore = t.Literal[
    '技能磨砺', '星币开采', '技术分析', '荒墟拾遗', '鼓舞嵌合', '光枢嵌合', '注刘嵌合', '链接嵌合', '体魄嵌合', '侵蚀嵌合', '迅刃嵌合', '矛盾嵌合', '自然跃升', '人造跃升',
    '生命跃升',
]


class CrosscoreExplore(a.GroupBase):
    Explore: LITERAL_CrosscoreExplore_Explore = '技能磨砺'


LITERAL_CrosscoreChip_Rarity = t.Literal['5星', '4星', '3星', '2星']


class CrosscoreChip(a.GroupBase):
    Rarity: LITERAL_CrosscoreChip_Rarity = '3星'


LITERAL_CrosscoreWeekly_Map = t.Literal['戈里刻虚影', '诺斯虚影', '尼克罗虚影']
LITERAL_CrosscoreWeekly_Stage = t.Literal['第1关', '第2关', '第3关', '第4关', '第5关', '第6关']


class CrosscoreWeekly(a.GroupBase):
    Map: LITERAL_CrosscoreWeekly_Map = '戈里刻虚影'
    Stage: LITERAL_CrosscoreWeekly_Stage = '第6关'
    IgnoreCap: bool = False


class CrosscoreBase(a.GroupBase):
    Team1Hours: float = 15.5
    Team2Hours: float = 8.5
    Exchange18Order: bool = False
