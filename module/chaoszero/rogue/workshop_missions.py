# -*- coding: utf-8 -*-
"""Pure offline parsing and visual classification for Season Workshop.

Parses OCR mission rows from Workshop Progress, classifies mission row status
and Workshop Cooking dish rows from 1280x720 RGB frames, and selects optimal
craftable dishes without requiring device I/O.
"""

from dataclasses import dataclass, field
import re

import numpy as np

from module.chaoszero.rogue import cards as rogue_cards

# Workshop Progress mission list geometry (1280x720)
PROGRESS_TOP_ROW_YS = (94, 204, 314, 424, 534)
PROGRESS_BOTTOM_ROW_YS = (178, 288, 398, 508, 618)
PROGRESS_TITLE_X = (415, 865)
PROGRESS_COUNT_X = (415, 550)
PROGRESS_ACTION_X = (1142, 1238)
PROGRESS_MILESTONE_BTN_AREA = (54, 616, 354, 668)

# Workshop Cooking list geometry (1280x720)
COOK_TOP_ROW_YS = (214, 320, 426, 532)
COOK_BOTTOM_ROW_YS = (232, 338, 444, 550)
COOK_VIEWPORT_BOTTOM = 620
RESEARCH_PILL_X = (152, 237)
RESEARCH_PILL_Y_OFFSET = (35, 57)
RESEARCH_PILL_MIN_PIXELS = 200
CRAFTABLE_LINE_X = (152, 385)
CRAFTABLE_LINE_Y_OFFSET = (58, 80)
CRAFTABLE_LINE_BRIGHT_MIN = 60

_WORKSHOP_COOK_RE = re.compile(r'工坊.*?(?:烹|料理).*?(\d+)\s*次')
_ROGUE_COOK_RE = re.compile(r'卡厄思.*?(?:烹|料理).*?(\d+)\s*次')
_UNLOCK_DISH_RE = re.compile(r'解[鎖锁]料理[一\-—–:：\s]*(.+)')
_CRAFT_DISH_RE = re.compile(r'^[製制]?[作做](.+?)(?:[合含]?[計计])?\s*(\d+)\s*次')
_RESEARCH_POINTS_RE = re.compile(r'[獲获]得研究[資资]料\s*(\d+)')
_DISH_SPLIT_RE = re.compile(r'[、,，/]+')
_TRAILING_TOTAL_RE = re.compile(r'[合含]?[計计]\s*\d*\s*次?$')
_PROGRESS_SLASH_RE = re.compile(r'(\d+)\s*/\s*(\d+)')


@dataclass(frozen=True)
class WorkshopMission:
    """Structured representation of one Workshop Progress mission row."""
    title: str
    kind: str
    dishes: tuple[str, ...] = ()
    current: int = 0
    target: int = 0
    remaining: int = 0
    status: str = 'incomplete'
    row_index: int = 0
    y_top: int = 0


@dataclass
class WorkshopPlan:
    """Aggregated action plan derived from Workshop Progress missions."""
    workshop_cook_remaining: int = 0
    mission_dishes: list[dict] = field(default_factory=list)
    unlock_dishes: list[str] = field(default_factory=list)
    claimable_rows: list[int] = field(default_factory=list)
    missions: list[WorkshopMission] = field(default_factory=list)


def parse_mission_progress(progress_text: str, target_hint: int = 0) -> tuple[int, int]:
    """Parse `current / target` OCR text defensively using `target_hint` cross-checks."""
    hint = max(0, int(target_hint or 0))
    cleaned = str(progress_text or '').strip().replace('／', '/').replace('|', '/').replace(' ', '')
    match = _PROGRESS_SLASH_RE.search(cleaned)
    if match:
        cur, tgt = int(match.group(1)), int(match.group(2))
        if hint > 0:
            if tgt == hint or str(tgt) == f'7{hint}':
                return min(cur, hint), hint
            return (cur, hint) if cur <= hint else (hint, hint)
        return (min(cur, tgt) if tgt > 0 else cur), tgt

    digits = ''.join(ch for ch in cleaned if ch.isdigit())
    if digits and hint > 0:
        suffix = f'7{hint}'
        if digits.endswith(suffix) and len(digits) > len(suffix):
            return min(int(digits[:-len(suffix)]), hint), hint
        val = int(digits)
        if val <= hint:
            return val, hint
    return (0, hint) if hint > 0 else (0, 0)


def _match_dish_list(spec: str, candidates=None) -> tuple[str, ...]:
    """Split a single or combined dish specification and match each dish name."""
    from module.chaoszero.rogue.cooking import load_dish_names, match_dish_name

    pool = candidates if candidates is not None else load_dish_names()
    text = _TRAILING_TOTAL_RE.sub('', str(spec or '').strip())
    matched = []
    for part in _DISH_SPLIT_RE.split(text):
        part = _TRAILING_TOTAL_RE.sub('', part.strip())
        dish = match_dish_name(part, candidates=pool) if part else None
        if dish and dish not in matched:
            matched.append(dish)
    return tuple(matched)


def parse_mission_row(
    title: str, progress_text: str = '', status: str = 'incomplete',
    candidates=None, row_index: int = 0, y_top: int = 0,
) -> WorkshopMission:
    """Parse one Workshop Progress mission row into a `WorkshopMission`."""
    clean = re.sub(r'\s+', '', str(title or '').strip())
    kind, dishes, title_target = 'other', (), 0
    if '卡厄思' in clean and _ROGUE_COOK_RE.search(clean):
        kind, title_target = 'rogue_cook', int(_ROGUE_COOK_RE.search(clean).group(1))
    elif '工坊' in clean and '卡厄思' not in clean and _WORKSHOP_COOK_RE.search(clean):
        kind, title_target = 'workshop_cook', int(_WORKSHOP_COOK_RE.search(clean).group(1))
    elif _UNLOCK_DISH_RE.search(clean):
        kind = 'unlock_dish'
        dishes = _match_dish_list(_UNLOCK_DISH_RE.search(clean).group(1), candidates=candidates)
        title_target = max(1, len(dishes))
    elif _CRAFT_DISH_RE.search(clean):
        m = _CRAFT_DISH_RE.search(clean)
        matched = _match_dish_list(m.group(1), candidates=candidates)
        if matched:
            kind, dishes, title_target = 'craft_dish', matched, int(m.group(2))
    elif _RESEARCH_POINTS_RE.search(clean):
        kind, title_target = 'research_points', int(_RESEARCH_POINTS_RE.search(clean).group(1))

    current, target = parse_mission_progress(progress_text, target_hint=title_target)
    remaining = 0 if status in ('claimed', 'claimable') else max(0, target - current)
    return WorkshopMission(
        title=clean, kind=kind, dishes=dishes, current=current, target=target,
        remaining=remaining, status=status, row_index=row_index, y_top=y_top,
    )


def _mission_dedup_key(mission: WorkshopMission) -> str:
    """Build a stable deduplication key across overlapping scroll views."""
    if mission.kind in ('workshop_cook', 'rogue_cook', 'research_points'):
        return f'{mission.kind}:{mission.target}'
    if mission.kind in ('craft_dish', 'unlock_dish') and mission.dishes:
        return f'{mission.kind}:{",".join(mission.dishes)}:{mission.target}'
    return rogue_cards.normalize(mission.title) or f'row:{mission.row_index}'


def build_workshop_plan(missions: list[WorkshopMission]) -> WorkshopPlan:
    """Deduplicate scanned mission rows and build an actionable `WorkshopPlan`."""
    status_rank = {'claimed': 2, 'claimable': 1, 'incomplete': 0}
    deduped, order = {}, []
    for mission in missions:
        if not mission.title:
            continue
        key = _mission_dedup_key(mission)
        prev = deduped.get(key)
        if prev is None:
            deduped[key], _ = mission, order.append(key)
        elif (status_rank.get(mission.status, 0), mission.current) > (
            status_rank.get(prev.status, 0), prev.current
        ):
            deduped[key] = mission

    unique = [deduped[k] for k in order]
    cook_rem, dish_rem, dish_order, unlocks, claimable = 0, {}, [], [], []
    for m in unique:
        if m.status == 'claimable':
            claimable.append(m.row_index)
        elif m.status != 'incomplete':
            continue
        elif m.kind == 'workshop_cook':
            cook_rem = max(cook_rem, m.remaining)
        elif m.kind == 'craft_dish' and m.remaining > 0:
            for dish in m.dishes:
                if dish not in dish_rem:
                    dish_order.append(dish)
                dish_rem[dish] = max(dish_rem.get(dish, 0), m.remaining)
        elif m.kind == 'unlock_dish':
            for dish in m.dishes:
                if dish not in unlocks:
                    unlocks.append(dish)
    return WorkshopPlan(
        workshop_cook_remaining=cook_rem,
        mission_dishes=[{'dish': d, 'remaining': dish_rem[d]} for d in dish_order],
        unlock_dishes=unlocks, claimable_rows=claimable, missions=unique,
    )


def _warm_highlight_pixels(patch: np.ndarray) -> int:
    """Count warm orange/gold pixels in an RGB patch (excludes teal background)."""
    if patch is None or not patch.size:
        return 0
    r, g, b = patch[:, :, 0], patch[:, :, 1], patch[:, :, 2]
    return int(np.count_nonzero((r > 180) & (g > 90) & (b < 110)))


def classify_mission_row_status(
    image: np.ndarray, y0: int,
    progress_current: int | None = None, progress_target: int | None = None,
) -> str:
    """Classify a Workshop Progress mission row as `'claimed'`, `'claimable'`, or `'incomplete'`."""
    if image is None or image.ndim < 3:
        return 'incomplete'
    h = image.shape[0]
    y_act_top, y_act_bot = max(0, y0 + 10), min(h, y0 + 85)
    if y_act_bot <= y_act_top + 10:
        return 'incomplete'
    act = image[y_act_top:y_act_bot, PROGRESS_ACTION_X[0]:PROGRESS_ACTION_X[1]]
    body = image[max(0, y0 + 48):min(h, y0 + 82), 750:1080]
    act_max = int(act.max()) if act.size else 0
    body_g = float(body[:, :, 1].mean()) if body.size else 0.0
    bright_px = int(np.count_nonzero(act.max(axis=2) > 220)) if act.size else 0

    if act_max < 155 and body_g < 78.0:
        return 'claimed'
    if progress_target and progress_target > 0 and progress_current is not None and progress_current < progress_target:
        return 'incomplete'
    if _warm_highlight_pixels(act) >= 200 or (bright_px >= 400 and body_g >= 78.0):
        return 'claimable'
    if progress_target and progress_target > 0 and progress_current is not None and progress_current >= progress_target:
        return 'claimed' if (act_max < 160 or body_g < 78.0) else 'claimable'
    return 'incomplete'


def classify_milestone_button(image: np.ndarray, button_text: str = '') -> str:
    """Classify the left level-up milestone button as `'claimable'`, `'done'`, or `'in_progress'`."""
    text = re.sub(r'\s+', '', str(button_text or ''))
    if any(word in text for word in ('完成', '已領取', '已领取')):
        return 'done'
    if any(word in text for word in ('領取', '领取', '升級', '升级', '達成', '达成')):
        return 'claimable'
    if any(word in text for word in ('進行中', '进行中')):
        return 'in_progress'
    if image is None or image.ndim < 3:
        return 'in_progress'
    x1, y1, x2, y2 = PROGRESS_MILESTONE_BTN_AREA
    patch = image[y1:y2, x1:x2]
    if patch.size and (_warm_highlight_pixels(patch) >= 400 or float(patch[:, :, 0].mean()) > 140.0):
        return 'claimable'
    return 'in_progress'


def detect_cook_row_ys(image: np.ndarray) -> tuple[int, ...]:
    """Detect whether the Cooking dish list is top-aligned or bottom-aligned (+18px shift)."""
    if image is None or image.ndim < 3 or image.shape[0] < 600:
        return COOK_TOP_ROW_YS
    top_std = sum(float(image[y:y + 6, 60:370, 1].std()) for y in (310, 416, 522)) / 3.0
    bot_std = sum(float(image[y:y + 6, 60:370, 1].std()) for y in (223, 329, 435)) / 3.0
    return COOK_BOTTOM_ROW_YS if (bot_std < top_std - 3.0 and bot_std < 8.0) else COOK_TOP_ROW_YS


def research_done_pixels(image: np.ndarray, y0: int) -> int:
    """Count grey-green research-done pill pixels (`R > 75 & G > 100`) at dish row `y0`."""
    if image is None or image.ndim < 3:
        return 0
    y1, y2 = max(0, y0 + RESEARCH_PILL_Y_OFFSET[0]), min(COOK_VIEWPORT_BOTTOM, image.shape[0], y0 + RESEARCH_PILL_Y_OFFSET[1])
    if y2 <= y1 + 4:
        return 0
    patch = image[y1:y2, RESEARCH_PILL_X[0]:RESEARCH_PILL_X[1]]
    return int(np.count_nonzero((patch[:, :, 0] > 75) & (patch[:, :, 1] > 100))) if patch.size else 0


def is_research_done_row(image: np.ndarray, y0: int) -> bool:
    """Return whether the dish row at `y0` displays the completed research badge."""
    return research_done_pixels(image, y0) >= RESEARCH_PILL_MIN_PIXELS


def is_unknown_dish_row(image: np.ndarray, y0: int) -> bool:
    """Return whether the dish row at `y0` is an unlearned dish card (no craftable count line)."""
    if image is None or image.ndim < 3:
        return False
    y1, y2 = max(0, y0 + CRAFTABLE_LINE_Y_OFFSET[0]), min(COOK_VIEWPORT_BOTTOM, image.shape[0], y0 + CRAFTABLE_LINE_Y_OFFSET[1])
    if y2 <= y1 + 6:
        return False
    title = image[max(0, y0 + 6):min(COOK_VIEWPORT_BOTTOM, y0 + 34), 150:355]
    icon = image[max(0, y0 + 10):min(COOK_VIEWPORT_BOTTOM, image.shape[0], y0 + 84), 56:138]
    if not title.size or not icon.size or int(title.max()) <= 90 or float(icon.mean()) <= 20.0 or float(icon.std()) <= 10.0:
        return False
    if is_research_done_row(image, y0):
        return False
    craft_line = image[y1:y2, CRAFTABLE_LINE_X[0]:CRAFTABLE_LINE_X[1]]
    return int(np.count_nonzero(craft_line.mean(axis=2) > 130.0)) < CRAFTABLE_LINE_BRIGHT_MIN


def select_workshop_cook_dish(rows, mission_dishes=None):
    """Select best craftable dish row: prefer unresearched, tie-break with `mission_dishes`."""
    mission_order = []
    for item in mission_dishes or ():
        name = str((item.get('dish') if isinstance(item, dict) else item) or '').strip()
        if name and name not in mission_order:
            mission_order.append(name)
    craftable = [r for r in (rows or ()) if not r.get('unknown', False) and int(r.get('count', 0)) > 0]
    if not craftable:
        return None
    craftable.sort(key=lambda r: (
        1 if r.get('research_done', False) else 0,
        mission_order.index(r.get('dish')) if r.get('dish') in mission_order else len(mission_order),
        int(r.get('idx', 0)),
    ))
    return craftable[0]
