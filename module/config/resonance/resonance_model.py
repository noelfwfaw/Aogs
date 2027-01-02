import typing as t

import alasio.config.alasio.group_export as a
import msgspec as m
import typing_extensions as e


# This file was auto-generated, do not modify it manually. To generate:
# ``` python -m module.config.gen ```

class ResonanceGoldGuard(a.GroupBase):
    Enable: bool = False
    MinGold: a.T_INT_GE0 = 10000000
    GuardAutoInvest: bool = True
    GuardPrisonRawDeposit: bool = True
    GuardBuyFishAtCape: bool = True
    GuardInvestIslandAtCape: bool = True
    GuardLocalShop: bool = True
    GuardShop: bool = True
    GuardExchange: bool = False
    GuardPrisonTransfer: bool = False
    GuardIslandGarbage: bool = False
    GuardPassengerReprint: bool = False


LITERAL_ResonanceMaterialPlanner_UseClarityItem = t.Literal['none', 'lollipop', 'lollipop_gum', 'all']


class ResonanceMaterialPlanner(a.GroupBase):
    Targets: str = ''
    UseClarityItem: LITERAL_ResonanceMaterialPlanner_UseClarityItem = 'none'


LITERAL_ResonanceOperations_SiegeRuns = t.Literal[0, 1, 2, 3]
LITERAL_ResonanceOperations_SiegeStage = t.Literal[
    'Order', 'Blade', 'Lantern', 'Material', 'Knight', 'Think', 'Report', 'Large', 'Total',
]
LITERAL_ResonanceOperations_SupplyStage = t.Literal[
    'Auto', 'Elegant', 'Standard', 'Salvation', 'Advanced', 'Chaos', 'Magic',
]


class ResonanceOperations(a.GroupBase):
    ArrestPrisoners: bool = False
    SiegeRuns: LITERAL_ResonanceOperations_SiegeRuns = 0
    SiegeStage: LITERAL_ResonanceOperations_SiegeStage = 'Order'
    SupplyRuns: LITERAL_ResonanceOperations_SiegeRuns = 0
    SupplyStage: LITERAL_ResonanceOperations_SupplyStage = 'Auto'
    WeeklyRuns: LITERAL_ResonanceOperations_SiegeRuns = 0
    UseClarityItem: LITERAL_ResonanceMaterialPlanner_UseClarityItem = 'none'


class ResonancePreparation(a.GroupBase):
    FightPurple: bool = True
    FightRainbow: bool = True
    FightWhite: bool = True
    FightRed: bool = True
    UseClarityItem: LITERAL_ResonanceMaterialPlanner_UseClarityItem = 'none'


LITERAL_ResonanceIsland_PromotionType = t.Literal['promotion', 'theme', 'celebrity', 'none']
LITERAL_ResonanceIsland_PromotionMethod = t.Literal['flyer', 'ad_ticket']
LITERAL_ResonanceIsland_VolleyballMatchesPerDay = t.Literal['auto', 1, 2, 3, 4, 5, 6, 7, 8]
LITERAL_ResonanceIsland_VolleyballBallsPerDay = t.Literal[1, 2, 3, 4, 5]


class ResonanceIsland(a.GroupBase):
    PromotionType: LITERAL_ResonanceIsland_PromotionType = 'promotion'
    PromotionMethod: LITERAL_ResonanceIsland_PromotionMethod = 'flyer'
    PlayVolleyball: bool = True
    VolleyballMatchesPerDay: LITERAL_ResonanceIsland_VolleyballMatchesPerDay = 'auto'
    BuyVolleyballBall: bool = False
    VolleyballBallsPerDay: LITERAL_ResonanceIsland_VolleyballBallsPerDay = 1
    CollectOwnGarbage: bool = True
    CollectIncome: bool = True
    FriendFight: bool = True
    FriendArrest: bool = False
    FriendClean: bool = True


LITERAL_ResonancePrison_LeaderRole = t.Literal['auto', 'foreman', 'quality', 'safety', 'hr', 'none']
LITERAL_ResonancePrison_BatchDuration = t.Literal['auto', 'short', 'medium', 'long']
LITERAL_ResonancePrison_RawDeposit = t.Literal['none', 'needed', 'max']
LITERAL_ResonancePrison_PrisonerFilter = t.Literal['none', 'blue']
LITERAL_ResonancePrison_TransportSell = t.Literal['none', 'cape', 'lanxin', 'auto']


class ResonancePrison(a.GroupBase):
    WeeklyOrder: bool = True
    DailyOrder: bool = True
    DeleteBadDailyOrder: bool = True
    OrderFilter: str = ''
    OrderOnlyProduction: bool = False
    Procure: bool = True
    TransferStorage: bool = True
    AutoStaff: bool = True
    RearrangeWorkshop: bool = True
    LeaderRole: LITERAL_ResonancePrison_LeaderRole = 'auto'
    BatchDuration: LITERAL_ResonancePrison_BatchDuration = 'auto'
    StartRaw: bool = True
    RawBackupStaff: bool = True
    RawDeposit: LITERAL_ResonancePrison_RawDeposit = 'none'
    TransportPrisoners: bool = True
    PrisonerFilter: LITERAL_ResonancePrison_PrisonerFilter = 'none'
    TransportSell: LITERAL_ResonancePrison_TransportSell = 'none'
    TransportOverflowSell: bool = False
    Admit: bool = False
    Graduate: bool = False


class ResonanceBookMaze(a.GroupBase):
    ArrestPrisoners: bool = False
    UseClarityItem: LITERAL_ResonanceMaterialPlanner_UseClarityItem = 'none'


LITERAL_ResonanceWinterTower_Difficulty = t.Literal['mengmei', 'mizui', 'emeng', 'chiyu']


class ResonanceWinterTower(a.GroupBase):
    Difficulty: LITERAL_ResonanceWinterTower_Difficulty = 'mengmei'
    UseClarityItem: LITERAL_ResonanceMaterialPlanner_UseClarityItem = 'none'
    DailyRuns: int = 1
    RestartNewRun: bool = False


LITERAL_ResonanceDeepDive_Depth = t.Literal['I', 'II', 'III', 'IV', 'V', 'VI', 'VII']
LITERAL_ResonanceDeepDive_Strategy = t.Literal['guard', 'revive', 'lunar', 'source']
LITERAL_ResonanceDeepDive_Formation = t.Literal[1, 2, 3, 4]


class ResonanceDeepDive(a.GroupBase):
    TargetPoints: int = 2400
    IgnorePoints: bool = False
    Depth: LITERAL_ResonanceDeepDive_Depth = 'I'
    Strategy: LITERAL_ResonanceDeepDive_Strategy = 'guard'
    Formation: LITERAL_ResonanceDeepDive_Formation = 1


LITERAL_ResonanceDispatch_Task1 = t.Literal['patrol', 'drill', 'collect', 'materialize', 'enhance']
LITERAL_ResonanceDispatch_Task2 = t.Literal['none', 'patrol', 'drill', 'collect', 'materialize', 'enhance']
LITERAL_ResonanceDispatch_Duration = t.Literal['4h', '8h', '12h', '20h']


class ResonanceDispatch(a.GroupBase):
    SmartBalance: bool = False
    Task1: LITERAL_ResonanceDispatch_Task1 = 'patrol'
    Task2: LITERAL_ResonanceDispatch_Task2 = 'drill'
    Duration: LITERAL_ResonanceDispatch_Duration = '12h'


class ResonanceShop(a.GroupBase):
    Include: str = ''
    Exclude: str = ''


class ResonanceExchange(a.GroupBase):
    Include: str = '进货采买书, 追加注资申请书'


class ResonanceLocalShop(a.GroupBase):
    Rescan: bool = False


LITERAL_ResonanceTrade_RouteMode = t.Literal['auto', 'smart_cycle', 'manual']
LITERAL_ResonanceTrade_ManualCityA = t.Literal[
    '修格里城', '澄明数据中心', '七号自由港', '曼德矿场', '阿妮塔发射中心', '云岫桥基地', '铁盟哨站', '阿妮塔战备工厂', '黑月游乐城', '淘金乐园', '阿妮塔能源研究所', '荒原站', '栖羽站',
    '岚心城', '远星大桥', '贡露城', '维蒂林场', '塔图站', '海角城', '汇流塔',
]
LITERAL_ResonanceTrade_SortBy = t.Literal['profit', 'profit_per_fatigue', 'general_profit_index']
LITERAL_ResonanceTrade_MarketFilter = t.Literal['all', 'normal', 'good', 'great']


class ResonanceTrade(a.GroupBase):
    Passenger: bool = False
    PassengerReprint: bool = True
    PassengerAllowEmpty: bool = True
    RouteMode: LITERAL_ResonanceTrade_RouteMode = 'auto'
    ManualCityA: LITERAL_ResonanceTrade_ManualCityA = '阿妮塔发射中心'
    ManualCityB: LITERAL_ResonanceTrade_ManualCityA = '阿妮塔战备工厂'
    SortBy: LITERAL_ResonanceTrade_SortBy = 'profit_per_fatigue'
    MarketFilter: LITERAL_ResonanceTrade_MarketFilter = 'all'
    MarketOverflowProtect: bool = True
    MarketWaitMinutes: int = 30
    RoundTrip: bool = False
    RestockBooks: int = 2
    RestockReserveBooks: int = 0
    BargainPercent: int = 20
    RaisePercent: int = 20
    ReturnBargain: bool = False
    AutoInvest: bool = False
    UseRamming: bool = False
    UseRestArea: bool = True
    UseSilverBranch: bool = False
    UseBento: bool = True
    UseFatigueItem: LITERAL_ResonanceMaterialPlanner_UseClarityItem = 'none'
    ExcludedCities: str = ''
    RefreshProfile: bool = False
    RecycleAtWilderness: bool = False
    InvestIslandAtCape: bool = False
    BuyFishAtCape: bool = False
    SellWarehouseCities: str = ''
