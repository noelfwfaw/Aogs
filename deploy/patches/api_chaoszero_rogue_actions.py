"""Write/update actions for the Chaos Zero Rogue visual picker API."""

from __future__ import annotations

_CUSTOM_FORM_OPTION = '__custom__'
_SLOT_ARGS = ('RogueSlot1Member', 'RogueSlot2Member', 'RogueSlot3Member')


def _read_rogue_cfg(config_name: str, mod) -> dict:
    from alasio.config.entry.model import ModelConfigRef

    data = mod.config_read(
        config_name,
        ModelConfigRef(task=[], group=[('ChaoszeroRogue', 'ChaoszeroRogue')]),
    )
    raw = ((data or {}).get('ChaoszeroRogue') or {}).get('ChaoszeroRogue')
    return dict(raw) if isinstance(raw, dict) else {}


def _apply_rogue_update_sync(
    config_name: str,
    mod,
    lang: str,
    body: dict,
    *,
    build_state=None,
) -> dict:
    from alasio.backend.topic import _config_event
    from alasio.config.entry.model import ConfigSetEvent
    from module.chaoszero.rogue import spark_catalog as sc

    if build_state is None:
        from deploy.patches.api_chaoszero_rogue import _build_rogue_state_sync

        build_state = _build_rogue_state_sync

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
            return build_state(config_name, mod, lang)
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
    return build_state(config_name, mod, lang)
