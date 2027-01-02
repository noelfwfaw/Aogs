(() => {
  'use strict';

  const STATE_LABELS = {
    'zh-CN': {
      idle: '空闲',
      starting: '启动中',
      running: '运行中',
      disconnected: '已断开',
      error: '错误',
      'scheduler-stopping': '正在停止',
      'scheduler-waiting': '等待排期',
      killing: '强制停止中',
      'force-killing': '强制停止中',
      restarting: '重启中',
      updating: '更新中',
      resuming: '恢复中',
    },
    'en-US': {
      idle: 'Idle',
      starting: 'Starting',
      running: 'Running',
      disconnected: 'Disconnected',
      error: 'Error',
      'scheduler-stopping': 'Stopping',
      'scheduler-waiting': 'Waiting',
      killing: 'Stopping',
      'force-killing': 'Force stopping',
      restarting: 'Restarting',
      updating: 'Updating',
      resuming: 'Resuming',
    },
  };

  const TEXT = {
    'zh-CN': {
      run: '运行',
      runFull: '运行中',
      pending: '队列',
      pendingFull: '队列中',
      waiting: '等待',
      waitingFull: '等待中',
      all: '全部',
      more: '排期详情 ↗',
      viewAll: (n) => `查看全部排期 (${n}) ↗`,
      noTask: '暂无已排期任务',
      modalTitle: '任务排期详情',
      totalSuffix: (n) => `共 ${n} 项`,
      searchPlaceholder: '搜索任务或游戏…',
      secRun: '正在运行',
      secPending: '队列中 · 待执行',
      secWaiting: '等待中 · 已排期',
      immediate: '立即执行',
      today: '今日',
      tomorrow: '明日',
      emptyFilter: '没有匹配的任务',
      allGames: '全部游戏',
      close: '关闭',
      jumpHint: '点击跳转至任务设置',
      now: 'now',
      inMin: (m) => `${m}分钟后`,
      inHour: (h, m) => (m > 0 ? `${h}小时${m}分后` : `${h}小时后`),
      inDay: (d, h) => (h > 0 ? `${d}天${h}小时后` : `${d}天后`),
      modalTabSchedule: '任务排期',
      modalTabSerial: '串行队列',
      modalTabTools: '状态与工具',
      modalTabRemote: '远程操控',
      remoteHeaderLabel: '远程操控',
      remoteStateOffline: '未运行',
      remoteStateRunning: '已连接',
      remoteStateConnecting: '连接中…',
      remoteStateNoSsh: '未安装 SSH',
      remoteStartBtn: '启动远程连接',
      remoteStopBtn: '停止远程连接',
      remoteCopyUrlBtn: '复制地址',
      remoteOpenUrlBtn: '打开 ↗',
      remoteSaveBtn: '保存配置',
      remoteSaved: '远程操控配置已保存',
      remoteSavedRestart: '配置已保存，新密码需重启后端后生效',
      remoteLocalTarget: '本地转发目标',
      remoteEntryUrl: '公网访问地址',
      remoteConfigTitle: '远程连接配置（写入 deploy.yaml）',
      remoteEnableLabel: '启动 Aogs 时自动开启远程操控（EnableRemoteAccess）',
      remoteServerLabel: 'SSH 服务器地址（SSHServer）',
      remoteServerSelectEmpty: '请选择内置节点…',
      remoteServerCustom: '自定义节点 (host:port)',
      remoteServerPlaceholder: '例如 app.hk1.azurlane.cloud:10022',
      remoteUserLabel: 'SSH 用户名（SSHUser）',
      remoteUserPlaceholder: '留空自动生成 24 位随机 ID',
      remoteExeLabel: 'SSH 程序路径（SSHExecutable）',
      remoteExePlaceholder: '默认 ssh',
      remotePwdLabel: 'WebUI 访问密码（Backend.Password）',
      remotePwdPlaceholder: '至少 8 位，留空保持不变',
      remotePwdHint: '修改密码后需重启 Aogs 后端才会生效。',
      remotePwdOk: '强密码已生效',
      remotePwdMissing: '未设置密码',
      remotePwdWeak: '密码不足 8 位',
      remotePwdRestart: '已保存，待重启生效',
      remoteGuidePrefix: '配置教程：',
      remoteSslNotice: '当前已启用 HTTPS（SSL），请确认你的反向代理/隧道服务支持 HTTPS 转发。',
      remoteSshMissingTip: '未检测到 ssh 程序，请安装 OpenSSH 或填写 ssh.exe 完整路径。',
      remoteStartedMsg: '正在建立远程连接…',
      remoteStoppedMsg: '远程连接已停止',
      serialHaltedBanner: '串行队列已暂停 · 点击恢复',
      serialHaltedTitle: '串行调度已暂停',
      serialResumeBtn: '恢复调度',
      serialEnabled: '启用多实例串行调度',
      serialCloseOnManual: '手动停止运行中实例时',
      serialManualKeep: '保留模拟器（暂停调度）',
      serialManualClose: '关闭模拟器并让出名额',
      serialMaxEmulators: '最大并发模拟器数',
      serialMembers: '纳管范围（清空选择=不纳管任何实例）',
      serialScopeAll: '当前：管理全部实例',
      serialScopeNone: '当前：未选择任何实例（0 个纳管）',
      serialScopePartial: (n, total) => `当前：已纳管 ${n} / ${total} 个实例`,
      serialManageAllBtn: '管理全部',
      serialClearMembersBtn: '清空选择',
      serialSaveBtn: '保存设置',
      serialSaved: '串行队列配置已保存',
      serialHolders: '正在占用名额',
      serialWaiters: '正在排队等待',
      serialFailures: '已记录失败实例',
      serialClearFailBtn: '清除',
      serialNone: '暂无',
      serialHeaderIdle: '串行调度',
      serialHeaderHalted: '串行已暂停',
      serialStartSelected: '启动已纳管',
      serialStartAll: '全部启动',
      serialStopSelected: '停止已纳管',
      serialStopAll: '全部停止',
      serialBtnStart: '启动',
      serialBtnStop: '停止',
      serialMemberOn: '已加入',
      serialMemberOff: '未加入',
      serialColIndex: '#',
      serialColName: '实例',
      serialColMember: '串行纳管',
      serialColState: '状态',
      serialColTask: '当前任务',
      serialColAction: '操作',
      serialStateHolding: '占用名额',
      serialStateClosing: '正在关机',
      serialStateWaiting: '排队中',
      serialStateHaltedWaiting: '暂停等待',
      serialStateRunning: '运行中',
      serialStateFailed: '失败',
      serialStateError: '错误',
      serialStateIdle: '空闲',
      serialStartedMsg: (n) => `已启动 ${n} 个实例`,
      serialStoppedMsg: (n) => `已停止 ${n} 个实例`,
      serialNoInstances: '暂无实例配置',
      runGameBtn: (g) => `立即运行${g}`,
      runGameTriggered: (n, started) => (n > 0 ? `已将 ${n} 项已启用任务排入立即执行${started ? '并启动' : ''}` : '该游戏暂无已启用的任务'),
      runGameRunning: '正在触发…',
      loading: '加载中…',
      refreshBtn: '刷新',
      loadFailed: '读取失败：',
      saveFailed: '保存失败：',
      authExpired: '登录已过期，请重新登录',
      reloginBtn: '重新登录',
      toolsResonanceTitle: '雷索纳斯实时状态',
      toolsMarketTitle: '跑商行情',
      toolsProfitTitle: '近 30 天利润',
      toolsDispatchTitle: '派遣库存',
      toolsPlannerTitle: '材料规划进度',
      toolsWinterTitle: '冬之塔进度',
      toolsPrisonTitle: '整顿中心状态（订单与在产）',
      toolsPrisonShortTitle: '整顿中心状态',
      toolsRawBalanceTitle: '原料平衡检测',
      prisonWorkshops: '生产车间',
      prisonRawRooms: '原料车间',
      prisonWeeklyOrders: '周订单',
      prisonDailyOrders: '日订单',
      prisonColRoom: '车间',
      prisonColItem: '产物',
      prisonColQty: '数量',
      prisonColTier: '挡位',
      prisonColEta: '剩余时间',
      prisonColOrder: '订单',
      prisonColProgress: '进度',
      prisonColStock: '库存',
      prisonColStatus: '状态',
      balanceColItem: '原料',
      balanceColStock: '库存',
      balanceColSupply: '产出(/h)',
      balanceColDemand: '消耗(/h)',
      balanceColNet: '净额(/h)',
      balanceColStatus: '状态',
      balanceStatusMap: {
        Surplus: '盈余',
        Deficit: '短缺',
        Balanced: '平衡',
        Idle: '空闲',
        Unknown: '未知',
      },
      toolsNoData: '暂无记录',
      toolsRogueTitle: '卡厄思肉鸽事件选择器',
      toolsRogueDesc: '直接读取并原子保存到 config/rogue/rogue_event_picks.json。',
      toolsRogueOpen: '在当前窗口打开',
      toolsRogueClose: '收起选择器',
      toolsRoguePopout: '新标签打开 ↗',
      rogueSlotsTitle: '队伍角色选择（1~3 号位）',
      rogueSlotsHint: '选择上阵角色后，灵光形态、神闪顺位、删卡与复制配额全部统一在下方「目标卡组构筑器」里设置（唯一生效入口）。',
      rogueSlotLabel: (n) => `${n} 号位`,
      rogueUnselected: '未选择',
      rogueSaving: '保存中…',
      rogueSaved: '已保存到当前配置',
      rogueSparkFormAuto: '不指定（神闪页优先神闪 / 否则数值最大）',
      rogueSparkFormNeutral: '⑥ 中立闪（原卡 + 随机中立词条）',
      rogueSparkFormCustom: '自定义关键词',
      rogueGodSparkClear: '清空',
      rogueSparkCheckTitle: '一层筛查目标卡牌（最多 4 张）',
      rogueSparkCheckModeLabel: '一层放行条件',
      rogueSparkCheckModeAll: '全部达标',
      rogueSparkCheckModeAny: '任意一张达标（多复制推荐）',
      rogueDeckBuilderTitle: '目标卡组构筑器（唯一生效入口）',
      rogueDeckPtLabel: 'PT 预估',
      rogueDeckOverCap: '超上限',
      rogueDeckSyncCheck: '一键同步一层筛查',
      rogueDeckBreakdown: (pt) => `删卡 ${pt.remove_pt} · 复制 ${pt.copy_pt} · 神闪 ${pt.god_pt} · 共 ${pt.final_card_count} 张`,
      rogueDeckBadgeBasic: '基础',
      rogueDeckBadgeSpark: '灵光',
      rogueDeckBadgeUnique: '固有',
      rogueDeckBadgeDel: '删',
      rogueDeckBadgeCopy: '复',
      rogueDeckEmpty: '先在上方选择上阵角色，即可直接构筑目标卡组并实时预估 PT。',
      rogueDeckEffectOnlyGod: '+ 添加神闪效果（不分神明）',
      rogueDeckTabPrimary: '主刷',
      rogueDeckTabCopy: '复制',
      rogueDeckTeammateNote: '当前为队友位：可设灵光形态、神闪顺位与删牌；复制配额仅作用于复制位。',
      rogueDeckGodDefaultHint: '默认顺位：獲得AP1 > 此卡牌費用減少1 > 常態弱點攻擊 > 賦予目標脆弱 > 抽取1',
      rogueSparkCheckSlotLabel: (n) => `目标卡牌 ${n}`,
      rogueSparkCheckGodLabel: '未达到要的神闪时也重刷',
      rogueSparkCheckHelp: '可选择 1~4 张已指定灵光形态的队伍卡牌；全部留空时跳过检查。若所选卡牌在构筑器里配置了神闪效果，会出现第二项神闪需求选项。',
      rogueRawPreviewTitle: '查看当前生效的底层规则（只读）',
      rogueRawSparkLabel: '指定灵光形态（RogueSparkFilter）',
      rogueRawGodLabel: '指定神闪词条（RogueGodSparkFilter）',
      rogueRawDeleteLabel: '指定移除卡牌（RogueDeleteFilter）',
      rogueRawCopyLabel: '复制目标配额（RogueCopyCard）',
      rogueRawEmpty: '（空）',
      rogueRecorderTitle: '事件记录器（调试）',
      rogueRecorderHelp: (seen, total) => `仅记录已成功确认选择过的事件种类（不截图），重复遇到不会重复计数。当前已记录：${seen} / ${total}`,
      rogueRecorderRefresh: '刷新',
      rogueRecorderClear: '清空记录',
      rogueRecorderCleared: '已清空事件记录',
      rogueNavExpandAll: '展开全部',
      rogueNavCoreOnly: '仅看核心',
      rogueNavLabels: {
        'sec-start': '① 开局与局数',
        'sec-build': '② 卡组构筑',
        'sec-season': '③ 赛季玩法',
        'sec-inrun': '④ 路线装备',
        'sec-events': '⑤ 事件调试',
      },
      rogueSecHeaders: {
        'sec-start': { title: '① 开局、刷图与局数', sub: '目标世界、难度、梦境模式、留档与循环节奏' },
        'sec-build': { title: '② 目标卡组构筑与一层筛查', sub: '唯一生效的灵光 / 神闪 / 删卡 / 复制入口，及一层重刷条件' },
        'sec-season': { title: '③ 赛季玩法（料理与刻印记忆）', sub: '默认折叠：仅在赛季卡厄思需要调整时展开' },
        'sec-inrun': { title: '④ 局内路线、装备与命运', sub: '默认折叠：路线偏好、装备优先级与命运顺位' },
        'sec-events': { title: '⑤ 事件规则与调试工具', sub: '默认折叠：事件选择器、事件记录器与调试截图' },
      },
      rogueSubSlotsPrio: '顺位与高级微调',
      rogueSubCooking: '赛季料理（播种进化）',
      rogueSubMemory: '第二层刻印记忆卡牌',
      rogueSubRoute: '路线与默认选卡',
      rogueSubEquip: '装备优先级',
      rogueSubFate: '命运优先级',
      rogueSubDebug: '短测与调试截图',
      dispatchLabels: { drill: '战斗演习', enhance: '强化材料', collect: '思维搜集', materialize: '思维具现' },
      toolsCliTitle: '独立工具（手动按需启动）',
      toolsCliDesc: '独立工具不进自动排期，使用当前实例配置直接启动 / 停止；也可复制下方命令在终端运行：',
      toolsStandaloneBadge: '独立工具',
      toolsStartBtn: '启动',
      toolsStopBtn: '停止',
      toolsViewLogBtn: '查看日志',
      toolsSettingsBtn: '前往设置',
      toolsRunningPill: '运行中',
      toolsIdlePill: '未运行',
      toolsSchedulerBusy: '主调度运行中，请先停止调度',
      toolsStarting: '正在启动…',
      toolsStopping: '正在停止…',
      toolsStartedMsg: (name) => `已启动 ${name}`,
      toolsStoppedMsg: (name) => `已停止 ${name}`,
      toolsCopyBtn: '复制命令',
      toolsCopied: '已复制',
      toolsGoPageBtn: '前往页面',
      crosscoreStoryDesc: '在当前画面循环检测并点击「跳过」与「确认」，手动推图时按需启停。',
      crosscoreNavLabel: '交错跳过剧情',
      crosscoreNavPill: '工具',
      tradeMarketCardTitle: '实时行情状态',
      tradeMarketCheckBtn: '立即检测行情',
      tradeMarketChecking: '检测中…',
      tradeMarketCheckOk: '行情已更新',
      tradeMarketEmpty: '暂无行情检测记录，可点击右上角「立即检测行情」获取。',
      tradeProfitCardTitle: '跑商与客运收益记录（近30天·按05:00日结）',
      tradeDailySummaryTitle: '近30天每日利润与涨跌',
      tradeTodayDetailsTitle: '今日交易明细',
      tradeColDate: '日期',
      tradeColCount: '笔数',
      tradeColTotal: '当日利润',
      tradeColCaravan: '跑商',
      tradeColPassenger: '客运',
      tradeColPrison: '监狱',
      tradeColRestock: '进货书',
      tradeColDelta: '较前日',
      tradeColTime: '时间',
      tradeColKind: '类型',
      tradeColRoute: '路线/订单',
      tradeColProfit: '利润',
      tradeKindCaravan: '跑商',
      tradeKindPassenger: '客运',
      tradeKindPrison: '监狱',
      prisonTodayProfit: (v) => `今日整顿中心收益：${v >= 0 ? '+' : ''}${Number(v).toLocaleString()}`,
      prisonUnacceptedWeekly: (n) => `未接周订单候选（${n}）`,
      balanceHelp: '单位：个/小时；基于上次识别的库存、产线速率与车间需求估算，可能存在延迟。',
      balanceColStockTime: '库存更新时间',
      balanceColLineTime: '产线更新时间',
      plannerProgressTitle: '材料规划进度',
      plannerCatalogTitle: '材料名对照表（26 种）',
      plannerCatalogHelp: '在上方目标框中按每行「名称=数量」填写，支持英文键名、简体、繁体、英文或日文名。',
      plannerRecheckBtn: '重新检查库存',
      plannerRechecking: '正在排队…',
      plannerRecheckQueued: '已排队重新检查库存，下次运行材料规划时生效。',
      plannerEmpty: '尚未配置材料目标，或暂无进度记录。',
      plannerInvalidLine: (ln) => `目标配置第 ${ln} 行格式无效`,
      plannerColStage: '关卡',
      plannerColMaterial: '材料',
      plannerColOwned: '已有',
      plannerColTarget: '目标',
      plannerColStatus: '状态',
      plannerColKey: '键名',
      plannerStatusMap: {
        Pending: '待处理',
        Queued: '等待前项达标',
        Complete: '已达标',
        Scanning: '读取库存中',
        Fighting: '尝试刷取',
        NoAttempts: '今日奖励次数已用完',
        NoClarity: '澄明度不足，等候次日日切',
        Unavailable: '关卡未开放',
        Interrupted: '本次中断，等候次日日切',
        Verify: '已完成一场，次日核对库存',
        Defeat: '作战失败，等候次日日切',
      },
      plannerStageMap: {
        Order: '特殊订单',
        Blade: '利刃行动',
        Lantern: '挑灯看剑',
        Material: '武器材质分析',
        Knight: '骑士小说',
        Think: '我思我在',
        Report: '所知所闻',
        Large: '“大的！”',
        Total: '总体围剿',
      },
      dispatchStockTitle: '派遣材料库存',
      dispatchUncertainHint: '库存可能已过期或待重新核对（非今日 05:00 后数据）',
      winterTowerTitle: '冬之塔进度',
      zoomTitle: '界面缩放',
      zoomTooltip: '界面缩放（点击调整）',
      zoomResetBtn: '重置',
      zoomOutLabel: '缩小',
      zoomInLabel: '放大',
      zoomHintNative: '支持 Ctrl + 滚轮 / Ctrl + + - 0',
      zoomHintEmbeddedCss: '支持 Ctrl + 滚轮',
      zoomHintBrowser: '点击加减或预设调整',
    },
    'en-US': {
      run: 'Run',
      runFull: 'Running',
      pending: 'Due',
      pendingFull: 'Queued',
      waiting: 'Wait',
      waitingFull: 'Scheduled',
      all: 'All',
      more: 'Schedule ↗',
      viewAll: (n) => `View all (${n}) ↗`,
      noTask: 'No scheduled tasks',
      modalTitle: 'Task Schedule',
      totalSuffix: (n) => `${n} total`,
      searchPlaceholder: 'Search task or game…',
      secRun: 'Running Now',
      secPending: 'Queued · Due',
      secWaiting: 'Scheduled · Later',
      immediate: 'Due now',
      today: 'Today',
      tomorrow: 'Tomorrow',
      emptyFilter: 'No matching tasks',
      allGames: 'All games',
      close: 'Close',
      jumpHint: 'Click to open task settings',
      now: 'now',
      inMin: (m) => `in ${m}m`,
      inHour: (h, m) => (m > 0 ? `in ${h}h ${m}m` : `in ${h}h`),
      inDay: (d, h) => (h > 0 ? `in ${d}d ${h}h` : `in ${d}d`),
      modalTabSchedule: 'Schedule',
      modalTabSerial: 'Serial Queue',
      modalTabTools: 'Status & Tools',
      modalTabRemote: 'Remote Control',
      remoteHeaderLabel: 'Remote',
      remoteStateOffline: 'Offline',
      remoteStateRunning: 'Connected',
      remoteStateConnecting: 'Connecting…',
      remoteStateNoSsh: 'SSH Missing',
      remoteStartBtn: 'Start Tunnel',
      remoteStopBtn: 'Stop Tunnel',
      remoteCopyUrlBtn: 'Copy URL',
      remoteOpenUrlBtn: 'Open ↗',
      remoteSaveBtn: 'Save Config',
      remoteSaved: 'Remote access config saved',
      remoteSavedRestart: 'Saved; restart backend for new password to take effect',
      remoteLocalTarget: 'Local target',
      remoteEntryUrl: 'Public entry URL',
      remoteConfigTitle: 'Remote Access Settings (deploy.yaml)',
      remoteEnableLabel: 'Auto-start remote access with Aogs (EnableRemoteAccess)',
      remoteServerLabel: 'SSH Server (SSHServer)',
      remoteServerSelectEmpty: 'Select a preset node…',
      remoteServerCustom: 'Custom server (host:port)',
      remoteServerPlaceholder: 'e.g. app.hk1.azurlane.cloud:10022',
      remoteUserLabel: 'SSH Username (SSHUser)',
      remoteUserPlaceholder: 'Leave empty to auto-generate 24-char ID',
      remoteExeLabel: 'SSH Executable (SSHExecutable)',
      remoteExePlaceholder: 'Default: ssh',
      remotePwdLabel: 'WebUI Password (Backend.Password)',
      remotePwdPlaceholder: 'Min 8 chars, leave empty to keep',
      remotePwdHint: 'Restart the Aogs backend after changing the password.',
      remotePwdOk: 'Strong password active',
      remotePwdMissing: 'Password not set',
      remotePwdWeak: 'Password < 8 chars',
      remotePwdRestart: 'Saved, restart required',
      remoteGuidePrefix: 'Setup guide: ',
      remoteSslNotice: 'HTTPS (SSL) is enabled; ensure your tunnel server supports HTTPS forwarding.',
      remoteSshMissingTip: 'ssh executable not found. Install OpenSSH or set the full path to ssh.exe.',
      remoteStartedMsg: 'Connecting SSH tunnel…',
      remoteStoppedMsg: 'Remote tunnel stopped',
      serialHaltedBanner: 'Serial queue halted · Click to resume',
      serialHaltedTitle: 'Serial queue is halted',
      serialResumeBtn: 'Resume Queue',
      serialEnabled: 'Enable multi-instance serial queue',
      serialCloseOnManual: 'When manually stopping a running instance',
      serialManualKeep: 'Keep emulator (halt queue)',
      serialManualClose: 'Close emulator & release slot',
      serialMaxEmulators: 'Max concurrent emulators',
      serialMembers: 'Managed scope (empty = none)',
      serialScopeAll: 'Scope: Managing all instances',
      serialScopeNone: 'Scope: No instances selected (0 managed)',
      serialScopePartial: (n, total) => `Scope: ${n} / ${total} managed`,
      serialManageAllBtn: 'Manage All',
      serialClearMembersBtn: 'Clear Selection',
      serialSaveBtn: 'Save Settings',
      serialSaved: 'Serial queue settings saved',
      serialHolders: 'Active holders',
      serialWaiters: 'Waiting instances',
      serialFailures: 'Recorded failures',
      serialClearFailBtn: 'Clear',
      serialNone: 'None',
      serialHeaderIdle: 'Serial Queue',
      serialHeaderHalted: 'Serial Halted',
      serialStartSelected: 'Start Managed',
      serialStartAll: 'Start All',
      serialStopSelected: 'Stop Managed',
      serialStopAll: 'Stop All',
      serialBtnStart: 'Start',
      serialBtnStop: 'Stop',
      serialMemberOn: 'Managed',
      serialMemberOff: 'Off',
      serialColIndex: '#',
      serialColName: 'Instance',
      serialColMember: 'Serial',
      serialColState: 'State',
      serialColTask: 'Task',
      serialColAction: 'Actions',
      serialStateHolding: 'Holding',
      serialStateClosing: 'Closing',
      serialStateWaiting: 'Waiting',
      serialStateHaltedWaiting: 'Halted',
      serialStateRunning: 'Running',
      serialStateFailed: 'Failed',
      serialStateError: 'Error',
      serialStateIdle: 'Idle',
      serialStartedMsg: (n) => `Started ${n} instance(s)`,
      serialStoppedMsg: (n) => `Stopped ${n} instance(s)`,
      serialNoInstances: 'No instances found',
      runGameBtn: (g) => `Run ${g} now`,
      runGameTriggered: (n, started) => (n > 0 ? `Queued ${n} enabled task(s)${started ? ' and started worker' : ''}` : 'No enabled tasks for this game'),
      runGameRunning: 'Triggering…',
      loading: 'Loading…',
      refreshBtn: 'Refresh',
      loadFailed: 'Load failed: ',
      saveFailed: 'Save failed: ',
      authExpired: 'Session expired, please log in again',
      reloginBtn: 'Log in',
      toolsResonanceTitle: 'Resonance Live Status',
      toolsMarketTitle: 'Trade Market',
      toolsProfitTitle: '30-Day Profit',
      toolsDispatchTitle: 'Dispatch Stock',
      toolsPlannerTitle: 'Material Planner',
      toolsWinterTitle: 'Winter Tower',
      toolsPrisonTitle: 'Reforming Center Status (Orders & Production)',
      toolsPrisonShortTitle: 'Reforming Center',
      toolsRawBalanceTitle: 'Raw Material Balance',
      prisonWorkshops: 'Workshops',
      prisonRawRooms: 'Raw Workshops',
      prisonWeeklyOrders: 'Weekly Orders',
      prisonDailyOrders: 'Daily Orders',
      prisonColRoom: 'Room',
      prisonColItem: 'Item',
      prisonColQty: 'Qty',
      prisonColTier: 'Tier',
      prisonColEta: 'ETA',
      prisonColOrder: 'Order',
      prisonColProgress: 'Progress',
      prisonColStock: 'Stock',
      prisonColStatus: 'Status',
      balanceColItem: 'Raw',
      balanceColStock: 'Stock',
      balanceColSupply: 'Output(/h)',
      balanceColDemand: 'Demand(/h)',
      balanceColNet: 'Net(/h)',
      balanceColStatus: 'Status',
      balanceStatusMap: {
        Surplus: 'Surplus',
        Deficit: 'Deficit',
        Balanced: 'Balanced',
        Idle: 'Idle',
        Unknown: 'Unknown',
      },
      toolsNoData: 'No data yet',
      toolsRogueTitle: 'Chaos Zero Rogue Event Selector',
      toolsRogueDesc: 'Reads and atomically saves directly to config/rogue/rogue_event_picks.json.',
      toolsRogueOpen: 'Open in Panel',
      toolsRogueClose: 'Hide Selector',
      toolsRoguePopout: 'Open in New Tab ↗',
      rogueSlotsTitle: 'Party Characters (Slots 1–3)',
      rogueSlotsHint: 'Select party characters here; spark forms, god sparks, deletes and copy quotas are all edited exclusively in the Deck Builder below.',
      rogueSlotLabel: (n) => `Slot ${n}`,
      rogueUnselected: 'Not selected',
      rogueSaving: 'Saving…',
      rogueSaved: 'Saved to profile',
      rogueSparkFormAuto: 'Auto (prefer god spark, else highest value)',
      rogueSparkFormNeutral: '⑥ Neutral spark (base card + random affix)',
      rogueSparkFormCustom: 'Custom keywords',
      rogueGodSparkClear: 'Clear',
      rogueSparkCheckTitle: 'Floor-1 check target cards (up to 4)',
      rogueSparkCheckModeLabel: 'Floor-1 pass rule',
      rogueSparkCheckModeAll: 'All targets met',
      rogueSparkCheckModeAny: 'Any target met (multi-copy)',
      rogueDeckBuilderTitle: 'Target Deck Builder (Single Source)',
      rogueDeckPtLabel: 'Est. PT',
      rogueDeckOverCap: 'Over cap',
      rogueDeckSyncCheck: 'Sync Floor-1 Check',
      rogueDeckBreakdown: (pt) => `Del ${pt.remove_pt} · Copy ${pt.copy_pt} · God ${pt.god_pt} · ${pt.final_card_count} cards`,
      rogueDeckBadgeBasic: 'Basic',
      rogueDeckBadgeSpark: 'Spark',
      rogueDeckBadgeUnique: 'Unique',
      rogueDeckBadgeDel: 'DEL',
      rogueDeckBadgeCopy: 'CPY',
      rogueDeckEmpty: 'Select party characters above to build your target deck and preview PT.',
      rogueDeckEffectOnlyGod: '+ Add god spark effect (any deity)',
      rogueDeckTabPrimary: 'Main',
      rogueDeckTabCopy: 'Copy',
      rogueDeckTeammateNote: 'Teammate slot: configure spark forms, god sparks and deletes here; copy quotas apply only to the copy slot.',
      rogueDeckGodDefaultHint: 'Default order: 獲得AP1 > 此卡牌費用減少1 > 常態弱點攻擊 > 賦予目標脆弱 > 抽取1',
      rogueSparkCheckSlotLabel: (n) => `Target card ${n}`,
      rogueSparkCheckGodLabel: 'Also retry if preferred god spark is missing',
      rogueSparkCheckHelp: 'Select 1–4 party cards with a specified flash form; leave all blank to skip. The god-spark requirement appears for cards with god sparks configured in the Deck Builder.',
      rogueRawPreviewTitle: 'View synced underlying rules (read-only)',
      rogueRawSparkLabel: 'Spark filter (RogueSparkFilter)',
      rogueRawGodLabel: 'God spark filter (RogueGodSparkFilter)',
      rogueRawDeleteLabel: 'Delete filter (RogueDeleteFilter)',
      rogueRawCopyLabel: 'Copy quota (RogueCopyCard)',
      rogueRawEmpty: '(empty)',
      rogueRecorderTitle: 'Event Recorder (Debug)',
      rogueRecorderHelp: (seen, total) => `Records unique event types confirmed without screenshots. Repeated encounters do not increment the count. Recorded: ${seen} / ${total}`,
      rogueRecorderRefresh: 'Refresh',
      rogueRecorderClear: 'Clear',
      rogueRecorderCleared: 'Event records cleared',
      rogueNavExpandAll: 'Expand all',
      rogueNavCoreOnly: 'Core only',
      rogueNavLabels: {
        'sec-start': '1. Start',
        'sec-build': '2. Deck',
        'sec-season': '3. Season',
        'sec-inrun': '4. In-Run',
        'sec-events': '5. Events',
      },
      rogueSecHeaders: {
        'sec-start': { title: '1. Start, Difficulty & Schedule', sub: 'World, tier, Dream mode, keep slot and batch rhythm' },
        'sec-build': { title: '2. Deck Builder & Floor-1 Check', sub: 'Single source of truth for sparks, god sparks, deletes and copies' },
        'sec-season': { title: '3. Season Mechanics (Cooking & Memory)', sub: 'Collapsed by default: Season Chaos dishes and Floor-2 memory cards' },
        'sec-inrun': { title: '4. In-Run Route, Equipment & Fates', sub: 'Collapsed by default: routing, gear priority and fate order' },
        'sec-events': { title: '5. Events & Debug Tools', sub: 'Collapsed by default: event selector, recorder and debug screenshots' },
      },
      rogueSubSlotsPrio: 'Priority slots & fine-tuning',
      rogueSubCooking: 'Season Cooking (Sowing Evolution)',
      rogueSubMemory: 'Floor-2 Engraved Memory Card',
      rogueSubRoute: 'Routing & default picks',
      rogueSubEquip: 'Equipment priority',
      rogueSubFate: 'Fate priority',
      rogueSubDebug: 'Short test & debug captures',
      dispatchLabels: { drill: 'Drill', enhance: 'Enhance', collect: 'Collect', materialize: 'Materialize' },
      toolsCliTitle: 'Standalone Tools (On Demand)',
      toolsCliDesc: 'Excluded from auto-scheduling. Start or stop directly using the current instance config, or copy the CLI command:',
      toolsStandaloneBadge: 'Standalone',
      toolsStartBtn: 'Start',
      toolsStopBtn: 'Stop',
      toolsViewLogBtn: 'View Logs',
      toolsSettingsBtn: 'Settings',
      toolsRunningPill: 'Running',
      toolsIdlePill: 'Idle',
      toolsSchedulerBusy: 'Scheduler active — stop it first',
      toolsStarting: 'Starting…',
      toolsStopping: 'Stopping…',
      toolsStartedMsg: (name) => `Started ${name}`,
      toolsStoppedMsg: (name) => `Stopped ${name}`,
      toolsCopyBtn: 'Copy',
      toolsCopied: 'Copied',
      toolsGoPageBtn: 'Open Page',
      crosscoreStoryDesc: 'Watch the current screen and click Skip / Confirm automatically on demand.',
      crosscoreNavLabel: 'Cross Core: Skip Story',
      crosscoreNavPill: 'Tool',
      tradeMarketCardTitle: 'Live Market Status',
      tradeMarketCheckBtn: 'Check Market Now',
      tradeMarketChecking: 'Checking…',
      tradeMarketCheckOk: 'Market updated',
      tradeMarketEmpty: 'No market check yet. Click "Check Market Now" to fetch live prices.',
      tradeProfitCardTitle: 'Trade & Passenger Profit Ledger (30d · 05:00 reset)',
      tradeDailySummaryTitle: '30-Day Daily Profit & Trend',
      tradeTodayDetailsTitle: "Today's Trades",
      tradeColDate: 'Date',
      tradeColCount: 'Trades',
      tradeColTotal: 'Daily Total',
      tradeColCaravan: 'Trade',
      tradeColPassenger: 'Passenger',
      tradeColPrison: 'Prison',
      tradeColRestock: 'Books',
      tradeColDelta: 'vs Prev',
      tradeColTime: 'Time',
      tradeColKind: 'Type',
      tradeColRoute: 'Route / Order',
      tradeColProfit: 'Profit',
      tradeKindCaravan: 'Trade',
      tradeKindPassenger: 'Passenger',
      tradeKindPrison: 'Prison',
      prisonTodayProfit: (v) => `Today's Reforming Center Profit: ${v >= 0 ? '+' : ''}${Number(v).toLocaleString()}`,
      prisonUnacceptedWeekly: (n) => `Unaccepted Weekly Candidates (${n})`,
      balanceHelp: 'Unit: items/hour. Estimated from last recognized stock, line rates, and workshop demand.',
      balanceColStockTime: 'Stock Updated',
      balanceColLineTime: 'Line Updated',
      plannerProgressTitle: 'Material Planner Progress',
      plannerCatalogTitle: 'Supported Materials Reference (26)',
      plannerCatalogHelp: 'Enter one "name=target" per line above. Accepts key, zh-CN, zh-TW, en-US, or ja-JP names.',
      plannerRecheckBtn: 'Recheck Inventory',
      plannerRechecking: 'Queueing…',
      plannerRecheckQueued: 'Inventory recheck queued for the next planner run.',
      plannerEmpty: 'No material targets configured or no progress recorded yet.',
      plannerInvalidLine: (ln) => `Invalid target format on line ${ln}`,
      plannerColStage: 'Stage',
      plannerColMaterial: 'Material',
      plannerColOwned: 'Owned',
      plannerColTarget: 'Target',
      plannerColStatus: 'Status',
      plannerColKey: 'Key',
      plannerStatusMap: {
        Pending: 'Pending',
        Queued: 'Waiting for earlier targets',
        Complete: 'Complete',
        Scanning: 'Reading stock',
        Fighting: 'Attempting stage',
        NoAttempts: 'Daily reward attempts exhausted',
        NoClarity: 'Insufficient clarity. Waiting for reset.',
        Unavailable: 'Stage unavailable',
        Interrupted: 'Interrupted. Waiting for reset.',
        Verify: 'One battle cleared. Stock check after reset.',
        Defeat: 'Battle lost. Waiting for reset.',
      },
      plannerStageMap: {
        Order: 'Special Order',
        Blade: 'Blade Operation',
        Lantern: 'Lantern and Sword',
        Material: 'Weapon Material Analysis',
        Knight: "Knight's Tale",
        Think: 'I Think, I Am',
        Report: 'What We Know',
        Large: 'The Big One!',
        Total: 'Total Siege',
      },
      dispatchStockTitle: 'Dispatch Material Stock',
      dispatchUncertainHint: 'Stock may be stale or uncertain (not updated since today 05:00)',
      winterTowerTitle: 'Winter Tower Progress',
      zoomTitle: 'UI Zoom',
      zoomTooltip: 'UI Zoom (click to adjust)',
      zoomResetBtn: 'Reset',
      zoomOutLabel: 'Zoom out',
      zoomInLabel: 'Zoom in',
      zoomHintNative: 'Supports Ctrl + Wheel / Ctrl + + - 0',
      zoomHintEmbeddedCss: 'Supports Ctrl + Wheel',
      zoomHintBrowser: 'Use +/- or presets to adjust',
    },
  };

  let activeConfig = '';
  let latestData = null;
  let latestDataAt = 0;
  let latestSig = '';
  let inFlight = false;
  let queueInFlightCfg = '';
  let queueReqSeq = 0;
  let lastFetchAt = 0;
  let modalOpen = false;
  let modalBackdrop = null;
  let activeTab = 'all';
  let activeGame = 'all';
  let searchQuery = '';
  let activeModalTab = 'schedule';
  let runGameStatus = '';
  let runGamePending = false;
  let rogueIframeOpen = false;
  let rogueStateData = null;
  let rogueStateLoading = false;
  let rogueStateBusy = false;
  let rogueStateError = '';
  let rogueStateNotice = '';
  let rogueStateInFlightCfg = '';
  let rogueReqSeq = 0;
  let rogueOpenWorlds = new Set();
  let rogueRawPreviewOpen = false;
  let rogueDeckActiveSlot = 0;
  let rogueOpenSections = new Set(['sec-start', 'sec-build']);
  let rogueSyncWatchTimer = null;
  let prisonStatusOpen = false;
  let prisonCandidatesOpen = false;
  let rawBalanceOpen = false;
  let plannerProgressOpen = true;
  let plannerCatalogOpen = false;
  let plannerRecheckBusy = false;
  let plannerRecheckMsg = '';
  let plannerRecheckError = '';
  let dispatchStockOpen = true;
  let winterTowerOpen = true;
  let marketCheckBusy = false;
  let marketCheckMsg = '';
  let marketCheckError = '';
  let tradeDailyOpen = true;
  let tradeTodayOpen = false;
  let pendingForceRefresh = false;
  let serialData = null;
  let serialDataAt = 0;
  let serialStatusMsg = '';
  let serialDraft = null;
  let serialDraftDirty = false;
  let serialLoading = false;
  let serialBusy = false;
  let toolsData = null;
  let toolsStatusMsg = '';
  let toolsLoading = false;
  const AUTH_RENEW_INTERVAL_MS = 30 * 60 * 1000;
  let lastAuthRenewAt = 0;
  let authRenewInFlight = null;
  let authExpired = false;

  async function renewAuthSession(force) {
    if (!force && authRenewInFlight) return authRenewInFlight;
    if (!force && lastAuthRenewAt && Date.now() - lastAuthRenewAt < AUTH_RENEW_INTERVAL_MS) {
      return !authExpired;
    }
    const p = (async () => {
      try {
        const res = await fetch('/api/auth/renew', {
          credentials: 'same-origin',
          cache: 'no-store',
        });
        lastAuthRenewAt = Date.now();
        if (res.ok) {
          authExpired = false;
          return true;
        }
        if (res.status === 401 || res.status === 403) {
          authExpired = true;
          return false;
        }
        return false;
      } catch {
        return false;
      }
    })();
    authRenewInFlight = p;
    try {
      return await p;
    } finally {
      if (authRenewInFlight === p) authRenewInFlight = null;
    }
  }

  async function aogsFetch(url, options) {
    const res = await fetch(url, options);
    if (res.ok) {
      authExpired = false;
      return res;
    }
    if (res.status === 401) {
      const renewed = await renewAuthSession(true);
      if (renewed) {
        const retry = await fetch(url, options);
        if (retry.ok) authExpired = false;
        return retry;
      }
    }
    return res;
  }

  function triggerRelogin() {
    if (typeof window === 'undefined' || !window.location) return;
    if (window.__AOGS_RELAY_BASE__) {
      window.location.reload();
      return;
    }
    let isEmbedded = false;
    try {
      const qs = new URLSearchParams(window.location.search || '');
      if (qs.get('embedded') === 'electron') {
        isEmbedded = true;
      } else if (typeof localStorage !== 'undefined' && localStorage.getItem('alasio-embedded') === 'true') {
        isEmbedded = true;
      }
    } catch { }
    const target = isEmbedded ? '/auth?embedded=electron' : '/auth';
    if (typeof window.location.assign === 'function') {
      window.location.assign(target);
    } else {
      window.location.href = target;
    }
  }
  let resonanceInFlightCfg = '';
  let resonanceReqSeq = 0;
  let toolStatusData = null;
  let toolStatusLoading = false;
  let toolStatusInFlightCfg = '';
  let toolStatusReqSeq = 0;
  let toolActionPending = false;
  let toolActionMsg = '';
  let lastToolFetchAt = 0;
  let lastResonanceFetchAt = 0;
  let pendingScrollTool = '';
  let remoteData = null;
  let remoteLoading = false;
  let remoteBusy = false;
  let remoteReqSeq = 0;
  let remoteStatusMsg = '';
  let remoteErrorMsg = '';
  let remoteDraft = null;
  let remoteDraftDirty = false;
  let remoteLastPollAt = 0;
  let pollTimer = null;
  let serialBgPollTimer = null;
  let scrollingUntil = 0;
  let scrollDeferTimer = null;
  let domTickTimer = null;
  let desktopControlsWidth = null;

  function getDesktopControlsWidth() {
    if (desktopControlsWidth !== null) return desktopControlsWidth;
    try {
      const search = (typeof window !== 'undefined' && window.location && window.location.search) || '';
      const raw = new URLSearchParams(search).get('controlsWidth');
      if (raw === null) return 0;
      const num = Number(raw);
      return Number.isFinite(num) && num >= 0 ? num : 0;
    } catch {
      return 0;
    }
  }
  let lastSentDragRegionSig = '';
  let lastDragSyncPath = '';
  let dragSyncRaf = null;
  let dragSyncFollowupTimer = null;
  let observedActionsEl = null;
  let actionsResizeObserver = null;

  const ZOOM_STORAGE_KEY = 'aogs-ui-zoom';
  const ZOOM_MIN = 0.75;
  const ZOOM_MAX = 1.5;
  const ZOOM_STEP = 0.05;
  const ZOOM_DEFAULT = 1.0;
  const ZOOM_PRESETS = [0.8, 0.9, 1.0, 1.1, 1.25, 1.5];

  function normalizeZoom(value) {
    if (value === null || value === undefined || value === '') return ZOOM_DEFAULT;
    const num = Number(value);
    if (!Number.isFinite(num)) return ZOOM_DEFAULT;
    const clamped = Math.min(ZOOM_MAX, Math.max(ZOOM_MIN, num));
    return Math.round(clamped * 20) / 20;
  }

  function loadSavedUiZoom() {
    try {
      if (typeof localStorage === 'undefined') return ZOOM_DEFAULT;
      const raw = localStorage.getItem(ZOOM_STORAGE_KEY);
      if (raw === null || raw === '') return ZOOM_DEFAULT;
      return normalizeZoom(raw);
    } catch {
      return ZOOM_DEFAULT;
    }
  }

  function saveUiZoom(factor) {
    try {
      if (typeof localStorage === 'undefined') return;
      const norm = normalizeZoom(factor);
      if (Math.abs(norm - ZOOM_DEFAULT) < 0.001) {
        if (typeof localStorage.removeItem === 'function') {
          localStorage.removeItem(ZOOM_STORAGE_KEY);
        } else {
          localStorage.setItem(ZOOM_STORAGE_KEY, String(ZOOM_DEFAULT));
        }
      } else {
        localStorage.setItem(ZOOM_STORAGE_KEY, String(norm));
      }
    } catch { }
  }

  let uiZoomFactor = loadSavedUiZoom();
  let nativeZoomSupported = false;
  let nativeZoomSynced = false;
  let zoomPopoverOpen = false;
  let zoomPopoverEl = null;

  function isEmbeddedDesktopHost() {
    return (
      typeof window !== 'undefined'
      && !!window.parent
      && window.parent !== window
      && typeof window.parent.postMessage === 'function'
    );
  }

  function applyUiZoomCss() {
    const root = typeof document !== 'undefined' ? document.documentElement : null;
    if (!root) return;
    if (isEmbeddedDesktopHost()) {
      root.setAttribute('data-aogs-embedded', '1');
    }
    const useCssScale = !nativeZoomSupported && Math.abs(uiZoomFactor - ZOOM_DEFAULT) > 0.001;
    const mode = nativeZoomSupported ? 'native' : (useCssScale ? 'css' : 'none');
    root.setAttribute('data-aogs-zoom-mode', mode);
    if (root.style) {
      root.style.fontSize = useCssScale ? `${Number((16 * uiZoomFactor).toFixed(3))}px` : '';
      if (typeof root.style.setProperty === 'function') {
        if (useCssScale) {
          root.style.setProperty('--aogs-ui-scale', String(uiZoomFactor));
        } else if (typeof root.style.removeProperty === 'function') {
          root.style.removeProperty('--aogs-ui-scale');
        } else {
          root.style.setProperty('--aogs-ui-scale', '1');
        }
      } else {
        root.style['--aogs-ui-scale'] = useCssScale ? String(uiZoomFactor) : '';
      }
    }
  }

  function probeNativeZoom() {
    if (!isEmbeddedDesktopHost() || nativeZoomSupported) return;
    try {
      window.parent.postMessage({ type: 'alasio:zoom-probe' }, '*');
    } catch { }
  }

  function getUiZoom() {
    return uiZoomFactor;
  }

  function isNativeZoomSupported() {
    return nativeZoomSupported;
  }

  function setUiZoom(factor) {
    const next = normalizeZoom(factor);
    uiZoomFactor = next;
    saveUiZoom(next);
    if (nativeZoomSupported && isEmbeddedDesktopHost()) {
      applyUiZoomCss();
      try {
        window.parent.postMessage({ type: 'alasio:zoom', factor: next }, '*');
      } catch { }
    } else {
      applyUiZoomCss();
      scheduleDesktopDragSync(true);
    }
    renderHeaderZoomButton();
    if (zoomPopoverOpen) renderZoomPopover();
    return next;
  }

  function stepUiZoom(delta) {
    const step = Number(delta);
    if (!Number.isFinite(step) || step === 0) return uiZoomFactor;
    return setUiZoom(uiZoomFactor + step);
  }

  function handleZoomStateMessage(data) {
    if (!data || data.supported !== true) return;
    if (typeof data.factor !== 'number' || !Number.isFinite(data.factor)) return;
    nativeZoomSupported = true;
    applyUiZoomCss();
    const remoteFactor = normalizeZoom(data.factor);
    if (!nativeZoomSynced) {
      nativeZoomSynced = true;
      if (Math.abs(uiZoomFactor - remoteFactor) > 0.001) {
        if (isEmbeddedDesktopHost()) {
          try {
            window.parent.postMessage({ type: 'alasio:zoom', factor: uiZoomFactor }, '*');
          } catch { }
        }
      } else {
        uiZoomFactor = remoteFactor;
        saveUiZoom(uiZoomFactor);
      }
    } else {
      uiZoomFactor = remoteFactor;
      saveUiZoom(uiZoomFactor);
    }
    renderHeaderZoomButton();
    if (zoomPopoverOpen) renderZoomPopover();
    scheduleDesktopDragSync(true);
  }

  function computeDesktopDragRegion() {
    if (modalOpen || document.querySelector('[data-slot="sheet-content"]')) {
      return null;
    }
    const actionsInner = document.querySelector('[data-slot="header-actions"] > div');
    if (
      !actionsInner
      || (!actionsInner.querySelector('.aogs-header-serial-btn')
        && !actionsInner.querySelector('.aogs-header-remote-btn')
        && !actionsInner.querySelector('.aogs-header-zoom-btn'))
    ) {
      return undefined;
    }
    const headerEl = document.querySelector('header.app-header') || document.querySelector('header');
    const headerRect = headerEl && typeof headerEl.getBoundingClientRect === 'function'
      ? headerEl.getBoundingClientRect()
      : null;
    const height = headerRect && headerRect.height > 0 ? Math.round(headerRect.height) : 48;
    const vw = typeof window !== 'undefined' && Number(window.innerWidth) > 0 ? Number(window.innerWidth) : 0;
    let left;
    if (vw >= 1280) {
      left = 0;
    } else if (vw >= 768) {
      const sidebarEl = document.querySelector('aside[aria-label="Configuration sidebar"]');
      const sidebarRect = sidebarEl && typeof sidebarEl.getBoundingClientRect === 'function'
        ? sidebarEl.getBoundingClientRect()
        : null;
      left = sidebarRect && sidebarRect.right > 0 ? Math.ceil(sidebarRect.right) : 81;
    } else {
      left = 56;
    }
    const controlsPad = getDesktopControlsWidth();
    const actionsRect = typeof actionsInner.getBoundingClientRect === 'function'
      ? actionsInner.getBoundingClientRect()
      : null;
    let right;
    if (actionsRect && actionsRect.width > 0 && vw > 0 && actionsRect.left > 0 && actionsRect.left < vw) {
      right = Math.max(76 + controlsPad, Math.ceil(vw - actionsRect.left) + 8);
    } else {
      let extraWidth = 0;
      const buttons = actionsInner.querySelectorAll('.aogs-header-serial-btn, .aogs-header-remote-btn, .aogs-header-zoom-btn');
      if (buttons && buttons.length) {
        for (let i = 0; i < buttons.length; i += 1) {
          const rect = typeof buttons[i].getBoundingClientRect === 'function'
            ? buttons[i].getBoundingClientRect()
            : null;
          const fallbackW = buttons[i].classList && buttons[i].classList.contains('aogs-header-zoom-btn') ? 60 : 100;
          extraWidth += rect && rect.width > 0 ? rect.width + 4 : fallbackW;
        }
      }
      right = Math.ceil(76 + controlsPad + (extraWidth > 0 ? extraWidth : 200) + 8);
    }
    return { height, left, right };
  }

  function syncDesktopDragRegion(force) {
    if (!isEmbeddedDesktopHost()) return false;
    const region = computeDesktopDragRegion();
    if (region === undefined) return false;
    const sig = region === null ? 'null' : `${region.height}|${region.left}|${region.right}`;
    if (!force && sig === lastSentDragRegionSig) return false;
    lastSentDragRegionSig = sig;
    window.parent.postMessage({ type: 'alasio:drag-region', region }, '*');
    return true;
  }

  function scheduleDesktopDragSync(force) {
    if (!isEmbeddedDesktopHost()) return;
    const run = () => {
      dragSyncRaf = null;
      syncDesktopDragRegion(!!force);
    };
    if (dragSyncRaf === null) {
      if (typeof requestAnimationFrame === 'function') {
        dragSyncRaf = requestAnimationFrame(run);
      } else {
        dragSyncRaf = setTimeout(run, 0);
      }
    }
    if (force) {
      if (dragSyncFollowupTimer) clearTimeout(dragSyncFollowupTimer);
      dragSyncFollowupTimer = setTimeout(() => {
        dragSyncFollowupTimer = null;
        syncDesktopDragRegion(true);
      }, 80);
    }
  }

  function ensureActionsResizeObserver(actionsInner) {
    if (!isEmbeddedDesktopHost() || typeof ResizeObserver !== 'function' || !actionsInner) return;
    if (observedActionsEl === actionsInner) return;
    if (actionsResizeObserver) {
      try { actionsResizeObserver.disconnect(); } catch { }
    }
    actionsResizeObserver = new ResizeObserver(() => scheduleDesktopDragSync(false));
    try {
      actionsResizeObserver.observe(actionsInner);
      observedActionsEl = actionsInner;
    } catch { }
  }

  if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
    window.addEventListener('message', (e) => {
      const data = e && e.data;
      if (!data || typeof data !== 'object') return;
      if (data.type === 'alasio:frame') {
        const w = data.controls && data.controls.width;
        if (typeof w === 'number' && Number.isFinite(w) && w >= 0) {
          desktopControlsWidth = w;
          scheduleDesktopDragSync(true);
        }
        if (!nativeZoomSupported) probeNativeZoom();
        return;
      }
      if (data.type === 'alasio:zoom-state') {
        handleZoomStateMessage(data);
      }
    });
    if (isEmbeddedDesktopHost()) {
      window.addEventListener('wheel', (e) => {
        if (!isEmbeddedDesktopHost()) return;
        if (!e || !(e.ctrlKey || e.metaKey) || e.altKey) return;
        if (typeof e.deltaY !== 'number' || e.deltaY === 0) return;
        if (typeof e.preventDefault === 'function') e.preventDefault();
        stepUiZoom(e.deltaY < 0 ? ZOOM_STEP : -ZOOM_STEP);
      }, { passive: false });
    }
  }

  function detectLang() {
    const htmlLang = (document.documentElement.lang || '').toLowerCase();
    if (htmlLang.startsWith('zh')) return 'zh-CN';
    const navText = document.body ? document.body.textContent || '' : '';
    if (/运行中|空闲|启动|停止|游戏快捷入口|设备预览/.test(navText)) return 'zh-CN';
    const browserLang = (navigator.language || '').toLowerCase();
    if (browserLang.startsWith('zh')) return 'zh-CN';
    return 'en-US';
  }

  function getLabels(lang) {
    return TEXT[lang] || TEXT['zh-CN'];
  }

  function getStateLabel(state, lang) {
    const table = STATE_LABELS[lang] || STATE_LABELS['zh-CN'];
    return table[state] || state || '';
  }

  function parseConfigName() {
    const match = window.location.pathname.match(/^\/config\/([^/]+)/);
    if (!match) return '';
    try {
      return decodeURIComponent(match[1]);
    } catch {
      return match[1];
    }
  }

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  function parseEpochMs(ts) {
    if (ts === null || ts === undefined || ts === '') return null;
    if (typeof ts === 'number') return ts < 1e12 ? ts * 1000 : ts;
    const ms = new Date(ts).getTime();
    return Number.isNaN(ms) ? null : ms;
  }

  function formatTimeCompact(ts, labels) {
    const ms = parseEpochMs(ts);
    if (ms === null) return '';
    const diff = ms - Date.now();
    if (diff <= 0) return labels.now;
    const d = new Date(ms);
    const now = new Date();
    const hhmm = d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false });
    const sameDay =
      d.getFullYear() === now.getFullYear() &&
      d.getMonth() === now.getMonth() &&
      d.getDate() === now.getDate();
    if (sameDay) return hhmm;
    const tomorrow = new Date(now);
    tomorrow.setDate(now.getDate() + 1);
    const isTomorrow =
      d.getFullYear() === tomorrow.getFullYear() &&
      d.getMonth() === tomorrow.getMonth() &&
      d.getDate() === tomorrow.getDate();
    if (isTomorrow) return `${labels.tomorrow} ${hhmm}`;
    return `${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')} ${hhmm}`;
  }

  function formatTimeFull(ts, labels) {
    const ms = parseEpochMs(ts);
    if (ms === null) return { abs: '', rel: '' };
    const diff = ms - Date.now();
    const d = new Date(ms);
    const now = new Date();
    const hhmm = d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', hour12: false });
    const sameDay =
      d.getFullYear() === now.getFullYear() &&
      d.getMonth() === now.getMonth() &&
      d.getDate() === now.getDate();
    const tomorrow = new Date(now);
    tomorrow.setDate(now.getDate() + 1);
    const isTomorrow =
      d.getFullYear() === tomorrow.getFullYear() &&
      d.getMonth() === tomorrow.getMonth() &&
      d.getDate() === tomorrow.getDate();

    let abs;
    if (sameDay) abs = `${labels.today} ${hhmm}`;
    else if (isTomorrow) abs = `${labels.tomorrow} ${hhmm}`;
    else {
      abs = `${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')} ${hhmm}`;
    }

    let rel = '';
    if (diff <= 0) {
      rel = labels.immediate;
    } else {
      const mins = Math.max(1, Math.round(diff / 60000));
      if (mins < 60) rel = labels.inMin(mins);
      else if (mins < 1440) rel = labels.inHour(Math.floor(mins / 60), mins % 60);
      else rel = labels.inDay(Math.floor(mins / 1440), Math.floor((mins % 1440) / 60));
    }
    return { abs, rel };
  }

  function payloadSignature(data) {
    if (!data) return '';
    const r = data.running ? `${data.running.key}:${data.running.name}` : '';
    const p = (data.pending || []).map((x) => `${x.key}:${x.name}:${x.next_run}`).join('|');
    const w = (data.waiting || []).map((x) => `${x.key}:${x.name}:${x.next_run}`).join('|');
    const sq = data.serial_queue
      ? `${data.serial_queue.enabled ? 1 : 0}:${data.serial_queue.halted ? 1 : 0}:${data.serial_queue.halt_instance || ''}:${data.serial_queue.holder_count || 0}:${data.serial_queue.waiter_count || 0}:${data.serial_queue.running_count || 0}`
      : '';
    return `${data.config}|${data.lang}|${data.worker_state}|${data.active_tool || ''}|${r}|${p}|${w}|${sq}`;
  }

  function jumpToTask(item) {
    if (!item || !item.nav) return;
    closeModal();
    const gameName = String(item.game_name || item.nav).trim();
    const navRoot = document.querySelector('nav[aria-label="Configuration Navigation"]');
    if (!navRoot) return;

    const triggers = Array.from(navRoot.querySelectorAll('[data-slot="accordion-trigger"]'));
    const trig =
      triggers.find((tr) => (tr.textContent || '').trim() === gameName) ||
      triggers.find((tr) => (tr.textContent || '').includes(gameName));
    if (!trig) return;

    const container = trig.closest('[data-slot="accordion-item"]') || trig.parentElement;
    if (!container) return;

    const cardTitle = String(item.card_title || '').trim();
    const fullName = String(item.name || '').trim();
    const bareName = fullName.split(/[·:]/).pop().trim();

    const findAndClickCard = () => {
      const btns = Array.from(container.querySelectorAll('[data-slot="button"]')).filter((b) => b !== trig);
      if (!btns.length) return false;
      const textOf = (b) => (b.textContent || '').trim();
      const target =
        (cardTitle && btns.find((b) => textOf(b) === cardTitle)) ||
        (fullName && btns.find((b) => textOf(b) === fullName)) ||
        (bareName && btns.find((b) => textOf(b) === bareName)) ||
        (bareName && btns.find((b) => textOf(b).includes(bareName)));
      if (target) {
        target.click();
        return true;
      }
      return false;
    };

    if (trig.getAttribute('aria-expanded') !== 'true') {
      trig.click();
      let done = false;
      [60, 150, 300].forEach((delay) => {
        setTimeout(() => {
          if (!done) done = findAndClickCard();
        }, delay);
      });
      return;
    }
    findAndClickCard();
  }

  function buildSidebarBox(data) {
    const lang = data.lang || detectLang();
    const labels = getLabels(lang);
    const box = el('div', 'aogs-q-box');
    box.dataset.config = data.config || '';
    box.addEventListener('click', (e) => e.stopPropagation());
    box.addEventListener('keydown', (e) => e.stopPropagation());

    const running = data.running || null;
    const pending = data.pending || [];
    const waiting = data.waiting || [];
    const runCount = running ? 1 : 0;
    const pendingCount = data.pending_total ?? pending.length;
    const waitingCount = data.waiting_total ?? waiting.length;
    const total = runCount + pendingCount + waitingCount;

    if (data.serial_queue && data.serial_queue.halted) {
      const alertBtn = el('button', 'aogs-q-halt-banner', labels.serialHaltedBanner);
      alertBtn.type = 'button';
      if (data.serial_queue.halt_reason) {
        alertBtn.title = data.serial_queue.halt_reason;
      }
      alertBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        openModal('serial');
      });
      box.appendChild(alertBtn);
    }

    if (running) {
      const runRow = el('div', 'aogs-q-running');
      runRow.title = running.name;
      runRow.addEventListener('click', (e) => {
        e.stopPropagation();
        openModal();
      });
      runRow.appendChild(el('span', 'aogs-q-dot'));
      runRow.appendChild(el('span', 'aogs-q-running-name', running.name));
      runRow.appendChild(el('span', 'aogs-q-pill aogs-q-pill-run', labels.runFull));
      box.appendChild(runRow);
    }

    const combined = [
      ...pending.map((item) => ({ item, kind: 'pending' })),
      ...waiting.map((item) => ({ item, kind: 'waiting' })),
    ];
    const limit = running ? 4 : 5;
    const shown = combined.slice(0, limit);

    if (shown.length > 0) {
      const rowsWrap = el('div', 'aogs-q-rows');
      for (const { item, kind } of shown) {
        const row = el('div', 'aogs-q-row');
        row.title = item.name;
        row.addEventListener('click', (e) => {
          e.stopPropagation();
          openModal();
        });
        row.appendChild(
          el(
            'span',
            kind === 'pending' ? 'aogs-q-pill aogs-q-pill-pending' : 'aogs-q-pill aogs-q-pill-waiting',
            kind === 'pending' ? labels.pending : labels.waiting,
          ),
        );
        row.appendChild(el('span', 'aogs-q-row-name', item.name));
        row.appendChild(el('span', 'aogs-q-row-time', formatTimeCompact(item.next_run, labels)));
        rowsWrap.appendChild(row);
      }
      box.appendChild(rowsWrap);
    } else if (!running) {
      box.appendChild(el('div', 'aogs-q-empty', labels.noTask));
    }

    if (total > 0) {
      const bar = el('div', 'aogs-q-bar');
      if (runCount > 0) {
        const seg = el('div', 'aogs-q-seg-run');
        seg.style.flexGrow = String(runCount);
        bar.appendChild(seg);
      }
      if (pendingCount > 0) {
        const seg = el('div', 'aogs-q-seg-pending');
        seg.style.flexGrow = String(pendingCount);
        bar.appendChild(seg);
      }
      if (waitingCount > 0) {
        const seg = el('div', 'aogs-q-seg-waiting');
        seg.style.flexGrow = String(waitingCount);
        bar.appendChild(seg);
      }
      box.appendChild(bar);
    }

    const footer = el('div', 'aogs-q-footer');
    const counts = el('div', 'aogs-q-counts');
    if (runCount > 0) {
      const c = el('span', 'aogs-q-count-item');
      c.appendChild(el('span', 'aogs-q-count-dot aogs-q-dot-run'));
      c.appendChild(document.createTextNode(`${labels.run} ${runCount}`));
      counts.appendChild(c);
    }
    if (pendingCount > 0) {
      const c = el('span', 'aogs-q-count-item');
      c.appendChild(el('span', 'aogs-q-count-dot aogs-q-dot-pending'));
      c.appendChild(document.createTextNode(`${labels.pending} ${pendingCount}`));
      counts.appendChild(c);
    }
    if (waitingCount > 0) {
      const c = el('span', 'aogs-q-count-item');
      c.appendChild(el('span', 'aogs-q-count-dot aogs-q-dot-waiting'));
      c.appendChild(document.createTextNode(`${labels.waiting} ${waitingCount}`));
      counts.appendChild(c);
    }
    footer.appendChild(counts);

    const footerBtns = el('div', 'aogs-q-footer-btns');
    const moreBtn = el('button', 'aogs-q-more-btn', total > 0 ? labels.viewAll(total) : labels.more);
    moreBtn.type = 'button';
    moreBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      openModal('schedule');
    });
    footerBtns.appendChild(moreBtn);

    const serialQuickBtn = el('button', 'aogs-q-serial-quick-btn', labels.modalTabSerial);
    serialQuickBtn.type = 'button';
    serialQuickBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      openModal('serial');
    });
    footerBtns.appendChild(serialQuickBtn);

    footer.appendChild(footerBtns);

    box.appendChild(footer);
    return box;
  }

  const NON_RUNNING_WORKER_STATES = new Set([
    'idle',
    'error',
    'disconnected',
    'killing',
    'force-killing',
    'restarting',
    'updating',
    'resuming',
  ]);
  const WAITING_QUEUE_STATES = new Set(['waiting', 'halted_waiting']);

  function computeHeaderSerialCounts(useSerial) {
    const sqSummary = (latestData && latestData.serial_queue) || {};
    if (!useSerial) {
      const holderCount = Number(sqSummary.holder_count || 0);
      const waiterCount = Number(sqSummary.waiter_count || 0);
      const runningCount = Number(sqSummary.running_count || 0);
      return {
        enabled: !!sqSummary.enabled,
        halted: !!sqSummary.halted,
        haltReason: sqSummary.halt_reason || '',
        activeCount: Math.max(holderCount, runningCount),
        waiterCount,
      };
    }

    const st = (serialData && serialData.status) || {};
    const cfg = st.config || {};
    const holders = st.holders && typeof st.holders === 'object' ? st.holders : {};
    const waiters = st.waiters && typeof st.waiters === 'object' ? st.waiters : {};

    const holderNames = new Set(Object.keys(holders).filter(Boolean));
    const waiterNames = new Set(Object.keys(waiters).filter((n) => n && !holderNames.has(n)));
    const activeNames = new Set(holderNames);

    if (Array.isArray(serialData.rows)) {
      for (const r of serialData.rows) {
        if (!r || !r.name) continue;
        const name = String(r.name);
        const qState = String(r.queue_state || '');
        if (qState === 'holding' || qState === 'closing') {
          activeNames.add(name);
          waiterNames.delete(name);
          continue;
        }
        if (WAITING_QUEUE_STATES.has(qState)) {
          if (!activeNames.has(name)) waiterNames.add(name);
          continue;
        }
        const wState = String(r.worker_state || '');
        const isLive = wState ? !NON_RUNNING_WORKER_STATES.has(wState) : !!r.alive;
        if (isLive && !waiterNames.has(name)) {
          activeNames.add(name);
        }
      }
    }

    return {
      enabled: !!cfg.enabled,
      halted: !!st.halted,
      haltReason: st.halt_reason || '',
      activeCount: activeNames.size,
      waiterCount: waiterNames.size,
    };
  }

  function renderHeaderSerialButton() {
    const actionsInner = document.querySelector('[data-slot="header-actions"] > div');
    if (!actionsInner) return;
    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);

    const useSerial = !!(serialData && serialData.status && serialDataAt >= latestDataAt);
    const {
      enabled,
      halted,
      haltReason,
      activeCount,
      waiterCount,
    } = computeHeaderSerialCounts(useSerial);

    let btn = actionsInner.querySelector('.aogs-header-serial-btn');
    let created = false;
    if (!btn) {
      btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'aogs-header-serial-btn';
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        openModal('serial');
      });
      actionsInner.insertBefore(btn, actionsInner.firstChild);
      created = true;
    }
    ensureActionsResizeObserver(actionsInner);

    const mode = halted ? 'halted' : (enabled ? 'enabled' : (activeCount > 0 ? 'running' : 'idle'));
    const badgeText = !halted
      ? (waiterCount > 0 ? `${activeCount}+${waiterCount}` : (activeCount > 0 ? `${activeCount}` : ''))
      : '';
    btn.dataset.mode = mode;
    if (halted) {
      btn.title = haltReason || labels.serialHeaderHalted;
    } else if (activeCount > 0 || waiterCount > 0) {
      const parts = [labels.serialHeaderIdle];
      if (activeCount > 0) parts.push(`${labels.runFull} ${activeCount}`);
      if (waiterCount > 0) parts.push(`${labels.serialStateWaiting} ${waiterCount}`);
      btn.title = parts.join(' · ');
    } else {
      btn.title = labels.serialHeaderIdle;
    }

    const labelText = halted ? labels.serialHeaderHalted : labels.serialHeaderIdle;
    const sig = `${mode}|${labelText}|${badgeText}`;
    if (btn.dataset.sig === sig) {
      if (created) scheduleDesktopDragSync(true);
      return;
    }
    btn.dataset.sig = sig;

    btn.innerHTML = '';
    btn.appendChild(el('span', 'aogs-header-serial-dot'));
    btn.appendChild(el('span', 'aogs-header-serial-text', labelText));
    if (badgeText) {
      btn.appendChild(el('span', 'aogs-header-serial-badge', badgeText));
    }
    scheduleDesktopDragSync(true);
  }

  function getRemoteStateText(state, labels) {
    if (state === 1) return labels.remoteStateRunning;
    if (state === 2) return labels.remoteStateConnecting;
    if (state === 3) return labels.remoteStateNoSsh;
    return labels.remoteStateOffline;
  }

  function renderHeaderRemoteButton() {
    const actionsInner = document.querySelector('[data-slot="header-actions"] > div');
    if (!actionsInner) return;
    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);

    let btn = actionsInner.querySelector('.aogs-header-remote-btn');
    let created = false;
    if (!btn) {
      btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'aogs-header-remote-btn';
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        openModal('remote');
      });
      const serialBtn = actionsInner.querySelector('.aogs-header-serial-btn');
      if (serialBtn && serialBtn.nextSibling) {
        actionsInner.insertBefore(btn, serialBtn.nextSibling);
      } else if (serialBtn) {
        actionsInner.appendChild(btn);
      } else {
        actionsInner.insertBefore(btn, actionsInner.firstChild);
      }
      created = true;
    }
    ensureActionsResizeObserver(actionsInner);

    const state = remoteData ? Number(remoteData.state || 0) : 0;
    const mode = state === 1 ? 'running' : (state === 2 ? 'connecting' : (state === 3 ? 'error' : 'idle'));
    btn.dataset.mode = mode;
    const stateText = getRemoteStateText(state, labels);
    btn.title = remoteData && remoteData.entry_point
      ? `${labels.remoteHeaderLabel} · ${stateText} (${remoteData.entry_point})`
      : `${labels.remoteHeaderLabel} · ${stateText}`;

    const labelText = labels.remoteHeaderLabel;
    const sig = `${mode}|${labelText}`;
    if (btn.dataset.sig === sig) {
      if (created) scheduleDesktopDragSync(true);
      return;
    }
    btn.dataset.sig = sig;
    btn.innerHTML = '';
    btn.appendChild(el('span', 'aogs-header-remote-dot'));
    btn.appendChild(el('span', 'aogs-header-remote-text', labelText));
    scheduleDesktopDragSync(true);
  }

  function positionZoomPopover() {
    if (!zoomPopoverEl || !zoomPopoverEl.style) return;
    const btn = document.querySelector('.aogs-header-zoom-btn');
    const headerEl = document.querySelector('header.app-header') || document.querySelector('header');
    const headerRect = headerEl && typeof headerEl.getBoundingClientRect === 'function'
      ? headerEl.getBoundingClientRect()
      : null;
    const headerBottom = headerRect && headerRect.bottom > 0
      ? headerRect.bottom
      : (isEmbeddedDesktopHost() ? 48 : 0);
    const minTop = headerBottom > 0 ? headerBottom + 4 : 8;
    const vw = typeof window !== 'undefined' && Number(window.innerWidth) > 0 ? Number(window.innerWidth) : 960;
    const vh = typeof window !== 'undefined' && Number(window.innerHeight) > 0 ? Number(window.innerHeight) : 660;
    const popRect = typeof zoomPopoverEl.getBoundingClientRect === 'function'
      ? zoomPopoverEl.getBoundingClientRect()
      : null;
    const popW = popRect && popRect.width > 0 ? popRect.width : 232;
    const popH = popRect && popRect.height > 0 ? popRect.height : 176;
    let top = Math.max(52, minTop);
    let left = Math.max(8, vw - popW - 12);
    if (btn && typeof btn.getBoundingClientRect === 'function') {
      const r = btn.getBoundingClientRect();
      if (r && (r.width > 0 || r.bottom > 0)) {
        top = Math.max(minTop, r.bottom + 6);
        left = r.right - popW;
      }
    }
    left = Math.max(8, Math.min(left, vw - popW - 8));
    top = Math.max(minTop, Math.min(top, Math.max(minTop, vh - popH - 8)));
    zoomPopoverEl.style.top = `${Math.round(top)}px`;
    zoomPopoverEl.style.left = `${Math.round(left)}px`;
  }

  function renderZoomPopover() {
    if (!zoomPopoverOpen) return;
    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);
    const pct = Math.round(uiZoomFactor * 100);
    const isDefault = Math.abs(uiZoomFactor - ZOOM_DEFAULT) < 0.001;

    if (!zoomPopoverEl) {
      zoomPopoverEl = el('div', 'aogs-zoom-popover');
      zoomPopoverEl.setAttribute('role', 'dialog');
      zoomPopoverEl.addEventListener('click', (e) => e.stopPropagation());
      zoomPopoverEl.addEventListener('pointerdown', (e) => e.stopPropagation());
      if (document.body) document.body.appendChild(zoomPopoverEl);
    }
    zoomPopoverEl.setAttribute('aria-label', labels.zoomTitle);
    zoomPopoverEl.innerHTML = '';

    const head = el('div', 'aogs-zoom-pop-head');
    head.appendChild(el('span', 'aogs-zoom-pop-title', labels.zoomTitle));
    const resetBtn = el('button', 'aogs-zoom-reset-btn', labels.zoomResetBtn);
    resetBtn.type = 'button';
    resetBtn.disabled = isDefault;
    resetBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      setUiZoom(ZOOM_DEFAULT);
    });
    head.appendChild(resetBtn);
    zoomPopoverEl.appendChild(head);

    const stepper = el('div', 'aogs-zoom-stepper');
    const outBtn = el('button', 'aogs-zoom-step-btn', '−');
    outBtn.type = 'button';
    outBtn.dataset.action = 'out';
    outBtn.setAttribute('aria-label', labels.zoomOutLabel);
    outBtn.disabled = uiZoomFactor <= ZOOM_MIN + 0.001;
    outBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      stepUiZoom(-ZOOM_STEP);
    });
    stepper.appendChild(outBtn);

    stepper.appendChild(el('span', 'aogs-zoom-value', `${pct}%`));

    const inBtn = el('button', 'aogs-zoom-step-btn', '+');
    inBtn.type = 'button';
    inBtn.dataset.action = 'in';
    inBtn.setAttribute('aria-label', labels.zoomInLabel);
    inBtn.disabled = uiZoomFactor >= ZOOM_MAX - 0.001;
    inBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      stepUiZoom(ZOOM_STEP);
    });
    stepper.appendChild(inBtn);
    zoomPopoverEl.appendChild(stepper);

    const presetsWrap = el('div', 'aogs-zoom-presets');
    for (const preset of ZOOM_PRESETS) {
      const isActive = Math.abs(uiZoomFactor - preset) < 0.001;
      const pBtn = el(
        'button',
        isActive ? 'aogs-zoom-preset-btn active' : 'aogs-zoom-preset-btn',
        `${Math.round(preset * 100)}%`,
      );
      pBtn.type = 'button';
      pBtn.dataset.zoom = String(preset);
      pBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        setUiZoom(preset);
      });
      presetsWrap.appendChild(pBtn);
    }
    zoomPopoverEl.appendChild(presetsWrap);

    const hintText = nativeZoomSupported
      ? labels.zoomHintNative
      : (isEmbeddedDesktopHost() ? labels.zoomHintEmbeddedCss : labels.zoomHintBrowser);
    zoomPopoverEl.appendChild(el('div', 'aogs-zoom-hint', hintText));
    positionZoomPopover();
  }

  function openZoomPopover() {
    if (zoomPopoverOpen) {
      renderZoomPopover();
      return;
    }
    zoomPopoverOpen = true;
    renderHeaderZoomButton();
    renderZoomPopover();
    scheduleDesktopDragSync(true);
  }

  function closeZoomPopover() {
    if (!zoomPopoverOpen) return;
    zoomPopoverOpen = false;
    if (zoomPopoverEl) {
      zoomPopoverEl.remove();
      zoomPopoverEl = null;
    }
    renderHeaderZoomButton();
    scheduleDesktopDragSync(true);
  }

  function toggleZoomPopover(force) {
    const want = force === undefined ? !zoomPopoverOpen : !!force;
    if (want) openZoomPopover();
    else closeZoomPopover();
    return zoomPopoverOpen;
  }

  function renderHeaderZoomButton() {
    const actionsInner = document.querySelector('[data-slot="header-actions"] > div');
    if (!actionsInner) return;
    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);

    let btn = actionsInner.querySelector('.aogs-header-zoom-btn');
    let created = false;
    if (!btn) {
      btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'aogs-header-zoom-btn';
      btn.setAttribute('aria-haspopup', 'dialog');
      btn.addEventListener('click', (e) => {
        e.stopPropagation();
        toggleZoomPopover();
      });
      const remoteBtn = actionsInner.querySelector('.aogs-header-remote-btn');
      const serialBtn = actionsInner.querySelector('.aogs-header-serial-btn');
      const anchor = remoteBtn || serialBtn;
      if (anchor && anchor.nextSibling) {
        actionsInner.insertBefore(btn, anchor.nextSibling);
      } else if (anchor) {
        actionsInner.appendChild(btn);
      } else {
        actionsInner.insertBefore(btn, actionsInner.firstChild);
      }
      created = true;
    }
    ensureActionsResizeObserver(actionsInner);

    const pctText = `${Math.round(uiZoomFactor * 100)}%`;
    const isScaled = Math.abs(uiZoomFactor - ZOOM_DEFAULT) > 0.001;
    btn.title = labels.zoomTooltip;
    btn.dataset.scaled = isScaled ? '1' : '0';
    btn.setAttribute('aria-expanded', zoomPopoverOpen ? 'true' : 'false');
    btn.setAttribute('aria-label', `${labels.zoomTitle} ${pctText}`);

    const sig = `${pctText}|${isScaled ? 1 : 0}|${zoomPopoverOpen ? 1 : 0}|${lang}`;
    if (btn.dataset.sig === sig) {
      if (created) scheduleDesktopDragSync(true);
      return;
    }
    btn.dataset.sig = sig;
    btn.textContent = pctText;
    scheduleDesktopDragSync(true);
  }

  const FALLBACK_REMOTE_PRESETS = [
    {
      value: 'app.hk1.azurlane.cloud:10022',
      label_zh: '香港节点 (app.hk1.azurlane.cloud:10022 · 大陆推荐)',
      label_en: 'Hong Kong (app.hk1.azurlane.cloud:10022 · CN)',
    },
    {
      value: 'app.us1.azurlane.cloud:10022',
      label_zh: '美国节点 (app.us1.azurlane.cloud:10022 · 加州)',
      label_en: 'United States (app.us1.azurlane.cloud:10022 · California)',
    },
  ];

  function getRemotePresetServers(data) {
    return Array.isArray(data && data.preset_servers) && data.preset_servers.length > 0
      ? data.preset_servers
      : FALLBACK_REMOTE_PRESETS;
  }

  function syncRemoteDraftFromData(data, force) {
    if (!data || (!force && remoteDraftDirty && remoteDraft)) return;
    const cfg = data.config || {};
    const server = String(cfg.ssh_server || '');
    const presets = getRemotePresetServers(data);
    const isPreset = presets.some((p) => p.value === server);
    remoteDraft = {
      enable_remote_access: !!cfg.enable_remote_access,
      ssh_server: server,
      ssh_server_custom: !!server && !isPreset,
      ssh_user: String(cfg.ssh_user || ''),
      ssh_executable: String(cfg.ssh_executable || 'ssh'),
      password: '',
    };
    remoteDraftDirty = false;
  }

  async function loadRemoteStatus(silent) {
    if (remoteLoading && silent) return;
    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);
    const reqSeq = ++remoteReqSeq;
    remoteLoading = true;
    remoteLastPollAt = Date.now();
    if (!silent) {
      remoteErrorMsg = '';
      if (modalOpen && activeModalTab === 'remote') renderModalContent();
    }
    try {
      const res = await aogsFetch('/api/aogs/remote-access', {
        credentials: 'same-origin',
        cache: 'no-store',
      });
      const data = await res.json().catch(() => ({}));
      if (reqSeq !== remoteReqSeq) return;
      if (!res.ok || !data.ok) throw new Error(data.error || `HTTP ${res.status}`);
      remoteData = data;
      syncRemoteDraftFromData(data, false);
      renderHeaderRemoteButton();
      if (modalOpen && activeModalTab === 'remote' && !(silent && remoteDraftDirty)) {
        renderModalContent();
      }
    } catch (err) {
      if (reqSeq !== remoteReqSeq) return;
      if (!silent) {
        remoteErrorMsg = `${labels.loadFailed}${err && err.message ? err.message : err}`;
      }
    } finally {
      if (reqSeq === remoteReqSeq) {
        remoteLoading = false;
        if (modalOpen && activeModalTab === 'remote' && !silent) renderModalContent();
      }
    }
  }

  async function postRemoteAction(url, bodyObj, successMsg, isConfigSave) {
    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);
    const reqSeq = ++remoteReqSeq;
    remoteBusy = true;
    remoteStatusMsg = '';
    remoteErrorMsg = '';
    if (modalOpen && activeModalTab === 'remote') renderModalContent();
    try {
      const res = await aogsFetch(url, {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(bodyObj || {}),
      });
      const data = await res.json().catch(() => ({}));
      if (reqSeq !== remoteReqSeq) return;
      if (data && typeof data.state === 'number') {
        remoteData = data;
        renderHeaderRemoteButton();
      }
      if (!res.ok || !data.ok) throw new Error(data.error || `HTTP ${res.status}`);
      if (isConfigSave) {
        remoteDraftDirty = false;
        syncRemoteDraftFromData(data, true);
      }
      remoteStatusMsg = data.message || successMsg || '';
    } catch (err) {
      if (reqSeq !== remoteReqSeq) return;
      remoteErrorMsg = `${labels.saveFailed}${err && err.message ? err.message : err}`;
    } finally {
      if (reqSeq === remoteReqSeq) {
        remoteBusy = false;
        if (modalOpen && activeModalTab === 'remote') renderModalContent();
      }
    }
  }

  function renderRemotePanel(body, labels) {
    const wrap = el('div', 'aogs-q-panel');
    if (remoteLoading && !remoteData) {
      wrap.appendChild(el('div', 'aogs-q-modal-empty', labels.loading));
      body.appendChild(wrap);
      return;
    }

    const data = remoteData || {};
    const state = Number(data.state || 0);
    const pwd = data.password || {};
    const mode = state === 1 ? 'running' : (state === 2 ? 'connecting' : (state === 3 ? 'error' : 'idle'));
    if (!remoteDraft) syncRemoteDraftFromData(data, true);
    const draft = remoteDraft || { enable_remote_access: false, ssh_server: '', ssh_user: '', ssh_executable: 'ssh', password: '' };

    const statusCard = el('div', 'aogs-q-card aogs-remote-card');
    const statusRow = el('div', 'aogs-remote-status-row');
    const left = el('div', 'aogs-remote-status-left');
    const pill = el('span', 'aogs-remote-state-pill');
    pill.dataset.mode = mode;
    pill.appendChild(el('span', 'aogs-header-remote-dot'));
    pill.appendChild(el('span', '', getRemoteStateText(state, labels)));
    left.appendChild(pill);
    if (data.local_host && data.local_port) {
      left.appendChild(el('span', 'aogs-q-muted', `${labels.remoteLocalTarget}: ${data.local_host}:${data.local_port}`));
    }
    statusRow.appendChild(left);

    const actions = el('div', 'aogs-remote-actions');
    const refreshBtn = el('button', 'aogs-q-btn', labels.refreshBtn);
    refreshBtn.type = 'button';
    refreshBtn.disabled = remoteBusy || remoteLoading;
    refreshBtn.addEventListener('click', () => loadRemoteStatus(false));
    actions.appendChild(refreshBtn);

    if (state === 1 || state === 2 || data.desired_running) {
      const stopBtn = el('button', 'aogs-q-btn aogs-q-btn-danger', labels.remoteStopBtn);
      stopBtn.type = 'button';
      stopBtn.disabled = remoteBusy;
      stopBtn.addEventListener('click', () => postRemoteAction('/api/aogs/remote-access/stop', {}, labels.remoteStoppedMsg, false));
      actions.appendChild(stopBtn);
    } else {
      const startBtn = el('button', 'aogs-q-primary-btn', labels.remoteStartBtn);
      startBtn.type = 'button';
      startBtn.disabled = remoteBusy || data.can_start === false;
      if (data.start_block_reason) startBtn.title = data.start_block_reason;
      startBtn.addEventListener('click', () => postRemoteAction('/api/aogs/remote-access/start', {}, labels.remoteStartedMsg, false));
      actions.appendChild(startBtn);
    }
    statusRow.appendChild(actions);
    statusCard.appendChild(statusRow);

    if (data.entry_point) {
      const urlBox = el('div', 'aogs-remote-url-box');
      urlBox.appendChild(el('span', 'aogs-q-muted', `${labels.remoteEntryUrl}:`));
      const link = el('a', 'aogs-remote-url-link', data.entry_point);
      link.href = data.entry_point;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      urlBox.appendChild(link);
      const copyBtn = el('button', 'aogs-q-btn', labels.remoteCopyUrlBtn);
      copyBtn.type = 'button';
      copyBtn.addEventListener('click', () => {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(data.entry_point).then(() => {
            copyBtn.textContent = labels.toolsCopied;
            setTimeout(() => { copyBtn.textContent = labels.remoteCopyUrlBtn; }, 1200);
          }).catch(() => { });
        }
      });
      urlBox.appendChild(copyBtn);
      const openBtn = el('a', 'aogs-q-btn', labels.remoteOpenUrlBtn);
      openBtn.href = data.entry_point;
      openBtn.target = '_blank';
      openBtn.rel = 'noopener noreferrer';
      urlBox.appendChild(openBtn);
      statusCard.appendChild(urlBox);
    }

    if (state === 3) {
      statusCard.appendChild(el('div', 'aogs-remote-alert aogs-remote-alert-error', labels.remoteSshMissingTip));
    }
    if (!pwd.runtime_strong) {
      const msg = data.start_block_reason || (pwd.restart_required && pwd.config_strong ? labels.remotePwdRestart : (!pwd.runtime_set ? labels.remotePwdMissing : labels.remotePwdWeak));
      statusCard.appendChild(el('div', 'aogs-remote-alert aogs-remote-alert-warn', msg));
    }
    if (data.ssl_enabled) {
      statusCard.appendChild(el('div', 'aogs-remote-alert aogs-remote-alert-info', labels.remoteSslNotice));
    }
    if (data.last_error) {
      statusCard.appendChild(el('div', 'aogs-remote-alert aogs-remote-alert-error', data.last_error));
    }

    const lang = (latestData && latestData.lang) || detectLang();
    const guideUrl = lang.startsWith('zh') ? (data.guide_url_zh || 'http://app.azurlane.cloud') : (data.guide_url_en || 'http://app.azurlane.cloud/en.html');
    const guideRow = el('div', 'aogs-remote-guide');
    guideRow.appendChild(document.createTextNode(labels.remoteGuidePrefix));
    const guideLink = el('a', 'aogs-remote-url-link', guideUrl);
    guideLink.href = guideUrl;
    guideLink.target = '_blank';
    guideLink.rel = 'noopener noreferrer';
    guideRow.appendChild(guideLink);
    statusCard.appendChild(guideRow);
    wrap.appendChild(statusCard);

    const cfgCard = el('div', 'aogs-q-card aogs-remote-card');
    cfgCard.appendChild(el('div', 'aogs-q-card-subhead', labels.remoteConfigTitle));

    const enableRow = el('label', 'aogs-q-check-row');
    const enableCb = document.createElement('input');
    enableCb.type = 'checkbox';
    enableCb.checked = !!draft.enable_remote_access;
    enableCb.addEventListener('change', () => {
      draft.enable_remote_access = enableCb.checked;
      remoteDraftDirty = true;
    });
    enableRow.appendChild(enableCb);
    enableRow.appendChild(el('span', '', labels.remoteEnableLabel));
    cfgCard.appendChild(enableRow);

    const form = el('div', 'aogs-remote-form');
    const makeField = (labelText, value, placeholder, onInput, extraNode, inputType) => {
      const f = el('label', 'aogs-remote-field');
      const head = el('div', 'aogs-remote-field-head');
      head.appendChild(el('span', 'aogs-sq-setting-label', labelText));
      if (extraNode) head.appendChild(extraNode);
      f.appendChild(head);
      const inp = document.createElement('input');
      inp.type = inputType || 'text';
      inp.className = 'aogs-q-search aogs-remote-input';
      inp.value = value;
      inp.placeholder = placeholder;
      inp.addEventListener('input', () => {
        onInput(inp.value);
        remoteDraftDirty = true;
      });
      f.appendChild(inp);
      return f;
    };

    let pwdPillText = labels.remotePwdMissing;
    let pwdPillMode = 'warn';
    if (pwd.restart_required && pwd.config_strong) {
      pwdPillText = labels.remotePwdRestart;
      pwdPillMode = 'warn';
    } else if (pwd.runtime_strong) {
      pwdPillText = labels.remotePwdOk;
      pwdPillMode = 'ok';
    } else if (pwd.runtime_set) {
      pwdPillText = labels.remotePwdWeak;
      pwdPillMode = 'err';
    }
    const pwdPill = el('span', 'aogs-remote-pwd-pill', pwdPillText);
    pwdPill.dataset.mode = pwdPillMode;

    const presets = getRemotePresetServers(data);
    const isZh = lang.startsWith('zh');
    const serverField = el('label', 'aogs-remote-field');
    const serverHead = el('div', 'aogs-remote-field-head');
    serverHead.appendChild(el('span', 'aogs-sq-setting-label', labels.remoteServerLabel));
    serverField.appendChild(serverHead);
    const serverSelect = document.createElement('select');
    serverSelect.className = 'aogs-q-search aogs-remote-select';
    const emptyOpt = document.createElement('option');
    emptyOpt.value = '';
    emptyOpt.textContent = labels.remoteServerSelectEmpty;
    serverSelect.appendChild(emptyOpt);
    presets.forEach((item) => {
      const opt = document.createElement('option');
      opt.value = String(item.value || '');
      opt.textContent = isZh ? (item.label_zh || item.value) : (item.label_en || item.value);
      serverSelect.appendChild(opt);
    });
    const customOpt = document.createElement('option');
    customOpt.value = '__custom__';
    customOpt.textContent = labels.remoteServerCustom;
    serverSelect.appendChild(customOpt);
    serverSelect.value = draft.ssh_server_custom
      ? '__custom__'
      : (presets.some((p) => p.value === draft.ssh_server) ? draft.ssh_server : '');
    serverSelect.addEventListener('change', () => {
      if (serverSelect.value === '__custom__') {
        draft.ssh_server_custom = true;
      } else {
        draft.ssh_server = serverSelect.value;
        draft.ssh_server_custom = false;
      }
      remoteDraftDirty = true;
      renderModalContent();
    });
    serverField.appendChild(serverSelect);
    if (draft.ssh_server_custom) {
      const customInp = document.createElement('input');
      customInp.type = 'text';
      customInp.className = 'aogs-q-search aogs-remote-input aogs-remote-custom-input';
      customInp.value = draft.ssh_server;
      customInp.placeholder = labels.remoteServerPlaceholder;
      customInp.addEventListener('input', () => {
        draft.ssh_server = customInp.value;
        remoteDraftDirty = true;
      });
      serverField.appendChild(customInp);
    }

    form.appendChild(serverField);
    form.appendChild(makeField(labels.remoteUserLabel, draft.ssh_user, labels.remoteUserPlaceholder, (v) => { draft.ssh_user = v; }));
    form.appendChild(makeField(labels.remoteExeLabel, draft.ssh_executable, labels.remoteExePlaceholder, (v) => { draft.ssh_executable = v; }));
    form.appendChild(makeField(labels.remotePwdLabel, draft.password, labels.remotePwdPlaceholder, (v) => { draft.password = v; }, pwdPill, 'password'));
    cfgCard.appendChild(form);
    cfgCard.appendChild(el('div', 'aogs-q-muted', labels.remotePwdHint));

    const saveRow = el('div', 'aogs-remote-save-row');
    const saveBtn = el('button', 'aogs-q-primary-btn', labels.remoteSaveBtn);
    saveBtn.type = 'button';
    saveBtn.disabled = remoteBusy;
    saveBtn.addEventListener('click', () => {
      const payload = {
        enable_remote_access: !!draft.enable_remote_access,
        ssh_server: draft.ssh_server,
        ssh_user: draft.ssh_user,
        ssh_executable: draft.ssh_executable,
      };
      if (draft.password) payload.password = draft.password;
      postRemoteAction(
        '/api/aogs/remote-access/config',
        payload,
        draft.password ? labels.remoteSavedRestart : labels.remoteSaved,
        true,
      );
    });
    saveRow.appendChild(saveBtn);
    if (remoteErrorMsg) {
      saveRow.appendChild(el('span', 'aogs-remote-msg-error', remoteErrorMsg));
    } else if (remoteStatusMsg) {
      saveRow.appendChild(el('span', 'aogs-remote-msg-ok', remoteStatusMsg));
    }
    cfgCard.appendChild(saveRow);
    wrap.appendChild(cfgCard);
    body.appendChild(wrap);
  }

  function renderSidebar() {
    const scheduler = document.querySelector('[data-slot="scheduler"]');
    if (!scheduler || !latestData) return;

    const grid = scheduler.querySelector(':scope > .grid');
    const existing = scheduler.querySelector(':scope > .aogs-q-box');
    const nextBox = buildSidebarBox(latestData);
    if (existing) {
      existing.replaceWith(nextBox);
    } else if (grid) {
      grid.insertAdjacentElement('afterend', nextBox);
    } else {
      scheduler.appendChild(nextBox);
    }
    scheduler.classList.add('aogs-q-enhanced');
  }

  function enhanceOverviewProgress() {
    const progress = document.querySelector('[data-slot="progress"]');
    if (!progress || progress.dataset.aogsQBound === '1') return;
    progress.dataset.aogsQBound = '1';
    progress.classList.add('aogs-progress-clickable');
    const labels = getLabels(detectLang());
    const hint = el('span', 'aogs-progress-hint', labels.more);
    progress.appendChild(hint);
    progress.addEventListener('click', () => {
      openModal();
    });
  }

  function matchesFilter(item, query) {
    if (activeGame !== 'all' && item.game !== activeGame) return false;
    if (!query) return true;
    const q = query.toLowerCase();
    return (
      (item.name || '').toLowerCase().includes(q) ||
      (item.game_name || '').toLowerCase().includes(q) ||
      (item.key || '').toLowerCase().includes(q)
    );
  }

  function buildTaskItemEl(item, kind, idx, labels) {
    const btn = el('button', kind === 'running' ? 'aogs-q-item aogs-q-item-run' : 'aogs-q-item');
    btn.type = 'button';
    btn.title = labels.jumpHint;

    if (kind === 'running') {
      btn.appendChild(el('span', 'aogs-q-dot'));
    } else if (kind === 'pending') {
      btn.appendChild(el('span', 'aogs-q-idx', `#${idx + 1}`));
    } else {
      btn.appendChild(el('span', 'aogs-q-idx', `${idx + 1}`));
    }

    if (item.game_name) {
      const tag = el('span', 'aogs-q-game-tag', item.game_name);
      tag.dataset.game = item.game || 'alas';
      btn.appendChild(tag);
    }

    btn.appendChild(el('span', 'aogs-q-item-name', item.name));

    const right = el('span', 'aogs-q-item-right');
    if (kind === 'running') {
      right.appendChild(el('span', 'aogs-q-pill aogs-q-pill-run', labels.runFull));
    } else if (kind === 'pending') {
      right.appendChild(el('span', 'aogs-q-pill aogs-q-pill-pending', labels.immediate));
    } else {
      const { abs, rel } = formatTimeFull(item.next_run, labels);
      right.appendChild(el('span', '', abs));
      if (rel) right.appendChild(el('span', 'aogs-q-rel', rel));
    }
    btn.appendChild(right);

    btn.addEventListener('click', () => jumpToTask(item));
    return btn;
  }

  function switchModalTab(tab) {
    activeModalTab = tab;
    if (tab === 'serial') loadSerialQueue();
    if (tab === 'remote') loadRemoteStatus(false);
    if (tab === 'tools') {
      loadToolStatus(false);
    }
    renderModalContent();
  }

  async function triggerGameRunNow(gameNs, gameLabel) {
    const cfg = parseConfigName();
    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);
    if (!cfg || !gameNs || runGamePending) return;
    runGamePending = true;
    runGameStatus = labels.runGameRunning;
    renderModalContent();
    try {
      const res = await aogsFetch('/api/aogs/game/run-now', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ config: cfg, game: gameNs, start: true }),
      });
      const data = await res.json().catch(() => ({}));
      if (cfg !== parseConfigName()) return;
      if (!res.ok || !data.ok) throw new Error(data.error || `HTTP ${res.status}`);
      const count = Array.isArray(data.triggered) ? data.triggered.length : 0;
      runGameStatus = labels.runGameTriggered(count, !!data.worker_started);
      fetchQueue(true);
    } catch (err) {
      if (cfg !== parseConfigName()) return;
      runGameStatus = `${labels.saveFailed}${err && err.message ? err.message : err}`;
    } finally {
      if (cfg === parseConfigName()) {
        runGamePending = false;
        renderModalContent();
      }
    }
  }

  function syncSerialDraftFromData(data, force) {
    const st = (data && data.status) || {};
    const cfg = st.config || {};
    const ordered = Array.isArray(data && data.ordered_instances)
      ? data.ordered_instances.slice()
      : (Array.isArray(cfg.order) ? cfg.order.slice() : []);
    if (!serialDraft || force || !serialDraftDirty) {
      serialDraft = {
        enabled: !!cfg.enabled,
        close_emulator_on_manual_stop: !!cfg.close_emulator_on_manual_stop,
        max_emulators: Number(cfg.max_emulators || 1),
        order: ordered,
        members: Array.isArray(cfg.members) ? cfg.members.slice() : null,
      };
      if (force) serialDraftDirty = false;
    }
  }

  function applySerialPayload(data, options) {
    const opts = options || {};
    const fetchedAt = typeof opts.fetchedAt === 'number' ? opts.fetchedAt : Date.now();
    if (fetchedAt < serialDataAt) return;
    serialData = data;
    serialDataAt = fetchedAt;
    syncSerialDraftFromData(data, !!opts.forceDraft);
    renderHeaderSerialButton();
    if (modalOpen && activeModalTab === 'serial') renderModalContent();
  }

  async function loadSerialQueue(silent) {
    if (serialLoading) return;
    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);
    const reqStartedAt = Date.now();
    serialLoading = true;
    if (!silent) {
      serialStatusMsg = '';
      if (modalOpen && activeModalTab === 'serial') renderModalContent();
    }
    try {
      const res = await aogsFetch(`/api/aogs/serial-queue?lang=${encodeURIComponent(lang)}`, {
        credentials: 'same-origin',
        cache: 'no-store',
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.ok) throw new Error(data.error || `HTTP ${res.status}`);
      applySerialPayload(data, { forceDraft: false, fetchedAt: reqStartedAt });
    } catch (err) {
      if (!silent) {
        serialStatusMsg = `${labels.loadFailed}${err && err.message ? err.message : err}`;
      }
    } finally {
      serialLoading = false;
      if (modalOpen && activeModalTab === 'serial' && !silent) renderModalContent();
    }
  }

  async function postSerialAction(url, bodyObj, successMsg, options) {
    const opts = options || {};
    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);
    serialBusy = true;
    serialStatusMsg = '';
    if (modalOpen && activeModalTab === 'serial') renderModalContent();
    try {
      const payload = Object.assign({ lang }, bodyObj || {});
      const res = await aogsFetch(url, {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.ok) throw new Error(data.error || `HTTP ${res.status}`);
      const msg = typeof successMsg === 'function' ? successMsg(data) : (successMsg || '');
      serialStatusMsg = msg;
      applySerialPayload(data, { forceDraft: opts.forceDraft !== false });
      if (parseConfigName()) fetchQueue(true);
    } catch (err) {
      serialStatusMsg = `${labels.saveFailed}${err && err.message ? err.message : err}`;
    } finally {
      serialBusy = false;
      if (modalOpen && activeModalTab === 'serial') renderModalContent();
    }
  }

  async function loadResonanceStatus(force) {
    const cfg = parseConfigName();
    if (!cfg) return;
    if (toolsLoading && resonanceInFlightCfg === cfg && !force) return;
    const now = Date.now();
    if (!force && toolsData && toolsData.config === cfg && now - lastResonanceFetchAt < 5000) return;
    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);
    const reqSeq = ++resonanceReqSeq;
    toolsLoading = true;
    resonanceInFlightCfg = cfg;
    lastResonanceFetchAt = now;
    if (force) {
      toolsStatusMsg = '';
      renderOverviewResonanceStatus();
      renderInlinePrisonPanels();
      renderInlineTradePanels();
      renderInlineMaterialPlannerPanel();
      renderInlineDispatchPanel();
      renderInlineWinterTowerPanel();
    }
    try {
      const res = await aogsFetch(`/api/aogs/resonance-status?config=${encodeURIComponent(cfg)}`, {
        credentials: 'same-origin',
        cache: 'no-store',
      });
      const data = await res.json().catch(() => ({}));
      if (reqSeq !== resonanceReqSeq || cfg !== parseConfigName()) return;
      if (!res.ok || !data.ok) {
        if (res.status === 401) {
          authExpired = true;
          const err = new Error(labels.authExpired);
          err._authExpired = true;
          throw err;
        }
        throw new Error(data.error || `HTTP ${res.status}`);
      }
      if (data.config && data.config !== cfg) return;
      toolsData = data.config ? data : Object.assign({ config: cfg }, data);
      toolsStatusMsg = '';
    } catch (err) {
      if (reqSeq !== resonanceReqSeq || cfg !== parseConfigName()) return;
      if (force || !toolsData || toolsData.config !== cfg) {
        toolsStatusMsg = err && err._authExpired
          ? err.message
          : `${labels.loadFailed}${err && err.message ? err.message : err}`;
      }
    } finally {
      if (reqSeq === resonanceReqSeq) {
        toolsLoading = false;
        resonanceInFlightCfg = '';
        renderOverviewResonanceStatus();
        renderInlinePrisonPanels();
        renderInlineTradePanels();
        renderInlineMaterialPlannerPanel();
        renderInlineDispatchPanel();
        renderInlineWinterTowerPanel();
        if (modalOpen && activeModalTab === 'tools') renderModalContent();
      }
    }
  }

  function getSerialStateLabel(queueState, labels) {
    switch (queueState) {
      case 'holding': return labels.serialStateHolding;
      case 'closing': return labels.serialStateClosing;
      case 'waiting': return labels.serialStateWaiting;
      case 'halted_waiting': return labels.serialStateHaltedWaiting;
      case 'running': return labels.serialStateRunning;
      case 'failed': return labels.serialStateFailed;
      case 'error': return labels.serialStateError;
      default: return labels.serialStateIdle;
    }
  }

  function renderSerialPanel(body, labels) {
    const wrap = el('div', 'aogs-q-panel');

    if (serialLoading && !serialData) {
      wrap.appendChild(el('div', 'aogs-q-modal-empty', labels.loading));
      body.appendChild(wrap);
      return;
    }

    const st = (serialData && serialData.status) || {};
    const cfg = st.config || {};
    const ordered = Array.isArray(serialData && serialData.ordered_instances)
      ? serialData.ordered_instances.slice()
      : (Array.isArray(serialData && serialData.instances) ? serialData.instances.slice() : []);
    const rows = Array.isArray(serialData && serialData.rows) ? serialData.rows : [];
    if (!serialDraft) syncSerialDraftFromData(serialData, true);
    const draft = serialDraft;

    if (st.halted) {
      const alertCard = el('div', 'aogs-q-alert-card');
      const info = el('div', 'aogs-q-alert-info');
      info.appendChild(el('div', 'aogs-q-alert-title', `${labels.serialHaltedTitle}${st.halt_instance ? ` · ${st.halt_instance}` : ''}`));
      if (st.halt_reason) info.appendChild(el('div', 'aogs-q-alert-reason', st.halt_reason));
      alertCard.appendChild(info);
      const resumeBtn = el('button', 'aogs-q-primary-btn', labels.serialResumeBtn);
      resumeBtn.type = 'button';
      resumeBtn.disabled = serialBusy;
      resumeBtn.addEventListener('click', () => postSerialAction('/api/aogs/serial-queue/resume', {}, ''));
      alertCard.appendChild(resumeBtn);
      wrap.appendChild(alertCard);
    }

    const cfgCard = el('div', 'aogs-q-card');
    const enabledRow = el('label', 'aogs-q-check-row');
    const enabledCb = document.createElement('input');
    enabledCb.type = 'checkbox';
    enabledCb.checked = !!draft.enabled;
    enabledCb.addEventListener('change', () => {
      draft.enabled = enabledCb.checked;
      serialDraftDirty = true;
    });
    enabledRow.appendChild(enabledCb);
    enabledRow.appendChild(el('span', 'aogs-q-card-subhead', labels.serialEnabled));
    cfgCard.appendChild(enabledRow);

    const maxRow = el('div', 'aogs-sq-setting-row');
    maxRow.appendChild(el('span', 'aogs-sq-setting-label', labels.serialMaxEmulators));
    const maxPills = el('div', 'aogs-sq-pills');
    const numInput = document.createElement('input');
    numInput.type = 'number';
    numInput.min = '1';
    numInput.step = '1';
    numInput.className = 'aogs-q-num-input';
    numInput.value = String(draft.max_emulators || 1);
    const maxBtns = [];
    const syncMaxPills = () => {
      const cur = Number(draft.max_emulators || 1);
      maxBtns.forEach(({ n, b }) => b.classList.toggle('active', cur === n));
      numInput.value = String(cur);
    };
    [1, 2, 3, 4].forEach((n) => {
      const pb = el('button', 'aogs-sq-pill' + (Number(draft.max_emulators || 1) === n ? ' active' : ''), String(n));
      pb.type = 'button';
      pb.addEventListener('click', () => {
        draft.max_emulators = n;
        serialDraftDirty = true;
        syncMaxPills();
      });
      maxBtns.push({ n, b: pb });
      maxPills.appendChild(pb);
    });
    numInput.addEventListener('input', () => {
      const parsed = parseInt(numInput.value, 10);
      draft.max_emulators = Number.isFinite(parsed) && parsed >= 1 ? parsed : 1;
      serialDraftDirty = true;
      maxBtns.forEach(({ n, b }) => b.classList.toggle('active', draft.max_emulators === n));
    });
    maxPills.appendChild(numInput);
    maxRow.appendChild(maxPills);
    cfgCard.appendChild(maxRow);

    const manualRow = el('div', 'aogs-sq-setting-row');
    manualRow.appendChild(el('span', 'aogs-sq-setting-label', labels.serialCloseOnManual));
    const manualPills = el('div', 'aogs-sq-pills');
    const keepBtn = el('button', 'aogs-sq-pill' + (!draft.close_emulator_on_manual_stop ? ' active' : ''), labels.serialManualKeep);
    keepBtn.type = 'button';
    const closeBtn = el('button', 'aogs-sq-pill' + (draft.close_emulator_on_manual_stop ? ' active' : ''), labels.serialManualClose);
    closeBtn.type = 'button';
    const setManual = (val) => {
      draft.close_emulator_on_manual_stop = val;
      serialDraftDirty = true;
      keepBtn.classList.toggle('active', !val);
      closeBtn.classList.toggle('active', val);
    };
    keepBtn.addEventListener('click', () => setManual(false));
    closeBtn.addEventListener('click', () => setManual(true));
    manualPills.appendChild(keepBtn);
    manualPills.appendChild(closeBtn);
    manualRow.appendChild(manualPills);
    cfgCard.appendChild(manualRow);

    const cfgFooter = el('div', 'aogs-q-panel-actions');
    const saveBtn = el('button', 'aogs-q-primary-btn', labels.serialSaveBtn);
    saveBtn.type = 'button';
    saveBtn.disabled = serialBusy;
    saveBtn.addEventListener('click', () => {
      const orderToSave = (draft.order && draft.order.length ? draft.order : ordered).slice();
      postSerialAction('/api/aogs/serial-queue/config', {
        enabled: !!draft.enabled,
        close_emulator_on_manual_stop: !!draft.close_emulator_on_manual_stop,
        max_emulators: Math.max(1, parseInt(String(draft.max_emulators || 1), 10) || 1),
        order: orderToSave,
        members: Array.isArray(draft.members) ? draft.members.slice() : null,
      }, labels.serialSaved, { forceDraft: true });
    });
    cfgFooter.appendChild(saveBtn);
    cfgCard.appendChild(cfgFooter);
    wrap.appendChild(cfgCard);

    const batchRow = el('div', 'aogs-q-panel-actions aogs-sq-batch-row');
    const startAllBtn = el('button', 'aogs-q-action-btn aogs-sq-btn-success', cfg.enabled ? labels.serialStartSelected : labels.serialStartAll);
    startAllBtn.type = 'button';
    startAllBtn.disabled = serialBusy;
    startAllBtn.addEventListener('click', () => {
      postSerialAction(
        '/api/aogs/serial-queue/start',
        { all: true },
        (d) => labels.serialStartedMsg(Array.isArray(d.started) ? d.started.length : 0),
        { forceDraft: false },
      );
    });
    const stopAllBtn = el('button', 'aogs-q-action-btn aogs-sq-btn-danger', cfg.enabled ? labels.serialStopSelected : labels.serialStopAll);
    stopAllBtn.type = 'button';
    stopAllBtn.disabled = serialBusy;
    stopAllBtn.addEventListener('click', () => {
      postSerialAction(
        '/api/aogs/serial-queue/stop',
        { all: true },
        (d) => labels.serialStoppedMsg(Array.isArray(d.stopped) ? d.stopped.length : 0),
        { forceDraft: false },
      );
    });
    const refreshBtn = el('button', 'aogs-q-action-btn', labels.refreshBtn);
    refreshBtn.type = 'button';
    refreshBtn.disabled = serialLoading;
    refreshBtn.addEventListener('click', () => loadSerialQueue(false));
    batchRow.appendChild(startAllBtn);
    batchRow.appendChild(stopAllBtn);
    batchRow.appendChild(refreshBtn);
    if (serialStatusMsg) {
      batchRow.appendChild(el('span', 'aogs-q-status-note', serialStatusMsg));
    }
    wrap.appendChild(batchRow);

    const tableCard = el('div', 'aogs-q-card aogs-sq-table-wrap');
    if (!rows.length) {
      tableCard.appendChild(el('div', 'aogs-q-muted', labels.serialNoInstances));
    } else {
      const curOrder = rows.map((r) => r.name);
      const saveTableOrderMembers = (nextOrder, nextMembers) => {
        postSerialAction(
          '/api/aogs/serial-queue/config',
          { order: nextOrder, members: nextMembers },
          labels.serialSaved,
          { forceDraft: true },
        );
      };

      const isManageAll = cfg.members === null || cfg.members === undefined;
      const managedCount = rows.filter((r) => r.is_member).length;
      const isNoneSelected = !isManageAll && managedCount === 0;
      const scopeBar = el('div', 'aogs-sq-scope-bar');
      const scopeText = isManageAll
        ? labels.serialScopeAll
        : (isNoneSelected ? labels.serialScopeNone : labels.serialScopePartial(managedCount, rows.length));
      scopeBar.appendChild(el('span', 'aogs-sq-scope-text', scopeText));
      const scopeActions = el('div', 'aogs-sq-scope-actions');
      const manageAllBtn = el('button', 'aogs-sq-pill' + (isManageAll ? ' active' : ''), labels.serialManageAllBtn);
      manageAllBtn.type = 'button';
      manageAllBtn.disabled = serialBusy || isManageAll;
      manageAllBtn.addEventListener('click', () => saveTableOrderMembers(curOrder, null));
      const clearMembersBtn = el('button', 'aogs-sq-pill' + (isNoneSelected ? ' active' : ''), labels.serialClearMembersBtn);
      clearMembersBtn.type = 'button';
      clearMembersBtn.disabled = serialBusy || isNoneSelected;
      clearMembersBtn.addEventListener('click', () => saveTableOrderMembers(curOrder, []));
      scopeActions.appendChild(manageAllBtn);
      scopeActions.appendChild(clearMembersBtn);
      scopeBar.appendChild(scopeActions);
      tableCard.appendChild(scopeBar);

      const table = el('table', 'aogs-sq-table');
      const thead = document.createElement('thead');
      const headTr = document.createElement('tr');
      [
        labels.serialColIndex,
        labels.serialColName,
        labels.serialColMember,
        labels.serialColState,
        labels.serialColTask,
        labels.serialColAction,
      ].forEach((h) => headTr.appendChild(el('th', '', h)));
      thead.appendChild(headTr);
      table.appendChild(thead);

      const tbody = document.createElement('tbody');

      rows.forEach((row, idx) => {
        const tr = document.createElement('tr');
        tr.appendChild(el('td', 'aogs-sq-col-idx', String(idx + 1)));
        tr.appendChild(el('td', 'aogs-sq-col-name', row.name));

        const memberTd = el('td', 'aogs-sq-col-member');
        const memberBtn = el(
          'button',
          'aogs-sq-member-btn' + (row.is_member ? ' active' : ''),
          row.is_member ? labels.serialMemberOn : labels.serialMemberOff,
        );
        memberBtn.type = 'button';
        memberBtn.disabled = serialBusy;
        memberBtn.addEventListener('click', () => {
          const currentSet = new Set(rows.filter((r) => r.is_member).map((r) => r.name));
          if (currentSet.has(row.name)) currentSet.delete(row.name);
          else currentSet.add(row.name);
          const nextMembers = curOrder.filter((n) => currentSet.has(n));
          saveTableOrderMembers(curOrder, nextMembers);
        });
        memberTd.appendChild(memberBtn);
        tr.appendChild(memberTd);

        const stateTd = el('td', 'aogs-sq-col-state');
        const badge = el('span', `aogs-sq-state-badge`, getSerialStateLabel(row.queue_state, labels));
        badge.dataset.state = row.queue_state || 'idle';
        stateTd.appendChild(badge);
        if (row.queue_state === 'failed') {
          if (row.failure_reason) {
            stateTd.appendChild(el('div', 'aogs-sq-fail-reason', row.failure_reason));
          }
          const clrBtn = el('button', 'aogs-q-mini-btn aogs-sq-clr-btn', labels.serialClearFailBtn);
          clrBtn.type = 'button';
          clrBtn.disabled = serialBusy;
          clrBtn.addEventListener('click', () => {
            postSerialAction('/api/aogs/serial-queue/clear-failure', { instance: row.name }, '', { forceDraft: false });
          });
          stateTd.appendChild(clrBtn);
        }
        tr.appendChild(stateTd);

        tr.appendChild(el('td', 'aogs-sq-col-task', row.task_name || '-'));

        const actTd = el('td', 'aogs-sq-col-action');
        const actWrap = el('div', 'aogs-sq-row-actions');
        const upBtn = el('button', 'aogs-q-mini-btn', '↑');
        upBtn.type = 'button';
        upBtn.disabled = serialBusy || idx === 0;
        upBtn.addEventListener('click', () => {
          const nextOrder = curOrder.slice();
          [nextOrder[idx - 1], nextOrder[idx]] = [nextOrder[idx], nextOrder[idx - 1]];
          saveTableOrderMembers(nextOrder, Array.isArray(cfg.members) ? cfg.members.slice() : null);
        });
        const downBtn = el('button', 'aogs-q-mini-btn', '↓');
        downBtn.type = 'button';
        downBtn.disabled = serialBusy || idx === rows.length - 1;
        downBtn.addEventListener('click', () => {
          const nextOrder = curOrder.slice();
          [nextOrder[idx], nextOrder[idx + 1]] = [nextOrder[idx + 1], nextOrder[idx]];
          saveTableOrderMembers(nextOrder, Array.isArray(cfg.members) ? cfg.members.slice() : null);
        });
        const runBtn = el(
          'button',
          row.alive ? 'aogs-q-mini-btn aogs-sq-btn-danger' : 'aogs-q-mini-btn aogs-sq-btn-success',
          row.alive ? labels.serialBtnStop : labels.serialBtnStart,
        );
        runBtn.type = 'button';
        runBtn.disabled = serialBusy;
        runBtn.addEventListener('click', () => {
          if (row.alive) {
            postSerialAction('/api/aogs/serial-queue/stop', { instance: row.name }, '', { forceDraft: false });
          } else {
            postSerialAction('/api/aogs/serial-queue/start', { instance: row.name }, '', { forceDraft: false });
          }
        });
        actWrap.appendChild(upBtn);
        actWrap.appendChild(downBtn);
        actWrap.appendChild(runBtn);
        actTd.appendChild(actWrap);
        tr.appendChild(actTd);

        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      tableCard.appendChild(table);
    }
    wrap.appendChild(tableCard);
    body.appendChild(wrap);
  }

  const INLINE_TOOL_CARDS = [
    { cardKey: 'card-Starsavior2-Starsavior2', toolKey: 'Starsavior2' },
  ];

  function openConfigOverview() {
    closeModal();
    const sched = document.querySelector('[data-slot="scheduler"]');
    if (sched) sched.click();
  }

  function findCrosscoreAccordionItem() {
    const navRoot = document.querySelector('nav[aria-label="Configuration Navigation"]');
    if (!navRoot) return null;
    const icon = navRoot.querySelector('[data-slot="accordion-trigger"] .aogs-icon[data-game="crosscore"]');
    if (icon) {
      const item = icon.closest('[data-slot="accordion-item"]');
      if (item) return item;
    }
    const triggers = Array.from(navRoot.querySelectorAll('[data-slot="accordion-trigger"]'));
    const trig = triggers.find((tr) => {
      const txt = (tr.textContent || '').trim();
      return txt.includes('交错战线') || txt.toLowerCase().includes('cross core');
    });
    return trig ? trig.closest('[data-slot="accordion-item"]') : null;
  }

  function scrollToStandaloneTool(wrap) {
    if (!wrap) return;
    try {
      wrap.scrollIntoView({ behavior: 'smooth', block: 'start' });
    } catch {
      wrap.scrollIntoView(true);
    }
    const card = wrap.querySelector('.aogs-tool-standalone-card') || wrap;
    card.classList.remove('aogs-tool-highlight');
    void card.offsetWidth;
    card.classList.add('aogs-tool-highlight');
    setTimeout(() => {
      card.classList.remove('aogs-tool-highlight');
    }, 1600);
  }

  function navigateToCrosscoreTool() {
    if (modalOpen) closeModal();
    const existingWrap = document.querySelector('.aogs-tool-standalone-wrap[data-tool="CrosscoreStory"]');
    if (existingWrap) {
      scrollToStandaloneTool(existingWrap);
      return;
    }
    pendingScrollTool = 'CrosscoreStory';
    const item = findCrosscoreAccordionItem();
    if (!item) return;
    const trig = item.querySelector('[data-slot="accordion-trigger"]');
    const clickFirstNativeTask = () => {
      const btns = Array.from(item.querySelectorAll('[data-slot="button"]')).filter((b) => b !== trig);
      if (btns.length > 0) {
        btns[0].click();
        return true;
      }
      return false;
    };
    if (trig && trig.getAttribute('aria-expanded') !== 'true') {
      trig.click();
      let done = false;
      [60, 150, 300].forEach((delay) => {
        setTimeout(() => {
          if (!done) done = clickFirstNativeTask();
        }, delay);
      });
      return;
    }
    clickFirstNativeTask();
  }

  function getToolEntry(toolKey, cfg, lang) {
    const labels = getLabels(lang);
    const list = toolStatusData && Array.isArray(toolStatusData.tools) ? toolStatusData.tools : [];
    const found = list.find((item) => item.key === toolKey);
    if (found) return found;
    const pyCmd = (toolStatusData && toolStatusData.python_cmd) || (toolsData && toolsData.python_cmd) || '.\\.venv\\Scripts\\python.exe';
    const cfgArg = cfg && /\s/.test(cfg) ? `"${cfg}"` : (cfg || 'aogs');
    return {
      key: toolKey,
      name: toolKey === 'Starsavior2'
        ? (lang === 'en-US' ? 'Star Savior · Reroll' : '星之救援者 · 刷初始')
        : (lang === 'en-US' ? 'Cross Core · Skip Story' : '交错战线 · 跳过剧情'),
      desc: '',
      running: !!(latestData && latestData.active_tool === toolKey),
      nav: toolKey === 'Starsavior2' ? 'starsavior' : 'crosscore',
      card: toolKey === 'Starsavior2' ? 'card-Starsavior2-Starsavior2' : 'card-CrosscoreMain-CrosscoreMain',
      cli: `${pyCmd} -m dev_tools.run_tool ${toolKey} --config ${cfgArg}`,
      placeholder: labels.toolsIdlePill,
    };
  }

  async function loadToolStatus(silent) {
    const cfg = parseConfigName();
    if (!cfg) return;
    if (toolStatusLoading && toolStatusInFlightCfg === cfg) return;
    const now = Date.now();
    if (silent && toolStatusData && toolStatusData.config === cfg && now - lastToolFetchAt < 1000) return;
    const lang = (latestData && latestData.lang) || detectLang();
    const reqSeq = ++toolStatusReqSeq;
    toolStatusLoading = true;
    toolStatusInFlightCfg = cfg;
    lastToolFetchAt = now;
    try {
      const res = await aogsFetch(
        `/api/aogs/tool/status?config=${encodeURIComponent(cfg)}&lang=${encodeURIComponent(lang)}`,
        { credentials: 'same-origin', cache: 'no-store' },
      );
      const data = await res.json().catch(() => ({}));
      if (reqSeq !== toolStatusReqSeq || cfg !== parseConfigName()) return;
      if (!res.ok || !data.ok) return;
      if (data.config && data.config !== cfg) return;
      toolStatusData = data;
      renderInlineToolBars();
      renderCrosscoreToolCard();
      if (modalOpen && activeModalTab === 'tools') renderModalContent();
    } catch {
      // Keep UI usable when backend is temporarily unreachable.
    } finally {
      if (reqSeq === toolStatusReqSeq) {
        toolStatusLoading = false;
        toolStatusInFlightCfg = '';
      }
    }
  }

  async function startStandaloneTool(toolKey) {
    const cfg = parseConfigName();
    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);
    if (!cfg || !toolKey || toolActionPending) return;
    const reqSeq = ++toolStatusReqSeq;
    toolActionPending = true;
    toolActionMsg = labels.toolsStarting;
    renderInlineToolBars();
    renderCrosscoreToolCard();
    if (modalOpen && activeModalTab === 'tools') renderModalContent();
    try {
      const res = await aogsFetch('/api/aogs/tool/start', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ config: cfg, tool: toolKey, lang }),
      });
      const data = await res.json().catch(() => ({}));
      if (reqSeq !== toolStatusReqSeq || cfg !== parseConfigName()) return;
      if (!res.ok || !data.ok) throw new Error(data.error || `HTTP ${res.status}`);
      toolStatusData = data;
      const entry = getToolEntry(toolKey, cfg, lang);
      toolActionMsg = labels.toolsStartedMsg(entry.name || toolKey);
      fetchQueue(true);
    } catch (err) {
      if (reqSeq !== toolStatusReqSeq || cfg !== parseConfigName()) return;
      toolActionMsg = `${labels.saveFailed}${err && err.message ? err.message : err}`;
    } finally {
      if (reqSeq === toolStatusReqSeq && cfg === parseConfigName()) {
        toolActionPending = false;
        renderInlineToolBars();
        renderCrosscoreToolCard();
        if (modalOpen && activeModalTab === 'tools') renderModalContent();
      }
    }
  }

  async function stopStandaloneTool(toolKey) {
    const cfg = parseConfigName();
    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);
    if (!cfg || toolActionPending) return;
    const reqSeq = ++toolStatusReqSeq;
    toolActionPending = true;
    toolActionMsg = labels.toolsStopping;
    renderInlineToolBars();
    renderCrosscoreToolCard();
    if (modalOpen && activeModalTab === 'tools') renderModalContent();
    try {
      const res = await aogsFetch('/api/aogs/tool/stop', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ config: cfg, tool: toolKey || '', lang }),
      });
      const data = await res.json().catch(() => ({}));
      if (reqSeq !== toolStatusReqSeq || cfg !== parseConfigName()) return;
      if (!res.ok || !data.ok) throw new Error(data.error || `HTTP ${res.status}`);
      toolStatusData = data;
      const entry = getToolEntry(toolKey, cfg, lang);
      toolActionMsg = labels.toolsStoppedMsg(entry.name || toolKey);
      fetchQueue(true);
    } catch (err) {
      if (reqSeq !== toolStatusReqSeq || cfg !== parseConfigName()) return;
      toolActionMsg = `${labels.saveFailed}${err && err.message ? err.message : err}`;
    } finally {
      if (reqSeq === toolStatusReqSeq && cfg === parseConfigName()) {
        toolActionPending = false;
        renderInlineToolBars();
        renderCrosscoreToolCard();
        if (modalOpen && activeModalTab === 'tools') renderModalContent();
      }
    }
  }

  function renderInlineToolBars() {
    const cfg = parseConfigName();
    if (!cfg) return;
    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);
    let anyVisible = false;

    for (const spec of INLINE_TOOL_CARDS) {
      const host = document.querySelector(`[data-group-key="${spec.cardKey}"]`);
      if (!host) continue;
      anyVisible = true;
      const entry = getToolEntry(spec.toolKey, cfg, lang);
      const isRunning = !!entry.running;
      const activeOther = !!(toolStatusData && toolStatusData.active_tool && toolStatusData.active_tool !== spec.toolKey);
      const schedulerBusy = !!(toolStatusData && toolStatusData.scheduler_busy);

      let bar = host.querySelector(`:scope > .aogs-tool-inline-bar[data-tool="${spec.toolKey}"]`);
      if (!bar) {
        bar = el('div', 'aogs-tool-inline-bar');
        bar.dataset.tool = spec.toolKey;
        host.insertBefore(bar, host.firstChild);
      }

      const sig = `${cfg}|${lang}|${isRunning ? 1 : 0}|${schedulerBusy ? 1 : 0}|${activeOther ? 1 : 0}|${toolActionPending ? 1 : 0}|${toolActionMsg}`;
      if (bar.dataset.sig === sig) continue;
      bar.dataset.sig = sig;
      bar.innerHTML = '';

      const head = el('div', 'aogs-tool-inline-head');
      head.appendChild(el('span', 'aogs-tool-badge', labels.toolsStandaloneBadge));
      head.appendChild(el('span', 'aogs-tool-inline-title', entry.name));
      const pill = el(
        'span',
        'aogs-q-pill ' + (isRunning ? 'aogs-q-pill-run' : 'aogs-q-pill-waiting'),
        isRunning ? labels.toolsRunningPill : labels.toolsIdlePill,
      );
      head.appendChild(pill);
      bar.appendChild(head);

      const actions = el('div', 'aogs-tool-inline-actions');
      const actionBtn = el(
        'button',
        isRunning ? 'aogs-q-action-btn aogs-sq-btn-danger' : 'aogs-q-primary-btn',
        isRunning ? labels.toolsStopBtn : labels.toolsStartBtn,
      );
      actionBtn.type = 'button';
      actionBtn.disabled = toolActionPending || (!isRunning && (schedulerBusy || activeOther));
      actionBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        if (isRunning) stopStandaloneTool(spec.toolKey);
        else startStandaloneTool(spec.toolKey);
      });
      actions.appendChild(actionBtn);

      const logBtn = el('button', 'aogs-q-action-btn', labels.toolsViewLogBtn);
      logBtn.type = 'button';
      logBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        openConfigOverview();
      });
      actions.appendChild(logBtn);

      if (toolActionMsg) {
        actions.appendChild(el('span', 'aogs-q-status-note', toolActionMsg));
      } else if (!isRunning && schedulerBusy) {
        actions.appendChild(el('span', 'aogs-q-muted', labels.toolsSchedulerBusy));
      }
      bar.appendChild(actions);
    }

    if (anyVisible && (!toolStatusData || toolStatusData.config !== cfg)) {
      loadToolStatus(true);
    }
  }

  function renderCrosscoreToolCard() {
    const cfg = parseConfigName();
    const ccCards = document.querySelectorAll('[data-group-key^="card-Crosscore"]');
    if (!cfg || ccCards.length === 0) {
      document.querySelectorAll('.aogs-tool-standalone-wrap[data-tool="CrosscoreStory"]').forEach((n) => n.remove());
      return;
    }
    const container = ccCards[0].parentElement;
    if (!container) return;

    const sampleCard = ccCards[0].querySelector('[data-slot="card"]');
    let widthClass = 'max-w-180';
    if (sampleCard) {
      if (sampleCard.classList.contains('max-w-240')) widthClass = 'max-w-240';
      else if (sampleCard.classList.contains('w-3/5')) widthClass = 'w-3/5';
      else if (sampleCard.classList.contains('max-w-180')) widthClass = 'max-w-180';
    }

    let wrap = container.querySelector(':scope > .aogs-tool-standalone-wrap[data-tool="CrosscoreStory"]');
    if (!wrap) {
      wrap = el('div', 'scroll-mt-6 aogs-tool-standalone-wrap');
      wrap.dataset.tool = 'CrosscoreStory';
      container.appendChild(wrap);
    } else if (wrap.nextElementSibling !== null) {
      container.appendChild(wrap);
    }
    document.querySelectorAll('.aogs-tool-standalone-wrap[data-tool="CrosscoreStory"]').forEach((n) => {
      if (n !== wrap) n.remove();
    });

    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);
    const entry = getToolEntry('CrosscoreStory', cfg, lang);
    const isRunning = !!entry.running;
    const activeOther = !!(toolStatusData && toolStatusData.active_tool && toolStatusData.active_tool !== 'CrosscoreStory');
    const schedulerBusy = !!(toolStatusData && toolStatusData.scheduler_busy);
    const descText = entry.desc || labels.crosscoreStoryDesc;
    const cliText = entry.cli || '';

    const sig = `${cfg}|${lang}|${widthClass}|${isRunning ? 1 : 0}|${schedulerBusy ? 1 : 0}|${activeOther ? 1 : 0}|${toolActionPending ? 1 : 0}|${toolActionMsg}|${cliText}`;
    if (wrap.dataset.sig !== sig) {
      wrap.dataset.sig = sig;
      wrap.innerHTML = '';

      const card = el(
        'div',
        `aogs-tool-standalone-card neushadow bg-card text-card-foreground relative mx-auto rounded-xl ${widthClass}`,
      );

      const head = el('div', 'aogs-tool-standalone-head');
      head.appendChild(el('span', 'aogs-tool-badge', labels.toolsStandaloneBadge));
      head.appendChild(el('span', 'aogs-tool-standalone-title', entry.name));
      head.appendChild(el(
        'span',
        'aogs-q-pill ' + (isRunning ? 'aogs-q-pill-run' : 'aogs-q-pill-waiting'),
        isRunning ? labels.toolsRunningPill : labels.toolsIdlePill,
      ));
      card.appendChild(head);

      card.appendChild(el('div', 'aogs-tool-standalone-desc', descText));

      const actions = el('div', 'aogs-tool-inline-actions');
      const actionBtn = el(
        'button',
        isRunning ? 'aogs-q-action-btn aogs-sq-btn-danger' : 'aogs-q-primary-btn',
        isRunning ? labels.toolsStopBtn : labels.toolsStartBtn,
      );
      actionBtn.type = 'button';
      actionBtn.disabled = toolActionPending || (!isRunning && (schedulerBusy || activeOther));
      actionBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        if (isRunning) stopStandaloneTool('CrosscoreStory');
        else startStandaloneTool('CrosscoreStory');
      });
      actions.appendChild(actionBtn);

      const logBtn = el('button', 'aogs-q-action-btn', labels.toolsViewLogBtn);
      logBtn.type = 'button';
      logBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        openConfigOverview();
      });
      actions.appendChild(logBtn);

      if (toolActionMsg) {
        actions.appendChild(el('span', 'aogs-q-status-note', toolActionMsg));
      } else if (!isRunning && schedulerBusy) {
        actions.appendChild(el('span', 'aogs-q-muted', labels.toolsSchedulerBusy));
      }
      card.appendChild(actions);

      if (cliText) {
        const cliRow = el('div', 'aogs-q-cli-row');
        cliRow.appendChild(el('code', 'aogs-q-cli-cmd', cliText));
        const copyBtn = el('button', 'aogs-q-mini-btn', labels.toolsCopyBtn);
        copyBtn.type = 'button';
        copyBtn.addEventListener('click', (e) => {
          e.stopPropagation();
          if (navigator.clipboard && navigator.clipboard.writeText) {
            navigator.clipboard.writeText(cliText).then(() => {
              copyBtn.textContent = labels.toolsCopied;
              setTimeout(() => { copyBtn.textContent = labels.toolsCopyBtn; }, 1500);
            }).catch(() => { });
          }
        });
        cliRow.appendChild(copyBtn);
        card.appendChild(cliRow);
      }

      wrap.appendChild(card);
    }

    if (pendingScrollTool === 'CrosscoreStory') {
      pendingScrollTool = '';
      requestAnimationFrame(() => scrollToStandaloneTool(wrap));
    }

    if (!toolStatusData || toolStatusData.config !== cfg) {
      loadToolStatus(true);
    }
  }

  function renderCrosscoreNavItem() {
    const item = findCrosscoreAccordionItem();
    if (!item) return;
    const contentInner = item.querySelector('[data-slot="accordion-content"] > div');
    if (!contentInner) return;

    let btn = contentInner.querySelector(':scope > button.aogs-nav-tool-btn[data-aogs-nav-tool="CrosscoreStory"]');
    if (!btn) {
      btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'aogs-nav-tool-btn';
      btn.dataset.aogsNavTool = 'CrosscoreStory';
      btn.addEventListener('click', (e) => {
        e.preventDefault();
        e.stopPropagation();
        navigateToCrosscoreTool();
      });
      contentInner.appendChild(btn);
    } else if (btn.nextElementSibling !== null) {
      contentInner.appendChild(btn);
    }

    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);
    const sig = `${lang}|${labels.crosscoreNavLabel}|${labels.crosscoreNavPill}`;
    if (btn.dataset.sig === sig) return;
    btn.dataset.sig = sig;
    btn.innerHTML = '';
    btn.appendChild(el('span', 'aogs-nav-tool-label', labels.crosscoreNavLabel));
    btn.appendChild(el('span', 'aogs-nav-tool-pill', labels.crosscoreNavPill));
  }

  function rogueStateSignature(data) {
    if (!data) return 'none';
    const slots = Array.isArray(data.slots) ? data.slots.join(',') : '';
    const raw = data.raw || {};
    const ev = data.seen_events || {};
    const evSig = Array.isArray(ev.worlds)
      ? ev.worlds.map((w) => `${w.world}:${w.seen}/${w.total}`).join(',')
      : '';
    const checkSig = Array.isArray(data.spark_check_slots)
      ? data.spark_check_slots.map((s) => `${s.card || ''}:${s.require_god ? 1 : 0}:${s.has_god_sparks ? 1 : 0}`).join(',')
      : (data.spark_check_card || '');
    const db = data.deck_builder || null;
    const dbPt = db && db.pt ? `${db.pt.total_pt}/${db.pt.cap_pt}:${db.pt.final_card_count}` : '';
    const dbs = Array.isArray(data.deck_builders)
      ? data.deck_builders.map((b) => `${b.slot}:${b.cid}:${b.is_copy_slot ? 1 : 0}:${b.pt ? b.pt.total_pt : 0}`).join(',')
      : '';
    return [
      data.config || '',
      data.lang || '',
      slots,
      data.remove_member || 1,
      data.active_deck_slot || 0,
      data.spark_check_mode || 'all',
      checkSig,
      raw.spark_filter || '',
      raw.god_spark_filter || '',
      raw.delete_filter || '',
      raw.copy_card || '',
      dbPt,
      dbs,
      `${ev.total_seen || 0}/${ev.total_all || 0}`,
      evSig,
    ].join('|');
  }

  const ROGUE_SECTION_KEYS = ['sec-start', 'sec-build', 'sec-season', 'sec-inrun', 'sec-events'];

  function makeRogueSelect(options, selectedValue, className, disabled, onChange) {
    const sel = document.createElement('select');
    sel.className = className || 'aogs-rogue-select';
    sel.disabled = !!disabled;
    for (const item of options) {
      const opt = document.createElement('option');
      opt.value = String(item.value);
      opt.textContent = String(item.label);
      if (String(item.value) === String(selectedValue)) {
        opt.selected = true;
      }
      sel.appendChild(opt);
    }
    sel.value = String(selectedValue);
    sel.addEventListener('change', (e) => {
      if (e && typeof e.stopPropagation === 'function') e.stopPropagation();
      const val = e && e.target && e.target.value !== undefined ? String(e.target.value) : String(sel.value);
      onChange(val, sel);
    });
    return sel;
  }

  async function loadRogueState(force) {
    const cfg = parseConfigName();
    if (!cfg) return;
    if (rogueStateLoading && rogueStateInFlightCfg === cfg && !force) return;
    const lang = (latestData && latestData.lang) || detectLang();
    const reqSeq = ++rogueReqSeq;
    rogueStateLoading = true;
    rogueStateInFlightCfg = cfg;
    rogueStateError = '';
    if (force) renderInlineRogueSelector();
    try {
      const url = `/api/aogs/chaoszero-rogue/state?config=${encodeURIComponent(cfg)}&lang=${encodeURIComponent(lang)}`;
      const res = await aogsFetch(url, { credentials: 'same-origin', cache: 'no-store' });
      const data = await res.json().catch(() => ({}));
      if (reqSeq !== rogueReqSeq || cfg !== parseConfigName()) return;
      if (!res.ok || !data || data.ok === false) {
        rogueStateError = (data && data.error) || `HTTP ${res.status}`;
      } else {
        rogueStateData = data;
      }
    } catch (err) {
      if (reqSeq !== rogueReqSeq || cfg !== parseConfigName()) return;
      rogueStateError = String((err && err.message) || err || 'Network error');
    } finally {
      if (reqSeq === rogueReqSeq) {
        rogueStateLoading = false;
        rogueStateInFlightCfg = '';
        renderInlineRogueSelector();
      }
    }
  }

  async function postRogueUpdate(payload) {
    const cfg = parseConfigName();
    if (!cfg || rogueStateBusy) return;
    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);
    const reqSeq = ++rogueReqSeq;
    rogueStateBusy = true;
    rogueStateError = '';
    rogueStateNotice = labels.rogueSaving;
    renderInlineRogueSelector();
    try {
      const res = await aogsFetch('/api/aogs/chaoszero-rogue/update', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(Object.assign({}, payload, { config: cfg, lang })),
      });
      const data = await res.json().catch(() => ({}));
      if (reqSeq !== rogueReqSeq || cfg !== parseConfigName()) return;
      if (!res.ok || !data || data.ok === false) {
        rogueStateError = (data && data.error) || `HTTP ${res.status}`;
        rogueStateNotice = '';
      } else {
        rogueStateData = data;
        rogueStateNotice = labels.rogueSaved;
      }
    } catch (err) {
      if (reqSeq !== rogueReqSeq || cfg !== parseConfigName()) return;
      rogueStateError = String((err && err.message) || err || 'Network error');
      rogueStateNotice = '';
    } finally {
      if (reqSeq === rogueReqSeq) {
        rogueStateBusy = false;
        renderInlineRogueSelector();
      }
    }
  }

  async function refreshRogueSeenEvents() {
    const cfg = parseConfigName();
    if (!cfg) return;
    const reqSeq = ++rogueReqSeq;
    rogueStateError = '';
    rogueStateLoading = true;
    renderInlineRogueSelector();
    try {
      const res = await aogsFetch('/api/aogs/chaoszero-rogue/seen-events', {
        credentials: 'same-origin',
        cache: 'no-store',
      });
      const data = await res.json().catch(() => ({}));
      if (reqSeq !== rogueReqSeq || cfg !== parseConfigName()) return;
      if (!res.ok || !data || data.ok === false) {
        rogueStateError = (data && data.error) || `HTTP ${res.status}`;
      } else if (rogueStateData && rogueStateData.config === cfg) {
        rogueStateData = Object.assign({}, rogueStateData, { seen_events: data.seen_events });
      }
    } catch (err) {
      if (reqSeq !== rogueReqSeq || cfg !== parseConfigName()) return;
      rogueStateError = String((err && err.message) || err || 'Network error');
    } finally {
      if (reqSeq === rogueReqSeq) {
        rogueStateLoading = false;
        renderInlineRogueSelector();
      }
    }
  }

  async function clearRogueSeenEvents() {
    const cfg = parseConfigName();
    if (!cfg || rogueStateBusy) return;
    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);
    const reqSeq = ++rogueReqSeq;
    rogueStateBusy = true;
    rogueStateError = '';
    renderInlineRogueSelector();
    try {
      const res = await aogsFetch('/api/aogs/chaoszero-rogue/seen-events/clear', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: '{}',
      });
      const data = await res.json().catch(() => ({}));
      if (reqSeq !== rogueReqSeq || cfg !== parseConfigName()) return;
      if (!res.ok || !data || data.ok === false) {
        rogueStateError = (data && data.error) || `HTTP ${res.status}`;
      } else {
        if (rogueStateData && rogueStateData.config === cfg) {
          rogueStateData = Object.assign({}, rogueStateData, { seen_events: data.seen_events });
        }
        rogueStateNotice = labels.rogueRecorderCleared;
      }
    } catch (err) {
      if (reqSeq !== rogueReqSeq || cfg !== parseConfigName()) return;
      rogueStateError = String((err && err.message) || err || 'Network error');
    } finally {
      if (reqSeq === rogueReqSeq) {
        rogueStateBusy = false;
        renderInlineRogueSelector();
      }
    }
  }

  function mountInlineCardPanel(host, className, position) {
    let panel = host.querySelector(`:scope > .${className}`);
    if (!panel) {
      panel = el('div', className);
    }
    if (position === 'top') {
      const content = host.querySelector(':scope > [data-slot="card-content"], :scope > .arg-card-content');
      if (content) {
        panel.classList.add('aogs-inline-panel-top');
        if (panel.parentElement !== host || panel.nextElementSibling !== content) {
          host.insertBefore(panel, content);
        }
        return panel;
      }
    }
    panel.classList.remove('aogs-inline-panel-top');
    if (panel.parentElement !== host || panel.nextElementSibling !== null) {
      host.appendChild(panel);
    }
    return panel;
  }

  function ensureChildBefore(parent, node, ref) {
    if (node.parentElement !== parent || node.nextElementSibling !== ref) {
      parent.insertBefore(node, ref);
    }
  }

  function findRogueRowsBox(host) {
    const content = host.querySelector(':scope > [data-slot="card-content"], :scope > .arg-card-content');
    if (!content) return null;
    const candidates = Array.from(content.children).filter(
      (child) => child.tagName === 'DIV' && !child.getAttribute('data-aogs-rogue-mount'),
    );
    let best = null;
    let bestCount = 0;
    for (const box of candidates) {
      const nativeRows = Array.from(box.children).filter(
        (child) => child.tagName === 'DIV' && !child.getAttribute('data-aogs-rogue-mount'),
      );
      if (nativeRows.length >= 25 && nativeRows.length > bestCount) {
        best = { rowsBox: box, nativeRows };
        bestCount = nativeRows.length;
      } else if (!best && nativeRows.some((r) => {
        const txt = String(r.textContent || '').trim();
        return txt.startsWith('目标世界') || txt.startsWith('World');
      })) {
        best = { rowsBox: box, nativeRows };
        bestCount = nativeRows.length;
      }
    }
    return best;
  }

  function findRogueAnchorRow(nativeRows, titles, fallbackIdx) {
    for (const row of nativeRows) {
      const labelEl = row.querySelector('.font-medium');
      const labelText = labelEl ? String(labelEl.textContent || '').trim() : '';
      if (labelText && titles.includes(labelText)) return row;
    }
    for (const row of nativeRows) {
      const rowText = String(row.textContent || '').trim();
      if (titles.some((t) => rowText.startsWith(t))) return row;
    }
    if (fallbackIdx >= 0 && fallbackIdx < nativeRows.length) {
      return nativeRows[fallbackIdx];
    }
    return null;
  }

  function buildRogueSlotsSection(dataForCfg, controlsDisabled, labels) {
    const slotsSec = el('div', 'aogs-rogue-section');
    const slotsHead = el('div', 'aogs-rogue-section-head');
    slotsHead.appendChild(el('div', 'aogs-rogue-inline-title', labels.rogueSlotsTitle));
    if (rogueStateError) {
      slotsHead.appendChild(el('span', 'aogs-rogue-status-err', `${labels.saveFailed}${rogueStateError}`));
    } else if (rogueStateNotice) {
      slotsHead.appendChild(el('span', 'aogs-rogue-status-ok', rogueStateNotice));
    } else if (rogueStateLoading && !dataForCfg) {
      slotsHead.appendChild(el('span', 'aogs-q-muted', labels.loading));
    }
    slotsSec.appendChild(slotsHead);
    slotsSec.appendChild(el('div', 'aogs-q-muted', labels.rogueSlotsHint));

    const slotsGrid = el('div', 'aogs-rogue-slots-grid');
    const charList = (dataForCfg && Array.isArray(dataForCfg.characters)) ? dataForCfg.characters : [];
    const slotValues = (dataForCfg && Array.isArray(dataForCfg.slots)) ? dataForCfg.slots : ['', '', ''];
    const charOptions = [{ value: '', label: labels.rogueUnselected }].concat(
      charList.map((c) => ({ value: c.id, label: c.name })),
    );
    for (let i = 1; i <= 3; i += 1) {
      const slotItem = el('div', 'aogs-rogue-slot-item');
      slotItem.appendChild(el('div', 'aogs-rogue-field-label', labels.rogueSlotLabel(i)));
      const sel = makeRogueSelect(
        charOptions,
        slotValues[i - 1] || '',
        'aogs-rogue-select aogs-rogue-slot-select',
        controlsDisabled,
        (val) => postRogueUpdate({ action: 'set_slot', slot: i, cid: val }),
      );
      sel.setAttribute('data-rogue-slot', String(i));
      slotItem.appendChild(sel);
      slotsGrid.appendChild(slotItem);
    }
    slotsSec.appendChild(slotsGrid);
    return slotsSec;
  }

  function buildRogueDeckBuilderSection(dataForCfg, controlsDisabled, labels) {
    const builders = (dataForCfg && Array.isArray(dataForCfg.deck_builders) && dataForCfg.deck_builders.length)
      ? dataForCfg.deck_builders
      : (dataForCfg && dataForCfg.deck_builder ? [dataForCfg.deck_builder] : []);
    const sec = el('div', 'aogs-rogue-section aogs-rogue-deck-sec');
    if (!builders.length) {
      sec.appendChild(el('div', 'aogs-rogue-inline-title', labels.rogueDeckBuilderTitle));
      sec.appendChild(el('div', 'aogs-q-muted', rogueStateLoading ? labels.loading : labels.rogueDeckEmpty));
      return sec;
    }

    const active = builders.find((b) => Number(b.slot) === Number(rogueDeckActiveSlot))
      || builders.find((b) => Number(b.slot) === Number(dataForCfg.active_deck_slot))
      || builders[0];
    const primaryBuilder = builders.find((b) => b.is_primary) || active;
    const canSync = (Array.isArray(active.copy_plan) && active.copy_plan.length > 0)
      || (Array.isArray(primaryBuilder.copy_plan) && primaryBuilder.copy_plan.length > 0);

    const head = el('div', 'aogs-rogue-section-head');
    head.appendChild(el('div', 'aogs-rogue-inline-title', `${labels.rogueDeckBuilderTitle} · ${active.name}`));
    const syncBtn = el('button', 'aogs-q-action-btn aogs-rogue-mini-btn', labels.rogueDeckSyncCheck);
    syncBtn.type = 'button';
    syncBtn.disabled = !!controlsDisabled || !canSync;
    syncBtn.setAttribute('data-rogue-deck-sync', '1');
    syncBtn.addEventListener('click', (e) => {
      if (e && typeof e.stopPropagation === 'function') e.stopPropagation();
      postRogueUpdate({ action: 'sync_deck_check' });
    });
    head.appendChild(syncBtn);
    sec.appendChild(head);

    if (builders.length >= 1) {
      const tabs = el('div', 'aogs-rogue-deck-tabs');
      for (const b of builders) {
        const isActive = Number(b.slot) === Number(active.slot);
        const tab = el('button', `aogs-rogue-deck-tab${isActive ? ' is-active' : ''}`);
        tab.type = 'button';
        tab.setAttribute('data-rogue-deck-tab', String(b.slot));
        tab.appendChild(el('span', '', `${labels.rogueSlotLabel(b.slot)} · ${b.name}`));
        if (b.is_primary) {
          tab.appendChild(el('span', 'aogs-rogue-deck-tab-badge', labels.rogueDeckTabPrimary));
        } else if (b.is_copy_slot) {
          tab.appendChild(el('span', 'aogs-rogue-deck-tab-badge is-copy', labels.rogueDeckTabCopy));
        }
        tab.addEventListener('click', (e) => {
          if (e && typeof e.stopPropagation === 'function') e.stopPropagation();
          rogueDeckActiveSlot = Number(b.slot);
          renderInlineRogueSelector();
        });
        tabs.appendChild(tab);
      }
      sec.appendChild(tabs);
    }

    const pt = active.pt || { total_pt: 0, cap_pt: 180, over_cap: false, remove_pt: 0, copy_pt: 0, god_pt: 0, final_card_count: 0 };
    const pct = Math.min(100, Math.round((Number(pt.total_pt || 0) / Math.max(1, Number(pt.cap_pt || 180))) * 100));
    const ptWrap = el('div', `aogs-rogue-pt-wrap${pt.over_cap ? ' is-over' : ''}`);
    const ptRow = el('div', 'aogs-rogue-pt-row');
    ptRow.appendChild(el('span', 'aogs-rogue-pt-label', labels.rogueDeckPtLabel));
    ptRow.appendChild(el('span', 'aogs-rogue-pt-value', `${pt.total_pt} / ${pt.cap_pt} PT${pt.over_cap ? ` (${labels.rogueDeckOverCap})` : ''}`));
    ptWrap.appendChild(ptRow);
    const bar = el('div', 'aogs-rogue-pt-bar');
    const fill = el('div', 'aogs-rogue-pt-fill');
    fill.style.width = `${pct}%`;
    bar.appendChild(fill);
    ptWrap.appendChild(bar);
    ptWrap.appendChild(el('div', 'aogs-q-muted aogs-rogue-pt-breakdown', labels.rogueDeckBreakdown(pt)));
    sec.appendChild(ptWrap);

    if (active.is_copy_slot === false) {
      sec.appendChild(el('div', 'aogs-q-muted', labels.rogueDeckTeammateNote));
    }

    const circled = ['①', '②', '③', '④', '⑤', '⑥'];
    const grid = el('div', 'aogs-rogue-deck-grid');
    for (const card of (active.cards || [])) {
      const cnt = Number(card.target_count || 0);
      const cls = ['aogs-rogue-deck-card'];
      if (cnt === 0) cls.push('is-deleted');
      else if (cnt > Number(card.base_count || 1)) cls.push('is-copy');
      const box = el('div', cls.join(' '));
      const top = el('div', 'aogs-rogue-deck-card-top');
      top.appendChild(el('span', 'aogs-rogue-card-name', card.name));
      const kindTxt = card.kind === 'basic'
        ? labels.rogueDeckBadgeBasic
        : (card.kind === 'spark' ? labels.rogueDeckBadgeSpark : labels.rogueDeckBadgeUnique);
      top.appendChild(el('span', 'aogs-rogue-deck-kind', kindTxt));
      box.appendChild(top);

      const maxCnt = card.can_copy ? 4 : Number(card.base_count || 1);
      const qtyRow = el('div', 'aogs-rogue-deck-qty');
      const decBtn = el('button', 'aogs-rogue-chip-btn', '−');
      decBtn.type = 'button';
      decBtn.disabled = !!controlsDisabled || cnt <= 0;
      decBtn.setAttribute('data-rogue-deck-dec', card.id);
      decBtn.addEventListener('click', (e) => {
        if (e && typeof e.stopPropagation === 'function') e.stopPropagation();
        postRogueUpdate({ action: 'set_deck_card_count', cid: active.cid, card_name: card.name, target_count: Math.max(0, cnt - 1) });
      });
      const badgeTxt = cnt === 0
        ? `×0 ${labels.rogueDeckBadgeDel}`
        : (cnt > Number(card.base_count || 1) ? `×${cnt} ${labels.rogueDeckBadgeCopy}` : `×${cnt}`);
      const qtyVal = el('span', 'aogs-rogue-deck-count', badgeTxt);
      const incBtn = el('button', 'aogs-rogue-chip-btn', '+');
      incBtn.type = 'button';
      incBtn.disabled = !!controlsDisabled || cnt >= maxCnt;
      incBtn.setAttribute('data-rogue-deck-inc', card.id);
      incBtn.addEventListener('click', (e) => {
        if (e && typeof e.stopPropagation === 'function') e.stopPropagation();
        postRogueUpdate({ action: 'set_deck_card_count', cid: active.cid, card_name: card.name, target_count: Math.min(maxCnt, cnt + 1) });
      });
      qtyRow.appendChild(decBtn);
      qtyRow.appendChild(qtyVal);
      qtyRow.appendChild(incBtn);
      box.appendChild(qtyRow);

      if (card.kind === 'spark' && cnt > 0) {
        const formOpts = [{ value: '', label: labels.rogueSparkFormAuto }];
        for (const f of (card.forms || [])) {
          const b = circled[f.index - 1] || String(f.index);
          formOpts.push({ value: String(f.index), label: `${b} ${f.desc}` });
        }
        formOpts.push({ value: '6', label: labels.rogueSparkFormNeutral });
        if (card.is_custom) {
          formOpts.push({ value: '__custom__', label: `${labels.rogueSparkFormCustom}: ${card.raw_val}` });
        }
        const formSel = makeRogueSelect(
          formOpts,
          card.spark_form || '',
          'aogs-rogue-select aogs-rogue-deck-select',
          controlsDisabled,
          (val) => {
            if (val === '__custom__') return;
            postRogueUpdate({ action: 'set_spark_form', card_name: card.name, choice: val });
          },
        );
        formSel.setAttribute('data-rogue-deck-form', card.id);
        box.appendChild(formSel);

        const availGods = Array.isArray(card.available_gods) ? card.available_gods : [];
        const godOpts = [{ value: '', label: labels.rogueDeckEffectOnlyGod }].concat(
          availGods.map((entry) => {
            const desc = typeof entry === 'string' ? entry : String((entry && entry.desc) || '');
            return { value: desc, label: desc };
          }).filter((item) => !!item.value),
        );
        const godSel = makeRogueSelect(
          godOpts,
          '',
          'aogs-rogue-select aogs-rogue-deck-select',
          controlsDisabled || !godOpts.length || godOpts.length === 1,
          (val) => {
            if (!val) return;
            postRogueUpdate({ action: 'add_god_spark', card_name: card.name, affix: val });
          },
        );
        godSel.setAttribute('data-rogue-deck-god', card.id);
        box.appendChild(godSel);

        const selectedGods = Array.isArray(card.selected_gods) ? card.selected_gods : [];
        if (selectedGods.length) {
          const chipRow = el('div', 'aogs-rogue-chip-row');
          selectedGods.forEach((affix, idx) => {
            const chip = el('span', 'aogs-rogue-chip');
            if (idx > 0) {
              const upBtn = el('button', 'aogs-rogue-chip-btn', `↑${idx + 1}`);
              upBtn.type = 'button';
              upBtn.disabled = !!controlsDisabled;
              upBtn.setAttribute('data-rogue-god-up', `${card.id}:${idx}`);
              upBtn.addEventListener('click', (e) => {
                if (e && typeof e.stopPropagation === 'function') e.stopPropagation();
                postRogueUpdate({ action: 'god_spark_action', card_name: card.name, op: 'up', index: idx });
              });
              chip.appendChild(upBtn);
            }
            const delBtn = el('button', 'aogs-rogue-chip-btn aogs-rogue-chip-del', `× ${idx + 1}. ${affix}`);
            delBtn.type = 'button';
            delBtn.disabled = !!controlsDisabled;
            delBtn.setAttribute('data-rogue-god-del', `${card.id}:${idx}`);
            delBtn.addEventListener('click', (e) => {
              if (e && typeof e.stopPropagation === 'function') e.stopPropagation();
              postRogueUpdate({ action: 'god_spark_action', card_name: card.name, op: 'del', index: idx });
            });
            chip.appendChild(delBtn);
            chipRow.appendChild(chip);
          });
          if (selectedGods.length >= 2) {
            const clrBtn = el('button', 'aogs-q-action-btn aogs-sq-btn-danger aogs-rogue-mini-btn', labels.rogueGodSparkClear);
            clrBtn.type = 'button';
            clrBtn.disabled = !!controlsDisabled;
            clrBtn.setAttribute('data-rogue-god-clear', card.id);
            clrBtn.addEventListener('click', (e) => {
              if (e && typeof e.stopPropagation === 'function') e.stopPropagation();
              postRogueUpdate({ action: 'god_spark_action', card_name: card.name, op: 'clear' });
            });
            chipRow.appendChild(clrBtn);
          }
          box.appendChild(chipRow);
        } else {
          box.appendChild(el('div', 'aogs-q-muted aogs-rogue-god-help', labels.rogueDeckGodDefaultHint));
        }
      }
      grid.appendChild(box);
    }
    sec.appendChild(grid);

    if (dataForCfg && dataForCfg.raw) {
      const rawDetails = document.createElement('details');
      rawDetails.className = 'aogs-rogue-details';
      rawDetails.open = rogueRawPreviewOpen;
      rawDetails.addEventListener('toggle', () => {
        rogueRawPreviewOpen = !!rawDetails.open;
      });
      const rawSummary = document.createElement('summary');
      rawSummary.textContent = labels.rogueRawPreviewTitle;
      rawDetails.appendChild(rawSummary);
      const rawBody = el('div', 'aogs-rogue-raw-body');
      for (const [lbl, val] of [
        [labels.rogueRawSparkLabel, dataForCfg.raw.spark_filter],
        [labels.rogueRawGodLabel, dataForCfg.raw.god_spark_filter],
        [labels.rogueRawDeleteLabel, dataForCfg.raw.delete_filter],
        [labels.rogueRawCopyLabel, dataForCfg.raw.copy_card],
      ]) {
        rawBody.appendChild(el('div', 'aogs-rogue-field-label', lbl));
        rawBody.appendChild(el('pre', 'aogs-rogue-raw-pre', val ? String(val) : labels.rogueRawEmpty));
      }
      rawDetails.appendChild(rawBody);
      sec.appendChild(rawDetails);
    }
    return sec;
  }

  function buildRogueSparkCheckSection(dataForCfg, controlsDisabled, labels) {
    const checkWrap = el('div', 'aogs-rogue-check-wrap');
    checkWrap.appendChild(el('div', 'aogs-rogue-field-label', labels.rogueSparkCheckTitle));
    const allOpts = (dataForCfg && Array.isArray(dataForCfg.spark_check_options)) ? dataForCfg.spark_check_options : [];
    const optMap = {};
    for (const opt of allOpts) {
      if (opt && opt.value) optMap[String(opt.value)] = opt;
    }
    const rawSlots = (dataForCfg && Array.isArray(dataForCfg.spark_check_slots)) ? dataForCfg.spark_check_slots : null;
    const slots = [];
    for (let i = 0; i < 4; i += 1) {
      if (rawSlots && rawSlots[i]) {
        const cur = rawSlots[i];
        const card = String(cur.card || '');
        const hasGod = cur.has_god_sparks !== undefined
          ? !!cur.has_god_sparks
          : !!(card && optMap[card] && optMap[card].has_god_sparks);
        slots.push({ card, require_god: !!(cur.require_god && hasGod), has_god_sparks: hasGod });
      } else if (i === 0 && dataForCfg && dataForCfg.spark_check_card) {
        const card = String(dataForCfg.spark_check_card);
        const hasGod = !!(optMap[card] && optMap[card].has_god_sparks);
        slots.push({ card, require_god: false, has_god_sparks: hasGod });
      } else {
        slots.push({ card: '', require_god: false, has_god_sparks: false });
      }
    }

    const listEl = el('div', 'aogs-rogue-check-slots');
    for (let idx = 0; idx < 4; idx += 1) {
      const slot = slots[idx];
      const otherSelected = new Set();
      for (let j = 0; j < 4; j += 1) {
        if (j !== idx && slots[j].card) otherSelected.add(slots[j].card);
      }
      const row = el('div', 'aogs-rogue-check-row');
      row.appendChild(el('span', 'aogs-rogue-check-slot-label', labels.rogueSparkCheckSlotLabel(idx + 1)));
      const slotOpts = [{ value: '', label: labels.rogueUnselected }].concat(
        allOpts.filter((opt) => opt && opt.value && (opt.value === slot.card || !otherSelected.has(opt.value))),
      );
      const checkSel = makeRogueSelect(
        slotOpts,
        slot.card,
        'aogs-rogue-select aogs-rogue-check-select',
        controlsDisabled,
        (val) => postRogueUpdate({ action: 'set_spark_check_slot', index: idx, card_name: val }),
      );
      if (idx === 0) checkSel.setAttribute('data-rogue-spark-check', '1');
      checkSel.setAttribute('data-rogue-spark-check-slot', String(idx));
      row.appendChild(checkSel);
      if (slot.card && slot.has_god_sparks) {
        const godLabel = document.createElement('label');
        godLabel.className = 'aogs-rogue-check-god';
        const godBox = document.createElement('input');
        godBox.type = 'checkbox';
        godBox.checked = !!slot.require_god;
        godBox.disabled = !!controlsDisabled;
        godBox.setAttribute('data-rogue-spark-check-god', String(idx));
        godBox.addEventListener('change', (e) => {
          if (e && typeof e.stopPropagation === 'function') e.stopPropagation();
          const checked = !!(e && e.target && e.target.checked !== undefined ? e.target.checked : godBox.checked);
          postRogueUpdate({ action: 'set_spark_check_slot', index: idx, require_god: checked });
        });
        godLabel.appendChild(godBox);
        godLabel.appendChild(el('span', '', labels.rogueSparkCheckGodLabel));
        row.appendChild(godLabel);
      }
      listEl.appendChild(row);
    }
    checkWrap.appendChild(listEl);
    const activeCount = slots.filter((s) => !!s.card).length;
    if (activeCount >= 2) {
      const modeRow = el('div', 'aogs-rogue-check-mode-row');
      modeRow.appendChild(el('span', 'aogs-rogue-check-slot-label', labels.rogueSparkCheckModeLabel));
      const modeSel = makeRogueSelect(
        [
          { value: 'all', label: labels.rogueSparkCheckModeAll },
          { value: 'any', label: labels.rogueSparkCheckModeAny },
        ],
        (dataForCfg && dataForCfg.spark_check_mode) || 'all',
        'aogs-rogue-select aogs-rogue-check-select',
        controlsDisabled,
        (val) => postRogueUpdate({ action: 'set_spark_check_mode', mode: val }),
      );
      modeSel.setAttribute('data-rogue-spark-check-mode', '1');
      modeRow.appendChild(modeSel);
      checkWrap.appendChild(modeRow);
    }
    checkWrap.appendChild(el('div', 'aogs-q-muted', labels.rogueSparkCheckHelp));
    return checkWrap;
  }

  function buildRogueNavBar(rowsBox, labels) {
    const bar = el('div', 'aogs-rogue-nav-bar-inner');
    const pills = el('div', 'aogs-rogue-nav-pills');
    const navLabels = labels.rogueNavLabels || {};
    for (const key of ROGUE_SECTION_KEYS) {
      const isOpen = rogueOpenSections.has(key);
      const pill = el('button', `aogs-rogue-nav-pill${isOpen ? ' is-open' : ''}`, navLabels[key] || key);
      pill.type = 'button';
      pill.setAttribute('data-rogue-nav-jump', key);
      pill.addEventListener('click', (e) => {
        if (e && typeof e.stopPropagation === 'function') e.stopPropagation();
        rogueOpenSections.add(key);
        renderInlineRogueSelector();
        const target = rowsBox.querySelector(`:scope > [data-aogs-rogue-mount="${key}"]`);
        if (target && typeof target.scrollIntoView === 'function') {
          target.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
        }
      });
      pills.appendChild(pill);
    }
    bar.appendChild(pills);

    const allOpen = ROGUE_SECTION_KEYS.every((k) => rogueOpenSections.has(k));
    const toggleAllBtn = el(
      'button',
      'aogs-rogue-nav-toggle',
      allOpen ? labels.rogueNavCoreOnly : labels.rogueNavExpandAll,
    );
    toggleAllBtn.type = 'button';
    toggleAllBtn.setAttribute('data-rogue-nav-toggle-all', '1');
    toggleAllBtn.addEventListener('click', (e) => {
      if (e && typeof e.stopPropagation === 'function') e.stopPropagation();
      if (ROGUE_SECTION_KEYS.every((k) => rogueOpenSections.has(k))) {
        rogueOpenSections = new Set(['sec-start', 'sec-build']);
      } else {
        rogueOpenSections = new Set(ROGUE_SECTION_KEYS);
      }
      renderInlineRogueSelector();
    });
    bar.appendChild(toggleAllBtn);
    return bar;
  }

  function populateRogueSectionHeader(headerNode, key, labels) {
    const info = (labels.rogueSecHeaders && labels.rogueSecHeaders[key]) || { title: key, sub: '' };
    const isOpen = rogueOpenSections.has(key);
    headerNode.setAttribute('data-open', isOpen ? '1' : '0');
    headerNode.innerHTML = '';
    const btn = el('button', 'aogs-rogue-sec-toggle');
    btn.type = 'button';
    btn.setAttribute('aria-expanded', isOpen ? 'true' : 'false');
    btn.setAttribute('data-rogue-sec-toggle', key);
    const meta = el('div', 'aogs-rogue-sec-meta');
    meta.appendChild(el('span', 'aogs-rogue-sec-title', info.title));
    if (info.sub) meta.appendChild(el('span', 'aogs-rogue-sec-sub', info.sub));
    btn.appendChild(meta);
    btn.appendChild(el('span', 'aogs-rogue-sec-chevron', isOpen ? '▾' : '▸'));
    btn.addEventListener('click', (e) => {
      if (e && typeof e.stopPropagation === 'function') e.stopPropagation();
      if (rogueOpenSections.has(key)) rogueOpenSections.delete(key);
      else rogueOpenSections.add(key);
      renderInlineRogueSelector();
    });
    headerNode.appendChild(btn);
  }

  function applyRogueSectionVisibility(rowsBox) {
    let currentSec = '';
    for (const child of Array.from(rowsBox.children)) {
      const mountKey = child.getAttribute('data-aogs-rogue-mount');
      if (mountKey === 'mount-nav-bar') {
        child.classList.remove('aogs-rogue-row-hidden');
        continue;
      }
      if (mountKey && ROGUE_SECTION_KEYS.includes(mountKey)) {
        currentSec = mountKey;
        const isOpen = rogueOpenSections.has(currentSec);
        child.classList.remove('aogs-rogue-row-hidden');
        child.setAttribute('data-open', isOpen ? '1' : '0');
        continue;
      }
      if (currentSec) {
        child.classList.toggle('aogs-rogue-row-hidden', !rogueOpenSections.has(currentSec));
      }
    }
  }

  function buildRogueEventSelectorSection(labels) {
    const evSelSec = el('div', 'aogs-rogue-section');
    const head = el('div', 'aogs-rogue-inline-head');
    head.appendChild(el('div', 'aogs-rogue-inline-title', labels.toolsRogueTitle));
    head.appendChild(el('div', 'aogs-q-muted', labels.toolsRogueDesc));
    evSelSec.appendChild(head);

    const rogueActions = el('div', 'aogs-q-rogue-actions');
    const rogueBtn = el('button', 'aogs-q-primary-btn', rogueIframeOpen ? labels.toolsRogueClose : labels.toolsRogueOpen);
    rogueBtn.type = 'button';
    rogueBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      rogueIframeOpen = !rogueIframeOpen;
      renderInlineRogueSelector();
    });
    rogueActions.appendChild(rogueBtn);

    const popoutBtn = el('button', 'aogs-q-action-btn', labels.toolsRoguePopout);
    popoutBtn.type = 'button';
    popoutBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      window.open('/api/aogs/rogue-events/', '_blank', 'noopener,noreferrer');
    });
    rogueActions.appendChild(popoutBtn);
    evSelSec.appendChild(rogueActions);

    if (rogueIframeOpen) {
      const frameWrap = el('div', 'aogs-q-rogue-frame-wrap');
      const frame = document.createElement('iframe');
      frame.className = 'aogs-q-rogue-frame';
      frame.src = '/api/aogs/rogue-events/';
      frame.title = labels.toolsRogueTitle;
      frameWrap.appendChild(frame);
      evSelSec.appendChild(frameWrap);
    }
    return evSelSec;
  }

  function buildRogueEventRecorderSection(dataForCfg, controlsDisabled, labels) {
    const recBox = el('div', 'aogs-rogue-recorder');
    const seenInfo = (dataForCfg && dataForCfg.seen_events) || { total_seen: 0, total_all: 0, worlds: [] };
    recBox.appendChild(el('div', 'aogs-rogue-inline-title', labels.rogueRecorderTitle));
    recBox.appendChild(el('div', 'aogs-q-muted', labels.rogueRecorderHelp(seenInfo.total_seen || 0, seenInfo.total_all || 0)));
    const recActions = el('div', 'aogs-q-rogue-actions');
    const refBtn = el('button', 'aogs-q-action-btn aogs-rogue-rec-refresh', labels.rogueRecorderRefresh);
    refBtn.type = 'button';
    refBtn.disabled = rogueStateLoading || rogueStateBusy;
    refBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      refreshRogueSeenEvents();
    });
    recActions.appendChild(refBtn);
    const clrRecBtn = el('button', 'aogs-q-action-btn aogs-sq-btn-danger aogs-rogue-rec-clear', labels.rogueRecorderClear);
    clrRecBtn.type = 'button';
    clrRecBtn.disabled = rogueStateLoading || rogueStateBusy;
    clrRecBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      clearRogueSeenEvents();
    });
    recActions.appendChild(clrRecBtn);
    recBox.appendChild(recActions);

    for (const w of (seenInfo.worlds || [])) {
      const wd = document.createElement('details');
      wd.className = 'aogs-rogue-details';
      wd.open = rogueOpenWorlds.has(w.world);
      wd.addEventListener('toggle', () => {
        if (wd.open) rogueOpenWorlds.add(w.world);
        else rogueOpenWorlds.delete(w.world);
      });
      const ws = document.createElement('summary');
      ws.textContent = `${w.world}　${w.seen} / ${w.total}`;
      wd.appendChild(ws);
      const listEl = el('div', 'aogs-rogue-seen-list');
      for (const ev of (w.events || [])) {
        const mark = ev.seen ? '✓' : '○';
        listEl.appendChild(el(
          'div',
          ev.seen ? 'aogs-rogue-seen-row is-seen' : 'aogs-rogue-seen-row',
          `${mark} ${ev.name} (${ev.id})`,
        ));
      }
      wd.appendChild(listEl);
      recBox.appendChild(wd);
    }
    return recBox;
  }

  function renderInlineRogueSelector() {
    const cfg = parseConfigName();
    if (!cfg) return;
    const host = document.querySelector('[data-group-key="card-ChaoszeroRogue-ChaoszeroRogue"] [data-slot="card"]');
    if (!host) return;

    if (!host.dataset.aogsRogueWatch) {
      host.dataset.aogsRogueWatch = '1';
      host.addEventListener('change', (e) => {
        const tgt = e && e.target;
        if (tgt && tgt.closest && tgt.closest('.aogs-rogue-inline-panel, .aogs-rogue-inline-mount')) return;
        if (rogueSyncWatchTimer) clearTimeout(rogueSyncWatchTimer);
        rogueSyncWatchTimer = setTimeout(() => {
          rogueSyncWatchTimer = null;
          if (parseConfigName() === cfg) loadRogueState(true);
        }, 350);
      });
    }

    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);
    const dataForCfg = rogueStateData && (!rogueStateData.config || rogueStateData.config === cfg)
      ? rogueStateData
      : null;
    const stateSig = rogueStateSignature(dataForCfg);

    const rowsHit = findRogueRowsBox(host);
    const anchors = rowsHit ? {
      world: findRogueAnchorRow(rowsHit.nativeRows, ['目标世界', 'World'], 0),
      sparkCheck: findRogueAnchorRow(rowsHit.nativeRows, ['第一层缺目标灵闪时重刷', 'Retry if first-floor target flash is missing'], 9),
      meditate: findRogueAnchorRow(rowsHit.nativeRows, ['冥想重掷', 'Meditation rerolls'], 10),
      member: findRogueAnchorRow(rowsHit.nativeRows, ['人物灵光优先位', 'Preferred slot for character flash'], 12),
      cooking: findRogueAnchorRow(rowsHit.nativeRows, ['目标料理 1（书签 1）', 'Target Dish 1 (Bookmark 1)'], 15),
      memory: findRogueAnchorRow(rowsHit.nativeRows, ['赛季第二层刻印记忆卡牌', 'Season floor-2 engraved memory card'], 24),
      route: findRogueAnchorRow(rowsHit.nativeRows, ['路线偏好', 'Route preference'], 27),
      equip: findRogueAnchorRow(rowsHit.nativeRows, ['装备分配与优先级', 'Equipment assignment and priority'], 31),
      fateMain: findRogueAnchorRow(rowsHit.nativeRows, ['第一面命运', 'First map fates'], 32),
      eventPick: findRogueAnchorRow(rowsHit.nativeRows, ['按配置自动选择事件', 'Choose events from rules'], 34),
      stopBeacon: findRogueAnchorRow(rowsHit.nativeRows, ['提前撤退航点', 'Retreat at waypoint'], 35),
    } : null;

    const canInline = !!(
      rowsHit
      && anchors.world
      && anchors.sparkCheck
      && anchors.meditate
      && anchors.cooking
      && anchors.route
      && anchors.eventPick
      && anchors.stopBeacon
    );

    const openSectionsSig = Array.from(rogueOpenSections).sort().join(',');
    const sig = [
      canInline ? 'inline:1' : 'inline:0',
      cfg,
      lang,
      rogueIframeOpen ? 1 : 0,
      rogueStateLoading ? 1 : 0,
      rogueStateBusy ? 1 : 0,
      rogueStateError,
      rogueStateNotice,
      rogueRawPreviewOpen ? 1 : 0,
      rogueDeckActiveSlot,
      openSectionsSig,
      Array.from(rogueOpenWorlds).sort().join(','),
      stateSig,
    ].join('||');

    if (canInline) {
      const staleFallback = host.querySelector(':scope > .aogs-rogue-inline-panel');
      if (staleFallback) staleFallback.remove();

      const { rowsBox } = rowsHit;
      const getMount = (key, cls) => {
        let node = rowsBox.querySelector(`:scope > [data-aogs-rogue-mount="${key}"]`);
        if (!node) {
          node = el('div', cls);
          node.setAttribute('data-aogs-rogue-mount', key);
        }
        return node;
      };

      const mountNavBar = getMount('mount-nav-bar', 'aogs-rogue-nav-bar');
      const secStart = getMount('sec-start', 'aogs-rogue-sec-header');
      const secBuild = getMount('sec-build', 'aogs-rogue-sec-header');
      const mountDeckHub = getMount('mount-deck-hub', 'aogs-rogue-inline-mount');
      const mountSparkCheck = getMount('mount-spark-check', 'aogs-rogue-inline-mount');
      const subSlotsPrio = getMount('sub-slots-prio', 'aogs-rogue-sub-divider');
      const secSeason = getMount('sec-season', 'aogs-rogue-sec-header');
      const subCooking = getMount('sub-cooking', 'aogs-rogue-sub-divider');
      const subMemory = getMount('sub-memory', 'aogs-rogue-sub-divider');
      const secInrun = getMount('sec-inrun', 'aogs-rogue-sec-header');
      const subRoute = getMount('sub-route', 'aogs-rogue-sub-divider');
      const subEquip = getMount('sub-equip', 'aogs-rogue-sub-divider');
      const subFate = getMount('sub-fate', 'aogs-rogue-sub-divider');
      const secEvents = getMount('sec-events', 'aogs-rogue-sec-header');
      const mountEventSelector = getMount('mount-event-selector', 'aogs-rogue-inline-mount');
      const mountEventRecorder = getMount('mount-event-recorder', 'aogs-rogue-inline-mount');
      const subDebug = getMount('sub-debug', 'aogs-rogue-sub-divider');

      // Insert in deterministic bottom-to-top order for shared anchors.
      ensureChildBefore(rowsBox, secStart, anchors.world);
      ensureChildBefore(rowsBox, mountNavBar, secStart);

      ensureChildBefore(rowsBox, mountDeckHub, anchors.sparkCheck);
      ensureChildBefore(rowsBox, secBuild, mountDeckHub);
      ensureChildBefore(rowsBox, mountSparkCheck, anchors.meditate);
      if (anchors.member) ensureChildBefore(rowsBox, subSlotsPrio, anchors.member);

      ensureChildBefore(rowsBox, subCooking, anchors.cooking);
      ensureChildBefore(rowsBox, secSeason, subCooking);
      if (anchors.memory) ensureChildBefore(rowsBox, subMemory, anchors.memory);

      ensureChildBefore(rowsBox, subRoute, anchors.route);
      ensureChildBefore(rowsBox, secInrun, subRoute);
      if (anchors.equip) ensureChildBefore(rowsBox, subEquip, anchors.equip);
      if (anchors.fateMain) ensureChildBefore(rowsBox, subFate, anchors.fateMain);

      ensureChildBefore(rowsBox, mountEventSelector, anchors.eventPick);
      ensureChildBefore(rowsBox, secEvents, mountEventSelector);
      ensureChildBefore(rowsBox, subDebug, anchors.stopBeacon);
      ensureChildBefore(rowsBox, mountEventRecorder, subDebug);

      if (host.dataset.aogsRogueSig !== sig) {
        host.dataset.aogsRogueSig = sig;
        const controlsDisabled = !dataForCfg || rogueStateBusy;

        mountNavBar.innerHTML = '';
        mountNavBar.appendChild(buildRogueNavBar(rowsBox, labels));

        populateRogueSectionHeader(secStart, 'sec-start', labels);
        populateRogueSectionHeader(secBuild, 'sec-build', labels);
        populateRogueSectionHeader(secSeason, 'sec-season', labels);
        populateRogueSectionHeader(secInrun, 'sec-inrun', labels);
        populateRogueSectionHeader(secEvents, 'sec-events', labels);

        subSlotsPrio.textContent = labels.rogueSubSlotsPrio;
        subCooking.textContent = labels.rogueSubCooking;
        subMemory.textContent = labels.rogueSubMemory;
        subRoute.textContent = labels.rogueSubRoute;
        subEquip.textContent = labels.rogueSubEquip;
        subFate.textContent = labels.rogueSubFate;
        subDebug.textContent = labels.rogueSubDebug;

        mountDeckHub.innerHTML = '';
        mountDeckHub.appendChild(buildRogueSlotsSection(dataForCfg, controlsDisabled, labels));
        mountDeckHub.appendChild(buildRogueDeckBuilderSection(dataForCfg, controlsDisabled, labels));

        mountSparkCheck.innerHTML = '';
        mountSparkCheck.appendChild(buildRogueSparkCheckSection(dataForCfg, controlsDisabled, labels));

        mountEventSelector.innerHTML = '';
        mountEventSelector.appendChild(buildRogueEventSelectorSection(labels));

        mountEventRecorder.innerHTML = '';
        mountEventRecorder.appendChild(buildRogueEventRecorderSection(dataForCfg, controlsDisabled, labels));
      }
      applyRogueSectionVisibility(rowsBox);
    } else {
      let panel = host.querySelector(':scope > .aogs-rogue-inline-panel');
      if (!panel) {
        panel = el('div', 'aogs-rogue-inline-panel');
        host.appendChild(panel);
      } else if (panel.nextElementSibling !== null) {
        host.appendChild(panel);
      }

      if (panel.dataset.sig !== sig || host.dataset.aogsRogueSig !== sig) {
        host.dataset.aogsRogueSig = sig;
        panel.dataset.sig = sig;
        panel.innerHTML = '';
        const controlsDisabled = !dataForCfg || rogueStateBusy;

        panel.appendChild(buildRogueSlotsSection(dataForCfg, controlsDisabled, labels));
        const deckSec = buildRogueDeckBuilderSection(dataForCfg, controlsDisabled, labels);
        deckSec.appendChild(buildRogueSparkCheckSection(dataForCfg, controlsDisabled, labels));
        panel.appendChild(deckSec);
        const evSec = buildRogueEventSelectorSection(labels);
        evSec.appendChild(buildRogueEventRecorderSection(dataForCfg, controlsDisabled, labels));
        panel.appendChild(evSec);
      }
    }

    if (!dataForCfg && (!rogueStateLoading || rogueStateInFlightCfg !== cfg)) {
      loadRogueState(false);
    }
  }

  function formatRateVal(val) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return '—';
    const num = Number(val);
    return Number.isInteger(num) ? String(num) : num.toFixed(1);
  }

  function formatSignedRate(val) {
    if (val === null || val === undefined || Number.isNaN(Number(val))) return '—';
    const num = Number(val);
    const body = Number.isInteger(num) ? String(num) : num.toFixed(1);
    return num > 0 ? `+${body}` : body;
  }

  function buildPrisonStatusDetails(prison, labels) {
    const wrap = el('div', 'aogs-prison-details-body');
    if (!prison || !prison.has_data) {
      wrap.appendChild(el('div', 'aogs-q-muted', labels.toolsNoData));
      return wrap;
    }

    const metaParts = [];
    if (prison.meta_line) metaParts.push(prison.meta_line);
    if (prison.updated_text) metaParts.push(prison.updated_text);
    if (metaParts.length) {
      wrap.appendChild(el('div', 'aogs-q-muted aogs-prison-meta', metaParts.join(' · ')));
    }
    if (typeof prison.today_prison === 'number' && !Number.isNaN(prison.today_prison) && typeof labels.prisonTodayProfit === 'function') {
      wrap.appendChild(el('div', 'aogs-prison-profit-line', labels.prisonTodayProfit(prison.today_prison)));
    }

    const appendTable = (title, headers, rows) => {
      if (!Array.isArray(rows) || !rows.length) return;
      wrap.appendChild(el('div', 'aogs-prison-section-title', title));
      const tw = el('div', 'aogs-prison-table-wrap');
      const table = el('table', 'aogs-prison-table');
      const thead = document.createElement('thead');
      const headTr = document.createElement('tr');
      headers.forEach((h) => headTr.appendChild(el('th', '', h)));
      thead.appendChild(headTr);
      table.appendChild(thead);
      const tbody = document.createElement('tbody');
      rows.forEach((cols) => {
        const tr = document.createElement('tr');
        cols.forEach((c) => tr.appendChild(el('td', '', c === null || c === undefined || c === '' ? '—' : String(c))));
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      tw.appendChild(table);
      wrap.appendChild(tw);
    };

    appendTable(
      labels.prisonWorkshops,
      [labels.prisonColRoom, labels.prisonColItem, labels.prisonColQty, labels.prisonColTier, labels.prisonColEta],
      (prison.active_workshops || []).map((w) => [w.room, w.item, w.output ? String(w.output) : '—', w.tier_label, w.eta]),
    );
    appendTable(
      labels.prisonRawRooms,
      [labels.prisonColRoom, labels.prisonColItem, labels.prisonColQty, labels.prisonColTier, labels.prisonColEta],
      (prison.active_raw || []).map((r) => [r.room, r.item, r.qty_text, r.speed_label, r.eta]),
    );
    const allWeekly = Array.isArray(prison.weekly_orders) ? prison.weekly_orders : [];
    const acceptedWeekly = allWeekly.filter((w) => w && w.accepted !== false);
    const candidateWeekly = allWeekly.filter((w) => w && w.accepted === false);
    appendTable(
      labels.prisonWeeklyOrders,
      [labels.prisonColOrder, labels.prisonColProgress, labels.prisonColStock, labels.prisonColStatus],
      acceptedWeekly.map((w) => [w.name, w.progress_text, String(w.stock ?? 0), w.status]),
    );
    if (candidateWeekly.length > 0) {
      const candDetails = document.createElement('details');
      candDetails.className = 'aogs-prison-details aogs-prison-subdetails';
      candDetails.dataset.section = 'candidates';
      candDetails.open = prisonCandidatesOpen;
      candDetails.addEventListener('toggle', () => {
        prisonCandidatesOpen = candDetails.open;
      });
      const candTitle = typeof labels.prisonUnacceptedWeekly === 'function'
        ? labels.prisonUnacceptedWeekly(candidateWeekly.length)
        : `(${candidateWeekly.length})`;
      candDetails.appendChild(el('summary', 'aogs-prison-summary', candTitle));
      const tw = el('div', 'aogs-prison-table-wrap');
      const table = el('table', 'aogs-prison-table');
      const thead = document.createElement('thead');
      const headTr = document.createElement('tr');
      [labels.prisonColOrder, labels.prisonColProgress, labels.prisonColStock, labels.prisonColStatus].forEach((h) => headTr.appendChild(el('th', '', h)));
      thead.appendChild(headTr);
      table.appendChild(thead);
      const tbody = document.createElement('tbody');
      candidateWeekly.forEach((w) => {
        const tr = document.createElement('tr');
        [w.name, w.progress_text, String(w.stock ?? 0), w.status].forEach((c) => tr.appendChild(el('td', '', c === null || c === undefined || c === '' ? '—' : String(c))));
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      tw.appendChild(table);
      candDetails.appendChild(tw);
      wrap.appendChild(candDetails);
    }
    appendTable(
      labels.prisonDailyOrders,
      [labels.prisonColOrder, labels.prisonColQty, labels.prisonColStock, labels.prisonColStatus],
      (prison.daily_orders || []).map((d) => [d.name, String(d.amount ?? 0), String(d.stock ?? 0), d.status]),
    );

    if (!wrap.querySelector('.aogs-prison-table') && Array.isArray(prison.overview_lines)) {
      prison.overview_lines.forEach((ln) => wrap.appendChild(el('div', 'aogs-q-kv-text', ln)));
    }
    return wrap;
  }

  function buildRawBalanceDetails(rows, labels) {
    const wrap = el('div', 'aogs-prison-details-body');
    if (!Array.isArray(rows) || !rows.length) {
      wrap.appendChild(el('div', 'aogs-q-muted', labels.toolsNoData));
      return wrap;
    }

    const statusMap = labels.balanceStatusMap || {};
    if (labels.balanceHelp) {
      wrap.appendChild(el('div', 'aogs-q-muted aogs-balance-help', labels.balanceHelp));
    }
    const tw = el('div', 'aogs-prison-table-wrap');
    const table = el('table', 'aogs-prison-table');
    const thead = document.createElement('thead');
    const headTr = document.createElement('tr');
    [
      labels.balanceColItem,
      labels.balanceColStock,
      labels.balanceColStockTime,
      labels.balanceColSupply,
      labels.balanceColDemand,
      labels.balanceColNet,
      labels.balanceColStatus,
      labels.balanceColLineTime,
    ].forEach((h) => headTr.appendChild(el('th', '', h)));
    thead.appendChild(headTr);
    table.appendChild(thead);

    const tbody = document.createElement('tbody');
    rows.forEach((row) => {
      const tr = document.createElement('tr');
      tr.appendChild(el('td', '', row.item || '—'));
      tr.appendChild(el('td', '', row.stock === null || row.stock === undefined ? '—' : String(row.stock)));
      tr.appendChild(el('td', '', row.stock_time ? String(row.stock_time) : '—'));
      tr.appendChild(el('td', '', formatRateVal(row.supply)));
      tr.appendChild(el('td', '', formatRateVal(row.demand)));
      tr.appendChild(el('td', '', formatSignedRate(row.net)));
      const stTd = document.createElement('td');
      const stKey = row.status || 'Unknown';
      const pill = el('span', 'aogs-balance-pill', statusMap[stKey] || stKey);
      pill.dataset.status = stKey;
      stTd.appendChild(pill);
      tr.appendChild(stTd);
      tr.appendChild(el('td', '', row.line_time ? String(row.line_time) : '—'));
      tbody.appendChild(tr);
    });
    table.appendChild(tbody);
    tw.appendChild(table);
    wrap.appendChild(tw);
    return wrap;
  }

  function safeHexColor(raw) {
    const s = String(raw || '').trim();
    return /^#[0-9a-fA-F]{3,8}$/.test(s) ? s : '';
  }

  async function triggerResonanceMarketCheck() {
    const cfg = parseConfigName();
    if (!cfg || marketCheckBusy) return;
    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);
    marketCheckBusy = true;
    marketCheckMsg = '';
    marketCheckError = '';
    renderInlineTradePanels();
    try {
      const res = await aogsFetch('/api/aogs/resonance-market-check', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ config: cfg }),
      });
      const data = await res.json().catch(() => ({}));
      if (cfg !== parseConfigName()) return;
      if (!res.ok || !data.ok) throw new Error(data.error || `HTTP ${res.status}`);
      toolsData = data.config ? data : Object.assign({ config: cfg }, data);
      lastResonanceFetchAt = Date.now();
      toolsStatusMsg = '';
      marketCheckMsg = labels.tradeMarketCheckOk;
      renderOverviewResonanceStatus();
    } catch (err) {
      if (cfg !== parseConfigName()) return;
      marketCheckError = `${labels.loadFailed}${err && err.message ? err.message : err}`;
    } finally {
      marketCheckBusy = false;
      renderInlineTradePanels();
    }
  }

  function buildTradeMarketCard(market, labels, isLoading) {
    const card = el('div', 'aogs-trade-card');
    const head = el('div', 'aogs-trade-card-head');
    head.appendChild(el('div', 'aogs-trade-card-title', labels.tradeMarketCardTitle));
    const btn = el(
      'button',
      'aogs-q-primary-btn aogs-trade-check-btn',
      marketCheckBusy ? labels.tradeMarketChecking : labels.tradeMarketCheckBtn,
    );
    btn.type = 'button';
    btn.disabled = marketCheckBusy;
    btn.addEventListener('click', (e) => {
      e.stopPropagation();
      triggerResonanceMarketCheck();
    });
    head.appendChild(btn);
    card.appendChild(head);

    if (marketCheckMsg) {
      card.appendChild(el('div', 'aogs-remote-msg-ok', marketCheckMsg));
    } else if (marketCheckError) {
      card.appendChild(el('div', 'aogs-remote-msg-error', marketCheckError));
    }

    const summary = market && market.summary;
    if (summary && (summary.badge || (Array.isArray(summary.detail_lines) && summary.detail_lines.length))) {
      if (summary.badge) {
        const badge = el('div', 'aogs-trade-market-badge', summary.badge);
        const col = safeHexColor(summary.color);
        if (col) badge.style.color = col;
        card.appendChild(badge);
      }
      const linesWrap = el('div', 'aogs-trade-market-lines');
      (summary.detail_lines || []).forEach((ln) => {
        linesWrap.appendChild(el('div', 'aogs-trade-market-line', ln));
      });
      card.appendChild(linesWrap);
    } else {
      card.appendChild(el('div', 'aogs-q-muted', isLoading ? labels.loading : labels.tradeMarketEmpty));
    }
    return card;
  }

  function buildTradeProfitCard(profit, labels, isLoading) {
    const card = el('div', 'aogs-trade-card');
    const head = el('div', 'aogs-trade-card-head');
    head.appendChild(el('div', 'aogs-trade-card-title', labels.tradeProfitCardTitle));
    card.appendChild(head);

    if (!profit) {
      card.appendChild(el('div', 'aogs-q-muted', isLoading ? labels.loading : labels.toolsNoData));
      return card;
    }

    const fmtNum = (n) => Number(n || 0).toLocaleString();
    const todayCount = Number(profit.today_count || 0);
    const todayAvg = profit.today_avg !== undefined && profit.today_avg !== null
      ? Number(profit.today_avg)
      : (todayCount > 0 ? Math.round(Number(profit.today_total || 0) / todayCount) : 0);

    const hero = el('div', 'aogs-trade-profit-hero');
    hero.appendChild(el('span', '', '今日利润：'));
    hero.appendChild(el('strong', '', fmtNum(profit.today_total)));
    hero.appendChild(el(
      'span',
      '',
      `（${todayCount} 笔，均笔 ${fmtNum(todayAvg)}） ｜ 跑商：${fmtNum(profit.today_caravan)} ｜ 其中客运：${fmtNum(profit.today_passenger)} ｜ 监狱：${fmtNum(profit.today_prison)} ｜ 较前日：`,
    ));
    const todayDeltaSpan = el('span', 'aogs-trade-delta', profit.today_delta_text || '—');
    const todayDeltaColor = safeHexColor(profit.today_delta_color);
    if (todayDeltaColor) todayDeltaSpan.style.color = todayDeltaColor;
    hero.appendChild(todayDeltaSpan);
    card.appendChild(hero);

    const bestPart = Array.isArray(profit.best_day) && profit.best_day.length >= 2
      ? ` ｜ 最高单日：${profit.best_day[0]} (${fmtNum(profit.best_day[1])})`
      : '';
    card.appendChild(el(
      'div',
      'aogs-trade-profit-sub',
      `近30天累计：${fmtNum(profit.total_30d)}（${Number(profit.active_days || 0)} 天 / ${Number(profit.count_30d || 0)} 笔，日均 ${fmtNum(profit.avg_day_30d)}） ｜ 跑商：${fmtNum(profit.caravan_30d)} ｜ 客运：${fmtNum(profit.passenger_30d)} ｜ 监狱：${fmtNum(profit.prison_30d)}${bestPart}`,
    ));

    const todayRestockText = (profit.today_restock && profit.today_restock.text) || '0';
    const restock30Text = (profit.restock_30d && profit.restock_30d.text) || '0';
    card.appendChild(el(
      'div',
      'aogs-trade-profit-sub',
      `今日进货书：${todayRestockText} ｜ 近30天进货书：${restock30Text}`,
    ));

    const dailyRows = Array.isArray(profit.daily_rows) ? profit.daily_rows : [];
    const dailyDetails = document.createElement('details');
    dailyDetails.className = 'aogs-prison-details';
    dailyDetails.dataset.section = 'daily';
    dailyDetails.open = tradeDailyOpen;
    dailyDetails.addEventListener('toggle', () => {
      tradeDailyOpen = dailyDetails.open;
    });
    dailyDetails.appendChild(el('summary', 'aogs-prison-summary', `${labels.tradeDailySummaryTitle}（${dailyRows.length} 天）`));
    const dailyBody = el('div', 'aogs-prison-details-body');
    if (dailyRows.length) {
      const tw = el('div', 'aogs-prison-table-wrap');
      const table = el('table', 'aogs-prison-table');
      const thead = document.createElement('thead');
      const headTr = document.createElement('tr');
      [
        labels.tradeColDate,
        labels.tradeColCount,
        labels.tradeColTotal,
        labels.tradeColCaravan,
        labels.tradeColPassenger,
        labels.tradeColPrison,
        labels.tradeColRestock,
        labels.tradeColDelta,
      ].forEach((h) => headTr.appendChild(el('th', '', h)));
      thead.appendChild(headTr);
      table.appendChild(thead);
      const tbody = document.createElement('tbody');
      dailyRows.forEach((row) => {
        const tr = document.createElement('tr');
        tr.appendChild(el('td', '', row.date || '—'));
        tr.appendChild(el('td', '', String(row.count ?? 0)));
        tr.appendChild(el('td', '', fmtNum(row.total)));
        tr.appendChild(el('td', '', fmtNum(row.caravan_total)));
        tr.appendChild(el('td', '', fmtNum(row.passenger_total)));
        tr.appendChild(el('td', '', fmtNum(row.prison_total)));
        tr.appendChild(el('td', '', (row.caravan_restock && row.caravan_restock.text) || '—'));
        const deltaTd = document.createElement('td');
        const deltaSpan = el('span', 'aogs-trade-delta', row.delta_text || '—');
        const deltaCol = safeHexColor(row.delta_color);
        if (deltaCol) deltaSpan.style.color = deltaCol;
        deltaTd.appendChild(deltaSpan);
        tr.appendChild(deltaTd);
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      tw.appendChild(table);
      dailyBody.appendChild(tw);
    } else {
      dailyBody.appendChild(el('div', 'aogs-q-muted', labels.toolsNoData));
    }
    dailyDetails.appendChild(dailyBody);
    card.appendChild(dailyDetails);

    const todayTrades = Array.isArray(profit.today_trades) ? profit.today_trades : [];
    if (todayTrades.length) {
      const todayDetails = document.createElement('details');
      todayDetails.className = 'aogs-prison-details';
      todayDetails.dataset.section = 'today';
      todayDetails.open = tradeTodayOpen;
      todayDetails.addEventListener('toggle', () => {
        tradeTodayOpen = todayDetails.open;
      });
      todayDetails.appendChild(el('summary', 'aogs-prison-summary', `${labels.tradeTodayDetailsTitle}（${todayTrades.length} 笔）`));
      const todayBody = el('div', 'aogs-prison-details-body');
      const tw = el('div', 'aogs-prison-table-wrap');
      const table = el('table', 'aogs-prison-table');
      const thead = document.createElement('thead');
      const headTr = document.createElement('tr');
      [
        labels.tradeColTime,
        labels.tradeColKind,
        labels.tradeColRoute,
        labels.tradeColProfit,
        labels.tradeColRestock,
      ].forEach((h) => headTr.appendChild(el('th', '', h)));
      thead.appendChild(headTr);
      table.appendChild(thead);
      const tbody = document.createElement('tbody');
      todayTrades.forEach((t) => {
        const tr = document.createElement('tr');
        const kind = t.kind === 'passenger'
          ? labels.tradeKindPassenger
          : (t.kind === 'prison' ? labels.tradeKindPrison : labels.tradeKindCaravan);
        const routeTxt = t.order
          ? String(t.order)
          : ([t.from, t.to].filter(Boolean).join(' → ') || '—');
        const profitNum = Number(t.profit || 0);
        const profitTxt = `${profitNum >= 0 ? '+' : ''}${profitNum.toLocaleString()}${t.estimated ? ' (估)' : ''}`;
        tr.appendChild(el('td', '', t.time || '—'));
        tr.appendChild(el('td', '', kind));
        tr.appendChild(el('td', '', routeTxt));
        tr.appendChild(el('td', '', profitTxt));
        tr.appendChild(el('td', '', t.restock_used !== undefined && t.restock_used !== null ? String(t.restock_used) : '—'));
        tbody.appendChild(tr);
      });
      table.appendChild(tbody);
      tw.appendChild(table);
      todayBody.appendChild(tw);
      todayDetails.appendChild(todayBody);
      card.appendChild(todayDetails);
    }

    return card;
  }

  function renderInlineTradePanels() {
    const cfg = parseConfigName();
    if (!cfg) return;
    const host = document.querySelector('[data-group-key="card-ResonanceTrade-ResonanceTrade"] [data-slot="card"]');
    if (!host) return;

    const panel = mountInlineCardPanel(host, 'aogs-trade-inline-panel', 'top');

    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);
    const dataForCfg = toolsData && (!toolsData.config || toolsData.config === cfg) ? toolsData : null;
    const dataSig = resonanceStatusSignature(dataForCfg);
    const sig = `${cfg}|${lang}|${toolsLoading ? 1 : 0}|${marketCheckBusy ? 1 : 0}|${marketCheckMsg}|${marketCheckError}|${toolsStatusMsg}|${dataSig}`;

    if (panel.dataset.sig !== sig) {
      const prevDaily = panel.querySelector('details.aogs-prison-details[data-section="daily"]');
      const prevToday = panel.querySelector('details.aogs-prison-details[data-section="today"]');
      if (prevDaily) tradeDailyOpen = !!prevDaily.open;
      if (prevToday) tradeTodayOpen = !!prevToday.open;
      const snapshotScroll = (root) => {
        if (!root) return null;
        const bodyEl = root.querySelector('.aogs-prison-details-body');
        const tables = Array.from(root.querySelectorAll('.aogs-prison-table-wrap')).map((tw) => ({
          top: tw.scrollTop || 0,
          left: tw.scrollLeft || 0,
        }));
        return {
          bodyTop: bodyEl ? (bodyEl.scrollTop || 0) : 0,
          bodyLeft: bodyEl ? (bodyEl.scrollLeft || 0) : 0,
          tables,
        };
      };
      const prevDailyScroll = snapshotScroll(prevDaily);
      const prevTodayScroll = snapshotScroll(prevToday);

      panel.dataset.sig = sig;
      panel.innerHTML = '';
      panel.appendChild(buildTradeMarketCard(dataForCfg && dataForCfg.market, labels, toolsLoading && !dataForCfg));
      panel.appendChild(buildTradeProfitCard(dataForCfg && dataForCfg.profit, labels, toolsLoading && !dataForCfg));

      const restoreScroll = (root, snap) => {
        if (!root || !snap) return;
        const bodyEl = root.querySelector('.aogs-prison-details-body');
        if (bodyEl) {
          bodyEl.scrollTop = snap.bodyTop;
          bodyEl.scrollLeft = snap.bodyLeft;
        }
        const tables = root.querySelectorAll('.aogs-prison-table-wrap');
        snap.tables.forEach((pos, idx) => {
          if (tables[idx]) {
            tables[idx].scrollTop = pos.top;
            tables[idx].scrollLeft = pos.left;
          }
        });
      };
      restoreScroll(panel.querySelector('details.aogs-prison-details[data-section="daily"]'), prevDailyScroll);
      restoreScroll(panel.querySelector('details.aogs-prison-details[data-section="today"]'), prevTodayScroll);
    }

    if (!dataForCfg && !authExpired && (!toolsLoading || resonanceInFlightCfg !== cfg)) {
      loadResonanceStatus(false);
    }
  }

  function renderInlinePrisonPanels() {
    const cfg = parseConfigName();
    if (!cfg) return;
    const host = document.querySelector('[data-group-key="card-ResonancePrison-ResonancePrison"] [data-slot="card"]');
    if (!host) return;

    const panel = mountInlineCardPanel(host, 'aogs-prison-inline-panel', 'top');

    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);
    const dataForCfg = toolsData && (!toolsData.config || toolsData.config === cfg) ? toolsData : null;
    const dataSig = resonanceStatusSignature(dataForCfg);
    const sig = `${cfg}|${lang}|${toolsLoading ? 1 : 0}|${toolsStatusMsg}|${dataSig}`;

    if (panel.dataset.sig !== sig) {
      const prevStatusDetails = panel.querySelector(':scope > details.aogs-prison-details[data-section="status"]');
      const prevCandDetails = panel.querySelector('details.aogs-prison-subdetails[data-section="candidates"]');
      const prevBalanceDetails = panel.querySelector(':scope > details.aogs-prison-details[data-section="balance"]');
      if (prevStatusDetails) prisonStatusOpen = !!prevStatusDetails.open;
      if (prevCandDetails) prisonCandidatesOpen = !!prevCandDetails.open;
      if (prevBalanceDetails) rawBalanceOpen = !!prevBalanceDetails.open;
      const snapshotScroll = (root) => {
        if (!root) return null;
        const bodyEl = root.querySelector('.aogs-prison-details-body');
        const tables = Array.from(root.querySelectorAll('.aogs-prison-table-wrap')).map((tw) => ({
          top: tw.scrollTop || 0,
          left: tw.scrollLeft || 0,
        }));
        return {
          bodyTop: bodyEl ? (bodyEl.scrollTop || 0) : 0,
          bodyLeft: bodyEl ? (bodyEl.scrollLeft || 0) : 0,
          tables,
        };
      };
      const prevPanelScrollTop = panel.scrollTop || 0;
      const prevPanelScrollLeft = panel.scrollLeft || 0;
      const prevStatusScroll = snapshotScroll(prevStatusDetails);
      const prevBalanceScroll = snapshotScroll(prevBalanceDetails);

      panel.dataset.sig = sig;
      panel.innerHTML = '';

      const actions = el('div', 'aogs-prison-inline-actions');
      const refreshBtn = el(
        'button',
        'aogs-q-action-btn aogs-ovr-refresh-btn',
        toolsLoading ? labels.loading : labels.refreshBtn,
      );
      refreshBtn.type = 'button';
      refreshBtn.disabled = toolsLoading;
      refreshBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        loadResonanceStatus(true);
      });
      actions.appendChild(refreshBtn);
      if (toolsStatusMsg) {
        actions.appendChild(el('span', 'aogs-q-status-note', toolsStatusMsg));
      }
      panel.appendChild(actions);

      const statusDetails = document.createElement('details');
      statusDetails.className = 'aogs-prison-details';
      statusDetails.dataset.section = 'status';
      statusDetails.open = prisonStatusOpen;
      statusDetails.addEventListener('toggle', () => {
        prisonStatusOpen = statusDetails.open;
      });
      statusDetails.appendChild(el('summary', 'aogs-prison-summary', labels.toolsPrisonTitle));
      statusDetails.appendChild(buildPrisonStatusDetails(dataForCfg && dataForCfg.prison, labels));
      panel.appendChild(statusDetails);

      const balanceDetails = document.createElement('details');
      balanceDetails.className = 'aogs-prison-details';
      balanceDetails.dataset.section = 'balance';
      balanceDetails.open = rawBalanceOpen;
      balanceDetails.addEventListener('toggle', () => {
        rawBalanceOpen = balanceDetails.open;
      });
      balanceDetails.appendChild(el('summary', 'aogs-prison-summary', labels.toolsRawBalanceTitle));
      balanceDetails.appendChild(buildRawBalanceDetails(dataForCfg && dataForCfg.raw_balance, labels));
      panel.appendChild(balanceDetails);

      const restoreScroll = (root, snap) => {
        if (!root || !snap) return;
        const bodyEl = root.querySelector('.aogs-prison-details-body');
        if (bodyEl) {
          bodyEl.scrollTop = snap.bodyTop;
          bodyEl.scrollLeft = snap.bodyLeft;
        }
        const tables = root.querySelectorAll('.aogs-prison-table-wrap');
        snap.tables.forEach((pos, idx) => {
          if (tables[idx]) {
            tables[idx].scrollTop = pos.top;
            tables[idx].scrollLeft = pos.left;
          }
        });
      };
      panel.scrollTop = prevPanelScrollTop;
      panel.scrollLeft = prevPanelScrollLeft;
      restoreScroll(statusDetails, prevStatusScroll);
      restoreScroll(balanceDetails, prevBalanceScroll);
    }

    if (!dataForCfg && !authExpired && (!toolsLoading || resonanceInFlightCfg !== cfg)) {
      loadResonanceStatus(false);
    }
  }

  async function triggerResonanceMaterialRecheck() {
    const cfg = parseConfigName();
    if (!cfg || plannerRecheckBusy) return;
    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);
    plannerRecheckBusy = true;
    plannerRecheckMsg = '';
    plannerRecheckError = '';
    renderInlineMaterialPlannerPanel();
    try {
      const res = await aogsFetch('/api/aogs/resonance-material-recheck', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ config: cfg }),
      });
      const data = await res.json().catch(() => ({}));
      if (cfg !== parseConfigName()) return;
      if (!res.ok || !data.ok) throw new Error(data.error || `HTTP ${res.status}`);
      toolsData = data.config ? data : Object.assign({ config: cfg }, data);
      lastResonanceFetchAt = Date.now();
      toolsStatusMsg = '';
      plannerRecheckMsg = labels.plannerRecheckQueued;
      renderOverviewResonanceStatus();
    } catch (err) {
      if (cfg !== parseConfigName()) return;
      plannerRecheckError = `${labels.loadFailed}${err && err.message ? err.message : err}`;
    } finally {
      plannerRecheckBusy = false;
      renderInlineMaterialPlannerPanel();
    }
  }

  function renderInlineMaterialPlannerPanel() {
    const cfg = parseConfigName();
    if (!cfg) return;
    const host = document.querySelector('[data-group-key="card-ResonanceMaterialPlanner-ResonanceMaterialPlanner"] [data-slot="card"]');
    if (!host) return;

    const panel = mountInlineCardPanel(host, 'aogs-planner-inline-panel', 'bottom');

    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);
    const dataForCfg = toolsData && (!toolsData.config || toolsData.config === cfg) ? toolsData : null;
    const dataSig = resonanceStatusSignature(dataForCfg);
    const sig = `${cfg}|${lang}|${toolsLoading ? 1 : 0}|${plannerRecheckBusy ? 1 : 0}|${plannerRecheckMsg}|${plannerRecheckError}|${toolsStatusMsg}|${dataSig}`;

    if (panel.dataset.sig !== sig) {
      const prevProg = panel.querySelector(':scope > details.aogs-prison-details[data-section="progress"]');
      const prevCat = panel.querySelector(':scope > details.aogs-prison-details[data-section="catalog"]');
      if (prevProg) plannerProgressOpen = !!prevProg.open;
      if (prevCat) plannerCatalogOpen = !!prevCat.open;

      panel.dataset.sig = sig;
      panel.innerHTML = '';

      const actions = el('div', 'aogs-prison-inline-actions');
      const recheckBtn = el(
        'button',
        'aogs-q-primary-btn aogs-planner-recheck-btn',
        plannerRecheckBusy ? labels.plannerRechecking : labels.plannerRecheckBtn,
      );
      recheckBtn.type = 'button';
      recheckBtn.disabled = plannerRecheckBusy;
      recheckBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        triggerResonanceMaterialRecheck();
      });
      actions.appendChild(recheckBtn);

      const refreshBtn = el(
        'button',
        'aogs-q-action-btn aogs-ovr-refresh-btn',
        toolsLoading ? labels.loading : labels.refreshBtn,
      );
      refreshBtn.type = 'button';
      refreshBtn.disabled = toolsLoading;
      refreshBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        loadResonanceStatus(true);
      });
      actions.appendChild(refreshBtn);

      const planner = dataForCfg && dataForCfg.material_planner;
      if (plannerRecheckMsg) {
        actions.appendChild(el('span', 'aogs-remote-msg-ok', plannerRecheckMsg));
      } else if (plannerRecheckError) {
        actions.appendChild(el('span', 'aogs-remote-msg-error', plannerRecheckError));
      } else if (planner && planner.recheck_pending) {
        actions.appendChild(el('span', 'aogs-q-status-note', labels.plannerRecheckQueued));
      } else if (toolsStatusMsg) {
        actions.appendChild(el('span', 'aogs-q-status-note', toolsStatusMsg));
      }
      panel.appendChild(actions);

      const progDetails = document.createElement('details');
      progDetails.className = 'aogs-prison-details';
      progDetails.dataset.section = 'progress';
      progDetails.open = plannerProgressOpen;
      progDetails.addEventListener('toggle', () => {
        plannerProgressOpen = progDetails.open;
      });
      progDetails.appendChild(el('summary', 'aogs-prison-summary', labels.plannerProgressTitle));

      const progBody = el('div', 'aogs-prison-details-body');
      const statusMap = labels.plannerStatusMap || {};
      const stageMap = labels.plannerStageMap || {};
      if (!planner) {
        progBody.appendChild(el('div', 'aogs-q-muted', toolsLoading ? labels.loading : labels.plannerEmpty));
      } else if (planner.invalid_line) {
        const msg = typeof labels.plannerInvalidLine === 'function'
          ? labels.plannerInvalidLine(planner.invalid_line)
          : (planner.error || String(planner.invalid_line));
        progBody.appendChild(el('div', 'aogs-remote-msg-error', msg));
      } else if (planner.error) {
        progBody.appendChild(el('div', 'aogs-remote-msg-error', String(planner.error)));
      } else if (Array.isArray(planner.rows) && planner.rows.length > 0) {
        if (planner.day) {
          progBody.appendChild(el('div', 'aogs-q-muted aogs-prison-meta', String(planner.day)));
        }
        const tw = el('div', 'aogs-prison-table-wrap');
        const table = el('table', 'aogs-prison-table');
        const thead = document.createElement('thead');
        const headTr = document.createElement('tr');
        [
          labels.plannerColStage,
          labels.plannerColMaterial,
          labels.plannerColOwned,
          labels.plannerColTarget,
          labels.plannerColStatus,
        ].forEach((h) => headTr.appendChild(el('th', '', h)));
        thead.appendChild(headTr);
        table.appendChild(thead);
        const tbody = document.createElement('tbody');
        planner.rows.forEach((row) => {
          const tr = document.createElement('tr');
          const stageTxt = stageMap[row.stage] || row.stage || '—';
          const nameTxt = lang === 'en-US' ? (row.label_en || row.label || row.key) : (row.label || row.key);
          const ownedTxt = row.owned === null || row.owned === undefined ? '?' : String(row.owned);
          const stKey = row.status || 'Pending';
          tr.appendChild(el('td', '', stageTxt));
          tr.appendChild(el('td', '', nameTxt));
          tr.appendChild(el('td', '', ownedTxt));
          tr.appendChild(el('td', '', String(row.target ?? 0)));
          const stTd = document.createElement('td');
          const pill = el('span', 'aogs-balance-pill', statusMap[stKey] || stKey);
          pill.dataset.status = stKey === 'Complete'
            ? 'Surplus'
            : (stKey === 'Defeat' || stKey === 'Unavailable' || stKey === 'NoClarity' || stKey === 'Interrupted')
              ? 'Deficit'
              : (stKey === 'Scanning' || stKey === 'Fighting' || stKey === 'Verify')
                ? 'Balanced'
                : 'Idle';
          stTd.appendChild(pill);
          tr.appendChild(stTd);
          tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        tw.appendChild(table);
        progBody.appendChild(tw);
      } else {
        progBody.appendChild(el('div', 'aogs-q-muted', labels.plannerEmpty));
      }
      progDetails.appendChild(progBody);
      panel.appendChild(progDetails);

      const catDetails = document.createElement('details');
      catDetails.className = 'aogs-prison-details';
      catDetails.dataset.section = 'catalog';
      catDetails.open = plannerCatalogOpen;
      catDetails.addEventListener('toggle', () => {
        plannerCatalogOpen = catDetails.open;
      });
      catDetails.appendChild(el('summary', 'aogs-prison-summary', labels.plannerCatalogTitle));
      const catBody = el('div', 'aogs-prison-details-body');
      if (labels.plannerCatalogHelp) {
        catBody.appendChild(el('div', 'aogs-q-muted aogs-balance-help', labels.plannerCatalogHelp));
      }
      const catalog = planner && Array.isArray(planner.catalog) ? planner.catalog : [];
      if (catalog.length > 0) {
        const tw = el('div', 'aogs-prison-table-wrap');
        const table = el('table', 'aogs-prison-table');
        const thead = document.createElement('thead');
        const headTr = document.createElement('tr');
        [labels.plannerColStage, labels.plannerColMaterial, labels.plannerColKey].forEach((h) => headTr.appendChild(el('th', '', h)));
        thead.appendChild(headTr);
        table.appendChild(thead);
        const tbody = document.createElement('tbody');
        catalog.forEach((item) => {
          const tr = document.createElement('tr');
          const stageTxt = stageMap[item.stage] || item.stage || '—';
          const nameTxt = lang === 'en-US' ? (item.name_en || item.name_zh || item.key) : (item.name_zh || item.name_en || item.key);
          tr.appendChild(el('td', '', stageTxt));
          tr.appendChild(el('td', '', nameTxt));
          tr.appendChild(el('td', '', String(item.key || '')));
          tbody.appendChild(tr);
        });
        table.appendChild(tbody);
        tw.appendChild(table);
        catBody.appendChild(tw);
      } else {
        catBody.appendChild(el('div', 'aogs-q-muted', labels.toolsNoData));
      }
      catDetails.appendChild(catBody);
      panel.appendChild(catDetails);
    }

    if (!dataForCfg && !authExpired && (!toolsLoading || resonanceInFlightCfg !== cfg)) {
      loadResonanceStatus(false);
    }
  }

  function renderInlineDispatchPanel() {
    const cfg = parseConfigName();
    if (!cfg) return;
    const host = document.querySelector('[data-group-key="card-ResonanceDispatch-ResonanceDispatch"] [data-slot="card"]');
    if (!host) return;

    const panel = mountInlineCardPanel(host, 'aogs-dispatch-inline-panel', 'bottom');

    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);
    const dataForCfg = toolsData && (!toolsData.config || toolsData.config === cfg) ? toolsData : null;
    const dataSig = resonanceStatusSignature(dataForCfg);
    const sig = `${cfg}|${lang}|${toolsLoading ? 1 : 0}|${dataSig}`;

    if (panel.dataset.sig !== sig) {
      const prev = panel.querySelector(':scope > details.aogs-prison-details[data-section="stock"]');
      if (prev) dispatchStockOpen = !!prev.open;

      panel.dataset.sig = sig;
      panel.innerHTML = '';

      const details = document.createElement('details');
      details.className = 'aogs-prison-details';
      details.dataset.section = 'stock';
      details.open = dispatchStockOpen;
      details.addEventListener('toggle', () => {
        dispatchStockOpen = details.open;
      });
      details.appendChild(el('summary', 'aogs-prison-summary', labels.dispatchStockTitle));

      const body = el('div', 'aogs-prison-details-body');
      const dispatch = dataForCfg && dataForCfg.dispatch;
      if (dispatch && dispatch.stock) {
        if (dispatch.uncertain && labels.dispatchUncertainHint) {
          body.appendChild(el('div', 'aogs-dispatch-uncertain', labels.dispatchUncertainHint));
        }
        const dMap = labels.dispatchLabels || {};
        const grid = el('div', 'aogs-dispatch-stock-grid');
        ['drill', 'enhance', 'collect', 'materialize'].forEach((k) => {
          const item = el('div', 'aogs-dispatch-stock-item');
          item.appendChild(el('span', 'aogs-dispatch-stock-label', dMap[k] || k));
          const val = dispatch.stock[k];
          item.appendChild(el('span', 'aogs-dispatch-stock-value', val === null || val === undefined ? '—' : String(val)));
          grid.appendChild(item);
        });
        body.appendChild(grid);
        const metaParts = [];
        if (dispatch.day) metaParts.push(String(dispatch.day));
        if (dispatch.updated_at) metaParts.push(String(dispatch.updated_at));
        if (metaParts.length) {
          body.appendChild(el('div', 'aogs-q-muted aogs-prison-meta', metaParts.join(' · ')));
        }
      } else {
        body.appendChild(el('div', 'aogs-q-muted', toolsLoading ? labels.loading : labels.toolsNoData));
      }
      details.appendChild(body);
      panel.appendChild(details);
    }

    if (!dataForCfg && !authExpired && (!toolsLoading || resonanceInFlightCfg !== cfg)) {
      loadResonanceStatus(false);
    }
  }

  function renderInlineWinterTowerPanel() {
    const cfg = parseConfigName();
    if (!cfg) return;
    const host = document.querySelector('[data-group-key="card-ResonanceWinterTower-ResonanceWinterTower"] [data-slot="card"]');
    if (!host) return;

    const panel = mountInlineCardPanel(host, 'aogs-wt-inline-panel', 'top');

    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);
    const dataForCfg = toolsData && (!toolsData.config || toolsData.config === cfg) ? toolsData : null;
    const dataSig = resonanceStatusSignature(dataForCfg);
    const sig = `${cfg}|${lang}|${toolsLoading ? 1 : 0}|${dataSig}`;

    if (panel.dataset.sig !== sig) {
      const prev = panel.querySelector(':scope > details.aogs-prison-details[data-section="wt"]');
      if (prev) winterTowerOpen = !!prev.open;

      panel.dataset.sig = sig;
      panel.innerHTML = '';

      const details = document.createElement('details');
      details.className = 'aogs-prison-details';
      details.dataset.section = 'wt';
      details.open = winterTowerOpen;
      details.addEventListener('toggle', () => {
        winterTowerOpen = details.open;
      });
      details.appendChild(el('summary', 'aogs-prison-summary', labels.winterTowerTitle));

      const body = el('div', 'aogs-prison-details-body');
      const wt = dataForCfg && dataForCfg.winter_tower;
      if (wt && wt.has_data) {
        if (wt.depth_text) body.appendChild(el('div', 'aogs-q-kv-text', wt.depth_text));
        if (wt.action) body.appendChild(el('div', 'aogs-q-muted', wt.action));
        if (wt.stats_line) body.appendChild(el('div', 'aogs-q-muted', wt.stats_line));
        if (wt.runs_line) body.appendChild(el('div', 'aogs-q-kv-text', wt.runs_line));
        if (wt.updated_text) body.appendChild(el('div', 'aogs-q-muted', wt.updated_text));
      } else {
        body.appendChild(el('div', 'aogs-q-muted', toolsLoading ? labels.loading : labels.toolsNoData));
      }
      details.appendChild(body);
      panel.appendChild(details);
    }

    if (!dataForCfg && !authExpired && (!toolsLoading || resonanceInFlightCfg !== cfg)) {
      loadResonanceStatus(false);
    }
  }

  function resonanceStatusSignature(data) {
    if (!data) return 'none';
    try {
      const pr = data.prison || null;
      const rb = Array.isArray(data.raw_balance) ? data.raw_balance : [];
      return JSON.stringify({
        c: data.config || '',
        m: data.market || null,
        p: data.profit || null,
        d: data.dispatch || null,
        mp: data.material_planner || null,
        wt: data.winter_tower || null,
        pr: pr
          ? {
            h: !!pr.has_data,
            u: pr.updated_text || '',
            ml: pr.meta_line || '',
            tp: pr.today_prison ?? 0,
            ol: pr.overview_lines || [],
            aw: (pr.active_workshops || []).map((w) => [
              w.room || '',
              w.item || '',
              w.output ?? '',
              w.tier_label || '',
              w.eta || '',
              !!w.done,
            ]),
            ar: (pr.active_raw || []).map((r) => [
              r.room || '',
              r.item || '',
              r.qty_text || '',
              r.speed_label || '',
              r.eta || '',
              !!r.done,
            ]),
            wo: (pr.weekly_orders || []).map((w) => [
              w.name || '',
              w.progress_text || '',
              w.stock ?? 0,
              w.status || '',
              w.accepted === false ? 0 : 1,
            ]),
            do: (pr.daily_orders || []).map((d) => [
              d.name || '',
              d.amount ?? 0,
              d.stock ?? 0,
              d.status || '',
            ]),
          }
          : null,
        rb: rb.map((r) => `${r.item}|${r.stock}|${r.stock_time || ''}|${r.supply}|${r.demand}|${r.net}|${r.status}|${r.line_time || ''}`),
      });
    } catch {
      return String(Date.now());
    }
  }

  function buildResonanceStatusBody(labels, data) {
    const grid = el('div', 'aogs-ovr-grid');
    if (toolsLoading && !data) {
      grid.appendChild(el('div', 'aogs-q-muted', labels.loading));
      return grid;
    }

    const marketCard = el('div', 'aogs-ovr-card');
    marketCard.appendChild(el('div', 'aogs-ovr-card-head', labels.toolsMarketTitle));
    const summary = data && data.market && data.market.summary;
    if (summary) {
      if (summary.badge) marketCard.appendChild(el('div', 'aogs-q-badge-line', summary.badge));
      if (summary.overview_line) marketCard.appendChild(el('div', 'aogs-q-kv-text', summary.overview_line));
      for (const ln of (summary.detail_lines || []).slice(0, 4)) {
        marketCard.appendChild(el('div', 'aogs-q-muted', ln));
      }
    } else {
      marketCard.appendChild(el('div', 'aogs-q-muted', labels.toolsNoData));
    }
    grid.appendChild(marketCard);

    const profitCard = el('div', 'aogs-ovr-card');
    profitCard.appendChild(el('div', 'aogs-ovr-card-head', labels.toolsProfitTitle));
    const profit = data && data.profit;
    if (profit && (profit.today_count > 0 || profit.active_days > 0)) {
      if (profit.overview_line) profitCard.appendChild(el('div', 'aogs-q-kv-text', profit.overview_line));
      profitCard.appendChild(el(
        'div',
        'aogs-q-muted',
        `30d: ${Number(profit.total_30d || 0).toLocaleString()} (${profit.active_days || 0}d, avg ${Number(profit.avg_day_30d || 0).toLocaleString()})`,
      ));
      for (const row of (profit.daily_rows || []).slice(0, 5)) {
        profitCard.appendChild(el('div', 'aogs-q-kv-row', `${row.date}: ${Number(row.total || 0).toLocaleString()}`));
      }
    } else {
      profitCard.appendChild(el('div', 'aogs-q-muted', labels.toolsNoData));
    }
    grid.appendChild(profitCard);

    const dispatchCard = el('div', 'aogs-ovr-card');
    dispatchCard.appendChild(el('div', 'aogs-ovr-card-head', labels.toolsDispatchTitle));
    const dispatch = data && data.dispatch;
    if (dispatch && dispatch.stock) {
      const dMap = labels.dispatchLabels || {};
      const parts = Object.entries(dispatch.stock).map(([k, v]) => `${dMap[k] || k}: ${v}`);
      dispatchCard.appendChild(el('div', 'aogs-q-kv-text', parts.join(' · ')));
      if (dispatch.updated_at || dispatch.day) {
        dispatchCard.appendChild(el('div', 'aogs-q-muted', String(dispatch.updated_at || dispatch.day)));
      }
    } else {
      dispatchCard.appendChild(el('div', 'aogs-q-muted', labels.toolsNoData));
    }
    grid.appendChild(dispatchCard);

    const plannerCard = el('div', 'aogs-ovr-card');
    plannerCard.appendChild(el('div', 'aogs-ovr-card-head', labels.toolsPlannerTitle));
    const planner = data && data.material_planner;
    if (planner && planner.invalid_line && typeof labels.plannerInvalidLine === 'function') {
      plannerCard.appendChild(el('div', 'aogs-remote-msg-error', labels.plannerInvalidLine(planner.invalid_line)));
    } else if (planner && Array.isArray(planner.rows) && planner.rows.length > 0) {
      const lang = (latestData && latestData.lang) || detectLang();
      const statusMap = labels.plannerStatusMap || {};
      for (const row of planner.rows.slice(0, 6)) {
        const ownedTxt = row.owned === null || row.owned === undefined ? '?' : String(row.owned);
        const nameTxt = lang === 'en-US' ? (row.label_en || row.label || row.key) : (row.label || row.key);
        const stTxt = statusMap[row.status] || row.status;
        plannerCard.appendChild(el('div', 'aogs-q-kv-row', `${nameTxt}: ${ownedTxt} / ${row.target} (${stTxt})`));
      }
    } else {
      plannerCard.appendChild(el('div', 'aogs-q-muted', (planner && planner.error) || labels.toolsNoData));
    }
    grid.appendChild(plannerCard);

    const wtCard = el('div', 'aogs-ovr-card');
    wtCard.appendChild(el('div', 'aogs-ovr-card-head', labels.toolsWinterTitle));
    const wt = data && data.winter_tower;
    if (wt && wt.has_data) {
      if (wt.depth_text) wtCard.appendChild(el('div', 'aogs-q-kv-text', wt.depth_text));
      if (wt.action) wtCard.appendChild(el('div', 'aogs-q-muted', wt.action));
      if (wt.runs_line) wtCard.appendChild(el('div', 'aogs-q-muted', wt.runs_line));
      if (wt.updated_text) wtCard.appendChild(el('div', 'aogs-q-muted', wt.updated_text));
    } else {
      wtCard.appendChild(el('div', 'aogs-q-muted', labels.toolsNoData));
    }
    grid.appendChild(wtCard);

    const prisonCard = el('div', 'aogs-ovr-card');
    prisonCard.appendChild(el('div', 'aogs-ovr-card-head', labels.toolsPrisonShortTitle));
    const prison = data && data.prison;
    if (prison && prison.has_data) {
      if (prison.meta_line) prisonCard.appendChild(el('div', 'aogs-q-kv-text', prison.meta_line));
      for (const ln of (prison.overview_lines || []).slice(0, 4)) {
        prisonCard.appendChild(el('div', 'aogs-q-muted', ln));
      }
      if (prison.updated_text) prisonCard.appendChild(el('div', 'aogs-q-muted', prison.updated_text));
    } else {
      prisonCard.appendChild(el('div', 'aogs-q-muted', labels.toolsNoData));
    }
    grid.appendChild(prisonCard);

    const balanceCard = el('div', 'aogs-ovr-card');
    balanceCard.appendChild(el('div', 'aogs-ovr-card-head', labels.toolsRawBalanceTitle));
    const rbRows = data && Array.isArray(data.raw_balance) ? data.raw_balance : [];
    if (rbRows.length > 0) {
      const rank = { Deficit: 0, Surplus: 1, Balanced: 2, Unknown: 3, Idle: 4 };
      const sorted = rbRows
        .slice()
        .sort((a, b) => (rank[a.status] ?? 9) - (rank[b.status] ?? 9));
      const active = sorted.filter((r) => r.status !== 'Idle');
      const shown = (active.length ? active : sorted).slice(0, 6);
      const statusMap = labels.balanceStatusMap || {};
      shown.forEach((r) => {
        const stKey = r.status || 'Unknown';
        const stLabel = statusMap[stKey] || stKey;
        const rateTxt = r.net !== null && r.net !== undefined ? `${formatSignedRate(r.net)}/h` : '—';
        const rowEl = el('div', 'aogs-q-kv-row');
        rowEl.appendChild(el('span', '', `${r.item}: ${rateTxt}`));
        const pill = el('span', 'aogs-balance-pill', stLabel);
        pill.dataset.status = stKey;
        rowEl.appendChild(pill);
        balanceCard.appendChild(rowEl);
      });
    } else {
      balanceCard.appendChild(el('div', 'aogs-q-muted', labels.toolsNoData));
    }
    grid.appendChild(balanceCard);

    return grid;
  }

  function renderOverviewResonanceStatus() {
    const cfg = parseConfigName();
    if (!cfg) return;
    const section = document.querySelector('section.aogs-games');
    if (!section) return;

    section.classList.add('aogs-games-replaced');

    let wrap = section.querySelector(':scope > .aogs-overview-resonance');
    if (!wrap) {
      wrap = el('div', 'aogs-overview-resonance');
      section.appendChild(wrap);
    }

    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);
    const dataForCfg = toolsData && (!toolsData.config || toolsData.config === cfg) ? toolsData : null;
    const dataSig = resonanceStatusSignature(dataForCfg);
    const sig = `${cfg}|${lang}|${toolsLoading ? 1 : 0}|${authExpired ? 1 : 0}|${toolsStatusMsg}|${dataSig}`;

    if (wrap.dataset.sig !== sig) {
      const prevBody = wrap.querySelector(':scope > .aogs-ovr-body');
      const prevScrollTop = prevBody ? prevBody.scrollTop : 0;
      const prevScrollLeft = prevBody ? prevBody.scrollLeft : 0;
      const prevWrapScrollTop = wrap.scrollTop || 0;
      const prevWrapScrollLeft = wrap.scrollLeft || 0;
      wrap.dataset.sig = sig;
      wrap.innerHTML = '';

      const head = el('div', 'aogs-ovr-head');
      const headLeft = el('div', 'aogs-ovr-head-left');
      headLeft.appendChild(el('h2', 'aogs-ovr-title', labels.toolsResonanceTitle));
      if (toolsStatusMsg) {
        headLeft.appendChild(el('span', 'aogs-q-status-note aogs-ovr-status', toolsStatusMsg));
      }
      if (authExpired) {
        const reloginBtn = el('button', 'aogs-q-action-btn aogs-ovr-relogin-btn', labels.reloginBtn);
        reloginBtn.type = 'button';
        reloginBtn.addEventListener('click', (e) => {
          e.stopPropagation();
          triggerRelogin();
        });
        headLeft.appendChild(reloginBtn);
      }
      head.appendChild(headLeft);

      const refreshBtn = el(
        'button',
        'aogs-q-action-btn aogs-ovr-refresh-btn',
        toolsLoading ? labels.loading : labels.refreshBtn,
      );
      refreshBtn.type = 'button';
      refreshBtn.disabled = toolsLoading;
      refreshBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        loadResonanceStatus(true);
      });
      head.appendChild(refreshBtn);
      wrap.appendChild(head);

      const body = el('div', 'aogs-ovr-body');
      body.appendChild(buildResonanceStatusBody(labels, dataForCfg));
      wrap.appendChild(body);
      body.scrollTop = prevScrollTop;
      body.scrollLeft = prevScrollLeft;
      wrap.scrollTop = prevWrapScrollTop;
      wrap.scrollLeft = prevWrapScrollLeft;
    }

    if (!dataForCfg && !authExpired && (!toolsLoading || resonanceInFlightCfg !== cfg)) {
      loadResonanceStatus(false);
    }
  }

  function renderToolsPanel(body, labels) {
    const wrap = el('div', 'aogs-q-panel');

    const cliCard = el('div', 'aogs-q-card');
    cliCard.appendChild(el('div', 'aogs-q-card-subhead', labels.toolsCliTitle));
    cliCard.appendChild(el('div', 'aogs-q-muted', labels.toolsCliDesc));
    const curCfg = parseConfigName();
    const curLang = (latestData && latestData.lang) || detectLang();
    const schedulerBusy = !!(toolStatusData && toolStatusData.scheduler_busy);
    const activeTool = (toolStatusData && toolStatusData.active_tool) || '';
    if (toolActionMsg) {
      cliCard.appendChild(el('div', 'aogs-q-status-note', toolActionMsg));
    } else if (schedulerBusy) {
      cliCard.appendChild(el('div', 'aogs-q-muted', labels.toolsSchedulerBusy));
    }

    const toolList = ['Starsavior2', 'CrosscoreStory'].map((key) => getToolEntry(key, curCfg, curLang));
    for (const item of toolList) {
      const toolRow = el('div', 'aogs-tool-card-row');
      const head = el('div', 'aogs-tool-inline-head');
      head.appendChild(el('span', 'aogs-tool-inline-title', item.name));
      head.appendChild(el(
        'span',
        'aogs-q-pill ' + (item.running ? 'aogs-q-pill-run' : 'aogs-q-pill-waiting'),
        item.running ? labels.toolsRunningPill : labels.toolsIdlePill,
      ));
      toolRow.appendChild(head);
      const itemDesc = item.desc || (item.key === 'CrosscoreStory' ? labels.crosscoreStoryDesc : '');
      if (itemDesc) {
        toolRow.appendChild(el('div', 'aogs-q-muted', itemDesc));
      }

      const actions = el('div', 'aogs-tool-inline-actions');
      const runBtn = el(
        'button',
        item.running ? 'aogs-q-action-btn aogs-sq-btn-danger' : 'aogs-q-primary-btn',
        item.running ? labels.toolsStopBtn : labels.toolsStartBtn,
      );
      runBtn.type = 'button';
      const otherRunning = !!(activeTool && activeTool !== item.key);
      runBtn.disabled = !curCfg || toolActionPending || (!item.running && (schedulerBusy || otherRunning));
      runBtn.addEventListener('click', () => {
        if (item.running) stopStandaloneTool(item.key);
        else startStandaloneTool(item.key);
      });
      actions.appendChild(runBtn);

      const logBtn = el('button', 'aogs-q-action-btn', labels.toolsViewLogBtn);
      logBtn.type = 'button';
      logBtn.addEventListener('click', () => openConfigOverview());
      actions.appendChild(logBtn);

      if (item.key === 'Starsavior2') {
        const cfgBtn = el('button', 'aogs-q-action-btn', labels.toolsSettingsBtn);
        cfgBtn.type = 'button';
        cfgBtn.addEventListener('click', () => {
          jumpToTask({
            nav: item.nav || 'starsavior',
            game_name: curLang === 'en-US' ? 'Star Savior' : '星之救援者',
            card_title: curLang === 'en-US' ? 'Star Savior: Reroll' : '星救刷初始',
            name: item.name,
          });
        });
        actions.appendChild(cfgBtn);
      } else if (item.key === 'CrosscoreStory') {
        const goBtn = el('button', 'aogs-q-action-btn', labels.toolsGoPageBtn);
        goBtn.type = 'button';
        goBtn.addEventListener('click', () => navigateToCrosscoreTool());
        actions.appendChild(goBtn);
      }
      toolRow.appendChild(actions);

      const row = el('div', 'aogs-q-cli-row');
      row.appendChild(el('code', 'aogs-q-cli-cmd', item.cli));
      const copyBtn = el('button', 'aogs-q-mini-btn', labels.toolsCopyBtn);
      copyBtn.type = 'button';
      copyBtn.addEventListener('click', () => {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(item.cli).then(() => {
            copyBtn.textContent = labels.toolsCopied;
            setTimeout(() => { copyBtn.textContent = labels.toolsCopyBtn; }, 1500);
          }).catch(() => { });
        }
      });
      row.appendChild(copyBtn);
      toolRow.appendChild(row);
      cliCard.appendChild(toolRow);
    }
    wrap.appendChild(cliCard);
    body.appendChild(wrap);
  }

  function renderModalContent() {
    if (!modalBackdrop) return;
    const onConfigPage = !!parseConfigName() && !!latestData;
    const data = onConfigPage ? latestData : null;
    const lang = (data && data.lang) || detectLang();
    const labels = getLabels(lang);

    const running = data ? (data.running || null) : null;
    const pending = data ? (data.pending || []) : [];
    const waiting = data ? (data.waiting || []) : [];
    const allItems = [...(running ? [running] : []), ...pending, ...waiting];

    const runCount = running ? 1 : 0;
    const total = runCount + pending.length + waiting.length;

    const headerTitle = modalBackdrop.querySelector('.aogs-q-modal-title');
    if (headerTitle) {
      headerTitle.textContent = onConfigPage
        ? `${data.config} · ${labels.modalTitle}`
        : (activeModalTab === 'remote' ? labels.modalTabRemote : labels.modalTabSerial);
    }

    const badge = modalBackdrop.querySelector('.aogs-q-state-badge');
    if (badge) {
      if (onConfigPage) {
        badge.style.display = '';
        badge.textContent = getStateLabel(data.worker_state, lang);
        badge.dataset.state = data.worker_state || 'idle';
      } else {
        badge.style.display = 'none';
      }
    }

    const meta = modalBackdrop.querySelector('.aogs-q-modal-meta');
    if (meta) {
      if (onConfigPage) {
        meta.style.display = '';
        meta.textContent = labels.totalSuffix(total);
      } else {
        meta.style.display = 'none';
      }
    }

    const modeTabsWrap = modalBackdrop.querySelector('.aogs-q-mode-tabs');
    if (modeTabsWrap) {
      modeTabsWrap.innerHTML = '';
      const modes = onConfigPage
        ? [
          { key: 'schedule', label: labels.modalTabSchedule },
          { key: 'serial', label: labels.modalTabSerial },
          { key: 'tools', label: labels.modalTabTools },
          { key: 'remote', label: labels.modalTabRemote },
        ]
        : [
          { key: 'serial', label: labels.modalTabSerial },
          { key: 'remote', label: labels.modalTabRemote },
        ];
      for (const m of modes) {
        const mbtn = el('button', activeModalTab === m.key ? 'aogs-q-mode-tab active' : 'aogs-q-mode-tab', m.label);
        mbtn.type = 'button';
        mbtn.addEventListener('click', () => switchModalTab(m.key));
        modeTabsWrap.appendChild(mbtn);
      }
    }

    const toolbar = modalBackdrop.querySelector('.aogs-q-toolbar');
    if (toolbar) toolbar.style.display = activeModalTab === 'schedule' && onConfigPage ? '' : 'none';

    const body = modalBackdrop.querySelector('.aogs-q-body');
    if (!body) return;
    const prevScrollTop = body.scrollTop;
    body.innerHTML = '';

    if (activeModalTab === 'remote') {
      renderRemotePanel(body, labels);
      body.scrollTop = prevScrollTop;
      return;
    }
    if (activeModalTab === 'serial' || !onConfigPage) {
      renderSerialPanel(body, labels);
      body.scrollTop = prevScrollTop;
      return;
    }
    if (activeModalTab === 'tools') {
      renderToolsPanel(body, labels);
      body.scrollTop = prevScrollTop;
      return;
    }

    const tabsWrap = modalBackdrop.querySelector('.aogs-q-tabs');
    if (tabsWrap) {
      tabsWrap.innerHTML = '';
      const defs = [
        { key: 'all', label: labels.all, count: total },
        { key: 'running', label: labels.runFull, count: runCount },
        { key: 'pending', label: labels.pendingFull, count: pending.length },
        { key: 'waiting', label: labels.waitingFull, count: waiting.length },
      ];
      for (const def of defs) {
        const tbtn = el('button', activeTab === def.key ? 'aogs-q-tab active' : 'aogs-q-tab');
        tbtn.type = 'button';
        tbtn.appendChild(document.createTextNode(def.label));
        tbtn.appendChild(el('span', 'aogs-q-tab-cnt', def.count));
        tbtn.addEventListener('click', () => {
          activeTab = def.key;
          renderModalContent();
        });
        tabsWrap.appendChild(tbtn);
      }
    }

    const gamesWrap = modalBackdrop.querySelector('.aogs-q-games');
    if (gamesWrap) {
      const gameMap = new Map();
      for (const item of allItems) {
        if (item.game && item.game_name && !gameMap.has(item.game)) {
          gameMap.set(item.game, item.game_name);
        }
      }
      gamesWrap.innerHTML = '';
      const nonAlasGames = Array.from(gameMap.keys()).filter((k) => k !== 'alas');
      if (gameMap.size > 1 || nonAlasGames.length === 1) {
        gamesWrap.style.display = 'flex';
        if (gameMap.size > 1) {
          const allChip = el('button', activeGame === 'all' ? 'aogs-q-game-chip active' : 'aogs-q-game-chip', labels.allGames);
          allChip.type = 'button';
          allChip.addEventListener('click', () => {
            activeGame = 'all';
            runGameStatus = '';
            renderModalContent();
          });
          gamesWrap.appendChild(allChip);
          for (const [gk, gn] of gameMap.entries()) {
            const chip = el('button', activeGame === gk ? 'aogs-q-game-chip active' : 'aogs-q-game-chip', gn);
            chip.type = 'button';
            chip.addEventListener('click', () => {
              activeGame = gk;
              runGameStatus = '';
              renderModalContent();
            });
            gamesWrap.appendChild(chip);
          }
        }
        const targetGame =
          gameMap.size === 1 && nonAlasGames.length === 1
            ? nonAlasGames[0]
            : (activeGame !== 'all' && activeGame !== 'alas' ? activeGame : '');
        if (targetGame) {
          const activeLabel = gameMap.get(targetGame) || targetGame;
          const runBtn = el('button', 'aogs-q-primary-btn aogs-q-run-game-btn', labels.runGameBtn(activeLabel));
          runBtn.type = 'button';
          runBtn.disabled = runGamePending;
          runBtn.addEventListener('click', () => triggerGameRunNow(targetGame, activeLabel));
          gamesWrap.appendChild(runBtn);
        }
        if (runGameStatus) {
          gamesWrap.appendChild(el('span', 'aogs-q-status-note', runGameStatus));
        }
      } else {
        gamesWrap.style.display = 'none';
      }
    }

    const q = searchQuery.trim();
    const showRun = (activeTab === 'all' || activeTab === 'running') && running && matchesFilter(running, q);
    const filteredPending = (activeTab === 'all' || activeTab === 'pending')
      ? pending.filter((x) => matchesFilter(x, q))
      : [];
    const filteredWaiting = (activeTab === 'all' || activeTab === 'waiting')
      ? waiting.filter((x) => matchesFilter(x, q))
      : [];

    if (!showRun && filteredPending.length === 0 && filteredWaiting.length === 0) {
      body.appendChild(el('div', 'aogs-q-modal-empty', labels.emptyFilter));
      body.scrollTop = 0;
      return;
    }

    const bodyFrag = document.createDocumentFragment();

    if (showRun) {
      const sec = el('div', 'aogs-q-section');
      const head = el('div', 'aogs-q-section-head');
      const title = el('span', 'aogs-q-section-title');
      title.appendChild(el('span', 'aogs-q-count-dot aogs-q-dot-run'));
      title.appendChild(document.createTextNode(labels.secRun));
      head.appendChild(title);
      sec.appendChild(head);
      sec.appendChild(buildTaskItemEl(running, 'running', 0, labels));
      bodyFrag.appendChild(sec);
    }

    if (filteredPending.length > 0) {
      const sec = el('div', 'aogs-q-section');
      const head = el('div', 'aogs-q-section-head');
      const title = el('span', 'aogs-q-section-title');
      title.appendChild(el('span', 'aogs-q-count-dot aogs-q-dot-pending'));
      title.appendChild(document.createTextNode(labels.secPending));
      head.appendChild(title);
      head.appendChild(el('span', '', String(filteredPending.length)));
      sec.appendChild(head);
      const list = el('div', 'aogs-q-list');
      const frag = document.createDocumentFragment();
      filteredPending.forEach((item, idx) => {
        frag.appendChild(buildTaskItemEl(item, 'pending', idx, labels));
      });
      list.appendChild(frag);
      sec.appendChild(list);
      bodyFrag.appendChild(sec);
    }

    if (filteredWaiting.length > 0) {
      const sec = el('div', 'aogs-q-section');
      const head = el('div', 'aogs-q-section-head');
      const title = el('span', 'aogs-q-section-title');
      title.appendChild(el('span', 'aogs-q-count-dot aogs-q-dot-waiting'));
      title.appendChild(document.createTextNode(labels.secWaiting));
      head.appendChild(title);
      head.appendChild(el('span', '', String(filteredWaiting.length)));
      sec.appendChild(head);
      const list = el('div', 'aogs-q-list');
      const frag = document.createDocumentFragment();
      filteredWaiting.forEach((item, idx) => {
        frag.appendChild(buildTaskItemEl(item, 'waiting', idx, labels));
      });
      list.appendChild(frag);
      sec.appendChild(list);
      bodyFrag.appendChild(sec);
    }

    body.appendChild(bodyFrag);
    body.scrollTop = prevScrollTop;
  }

  function openModal(initialTab) {
    const onConfigPage = !!parseConfigName();
    const targetTab = initialTab || (onConfigPage ? 'schedule' : 'serial');
    if (targetTab !== 'serial' && targetTab !== 'remote' && !latestData) {
      fetchQueue(true).then(() => {
        if (latestData) openModal(targetTab);
      });
      return;
    }
    if (modalOpen) {
      if (targetTab !== activeModalTab) switchModalTab(targetTab);
      return;
    }
    if (zoomPopoverOpen) closeZoomPopover();
    modalOpen = true;
    activeModalTab = onConfigPage ? targetTab : (targetTab === 'remote' ? 'remote' : 'serial');
    activeTab = 'all';
    activeGame = 'all';
    searchQuery = '';
    runGameStatus = '';
    serialStatusMsg = '';
    serialDraftDirty = false;
    toolsStatusMsg = '';
    remoteStatusMsg = '';
    remoteErrorMsg = '';
    remoteDraftDirty = false;

    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);

    const backdrop = el('div', 'aogs-q-backdrop');
    const modal = el('div', 'aogs-q-modal');
    modal.setAttribute('role', 'dialog');
    modal.setAttribute('aria-modal', 'true');

    const header = el('div', 'aogs-q-modal-header');
    const titleWrap = el('div', 'aogs-q-modal-title-wrap');
    titleWrap.appendChild(el('h2', 'aogs-q-modal-title'));
    titleWrap.appendChild(el('span', 'aogs-q-state-badge'));
    titleWrap.appendChild(el('span', 'aogs-q-modal-meta'));
    header.appendChild(titleWrap);

    const closeBtn = el('button', 'aogs-q-close', '×');
    closeBtn.type = 'button';
    closeBtn.setAttribute('aria-label', labels.close);
    closeBtn.addEventListener('click', closeModal);
    header.appendChild(closeBtn);
    modal.appendChild(header);

    modal.appendChild(el('div', 'aogs-q-mode-tabs'));

    const toolbar = el('div', 'aogs-q-toolbar');
    const toolbarTop = el('div', 'aogs-q-toolbar-top');
    toolbarTop.appendChild(el('div', 'aogs-q-tabs'));

    const search = el('input', 'aogs-q-search');
    search.type = 'search';
    search.placeholder = labels.searchPlaceholder;
    search.addEventListener('input', () => {
      searchQuery = search.value;
      renderModalContent();
    });
    toolbarTop.appendChild(search);
    toolbar.appendChild(toolbarTop);
    toolbar.appendChild(el('div', 'aogs-q-games'));
    modal.appendChild(toolbar);

    const modalBody = el('div', 'aogs-q-body');
    modalBody.addEventListener(
      'scroll',
      () => {
        scrollingUntil = Date.now() + 500;
      },
      { passive: true },
    );
    modal.appendChild(modalBody);
    backdrop.appendChild(modal);

    backdrop.addEventListener('click', (e) => {
      if (e.target === backdrop) closeModal();
    });

    document.body.appendChild(backdrop);
    modalBackdrop = backdrop;
    if (activeModalTab === 'serial') loadSerialQueue(false);
    if (activeModalTab === 'remote') loadRemoteStatus(false);
    if (activeModalTab === 'tools') {
      loadToolStatus(false);
    }
    renderModalContent();
    scheduleDesktopDragSync(true);
    schedulePoll();
  }

  function closeModal() {
    if (!modalOpen) return;
    modalOpen = false;
    if (scrollDeferTimer) {
      clearTimeout(scrollDeferTimer);
      scrollDeferTimer = null;
    }
    if (modalBackdrop) {
      modalBackdrop.remove();
      modalBackdrop = null;
    }
    scheduleDesktopDragSync(true);
    schedulePoll();
  }

  function scheduleDeferredModalRender() {
    if (scrollDeferTimer) return;
    const wait = Math.max(60, scrollingUntil - Date.now());
    scrollDeferTimer = setTimeout(() => {
      scrollDeferTimer = null;
      if (!modalOpen) return;
      if (Date.now() < scrollingUntil) {
        scheduleDeferredModalRender();
        return;
      }
      renderModalContent();
    }, wait);
  }

  function resetPerConfigState() {
    latestData = null;
    latestDataAt = 0;
    latestSig = '';
    inFlight = false;
    queueInFlightCfg = '';
    queueReqSeq += 1;
    pendingForceRefresh = false;
    toolsData = null;
    toolsStatusMsg = '';
    toolsLoading = false;
    marketCheckBusy = false;
    marketCheckMsg = '';
    marketCheckError = '';
    plannerRecheckBusy = false;
    plannerRecheckMsg = '';
    plannerRecheckError = '';
    resonanceInFlightCfg = '';
    resonanceReqSeq += 1;
    toolStatusData = null;
    toolStatusLoading = false;
    toolStatusInFlightCfg = '';
    toolStatusReqSeq += 1;
    toolActionPending = false;
    toolActionMsg = '';
    lastToolFetchAt = 0;
    lastResonanceFetchAt = 0;
    pendingScrollTool = '';
    runGameStatus = '';
    runGamePending = false;
    rogueIframeOpen = false;
    rogueStateData = null;
    rogueStateLoading = false;
    rogueStateBusy = false;
    rogueStateError = '';
    rogueStateNotice = '';
    rogueStateInFlightCfg = '';
    rogueReqSeq += 1;
    rogueOpenWorlds = new Set();
    rogueRawPreviewOpen = false;
    rogueDeckActiveSlot = 0;
    rogueOpenSections = new Set(['sec-start', 'sec-build']);
    if (rogueSyncWatchTimer) {
      clearTimeout(rogueSyncWatchTimer);
      rogueSyncWatchTimer = null;
    }
    const scheduler = document.querySelector('[data-slot="scheduler"]');
    if (scheduler) {
      const staleBox = scheduler.querySelector(':scope > .aogs-q-box');
      if (staleBox) staleBox.remove();
      scheduler.classList.remove('aogs-q-enhanced');
    }
  }

  async function fetchQueue(force) {
    const cfg = parseConfigName();
    if (!cfg) {
      activeConfig = '';
      resetPerConfigState();
      return;
    }
    if (cfg !== activeConfig) {
      activeConfig = cfg;
      resetPerConfigState();
      if (modalOpen) closeModal();
    }
    if (document.hidden && !force) return;
    if (inFlight && queueInFlightCfg === cfg) {
      if (force) pendingForceRefresh = true;
      return;
    }
    const now = Date.now();
    if (!force && queueInFlightCfg === cfg && now - lastFetchAt < 1200) return;
    if (!force && latestData && latestData.config === cfg && now - lastFetchAt < 1200) return;

    const reqSeq = ++queueReqSeq;
    inFlight = true;
    queueInFlightCfg = cfg;
    lastFetchAt = now;
    const reqStartedAt = now;
    try {
      const lang = detectLang();
      const refreshParam = force ? '&refresh=1' : '';
      const url = `/api/aogs/queue?config=${encodeURIComponent(cfg)}&lang=${encodeURIComponent(lang)}${refreshParam}`;
      const res = await aogsFetch(url, { credentials: 'same-origin', cache: 'no-store' });
      if (reqSeq !== queueReqSeq || cfg !== parseConfigName()) return;
      if (!res.ok) return;
      const data = await res.json();
      if (reqSeq !== queueReqSeq || !data || data.config !== cfg || cfg !== parseConfigName()) return;
      if (reqStartedAt < latestDataAt) return;
      const sig = payloadSignature(data);
      const changed = sig !== latestSig;
      latestData = data;
      latestDataAt = reqStartedAt;
      latestSig = sig;
      if (changed || !document.querySelector('[data-slot="scheduler"].aogs-q-enhanced')) {
        renderSidebar();
        renderHeaderSerialButton();
        if (modalOpen && activeModalTab === 'schedule') {
          if (Date.now() < scrollingUntil) {
            scheduleDeferredModalRender();
          } else {
            renderModalContent();
          }
        }
      }
    } catch {
      // Leave native Svelte scheduler UI untouched as graceful fallback.
    } finally {
      if (reqSeq === queueReqSeq) {
        inFlight = false;
        queueInFlightCfg = '';
        if (pendingForceRefresh) {
          pendingForceRefresh = false;
          setTimeout(() => fetchQueue(true), 0);
        }
      }
    }
  }

  function schedulePoll() {
    if (pollTimer) {
      clearInterval(pollTimer);
      pollTimer = null;
    }
    const interval = modalOpen ? 2500 : 4000;
    pollTimer = setInterval(() => {
      if (document.hidden) return;
      if (modalOpen && activeModalTab === 'serial') {
        loadSerialQueue(true);
        return;
      }
      if (modalOpen && activeModalTab === 'remote') {
        loadRemoteStatus(true);
        return;
      }
      if (Date.now() - remoteLastPollAt >= 30000) {
        loadRemoteStatus(true);
      }
      if (!authExpired && Date.now() - lastAuthRenewAt >= AUTH_RENEW_INTERVAL_MS) {
        renewAuthSession(false);
      }
      if (parseConfigName() && (document.querySelector('[data-slot="scheduler"]') || modalOpen)) {
        fetchQueue(false);
      }
      if (parseConfigName() && ((modalOpen && activeModalTab === 'tools') || document.querySelector('.aogs-tool-inline-bar, .aogs-tool-standalone-wrap'))) {
        loadToolStatus(true);
      }
      if (!authExpired && parseConfigName() && document.querySelector('.aogs-overview-resonance, .aogs-prison-inline-panel, .aogs-trade-inline-panel, .aogs-planner-inline-panel, .aogs-dispatch-inline-panel, .aogs-wt-inline-panel') && Date.now() - lastResonanceFetchAt >= 15000) {
        loadResonanceStatus(false);
      }
    }, interval);

    if (!serialBgPollTimer) {
      serialBgPollTimer = setInterval(() => {
        if (document.hidden) return;
        if (modalOpen && activeModalTab === 'serial') return;
        if (!parseConfigName()) loadSerialQueue(true);
      }, 5000);
    }
  }

  function onDomTick() {
    const cfg = parseConfigName();
    if (cfg !== activeConfig) {
      fetchQueue(true);
    } else if (cfg && latestData && document.querySelector('[data-slot="scheduler"]') && !document.querySelector('[data-slot="scheduler"] > .aogs-q-box')) {
      renderSidebar();
    }
    if (!cfg && !serialData && !serialLoading) {
      loadSerialQueue(true);
    }
    if (!remoteData && !remoteLoading && Date.now() - remoteLastPollAt >= 30000) {
      loadRemoteStatus(true);
    }
    renderHeaderSerialButton();
    renderHeaderRemoteButton();
    renderHeaderZoomButton();
    const curPath = (typeof window !== 'undefined' && window.location && window.location.pathname) || '';
    if (curPath !== lastDragSyncPath) {
      lastDragSyncPath = curPath;
      scheduleDesktopDragSync(true);
    }
    enhanceOverviewProgress();
    renderInlineToolBars();
    renderCrosscoreToolCard();
    renderCrosscoreNavItem();
    renderInlineRogueSelector();
    renderInlineTradePanels();
    renderInlinePrisonPanels();
    renderInlineMaterialPlannerPanel();
    renderInlineDispatchPanel();
    renderInlineWinterTowerPanel();
    renderOverviewResonanceStatus();
  }

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') {
      if (zoomPopoverOpen) {
        closeZoomPopover();
        return;
      }
      if (modalOpen) closeModal();
    }
  });

  function handleOutsideZoomDismiss(e) {
    if (!zoomPopoverOpen) return;
    const target = e && e.target;
    if (target && typeof target.closest === 'function') {
      if (target.closest('.aogs-zoom-popover, .aogs-header-zoom-btn')) return;
    }
    closeZoomPopover();
  }

  document.addEventListener('pointerdown', handleOutsideZoomDismiss);
  document.addEventListener('click', handleOutsideZoomDismiss);

  window.addEventListener('popstate', () => {
    onDomTick();
    scheduleDesktopDragSync(true);
  });
  window.addEventListener('resize', () => {
    if (zoomPopoverOpen) positionZoomPopover();
    scheduleDomTick();
    scheduleDesktopDragSync(true);
  }, { passive: true });
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden) {
      if (!authExpired && Date.now() - lastAuthRenewAt >= AUTH_RENEW_INTERVAL_MS) {
        renewAuthSession(false);
      }
      if (parseConfigName()) {
        fetchQueue(true);
        if (!authExpired && document.querySelector('.aogs-overview-resonance, .aogs-prison-inline-panel, .aogs-trade-inline-panel, .aogs-planner-inline-panel, .aogs-dispatch-inline-panel, .aogs-wt-inline-panel')) loadResonanceStatus(false);
      } else {
        loadSerialQueue(true);
      }
    }
  });

  function isOwnOverlayNode(node) {
    if (!node) return false;
    const target = node.nodeType === 1 ? node : node.parentElement;
    return !!(
      target &&
      target.closest &&
      target.closest(
        '.aogs-q-backdrop, .aogs-q-box, .aogs-header-serial-btn, .aogs-header-remote-btn, .aogs-header-zoom-btn, .aogs-zoom-popover, .aogs-tool-inline-bar, .aogs-tool-standalone-wrap, .aogs-nav-tool-btn, .aogs-rogue-inline-panel, .aogs-trade-inline-panel, .aogs-prison-inline-panel, .aogs-planner-inline-panel, .aogs-dispatch-inline-panel, .aogs-wt-inline-panel, .aogs-overview-resonance',
      )
    );
  }

  function scheduleDomTick() {
    if (domTickTimer) return;
    domTickTimer = setTimeout(() => {
      domTickTimer = null;
      onDomTick();
    }, 120);
  }

  const observer = new MutationObserver((mutations) => {
    if (mutations.every((m) => isOwnOverlayNode(m.target))) return;
    scheduleDomTick();
  });
  if (document.documentElement) {
    observer.observe(document.documentElement, { childList: true, subtree: true });
  }

  if (typeof window !== 'undefined' && typeof window.__AOGS_UI_TEST_HOOK__ === 'function') {
    window.__AOGS_UI_TEST_HOOK__({
      resonanceStatusSignature,
      computeHeaderSerialCounts,
      computeDesktopDragRegion,
      syncDesktopDragRegion,
      renderHeaderSerialButton,
      renderHeaderRemoteButton,
      renderHeaderZoomButton,
      getUiZoom,
      setUiZoom,
      stepUiZoom,
      toggleZoomPopover,
      openZoomPopover,
      closeZoomPopover,
      isNativeZoomSupported,
      probeNativeZoom,
      renderRemotePanel,
      renderSidebar,
      loadRemoteStatus,
      postRemoteAction,
      syncRemoteDraftFromData,
      renderInlineTradePanels,
      triggerResonanceMarketCheck,
      renderInlinePrisonPanels,
      renderInlineMaterialPlannerPanel,
      triggerResonanceMaterialRecheck,
      renderInlineDispatchPanel,
      renderInlineWinterTowerPanel,
      renderInlineRogueSelector,
      loadRogueState,
      postRogueUpdate,
      refreshRogueSeenEvents,
      clearRogueSeenEvents,
      renderOverviewResonanceStatus,
      applySerialPayload,
      fetchQueue,
      loadSerialQueue,
      loadResonanceStatus,
      loadToolStatus,
      aogsFetch,
      renewAuthSession,
      openModal,
      closeModal,
      onDomTick,
      resetPerConfigState,
      setState(patch) {
        if (!patch || typeof patch !== 'object') return;
        if ('activeConfig' in patch) activeConfig = patch.activeConfig;
        if ('latestData' in patch) latestData = patch.latestData;
        if ('latestDataAt' in patch) latestDataAt = patch.latestDataAt;
        if ('latestSig' in patch) latestSig = patch.latestSig;
        if ('serialData' in patch) serialData = patch.serialData;
        if ('serialDataAt' in patch) serialDataAt = patch.serialDataAt;
        if ('toolsData' in patch) toolsData = patch.toolsData;
        if ('toolsLoading' in patch) toolsLoading = patch.toolsLoading;
        if ('toolsStatusMsg' in patch) toolsStatusMsg = patch.toolsStatusMsg;
        if ('authExpired' in patch) authExpired = patch.authExpired;
        if ('lastAuthRenewAt' in patch) lastAuthRenewAt = patch.lastAuthRenewAt;
        if ('toolStatusData' in patch) toolStatusData = patch.toolStatusData;
        if ('lastResonanceFetchAt' in patch) lastResonanceFetchAt = patch.lastResonanceFetchAt;
        if ('prisonStatusOpen' in patch) prisonStatusOpen = patch.prisonStatusOpen;
        if ('prisonCandidatesOpen' in patch) prisonCandidatesOpen = patch.prisonCandidatesOpen;
        if ('rawBalanceOpen' in patch) rawBalanceOpen = patch.rawBalanceOpen;
        if ('plannerProgressOpen' in patch) plannerProgressOpen = patch.plannerProgressOpen;
        if ('plannerCatalogOpen' in patch) plannerCatalogOpen = patch.plannerCatalogOpen;
        if ('dispatchStockOpen' in patch) dispatchStockOpen = patch.dispatchStockOpen;
        if ('winterTowerOpen' in patch) winterTowerOpen = patch.winterTowerOpen;
        if ('rogueStateData' in patch) rogueStateData = patch.rogueStateData;
        if ('rogueStateLoading' in patch) rogueStateLoading = patch.rogueStateLoading;
        if ('rogueStateBusy' in patch) rogueStateBusy = patch.rogueStateBusy;
        if ('rogueIframeOpen' in patch) rogueIframeOpen = patch.rogueIframeOpen;
        if ('rogueDeckActiveSlot' in patch) rogueDeckActiveSlot = patch.rogueDeckActiveSlot;
        if ('rogueOpenSections' in patch) {
          rogueOpenSections = patch.rogueOpenSections instanceof Set
            ? new Set(patch.rogueOpenSections)
            : new Set(Array.isArray(patch.rogueOpenSections) ? patch.rogueOpenSections : []);
        }
        if ('remoteData' in patch) remoteData = patch.remoteData;
        if ('remoteDraft' in patch) remoteDraft = patch.remoteDraft;
        if ('remoteDraftDirty' in patch) remoteDraftDirty = patch.remoteDraftDirty;
      },
      getState() {
        return {
          activeConfig,
          latestData,
          latestDataAt,
          serialData,
          serialDataAt,
          toolsData,
          toolsStatusMsg,
          toolsLoading,
          authExpired,
          toolStatusData,
          prisonStatusOpen,
          prisonCandidatesOpen,
          rawBalanceOpen,
          plannerProgressOpen,
          plannerCatalogOpen,
          plannerRecheckBusy,
          plannerRecheckMsg,
          plannerRecheckError,
          dispatchStockOpen,
          winterTowerOpen,
          rogueStateData,
          rogueStateLoading,
          rogueStateBusy,
          rogueIframeOpen,
          rogueDeckActiveSlot,
          rogueOpenSections: Array.from(rogueOpenSections),
          remoteData,
          remoteDraft,
          remoteDraftDirty,
          uiZoomFactor,
          nativeZoomSupported,
          nativeZoomSynced,
          zoomPopoverOpen,
        };
      },
    });
  }

  applyUiZoomCss();
  probeNativeZoom();
  onDomTick();
  schedulePoll();
})();
