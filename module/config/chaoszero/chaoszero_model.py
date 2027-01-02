import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

class Storage(a.GroupBase):
    Storage: str = '{}'


LITERAL_ChaoszeroArk_PolicySide = t.Literal['auto', 'left', 'right']


class ChaoszeroArk(a.GroupBase):
    PolicyEnable: bool = True
    PolicyTimes: int = 0
    PolicySide: LITERAL_ChaoszeroArk_PolicySide = 'auto'
    CafeOrder: bool = True
    ShopPurchase: bool = True


LITERAL_ChaoszeroSimulation_TrainingTarget = t.Literal[
    '不刷', '單元幣', '戰鬥員升級材料', '夥伴升級材料', '戰鬥員升階材料—決鬥家', '戰鬥員升階材料—先鋒', '戰鬥員升階材料—遊俠', '戰鬥員升階材料—獵人', '戰鬥員升階材料—心靈術士',
    '戰鬥員升階材料—控制師', '夥伴升階材料—決鬥家', '夥伴升階材料—先鋒', '夥伴升階材料—遊俠', '夥伴升階材料—獵人', '夥伴升階材料—心靈術士', '夥伴升階材料—控制師', '潛力材料—熱情',
    '潛力材料—秩序', '潛力材料—本能', '潛力材料—虛無', '潛力材料—正義', '光輝與雪花', '進化與荊棘', '序曲與夢境', '夙願與君臨', '火焰與寶珠', '地位與事跡', '榮譽與權位', '循環與命運',
    '貪婪與執念', '跟聖甲蟲的約定', '屍體與工具',
]
LITERAL_ChaoszeroSimulation_TrainingDifficulty = t.Literal[0, 1, 2, 3, 4, 5, 6]
LITERAL_ChaoszeroSimulation_TrainingTimes = t.Literal[0, 1, 2, 3, 4, 5, 6, 8, 10]


class ChaoszeroSimulation(a.GroupBase):
    TrainingTarget: LITERAL_ChaoszeroSimulation_TrainingTarget = '單元幣'
    TrainingDifficulty: LITERAL_ChaoszeroSimulation_TrainingDifficulty = 6
    TrainingEfficiency: LITERAL_ChaoszeroSimulation_TrainingDifficulty = 6
    TrainingTimes: LITERAL_ChaoszeroSimulation_TrainingTimes = 0


LITERAL_ChaoszeroWeekly_Dungeon = t.Literal['嚎叫浪子', '面對的恐懼']
LITERAL_ChaoszeroWeekly_Difficulty = t.Literal[1, 2, 3, 4, 5, 6, 7, 8, 9, 10]


class ChaoszeroWeekly(a.GroupBase):
    Dungeon: LITERAL_ChaoszeroWeekly_Dungeon = '嚎叫浪子'
    Difficulty: LITERAL_ChaoszeroWeekly_Difficulty = 10


LITERAL_ChaoszeroRogue_RogueWorld = t.Literal['霧之城市', '雙星之影', '審判之沼', '藍壺', '降臨的混沌', '賽季卡厄思']
LITERAL_ChaoszeroRogue_RogueSeasonDifficulty = t.Literal[1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, '災害']
LITERAL_ChaoszeroRogue_RogueSeasonSavePt = t.Literal['關閉', '170pt', '160pt', '150pt', '140pt', '130pt', '120pt']
LITERAL_ChaoszeroRogue_RogueDreamMode = t.Literal['開啟', '關閉', '保持不變']
LITERAL_ChaoszeroRogue_RogueSaveKeep = t.Literal[0, 1, 2, 3]
LITERAL_ChaoszeroRogue_RogueMember = t.Literal[1, 2, 3]
LITERAL_ChaoszeroRogue_RogueCookingDish1 = t.Literal[
    '自動', '播種之籽沙拉', '清蒸百歲蘭', '播種之籽三明治', '不死鳥之卵歐姆蛋', '火蜥蜴布丁', '凱福克斯漢堡排', '火蜥蜴生肉', '杜拉漢角跳牆', '暗星式早午餐', '凱福克斯香辣熱炒',
    '暗星式烤飯糰', '酥炸深淵蟲', '阿比圖姆烤串', '侵略者能量棒', '甲蟲拌飯',
]
LITERAL_ChaoszeroRogue_RogueCookingDish2 = t.Literal[
    '自動', '無', '播種之籽沙拉', '清蒸百歲蘭', '播種之籽三明治', '不死鳥之卵歐姆蛋', '火蜥蜴布丁', '凱福克斯漢堡排', '火蜥蜴生肉', '杜拉漢角跳牆', '暗星式早午餐', '凱福克斯香辣熱炒',
    '暗星式烤飯糰', '酥炸深淵蟲', '阿比圖姆烤串', '侵略者能量棒', '甲蟲拌飯',
]
LITERAL_ChaoszeroRogue_RogueCookingPriority = t.Literal[
    '1 > 2 > 3', '1 > 3 > 2', '2 > 1 > 3', '2 > 3 > 1', '3 > 1 > 2', '3 > 2 > 1',
]
LITERAL_ChaoszeroRogue_RogueCookingSlot1 = t.Literal['兩者都要', '料理1', '料理2', '不要']
LITERAL_ChaoszeroRogue_RogueSeasonMemoryCard = t.Literal[
    '記憶：壓抑', '記憶：渴望', '記憶：王國', '記憶：金光', '記憶：怨懟', '記憶：女子', '記憶：貪婪', '記憶：萬花筒', '記憶：喪失',
]
LITERAL_ChaoszeroRogue_RogueRoute = t.Literal['均衡', '优先进攻', '优先事件']


class ChaoszeroRogue(a.GroupBase):
    RogueWorld: LITERAL_ChaoszeroRogue_RogueWorld = '霧之城市'
    RogueSeasonDifficulty: LITERAL_ChaoszeroRogue_RogueSeasonDifficulty = 9
    RogueSeasonSavePt: LITERAL_ChaoszeroRogue_RogueSeasonSavePt = '關閉'
    RogueDreamMode: LITERAL_ChaoszeroRogue_RogueDreamMode = '開啟'
    RogueDistortionAdapt: bool = True
    RogueSaveKeep: LITERAL_ChaoszeroRogue_RogueSaveKeep = 0
    RogueRuns: int = 1
    RogueLoop: bool = True
    RogueCure: bool = True
    RogueSlot1Member: str = ''
    RogueSlot2Member: str = ''
    RogueSlot3Member: str = ''
    RogueSparkFilter: str = ''
    RogueGodSparkFilter: str = ''
    RogueDelete: int = 3
    RogueDeleteFilter: str = ''
    RogueCopyCard: str = '劍之雨'
    RogueSparkCheckCard: str = ''
    RogueSparkCheck: bool = False
    RogueMeditate: bool = True
    RogueGodSparkFirst: bool = False
    RogueMember: LITERAL_ChaoszeroRogue_RogueMember = 1
    RogueCopyMember: LITERAL_ChaoszeroRogue_RogueSaveKeep = 0
    RogueRemoveMember: LITERAL_ChaoszeroRogue_RogueMember = 1
    RogueCookingDish1: LITERAL_ChaoszeroRogue_RogueCookingDish1 = '自動'
    RogueCookingDish2: LITERAL_ChaoszeroRogue_RogueCookingDish2 = '自動'
    RogueCookingPriority: LITERAL_ChaoszeroRogue_RogueCookingPriority = '1 > 2 > 3'
    RogueCookingSlot1: LITERAL_ChaoszeroRogue_RogueCookingSlot1 = '兩者都要'
    RogueCookingSlot2: LITERAL_ChaoszeroRogue_RogueCookingSlot1 = '兩者都要'
    RogueCookingSlot3: LITERAL_ChaoszeroRogue_RogueCookingSlot1 = '兩者都要'
    RogueWorkshopEnable: bool = True
    RogueWorkshopDispatch: bool = True
    RogueCookingAutoLearn: bool = True
    RogueSeasonMemoryCard: LITERAL_ChaoszeroRogue_RogueSeasonMemoryCard = '記憶：壓抑'
    RogueSeasonMemoryMember: LITERAL_ChaoszeroRogue_RogueMember = 1
    RogueSeasonMemoryFallbackMember: LITERAL_ChaoszeroRogue_RogueMember = 1
    RogueRoute: LITERAL_ChaoszeroRogue_RogueRoute = '均衡'
    RogueAvoidElite: bool = True
    RogueHerald: LITERAL_ChaoszeroRogue_RogueMember = 1
    RoguePick: LITERAL_ChaoszeroRogue_RogueMember = 1
    RogueEquipFilter: str = ''
    RogueFateMainFilter: str = '模仿 > 公轉 > 觀察 > 回想 > 靈感 > 虐待 > 友情 > 感應'
    RogueFateCoreFilter: str = '可能性 > 綻放 > 開朗 > 共情 > 擁有 > 嫉妒'
    RogueEventPick: bool = True
    RogueStopBeacon: int = 0
    RogueFateCapture: bool = False
    RogueEventCapture: bool = False
