"""Backend API endpoints for Chaos Zero Rogue visual picker panel and event recorder."""

from __future__ import annotations

from deploy.patches import state as patch_state
from deploy.patches.api_queue_and_games import _resolve_config_mod

_CIRCLED_INDEX = ('①', '②', '③', '④', '⑤', '⑥')
_CUSTOM_FORM_OPTION = '__custom__'
_SLOT_ARGS = ('RogueSlot1Member', 'RogueSlot2Member', 'RogueSlot3Member')


def _normalize_lang(raw_lang: str) -> str:
    text = str(raw_lang or '').strip().lower()
    if text.startswith('en'):
        return 'en-US'
    return 'zh-CN'


def _clamp_slot(value) -> int:
    try:
        slot = int(str(value).strip())
    except (TypeError, ValueError):
        return 1
    return slot if slot in (1, 2, 3) else 1


def _read_rogue_cfg(config_name: str, mod) -> dict:
    from alasio.config.entry.model import ModelConfigRef

    data = mod.config_read(
        config_name,
        ModelConfigRef(task=[], group=[('ChaoszeroRogue', 'ChaoszeroRogue')]),
    )
    raw = ((data or {}).get('ChaoszeroRogue') or {}).get('ChaoszeroRogue')
    return dict(raw) if isinstance(raw, dict) else {}


def _build_seen_events_payload() -> dict:
    from module.chaoszero.rogue import events as rogue_events

    summary = rogue_events.summarize_seen_events()
    worlds = []
    total_seen = 0
    total_all = 0
    for item in summary:
        seen = int(item.get('seen', 0) or 0)
        total = int(item.get('total', 0) or 0)
        total_seen += seen
        total_all += total
        worlds.append({
            'world': str(item.get('world', '')),
            'seen': seen,
            'total': total,
            'events': [
                {'id': str(ev_id), 'name': str(ev_name), 'seen': bool(is_seen)}
                for ev_id, ev_name, is_seen in item.get('events', ())
            ],
        })
    return {
        'total_seen': total_seen,
        'total_all': total_all,
        'worlds': worlds,
    }


def _build_rogue_state_sync(config_name: str, mod, lang: str = 'zh-CN') -> dict:
    from module.chaoszero.rogue import spark_catalog as sc

    resolved_lang = _normalize_lang(lang)
    cfg = _read_rogue_cfg(config_name, mod)
    chars, spark_by_char = sc.spark_catalog()
    deck_by_char = sc.deck_catalog()

    ordered_chars = sorted(
        chars,
        key=lambda entry: (sc.character_name(entry, resolved_lang), entry['id']),
    )
    characters = [
        {'id': entry['id'], 'name': sc.character_name(entry, resolved_lang)}
        for entry in ordered_chars
    ]
    char_map = {item['id']: item['name'] for item in characters}

    slots = [sc.resolve_character_id(cfg.get(arg, '')) for arg in _SLOT_ARGS]
    remove_member = _clamp_slot(cfg.get('RogueRemoveMember', 1))

    spark_filter = str(cfg.get('RogueSparkFilter') or '')
    god_spark_filter = str(cfg.get('RogueGodSparkFilter') or '')
    delete_filter = str(cfg.get('RogueDeleteFilter') or '')
    spark_check_raw = str(cfg.get('RogueSparkCheckCard') or '').strip()

    spark_rules = sc.parse_spark_filter(spark_filter)
    norm_spark_rules = {sc.normalize(k): v for k, v in spark_rules.items()}
    god_rules = sc.parse_god_spark_filter(god_spark_filter)
    norm_god_rules = {sc.normalize(k): v for k, v in god_rules.items()}
    delete_rules = dict(sc.parse_delete_filter(delete_filter))
    norm_delete_rules = {sc.normalize(k): v for k, v in delete_rules.items() if sc.normalize(k)}

    unique_selected: list[tuple[int, str, str]] = []
    seen_cids: set[str] = set()
    for slot_idx, cid in enumerate(slots, 1):
        if cid and cid in char_map and cid not in seen_cids:
            seen_cids.add(cid)
            unique_selected.append((slot_idx, cid, char_map[cid]))

    neutral_label = (
        f'{_CIRCLED_INDEX[5]} 中立闪（原卡 + 随机中立词条）'
        if resolved_lang == 'zh-CN'
        else f'{_CIRCLED_INDEX[5]} Neutral spark (base card + random affix)'
    )

    spark_groups = []
    spark_check_options = []
    valid_check_values: set[str] = set()
    card_has_god: dict[str, bool] = {}
    for slot_idx, cid, cname in unique_selected:
        if cid not in spark_by_char:
            continue
        card_entries = []
        for card in spark_by_char[cid]:
            card_name = card['name']
            raw_val = spark_rules.get(card_name) or norm_spark_rules.get(sc.normalize(card_name), '')
            norm_choice = sc.parse_form_choice(raw_val)
            forms = [{'index': int(f['index']), 'desc': str(f['desc'])} for f in card['forms']]
            summary = ''
            is_custom = False
            if norm_choice == sc.NEUTRAL_FORM_VALUE:
                current = sc.NEUTRAL_FORM_VALUE
                summary = neutral_label
            elif norm_choice in ('1', '2', '3', '4', '5') and int(norm_choice) <= len(forms):
                current = norm_choice
                form = forms[int(norm_choice) - 1]
                summary = f"{_CIRCLED_INDEX[form['index'] - 1]} {form['desc']}"
            elif raw_val:
                current = _CUSTOM_FORM_OPTION
                is_custom = True
                summary = raw_val
            else:
                current = ''

            selected_gods = list(
                god_rules.get(card_name)
                or norm_god_rules.get(sc.normalize(card_name), ())
            )
            card_has_god[card_name] = bool(selected_gods)
            if spark_rules.get(card_name) and summary:
                spark_check_options.append({
                    'value': card_name,
                    'label': f'{card_name} · {summary}',
                    'has_god_sparks': bool(selected_gods),
                    'god_sparks': selected_gods,
                })
                valid_check_values.add(card_name)

            available_gods = [
                {
                    'desc': str(entry['desc']),
                    'god_name': str(entry.get('god_name') or ''),
                    'is_sortie': bool(entry.get('is_sortie')),
                }
                for entry in sc.god_spark_option_entries(card, current)
                if entry['desc'] not in selected_gods
            ]
            card_entries.append({
                'id': str(card['id']),
                'name': card_name,
                'raw_val': raw_val,
                'current': current,
                'is_custom': is_custom,
                'summary': summary,
                'forms': forms,
                'selected_gods': selected_gods,
                'available_gods': available_gods,
            })
        spark_groups.append({
            'slot': slot_idx,
            'cid': cid,
            'name': cname,
            'cards': card_entries,
        })

    ordered_remove = [item for item in unique_selected if item[0] == remove_member] + [
        item for item in unique_selected if item[0] != remove_member
    ]
    remove_groups = []
    for slot_idx, cid, cname in ordered_remove:
        if cid not in deck_by_char:
            continue
        card_entries = []
        for card in deck_by_char[cid]:
            card_name = card['name']
            max_count = int(card['count'])
            raw_count = delete_rules.get(card_name)
            if raw_count is None:
                raw_count = norm_delete_rules.get(sc.normalize(card_name), 0)
            current = min(max_count, max(0, int(raw_count)))
            card_entries.append({
                'id': str(card['id']),
                'name': card_name,
                'kind': str(card['kind']),
                'max_count': max_count,
                'current': current,
            })
        remove_groups.append({
            'slot': slot_idx,
            'cid': cid,
            'name': cname,
            'is_priority': slot_idx == remove_member,
            'cards': card_entries,
        })

    parsed_checks = sc.parse_spark_check_cards(spark_check_raw)
    spark_check_mode = sc.parse_spark_check_mode(spark_check_raw)
    spark_check_slots = []
    for entry in parsed_checks:
        c_name = entry['card']
        if c_name not in valid_check_values:
            continue
        has_god = bool(card_has_god.get(c_name))
        spark_check_slots.append({
            'card': c_name,
            'require_god': bool(entry['require_god'] and has_god),
            'has_god_sparks': has_god,
        })
        if len(spark_check_slots) >= sc.SPARK_CHECK_MAX_SLOTS:
            break
    while len(spark_check_slots) < sc.SPARK_CHECK_MAX_SLOTS:
        spark_check_slots.append({
            'card': '',
            'require_god': False,
            'has_god_sparks': False,
        })

    copy_card_raw = str(cfg.get('RogueCopyCard') or '')
    copy_plan = sc.parse_copy_plan(copy_card_raw)
    copy_map = dict(copy_plan)
    norm_copy_map = {sc.normalize(k): v for k, v in copy_map.items() if sc.normalize(k)}

    # Pick primary deck-builder character: RogueSaveKeep -> RogueMember -> first configured slot.
    builder_slot = 0
    for arg in ('RogueSaveKeep', 'RogueMember'):
        try:
            cand = int(str(cfg.get(arg, 0) or 0).strip())
        except (TypeError, ValueError):
            cand = 0
        if cand in (1, 2, 3) and slots[cand - 1] and slots[cand - 1] in char_map:
            builder_slot = cand
            break
    if not builder_slot and unique_selected:
        builder_slot = unique_selected[0][0]

    # Pick copy slot: RogueCopyMember -> RogueMember -> builder_slot.
    copy_slot = 0
    for arg in ('RogueCopyMember', 'RogueMember'):
        try:
            cand = int(str(cfg.get(arg, 0) or 0).strip())
        except (TypeError, ValueError):
            cand = 0
        if cand in (1, 2, 3) and slots[cand - 1] and slots[cand - 1] in char_map:
            copy_slot = cand
            break
    if not copy_slot:
        copy_slot = builder_slot

    def _build_one_deck(slot_idx: int, b_cid: str, b_name: str) -> dict:
        spark_card_map = {c['name']: c for c in spark_by_char.get(b_cid, ())}
        char_deck = deck_by_char.get(b_cid, ())
        char_deck_names = {c['name'] for c in char_deck}
        char_deck_norms = {sc.normalize(c['name']) for c in char_deck if sc.normalize(c['name'])}
        is_copy_slot = slot_idx == copy_slot
        b_cards = []
        for card in char_deck:
            cname_card = card['name']
            nkey = sc.normalize(cname_card)
            base_cnt = int(card.get('count', 1) or 1)
            del_cnt = min(base_cnt, int(delete_rules.get(cname_card, norm_delete_rules.get(nkey, 0)) or 0))
            remaining = base_cnt - del_cnt
            raw_copy = copy_map.get(cname_card, norm_copy_map.get(nkey, 0)) if is_copy_slot else 0
            target_cnt = max(remaining, min(4, int(raw_copy))) if (remaining > 0 and raw_copy >= 2) else remaining
            kind = str(card.get('kind') or 'unique')
            s_card = spark_card_map.get(cname_card)
            raw_val = ''
            spark_form = ''
            is_custom = False
            forms = []
            selected_gods = []
            available_gods = []
            if s_card:
                raw_val = spark_rules.get(cname_card) or norm_spark_rules.get(nkey, '')
                norm_choice = sc.parse_form_choice(raw_val)
                forms = [{'index': int(f['index']), 'desc': str(f['desc'])} for f in s_card.get('forms') or ()]
                if norm_choice == sc.NEUTRAL_FORM_VALUE:
                    spark_form = sc.NEUTRAL_FORM_VALUE
                elif norm_choice in ('1', '2', '3', '4', '5') and int(norm_choice) <= len(forms):
                    spark_form = norm_choice
                elif raw_val:
                    spark_form = _CUSTOM_FORM_OPTION
                    is_custom = True
                selected_gods = list(god_rules.get(cname_card) or norm_god_rules.get(nkey, ()))
                # Effect-only deduplicated god-spark descriptions (no deity split).
                god_filter_form = '' if spark_form == _CUSTOM_FORM_OPTION else spark_form
                available_gods = [
                    desc for desc in sc.god_spark_options(s_card, god_filter_form)
                    if desc not in selected_gods
                ]
            b_cards.append({
                'id': str(card['id']),
                'name': cname_card,
                'kind': kind,
                'base_count': base_cnt,
                'delete_count': del_cnt,
                'target_count': target_cnt,
                'can_copy': (kind != 'basic') and is_copy_slot,
                'raw_val': raw_val,
                'spark_form': spark_form,
                'is_custom': is_custom,
                'forms': forms,
                'selected_gods': selected_gods,
                'available_gods': available_gods,
            })
        char_copy_plan = [
            {'card': n, 'target': c}
            for n, c in copy_plan
            if is_copy_slot and (n in char_deck_names or sc.normalize(n) in char_deck_norms)
        ]
        pt_info = sc.estimate_deck_pt(
            b_cid,
            spark_filter=spark_filter,
            god_spark_filter=god_spark_filter,
            delete_filter=delete_filter,
            copy_card=copy_card_raw if is_copy_slot else '',
            save_pt_setting=cfg.get('RogueSeasonSavePt', '170pt'),
            world=cfg.get('RogueWorld', ''),
            dream_mode=cfg.get('RogueDreamMode', '開啟'),
        )
        return {
            'slot': slot_idx,
            'cid': b_cid,
            'name': b_name,
            'is_primary': slot_idx == builder_slot,
            'is_copy_slot': is_copy_slot,
            'is_remove_priority': slot_idx == remove_member,
            'cards': b_cards,
            'copy_plan': char_copy_plan,
            'pt': pt_info,
        }

    deck_builders = [
        _build_one_deck(slot_idx, cid, cname)
        for slot_idx, cid, cname in unique_selected
    ]
    deck_builder = next((b for b in deck_builders if b['slot'] == builder_slot), None)
    if deck_builder is None and deck_builders:
        deck_builder = deck_builders[0]

    return {
        'ok': True,
        'config': config_name,
        'lang': resolved_lang,
        'characters': characters,
        'slots': slots,
        'remove_member': remove_member,
        'active_deck_slot': builder_slot,
        'spark_groups': spark_groups,
        'spark_check_card': spark_check_slots[0]['card'],
        'spark_check_card_raw': spark_check_raw,
        'spark_check_mode': spark_check_mode,
        'spark_check_slots': spark_check_slots,
        'spark_check_options': spark_check_options,
        'remove_groups': remove_groups,
        'deck_builder': deck_builder,
        'deck_builders': deck_builders,
        'raw': {
            'spark_filter': spark_filter,
            'god_spark_filter': god_spark_filter,
            'delete_filter': delete_filter,
            'copy_card': copy_card_raw,
        },
        'seen_events': _build_seen_events_payload(),
    }


def _apply_rogue_update_sync(config_name: str, mod, lang: str, body: dict) -> dict:
    from alasio.backend.topic import _config_event
    from alasio.config.entry.model import ConfigSetEvent
    from module.chaoszero.rogue import spark_catalog as sc

    action = str(body.get('action') or '').strip()
    if not action:
        raise ValueError('Missing action')

    cfg = _read_rogue_cfg(config_name, mod)
    _, spark_by_char = sc.spark_catalog()
    events: list[ConfigSetEvent] = []

    if action == 'set_slot':
        try:
            slot = int(body.get('slot'))
        except (TypeError, ValueError) as exc:
            raise ValueError('Invalid slot') from exc
        if slot not in (1, 2, 3):
            raise ValueError('slot must be 1, 2, or 3')
        raw_cid = str(body.get('cid') or '').strip()
        cid = sc.resolve_character_id(raw_cid) if raw_cid else ''
        if cid and cid not in spark_by_char:
            raise ValueError(f'Unknown character id: {raw_cid}')
        events.append(ConfigSetEvent(
            task='ChaoszeroRogue',
            group='ChaoszeroRogue',
            arg=_SLOT_ARGS[slot - 1],
            value=cid,
        ))
    elif action == 'set_remove_member':
        try:
            slot = int(body.get('slot'))
        except (TypeError, ValueError) as exc:
            raise ValueError('Invalid slot') from exc
        if slot not in (1, 2, 3):
            raise ValueError('slot must be 1, 2, or 3')
        events.append(ConfigSetEvent(
            task='ChaoszeroRogue',
            group='ChaoszeroRogue',
            arg='RogueRemoveMember',
            value=slot,
        ))
    elif action == 'set_spark_form':
        card_name = str(body.get('card_name') or '').strip()
        if not card_name:
            raise ValueError('Missing card_name')
        choice = str(body.get('choice') if body.get('choice') is not None else '').strip()
        if choice == _CUSTOM_FORM_OPTION:
            return _build_rogue_state_sync(config_name, mod, lang)
        current = str(cfg.get('RogueSparkFilter') or '')
        updated = sc.update_spark_filter(current, card_name, choice)
        events.append(ConfigSetEvent(
            task='ChaoszeroRogue',
            group='ChaoszeroRogue',
            arg='RogueSparkFilter',
            value=updated,
        ))
    elif action == 'add_god_spark':
        card_name = str(body.get('card_name') or '').strip()
        affix = str(body.get('affix') or '').strip()
        if not card_name or not affix:
            raise ValueError('Missing card_name or affix')
        current = str(cfg.get('RogueGodSparkFilter') or '')
        rules = sc.parse_god_spark_filter(current)
        norm_rules = {sc.normalize(k): v for k, v in rules.items()}
        items = list(rules.get(card_name) or norm_rules.get(sc.normalize(card_name), ()))
        if affix not in items:
            items.append(affix)
        updated = sc.update_god_spark_filter(current, card_name, items)
        events.append(ConfigSetEvent(
            task='ChaoszeroRogue',
            group='ChaoszeroRogue',
            arg='RogueGodSparkFilter',
            value=updated,
        ))
    elif action == 'god_spark_action':
        card_name = str(body.get('card_name') or '').strip()
        op = str(body.get('op') or '').strip()
        if not card_name or op not in ('up', 'del', 'clear'):
            raise ValueError('Invalid card_name or op')
        current = str(cfg.get('RogueGodSparkFilter') or '')
        rules = sc.parse_god_spark_filter(current)
        norm_rules = {sc.normalize(k): v for k, v in rules.items()}
        items = list(rules.get(card_name) or norm_rules.get(sc.normalize(card_name), ()))
        if op == 'clear':
            items = []
        else:
            try:
                idx = int(body.get('index'))
            except (TypeError, ValueError) as exc:
                raise ValueError('Invalid index') from exc
            if op == 'up' and 1 <= idx < len(items):
                items[idx - 1], items[idx] = items[idx], items[idx - 1]
            elif op == 'del' and 0 <= idx < len(items):
                items.pop(idx)
        updated = sc.update_god_spark_filter(current, card_name, items)
        events.append(ConfigSetEvent(
            task='ChaoszeroRogue',
            group='ChaoszeroRogue',
            arg='RogueGodSparkFilter',
            value=updated,
        ))
    elif action == 'set_spark_check_card':
        card_name = str(body.get('card_name') or '').strip()
        events.append(ConfigSetEvent(
            task='ChaoszeroRogue',
            group='ChaoszeroRogue',
            arg='RogueSparkCheckCard',
            value=card_name,
        ))
    elif action == 'set_spark_check_slot':
        try:
            index = int(body.get('index'))
        except (TypeError, ValueError) as exc:
            raise ValueError('Invalid index') from exc
        if not 0 <= index < sc.SPARK_CHECK_MAX_SLOTS:
            raise ValueError(f'index must be 0..{sc.SPARK_CHECK_MAX_SLOTS - 1}')
        cur_raw = cfg.get('RogueSparkCheckCard') or ''
        cur_entries = sc.parse_spark_check_cards(cur_raw)
        cur_mode = sc.parse_spark_check_mode(cur_raw)
        slots_data = [dict(item) for item in cur_entries[:sc.SPARK_CHECK_MAX_SLOTS]]
        while len(slots_data) < sc.SPARK_CHECK_MAX_SLOTS:
            slots_data.append({'card': '', 'require_god': False})
        if 'card_name' in body:
            card_name = str(body.get('card_name') or '').strip()
            norm_new = sc.normalize(card_name) if card_name else ''
            if norm_new:
                for i, other in enumerate(slots_data):
                    if i != index and other['card'] and sc.normalize(other['card']) == norm_new:
                        other['card'] = ''
                        other['require_god'] = False
            prev_norm = sc.normalize(slots_data[index]['card']) if slots_data[index]['card'] else ''
            slots_data[index]['card'] = card_name
            if not card_name or prev_norm != norm_new:
                slots_data[index]['require_god'] = False
        if 'require_god' in body:
            slots_data[index]['require_god'] = bool(body.get('require_god')) if slots_data[index]['card'] else False
        serialized = sc.format_spark_check_cards(slots_data, mode=cur_mode)
        events.append(ConfigSetEvent(
            task='ChaoszeroRogue',
            group='ChaoszeroRogue',
            arg='RogueSparkCheckCard',
            value=serialized,
        ))
    elif action == 'set_spark_check_mode':
        mode = str(body.get('mode') or '').strip().lower()
        if mode not in ('all', 'any'):
            raise ValueError('mode must be all or any')
        cur_entries = sc.parse_spark_check_cards(cfg.get('RogueSparkCheckCard') or '')
        serialized = sc.format_spark_check_cards(cur_entries, mode=mode)
        events.append(ConfigSetEvent(
            task='ChaoszeroRogue',
            group='ChaoszeroRogue',
            arg='RogueSparkCheckCard',
            value=serialized,
        ))
    elif action == 'set_deck_card_count':
        card_name = str(body.get('card_name') or '').strip()
        if not card_name:
            raise ValueError('Missing card_name')
        try:
            target_count = int(body.get('target_count'))
        except (TypeError, ValueError) as exc:
            raise ValueError('Invalid target_count') from exc
        deck_by_char = sc.deck_catalog()
        base_count = 1
        card_kind = 'unique'
        nkey = sc.normalize(card_name)
        req_cid = sc.resolve_character_id(body.get('cid') or '')
        slots = [sc.resolve_character_id(cfg.get(arg, '')) for arg in _SLOT_ARGS]
        search_cids = ([req_cid] if req_cid else []) + [c for c in slots if c and c != req_cid]
        found = False
        for cid in search_cids:
            for item in deck_by_char.get(cid, ()):
                if item['name'] == card_name or (nkey and sc.normalize(item['name']) == nkey):
                    base_count = int(item.get('count', 1) or 1)
                    card_kind = str(item.get('kind') or 'unique')
                    found = True
                    break
            if found:
                break
        max_cnt = base_count if card_kind == 'basic' else 4
        target_count = max(0, min(max_cnt, target_count))
        new_del = max(0, base_count - target_count)
        new_copy = target_count if target_count > base_count else 0

        cur_del = str(cfg.get('RogueDeleteFilter') or '')
        updated_del = sc.update_delete_filter(cur_del, card_name, new_del)
        events.append(ConfigSetEvent(
            task='ChaoszeroRogue',
            group='ChaoszeroRogue',
            arg='RogueDeleteFilter',
            value=updated_del,
        ))
        total_del = sum(cnt for _, cnt in sc.parse_delete_filter(updated_del))
        try:
            cur_del_quota = int(str(cfg.get('RogueDelete') or 0).strip())
        except (TypeError, ValueError):
            cur_del_quota = 0
        if total_del > cur_del_quota:
            events.append(ConfigSetEvent(
                task='ChaoszeroRogue',
                group='ChaoszeroRogue',
                arg='RogueDelete',
                value=total_del,
            ))
        cur_copy = str(cfg.get('RogueCopyCard') or '')
        updated_copy = sc.update_copy_plan(cur_copy, card_name, new_copy)
        events.append(ConfigSetEvent(
            task='ChaoszeroRogue',
            group='ChaoszeroRogue',
            arg='RogueCopyCard',
            value=updated_copy,
        ))
    elif action == 'sync_deck_check':
        copy_plan = sc.parse_copy_plan(cfg.get('RogueCopyCard') or '')
        deck_by_char = sc.deck_catalog()
        slots = [sc.resolve_character_id(cfg.get(arg, '')) for arg in _SLOT_ARGS]
        party_deck_norms = {
            sc.normalize(item['name'])
            for cid in slots if cid
            for item in deck_by_char.get(cid, ())
            if sc.normalize(item['name'])
        }
        filtered_plan = [
            (n, t) for n, t in copy_plan
            if sc.normalize(n) in party_deck_norms
        ] if party_deck_norms else copy_plan
        use_plan = filtered_plan if filtered_plan else copy_plan
        god_rules = sc.parse_god_spark_filter(cfg.get('RogueGodSparkFilter') or '')
        norm_god = {sc.normalize(k): v for k, v in god_rules.items() if sc.normalize(k)}
        entries = []
        for cname_card, _target in use_plan[:sc.SPARK_CHECK_MAX_SLOTS]:
            has_god = bool(cname_card in god_rules or sc.normalize(cname_card) in norm_god)
            entries.append({'card': cname_card, 'require_god': has_god})
        mode = 'any' if len(entries) >= 2 else 'all'
        events.append(ConfigSetEvent(
            task='ChaoszeroRogue',
            group='ChaoszeroRogue',
            arg='RogueSparkCheckCard',
            value=sc.format_spark_check_cards(entries, mode=mode),
        ))
        events.append(ConfigSetEvent(
            task='ChaoszeroRogue',
            group='ChaoszeroRogue',
            arg='RogueSparkCheck',
            value=bool(entries),
        ))
    elif action == 'set_remove_card':
        card_name = str(body.get('card_name') or '').strip()
        if not card_name:
            raise ValueError('Missing card_name')
        try:
            count = int(body.get('count'))
        except (TypeError, ValueError) as exc:
            raise ValueError('Invalid count') from exc
        if count < 0:
            raise ValueError('count must be >= 0')
        current = str(cfg.get('RogueDeleteFilter') or '')
        updated = sc.update_delete_filter(current, card_name, count)
        events.append(ConfigSetEvent(
            task='ChaoszeroRogue',
            group='ChaoszeroRogue',
            arg='RogueDeleteFilter',
            value=updated,
        ))
    else:
        raise ValueError(f'Unknown action: {action}')

    ok, responses = mod.config_batch_set(config_name, events)
    if not ok:
        raise RuntimeError('Failed to save ChaoszeroRogue configuration')
    if responses:
        _config_event.on_config_event(config_name, responses)
    return _build_rogue_state_sync(config_name, mod, lang)


async def _aogs_chaoszero_rogue_state(request):
    import trio
    from starlette.responses import JSONResponse

    config_name = str(request.query_params.get('config') or '').strip()
    lang = str(request.query_params.get('lang') or 'zh-CN')
    if not config_name:
        return JSONResponse({'ok': False, 'error': 'Missing config'}, status_code=400, headers=patch_state._NO_CACHE_HEADERS)
    mod, status, msg = await _resolve_config_mod(config_name)
    if status != 200 or mod is None:
        return JSONResponse({'ok': False, 'error': msg or 'Mod not found'}, status_code=status, headers=patch_state._NO_CACHE_HEADERS)
    try:
        payload = await trio.to_thread.run_sync(_build_rogue_state_sync, config_name, mod, lang)
    except Exception as exc:
        return JSONResponse({'ok': False, 'error': str(exc)}, status_code=500, headers=patch_state._NO_CACHE_HEADERS)
    return JSONResponse(payload, headers=patch_state._NO_CACHE_HEADERS)


async def _aogs_chaoszero_rogue_update(request):
    import trio
    from starlette.responses import JSONResponse

    body, err = await patch_state._read_json_body(request)
    if err:
        return JSONResponse({'ok': False, 'error': err}, status_code=400, headers=patch_state._NO_CACHE_HEADERS)
    config_name = str(body.get('config') or '').strip()
    lang = str(body.get('lang') or 'zh-CN')
    if not config_name:
        return JSONResponse({'ok': False, 'error': 'Missing config'}, status_code=400, headers=patch_state._NO_CACHE_HEADERS)
    mod, status, msg = await _resolve_config_mod(config_name)
    if status != 200 or mod is None:
        return JSONResponse({'ok': False, 'error': msg or 'Mod not found'}, status_code=status, headers=patch_state._NO_CACHE_HEADERS)
    try:
        payload = await trio.to_thread.run_sync(_apply_rogue_update_sync, config_name, mod, lang, body)
    except ValueError as exc:
        return JSONResponse({'ok': False, 'error': str(exc)}, status_code=400, headers=patch_state._NO_CACHE_HEADERS)
    except Exception as exc:
        return JSONResponse({'ok': False, 'error': str(exc)}, status_code=500, headers=patch_state._NO_CACHE_HEADERS)
    return JSONResponse(payload, headers=patch_state._NO_CACHE_HEADERS)


async def _aogs_chaoszero_rogue_seen_events(request):
    import trio
    from starlette.responses import JSONResponse

    try:
        seen_events = await trio.to_thread.run_sync(_build_seen_events_payload)
    except Exception as exc:
        return JSONResponse({'ok': False, 'error': str(exc)}, status_code=500, headers=patch_state._NO_CACHE_HEADERS)
    return JSONResponse({'ok': True, 'seen_events': seen_events}, headers=patch_state._NO_CACHE_HEADERS)


async def _aogs_chaoszero_rogue_seen_events_clear(request):
    import trio
    from starlette.responses import JSONResponse

    from module.chaoszero.rogue import events as rogue_events

    try:
        cleared = await trio.to_thread.run_sync(rogue_events.clear_seen_events)
        if not cleared:
            return JSONResponse({'ok': False, 'error': 'Failed to clear event records'}, status_code=500, headers=patch_state._NO_CACHE_HEADERS)
        seen_events = await trio.to_thread.run_sync(_build_seen_events_payload)
    except Exception as exc:
        return JSONResponse({'ok': False, 'error': str(exc)}, status_code=500, headers=patch_state._NO_CACHE_HEADERS)
    return JSONResponse({'ok': True, 'seen_events': seen_events}, headers=patch_state._NO_CACHE_HEADERS)


def get_routes():
    from starlette.routing import Route

    return [
        Route('/api/aogs/chaoszero-rogue/state', _aogs_chaoszero_rogue_state, methods=['GET']),
        Route('/api/aogs/chaoszero-rogue/update', _aogs_chaoszero_rogue_update, methods=['POST']),
        Route('/api/aogs/chaoszero-rogue/seen-events', _aogs_chaoszero_rogue_seen_events, methods=['GET']),
        Route('/api/aogs/chaoszero-rogue/seen-events/clear', _aogs_chaoszero_rogue_seen_events_clear, methods=['POST']),
    ]
