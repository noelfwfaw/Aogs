r"""Offline reproducible benchmark for screenshot-level OCR caching.

Measures the 3 target cache sites on deterministic, de-sensitized 1280x720 frames:
  1. `resonance_cargo`: `ResonanceTrade.buy_plan()` reading cargo via real `CARGO_OCR`.
  2. `hazeworld_shop`: `HazeworldShopBase.shop_sweep()` scanning 2-card shelf via real `read_text()`.
  3. `chaoszero_twilight`: `ChaoszeroTwilight.twilight_fight_once()` reading result title via real `ChaoszeroOcr`.

Compares `uncached` (non-`DeviceBase` wrapper) vs `cached` (`ReplayScreenshotDevice`
subclass inheriting `DeviceBase`) in both `cold` (isolated subprocess including
ONNX model load) and `warm` (post-warmup steady state) phases.

Usage:
    .\.venv\Scripts\python.exe -B -m dev_tools.bench_cache_gains --runs 5 --cold
    .\.venv\Scripts\python.exe -B -m dev_tools.bench_cache_gains --runs 5 --json
    .\.venv\Scripts\python.exe -B -m dev_tools.bench_cache_gains --single resonance_cargo --mode cached --json
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from alasio.base.cache import cached_on_screenshot
from alasio.device.base import DeviceBase
from module.base.utils import load_image
from module.config import server
from module.logger import logger
from tests.helpers import ReplayScreenshotDevice

REPO_ROOT = Path(__file__).resolve().parents[1]
TWILIGHT_VICTORY_FIXTURE = REPO_ROOT / 'dev_tools' / 'fixtures' / 'chaoszero' / 'twilight' / 'victory_header.png'
SCENARIOS = ('resonance_cargo', 'hazeworld_shop', 'chaoszero_twilight')
MODES = ('uncached', 'cached')

_FONT_CANDIDATES = (
    r'C:\Windows\Fonts\msyhbd.ttc',
    r'C:\Windows\Fonts\msyh.ttc',
    r'C:\Windows\Fonts\simhei.ttf',
    r'C:\Windows\Fonts\arialbd.ttf',
    '/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc',
    '/usr/share/fonts/truetype/noto/NotoSansCJK-Bold.ttc',
    '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf',
)


def _load_font(size: int = 22):
    for candidate in _FONT_CANDIDATES:
        if os.path.exists(candidate):
            try:
                return ImageFont.truetype(candidate, size)
            except OSError:
                continue
    return ImageFont.load_default()


def _paste_button(canvas: np.ndarray, button) -> None:
    """Paste a repo asset template crop at its own `.area` onto `canvas`."""
    x1, y1, x2, y2 = button.area
    canvas[y1:y2, x1:x2] = load_image(button.file, button.area)


def _record_click(target_list: list, button, *args, **kwargs) -> None:
    name = getattr(button, 'name', None) or str(button)
    rect = tuple(int(v) for v in button.button) if hasattr(button, 'button') else (
        tuple(int(v) for v in button) if isinstance(button, (tuple, list)) else str(button)
    )
    raw_offset = getattr(button, '_button_offset', None)
    offset = tuple(int(v) for v in raw_offset) if raw_offset is not None else None
    target_list.append({'name': name, 'button': rect, 'offset': offset})


class _UncachedDevice:
    """Plain non-`DeviceBase` wrapper device that never triggers screenshot caching."""

    def __init__(self, image=None, frames=(), on_screenshot=None):
        self.image = None
        self.frame_seq = 0
        self.clicks = []
        self.drags = []
        self.screenshot_calls = 0
        self._frames = iter(frames)
        self._on_screenshot = on_screenshot
        if image is not None:
            self.set_image(image)

    @property
    def has_cached_image(self) -> bool:
        return self.image is not None

    def set_image(self, image) -> None:
        self.image = image
        self.frame_seq += 1

    def screenshot(self):
        if self._on_screenshot is not None:
            frame = self._on_screenshot(self)
        else:
            frame = next(self._frames)
        self.screenshot_calls += 1
        self.set_image(frame)
        return self.image

    def click(self, button, *args, **kwargs) -> None:
        _record_click(self.clicks, button, *args, **kwargs)

    def drag(self, p1, p2, *args, **kwargs) -> None:
        self.drags.append({
            'p1': tuple(int(v) for v in p1),
            'p2': tuple(int(v) for v in p2),
            'name': kwargs.get('name'),
        })

    def stuck_record_clear(self) -> None:
        pass

    def stuck_record_add(self, button) -> None:
        pass

    def click_record_clear(self) -> None:
        pass

    def click_record_remove(self, button, latest_only=False) -> int:
        return 0

    def adb_shell(self, cmd, *args, **kwargs) -> str:
        return ''


class _BenchCachedDevice(ReplayScreenshotDevice):
    """`ReplayScreenshotDevice` (`DeviceBase` subclass) with frame sequencing & click capture."""

    def __init__(self, image=None, frames=(), on_screenshot=None):
        self.frame_seq = 0
        self._on_screenshot = on_screenshot
        super().__init__(image=image, frames=frames)

    @property
    def has_cached_image(self) -> bool:
        return self.image is not None

    def set_image(self, image) -> None:
        super().set_image(image)
        self.frame_seq += 1

    def screenshot(self):
        if self._on_screenshot is not None:
            frame = self._on_screenshot(self)
            self.screenshot_calls += 1
            self.set_image(frame)
            return self.image
        return super().screenshot()

    def click(self, button, *args, **kwargs) -> None:
        _record_click(self.clicks, button, *args, **kwargs)

    def drag(self, p1, p2, *args, **kwargs) -> None:
        self.drags.append({
            'p1': tuple(int(v) for v in p1),
            'p2': tuple(int(v) for v in p2),
            'name': kwargs.get('name'),
        })


def _make_device(mode: str, image=None, frames=(), on_screenshot=None):
    if mode == 'cached':
        return _BenchCachedDevice(image=image, frames=frames, on_screenshot=on_screenshot)
    if mode == 'uncached':
        return _UncachedDevice(image=image, frames=frames, on_screenshot=on_screenshot)
    raise ValueError(f'Unknown mode: {mode!r}')


class _CallAccountant:
    """Tracks requests, frames, same-frame repeats, cache eligibility, bypasses, hits, and latency."""

    def __init__(self, device, target_cached: bool = True):
        self.device = device
        self.target_cached = bool(target_cached)
        self.requests = 0
        self.same_frame_repeats = 0
        self.eligible = 0
        self.bypasses = 0
        self.actual_ocr_calls = 0
        self.eligible_evals = 0
        self.call_durations_ms: list[float] = []
        self._frame_durations: dict[int, float] = {}
        self._seen_frames: set = set()
        self._call_depth = 0
        self._in_eligible_depth = 0
        self._current_call_evaluated = False
        self._frame_seq_stack: list = []

    def begin_call(self, args=(), kwargs=None):
        kwargs = kwargs or {}
        self.requests += 1
        seq = getattr(self.device, 'frame_seq', id(getattr(self.device, 'image', None)))
        if seq in self._seen_frames:
            self.same_frame_repeats += 1
        else:
            self._seen_frames.add(seq)
        is_eligible = bool(self.target_cached and not args and not kwargs and isinstance(self.device, DeviceBase))
        if is_eligible:
            self.eligible += 1
            if self._in_eligible_depth == 0:
                self._current_call_evaluated = False
            self._in_eligible_depth += 1
        else:
            self.bypasses += 1
        self._call_depth += 1
        self._frame_seq_stack.append(seq)
        return is_eligible, time.perf_counter()

    def end_call(self, is_eligible: bool, t0: float, frame_seq=None) -> None:
        duration_ms = (time.perf_counter() - t0) * 1000.0
        self.call_durations_ms.append(duration_ms)
        captured_seq = self._frame_seq_stack.pop() if self._frame_seq_stack else None
        seq = captured_seq if frame_seq is None else frame_seq
        if self._call_depth == 1 and seq is not None:
            self._frame_durations[seq] = self._frame_durations.get(seq, 0.0) + duration_ms
        if self._call_depth > 0:
            self._call_depth -= 1
        if is_eligible:
            self._in_eligible_depth -= 1

    def record_eval(self) -> None:
        if self._in_eligible_depth > 0 and not self._current_call_evaluated:
            self._current_call_evaluated = True
            self.eligible_evals += 1

    def record_ocr(self) -> None:
        self.actual_ocr_calls += 1

    @property
    def frame_recognition_durations_ms(self) -> list[float]:
        return list(self._frame_durations.values())

    @property
    def frames_observed(self) -> int:
        return len(self._frame_durations)

    @property
    def cache_hits(self) -> int:
        return max(0, self.eligible - self.eligible_evals)

    @property
    def hit_rate(self) -> float:
        return (self.cache_hits / self.eligible) if self.eligible else 0.0

    def summary(self) -> dict:
        return {
            'target_cached': self.target_cached,
            'requests': self.requests,
            'frames_observed': self.frames_observed,
            'same_frame_repeats': self.same_frame_repeats,
            'eligible': self.eligible,
            'bypasses': self.bypasses,
            'actual_ocr_calls': self.actual_ocr_calls,
            'cache_hits': self.cache_hits,
            'hit_rate': self.hit_rate,
        }


@contextmanager
def _quiet_logger():
    """Suppress verbose INFO OCR/match logs during timed benchmark loops."""
    target = logger._target
    prev_emit = target.__dict__.get('_emit')
    target._emit = lambda *args, **kwargs: None
    try:
        yield
    finally:
        if prev_emit is None:
            target.__dict__.pop('_emit', None)
        else:
            target._emit = prev_emit


@contextmanager
def _clear_buttons(*buttons):
    for btn in buttons:
        btn.clear_offset()
    try:
        yield
    finally:
        for btn in buttons:
            btn.clear_offset()


# ---------------------------------------------------------------------------
# Deterministic, de-sensitized 1280x720 frame builders
# ---------------------------------------------------------------------------

def build_resonance_cargo_frames() -> dict[str, np.ndarray]:
    """Build 3 buy-tab frames with crisp rendered cargo digits `0+0/500`, `0+10/500`, `0+20/500`."""
    prev_server = server.server
    server.set_server('resonance')
    try:
        from module.resonance import assets
        from module.resonance.trade import CARGO_AREA

        font = _load_font(22)
        x1, y1, _, _ = CARGO_AREA
        frames = {}
        for label in ('0+0/500', '0+10/500', '0+20/500'):
            canvas = np.full((720, 1280, 3), 30, dtype=np.uint8)
            _paste_button(canvas, assets.TRADE_BUY_CHECK)
            _paste_button(canvas, assets.TRADE_CANCEL_ALL)
            _paste_button(canvas, assets.TRADE_BUY_CONFIRM)
            img = Image.fromarray(canvas)
            draw = ImageDraw.Draw(img)
            draw.text((x1 + 8, y1 + 1), label, fill=(245, 245, 245), font=font)
            frames[label] = np.array(img)
        return frames
    finally:
        server.set_server(prev_server)


def build_hazeworld_shop_frames() -> dict[str, np.ndarray]:
    """Build 1280x720 dark shop frames with 2 Row-0 cards (price strips + crisp titles)."""
    prev_server = server.server
    server.set_server('hazeworld')
    try:
        from module.hazeworld.shop_grid import SHOP_ROWS

        font = _load_font(22)
        sy1, sy2 = SHOP_ROWS[0]['strip']
        ny1, _ = SHOP_ROWS[0]['name']
        cards = [
            ((280, 500), '核心芯片'),
            ((560, 780), '绝密报告'),
        ]
        canvas = Image.new('RGB', (1280, 720), (25, 25, 30))
        draw = ImageDraw.Draw(canvas)
        for (x1, x2), title in cards:
            draw.rectangle((x1, sy1, x2 - 1, sy2), fill=(245, 245, 245))
            draw.text((x1 + 52, ny1 + 3), title, fill=(255, 255, 255), font=font)
        shelf = np.array(canvas)
        # Clamped single-page shelf: identical content across drags so diff == 0.
        return {'shelf': shelf}
    finally:
        server.set_server(prev_server)


def build_chaoszero_twilight_frames() -> dict[str, np.ndarray]:
    """Build `TWILIGHT_ENTER` -> `RESULT_CONFIRM` + victory header -> blank frame."""
    prev_server = server.server
    server.set_server('chaoszero')
    try:
        from module.chaoszero import assets
        from module.chaoszero.twilight import TWILIGHT_RESULT_TITLE_AREA

        enter = np.zeros((720, 1280, 3), dtype=np.uint8)
        _paste_button(enter, assets.TWILIGHT_ENTER)

        result = np.zeros((720, 1280, 3), dtype=np.uint8)
        _paste_button(result, assets.RESULT_CONFIRM)
        x1, y1, x2, y2 = TWILIGHT_RESULT_TITLE_AREA
        result[y1:y2, x1:x2] = load_image(str(TWILIGHT_VICTORY_FIXTURE))

        blank = np.zeros((720, 1280, 3), dtype=np.uint8)
        return {'enter': enter, 'result': result, 'blank': blank}
    finally:
        server.set_server(prev_server)


# ---------------------------------------------------------------------------
# Scenario runners
# ---------------------------------------------------------------------------

def run_resonance_cargo_once(mode: str, frames: dict[str, np.ndarray] | None = None,
                             verify_ocr: bool = True) -> tuple[dict, dict]:
    """Run real `ResonanceTrade.buy_plan()` for 2 items using real `CARGO_OCR`."""
    from module.base.button import Button
    from module.resonance import assets
    from module.resonance.trade import CARGO_OCR, ResonanceTrade

    prev_server = server.server
    server.set_server('resonance')
    try:
        if frames is None:
            frames = build_resonance_cargo_frames()
        seq = ['0+0/500', '0+10/500', '0+20/500']
        stage_idx = [0]

        def next_frame(_dev):
            return frames[seq[min(stage_idx[0], len(seq) - 1)]].copy()

        dev = _make_device(mode, image=frames['0+0/500'].copy(), on_screenshot=next_frame)
        task = ResonanceTrade.__new__(ResonanceTrade)
        task.device = dev
        task.interval_timer = {}

        btn_a = Button(area=(500, 160, 852, 270), color=(0, 0, 0),
                       button=(660, 185, 830, 245), name='TRADE_CARD_ALPHA')
        btn_b = Button(area=(500, 280, 852, 390), color=(0, 0, 0),
                       button=(660, 305, 830, 365), name='TRADE_CARD_BETA')
        card_map = {'阿尔法芯片': btn_a, '贝塔芯片': btn_b}
        remaining = ['阿尔法芯片', '贝塔芯片']
        settlement = {'confirmed': False}

        orig_click = dev.click

        def on_click(button, *args, **kwargs):
            orig_click(button, *args, **kwargs)
            name = getattr(button, 'name', '')
            if name == 'TRADE_CARD_ALPHA' and '阿尔法芯片' in remaining:
                remaining.remove('阿尔法芯片')
                stage_idx[0] = 1
            elif name == 'TRADE_CARD_BETA' and '贝塔芯片' in remaining:
                remaining.remove('贝塔芯片')
                stage_idx[0] = 2

        dev.click = on_click
        task.enter_exchange = lambda *a, **kw: None
        task.ensure_max_mode = lambda *a, **kw: None
        task.scroll_buy_list = lambda direction: False
        task.visible_buy_cards = lambda: [
            (name, card_map[name], 160 + i * 120, 270 + i * 120)
            for i, name in enumerate(remaining)
        ]

        def fake_confirm(page_check, confirm_btn, report_btn):
            settlement['confirmed'] = True
            settlement['confirm_btn'] = confirm_btn.name
            dev.click(confirm_btn)

        task._confirm_and_dismiss_report = fake_confirm

        target_cached = isinstance(ResonanceTrade.__dict__.get('_cargo_in_frame'), cached_on_screenshot)
        acc = _CallAccountant(dev, target_cached=target_cached)
        observed_cargo = []
        orig_read_cargo = task.read_cargo
        orig_compute_cargo = task._compute_cargo
        orig_cargo_ocr = CARGO_OCR.ocr

        def tracked_read_cargo():
            is_el, t0 = acc.begin_call()
            try:
                val = orig_read_cargo()
                observed_cargo.append(val)
                return val
            finally:
                acc.end_call(is_el, t0)

        def tracked_compute_cargo(image):
            acc.record_eval()
            return orig_compute_cargo(image)

        def tracked_cargo_ocr(*args, **kwargs):
            acc.record_ocr()
            return orig_cargo_ocr(*args, **kwargs)

        task.read_cargo = tracked_read_cargo
        task._compute_cargo = tracked_compute_cargo

        plan = {
            'restock': 0,
            'combinations': [
                {'name': '阿尔法芯片', 'buy_lot': 10, 'available_lot': 10},
                {'name': '贝塔芯片', 'buy_lot': 10, 'available_lot': 10},
            ],
        }

        with _clear_buttons(assets.TRADE_BUY_CHECK, assets.TRADE_CANCEL_ALL, assets.TRADE_BUY_CONFIRM), \
                patch.object(CARGO_OCR, 'ocr', side_effect=tracked_cargo_ocr):
            t_wall0 = time.perf_counter()
            t_cpu0 = time.process_time()
            ok = task.buy_plan(plan)
            wall_ms = (time.perf_counter() - t_wall0) * 1000.0
            cpu_ms = (time.process_time() - t_cpu0) * 1000.0

        if verify_ocr:
            unique_cargo = sorted({c for c in observed_cargo if c is not None})
            assert unique_cargo == [(0, 0, 500), (0, 10, 500), (0, 20, 500)], (
                f'Unexpected resonance cargo OCR readings: {observed_cargo}'
            )

        trace = {
            'outcome': ok,
            'staged': sorted(task._last_buy_staged),
            'staged_lots': dict(sorted(task._last_buy_staged_lots.items())),
            'partial': bool(task._last_buy_partial),
            'observed_cargo': observed_cargo,
            'clicks': dev.clicks,
            'drags': dev.drags,
            'settlement': settlement,
        }
        metrics = {
            **acc.summary(),
            'call_durations_ms': acc.call_durations_ms,
            'frame_recognition_durations_ms': acc.frame_recognition_durations_ms,
            'task_wall_ms': wall_ms,
            'task_cpu_ms': cpu_ms,
        }
        return metrics, trace
    finally:
        server.set_server(prev_server)


def run_hazeworld_shop_once(mode: str, frames: dict[str, np.ndarray] | None = None,
                            verify_ocr: bool = True) -> tuple[dict, dict]:
    """Run real `HazeworldShopBase.shop_sweep()` across 2 filter ranks on a 1-page shelf."""
    import module.hazeworld.shop_grid as shop_grid_mod
    from module.hazeworld.shop_base import HazeworldShopBase
    from module.hazeworld.shop_grid import ShopGrid

    prev_server = server.server
    server.set_server('hazeworld')
    try:
        if frames is None:
            frames = build_hazeworld_shop_frames()
        shelf = frames['shelf']

        dev = _make_device(mode, image=shelf.copy(), on_screenshot=lambda _dev: shelf.copy())
        task = HazeworldShopBase.__new__(HazeworldShopBase)
        task.device = dev
        task.interval_timer = {}
        task.CONFIG_TASK = 'HazeworldShop'
        task.config = SimpleNamespace(
            HazeworldShop=SimpleNamespace(Filter='自定义', Purchases='核心芯片\n绝密报告'),
        )
        task.shop_filter_init()
        task.wait_until_still = lambda *a, **kw: True

        sold_out_set = {'核心芯片'}
        bought_names = []

        task.shop_sold_out = lambda card: any(tok in sold_out_set for tok in card[3:])
        task.shop_price = lambda card: 100
        task.shop_balance = lambda: 1000

        def fake_buy_btn(card):
            from module.base.button import Button
            name = card[3]
            if name in sold_out_set:
                return 'skipped'
            sold_out_set.add(name)
            bought_names.append(name)
            btn = Button(
                area=(card[1] + 12, 266, card[2] - 12, 346),
                color=(0, 0, 0),
                button=(card[1] + 40, 286, card[2] - 40, 326),
                name=f'SHOP_CARD_{name}',
            )
            dev.click(btn)
            # Mirror real shop_buy_card(): confirming a purchase and closing the reward
            # popup always capture fresh screenshots before shop_sweep() resumes scanning.
            dev.screenshot()
            return 'bought'

        task.shop_buy_card = fake_buy_btn

        target_cached = hasattr(ShopGrid.shop_cards, '_screenshot_cache_prop')
        acc = _CallAccountant(dev, target_cached=target_cached)
        observed_cards = []
        orig_shop_cards = task.shop_cards
        orig_strip_runs = task.shop_strip_runs
        orig_read_text = shop_grid_mod.read_text

        def tracked_shop_cards():
            is_el, t0 = acc.begin_call()
            try:
                cards = orig_shop_cards()
                observed_cards.append(cards)
                return cards
            finally:
                acc.end_call(is_el, t0)

        def tracked_strip_runs(profile):
            acc.record_eval()
            return orig_strip_runs(profile)

        def tracked_read_text(*args, **kwargs):
            acc.record_ocr()
            if 'log' not in kwargs:
                kwargs['log'] = False
            return orig_read_text(*args, **kwargs)

        task.shop_cards = tracked_shop_cards
        task.shop_strip_runs = tracked_strip_runs

        with patch.object(shop_grid_mod, 'read_text', side_effect=tracked_read_text):
            t_wall0 = time.perf_counter()
            t_cpu0 = time.process_time()
            out_of_money = task.shop_sweep()
            wall_ms = (time.perf_counter() - t_wall0) * 1000.0
            cpu_ms = (time.process_time() - t_cpu0) * 1000.0

        if verify_ocr:
            assert observed_cards and len(observed_cards[0]) == 2, (
                f'Expected 2 detected shop cards, got: {observed_cards}'
            )
            for card in observed_cards[0]:
                assert card[3] and card[4], f'Expected non-empty OCR card names, got: {card}'

        trace = {
            'outcome': bool(out_of_money),
            'observed_cards': observed_cards,
            'clicks': dev.clicks,
            'drags': dev.drags,
            'settlement': {'bought': list(bought_names), 'out_of_money': bool(out_of_money)},
        }
        metrics = {
            **acc.summary(),
            'call_durations_ms': acc.call_durations_ms,
            'frame_recognition_durations_ms': acc.frame_recognition_durations_ms,
            'task_wall_ms': wall_ms,
            'task_cpu_ms': cpu_ms,
        }
        return metrics, trace
    finally:
        server.set_server(prev_server)


def run_chaoszero_twilight_once(mode: str, frames: dict[str, np.ndarray] | None = None,
                                verify_ocr: bool = True) -> tuple[dict, dict]:
    """Run real `ChaoszeroTwilight.twilight_fight_once()` through OCR result fallback."""
    from module.chaoszero import assets
    from module.chaoszero.ocr import ChaoszeroOcr
    from module.chaoszero.twilight import ChaoszeroTwilight

    prev_server = server.server
    server.set_server('chaoszero')
    try:
        if frames is None:
            frames = build_chaoszero_twilight_frames()

        state = {'phase': 'enter', 'clock': 100.0}

        def next_frame(_dev):
            state['clock'] += 1.0
            return frames[state['phase']].copy()

        dev = _make_device(mode, image=frames['enter'].copy(), on_screenshot=next_frame)
        task = ChaoszeroTwilight.__new__(ChaoszeroTwilight)
        task.device = dev
        task.interval_timer = {}
        task.ui_additional = lambda: False

        orig_click = dev.click

        def on_click(button, *args, **kwargs):
            orig_click(button, *args, **kwargs)
            if button is assets.TWILIGHT_ENTER:
                state['phase'] = 'result'
            elif button is assets.RESULT_CONFIRM:
                state['phase'] = 'blank'

        dev.click = on_click

        orig_appear = task.appear

        def masked_appear(button, *args, **kwargs):
            # Simulate animated victory banner missing template match so OCR fallback executes.
            if button is assets.TWILIGHT_VICTORY:
                return False
            return orig_appear(button, *args, **kwargs)

        task.appear = masked_appear

        target_cached = hasattr(ChaoszeroTwilight._read_result_title, '_screenshot_cache_prop')
        acc = _CallAccountant(dev, target_cached=target_cached)
        observed_titles = []
        orig_read_title = task._read_result_title
        orig_cz_ocr = ChaoszeroOcr.ocr

        def tracked_read_title():
            is_el, t0 = acc.begin_call()
            ocr_before = acc.actual_ocr_calls
            try:
                title = orig_read_title()
                observed_titles.append(title)
                if is_el and acc.actual_ocr_calls > ocr_before:
                    acc.record_eval()
                return title
            finally:
                acc.end_call(is_el, t0)

        def tracked_cz_ocr(self_ocr, *args, **kwargs):
            acc.record_ocr()
            return orig_cz_ocr(self_ocr, *args, **kwargs)

        task._read_result_title = tracked_read_title

        with _clear_buttons(assets.TWILIGHT_ENTER, assets.RESULT_CONFIRM, assets.TWILIGHT_VICTORY), \
                patch('module.base.timer.time', side_effect=lambda: state['clock']), \
                patch.object(ChaoszeroOcr, 'ocr', tracked_cz_ocr):
            t_wall0 = time.perf_counter()
            t_cpu0 = time.process_time()
            outcome = task.twilight_fight_once()
            wall_ms = (time.perf_counter() - t_wall0) * 1000.0
            cpu_ms = (time.process_time() - t_cpu0) * 1000.0

        if verify_ocr:
            assert observed_titles and '成功' in observed_titles[0], (
                f'Expected OCR title containing 成功, got: {observed_titles}'
            )
            assert outcome == 'victory', f'Expected outcome victory, got: {outcome!r}'

        trace = {
            'outcome': outcome,
            'observed_titles': observed_titles,
            'clicks': dev.clicks,
            'drags': dev.drags,
            'settlement': {'final_phase': state['phase'], 'outcome': outcome},
        }
        metrics = {
            **acc.summary(),
            'call_durations_ms': acc.call_durations_ms,
            'frame_recognition_durations_ms': acc.frame_recognition_durations_ms,
            'task_wall_ms': wall_ms,
            'task_cpu_ms': cpu_ms,
        }
        return metrics, trace
    finally:
        server.set_server(prev_server)


RUNNERS = {
    'resonance_cargo': (build_resonance_cargo_frames, run_resonance_cargo_once),
    'hazeworld_shop': (build_hazeworld_shop_frames, run_hazeworld_shop_once),
    'chaoszero_twilight': (build_chaoszero_twilight_frames, run_chaoszero_twilight_once),
}


def _aggregate_metrics(scenario: str, phase: str, mode: str,
                       samples: list[dict], parity_ok: bool) -> dict:
    all_calls = [d for s in samples for d in s['call_durations_ms']]
    call_p50 = float(np.percentile(all_calls, 50)) if all_calls else 0.0
    call_p95 = float(np.percentile(all_calls, 95)) if all_calls else 0.0
    all_frames = [d for s in samples for d in s['frame_recognition_durations_ms']]
    frame_p50 = float(np.percentile(all_frames, 50)) if all_frames else 0.0
    frame_p95 = float(np.percentile(all_frames, 95)) if all_frames else 0.0
    first = samples[0]
    device_supports_cache = (mode == 'cached')
    target_cached = bool(first['target_cached'])
    cache_active = device_supports_cache and target_cached
    requests_total = sum(s['requests'] for s in samples)
    same_frame_repeats_total = sum(s['same_frame_repeats'] for s in samples)
    eligible_total = sum(s['eligible'] for s in samples)
    bypasses_total = sum(s['bypasses'] for s in samples)
    actual_ocr_calls_total = sum(s['actual_ocr_calls'] for s in samples)
    cache_hits_total = sum(s['cache_hits'] for s in samples)
    return {
        'scenario': scenario,
        'phase': phase,
        'mode': mode,
        'runs': len(samples),
        'device_supports_cache': device_supports_cache,
        'target_cached': target_cached,
        'cache_active': cache_active,
        'requests_per_run': first['requests'],
        'requests_total': requests_total,
        'frames_per_run': first['frames_observed'],
        'frame_count_total': len(all_frames),
        'same_frame_repeats_per_run': first['same_frame_repeats'],
        'same_frame_repeats_total': same_frame_repeats_total,
        'eligible_total': eligible_total,
        'bypasses_total': bypasses_total,
        'actual_ocr_calls_per_run': first['actual_ocr_calls'],
        'actual_ocr_calls_total': actual_ocr_calls_total,
        'cache_hits_total': cache_hits_total,
        'hit_rate': (cache_hits_total / eligible_total) if eligible_total else 0.0,
        'call_count_total': len(all_calls),
        'call_median_ms': round(call_p50, 3),
        'call_p95_ms': round(call_p95, 3),
        'frame_recognition_median_ms': round(frame_p50, 3),
        'frame_recognition_p95_ms': round(frame_p95, 3),
        'task_wall_ms_mean': round(float(np.mean([s['task_wall_ms'] for s in samples])), 3),
        'task_cpu_ms_mean': round(float(np.mean([s['task_cpu_ms'] for s in samples])), 3),
        'parity_ok': parity_ok,
    }


def _check_parity(trace_a: dict, trace_b: dict) -> bool:
    return trace_a == trace_b


def run_warm_benchmark(scenario: str, runs: int = 5, verify_ocr: bool = True) -> list[dict]:
    """Warm up once per mode and measure `runs` steady-state executions with parity check."""
    builder, runner = RUNNERS[scenario]
    frames = builder()
    rows = []
    traces = {}
    with _quiet_logger():
        for mode in MODES:
            # Warmup run loads ONNX session and populates module caches outside timing.
            _, warm_trace = runner(mode, frames=frames, verify_ocr=verify_ocr)
            traces[mode] = warm_trace
            samples = []
            for _ in range(runs):
                m, t = runner(mode, frames=frames, verify_ocr=verify_ocr)
                if not _check_parity(t, traces[mode]):
                    raise AssertionError(f'Non-deterministic trace in {scenario}/{mode}: {t} != {traces[mode]}')
                samples.append(m)
            rows.append((mode, samples))
    parity_ok = _check_parity(traces['uncached'], traces['cached'])
    if not parity_ok:
        raise AssertionError(
            f'Parity mismatch in {scenario}:\n'
            f'  uncached={traces["uncached"]}\n'
            f'  cached={traces["cached"]}'
        )
    return [
        _aggregate_metrics(scenario, 'warm', mode, samples, parity_ok=parity_ok)
        for mode, samples in rows
    ]


def _run_cold_subprocess(scenario: str, mode: str) -> tuple[dict, dict]:
    cmd = [
        sys.executable, '-B', '-m', 'dev_tools.bench_cache_gains',
        '--single', scenario, '--mode', mode, '--json',
    ]
    proc = subprocess.run(
        cmd, cwd=str(REPO_ROOT), capture_output=True, text=True,
        encoding='utf-8', errors='replace',
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f'Cold benchmark subprocess failed ({scenario}/{mode}, rc={proc.returncode}):\n'
            f'{proc.stderr or proc.stdout}'
        )
    payload = json.loads(proc.stdout.strip().splitlines()[-1])
    return payload['metrics'], payload['trace']


def run_cold_benchmark(scenario: str) -> list[dict]:
    """Measure isolated subprocess cold-start (ONNX model load + first task run)."""
    u_metrics, u_trace = _run_cold_subprocess(scenario, 'uncached')
    c_metrics, c_trace = _run_cold_subprocess(scenario, 'cached')
    parity_ok = _check_parity(u_trace, c_trace)
    if not parity_ok:
        raise AssertionError(
            f'Cold parity mismatch in {scenario}:\n'
            f'  uncached={u_trace}\n'
            f'  cached={c_trace}'
        )
    u_metrics['parity_ok'] = parity_ok
    c_metrics['parity_ok'] = parity_ok
    return [u_metrics, c_metrics]


def _format_table(rows: list[dict]) -> str:
    headers = (
        'scenario', 'phase', 'mode', 'cache_active', 'runs',
        'frm/r', 'req/r', 'rep/r', 'ocr/r',
        'elig_tot', 'byp_tot', 'hits_tot', 'hit%',
        'frm_p50', 'frm_p95', 'call_p50', 'call_p95',
        'wall_ms', 'cpu_ms', 'parity',
    )
    fmt_rows = []
    for r in rows:
        if r['cache_active']:
            cache_label = 'True'
        elif not r['device_supports_cache'] and not r['target_cached']:
            cache_label = 'False(ctrl,nodec)'
        elif not r['device_supports_cache']:
            cache_label = 'False(ctrl)'
        else:
            cache_label = 'False(nodec)'
        fmt_rows.append((
            r['scenario'], r['phase'], r['mode'], cache_label, str(r['runs']),
            str(r['frames_per_run']), str(r['requests_per_run']),
            str(r['same_frame_repeats_per_run']), str(r['actual_ocr_calls_per_run']),
            str(r['eligible_total']), str(r['bypasses_total']),
            str(r['cache_hits_total']), f"{r['hit_rate'] * 100:.1f}%",
            f"{r['frame_recognition_median_ms']:.2f}", f"{r['frame_recognition_p95_ms']:.2f}",
            f"{r['call_median_ms']:.3f}", f"{r['call_p95_ms']:.3f}",
            f"{r['task_wall_ms_mean']:.2f}", f"{r['task_cpu_ms_mean']:.2f}",
            'OK' if r['parity_ok'] else 'FAIL',
        ))
    widths = [
        max(len(h), *(len(row[i]) for row in fmt_rows))
        for i, h in enumerate(headers)
    ]
    lines = [
        '  '.join(h.ljust(widths[i]) for i, h in enumerate(headers)),
        '  '.join('-' * w for w in widths),
    ]
    for row in fmt_rows:
        lines.append('  '.join(row[i].ljust(widths[i]) for i in range(len(headers))))
    lines.append('')
    lines.append(
        'Legend: frm_p50/p95 = accumulated target recognition ms per frame '
        '(excluding screenshot/wait/click); call_p50/p95 = individual call ms; '
        '*/r = per-run counts; *_tot = summed totals across runs; '
        'cache_active=False means either control device (ctrl) or un-decorated target (nodec); '
        'wall_ms/cpu_ms = mean task time per run.'
    )
    return '\n'.join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description='Offline screenshot-cache gain benchmark.')
    parser.add_argument('--runs', type=int, default=5, help='Warm steady-state runs per (scenario, mode).')
    parser.add_argument('--cold', action='store_true', help='Also run isolated cold-start subprocesses.')
    parser.add_argument('--single', choices=SCENARIOS, help='Run a single scenario once (internal cold mode).')
    parser.add_argument('--mode', choices=MODES, help='Mode for --single.')
    parser.add_argument('--json', action='store_true', help='Emit JSON instead of a table.')
    args = parser.parse_args(argv)

    if args.single:
        if not args.mode:
            parser.error('--single requires --mode')
        builder, runner = RUNNERS[args.single]
        with _quiet_logger():
            frames = builder()
            metrics, trace = runner(args.mode, frames=frames, verify_ocr=True)
        agg = _aggregate_metrics(args.single, 'cold', args.mode, [metrics], parity_ok=True)
        if args.json:
            print(json.dumps({'metrics': agg, 'trace': trace}, ensure_ascii=False))
        else:
            print(_format_table([agg]))
        return 0

    rows = []
    for scenario in SCENARIOS:
        if args.cold:
            rows.extend(run_cold_benchmark(scenario))
        rows.extend(run_warm_benchmark(scenario, runs=max(1, args.runs), verify_ocr=True))

    if args.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    else:
        print(_format_table(rows))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
