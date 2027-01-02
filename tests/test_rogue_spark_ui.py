# -*- coding: utf-8 -*-
"""Unit tests for ChaoszeroRogue per-slot character and spark-form WebUI helpers."""

import queue
import unittest
from unittest.mock import MagicMock, patch

from module.chaoszero.rogue import spark_catalog as rogue_cards


class RogueSparkCatalogTest(unittest.TestCase):
    def test_catalog_covers_all_characters_with_four_spark_cards_each(self):
        chars, by_char = rogue_cards.spark_catalog()
        self.assertEqual(len(chars), 42)
        self.assertEqual(len(by_char), 42)
        for entry in chars:
            cards = by_char[entry['id']]
            self.assertEqual(len(cards), 4)
            for card in cards:
                self.assertEqual([f['index'] for f in card['forms']], [1, 2, 3, 4, 5])
        self.assertEqual(rogue_cards.resolve_character_id('custom_blazebel'), '30136')
        blaze = {c['name']: c for c in by_char['30136']}
        self.assertEqual(set(blaze), {'飄散的火花', '火焰之觸', '芙蕾雅的祝福', '共鳴的火花'})
        self.assertIn('30138', by_char)
        self.assertIn('30142', by_char)
        self.assertEqual(blaze['飄散的火花']['cost'], 0)
        self.assertEqual(blaze['飄散的火花']['category'], 'CARD_SKILL')
        self.assertNotIn('此卡牌費用減少1', rogue_cards.god_spark_options(blaze['飄散的火花']))
        self.assertIn('獲得AP1', rogue_cards.god_spark_options(blaze['飄散的火花']))
        self.assertIn('常態弱點攻擊', rogue_cards.god_spark_options(blaze['火焰之觸']))
        self.assertIn('此卡牌費用減少1', rogue_cards.god_spark_options(blaze['火焰之觸']))
        self.assertIn('此卡牌費用減少1', rogue_cards.god_spark_options(blaze['共鳴的火花']))

    def test_character_name_localization(self):
        entry = {'id': '1003', 'names': {'en': 'Nia', 'zhs': '妮雅简', 'zht': '妮雅繁'}}
        self.assertEqual(rogue_cards.character_name(entry, 'zh-CN'), '妮雅简')
        self.assertEqual(rogue_cards.character_name(entry, 'zh-TW'), '妮雅繁')
        self.assertEqual(rogue_cards.character_name(entry, 'en-US'), 'Nia')

    def test_parse_and_update_spark_filter_preserves_other_rules(self):
        source = '# keep comment\nG和弦 = 3\n劍之雨 = 2\n喘氣 = 上膛,痛苦\n'
        parsed = rogue_cards.parse_spark_filter(source)
        self.assertEqual(parsed, {'G和弦': '3', '劍之雨': '2', '喘氣': '上膛,痛苦'})

        updated = rogue_cards.update_spark_filter(source, 'G和弦', '5')
        self.assertIn('# keep comment', updated)
        self.assertIn('G和弦 = 5', updated)
        self.assertIn('劍之雨 = 2', updated)
        self.assertIn('喘氣 = 上膛,痛苦', updated)

        removed = rogue_cards.update_spark_filter(updated, 'G和弦', '')
        self.assertNotIn('G和弦', removed)
        self.assertIn('劍之雨 = 2', removed)

        added = rogue_cards.update_spark_filter(removed, '慢板', '4')
        self.assertTrue(added.endswith('慢板 = 4'))

        normalized = rogue_cards.update_spark_filter('劍 之 雨 = 1', '劍之雨', '4')
        self.assertEqual(normalized, '劍之雨 = 4')

    def test_deck_catalog_and_delete_filter_helpers(self):
        deck = rogue_cards.deck_catalog()
        self.assertEqual(len(deck), 42)
        blaze = {c['name']: c for c in deck['30136']}
        self.assertEqual(blaze['紅色火焰']['kind'], 'basic')
        self.assertEqual(blaze['蔚藍火焰']['count'], 2)
        self.assertEqual(blaze['蔚藍火焰']['kind'], 'basic')
        self.assertEqual(blaze['飄散的火花']['kind'], 'spark')
        self.assertEqual(blaze['火花的殘影']['kind'], 'unique')
        heidi = {c['name']: c for c in deck['30093']}
        self.assertEqual(heidi['劍光']['count'], 2)
        self.assertEqual(heidi['劍光']['kind'], 'basic')
        self.assertEqual(heidi['劍幕']['count'], 1)
        self.assertEqual(heidi['劍之雨']['kind'], 'spark')
        self.assertEqual(heidi['凝結極光']['kind'], 'unique')

        parsed = rogue_cards.parse_delete_filter('# comment\n劍幕 = 1\n劍光 = 2\n無效 = 0\n')
        self.assertEqual(parsed, [('劍幕', 1), ('劍光', 2)])
        updated = rogue_cards.update_delete_filter('劍幕 = 1\n劍光 = 2', '劍光', 1)
        self.assertEqual(updated, '劍幕 = 1\n劍光 = 1')
        removed = rogue_cards.update_delete_filter(updated, '劍幕', 0)
        self.assertEqual(removed, '劍光 = 1')

        # 30093 = 劍光, 1039 = 水護盾
        ordered = rogue_cards.prioritize_delete_rules(
            [('劍光', 2), ('水護盾', 1)],
            ['30093', '1039', ''],
            preferred_slot=2,
        )
        self.assertEqual(ordered, [('水護盾', 1), ('劍光', 2)])


class RogueSparkAlasioAPITest(unittest.TestCase):
    def _make_fake_mod(self, initial_cfg):
        store = dict(initial_cfg)
        mod = MagicMock()

        def fake_read(_config_name, _ref):
            return {'ChaoszeroRogue': {'ChaoszeroRogue': dict(store)}}

        def fake_batch_set(_config_name, events):
            resps = []
            for ev in events:
                store[ev.arg] = ev.value
                resps.append(ev)
            return True, resps

        mod.config_read.side_effect = fake_read
        mod.config_batch_set.side_effect = fake_batch_set
        return mod, store

    def _make_req(self, method, path, body=None, query=''):
        import json
        from starlette.requests import Request

        raw = json.dumps(body).encode('utf-8') if body is not None else b''

        async def _receive():
            return {'type': 'http.request', 'body': raw, 'more_body': False}

        scope = {
            'type': 'http',
            'method': method,
            'path': path,
            'query_string': query.encode('utf-8'),
            'headers': [(b'content-type', b'application/json')] if body is not None else [],
        }
        return Request(scope, receive=_receive)

    def test_state_and_update_cover_slots_sparks_gods_check_and_remove(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        import trio
        from deploy.patches import api_chaoszero_rogue
        from module.chaoszero.rogue import events as rogue_events

        mod, store = self._make_fake_mod({
            'RogueSlot1Member': 'custom_blazebel',
            'RogueSlot2Member': '',
            'RogueSlot3Member': '',
            'RogueRemoveMember': 1,
            'RogueSparkFilter': 'G和弦 = 3\n慢板 = 自訂關鍵詞\n劍之雨 = 2',
            'RogueGodSparkFilter': '',
            'RogueDeleteFilter': '增幅治療 = 2',
            'RogueSparkCheckCard': '',
        })

        with TemporaryDirectory() as directory:
            seen_path = Path(directory) / 'rogue_event_seen.json'
            with patch.object(rogue_events, 'EVENT_SEEN_FILE', str(seen_path)), \
                    patch('alasio.backend.topic._config_event.on_config_event') as mock_emit:
                state = api_chaoszero_rogue._build_rogue_state_sync('demo', mod, 'zh-CN')
                self.assertEqual(len(state['characters']), 42)
                char_ids = [c['id'] for c in state['characters']]
                self.assertIn('30136', char_ids)
                self.assertIn('30138', char_ids)
                self.assertIn('30142', char_ids)
                # Legacy alias resolves to 30136
                self.assertEqual(state['slots'], ['30136', '', ''])
                self.assertEqual(len(state['spark_groups']), 1)

                # Update slots (1003, 1004, duplicate 1003)
                state = api_chaoszero_rogue._apply_rogue_update_sync(
                    'demo', mod, 'zh-CN', {'action': 'set_slot', 'slot': 1, 'cid': '1003'}
                )
                state = api_chaoszero_rogue._apply_rogue_update_sync(
                    'demo', mod, 'zh-CN', {'action': 'set_slot', 'slot': 2, 'cid': '1004'}
                )
                state = api_chaoszero_rogue._apply_rogue_update_sync(
                    'demo', mod, 'zh-CN', {'action': 'set_slot', 'slot': 3, 'cid': '1003'}
                )
                self.assertEqual(len(state['spark_groups']), 2)
                self.assertEqual(sum(len(g['cards']) for g in state['spark_groups']), 8)
                self.assertEqual(sum(len(g['cards']) for g in state['remove_groups']), 14)
                self.assertEqual(state['active_deck_slot'], 1)
                self.assertEqual([b['slot'] for b in state['deck_builders']], [1, 2])
                self.assertTrue(state['deck_builders'][0]['is_primary'])
                self.assertFalse(state['deck_builders'][1]['is_primary'])
                self.assertTrue(state['deck_builders'][0]['is_copy_slot'])
                self.assertFalse(state['deck_builders'][1]['is_copy_slot'])

                # Check custom preserved & form update works
                spark_by_name = {c['name']: c for g in state['spark_groups'] for c in g['cards']}
                self.assertEqual(spark_by_name['G和弦']['current'], '3')
                self.assertEqual(spark_by_name['慢板']['current'], '__custom__')
                self.assertTrue(spark_by_name['慢板']['is_custom'])
                self.assertEqual(spark_by_name['連續擊發']['current'], '')

                # Setting __custom__ is a no-op
                before_spark = store['RogueSparkFilter']
                api_chaoszero_rogue._apply_rogue_update_sync(
                    'demo', mod, 'zh-CN', {'action': 'set_spark_form', 'card_name': '慢板', 'choice': '__custom__'}
                )
                self.assertEqual(store['RogueSparkFilter'], before_spark)

                # Set spark form + neutral spark alias
                state = api_chaoszero_rogue._apply_rogue_update_sync(
                    'demo', mod, 'zh-CN', {'action': 'set_spark_form', 'card_name': '連續擊發', 'choice': '6'}
                )
                self.assertIn('連續擊發 = 6', store['RogueSparkFilter'])
                self.assertIn('劍之雨 = 2', store['RogueSparkFilter'])
                self.assertIn('慢板 = 自訂關鍵詞', store['RogueSparkFilter'])

                # Retry check options & selection (4-slot multi-card + conditional god spark)
                opt_vals = [o['value'] for o in state['spark_check_options']]
                self.assertCountEqual(opt_vals, ['G和弦', '慢板', '連續擊發'])
                self.assertEqual(len(state['spark_check_slots']), 4)
                self.assertFalse(all(o['has_god_sparks'] for o in state['spark_check_options']))

                # Legacy single-card setter stays backward compatible
                state = api_chaoszero_rogue._apply_rogue_update_sync(
                    'demo', mod, 'zh-CN', {'action': 'set_spark_check_card', 'card_name': 'G和弦'}
                )
                self.assertEqual(state['spark_check_card'], 'G和弦')
                self.assertEqual(state['spark_check_slots'][0]['card'], 'G和弦')
                self.assertFalse(state['spark_check_slots'][0]['has_god_sparks'])

                # God spark add / reorder / delete / clear
                state = api_chaoszero_rogue._apply_rogue_update_sync(
                    'demo', mod, 'zh-CN', {'action': 'add_god_spark', 'card_name': 'G和弦', 'affix': '獲得AP1'}
                )
                # Now G和弦 has preferred god sparks -> slot 0 exposes has_god_sparks=True
                self.assertTrue(state['spark_check_slots'][0]['has_god_sparks'])
                state = api_chaoszero_rogue._apply_rogue_update_sync(
                    'demo', mod, 'zh-CN', {'action': 'set_spark_check_slot', 'index': 0, 'require_god': True}
                )
                self.assertTrue(state['spark_check_slots'][0]['require_god'])
                self.assertEqual(store['RogueSparkCheckCard'], 'G和弦 | god')
                # Adding a second card & deduplicating moves cleanly
                state = api_chaoszero_rogue._apply_rogue_update_sync(
                    'demo', mod, 'zh-CN', {'action': 'set_spark_check_slot', 'index': 1, 'card_name': '連續擊發'}
                )
                self.assertEqual(store['RogueSparkCheckCard'], 'G和弦 | god\n連續擊發')
                # Selecting G和弦 on slot 2 clears duplicate from slot 0 and resets require_god
                state = api_chaoszero_rogue._apply_rogue_update_sync(
                    'demo', mod, 'zh-CN', {'action': 'set_spark_check_slot', 'index': 2, 'card_name': 'G和弦'}
                )
                self.assertEqual(store['RogueSparkCheckCard'], '連續擊發\nG和弦')

                state = api_chaoszero_rogue._apply_rogue_update_sync(
                    'demo', mod, 'zh-CN', {'action': 'add_god_spark', 'card_name': 'G和弦', 'affix': '此卡牌費用減少1'}
                )
                self.assertEqual(store['RogueGodSparkFilter'], 'G和弦 = 獲得AP1 > 此卡牌費用減少1')
                api_chaoszero_rogue._apply_rogue_update_sync(
                    'demo', mod, 'zh-CN', {'action': 'god_spark_action', 'card_name': 'G和弦', 'op': 'up', 'index': 1}
                )
                self.assertEqual(store['RogueGodSparkFilter'], 'G和弦 = 此卡牌費用減少1 > 獲得AP1')
                api_chaoszero_rogue._apply_rogue_update_sync(
                    'demo', mod, 'zh-CN', {'action': 'god_spark_action', 'card_name': 'G和弦', 'op': 'del', 'index': 0}
                )
                self.assertEqual(store['RogueGodSparkFilter'], 'G和弦 = 獲得AP1')
                state = api_chaoszero_rogue._apply_rogue_update_sync(
                    'demo', mod, 'zh-CN', {'action': 'god_spark_action', 'card_name': 'G和弦', 'op': 'clear'}
                )
                self.assertEqual(store['RogueGodSparkFilter'], '')
                self.assertFalse(any(s['has_god_sparks'] for s in state['spark_check_slots']))

                # Remove card & priority slot reorder
                state = api_chaoszero_rogue._apply_rogue_update_sync(
                    'demo', mod, 'zh-CN', {'action': 'set_remove_card', 'card_name': '掃弦', 'count': 1}
                )
                self.assertIn('掃弦 = 1', store['RogueDeleteFilter'])
                self.assertIn('增幅治療 = 2', store['RogueDeleteFilter'])
                state = api_chaoszero_rogue._apply_rogue_update_sync(
                    'demo', mod, 'zh-CN', {'action': 'set_remove_member', 'slot': 2}
                )
                self.assertEqual(state['remove_groups'][0]['slot'], 2)
                self.assertTrue(state['remove_groups'][0]['is_priority'])
                self.assertGreaterEqual(mock_emit.call_count, 10)

                # Starlette endpoint validation (400 / 404 / 200)
                async def _check_http():
                    import json
                    from types import SimpleNamespace

                    r_missing = await api_chaoszero_rogue._aogs_chaoszero_rogue_state(
                        self._make_req('GET', '/api/aogs/chaoszero-rogue/state')
                    )
                    self.assertEqual(r_missing.status_code, 400)

                    fake_resolve = lambda name: (mod, 200, '') if name == 'demo' else (None, 404, 'Config not found')
                    with patch.object(api_chaoszero_rogue, '_resolve_config_mod', side_effect=fake_resolve):
                        r_404 = await api_chaoszero_rogue._aogs_chaoszero_rogue_state(
                            self._make_req('GET', '/api/aogs/chaoszero-rogue/state', query='config=missing')
                        )
                        self.assertEqual(r_404.status_code, 404)

                        r_ok = await api_chaoszero_rogue._aogs_chaoszero_rogue_state(
                            self._make_req('GET', '/api/aogs/chaoszero-rogue/state', query='config=demo&lang=zh-CN')
                        )
                        self.assertEqual(r_ok.status_code, 200)
                        self.assertEqual(json.loads(r_ok.body)['slots'], ['1003', '1004', '1003'])

                        r_bad = await api_chaoszero_rogue._aogs_chaoszero_rogue_update(
                            self._make_req('POST', '/api/aogs/chaoszero-rogue/update', {'config': 'demo', 'action': 'bogus'})
                        )
                        self.assertEqual(r_bad.status_code, 400)

                        r_bad_char = await api_chaoszero_rogue._aogs_chaoszero_rogue_update(
                            self._make_req('POST', '/api/aogs/chaoszero-rogue/update', {'config': 'demo', 'action': 'set_slot', 'slot': 1, 'cid': 'not_a_char'})
                        )
                        self.assertEqual(r_bad_char.status_code, 400)

                trio.run(_check_http)

    def test_god_spark_catalog_and_ordered_filter_helpers(self):
        _, by_char = rogue_cards.spark_catalog()
        rain = next(c for c in by_char['30093'] if c['name'] == '劍之雨')
        opts = rogue_cards.god_spark_options(rain)
        self.assertEqual(len(opts), 28)
        self.assertGreater(opts.index('此卡牌費用減少1'), opts.index('獲得AP1'))
        self.assertGreater(opts.index('常態弱點攻擊'), opts.index('此卡牌費用減少1'))
        self.assertGreater(opts.index('賦予此卡牌開戰'), opts.index('抽取1'))
        self.assertNotIn('費用變更為0', opts)
        self.assertNotIn('賦予目標脆弱3', opts)

        rsp1_entries = rogue_cards.god_spark_option_entries(rain, '1')
        self.assertEqual(len(rsp1_entries), 21)
        self.assertEqual(sum(not e['is_sortie'] for e in rsp1_entries), 9)
        self.assertEqual(sum(e['is_sortie'] for e in rsp1_entries), 12)
        self.assertEqual(
            [e['is_sortie'] for e in rsp1_entries],
            sorted(e['is_sortie'] for e in rsp1_entries),
        )
        ap_entry = next(e for e in rsp1_entries if e['desc'] == '獲得AP1')
        self.assertEqual(ap_entry, {'desc': '獲得AP1', 'is_sortie': False, 'god_name': ''})
        kai_entry = next(e for e in rsp1_entries if e['desc'] == '賦予此卡牌開戰')
        self.assertEqual(kai_entry, {'desc': '賦予此卡牌開戰', 'is_sortie': True, 'god_name': '維托'})
        self.assertIn('常態弱點攻擊', rogue_cards.god_spark_options(rain, '1'))
        self.assertNotIn('常態弱點攻擊', rogue_cards.god_spark_options(rain, '3'))

        launch = next(c for c in by_char['1033'] if c['name'] == '準備發射')
        self.assertNotIn('常態弱點攻擊', rogue_cards.god_spark_options(launch))

        parsed = rogue_cards.parse_god_spark_filter(
            '劍之雨 = 獲得AP1 > 此卡牌費用減少1 > 獲得AP1\n喘氣 = 抽取1, 獲得AP1'
        )
        self.assertEqual(parsed, {'劍之雨': ['獲得AP1', '此卡牌費用減少1'], '喘氣': ['抽取1', '獲得AP1']})
        updated = rogue_cards.update_god_spark_filter('', '劍之雨', ['獲得AP1', '此卡牌費用減少1'])
        self.assertEqual(updated, '劍之雨 = 獲得AP1 > 此卡牌費用減少1')
        self.assertEqual(rogue_cards.update_god_spark_filter(updated, '劍之雨', []), '')

    def test_frontend_inline_rogue_panel_interactions(self):
        from tests.test_deploy_updater import _run_node_queue_ui_script

        node_res = _run_node_queue_ui_script(r"""
  const h = createHarness('/config/demo');
  await new Promise((r) => setImmediate(r));

  const wrapper = h.document.createElement('div');
  wrapper.setAttribute('data-group-key', 'card-ChaoszeroRogue-ChaoszeroRogue');
  const card = h.document.createElement('div');
  card.setAttribute('data-slot', 'card');
  wrapper.appendChild(card);
  h.document.body.appendChild(wrapper);

  const initialState = {
    ok: true,
    config: 'demo',
    lang: 'zh-CN',
    characters: [
      { id: '1003', name: '妮雅' },
      { id: '1004', name: '凛' },
    ],
    slots: ['1003', '1004', ''],
    remove_member: 1,
    active_deck_slot: 1,
    deck_builders: [
      {
        slot: 1,
        cid: '1003',
        name: '妮雅',
        is_primary: true,
        is_copy_slot: true,
        is_remove_priority: true,
        copy_plan: [{ card: 'G和弦', target: 3 }],
        pt: { total_pt: 60, cap_pt: 180, over_cap: false, remove_pt: 20, copy_pt: 0, god_pt: 40, final_card_count: 8 },
        cards: [
          {
            id: 'r_amp',
            name: '增幅治療',
            kind: 'basic',
            base_count: 2,
            delete_count: 1,
            target_count: 1,
            can_copy: false,
            raw_val: '',
            spark_form: '',
            is_custom: false,
            forms: [],
            selected_gods: [],
            available_gods: [],
          },
          {
            id: 'c_gchord',
            name: 'G和弦',
            kind: 'spark',
            base_count: 1,
            delete_count: 0,
            target_count: 3,
            can_copy: true,
            raw_val: '3',
            spark_form: '3',
            is_custom: false,
            forms: [{ index: 1, desc: '形态一' }, { index: 3, desc: '形态三' }],
            selected_gods: ['獲得AP1', '此卡牌費用減少1'],
            available_gods: ['賦予此卡牌開戰'],
          },
        ],
      },
      {
        slot: 2,
        cid: '1004',
        name: '凛',
        is_primary: false,
        is_copy_slot: false,
        is_remove_priority: false,
        copy_plan: [],
        pt: { total_pt: 0, cap_pt: 180, over_cap: false, remove_pt: 0, copy_pt: 0, god_pt: 0, final_card_count: 4 },
        cards: [
          {
            id: 'r_rin_basic',
            name: '劍光',
            kind: 'basic',
            base_count: 2,
            delete_count: 0,
            target_count: 2,
            can_copy: false,
            raw_val: '',
            spark_form: '',
            is_custom: false,
            forms: [],
            selected_gods: [],
            available_gods: [],
          },
        ],
      },
    ],
    spark_check_card: 'G和弦',
    spark_check_mode: 'all',
    spark_check_slots: [
      { card: 'G和弦', require_god: false, has_god_sparks: true },
      { card: '慢板', require_god: false, has_god_sparks: false },
      { card: '', require_god: false, has_god_sparks: false },
      { card: '', require_god: false, has_god_sparks: false },
    ],
    spark_check_options: [
      { value: 'G和弦', label: 'G和弦 · ③ 效果', has_god_sparks: true },
      { value: '慢板', label: '慢板 · ② 效果', has_god_sparks: false },
    ],
    raw: {
      spark_filter: 'G和弦 = 3',
      god_spark_filter: 'G和弦 = 獲得AP1 > 此卡牌費用減少1',
      delete_filter: '增幅治療 = 1',
      copy_card: 'G和弦=3',
    },
    seen_events: {
      total_seen: 1,
      total_all: 30,
      worlds: [
        { world: '藍壺', seen: 1, total: 30, events: [{ id: 'uk_300_s02_01a', name: '測試事件', seen: true }] },
      ],
    },
  };

  const calls = [];
  h.setFetchHandler(async (url, opts) => {
    const body = opts && opts.body ? JSON.parse(opts.body) : null;
    calls.push({ url, method: (opts && opts.method) || 'GET', body });
    if (url === '/api/aogs/chaoszero-rogue/seen-events/clear') {
      return { ok: true, status: 200, json: async () => ({ ok: true, seen_events: { total_seen: 0, total_all: 30, worlds: [{ world: '藍壺', seen: 0, total: 30, events: [] }] } }) };
    }
    return { ok: true, status: 200, json: async () => initialState };
  });

  h.api.setState({ rogueStateData: initialState, rogueIframeOpen: true });
  h.api.renderInlineRogueSelector();

  const panel = card.querySelector('.aogs-rogue-inline-panel');
  result.text = panel ? panel.textContent : '';
  const frame = panel.querySelector('iframe.aogs-q-rogue-frame');
  result.frameSrc = frame ? frame.src : '';

  const slotSel = panel.querySelector('select[data-rogue-slot="2"]');
  slotSel.value = '1004';
  slotSel.dispatchEvent('change');
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));

  const decBasic = panel.querySelector('button[data-rogue-deck-dec="r_amp"]');
  decBasic.dispatchEvent('click');
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));

  const sparkSel = panel.querySelector('select[data-rogue-deck-form="c_gchord"]');
  sparkSel.value = '6';
  sparkSel.dispatchEvent('change');
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));

  const godAdd = panel.querySelector('select[data-rogue-deck-god="c_gchord"]');
  godAdd.value = '賦予此卡牌開戰';
  godAdd.dispatchEvent('change');
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));

  const godUp = panel.querySelector('button[data-rogue-god-up="c_gchord:1"]');
  godUp.dispatchEvent('click');
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));

  // Switch to teammate slot tab 2 and verify teammate note & card list
  const tab2 = panel.querySelector('button[data-rogue-deck-tab="2"]');
  tab2.dispatchEvent('click');
  result.teammateText = panel.textContent;
  const tab1 = panel.querySelector('button[data-rogue-deck-tab="1"]');
  tab1.dispatchEvent('click');

  const checkSel = panel.querySelector('select[data-rogue-spark-check="1"]');
  result.checkSlotCount = panel.querySelectorAll('select[data-rogue-spark-check-slot]').length;
  result.godCb0 = !!panel.querySelector('input[data-rogue-spark-check-god="0"]');
  result.godCb1 = !!panel.querySelector('input[data-rogue-spark-check-god="1"]');
  result.godCb2 = !!panel.querySelector('input[data-rogue-spark-check-god="2"]');
  checkSel.value = 'G和弦';
  checkSel.dispatchEvent('change');
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));

  const godCb = panel.querySelector('input[data-rogue-spark-check-god="0"]');
  godCb.checked = true;
  godCb.dispatchEvent('change');
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));

  const clrBtn = panel.querySelector('button.aogs-rogue-rec-clear');
  clrBtn.dispatchEvent('click');
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));

  result.calls = calls;
""")
        self.assertIn('队伍角色选择', node_res['text'])
        self.assertIn('目标卡组构筑器（唯一生效入口）', node_res['text'])
        self.assertNotIn('角色可闪卡牌灵光设置', node_res['text'])
        self.assertNotIn('指定要移除的卡牌', node_res['text'])
        self.assertIn('复制目标配额', node_res['text'])
        self.assertIn('藍壺　1 / 30', node_res['text'])
        self.assertIn('賦予此卡牌開戰', node_res['text'])
        self.assertIn('当前为队友位', node_res['teammateText'])
        self.assertIn('劍光', node_res['teammateText'])
        self.assertEqual(node_res['frameSrc'], '/api/aogs/rogue-events/')
        self.assertEqual(node_res['checkSlotCount'], 4)
        self.assertTrue(node_res['godCb0'])
        self.assertFalse(node_res['godCb1'])
        self.assertFalse(node_res['godCb2'])
        actions = [c['body']['action'] for c in node_res['calls'] if c['url'] == '/api/aogs/chaoszero-rogue/update']
        self.assertEqual(actions, [
            'set_slot',
            'set_deck_card_count',
            'set_spark_form',
            'add_god_spark',
            'god_spark_action',
            'set_spark_check_slot',
            'set_spark_check_slot',
        ])
        self.assertTrue(any(c['url'] == '/api/aogs/chaoszero-rogue/seen-events/clear' for c in node_res['calls']))

    def test_frontend_rogue_inline_section_and_widget_order(self):
        import json
        from pathlib import Path
        from tests.test_deploy_updater import _run_node_queue_ui_script

        root = Path(__file__).resolve().parents[1]
        cfg = json.loads((root / 'module/config/chaoszero/chaoszero_config.json').read_text(encoding='utf-8'))
        i18n = json.loads((root / 'module/config/chaoszero/chaoszero_i18n.json').read_text(encoding='utf-8'))
        arg_keys = list(cfg['card-ChaoszeroRogue-ChaoszeroRogue']['ChaoszeroRogue'].keys())

        expected_order = [
            'mount-nav-bar',
            'sec-start',
            'RogueWorld', 'RogueSeasonDifficulty', 'RogueSeasonSavePt', 'RogueDreamMode',
            'RogueDistortionAdapt', 'RogueSaveKeep', 'RogueRuns', 'RogueLoop', 'RogueCure',
            'sec-build',
            'mount-deck-hub',
            'RogueSparkCheck',
            'mount-spark-check',
            'RogueMeditate', 'RogueGodSparkFirst',
            'sub-slots-prio',
            'RogueMember', 'RogueCopyMember', 'RogueRemoveMember',
            'sec-season',
            'sub-cooking',
            'RogueCookingDish1', 'RogueCookingDish2', 'RogueCookingPriority',
            'RogueCookingSlot1', 'RogueCookingSlot2', 'RogueCookingSlot3',
            'RogueWorkshopEnable', 'RogueWorkshopDispatch', 'RogueCookingAutoLearn',
            'sub-memory',
            'RogueSeasonMemoryCard', 'RogueSeasonMemoryMember', 'RogueSeasonMemoryFallbackMember',
            'sec-inrun',
            'sub-route',
            'RogueRoute', 'RogueAvoidElite', 'RogueHerald', 'RoguePick',
            'sub-equip',
            'RogueEquipFilter',
            'sub-fate',
            'RogueFateMainFilter', 'RogueFateCoreFilter',
            'sec-events',
            'mount-event-selector',
            'RogueEventPick',
            'mount-event-recorder',
            'sub-debug',
            'RogueStopBeacon', 'RogueFateCapture', 'RogueEventCapture',
        ]

        for lang in ('zh-CN', 'en-US'):
            with self.subTest(lang=lang):
                rows_meta = [
                    {'key': k, 'label': i18n['ChaoszeroRogue'][k][lang]['name']}
                    for k in arg_keys
                ]
                script = f"""
  const rowsMeta = {json.dumps(rows_meta, ensure_ascii=False)};
  const h = createHarness('/config/demo');
  await new Promise((r) => setImmediate(r));

  const wrapper = h.document.createElement('div');
  wrapper.setAttribute('data-group-key', 'card-ChaoszeroRogue-ChaoszeroRogue');
  const card = h.document.createElement('div');
  card.setAttribute('data-slot', 'card');
  const header = h.document.createElement('div');
  header.setAttribute('data-slot', 'card-header');
  const content = h.document.createElement('div');
  content.setAttribute('data-slot', 'card-content');
  content.className = 'arg-card-content';
  const hr = h.document.createElement('hr');
  const rowsBox = h.document.createElement('div');
  for (const row of rowsMeta) {{
    const rowEl = h.document.createElement('div');
    rowEl.setAttribute('data-test-arg', row.key);
    const lbl = h.document.createElement('span');
    lbl.className = 'font-medium';
    lbl.textContent = row.label;
    rowEl.appendChild(lbl);
    rowsBox.appendChild(rowEl);
  }}
  content.appendChild(hr);
  content.appendChild(rowsBox);
  card.appendChild(header);
  card.appendChild(content);
  wrapper.appendChild(card);
  h.document.body.appendChild(wrapper);

  const state = {{
    ok: true,
    config: 'demo',
    lang: {json.dumps(lang)},
    characters: [
      {{ id: '1003', name: '妮雅' }},
      {{ id: '1004', name: '凛' }},
    ],
    slots: ['1003', '', ''],
    remove_member: 1,
    active_deck_slot: 1,
    deck_builders: [
      {{
        slot: 1,
        cid: '1003',
        name: '妮雅',
        is_primary: true,
        is_copy_slot: true,
        is_remove_priority: true,
        copy_plan: [{{ card: 'G和弦', target: 3 }}],
        pt: {{ total_pt: 20, cap_pt: 180, over_cap: false, remove_pt: 20, copy_pt: 0, god_pt: 0, final_card_count: 8 }},
        cards: [
          {{
            id: 'c_gchord',
            name: 'G和弦',
            kind: 'spark',
            base_count: 1,
            delete_count: 0,
            target_count: 3,
            can_copy: true,
            raw_val: '3',
            spark_form: '3',
            is_custom: false,
            forms: [{{ index: 1, desc: '形态一' }}, {{ index: 3, desc: '形态三' }}],
            selected_gods: [],
            available_gods: ['獲得AP1'],
          }},
          {{
            id: 'r_amp',
            name: '增幅治療',
            kind: 'basic',
            base_count: 2,
            delete_count: 1,
            target_count: 1,
            can_copy: false,
            raw_val: '',
            spark_form: '',
            is_custom: false,
            forms: [],
            selected_gods: [],
            available_gods: [],
          }},
        ],
      }},
    ],
    spark_check_card: '',
    spark_check_mode: 'all',
    spark_check_options: [{{ value: 'G和弦', label: 'G和弦 · ③ 效果' }}],
    raw: {{ spark_filter: 'G和弦 = 3', god_spark_filter: '', delete_filter: '增幅治療 = 1', copy_card: 'G和弦=3' }},
    seen_events: {{ total_seen: 1, total_all: 30, worlds: [] }},
  }};

  const calls = [];
  h.setFetchHandler(async (url, opts) => {{
    calls.push({{ url, body: opts && opts.body ? JSON.parse(opts.body) : null }});
    return {{ ok: true, status: 200, json: async () => state }};
  }});

  h.api.setState({{ latestData: {{ lang: {json.dumps(lang)} }}, rogueStateData: state }});
  h.api.renderInlineRogueSelector();
  // Call a second time to verify idempotency and no duplicated mounts
  h.api.renderInlineRogueSelector();

  const isHidden = (arg) => rowsBox.querySelector(`[data-test-arg="${{arg}}"]`).classList.contains('aogs-rogue-row-hidden');
  result.hasFallbackPanel = !!card.querySelector(':scope > .aogs-rogue-inline-panel');
  result.childOrder = rowsBox.children.map((ch) => (
    ch.getAttribute('data-aogs-rogue-mount') || ch.getAttribute('data-test-arg')
  ));
  result.defaultVis = {{
    world: !isHidden('RogueWorld'),
    sparkCheck: !isHidden('RogueSparkCheck'),
    cooking: !isHidden('RogueCookingDish1'),
    route: !isHidden('RogueRoute'),
    eventPick: !isHidden('RogueEventPick'),
  }};

  // Toggle Tier 3 header open
  rowsBox.querySelector('button[data-rogue-sec-toggle="sec-season"]').dispatchEvent('click');
  result.afterSeasonClick = !isHidden('RogueCookingDish1');

  // Jump pill opens Tier 4
  rowsBox.querySelector('button[data-rogue-nav-jump="sec-inrun"]').dispatchEvent('click');
  result.afterInrunJump = !isHidden('RogueRoute');

  // Expand all opens Tier 5 too
  rowsBox.querySelector('button[data-rogue-nav-toggle-all="1"]').dispatchEvent('click');
  result.afterExpandAll = !isHidden('RogueEventPick');

  result.slotsInMount = !!rowsBox.querySelector('[data-aogs-rogue-mount="mount-deck-hub"] select[data-rogue-slot="2"]');
  result.sparkInMount = !!rowsBox.querySelector('[data-aogs-rogue-mount="mount-deck-hub"] select[data-rogue-deck-form="c_gchord"]');
  result.checkInMount = !!rowsBox.querySelector('[data-aogs-rogue-mount="mount-spark-check"] select[data-rogue-spark-check="1"]');
  result.removeInMount = !!rowsBox.querySelector('[data-aogs-rogue-mount="mount-deck-hub"] button[data-rogue-deck-dec="r_amp"]');
  result.eventSelInMount = !!rowsBox.querySelector('[data-aogs-rogue-mount="mount-event-selector"] button.aogs-q-primary-btn');
  result.eventRecInMount = !!rowsBox.querySelector('[data-aogs-rogue-mount="mount-event-recorder"] button.aogs-rogue-rec-clear');

  const slot2 = rowsBox.querySelector('[data-aogs-rogue-mount="mount-deck-hub"] select[data-rogue-slot="2"]');
  slot2.value = '1004';
  slot2.dispatchEvent('change');
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));
  const checkSel = rowsBox.querySelector('[data-aogs-rogue-mount="mount-spark-check"] select[data-rogue-spark-check="1"]');
  checkSel.value = 'G和弦';
  checkSel.dispatchEvent('change');
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));
  const decBtn = rowsBox.querySelector('[data-aogs-rogue-mount="mount-deck-hub"] button[data-rogue-deck-dec="r_amp"]');
  decBtn.dispatchEvent('click');
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));

  result.actions = calls.filter((c) => c.url === '/api/aogs/chaoszero-rogue/update').map((c) => c.body.action);
  result.secStartText = rowsBox.querySelector('[data-aogs-rogue-mount="sec-start"]').textContent;
  result.secEventsText = rowsBox.querySelector('[data-aogs-rogue-mount="sec-events"]').textContent;
"""
                node_res = _run_node_queue_ui_script(script)
                self.assertFalse(node_res['hasFallbackPanel'])
                self.assertEqual(node_res['childOrder'], expected_order)
                self.assertEqual(node_res['defaultVis'], {
                    'world': True,
                    'sparkCheck': True,
                    'cooking': False,
                    'route': False,
                    'eventPick': False,
                })
                self.assertTrue(node_res['afterSeasonClick'])
                self.assertTrue(node_res['afterInrunJump'])
                self.assertTrue(node_res['afterExpandAll'])
                self.assertTrue(node_res['slotsInMount'])
                self.assertTrue(node_res['sparkInMount'])
                self.assertTrue(node_res['checkInMount'])
                self.assertTrue(node_res['removeInMount'])
                self.assertTrue(node_res['eventSelInMount'])
                self.assertTrue(node_res['eventRecInMount'])
                self.assertEqual(node_res['actions'], ['set_slot', 'set_spark_check_slot', 'set_deck_card_count'])
                if lang == 'zh-CN':
                    self.assertIn('① 开局、刷图与局数', node_res['secStartText'])
                    self.assertIn('⑤ 事件规则与调试工具', node_res['secEventsText'])
                else:
                    self.assertIn('1. Start, Difficulty & Schedule', node_res['secStartText'])
                    self.assertIn('5. Events & Debug Tools', node_res['secEventsText'])

    def test_copy_plan_and_verified_pt_estimator(self):
        # Legacy single bare card defaults to target count 4 and round-trips identically.
        self.assertEqual(rogue_cards.parse_copy_plan(''), [])
        self.assertEqual(rogue_cards.parse_copy_plan('劍之共鳴'), [('劍之共鳴', 4)])
        self.assertEqual(rogue_cards.format_copy_plan([('劍之共鳴', 4)]), '劍之共鳴')
        self.assertEqual(
            rogue_cards.parse_copy_plan('劍之共鳴=3, 光之劍路=2'),
            [('劍之共鳴', 3), ('光之劍路', 2)],
        )
        self.assertEqual(
            rogue_cards.update_copy_plan('劍之共鳴=3', '光之劍路', 2),
            '劍之共鳴=3, 光之劍路=2',
        )
        self.assertEqual(
            rogue_cards.update_copy_plan('劍之共鳴=3, 光之劍路=2', '劍之共鳴', 1),
            '光之劍路=2',
        )

        # Rossweisse 180 / 180 PT target build (matches user's reference build screenshot exactly).
        pt_180 = rogue_cards.estimate_deck_pt(
            '30134',
            god_spark_filter='明滅劍 = 常態弱點攻擊\n劍之共鳴 = 此卡牌費用減少1\n光之劍路 = 此卡牌費用減少1',
            delete_filter='立劍 = 1\n循環之刃 = 1',
            copy_card='劍之共鳴=4',
            save_pt_setting='170pt',
            world='賽季卡厄思',
            dream_mode='開啟',
        )
        self.assertEqual(pt_180['remove_pt'], 20)
        self.assertEqual(pt_180['copy_pt'], 40)
        self.assertEqual(pt_180['god_pt'], 120)
        self.assertEqual(pt_180['total_pt'], 180)
        self.assertEqual(pt_180['cap_pt'], 180)
        self.assertFalse(pt_180['over_cap'])
        self.assertEqual(pt_180['final_card_count'], 9)

        # Live 49200 TB save: 2 removals (1 basic + 1 unique) + 2 copies + 0 god sparks = 20pt.
        pt_20 = rogue_cards.estimate_deck_pt(
            '30134',
            god_spark_filter='',
            delete_filter='立劍 = 1\n循環之刃 = 1',
            copy_card='劍之共鳴=3',
            save_pt_setting='170pt',
            world='賽季卡厄思',
            dream_mode='開啟',
        )
        self.assertEqual((pt_20['remove_pt'], pt_20['copy_pt'], pt_20['god_pt'], pt_20['total_pt']), (20, 0, 0, 20))

        # Live 190456.png state: 1 basic removal + 1 god spark = 40pt.
        pt_40 = rogue_cards.estimate_deck_pt(
            '30134',
            god_spark_filter='明滅劍 = 隨機友軍賦予目標100%的夾擊',
            delete_filter='立劍 = 1',
            copy_card='',
            save_pt_setting='170pt',
            world='賽季卡厄思',
            dream_mode='開啟',
        )
        self.assertEqual(pt_40['total_pt'], 40)

    def test_deck_builder_api_and_frontend_controls(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from deploy.patches import api_chaoszero_rogue
        from module.chaoszero.rogue import events as rogue_events
        from tests.test_deploy_updater import _run_node_queue_ui_script

        mod, store = self._make_fake_mod({
            'RogueSlot1Member': '30134',
            'RogueSlot2Member': '',
            'RogueSlot3Member': '',
            'RogueMember': 1,
            'RogueSaveKeep': 1,
            'RogueRemoveMember': 1,
            'RogueWorld': '賽季卡厄思',
            'RogueSeasonSavePt': '170pt',
            'RogueDreamMode': '開啟',
            'RogueDelete': 1,
            'RogueDeleteFilter': '',
            'RogueCopyCard': '',
            'RogueSparkFilter': '劍之共鳴 = 1\n光之劍路 = 5',
            'RogueGodSparkFilter': '劍之共鳴 = 此卡牌費用減少1',
            'RogueSparkCheck': False,
            'RogueSparkCheckCard': '',
        })
        with TemporaryDirectory() as directory:
            seen_path = Path(directory) / 'rogue_event_seen.json'
            with patch.object(rogue_events, 'EVENT_SEEN_FILE', str(seen_path)), \
                    patch('alasio.backend.topic._config_event.on_config_event'):
                state = api_chaoszero_rogue._build_rogue_state_sync('demo', mod, 'zh-CN')
                db = state['deck_builder']
                self.assertEqual(db['cid'], '30134')
                self.assertEqual(state['active_deck_slot'], 1)
                self.assertEqual(len(state['deck_builders']), 1)
                res_card = next(c for c in db['cards'] if c['name'] == '劍之共鳴')
                self.assertTrue(all(isinstance(g, str) for g in res_card['available_gods']))

                # Set 劍之共鳴 -> 3, 光之劍路 -> 2, 立劍 -> 0 (delete 1).
                api_chaoszero_rogue._apply_rogue_update_sync(
                    'demo', mod, 'zh-CN', {'action': 'set_deck_card_count', 'cid': '30134', 'card_name': '劍之共鳴', 'target_count': 3}
                )
                api_chaoszero_rogue._apply_rogue_update_sync(
                    'demo', mod, 'zh-CN', {'action': 'set_deck_card_count', 'cid': '30134', 'card_name': '光之劍路', 'target_count': 2}
                )
                state = api_chaoszero_rogue._apply_rogue_update_sync(
                    'demo', mod, 'zh-CN', {'action': 'set_deck_card_count', 'cid': '30134', 'card_name': '立劍', 'target_count': 0}
                )
                self.assertEqual(store['RogueCopyCard'], '劍之共鳴=3, 光之劍路=2')
                self.assertEqual(store['RogueDeleteFilter'], '立劍 = 1')

                # Add a teammate in slot 2 and verify multi-slot deck_builders & teammate delete works.
                store['RogueSlot2Member'] = '1003'
                state_multi = api_chaoszero_rogue._build_rogue_state_sync('demo', mod, 'zh-CN')
                self.assertEqual([b['slot'] for b in state_multi['deck_builders']], [1, 2])
                self.assertTrue(state_multi['deck_builders'][0]['is_copy_slot'])
                self.assertFalse(state_multi['deck_builders'][1]['is_copy_slot'])
                self.assertEqual(state_multi['deck_builders'][1]['copy_plan'], [])
                state_after_tm = api_chaoszero_rogue._apply_rogue_update_sync(
                    'demo', mod, 'zh-CN', {'action': 'set_deck_card_count', 'cid': '1003', 'card_name': '增幅治療', 'target_count': 1}
                )
                self.assertIn('增幅治療 = 1', store['RogueDeleteFilter'])
                self.assertEqual(
                    next(c['delete_count'] for c in state_after_tm['deck_builders'][1]['cards'] if c['name'] == '增幅治療'),
                    1,
                )
                store['RogueSlot2Member'] = ''

                # Sync Floor-1 check auto-selects both copy cards in `any` mode.
                state = api_chaoszero_rogue._apply_rogue_update_sync(
                    'demo', mod, 'zh-CN', {'action': 'sync_deck_check'}
                )
                self.assertTrue(store['RogueSparkCheck'])
                self.assertEqual(state['spark_check_mode'], 'any')
                self.assertTrue(store['RogueSparkCheckCard'].startswith('# mode: any\n'))

                # Switch mode back to `all`.
                state = api_chaoszero_rogue._apply_rogue_update_sync(
                    'demo', mod, 'zh-CN', {'action': 'set_spark_check_mode', 'mode': 'all'}
                )
                self.assertEqual(state['spark_check_mode'], 'all')
                self.assertFalse(store['RogueSparkCheckCard'].startswith('# mode: any'))

        node_script = f"""
  const state = {__import__('json').dumps(state, ensure_ascii=False)};
  const h = createHarness('/config/demo');
  await new Promise((r) => setImmediate(r));
  const wrapper = h.document.createElement('div');
  wrapper.setAttribute('data-group-key', 'card-ChaoszeroRogue-ChaoszeroRogue');
  const card = h.document.createElement('div');
  card.setAttribute('data-slot', 'card');
  wrapper.appendChild(card);
  h.document.body.appendChild(wrapper);
  const calls = [];
  h.setFetchHandler(async (url, opts) => {{
    calls.push({{ url, body: opts && opts.body ? JSON.parse(opts.body) : null }});
    return {{ ok: true, status: 200, json: async () => state }};
  }});
  h.api.setState({{ latestData: {{ lang: 'zh-CN' }}, rogueStateData: state }});
  h.api.renderInlineRogueSelector();
  result.hasPtBar = !!card.querySelector('.aogs-rogue-pt-bar');
  result.ptText = card.querySelector('.aogs-rogue-pt-value').textContent;
  const incBtn = card.querySelector('button[data-rogue-deck-inc="{res_card['id']}"]');
  const syncBtn = card.querySelector('button[data-rogue-deck-sync="1"]');
  const modeSel = card.querySelector('select[data-rogue-spark-check-mode="1"]');
  incBtn.dispatchEvent('click');
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));
  syncBtn.dispatchEvent('click');
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));
  modeSel.value = 'any';
  modeSel.dispatchEvent('change');
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));
  result.actions = calls.filter((c) => c.url === '/api/aogs/chaoszero-rogue/update').map((c) => c.body.action);
"""
        node_res = _run_node_queue_ui_script(node_script)
        self.assertTrue(node_res['hasPtBar'])
        self.assertIn('/ 180 PT', node_res['ptText'])
        self.assertEqual(node_res['actions'], ['set_deck_card_count', 'sync_deck_check', 'set_spark_check_mode'])


if __name__ == '__main__':
    unittest.main()
