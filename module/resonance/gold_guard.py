"""Gold bankruptcy guard, balance cache, and HQ shop probe for Resonance."""

from __future__ import annotations

import re
import time
from typing import Iterable

from module.logger import logger
from module.resonance.ocr import ResonanceOcr as Ocr
from module.resonance.state_store import load_section, save_section, update_section

GOLD_GUARD_TASK = 'ResonanceGoldGuard'
GOLD_GUARD_GROUP = 'ResonanceGoldGuard'
GOLD_STATE_SECTION = 'gold_guard'
GOLD_CACHE_TTL = 1800.0

OFFSET = (5, 5)
HQ_SHOP_GOLD_AREA = (1018, 107, 1147, 130)
HQ_SHOP_GOLD_OCR = Ocr(
    [], lang='cnocr', threshold=75, alphabet='0123456789', name='Gold guard HQ balance',
)

FEATURE_ARG_MAP = {
    'auto_invest': 'GuardAutoInvest',
    'prison_raw_deposit': 'GuardPrisonRawDeposit',
    'buy_fish_at_cape': 'GuardBuyFishAtCape',
    'invest_island_at_cape': 'GuardInvestIslandAtCape',
    'local_shop': 'GuardLocalShop',
    'shop': 'GuardShop',
    'exchange': 'GuardExchange',
    'prison_transfer': 'GuardPrisonTransfer',
    'island_garbage': 'GuardIslandGarbage',
    'passenger_reprint': 'GuardPassengerReprint',
}

_DEFAULT_FEATURE_ENABLED = {
    'auto_invest': True,
    'prison_raw_deposit': True,
    'buy_fish_at_cape': True,
    'invest_island_at_cape': True,
    'local_shop': True,
    'shop': True,
    'exchange': False,
    'prison_transfer': False,
    'island_garbage': False,
    'passenger_reprint': False,
}


def _valid_config_name(config_name) -> str | None:
    """Return stripped config name if it is a non-empty string, else None."""
    if isinstance(config_name, str):
        cleaned = config_name.strip()
        if cleaned:
            return cleaned
    return None


def _config_name(ui_or_config) -> str | None:
    """Resolve a valid instance config name from a UI controller or Config object."""
    cfg = getattr(ui_or_config, 'config', ui_or_config)
    return _valid_config_name(getattr(cfg, 'config_name', None))


def _is_valid_nonneg_int(value) -> bool:
    """Return True when `value` is a non-negative integer (excluding bool)."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def parse_gold_amount(text) -> int | None:
    """Parse an Iron Coin integer from OCR text or numeric input, or return None.

    Accepts ASCII digits with optional commas or whitespace; rejects empty,
    negative, boolean, or non-digit values. Returns ``0`` only for genuine zero.
    """
    if text is None or isinstance(text, bool):
        return None
    if isinstance(text, int):
        return text if text >= 0 else None
    cleaned = re.sub(r'[\s,，]+', '', str(text))
    if not cleaned or not re.fullmatch(r'[0-9]+', cleaned):
        return None
    return int(cleaned)


def get_gold_guard_settings(config) -> dict:
    """Read `ResonanceGoldGuard` settings via 3-arg `cross_get` with strict type checks."""
    cross_get = getattr(config, 'cross_get', None)
    if not callable(cross_get):
        return {'enable': False, 'min_gold': 0, 'features': dict(_DEFAULT_FEATURE_ENABLED)}

    enable = cross_get(GOLD_GUARD_TASK, GOLD_GUARD_GROUP, 'Enable', False) is True
    raw_min = cross_get(GOLD_GUARD_TASK, GOLD_GUARD_GROUP, 'MinGold', 10000000)
    min_gold = parse_gold_amount(raw_min)
    if min_gold is None:
        min_gold = (
            int(raw_min)
            if isinstance(raw_min, float) and not isinstance(raw_min, bool) and raw_min >= 0
            else 0
        )

    features = {
        key: cross_get(
            GOLD_GUARD_TASK, GOLD_GUARD_GROUP, arg, _DEFAULT_FEATURE_ENABLED[key],
        ) is True
        for key, arg in FEATURE_ARG_MAP.items()
    }
    return {'enable': enable, 'min_gold': min_gold, 'features': features}


def is_feature_guarded(config, feature: str) -> bool:
    """Return True when Gold Guard is enabled with a positive floor for `feature`."""
    if feature not in FEATURE_ARG_MAP:
        raise ValueError(f'Unknown gold guard feature: {feature!r}')
    settings = get_gold_guard_settings(config)
    return bool(settings['enable'] and settings['min_gold'] > 0 and settings['features'].get(feature, False))


def has_any_guarded_feature(config, features: Iterable[str]) -> bool:
    """Return True when any feature in `features` is actively guarded."""
    feature_list = list(features)
    for feature in feature_list:
        if feature not in FEATURE_ARG_MAP:
            raise ValueError(f'Unknown gold guard feature: {feature!r}')
    if not feature_list:
        return False
    settings = get_gold_guard_settings(config)
    if not (settings['enable'] and settings['min_gold'] > 0):
        return False
    return any(settings['features'].get(feature, False) for feature in feature_list)


def load_gold_state(config_name: str) -> dict:
    """Load persisted `gold_guard` state from the consolidated Resonance store."""
    name = _valid_config_name(config_name)
    if name is None:
        return {}
    raw = load_section(name, GOLD_STATE_SECTION, default={})
    return dict(raw) if isinstance(raw, dict) else {}


def record_gold_balance(config_name: str, balance: int, source: str = '', now: float | None = None) -> dict:
    """Persist a verified Iron Coin balance snapshot and clear the dirty flag."""
    parsed = parse_gold_amount(balance)
    if parsed is None:
        raise ValueError(f'Invalid gold balance: {balance!r}')
    state = {
        'balance': parsed,
        'updated_at': float(time.time() if now is None else now),
        'source': str(source or ''),
        'dirty': False,
    }
    name = _valid_config_name(config_name)
    if name is not None:
        save_section(name, GOLD_STATE_SECTION, state)
    return state


def record_gold_spend(config_name: str, amount: int, source: str = '', now: float | None = None) -> dict:
    """Decrement a fresh cached balance by `amount`, or mark dirty when unknown."""
    name = _valid_config_name(config_name)
    if name is None:
        return {}
    ts = float(time.time() if now is None else now)
    spent = parse_gold_amount(amount)

    def _mutate(current):
        """Apply spend decrement or dirty invalidation atomically."""
        cur = dict(current) if isinstance(current, dict) else {}
        cached_balance = cur.get('balance')
        if not cur.get('dirty') and _is_valid_nonneg_int(cached_balance) and spent is not None and spent > 0:
            updated = {
                'balance': max(0, cached_balance - spent),
                'updated_at': ts,
                'source': str(source or cur.get('source') or ''),
                'dirty': False,
            }
            return updated, updated
        updated = dict(cur)
        updated['dirty'] = True
        if source:
            updated['dirty_reason'] = str(source)
        return updated, updated

    return update_section(name, GOLD_STATE_SECTION, _mutate, default={})


def mark_gold_dirty(config_name: str, reason: str = '') -> dict:
    """Invalidate cached balance freshness while keeping the last balance for reference."""
    name = _valid_config_name(config_name)
    if name is None:
        return {}

    def _mutate(current):
        """Flag cached state as dirty."""
        updated = dict(current) if isinstance(current, dict) else {}
        updated['dirty'] = True
        if reason:
            updated['dirty_reason'] = str(reason)
        return updated, updated

    return update_section(name, GOLD_STATE_SECTION, _mutate, default={})


def get_fresh_gold_balance(
    config_name: str, *, ttl: float = GOLD_CACHE_TTL, now: float | None = None,
) -> int | None:
    """Return cached Iron Coin balance if non-dirty and within `ttl`, else None."""
    name = _valid_config_name(config_name)
    if name is None:
        return None
    state = load_gold_state(name)
    if not state or state.get('dirty'):
        return None
    balance = state.get('balance')
    updated_at = state.get('updated_at')
    if not _is_valid_nonneg_int(balance):
        return None
    if not isinstance(updated_at, (int, float)) or isinstance(updated_at, bool):
        return None
    ts = float(time.time() if now is None else now)
    return balance if 0.0 <= ts - float(updated_at) <= float(ttl) else None


def read_hq_shop_gold(ui) -> int | None:
    """Read the Iron Coin balance from the Headquarters Shop (`SHOP_HQ`) screen."""
    image = getattr(getattr(ui, 'device', None), 'image', None)
    if image is None or getattr(image, 'ndim', 0) < 2:
        return None
    x1, y1, x2, y2 = HQ_SHOP_GOLD_AREA
    if image.shape[0] < y2 or image.shape[1] < x2:
        return None
    raw = HQ_SHOP_GOLD_OCR.ocr([image[y1:y2, x1:x2]], direct_ocr=True)
    text = raw[0] if isinstance(raw, list) and raw else raw
    return parse_gold_amount(text)


def probe_gold_balance(ui, *, return_to_main: bool = True, timeout: float = 8.0) -> int | None:
    """Navigate to Headquarters Shop, read and cache current Iron Coin balance.

    Pages:
        in: any known Resonance page
        out: page_main (when `return_to_main` is True) or page_resonance_shop
    """
    from module.resonance import assets
    from module.resonance.page import page_resonance_shop

    ui.ui_ensure(page_resonance_shop, skip_first_screenshot=False)
    previous = None
    last_valid = None
    confirmed = None

    for _ in ui.loop(skip_first=False, timeout=timeout):
        ui.device.stuck_record_clear()
        if ui.ui_additional():
            previous = None
            continue
        if ui.appear(assets.SHOP_HQ, offset=OFFSET):
            value = read_hq_shop_gold(ui)
            if value is not None:
                last_valid = value
                if value == previous:
                    confirmed = value
                    break
                previous = value
            else:
                previous = None
            continue
        ui.appear_then_click(assets.SHOP_HQ_TAB, offset=OFFSET, interval=2)
        previous = None

    result = confirmed if confirmed is not None else last_valid
    if result is not None:
        record_gold_balance(_config_name(ui), result, source='probe_hq_shop')
    if return_to_main:
        ui.ui_goto_main()
    return result


def ensure_gold_balance(
    ui, features: Iterable[str], *, allow_probe: bool = True, return_to_main: bool = True,
) -> int | None:
    """Ensure a fresh gold balance is cached when any of `features` is guarded."""
    if not has_any_guarded_feature(getattr(ui, 'config', None), features):
        return None
    cached = get_fresh_gold_balance(_config_name(ui))
    if cached is not None:
        return cached
    return probe_gold_balance(ui, return_to_main=return_to_main) if allow_probe else None


def should_block_spend(
    ui,
    feature: str,
    *,
    balance: int | None = None,
    cost: int = 0,
    allow_probe: bool = False,
    return_to_main: bool = True,
    source: str = '',
) -> tuple[bool, str]:
    """Decide whether to block a guarded spending action and return `(blocked, reason)`."""
    cfg = getattr(ui, 'config', None)
    if not is_feature_guarded(cfg, feature):
        return False, ''

    min_gold = get_gold_guard_settings(cfg)['min_gold']
    config_name = _config_name(ui)

    if balance is not None:
        resolved = parse_gold_amount(balance)
        if resolved is not None:
            record_gold_balance(config_name, resolved, source=source or feature)
    else:
        resolved = get_fresh_gold_balance(config_name)
        if resolved is None and allow_probe:
            resolved = probe_gold_balance(ui, return_to_main=return_to_main)

    if resolved is None:
        reason = f'balance_unknown(min={min_gold})'
        logger.warning('金币防破产拦截 [%s]：无法确认当前铁盟币余额（安全底线 %s）', feature, min_gold)
        return True, reason
    if resolved < min_gold:
        reason = f'balance={resolved} < min={min_gold}'
        logger.info('金币防破产拦截 [%s]：当前铁盟币 %s 低于安全底线 %s', feature, resolved, min_gold)
        return True, reason

    spend_cost = parse_gold_amount(cost) or 0
    if spend_cost > 0 and resolved - spend_cost < min_gold:
        reason = f'after_spend={resolved - spend_cost} < min={min_gold} (balance={resolved}, cost={spend_cost})'
        logger.info(
            '金币防破产拦截 [%s]：支出 %s 后铁盟币 %s 将低于安全底线 %s',
            feature, spend_cost, resolved - spend_cost, min_gold,
        )
        return True, reason
    return False, ''
