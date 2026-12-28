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
      serialHaltedBanner: '串行队列已暂停 · 点击恢复',
      serialHaltedTitle: '串行调度已暂停',
      serialResumeBtn: '恢复调度',
      serialEnabled: '启用多实例串行调度',
      serialCloseOnManual: '手动停止时关闭模拟器',
      serialMaxEmulators: '最大并发模拟器数',
      serialMembers: '纳管实例（不勾则管理全部）',
      serialSaveBtn: '保存配置',
      serialSaved: '串行队列配置已保存',
      serialHolders: '正在占用名额',
      serialWaiters: '正在排队等待',
      serialFailures: '已记录失败实例',
      serialClearFailBtn: '清除失败',
      serialNone: '暂无',
      runGameBtn: (g) => `立即运行${g}`,
      runGameTriggered: (n, started) => (n > 0 ? `已将 ${n} 项已启用任务排入立即执行${started ? '并启动' : ''}` : '该游戏暂无已启用的任务'),
      runGameRunning: '正在触发…',
      loading: '加载中…',
      refreshBtn: '刷新',
      loadFailed: '读取失败：',
      saveFailed: '保存失败：',
      toolsResonanceTitle: '雷索纳斯实时状态',
      toolsMarketTitle: '跑商行情',
      toolsProfitTitle: '近 30 天利润',
      toolsDispatchTitle: '派遣库存',
      toolsPlannerTitle: '材料规划进度',
      toolsWinterTitle: '冬之塔进度',
      toolsNoData: '暂无记录',
      toolsRogueTitle: '卡厄思肉鸽事件选择器',
      toolsRogueDesc: '直接读取并原子保存到 config/rogue/rogue_event_picks.json。',
      toolsRogueOpen: '在当前窗口打开',
      toolsRogueClose: '收起选择器',
      toolsRoguePopout: '新标签打开 ↗',
      dispatchLabels: { drill: '战斗演习', enhance: '强化材料', collect: '思维搜集', materialize: '思维具现' },
      toolsCliTitle: '独立工具（CLI 启动）',
      toolsCliDesc: '独立工具不参与自动排期。Starsavior2 可在 WebUI 修改参数；两个工具均需通过命令行启动：',
      toolsCopyBtn: '复制命令',
      toolsCopied: '已复制',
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
      serialHaltedBanner: 'Serial queue halted · Click to resume',
      serialHaltedTitle: 'Serial queue is halted',
      serialResumeBtn: 'Resume Queue',
      serialEnabled: 'Enable multi-instance serial queue',
      serialCloseOnManual: 'Close emulator on manual stop',
      serialMaxEmulators: 'Max concurrent emulators',
      serialMembers: 'Managed instances (empty = all)',
      serialSaveBtn: 'Save Settings',
      serialSaved: 'Serial queue settings saved',
      serialHolders: 'Active holders',
      serialWaiters: 'Waiting instances',
      serialFailures: 'Recorded failures',
      serialClearFailBtn: 'Clear',
      serialNone: 'None',
      runGameBtn: (g) => `Run ${g} now`,
      runGameTriggered: (n, started) => (n > 0 ? `Queued ${n} enabled task(s)${started ? ' and started worker' : ''}` : 'No enabled tasks for this game'),
      runGameRunning: 'Triggering…',
      loading: 'Loading…',
      refreshBtn: 'Refresh',
      loadFailed: 'Load failed: ',
      saveFailed: 'Save failed: ',
      toolsResonanceTitle: 'Resonance Live Status',
      toolsMarketTitle: 'Trade Market',
      toolsProfitTitle: '30-Day Profit',
      toolsDispatchTitle: 'Dispatch Stock',
      toolsPlannerTitle: 'Material Planner',
      toolsWinterTitle: 'Winter Tower',
      toolsNoData: 'No data yet',
      toolsRogueTitle: 'Chaos Zero Rogue Event Selector',
      toolsRogueDesc: 'Reads and atomically saves directly to config/rogue/rogue_event_picks.json.',
      toolsRogueOpen: 'Open in Panel',
      toolsRogueClose: 'Hide Selector',
      toolsRoguePopout: 'Open in New Tab ↗',
      dispatchLabels: { drill: 'Drill', enhance: 'Enhance', collect: 'Collect', materialize: 'Materialize' },
      toolsCliTitle: 'Standalone Tools (CLI)',
      toolsCliDesc: 'Standalone tools are excluded from auto-scheduling. Starsavior2 settings are editable in WebUI; launch both via CLI:',
      toolsCopyBtn: 'Copy',
      toolsCopied: 'Copied',
    },
  };

  let activeConfig = '';
  let latestData = null;
  let latestSig = '';
  let inFlight = false;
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
  let pendingForceRefresh = false;
  let serialData = null;
  let serialStatusMsg = '';
  let serialDraft = null;
  let serialLoading = false;
  let toolsData = null;
  let toolsStatusMsg = '';
  let toolsLoading = false;
  let pollTimer = null;
  let scrollingUntil = 0;
  let scrollDeferTimer = null;
  let domTickTimer = null;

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
    const sq = data.serial_queue ? `${data.serial_queue.enabled ? 1 : 0}:${data.serial_queue.halted ? 1 : 0}:${data.serial_queue.halt_instance || ''}` : '';
    return `${data.config}|${data.lang}|${data.worker_state}|${r}|${p}|${w}|${sq}`;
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

    const moreBtn = el('button', 'aogs-q-more-btn', total > 0 ? labels.viewAll(total) : labels.more);
    moreBtn.type = 'button';
    moreBtn.addEventListener('click', (e) => {
      e.stopPropagation();
      openModal();
    });
    footer.appendChild(moreBtn);

    box.appendChild(footer);
    return box;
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
    if (tab === 'tools') loadResonanceStatus();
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
      const res = await fetch('/api/aogs/game/run-now', {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ config: cfg, game: gameNs, start: true }),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.ok) throw new Error(data.error || `HTTP ${res.status}`);
      const count = Array.isArray(data.triggered) ? data.triggered.length : 0;
      runGameStatus = labels.runGameTriggered(count, !!data.worker_started);
      fetchQueue(true);
    } catch (err) {
      runGameStatus = `${labels.saveFailed}${err && err.message ? err.message : err}`;
    } finally {
      runGamePending = false;
      renderModalContent();
    }
  }

  async function loadSerialQueue() {
    if (serialLoading) return;
    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);
    serialLoading = true;
    serialStatusMsg = '';
    if (modalOpen && activeModalTab === 'serial') renderModalContent();
    try {
      const res = await fetch('/api/aogs/serial-queue', { credentials: 'same-origin', cache: 'no-store' });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.ok) throw new Error(data.error || `HTTP ${res.status}`);
      serialData = data;
      const st = data.status || {};
      const cfg = st.config || {};
      serialDraft = {
        enabled: !!cfg.enabled,
        close_emulator_on_manual_stop: !!cfg.close_emulator_on_manual_stop,
        max_emulators: Number(cfg.max_emulators || 1),
        members: Array.isArray(cfg.members) ? cfg.members.slice() : null,
      };
    } catch (err) {
      serialStatusMsg = `${labels.loadFailed}${err && err.message ? err.message : err}`;
    } finally {
      serialLoading = false;
      if (modalOpen && activeModalTab === 'serial') renderModalContent();
    }
  }

  async function postSerialAction(url, bodyObj, successMsg) {
    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);
    serialStatusMsg = '';
    try {
      const res = await fetch(url, {
        method: 'POST',
        credentials: 'same-origin',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(bodyObj || {}),
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.ok) throw new Error(data.error || `HTTP ${res.status}`);
      if (serialData) serialData.status = data.status;
      else serialData = { ok: true, status: data.status, instances: [] };
      const st = data.status || {};
      const cfg = st.config || {};
      serialDraft = {
        enabled: !!cfg.enabled,
        close_emulator_on_manual_stop: !!cfg.close_emulator_on_manual_stop,
        max_emulators: Number(cfg.max_emulators || 1),
        members: Array.isArray(cfg.members) ? cfg.members.slice() : null,
      };
      serialStatusMsg = successMsg || '';
      fetchQueue(true);
    } catch (err) {
      serialStatusMsg = `${labels.saveFailed}${err && err.message ? err.message : err}`;
    }
    if (modalOpen && activeModalTab === 'serial') renderModalContent();
  }

  async function loadResonanceStatus() {
    const cfg = parseConfigName();
    if (!cfg || toolsLoading) return;
    const lang = (latestData && latestData.lang) || detectLang();
    const labels = getLabels(lang);
    toolsLoading = true;
    toolsStatusMsg = '';
    if (modalOpen && activeModalTab === 'tools') renderModalContent();
    try {
      const res = await fetch(`/api/aogs/resonance-status?config=${encodeURIComponent(cfg)}`, {
        credentials: 'same-origin',
        cache: 'no-store',
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok || !data.ok) throw new Error(data.error || `HTTP ${res.status}`);
      toolsData = data;
    } catch (err) {
      toolsStatusMsg = `${labels.loadFailed}${err && err.message ? err.message : err}`;
    } finally {
      toolsLoading = false;
      if (modalOpen && activeModalTab === 'tools') renderModalContent();
    }
  }

  function renderSerialPanel(body, labels) {
    const wrap = el('div', 'aogs-q-panel');
    const topActions = el('div', 'aogs-q-panel-actions');
    const refreshBtn = el('button', 'aogs-q-action-btn', labels.refreshBtn);
    refreshBtn.type = 'button';
    refreshBtn.addEventListener('click', () => loadSerialQueue());
    topActions.appendChild(refreshBtn);
    if (serialStatusMsg) {
      topActions.appendChild(el('span', 'aogs-q-status-note', serialStatusMsg));
    }
    wrap.appendChild(topActions);

    if (serialLoading && !serialData) {
      wrap.appendChild(el('div', 'aogs-q-modal-empty', labels.loading));
      body.appendChild(wrap);
      return;
    }

    const st = (serialData && serialData.status) || {};
    const cfg = st.config || {};
    const instances = (serialData && serialData.instances) || [];
    const draft = serialDraft || {
      enabled: !!cfg.enabled,
      close_emulator_on_manual_stop: !!cfg.close_emulator_on_manual_stop,
      max_emulators: Number(cfg.max_emulators || 1),
      members: Array.isArray(cfg.members) ? cfg.members.slice() : null,
    };
    serialDraft = draft;

    if (st.halted) {
      const alertCard = el('div', 'aogs-q-alert-card');
      const info = el('div', 'aogs-q-alert-info');
      info.appendChild(el('div', 'aogs-q-alert-title', `${labels.serialHaltedTitle}${st.halt_instance ? ` · ${st.halt_instance}` : ''}`));
      if (st.halt_reason) info.appendChild(el('div', 'aogs-q-alert-reason', st.halt_reason));
      alertCard.appendChild(info);
      const resumeBtn = el('button', 'aogs-q-primary-btn', labels.serialResumeBtn);
      resumeBtn.type = 'button';
      resumeBtn.addEventListener('click', () => postSerialAction('/api/aogs/serial-queue/resume', {}, ''));
      alertCard.appendChild(resumeBtn);
      wrap.appendChild(alertCard);
    }

    const runtimeCard = el('div', 'aogs-q-card');
    const holders = st.holders && typeof st.holders === 'object' ? Object.entries(st.holders) : [];
    const waiters = st.waiters && typeof st.waiters === 'object' ? Object.entries(st.waiters) : [];
    const failures = st.failures && typeof st.failures === 'object' ? Object.entries(st.failures) : [];

    const addKvSection = (title, rows, isFailure) => {
      runtimeCard.appendChild(el('div', 'aogs-q-card-subhead', title));
      if (!rows.length) {
        runtimeCard.appendChild(el('div', 'aogs-q-muted', labels.serialNone));
        return;
      }
      for (const [inst, detail] of rows) {
        const line = el('div', 'aogs-q-kv-row');
        const text = typeof detail === 'object' && detail
          ? `${inst} · ${detail.task || detail.reason || detail.state || ''}`
          : `${inst} · ${detail}`;
        line.appendChild(el('span', 'aogs-q-kv-text', text));
        if (isFailure) {
          const clr = el('button', 'aogs-q-mini-btn', labels.serialClearFailBtn);
          clr.type = 'button';
          clr.addEventListener('click', () => postSerialAction('/api/aogs/serial-queue/clear-failure', { instance: inst }, ''));
          line.appendChild(clr);
        }
        runtimeCard.appendChild(line);
      }
    };
    addKvSection(labels.serialHolders, holders, false);
    addKvSection(labels.serialWaiters, waiters, false);
    addKvSection(labels.serialFailures, failures, true);
    wrap.appendChild(runtimeCard);

    const cfgCard = el('div', 'aogs-q-card');
    const mkCheckbox = (labelText, checked, onChange) => {
      const lbl = el('label', 'aogs-q-check-row');
      const cb = document.createElement('input');
      cb.type = 'checkbox';
      cb.checked = !!checked;
      cb.addEventListener('change', () => onChange(cb.checked));
      lbl.appendChild(cb);
      lbl.appendChild(el('span', '', labelText));
      return lbl;
    };

    cfgCard.appendChild(mkCheckbox(labels.serialEnabled, draft.enabled, (v) => { draft.enabled = v; }));
    cfgCard.appendChild(mkCheckbox(labels.serialCloseOnManual, draft.close_emulator_on_manual_stop, (v) => { draft.close_emulator_on_manual_stop = v; }));

    const numRow = el('label', 'aogs-q-num-row');
    numRow.appendChild(el('span', '', labels.serialMaxEmulators));
    const numInput = document.createElement('input');
    numInput.type = 'number';
    numInput.min = '1';
    numInput.step = '1';
    numInput.className = 'aogs-q-num-input';
    numInput.value = String(draft.max_emulators || 1);
    numInput.addEventListener('input', () => {
      const parsed = parseInt(numInput.value, 10);
      draft.max_emulators = Number.isFinite(parsed) && parsed >= 1 ? parsed : 1;
    });
    numRow.appendChild(numInput);
    cfgCard.appendChild(numRow);

    if (instances.length > 0) {
      cfgCard.appendChild(el('div', 'aogs-q-card-subhead', labels.serialMembers));
      const chips = el('div', 'aogs-q-member-grid');
      const selected = new Set(Array.isArray(draft.members) ? draft.members : []);
      for (const name of instances) {
        const chip = mkCheckbox(name, selected.has(name), (checked) => {
          if (checked) selected.add(name);
          else selected.delete(name);
          draft.members = selected.size > 0 ? Array.from(selected) : null;
        });
        chip.className = 'aogs-q-member-chip';
        chips.appendChild(chip);
      }
      cfgCard.appendChild(chips);
    }

    const saveBtn = el('button', 'aogs-q-primary-btn', labels.serialSaveBtn);
    saveBtn.type = 'button';
    saveBtn.addEventListener('click', () => {
      postSerialAction('/api/aogs/serial-queue/config', {
        enabled: !!draft.enabled,
        close_emulator_on_manual_stop: !!draft.close_emulator_on_manual_stop,
        max_emulators: Math.max(1, parseInt(String(draft.max_emulators || 1), 10) || 1),
        members: draft.members && draft.members.length ? draft.members : null,
      }, labels.serialSaved);
    });
    cfgCard.appendChild(saveBtn);
    wrap.appendChild(cfgCard);
    body.appendChild(wrap);
  }

  function renderToolsPanel(body, labels) {
    const wrap = el('div', 'aogs-q-panel');
    const topActions = el('div', 'aogs-q-panel-actions');
    topActions.appendChild(el('span', 'aogs-q-card-title', labels.toolsResonanceTitle));
    const refreshBtn = el('button', 'aogs-q-action-btn', labels.refreshBtn);
    refreshBtn.type = 'button';
    refreshBtn.addEventListener('click', () => loadResonanceStatus());
    topActions.appendChild(refreshBtn);
    if (toolsStatusMsg) topActions.appendChild(el('span', 'aogs-q-status-note', toolsStatusMsg));
    wrap.appendChild(topActions);

    const grid = el('div', 'aogs-q-status-grid');
    if (toolsLoading && !toolsData) {
      grid.appendChild(el('div', 'aogs-q-muted', labels.loading));
    } else {
      const marketCard = el('div', 'aogs-q-card');
      marketCard.appendChild(el('div', 'aogs-q-card-subhead', labels.toolsMarketTitle));
      const summary = toolsData && toolsData.market && toolsData.market.summary;
      if (summary) {
        marketCard.appendChild(el('div', 'aogs-q-badge-line', summary.badge || ''));
        if (summary.overview_line) marketCard.appendChild(el('div', 'aogs-q-kv-text', summary.overview_line));
        for (const ln of (summary.detail_lines || []).slice(0, 4)) {
          marketCard.appendChild(el('div', 'aogs-q-muted', ln));
        }
      } else {
        marketCard.appendChild(el('div', 'aogs-q-muted', labels.toolsNoData));
      }
      grid.appendChild(marketCard);

      const profitCard = el('div', 'aogs-q-card');
      profitCard.appendChild(el('div', 'aogs-q-card-subhead', labels.toolsProfitTitle));
      const profit = toolsData && toolsData.profit;
      if (profit && (profit.today_count > 0 || profit.active_days > 0)) {
        if (profit.overview_line) profitCard.appendChild(el('div', 'aogs-q-kv-text', profit.overview_line));
        profitCard.appendChild(el('div', 'aogs-q-muted', `30d: ${Number(profit.total_30d || 0).toLocaleString()} (${profit.active_days || 0}d, avg ${Number(profit.avg_day_30d || 0).toLocaleString()})`));
        for (const row of (profit.daily_rows || []).slice(0, 5)) {
          profitCard.appendChild(el('div', 'aogs-q-kv-row', `${row.date}: ${Number(row.total || 0).toLocaleString()}`));
        }
      } else {
        profitCard.appendChild(el('div', 'aogs-q-muted', labels.toolsNoData));
      }
      grid.appendChild(profitCard);

      const dispatchCard = el('div', 'aogs-q-card');
      dispatchCard.appendChild(el('div', 'aogs-q-card-subhead', labels.toolsDispatchTitle));
      const dispatch = toolsData && toolsData.dispatch;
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

      const plannerCard = el('div', 'aogs-q-card');
      plannerCard.appendChild(el('div', 'aogs-q-card-subhead', labels.toolsPlannerTitle));
      const planner = toolsData && toolsData.material_planner;
      if (planner && Array.isArray(planner.rows) && planner.rows.length > 0) {
        for (const row of planner.rows.slice(0, 6)) {
          const ownedTxt = row.owned === null || row.owned === undefined ? '?' : String(row.owned);
          plannerCard.appendChild(el('div', 'aogs-q-kv-row', `${row.label}: ${ownedTxt} / ${row.target} (${row.status})`));
        }
      } else {
        plannerCard.appendChild(el('div', 'aogs-q-muted', (planner && planner.error) || labels.toolsNoData));
      }
      grid.appendChild(plannerCard);

      const wtCard = el('div', 'aogs-q-card');
      wtCard.appendChild(el('div', 'aogs-q-card-subhead', labels.toolsWinterTitle));
      const wt = toolsData && toolsData.winter_tower;
      if (wt && wt.has_data) {
        if (wt.depth_text) wtCard.appendChild(el('div', 'aogs-q-kv-text', wt.depth_text));
        if (wt.action) wtCard.appendChild(el('div', 'aogs-q-muted', wt.action));
        if (wt.runs_line) wtCard.appendChild(el('div', 'aogs-q-muted', wt.runs_line));
        if (wt.updated_text) wtCard.appendChild(el('div', 'aogs-q-muted', wt.updated_text));
      } else {
        wtCard.appendChild(el('div', 'aogs-q-muted', labels.toolsNoData));
      }
      grid.appendChild(wtCard);
    }
    wrap.appendChild(grid);

    const rogueCard = el('div', 'aogs-q-card');
    rogueCard.appendChild(el('div', 'aogs-q-card-subhead', labels.toolsRogueTitle));
    rogueCard.appendChild(el('div', 'aogs-q-muted', labels.toolsRogueDesc));
    const rogueActions = el('div', 'aogs-q-rogue-actions');
    const rogueBtn = el('button', 'aogs-q-primary-btn', rogueIframeOpen ? labels.toolsRogueClose : labels.toolsRogueOpen);
    rogueBtn.type = 'button';
    rogueBtn.addEventListener('click', () => {
      rogueIframeOpen = !rogueIframeOpen;
      renderModalContent();
    });
    rogueActions.appendChild(rogueBtn);
    const popoutBtn = el('button', 'aogs-q-action-btn', labels.toolsRoguePopout);
    popoutBtn.type = 'button';
    popoutBtn.addEventListener('click', () => {
      window.open('/api/aogs/rogue-events/', '_blank', 'noopener,noreferrer');
    });
    rogueActions.appendChild(popoutBtn);
    rogueCard.appendChild(rogueActions);
    if (rogueIframeOpen) {
      const frameWrap = el('div', 'aogs-q-rogue-frame-wrap');
      const frame = document.createElement('iframe');
      frame.className = 'aogs-q-rogue-frame';
      frame.src = '/api/aogs/rogue-events/';
      frame.title = labels.toolsRogueTitle;
      frameWrap.appendChild(frame);
      rogueCard.appendChild(frameWrap);
    }
    wrap.appendChild(rogueCard);

    const cliCard = el('div', 'aogs-q-card');
    cliCard.appendChild(el('div', 'aogs-q-card-subhead', labels.toolsCliTitle));
    cliCard.appendChild(el('div', 'aogs-q-muted', labels.toolsCliDesc));
    const pyCmd = (toolsData && toolsData.python_cmd) || '.\\.venv\\Scripts\\python.exe';
    const cmds = [
      { name: 'Starsavior2', cmd: `${pyCmd} -m dev_tools.run_tool Starsavior2` },
      { name: 'CrosscoreStory', cmd: `${pyCmd} -m dev_tools.run_tool CrosscoreStory` },
    ];
    for (const item of cmds) {
      const row = el('div', 'aogs-q-cli-row');
      row.appendChild(el('code', 'aogs-q-cli-cmd', item.cmd));
      const copyBtn = el('button', 'aogs-q-mini-btn', labels.toolsCopyBtn);
      copyBtn.type = 'button';
      copyBtn.addEventListener('click', () => {
        if (navigator.clipboard && navigator.clipboard.writeText) {
          navigator.clipboard.writeText(item.cmd).then(() => {
            copyBtn.textContent = labels.toolsCopied;
            setTimeout(() => { copyBtn.textContent = labels.toolsCopyBtn; }, 1500);
          }).catch(() => { });
        }
      });
      row.appendChild(copyBtn);
      cliCard.appendChild(row);
    }
    wrap.appendChild(cliCard);
    body.appendChild(wrap);
  }

  function renderModalContent() {
    if (!modalBackdrop || !latestData) return;
    const data = latestData;
    const lang = data.lang || detectLang();
    const labels = getLabels(lang);

    const running = data.running || null;
    const pending = data.pending || [];
    const waiting = data.waiting || [];
    const allItems = [...(running ? [running] : []), ...pending, ...waiting];

    const runCount = running ? 1 : 0;
    const total = runCount + pending.length + waiting.length;

    const headerTitle = modalBackdrop.querySelector('.aogs-q-modal-title');
    if (headerTitle) headerTitle.textContent = `${data.config} · ${labels.modalTitle}`;

    const badge = modalBackdrop.querySelector('.aogs-q-state-badge');
    if (badge) {
      badge.textContent = getStateLabel(data.worker_state, lang);
      badge.dataset.state = data.worker_state || 'idle';
    }

    const meta = modalBackdrop.querySelector('.aogs-q-modal-meta');
    if (meta) meta.textContent = labels.totalSuffix(total);

    const modeTabsWrap = modalBackdrop.querySelector('.aogs-q-mode-tabs');
    if (modeTabsWrap) {
      modeTabsWrap.innerHTML = '';
      const modes = [
        { key: 'schedule', label: labels.modalTabSchedule },
        { key: 'serial', label: labels.modalTabSerial },
        { key: 'tools', label: labels.modalTabTools },
      ];
      for (const m of modes) {
        const mbtn = el('button', activeModalTab === m.key ? 'aogs-q-mode-tab active' : 'aogs-q-mode-tab', m.label);
        mbtn.type = 'button';
        mbtn.addEventListener('click', () => switchModalTab(m.key));
        modeTabsWrap.appendChild(mbtn);
      }
    }

    const toolbar = modalBackdrop.querySelector('.aogs-q-toolbar');
    if (toolbar) toolbar.style.display = activeModalTab === 'schedule' ? '' : 'none';

    const body = modalBackdrop.querySelector('.aogs-q-body');
    if (!body) return;
    const prevScrollTop = body.scrollTop;
    body.innerHTML = '';

    if (activeModalTab === 'serial') {
      renderSerialPanel(body, labels);
      body.scrollTop = 0;
      return;
    }
    if (activeModalTab === 'tools') {
      renderToolsPanel(body, labels);
      body.scrollTop = 0;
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
    if (!latestData) {
      fetchQueue(true).then(() => {
        if (latestData) openModal(initialTab);
      });
      return;
    }
    if (modalOpen) {
      if (initialTab && initialTab !== activeModalTab) switchModalTab(initialTab);
      return;
    }
    modalOpen = true;
    activeModalTab = initialTab || 'schedule';
    activeTab = 'all';
    activeGame = 'all';
    searchQuery = '';
    runGameStatus = '';
    serialStatusMsg = '';
    toolsStatusMsg = '';

    const lang = latestData.lang || detectLang();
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
    if (activeModalTab === 'serial') loadSerialQueue();
    if (activeModalTab === 'tools') loadResonanceStatus();
    renderModalContent();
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
    latestSig = '';
    toolsData = null;
    toolsStatusMsg = '';
    serialData = null;
    serialStatusMsg = '';
    serialDraft = null;
    runGameStatus = '';
    runGamePending = false;
    rogueIframeOpen = false;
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
    if (inFlight) {
      if (force) pendingForceRefresh = true;
      return;
    }
    const now = Date.now();
    if (!force && now - lastFetchAt < 1200) return;

    inFlight = true;
    lastFetchAt = now;
    try {
      const lang = detectLang();
      const refreshParam = force ? '&refresh=1' : '';
      const url = `/api/aogs/queue?config=${encodeURIComponent(cfg)}&lang=${encodeURIComponent(lang)}${refreshParam}`;
      const res = await fetch(url, { credentials: 'same-origin', cache: 'no-store' });
      if (!res.ok) return;
      const data = await res.json();
      if (!data || data.config !== parseConfigName()) return;
      const sig = payloadSignature(data);
      const changed = sig !== latestSig;
      latestData = data;
      latestSig = sig;
      if (changed || !document.querySelector('[data-slot="scheduler"].aogs-q-enhanced')) {
        renderSidebar();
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
      inFlight = false;
      if (pendingForceRefresh) {
        pendingForceRefresh = false;
        setTimeout(() => fetchQueue(true), 0);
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
      if (parseConfigName() && (document.querySelector('[data-slot="scheduler"]') || modalOpen)) {
        fetchQueue(false);
      }
    }, interval);
  }

  function onDomTick() {
    const cfg = parseConfigName();
    if (cfg !== activeConfig) {
      fetchQueue(true);
    } else if (cfg && latestData && document.querySelector('[data-slot="scheduler"]') && !document.querySelector('[data-slot="scheduler"] > .aogs-q-box')) {
      renderSidebar();
    }
    enhanceOverviewProgress();
  }

  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && modalOpen) closeModal();
  });

  window.addEventListener('popstate', () => onDomTick());
  document.addEventListener('visibilitychange', () => {
    if (!document.hidden && parseConfigName()) fetchQueue(true);
  });

  function isOwnOverlayNode(node) {
    if (!node) return false;
    const target = node.nodeType === 1 ? node : node.parentElement;
    return !!(target && target.closest && target.closest('.aogs-q-backdrop, .aogs-q-box'));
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

  onDomTick();
  schedulePoll();
})();
