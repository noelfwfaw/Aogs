"""Backend API and frontend overlay tests for Resonance Trade market check & 30-day profit ledger."""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import trio
from starlette.requests import Request

from deploy.patches import api_queue_and_games
from tests.test_deploy_updater import _run_node_queue_ui_script


def _make_json_req(method: str, path: str, body: dict | None = None) -> Request:
    raw = json.dumps(body).encode('utf-8') if body is not None else b''

    async def _receive():
        return {'type': 'http.request', 'body': raw, 'more_body': False}

    scope = {
        'type': 'http',
        'method': method,
        'path': path,
        'headers': [(b'content-type', b'application/json')] if body is not None else [],
    }
    return Request(scope, receive=_receive)


def test_read_resonance_status_includes_full_30d_profit_fields():
    fake_daily = [
        {
            'date': f'2026-12-{day:02d}',
            'count': 3,
            'total': 100000 * day,
            'caravan_total': 60000 * day,
            'passenger_total': 30000 * day,
            'prison_total': 10000 * day,
            'caravan_restock': {'total': 2, 'text': '2', 'known_count': 2, 'unknown_count': 0},
            'delta_text': '▲ +100,000 (+10.0%)',
            'delta_color': '#28a745',
        }
        for day in range(20, 10, -1)
    ]
    fake_summary = {
        'today_key': '2026-12-20',
        'today_total': 2000000,
        'today_count': 3,
        'today_avg': 666667,
        'today_caravan': 1200000,
        'today_passenger': 600000,
        'today_prison': 200000,
        'today_delta_text': '▲ +100,000 (+5.3%)',
        'today_delta_color': '#28a745',
        'total_30d': 15500000,
        'caravan_30d': 9300000,
        'passenger_30d': 4650000,
        'prison_30d': 1550000,
        'count_30d': 30,
        'active_days': 10,
        'avg_day_30d': 1550000,
        'best_day': ('2026-12-20', 2000000),
        'today_restock': {'total': 2, 'text': '2', 'known_count': 2, 'unknown_count': 0},
        'restock_30d': {'total': 18, 'text': '18（仅已记录，缺 1 笔）', 'known_count': 18, 'unknown_count': 1},
        'today_trades': [{'time': '12:00:00', 'from': '海角城', 'to': '武林源', 'profit': 1200000, 'restock_used': 1}],
        'overview_line': '今日利润 2,000,000',
        'daily_rows': fake_daily,
    }
    with patch('module.resonance.profit_log.summarize_profit_history', return_value=fake_summary), \
            patch('module.resonance.state_store.load_section', return_value=None):
        payload = api_queue_and_games._read_resonance_status_sync('demo', mod=None)

    profit = payload['profit']
    assert len(profit['daily_rows']) == 10
    assert profit['today_avg'] == 666667
    assert profit['today_delta_color'] == '#28a745'
    assert profit['caravan_30d'] == 9300000
    assert profit['passenger_30d'] == 4650000
    assert profit['prison_30d'] == 1550000
    assert profit['best_day'] == ['2026-12-20', 2000000]
    assert profit['today_restock']['text'] == '2'
    assert '缺 1 笔' in profit['restock_30d']['text']
    assert len(profit['today_trades']) == 1


def test_resonance_market_check_endpoint_validation_and_refresh():
    fake_mod = MagicMock()
    fake_mod.config_read.return_value = {'ResonanceTrade': {'ResonanceTrade': {'MarketFilter': 'great'}}}

    async def _run():
        # Missing config -> 400
        resp_missing = await api_queue_and_games._aogs_resonance_market_check_endpoint(
            _make_json_req('POST', '/api/aogs/resonance-market-check', {})
        )
        assert resp_missing.status_code == 400

        # Valid config -> invokes refresh_market_status_for_webui and returns refreshed payload
        fake_scan = SimpleNamespace(data={'aogs': SimpleNamespace(mod='aogs')}, reinit=MagicMock())
        fake_loader = SimpleNamespace(dict_mod={'aogs': fake_mod})
        fake_preload = SimpleNamespace(wait=lambda _m: trio.lowlevel.checkpoint())
        refreshed = {'ok': True, 'config': 'aogs', 'market': {'summary': {'badge': '行情达标，正常跑商'}}}

        with patch('alasio.backend.topic.scan.ConfigScanSource', return_value=fake_scan), \
                patch('alasio.config.entry.loader.MOD_LOADER', fake_loader), \
                patch('alasio.config.entry.preload.MOD_PRELOAD', fake_preload), \
                patch('module.resonance.market.refresh_market_status_for_webui', return_value={'status': 'pass'}) as m_ref, \
                patch.object(api_queue_and_games, '_read_resonance_status_sync', return_value=refreshed):
            resp_ok = await api_queue_and_games._aogs_resonance_market_check_endpoint(
                _make_json_req('POST', '/api/aogs/resonance-market-check', {'config': 'aogs'})
            )
            assert resp_ok.status_code == 200
            assert json.loads(resp_ok.body)['market']['summary']['badge'] == '行情达标，正常跑商'
            m_ref.assert_called_once_with('aogs', {'MarketFilter': 'great'})

        # Refresh returns None -> 500
        with patch('alasio.backend.topic.scan.ConfigScanSource', return_value=fake_scan), \
                patch('alasio.config.entry.loader.MOD_LOADER', fake_loader), \
                patch('alasio.config.entry.preload.MOD_PRELOAD', fake_preload), \
                patch('module.resonance.market.refresh_market_status_for_webui', return_value=None):
            resp_err = await api_queue_and_games._aogs_resonance_market_check_endpoint(
                _make_json_req('POST', '/api/aogs/resonance-market-check', {'config': 'aogs'})
            )
            assert resp_err.status_code == 500

    trio.run(_run)


def test_frontend_inline_trade_market_and_profit_cards():
    node_res = _run_node_queue_ui_script(r"""
  const h = createHarness('/config/demo');
  await new Promise((r) => setImmediate(r));
  // createHarness ships a minimal prison card without card-content; remove it
  // so this test exercises the full card-header/card-content DOM layout.
  const stalePrison = h.document.querySelector('[data-group-key="card-ResonancePrison-ResonancePrison"]');
  if (stalePrison) stalePrison.remove();

  const wrapper = h.document.createElement('div');
  wrapper.setAttribute('data-group-key', 'card-ResonanceTrade-ResonanceTrade');
  const card = h.document.createElement('div');
  card.setAttribute('data-slot', 'card');
  wrapper.appendChild(card);
  h.document.body.appendChild(wrapper);

  const initialPayload = {
    ok: true,
    config: 'demo',
    market: {
      summary: {
        badge: '行情不足，等待复查',
        color: '#e67e22',
        detail_lines: [
          '行情打分：62.0 分位（较好 | 当前门槛：大行情 ≥ P85）',
          '当前最优路线：2城环: 海角城→武林源',
        ],
      },
    },
    profit: {
      today_key: '2026-12-30',
      today_total: 7969583,
      today_count: 7,
      today_avg: 1138512,
      today_caravan: 3979449,
      today_passenger: 3811124,
      today_prison: 179010,
      today_delta_text: '▼ -8,000,000 (-50.1%)',
      today_delta_color: '#dc3545',
      total_30d: 445508793,
      caravan_30d: 372148035,
      passenger_30d: 50796477,
      prison_30d: 22564281,
      count_30d: 434,
      active_days: 22,
      avg_day_30d: 20250400,
      best_day: ['2026-12-15', 67989753],
      today_restock: { total: 0, text: '0' },
      restock_30d: { total: 338, text: '338（仅已记录，缺 42 笔）' },
      today_trades: [
        { time: '12:10:00', from: '海角城', to: '武林源', profit: 2100000, restock_used: 1 },
      ],
      daily_rows: [
        {
          date: '2026-12-26',
          count: 7,
          total: 7969583,
          caravan_total: 3979449,
          passenger_total: 3811124,
          prison_total: 179010,
          caravan_restock: { text: '2' },
          delta_text: '▼ -8,000,000 (-50.1%)',
          delta_color: '#dc3545',
        },
      ],
    },
  };

  const refreshedPayload = JSON.parse(JSON.stringify(initialPayload));
  refreshedPayload.market.summary = {
    badge: '行情达标，正常跑商',
    color: '#28a745',
    detail_lines: [
      '行情打分：85.5 分位（大行情 | 当前门槛：大行情 ≥ P85）',
      '当前最优路线：2城环: 海角城→武林源',
    ],
  };

  const calls = [];
  h.setFetchHandler(async (url, opts) => {
    calls.push({ url, method: (opts && opts.method) || 'GET', body: opts && opts.body ? JSON.parse(opts.body) : null });
    if (url === '/api/aogs/resonance-market-check') {
      return { ok: true, status: 200, json: async () => refreshedPayload };
    }
    return { ok: true, status: 200, json: async () => initialPayload };
  });

  h.api.setState({ toolsData: initialPayload, lastResonanceFetchAt: Date.now() });
  h.api.renderInlineTradePanels();

  const panel = card.querySelector('.aogs-trade-inline-panel');
  result.initialText = panel ? panel.textContent : '';
  result.checkBtnText = card.querySelector('.aogs-trade-check-btn').textContent;

  card.querySelector('.aogs-trade-check-btn').dispatchEvent('click');
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));

  result.calls = calls;
  result.refreshedText = panel ? panel.textContent : '';
""")
    assert '实时行情状态' in node_res['initialText']
    assert '行情不足，等待复查' in node_res['initialText']
    assert '跑商与客运收益记录（近30天·按05:00日结）' in node_res['initialText']
    assert '338（仅已记录，缺 42 笔）' in node_res['initialText']
    assert '2026-12-26' in node_res['initialText']
    assert '67,989,753' in node_res['initialText']
    assert node_res['checkBtnText'] == '立即检测行情'
    assert node_res['calls'] == [
        {'url': '/api/aogs/resonance-market-check', 'method': 'POST', 'body': {'config': 'demo'}},
    ]
    assert '行情达标，正常跑商' in node_res['refreshedText']
    assert '85.5 分位' in node_res['refreshedText']


def test_resonance_inline_panel_positions_match_algs():
    from tests.test_deploy_updater import _run_node_queue_ui_script

    node_res = _run_node_queue_ui_script(r"""
  const h = createHarness('/config/demo');
  await new Promise((r) => setImmediate(r));
  // createHarness ships a minimal prison card without card-content; remove it
  // so this test exercises the full card-header/card-content DOM layout.
  const stalePrison = h.document.querySelector('[data-group-key="card-ResonancePrison-ResonancePrison"]');
  if (stalePrison) stalePrison.remove();

  function makeCard(groupKey) {
    const wrapper = h.document.createElement('div');
    wrapper.setAttribute('data-group-key', groupKey);
    const card = h.document.createElement('div');
    card.setAttribute('data-slot', 'card');
    const header = h.document.createElement('div');
    header.setAttribute('data-slot', 'card-header');
    const content = h.document.createElement('div');
    content.setAttribute('data-slot', 'card-content');
    content.className = 'arg-card-content';
    card.appendChild(header);
    card.appendChild(content);
    wrapper.appendChild(card);
    h.document.body.appendChild(wrapper);
    return card;
  }

  const tradeCard = makeCard('card-ResonanceTrade-ResonanceTrade');
  const prisonCard = makeCard('card-ResonancePrison-ResonancePrison');
  const wtCard = makeCard('card-ResonanceWinterTower-ResonanceWinterTower');
  const dispatchCard = makeCard('card-ResonanceDispatch-ResonanceDispatch');
  const plannerCard = makeCard('card-ResonanceMaterialPlanner-ResonanceMaterialPlanner');

  h.api.setState({
    toolsData: { config: 'demo', market: null, profit: null, prison: null, winter_tower: null, dispatch: null, planner: null },
    toolsLoading: false,
    lastResonanceFetchAt: Date.now(),
  });
  h.api.renderInlineTradePanels();
  h.api.renderInlinePrisonPanels();
  h.api.renderInlineWinterTowerPanel();
  h.api.renderInlineDispatchPanel();
  h.api.renderInlineMaterialPlannerPanel();

  const summarize = (card) => card.children.map((ch) => ({
    slot: ch.getAttribute('data-slot') || '',
    cls: ch.className || '',
    isTop: ch.classList.contains('aogs-inline-panel-top'),
  }));

  result.trade = summarize(tradeCard);
  result.prison = summarize(prisonCard);
  result.wt = summarize(wtCard);
  result.dispatch = summarize(dispatchCard);
  result.planner = summarize(plannerCard);
""")
    for top_key, panel_cls in (
        ('trade', 'aogs-trade-inline-panel'),
        ('prison', 'aogs-prison-inline-panel'),
        ('wt', 'aogs-wt-inline-panel'),
    ):
        children = node_res[top_key]
        assert children[0]['slot'] == 'card-header'
        assert panel_cls in children[1]['cls']
        assert children[1]['isTop'] is True
        assert children[2]['slot'] == 'card-content'

    for bottom_key, panel_cls in (
        ('dispatch', 'aogs-dispatch-inline-panel'),
        ('planner', 'aogs-planner-inline-panel'),
    ):
        children = node_res[bottom_key]
        assert children[0]['slot'] == 'card-header'
        assert children[1]['slot'] == 'card-content'
        assert panel_cls in children[2]['cls']
        assert children[2]['isTop'] is False
