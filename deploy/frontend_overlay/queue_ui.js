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
    return `${data.config}|${data.lang}|${data.worker_state}|${r}|${p}|${w}`;
  }

  function jumpToTask(item) {
    if (!item || !item.nav) return;
    closeModal();
    const gameName = item.game_name || item.nav;
    const navRoot = document.querySelector('nav[aria-label="Configuration Navigation"]');
    if (!navRoot) return;

    const findAndClickCard = () => {
      const btns = Array.from(navRoot.querySelectorAll('[data-slot="button"]'));
      const bareName = (item.name || '').split(/[·:]/).pop().trim();
      const target = btns.find((b) => {
        const txt = (b.textContent || '').trim();
        return txt && (txt === item.name || (bareName && txt.includes(bareName)));
      });
      if (target) {
        target.click();
        return true;
      }
      return false;
    };

    const triggers = Array.from(navRoot.querySelectorAll('[data-slot="accordion-trigger"]'));
    const trig = triggers.find((tr) => (tr.textContent || '').includes(gameName));
    if (trig && trig.getAttribute('aria-expanded') !== 'true') {
      trig.click();
      setTimeout(findAndClickCard, 120);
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
      if (gameMap.size > 1) {
        gamesWrap.style.display = 'flex';
        const allChip = el('button', activeGame === 'all' ? 'aogs-q-game-chip active' : 'aogs-q-game-chip', labels.allGames);
        allChip.type = 'button';
        allChip.addEventListener('click', () => {
          activeGame = 'all';
          renderModalContent();
        });
        gamesWrap.appendChild(allChip);
        for (const [gk, gn] of gameMap.entries()) {
          const chip = el('button', activeGame === gk ? 'aogs-q-game-chip active' : 'aogs-q-game-chip', gn);
          chip.type = 'button';
          chip.addEventListener('click', () => {
            activeGame = gk;
            renderModalContent();
          });
          gamesWrap.appendChild(chip);
        }
      } else {
        gamesWrap.style.display = 'none';
      }
    }

    const body = modalBackdrop.querySelector('.aogs-q-body');
    if (!body) return;
    const prevScrollTop = body.scrollTop;
    body.innerHTML = '';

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

  function openModal() {
    if (!latestData) {
      fetchQueue(true).then(() => {
        if (latestData) openModal();
      });
      return;
    }
    if (modalOpen) return;
    modalOpen = true;
    activeTab = 'all';
    activeGame = 'all';
    searchQuery = '';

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

  async function fetchQueue(force) {
    const cfg = parseConfigName();
    if (!cfg) {
      activeConfig = '';
      latestData = null;
      latestSig = '';
      return;
    }
    if (cfg !== activeConfig) {
      activeConfig = cfg;
      latestData = null;
      latestSig = '';
      if (modalOpen) closeModal();
    }
    if (document.hidden && !force) return;
    if (inFlight) return;
    const now = Date.now();
    if (!force && now - lastFetchAt < 1200) return;

    inFlight = true;
    lastFetchAt = now;
    try {
      const lang = detectLang();
      const url = `/api/aogs/queue?config=${encodeURIComponent(cfg)}&lang=${encodeURIComponent(lang)}`;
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
        if (modalOpen) {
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
