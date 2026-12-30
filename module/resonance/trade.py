"""Exchange buying and selling for 雷索纳斯 (Resonance Solstice)."""

import re
from types import MappingProxyType

import cv2
import numpy as np

from alasio.device.base import DeviceBase

from module.base.button import Button
from module.base.decorator import cached_method_on_screenshot, cached_on_screenshot
from module.base.timer import Timer
from module.exception import GameStuckError
from module.logger import logger
from module.resonance.ocr import ResonanceOcr as Ocr
from module.resonance import assets
from module.resonance.map_nav import ResonanceMapNav, canonical_city_name
from module.resonance.page import (
    page_resonance_city, page_resonance_trade_buy, page_resonance_trade_hub, page_resonance_trade_sell,
    page_resonance_trade_warehouse,
)
from module.resonance.profit_log import parse_sell_profit_text
from module.resonance.shop import normalize_name
from module.resonance.trade_parse import (
    match_buy_target, parse_cargo_text, parse_fatigue_text, parse_fraction_text, parse_pct_text,
    parse_restock_owned_text, split_buy_targets,
)

OFFSET = (5, 5)
WULIN_CITY = '武林源'
WULIN_EXCHANGE_RATE = 20
NEG_CLICK_MAX_FATIGUE = 12
GOODS_LIST = (480, 135, 860, 695)
LEFT_BAR_X = (482, 498)
LEFT_BAR_Y = (135, 695)
BUY_CARD_STRIDE = 119.33
BUY_CARD_HEIGHT = 113
LOCKED_CARD_TOKENS = ('解锁', '投资方案', '声望达到')
UNSELLABLE_CARD_TOKENS = ('不可出售', '无法出售', '不可卖出', '无法卖出', '不可售', '不可卖', '本地特产', '原产地')
_UNSET = object()
BARGAIN_PIP_Y = (485, 487)
BARGAIN_PIP_XS = (
    (1109, 1124), (1126, 1141), (1143, 1158), (1160, 1175),
    (1177, 1192), (1194, 1209), (1211, 1226), (1227, 1242),
)
MODE_MAX_DOT = (827, 93, 851, 117)
CARGO_AREA = (1085, 386, 1252, 414)
SELL_TOTAL_AREA = (1140, 570, 1255, 600)
SELL_SUMMARY_AREA = (1100, 534, 1255, 600)
GRONRU_CITY_EXCHANGE = Button(area=(620, 437, 668, 485), color=(0, 0, 0),  # alas-lint: allow - fixed city-map click point, never matched
                              button=(620, 437, 668, 485), name='GRONRU_CITY_EXCHANGE')
WAREHOUSE_MAX_DOT = (1241, 99, 1252, 110)
WAREHOUSE_MAX_BTN = Button(area=(1235, 93, 1258, 116), color=(0, 0, 0),  # alas-lint: allow - guarded by page_resonance_trade_warehouse
                           button=(1235, 93, 1258, 116), name='TRADE_WAREHOUSE_MAX')
WAREHOUSE_PANE_AREA = (880, 140, 1258, 615)
WAREHOUSE_GRID = (887, 144, 91, 94, 85, 85, 4, 5)

FATIGUE_OCR = Ocr((940, 16, 1040, 48), lang='cnocr', threshold=128, alphabet='0123456789/', name='Trade fatigue')
CARGO_OCR = Ocr([], lang='cnocr', threshold=128, alphabet='0123456789/+-', name='Trade cargo')
SELL_TOTAL_OCR = Ocr([], lang='cnocr', threshold=128, alphabet='0123456789', name='Trade sell total')
PROFIT_OCR = Ocr((1050, 534, 1255, 566), lang='cnocr', threshold=128, alphabet='0123456789,+-', name='Sell profit')
BARGAIN_PCT_OCR = Ocr((980, 445, 1058, 480), lang='cnocr', threshold=128, alphabet='0123456789.%', name='Trade bargain pct')
RESTOCK_QTY_OCR = Ocr((575, 355, 705, 390), lang='cnocr', threshold=128, alphabet='0123456789/', name='Restock quantity')
RESTOCK_OWN_OCR = Ocr((585, 305, 695, 335), lang='cnocr', threshold=128,
                      name='Restock owned', use_preprocess=True)
GOODS_NAME_OCR = Ocr([], lang='cnocr', threshold=128, name='Trade goods')
WAREHOUSE_CAP_OCR = Ocr((980, 642, 1110, 675), lang='cnocr', threshold=128, alphabet='0123456789/',
                        name='Trade warehouse capacity')


def find_cyan_card_runs(image):
    """Find (y0, y1) spans of stocked buy cards by their cyan left accent bar."""
    strip = image[LEFT_BAR_Y[0]:LEFT_BAR_Y[1], LEFT_BAR_X[0]:LEFT_BAR_X[1]].astype(np.int16)
    r, g, b = strip[:, :, 0], strip[:, :, 1], strip[:, :, 2]
    cyan = (b - r > 50) & (g - r > 30) & (b > 140)
    ys = np.where(cyan.mean(axis=1) > 0.3)[0]
    if len(ys) == 0:
        return []
    runs = []
    start = prev = int(ys[0])
    for y in ys[1:]:
        yi = int(y)
        if yi > prev + 3:
            if prev + 1 - start >= 65:
                runs.append((LEFT_BAR_Y[0] + start, LEFT_BAR_Y[0] + prev + 1))
            start = yi
        prev = yi
    if prev + 1 - start >= 65:
        runs.append((LEFT_BAR_Y[0] + start, LEFT_BAR_Y[0] + prev + 1))
    return runs


def find_yellow_card_runs(image):
    """Find (y0, y1) spans of sell-list cards by their yellow left accent bar."""
    if image is None or not hasattr(image, 'shape'):
        return []
    strip = image[LEFT_BAR_Y[0]:LEFT_BAR_Y[1], LEFT_BAR_X[0]:LEFT_BAR_X[1]].astype(np.int16)
    r, g, b = strip[:, :, 0], strip[:, :, 1], strip[:, :, 2]
    yellow = (r > 180) & (g > 140) & (b < 80)
    ys = np.where(yellow.mean(axis=1) > 0.3)[0]
    if len(ys) == 0:
        return []
    runs = []
    start = prev = int(ys[0])
    for y in ys[1:]:
        yi = int(y)
        if yi > prev + 3:
            if prev + 1 - start >= 65:
                runs.append((LEFT_BAR_Y[0] + start, LEFT_BAR_Y[0] + prev + 1))
            start = yi
        prev = yi
    if prev + 1 - start >= 65:
        runs.append((LEFT_BAR_Y[0] + start, LEFT_BAR_Y[0] + prev + 1))
    return runs


def has_only_unsellable_sell_cards(image):
    """Return True only when visible sell cards are loaded and every card carries an unsellable marker."""
    runs = find_yellow_card_runs(image)
    if not runs:
        return False
    crops = []
    card_slices = []
    for y0, y1 in runs:
        start_idx = len(crops)
        for by0, by1 in ((y0 + 42, min(y1, y0 + 74)), (y0 + 74, min(y1, y0 + 108))):
            if by1 - by0 >= 12:
                crops.append(image[by0:by1, 520:848])
        if len(crops) == start_idx:
            return False
        card_slices.append((start_idx, len(crops)))
    raw = GOODS_NAME_OCR.ocr(crops, direct_ocr=True)
    texts = [raw] if isinstance(raw, str) else list(raw or ())
    if len(texts) != len(crops):
        return False
    for start_idx, end_idx in card_slices:
        card_text = ' '.join(str(t or '') for t in texts[start_idx:end_idx])
        if not any(tok in card_text for tok in UNSELLABLE_CARD_TOKENS):
            return False
    return True


def _freeze_sell_approval_snapshot(check):
    """Return an immutable approval snapshot for sell confirmation guards."""
    if not isinstance(check, dict):
        return MappingProxyType({'cargo': None, 'raw_profit': None, 'profit': None, 'currency_rate': 1})
    cargo = check.get('cargo')
    if isinstance(cargo, list):
        cargo = tuple(cargo)
    frozen = {
        k: (tuple(v) if k == 'samples' and isinstance(v, list) else v)
        for k, v in check.items()
    }
    frozen['cargo'] = cargo
    frozen['currency_rate'] = check.get('currency_rate', 1) or 1
    return MappingProxyType(frozen)


def _scale_sell_profit(raw_profit, currency_rate):
    """Convert raw sell profit (e.g. 交子 at rate 20) into iron coins, or None."""
    if raw_profit is None:
        return None
    rate = float(currency_rate or 1)
    return int(round(raw_profit * rate)) if rate != 1 else int(raw_profit)


def read_sell_profit(image):
    """Read staged sell profit (signed int) from the exchange sell panel, or None."""
    if image is None or not hasattr(image, 'shape'):
        return None
    crop = image[534:566, 1050:1255]
    gray = crop.max(axis=2)
    up = np.repeat(np.repeat(gray, 2, axis=0), 2, axis=1)
    rgb = np.stack((up, up, up), axis=2)
    raw = PROFIT_OCR.ocr([rgb], direct_ocr=True)
    text = str(raw[0] if isinstance(raw, list) and raw else raw or '').strip()
    val = parse_sell_profit_text(text)
    if val is None:
        return None
    if val > 0:
        bright = crop[crop.max(axis=2) > 140].astype(int)
        if len(bright):
            red_mask = (bright[:, 0] - bright[:, 1] > 60) & (bright[:, 0] > 150)
            if int(red_mask.sum()) > len(bright) * 0.4:
                val = -val
    return val


def count_bargain_pips_in_image(image):
    """Count remaining lit negotiation pips (0..8) underneath the orange button."""
    y1, y2 = BARGAIN_PIP_Y
    return sum(1 for x1, x2 in BARGAIN_PIP_XS if image[y1:y2, x1:x2].mean() > 130)


def _make_card_button(name, y0, y1):
    """Build a clickable Button for a stocked buy-list card."""
    return Button(area=(500, y0, 852, y1), color=(0, 0, 0), button=(660, y0 + 25, 830, y1 - 25),
                  name='TRADE_CARD_%s_%d' % (name, y0))


def is_trade_hub_row_locked(image, button):
    """Return True when a trade-hub row (`TRADE_HUB_INVEST` / `TRADE_HUB_WAREHOUSE`) is locked."""
    if image is None:
        return False
    x1, y1, x2, y2 = button.area
    full_med = float(np.median(image[y1:y2, x1:x2]))
    badge_mean = float(image[y1 + 10:y2 - 10, 925:1125].mean())
    return badge_mean < 170.0 and full_med < 195.0


def find_buy_card_slots(image):
    """Detect visible complete buy-card `(y0, y1)` intervals via 119.33px lattice phase."""
    bar = image[135:705, 482:492].astype(np.int16)
    br = (bar[:, :, 2] - bar[:, :, 0]).mean(axis=1)
    if float(br.max()) < 10.0:
        return []
    best_p, best_score = 0, 1e9
    for p in range(119):
        ys = [int(round(p + k * BUY_CARD_STRIDE)) for k in range(6)
              if 0 <= int(round(p + k * BUY_CARD_STRIDE)) < len(br) - 4]
        if not ys:
            continue
        score = float(np.mean([br[y:y + 4].mean() for y in ys]))
        if score < best_score:
            best_score, best_p = score, p
    slots = []
    k = -1
    while True:
        y0 = 135 + int(round(best_p + 5 + k * BUY_CARD_STRIDE))
        y1 = y0 + BUY_CARD_HEIGHT
        k += 1
        if y0 >= 695:
            break
        if y0 >= 135 and y1 <= 715:
            slots.append((y0, y1))
    return slots


def scan_visible_buy_lock_status(image, city_products=None):
    """Inspect visible buy-list cards and return `{product_name: unlocked_bool}`."""
    if image is None:
        return {}
    slots = find_buy_card_slots(image)
    if not slots:
        return {}
    cyan = find_cyan_card_runs(image)
    is_cyan_list = [any(abs(y0 - cy0) <= 6 for cy0, _ in cyan) for y0, _ in slots]
    name_crops = [image[y0 + 6:y0 + 40, 624:848] for y0, _ in slots]
    names = GOODS_NAME_OCR.ocr(name_crops, direct_ocr=True)
    if isinstance(names, str):
        names = [names]

    non_cyan_indices = [i for i, is_c in enumerate(is_cyan_list) if not is_c]
    mids = {}
    if non_cyan_indices:
        mid_crops = [image[slots[i][0] + 42:slots[i][0] + 74, 520:848] for i in non_cyan_indices]
        mid_raw = GOODS_NAME_OCR.ocr(mid_crops, direct_ocr=True)
        if isinstance(mid_raw, str):
            mid_raw = [mid_raw]
        mids = dict(zip(non_cyan_indices, mid_raw))

    known = set(city_products) if city_products else None
    status = {}
    for idx, ((_, _), is_cyan, raw_name) in enumerate(zip(slots, is_cyan_list, names)):
        name = normalize_name(raw_name)
        if not name:
            continue
        if known is not None:
            name = match_buy_target(name, known)
            if not name:
                continue
        if is_cyan:
            status[name] = True
            continue
        mid_text = str(mids.get(idx, '') or '')
        if any(tok in mid_text for tok in LOCKED_CARD_TOKENS):
            status[name] = False
        elif '%' in mid_text:
            status[name] = True
    return status


def _is_valid_buy_cargo(cargo):
    """Return True when a buy-tab `(loaded, delta, capacity)` reading is coherent."""
    if cargo is None:
        return False
    loaded, delta, cap = cargo
    return cap > 0 and loaded >= 0 and delta >= 0 and (loaded + delta) <= cap


def is_valid_sell_cargo(cargo):
    """Return True when a sell-tab `(loaded, delta, capacity)` reading is coherent."""
    if cargo is None:
        return False
    loaded, delta, cap = cargo
    return cap > 0 and loaded > 0 and delta < 0 and (-delta) <= loaded


def is_suspect_low_sell_profit(profit_iron, expected_iron):
    """Return True when a positive sell profit looks suspiciously low vs a reliable expected profit."""
    return bool(
        profit_iron is not None
        and expected_iron is not None
        and expected_iron >= 200000
        and 0 < profit_iron < expected_iron * 0.25
        and expected_iron - profit_iron >= 200000
    )


def _cargo_staged_increased(cargo_before, cargo_now):
    """Return True only when both buy-tab readings are valid and staged load increased."""
    if not (_is_valid_buy_cargo(cargo_before) and _is_valid_buy_cargo(cargo_now)):
        return False
    b_loaded, b_delta, b_cap = cargo_before
    n_loaded, n_delta, n_cap = cargo_now
    if n_cap != b_cap or n_loaded != b_loaded:
        return False
    return n_delta > b_delta


def _find_warehouse_occupied_slot(image):
    """Find first occupied `(row, col, Button)` in the private warehouse right-hand 4x5 grid."""
    x0, y0, dx, dy, w, h, cols, rows = WAREHOUSE_GRID
    for row in range(rows):
        for col in range(cols):
            x, y = x0 + dx * col, y0 + dy * row
            if float(image[y:y + h, x:x + w].std()) < 22.0:
                continue
            btn = Button(area=(x, y, x + w, y + h), color=(0, 0, 0),
                         button=(x + 12, y + 12, x + w - 12, y + h - 12),
                         name=f'TRADE_WAREHOUSE_ITEM_{row}_{col}')
            return row, col, btn
    return None


class ResonanceTrade(ResonanceMapNav):
    """Exchange trade controller for buying, selling, restocking, and negotiating."""

    def _compute_fatigue(self, image, update_known_max=True):
        """Run one OCR read on the fatigue bar image."""
        if image is None:
            return None
        known_max = getattr(self, '_last_max_fatigue', None)
        fatigue = parse_fatigue_text(FATIGUE_OCR.ocr(image), known_max=known_max)
        if fatigue is not None and update_known_max:
            self._last_max_fatigue = fatigue[1]
        return fatigue

    @cached_on_screenshot
    def _fatigue_in_frame(self):
        return self._compute_fatigue(self.device.image, update_known_max=True)

    def read_fatigue(self, image=None):
        """Read (current, capacity) fatigue from the top bar."""
        if image is None and isinstance(self.device, DeviceBase):
            return self._fatigue_in_frame
        return self._compute_fatigue(
            self.device.image if image is None else image,
            update_known_max=(image is None),
        )

    def observe_trade_fatigue(self, image):
        try:
            return self.read_fatigue(image=image)
        except Exception as exc:
            logger.warning('跑商疲劳观测失败: %s', exc)
            return None

    def _compute_cargo(self, image):
        """Run one OCR read on the cargo indicator image."""
        if image is None or not hasattr(image, 'shape'):
            return None
        cargo_crop = image[CARGO_AREA[1]:CARGO_AREA[3], CARGO_AREA[0]:CARGO_AREA[2]]
        gray = cargo_crop.max(axis=2)
        rgb = np.stack((gray, gray, gray), axis=2)
        raw = CARGO_OCR.ocr([rgb], direct_ocr=True)
        if isinstance(raw, list):
            raw = raw[0] if raw else ''
        known_max = getattr(self, '_last_max_cargo', None)
        cargo = parse_cargo_text(raw, known_max=known_max)
        if cargo is not None and cargo[2] > 0:
            self._last_max_cargo = cargo[2]
            loaded, delta, cap = cargo
            if image.ndim >= 2 and image.shape[0] >= 720 and image.shape[1] >= 1280:
                if delta > 0 and loaded > 0 and delta <= loaded:
                    if (assets.TRADE_SELL_CHECK.match(image, offset=OFFSET)
                            and not assets.TRADE_BUY_CHECK.match(image, offset=OFFSET)):
                        logger.info('卖出页货舱符号纠偏: %s -> (%d, %d, %d)', raw, loaded, -delta, cap)
                        cargo = (loaded, -delta, cap)
                elif delta < 0 and loaded >= 0 and (loaded - delta) <= cap:
                    if (assets.TRADE_BUY_CHECK.match(image, offset=OFFSET)
                            and not assets.TRADE_SELL_CHECK.match(image, offset=OFFSET)):
                        logger.info('买入页货舱符号纠偏: %s -> (%d, %d, %d)', raw, loaded, -delta, cap)
                        cargo = (loaded, -delta, cap)
        return cargo

    @cached_on_screenshot
    def _cargo_in_frame(self):
        return self._compute_cargo(self.device.image)

    def read_cargo(self):
        """Read (loaded, delta, capacity) from the cargo indicator using smooth max-channel."""
        if isinstance(self.device, DeviceBase):
            return self._cargo_in_frame
        return self._compute_cargo(self.device.image)

    def cargo_remaining(self):
        """Return remaining cargo slots on the buy tab, or None if cargo OCR failed/invalid."""
        cargo = self.read_cargo()
        if not _is_valid_buy_cargo(cargo):
            return None
        loaded, delta, capacity = cargo
        return max(0, capacity - (loaded + delta))

    @cached_method_on_screenshot
    def read_sell_total(self):
        """Read post-tax sell total amount from the right panel, or None."""
        crop = self.device.image[SELL_TOTAL_AREA[1]:SELL_TOTAL_AREA[3], SELL_TOTAL_AREA[0]:SELL_TOTAL_AREA[2]]
        gray = crop.max(axis=2)
        rgb = np.stack((gray, gray, gray), axis=2)
        raw = SELL_TOTAL_OCR.ocr([rgb], direct_ocr=True)
        text = raw[0] if isinstance(raw, list) and raw else str(raw or '')
        digits = ''.join(ch for ch in str(text) if ch.isdigit())
        return int(digits) if digits else None

    @cached_method_on_screenshot
    def read_bargain_pct(self):
        """Read current bargain or raise percentage."""
        return parse_pct_text(BARGAIN_PCT_OCR.ocr(self.device.image))

    def count_bargain_pips(self):
        """Count remaining negotiation pips on the current frame."""
        return count_bargain_pips_in_image(self.device.image)

    def has_sell_cargo(self):
        """Check whether the sell list contains at least one stocked item."""
        strip = self.device.image[LEFT_BAR_Y[0]:LEFT_BAR_Y[1], LEFT_BAR_X[0]:LEFT_BAR_X[1]].astype(np.int16)
        r, g, b = strip[:, :, 0], strip[:, :, 1], strip[:, :, 2]
        yellow = (r > 180) & (g > 140) & (b < 80)
        return int(yellow.sum()) > 200

    @cached_method_on_screenshot(copy=True)
    def visible_buy_cards(self):
        """Return [(normalized_name, click_button, y0, y1), ...] for stocked cards."""
        runs = find_cyan_card_runs(self.device.image)
        if not runs:
            return []
        crops = [self.device.image[y0 + 6:y0 + 40, 624:848] for y0, _ in runs]
        names = GOODS_NAME_OCR.ocr(crops, direct_ocr=True)
        if isinstance(names, str):
            names = [names]
        return [
            (name, _make_card_button(name, y0, y1), y0, y1)
            for (y0, y1), raw_name in zip(runs, names)
            for name in (normalize_name(raw_name),) if name
        ]

    def open_city_exchange(self, city_name=None):
        """Open the exchange hub from the city map screen."""
        retry = Timer(2)
        for _ in self.loop(skip_first=False, timeout=15):
            if self.ui_page_appear(page_resonance_trade_hub, offset=OFFSET):
                self.ui_current = page_resonance_trade_hub
                return
            if self.ui_page_appear(page_resonance_city, offset=OFFSET):
                score, btn = assets.TEMPLATE_CITY_EXCHANGE.match_result(self.device.image)
                if score > 0.80 and retry.reached():
                    self.device.click(btn)
                    retry.reset()
        raise GameStuckError('Resonance city exchange icon did not open the exchange hub')

    def enter_exchange(self, target_page=page_resonance_trade_sell, city_name=None):
        """Navigate from any recognized screen to the buy or sell exchange page."""
        current = self.ui_get_current_page(skip_first_screenshot=False)
        if current in (page_resonance_trade_hub, page_resonance_trade_buy, page_resonance_trade_sell,
                       page_resonance_trade_warehouse):
            self.ui_ensure(target_page, skip_first_screenshot=True)
            return

        resolved_city = canonical_city_name(city_name)
        if not resolved_city:
            get_current_city = getattr(self, 'get_current_city', None)
            if get_current_city is not None:
                resolved_city = canonical_city_name(get_current_city())

        if resolved_city == '贡露城':
            self.ui_ensure(page_resonance_city, skip_first_screenshot=True)
            retry = Timer(2)
            for _ in self.loop(skip_first=True, timeout=15):
                if self.ui_page_appear(page_resonance_trade_hub, offset=OFFSET):
                    self.ui_current = page_resonance_trade_hub
                    break
                if self.appear(assets.CITY_CHECK, offset=OFFSET) and retry.reached():
                    self.device.click(GRONRU_CITY_EXCHANGE)
                    retry.reset()
            else:
                raise GameStuckError('Resonance Gronru city exchange marker did not open the exchange hub')
        elif resolved_city:
            self.open_current_city_exchange()
        elif current is page_resonance_city:
            self.open_city_exchange(city_name=city_name)
        else:
            self.open_current_city_exchange()
        self.ui_ensure(target_page, skip_first_screenshot=True)

    def ensure_max_mode(self, page):
        """Ensure the '最大' quantity radio button is selected on the trade page."""
        self.interval_clear(assets.TRADE_MODE_MAX)
        for _ in self.loop(timeout=10):
            if self.ui_page_appear(page, offset=OFFSET):
                dot = self.device.image[MODE_MAX_DOT[1]:MODE_MAX_DOT[3], MODE_MAX_DOT[0]:MODE_MAX_DOT[2]]
                if int((dot.mean(axis=2) > 180).sum()) > 80:
                    return
                self.appear_then_click(assets.TRADE_MODE_MAX, offset=OFFSET, interval=2)
                continue
            if self.handle_trade_report() or self.handle_trade_modal():
                continue
        raise GameStuckError('Resonance trade max mode could not be enabled')

    def _open_restock_modal(self):
        """Open the restock confirmation dialog via 使用道具 -> 进货采买书."""
        self.interval_clear((assets.TRADE_USE_ITEM, assets.TRADE_ITEM_RESTOCK_USE))
        for _ in self.loop(timeout=12):
            if self.appear(assets.TRADE_RESTOCK_MODAL, offset=OFFSET) and self.appear(assets.TRADE_RESTOCK_CONFIRM, offset=OFFSET):
                return
            if self.appear(assets.TRADE_ITEMS_MODAL, offset=OFFSET):
                self.appear_then_click(assets.TRADE_ITEM_RESTOCK_USE, offset=OFFSET, interval=2)
                continue
            self.appear_then_click(assets.TRADE_USE_ITEM, offset=OFFSET, interval=2)
        raise GameStuckError('Resonance restock modal did not open')

    def _dismiss_restock_overlays(self):
        """Close any remaining restock or use-item modal back to page_resonance_trade_buy."""
        self.interval_clear((assets.TRADE_RESTOCK_CANCEL, assets.TRADE_ITEMS_MODAL))
        for _ in self.loop(timeout=10):
            if self.ui_page_appear(page_resonance_trade_buy, offset=OFFSET):
                return
            if self.handle_trade_modal():
                continue
        raise GameStuckError('Resonance trade buy page did not resume after restock')

    def _adjust_restock_quantity(self, want, reserve_books=0, min_required=None):
        """Adjust quantity in the open restock modal and confirm, returning books used."""
        reserve = max(0, int(reserve_books or 0))
        needed = max(int(want), int(min_required or 0))
        self.interval_clear((assets.TRADE_RESTOCK_MAX, assets.TRADE_RESTOCK_PLUS, assets.TRADE_RESTOCK_MINUS, assets.TRADE_RESTOCK_CONFIRM))
        for _ in self.loop(timeout=15):
            if self.appear(assets.TRADE_RESTOCK_MODAL, offset=OFFSET) and self.appear(assets.TRADE_RESTOCK_CONFIRM, offset=OFFSET):
                owned = parse_restock_owned_text(RESTOCK_OWN_OCR.ocr(self.device.image))
                if owned == 0:
                    self._last_restock_owned = 0
                    logger.warning('Resonance trade has 0 restock books left')
                    self._dismiss_restock_overlays()
                    return 0
                if owned is not None:
                    spendable = max(0, owned - reserve)
                    if spendable < needed:
                        self._last_restock_owned = owned
                        if reserve > 0 and owned <= reserve:
                            logger.info('进货书库存 %d <= 保底阈值 %d，本次不使用进货书', owned, reserve)
                        elif reserve > 0:
                            logger.info(
                                '进货书库存 %d 扣除保底 %d 后可用仅 %d < 本次需求 %d，不用进货书',
                                owned, reserve, spendable, needed,
                            )
                        else:
                            logger.info('进货书库存 %d < 路线需求 %d，本次不使用进货书', owned, needed)
                        self._dismiss_restock_overlays()
                        return 0
                frac = parse_fraction_text(RESTOCK_QTY_OCR.ocr(self.device.image))
                if frac is None:
                    continue
                cur, max_qty = frac
                cap = min(want, max_qty, owned) if owned is not None else min(want, max_qty)
                if cap <= 0:
                    if owned is not None:
                        self._last_restock_owned = owned
                    self._dismiss_restock_overlays()
                    return 0
                if cur == cap:
                    self.device.click(assets.TRADE_RESTOCK_CONFIRM)
                    if self.wait_until_disappear(assets.TRADE_RESTOCK_MODAL, offset=OFFSET, timeout=8):
                        if owned is not None:
                            self._last_restock_owned = max(0, owned - cap)
                        self._dismiss_restock_overlays()
                        return cap
                    raise GameStuckError('Resonance restock modal did not close after confirm')
                if cur < cap and cap == max_qty:
                    self.appear_then_click(assets.TRADE_RESTOCK_MAX, offset=OFFSET, interval=1.5)
                elif cur < cap:
                    self.appear_then_click(assets.TRADE_RESTOCK_PLUS, offset=OFFSET, interval=0.8)
                else:
                    self.appear_then_click(assets.TRADE_RESTOCK_MINUS, offset=OFFSET, interval=0.8)
        raise GameStuckError('Resonance restock quantity adjustment timed out')

    def _on_restock_used(self):
        """Hook called after each confirmed restock batch."""

    def use_restock_books(self, count, reserve_books=0, min_required=None):
        """Use up to `count` restock books in batches of at most 10, respecting reserve and whole-route need."""
        remaining = max(0, int(count))
        total_needed = max(remaining, int(min_required or 0))
        used_total = 0
        for _ in range(10):
            if remaining <= 0:
                return used_total
            self._open_restock_modal()
            batch_want = min(remaining, 10)
            adj_kwargs = {}
            if reserve_books:
                adj_kwargs['reserve_books'] = int(reserve_books)
            if used_total == 0 and total_needed > batch_want:
                adj_kwargs['min_required'] = total_needed
            used = self._adjust_restock_quantity(batch_want, **adj_kwargs)
            if used <= 0:
                return used_total
            used_total += used
            self._last_restock_used = getattr(self, '_last_restock_used', 0) + used
            self._on_restock_used()
            remaining -= used
        return used_total

    def _dismiss_fatigue_modal(self, page_check):
        """Close an unexpected FATIGUE POINT recovery modal back to the trade page."""
        self.interval_clear(assets.OP_BACK)
        for _ in self.loop(timeout=8):
            if self.appear(page_check, offset=OFFSET):
                return
            if self.appear(assets.FATIGUE_MODAL_CHECK, offset=OFFSET):
                self.appear_then_click(assets.OP_BACK, offset=OFFSET, interval=1.5)
        raise GameStuckError('Resonance fatigue modal did not close back to trade page')

    def _wait_negotiate_settle(self, page_check, pips_before, pct_before):
        """Wait for bargain/raise animation to finish; return False if fatigue modal popped."""
        for _ in self.loop(timeout=10):
            if self.appear(assets.FATIGUE_MODAL_CHECK, offset=OFFSET):
                logger.info('Resonance negotiation triggered fatigue recovery modal, stopping')
                self._dismiss_fatigue_modal(page_check)
                return False
            if self.appear(page_check, offset=OFFSET):
                pips_now = self.count_bargain_pips()
                pct_now = self.read_bargain_pct()
                if pips_now < pips_before or (pct_now is not None and pct_before is not None and pct_now > pct_before):
                    return True
        logger.warning('Resonance negotiation state did not visibly change before timeout')
        return True

    def negotiate(self, is_buy, target_pct, max_fatigue_ratio=0.95, reserve_fatigue=0):
        """Click bargain or raise until target_pct, pips exhausted, or reserved fatigue cap reached."""
        self._last_negotiate_fatigue = None
        if target_pct <= 0:
            return
        page_check = assets.TRADE_BUY_CHECK if is_buy else assets.TRADE_SELL_CHECK
        btn = assets.TRADE_BARGAIN if is_buy else assets.TRADE_RAISE
        start_f, clicked = None, False
        for _ in range(10):
            if not self.wait_until_appear(page_check, offset=OFFSET, timeout=8):
                raise GameStuckError('Resonance trade page lost during negotiation')
            pct = self.read_bargain_pct()
            if (pct is not None and pct >= target_pct) or self.count_bargain_pips() <= 0:
                break
            pips = self.count_bargain_pips()
            fatigue = self.read_fatigue()
            if fatigue is None:
                self.device.screenshot()
                fatigue = self.read_fatigue()
            if fatigue is None:
                logger.info('Resonance negotiation stopped because live fatigue could not be read')
                break
            if start_f is None:
                start_f = fatigue[0]
            cap = fatigue[1] - int(reserve_fatigue) if reserve_fatigue > 0 else int(fatigue[1] * max_fatigue_ratio)
            cap = min(cap, fatigue[1])
            if fatigue[0] + NEG_CLICK_MAX_FATIGUE > cap:
                logger.info(
                    'Resonance negotiation stopped by fatigue cap: %d/%d (reserve=%d, cap=%d)',
                    fatigue[0], fatigue[1], int(reserve_fatigue), cap,
                )
                break
            if self.appear(btn, offset=OFFSET):
                self.device.click(btn)
                clicked = True
                if not self._wait_negotiate_settle(page_check, pips, pct):
                    break
            else:
                break
        if clicked and start_f is not None:
            end_f = self.read_fatigue()
            if end_f is not None and end_f[0] > start_f:
                self._last_negotiate_fatigue = end_f[0] - start_f

    def _confirm_and_dismiss_report(
        self, page_check, confirm_btn, report_btn, reconfirm_guard=None, max_confirm_clicks=None
    ):
        """Click buy/sell confirm, wait for settlement report, and dismiss it."""
        self.interval_clear((confirm_btn, report_btn))
        report_similarity = 0.82
        confirm_clicks = 0
        confirm_timer = Timer(2)
        for frame_index, _ in enumerate(self.loop(timeout=15)):
            if self.appear(report_btn, offset=OFFSET, similarity=report_similarity):
                break
            if confirm_clicks == 0:
                if reconfirm_guard is None:
                    if self.appear(page_check, offset=OFFSET) and self.appear(confirm_btn, offset=OFFSET):
                        self.device.click(confirm_btn)
                        confirm_clicks += 1
                        confirm_timer.reset()
                        continue
                else:
                    verdict = reconfirm_guard(reuse_approved=(frame_index == 0))
                    if verdict == 'report':
                        break
                    if verdict == 'allow':
                        self.device.click(confirm_btn)  # alas-lint: allow - guarded by reconfirm_guard() verifying page, cancel, confirm, batch, and profit
                        confirm_clicks += 1
                        confirm_timer.reset()
                        continue
                    if isinstance(verdict, tuple) and verdict[0] == 'abort':
                        return verdict
                    continue
            elif confirm_timer.reached():
                if reconfirm_guard is None:
                    if self.appear(page_check, offset=OFFSET) and self.appear(confirm_btn, offset=OFFSET):
                        self.device.click(confirm_btn)
                        confirm_clicks += 1
                        confirm_timer.reset()
                        continue
                elif max_confirm_clicks is not None and confirm_clicks >= max_confirm_clicks:
                    confirm_timer.reset()
                    continue
                else:
                    self.device.screenshot()
                    if self.appear(report_btn, offset=OFFSET, similarity=report_similarity):
                        break
                    verdict = reconfirm_guard(reuse_approved=False)
                    if verdict == 'report':
                        break
                    if verdict == 'allow':
                        self.device.click(confirm_btn)  # alas-lint: allow - guarded by reconfirm_guard() verifying page, cancel, confirm, batch, and profit on a fresh frame
                        confirm_clicks += 1
                        confirm_timer.reset()
                        continue
                    if isinstance(verdict, tuple) and verdict[0] == 'abort':
                        return verdict
                    confirm_timer.reset()
                    continue
        else:
            raise GameStuckError('Resonance trade settlement report did not appear')

        for _ in self.loop(timeout=12):
            if self.appear(report_btn, offset=OFFSET, similarity=report_similarity):
                self.appear_then_click(report_btn, offset=OFFSET, similarity=report_similarity, interval=2)
                continue
            if self.appear(page_check, offset=OFFSET):
                return True
            if self.appear(assets.TRADE_HUB_CHECK, offset=OFFSET):
                self.ui_current = page_resonance_trade_hub
                return True
            if self.handle_reward_popup():
                continue
        raise GameStuckError('Resonance trade settlement report did not close')

    def _cancel_staged_sell(self, timeout=4):
        """Cancel staged sell selection and verify a fresh restageable sell screen."""
        self.interval_clear(assets.TRADE_CANCEL_ALL)
        if self.appear_then_click(assets.TRADE_CANCEL_ALL, offset=OFFSET, interval=2):
            if not self.wait_until_disappear(assets.TRADE_CANCEL_ALL, offset=OFFSET, timeout=timeout, settle=2):
                return False
            self.device.screenshot()
            if self.appear(assets.TRADE_CANCEL_ALL, offset=OFFSET):
                return False
            return bool(
                self.appear(assets.TRADE_SELL_CHECK, offset=OFFSET)
                and self.appear(assets.TRADE_SELL_ALL, offset=OFFSET)
            )
        return False

    def _abort_sell_attempt(self, base_check, status, previous_abort=None, **extra):
        """Record an aborted sell attempt without clearing the caller's trade leg."""
        abort = dict(base_check or {}, status=status, allow_confirm=False)
        if previous_abort is not None and 'previous_abort' not in abort:
            abort['previous_abort'] = previous_abort
        abort.update(extra)
        self._last_sell_profit_check = abort
        self._last_sell_aborted = abort
        return False

    def _read_sell_profit_raw(self, image):
        """Read staged sell profit from `image` (overridden by subclasses with module-level patch targets)."""
        return read_sell_profit(image)

    def _read_sell_profit(self, image=_UNSET, use_cache=False):
        """Read staged sell profit from `image` (or current frame), optionally reusing same-frame cache."""
        target = self.device.image if image is _UNSET else image
        if use_cache and target is not None:
            cached = getattr(self, '_last_sell_profit_read', None)
            if cached is not None and cached[0] is target:
                return cached[1]
        val = self._read_sell_profit_raw(target)
        self._last_sell_profit_read = (target, val)
        return val

    def _sell_page_occluded(self):
        """Return True when a modal or popup occludes the exchange sell screen."""
        return bool(
            self.appear(assets.TRADE_BUY_REPORT, offset=OFFSET, similarity=0.82)
            or self.appear(assets.TRADE_RESTOCK_MODAL, offset=OFFSET)
            or self.appear(assets.TRADE_ITEMS_MODAL, offset=OFFSET)
            or self.appear(assets.FATIGUE_MODAL_CHECK, offset=OFFSET)
            or self.appear(assets.FATIGUE_CONFIRM_MODAL, offset=OFFSET)
            or self.appear(assets.PRESTIGE_MODAL_CHECK, offset=OFFSET)
            or self.appear(assets.LOGIN_REWARD, offset=OFFSET)
            or self.appear(assets.NETWORK_RECONNECT_MODAL, offset=(10, 10))
            or self.appear(assets.NETWORK_RECONNECT_MODAL_WIDE, offset=(10, 10))
            or self.appear(assets.SERVER_RETRY_MODAL, offset=(10, 10))
            or self.appear(assets.LOGIN_UPDATE_MODAL, offset=(20, 20))
        )

    def _is_confirmed_local_unsellable_only(self, cargo=None):
        """Return True only when an unoccluded sell page shows valid unstaged cargo and solely unsellable cards."""
        if self.device.image is None or self._sell_page_occluded():
            return False
        if not (self.appear(assets.TRADE_SELL_CHECK, offset=OFFSET)
                and self.appear(assets.TRADE_SELL_ALL, offset=OFFSET)):
            return False
        if self.appear(assets.TRADE_CANCEL_ALL, offset=OFFSET):
            return False
        if cargo is None:
            cargo = self.read_cargo()
        if not (cargo is not None and cargo[2] > 0 and cargo[0] > 0 and cargo[1] == 0):
            return False
        return has_only_unsellable_sell_cards(self.device.image)

    def _build_sell_reconfirm_check(self, image):
        """Capture baseline batch and profit for retry-confirm verification when no caravan pre-check ran."""
        ctx = getattr(self, '_pending_sell_profit_ctx', None)
        rate = (ctx.get('currency_rate', 1) or 1) if isinstance(ctx, dict) else 1
        raw_profit = self._read_sell_profit(image, use_cache=True)
        self._last_sell_profit_read = None
        return {
            'cargo': self.read_cargo(),
            'raw_profit': raw_profit,
            'profit': _scale_sell_profit(raw_profit, rate),
            'currency_rate': rate,
        }

    def _verify_sell_reconfirm(self, check, approve=None, approved_image=None, reuse_approved=False):
        """Verify report, page, cargo batch, profit, and approval before clicking sell confirm."""
        if self.appear(assets.TRADE_SELL_REPORT, offset=OFFSET, similarity=0.82):
            return 'report'
        if (self.device.image is None
                or self._sell_page_occluded()
                or not (self.appear(assets.TRADE_SELL_CHECK, offset=OFFSET)
                        and self.appear(assets.TRADE_CANCEL_ALL, offset=OFFSET)
                        and self.appear(assets.TRADE_SELL_CONFIRM, offset=OFFSET))):
            return 'wait'
        cargo_before = check.get('cargo')
        if not is_valid_sell_cargo(cargo_before):
            return ('abort', 'reconfirm_cargo_unverified', {'reconfirm_cargo': cargo_before})
        if reuse_approved and approved_image is not None and self.device.image is approved_image:
            if approve is not None and check.get('profit') is None:
                return (
                    'abort', 'reconfirm_profit_unverified',
                    {
                        'reconfirm_cargo': cargo_before,
                        'reconfirm_raw_profit': check.get('raw_profit'),
                        'reconfirm_profit': check.get('profit'),
                    },
                )
            return 'allow'
        cargo_now = self.read_cargo()
        if not is_valid_sell_cargo(cargo_now):
            return ('abort', 'reconfirm_cargo_unverified', {'reconfirm_cargo': cargo_now})
        if cargo_now != cargo_before:
            return ('abort', 'reconfirm_batch_changed', {'reconfirm_cargo': cargo_now})
        rate = check.get('currency_rate', 1) or 1
        self._last_sell_profit_read = None
        try:
            raw_now = self._read_sell_profit(self.device.image, use_cache=False)
            profit_now = _scale_sell_profit(raw_now, rate)
            approved_profit = check.get('profit')
            if approved_profit is None or profit_now is None:
                return (
                    'abort', 'reconfirm_profit_unverified',
                    {
                        'reconfirm_cargo': cargo_now,
                        'reconfirm_raw_profit': raw_now,
                        'reconfirm_profit': profit_now,
                    },
                )
            if profit_now != approved_profit:
                return (
                    'abort', 'reconfirm_profit_changed',
                    {
                        'reconfirm_cargo': cargo_now,
                        'reconfirm_raw_profit': raw_now,
                        'reconfirm_profit': profit_now,
                    },
                )
            if approve is not None and not approve(self.device.image):
                return (
                    'abort', 'reconfirm_approve_rejected',
                    {'reconfirm_cargo': cargo_now, 'reconfirm_profit': profit_now},
                )
            return 'allow'
        finally:
            self._last_sell_profit_read = None

    def _stage_sell_all(self, attempt, previous_abort, previous_abort_check):
        """Stage all sellable cargo on the exchange sell tab; return True to proceed or False to stop."""
        self.interval_clear(assets.TRADE_SELL_ALL)
        ctx = getattr(self, '_pending_sell_profit_ctx', None)
        strict_empty = (previous_abort is not None) or (isinstance(ctx, dict) and bool(ctx.get('has_pending_leg')))
        stage_clicks = 0
        empty_streak = 0
        residual_cleared = False
        for _ in self.loop(timeout=12):
            if self.appear(assets.TRADE_CANCEL_ALL, offset=OFFSET):
                if stage_clicks == 0:
                    if attempt > 0 or residual_cleared:
                        logger.warning('Resonance sell re-entry kept residual selection, aborting sell')
                        return self._abort_sell_attempt(previous_abort_check, 'residual_selection', previous_abort)
                    logger.warning('Resonance sell page opened with residual selection, cancelling before staging')
                    if not self._cancel_staged_sell(timeout=4):
                        logger.warning('Resonance sell residual selection cancel unverified, aborting sell')
                        return self._abort_sell_attempt(
                            previous_abort_check, 'residual_selection', previous_abort, cancel_verified=False,
                        )
                    residual_cleared = True
                    self.interval_clear(assets.TRADE_SELL_ALL)
                    continue
                return True
            if self.appear(assets.TRADE_SELL_CHECK, offset=OFFSET):
                if stage_clicks == 0 and not self.has_sell_cargo():
                    empty_streak += 1
                    if empty_streak < 2:
                        continue
                    if not strict_empty:
                        logger.info('Resonance sell cargo is empty, skipping sell')
                        return False
                    cargo = self.read_cargo()
                    if cargo is not None and cargo[2] > 0 and cargo[0] == 0 and cargo[1] == 0:
                        self._last_sell_aborted = None
                        logger.info('Resonance sell cargo is empty, skipping sell')
                        return False
                    if empty_streak < 3:
                        continue
                    logger.warning(
                        'Resonance sell list unloaded/unknown (cargo=%s), preserving trade leg', cargo,
                    )
                    return self._abort_sell_attempt(
                        previous_abort_check, 'sell_cargo_unknown', previous_abort, cargo=cargo,
                    )
                if self.has_sell_cargo():
                    empty_streak = 0
                if stage_clicks >= 2 and self.appear(assets.TRADE_SELL_ALL, offset=OFFSET):
                    if previous_abort is not None:
                        logger.warning('Resonance sell restage failed after %s, preserving trade leg', previous_abort)
                        return self._abort_sell_attempt(previous_abort_check, 'restage_failed', previous_abort)
                    if strict_empty:
                        cargo = self.read_cargo()
                        if (not self.has_sell_cargo()
                                and cargo is not None and cargo[2] > 0 and cargo[0] == 0 and cargo[1] == 0):
                            self._last_sell_aborted = None
                            logger.info('Resonance sell cargo is empty, skipping sell')
                            return False
                        if self._is_confirmed_local_unsellable_only(cargo=cargo):
                            self._last_sell_aborted = None
                            logger.info('货舱中仅剩已确认本地不可卖货物，跳过卖出')
                            return False
                        logger.warning(
                            'Resonance sell staging unverified after %d clicks (cargo=%s), preserving trade leg',
                            stage_clicks, cargo,
                        )
                        return self._abort_sell_attempt(
                            previous_abort_check, 'stage_sell_unverified', previous_abort, cargo=cargo,
                        )
                    logger.info('货舱中仅剩本地不可卖货物，跳过卖出')
                    return False
                if self.appear_then_click(assets.TRADE_SELL_ALL, offset=OFFSET, interval=2):
                    stage_clicks += 1
        if previous_abort is not None:
            logger.warning('Resonance sell restage timed out after %s, preserving trade leg', previous_abort)
            return self._abort_sell_attempt(previous_abort_check, 'restage_timeout', previous_abort)
        raise GameStuckError('Resonance sell_all did not stage cargo')

    def _should_raise_sell(self, min_raise_total=300000, min_raise_ratio=0.2):
        """Skip price raising when staged cargo value or lot count is too small to justify fatigue."""
        total = self.read_sell_total()
        if total is not None:
            if total < min_raise_total:
                logger.info('卖出总价 %d 低于阈值 %d，跳过抬价以节省疲劳', total, min_raise_total)
                return False
            return True
        cargo = self.read_cargo()
        if cargo is not None and abs(cargo[1]) < max(50, int(cargo[2] * min_raise_ratio)):
            logger.info('卖出货量过小 (%d/%d)，跳过抬价以节省疲劳', abs(cargo[1]), cargo[2])
            return False
        return True

    def _prepare_sell_profit_before_confirm(self):
        """Hook called after sell approval and before confirming to read/verify staged profit."""
        return None

    def sell_all(self, raise_target=0, max_fatigue_ratio=1.0, min_raise_total=300000, approve=None):
        """Enter exchange sell tab, stage all cargo, optionally raise price, and sell."""
        self._last_sell_image = None
        self._last_sell_profit_check = None
        self._last_sell_approval_snapshot = None
        self._last_sell_aborted = None
        self._last_sell_profit_read = None
        negotiated = False
        previous_abort = None
        previous_abort_check = None

        for attempt in range(2):
            self.enter_exchange(page_resonance_trade_sell)
            self.ensure_max_mode(page_resonance_trade_sell)
            if not self._stage_sell_all(attempt, previous_abort, previous_abort_check):
                return False

            stable = self.wait_until_still(SELL_SUMMARY_AREA, timeout=2.5, threshold=0.25, skip_first_screenshot=False)
            if not negotiated and raise_target > 0 and self._should_raise_sell(min_raise_total=min_raise_total):
                self.negotiate(is_buy=False, target_pct=raise_target, max_fatigue_ratio=max_fatigue_ratio)
                stable = self.wait_until_still(SELL_SUMMARY_AREA, timeout=2.0, threshold=0.25, skip_first_screenshot=False)
                negotiated = True
            self._last_sell_profit_read = None
            approved_by_callback_image = self.device.image
            if approve is not None and (not stable or not approve(approved_by_callback_image)):
                self._last_sell_profit_read = None
                self._cancel_staged_sell(timeout=4)
                return False
            self._last_sell_image = self.device.image
            check = self._prepare_sell_profit_before_confirm()
            if isinstance(check, dict) and check.get('allow_confirm') is False:
                self._last_sell_profit_read = None
                if self.appear(assets.TRADE_SELL_CHECK, offset=OFFSET) and self.appear(assets.TRADE_CANCEL_ALL, offset=OFFSET):
                    if not self._cancel_staged_sell(timeout=4):
                        logger.warning(
                            'Resonance sell cancel unverified after %s, refusing retry',
                            check.get('status') or 'unverified',
                        )
                        return self._abort_sell_attempt(
                            check, 'cancel_unverified', previous_abort=check.get('status'),
                        )
                if attempt == 0:
                    previous_abort = check.get('status')
                    previous_abort_check = check
                    logger.warning(
                        'Resonance sell pre-confirm verification aborted (%s), re-entering sell page to re-verify',
                        previous_abort or 'unverified',
                    )
                    continue
                logger.warning(
                    'Resonance sell pre-confirm verification aborted twice (%s), refusing confirm',
                    check.get('status') or 'unverified',
                )
                self._last_sell_profit_check = check
                self._last_sell_aborted = check
                return False
            if previous_abort is not None and isinstance(check, dict):
                check = dict(check, reverified=True, previous_abort=previous_abort)
            self._last_sell_profit_check = dict(check) if isinstance(check, dict) else check
            reconfirm_base = (
                check if isinstance(check, dict)
                else self._build_sell_reconfirm_check(self._last_sell_image)
            )
            snapshot = _freeze_sell_approval_snapshot(reconfirm_base)
            self._last_sell_approval_snapshot = snapshot
            approved_image = (
                self._last_sell_image
                if approve is None or self._last_sell_image is approved_by_callback_image
                else None
            )
            guard = lambda reuse_approved=False: self._verify_sell_reconfirm(
                snapshot, approve=approve, approved_image=approved_image, reuse_approved=reuse_approved,
            )
            confirm_res = self._confirm_and_dismiss_report(
                assets.TRADE_SELL_CHECK, assets.TRADE_SELL_CONFIRM, assets.TRADE_SELL_REPORT,
                reconfirm_guard=guard, max_confirm_clicks=3,
            )
            if isinstance(confirm_res, tuple) and confirm_res[0] == 'abort':
                reason = confirm_res[1]
                extra = confirm_res[2] if len(confirm_res) > 2 and isinstance(confirm_res[2], dict) else {}
                logger.warning('Resonance sell re-confirm aborted (%s), refusing confirm', reason)
                return self._abort_sell_attempt(snapshot, reason, **extra)
            return True

    def scroll_buy_list(self, direction):
        """Scroll the buy commodity list up (1) or down (-1); return True if content moved."""
        if self.appear(assets.TRADE_BUY_CHECK, offset=OFFSET):
            before = self.image_crop(GOODS_LIST)
            self.device.drag((680, 420), (680, 420 + direction * 260), segments=4, shake=(0, 0), point_random=(0, 0, 0, 0),
                             shake_random=(0, 0, 0, 0), hold_duration=0.15, name='TRADE_BUY_SCROLL')
            if self.wait_until_still(GOODS_LIST, timeout=8, threshold=2, skip_first_screenshot=False):
                return cv2.absdiff(before, self.image_crop(GOODS_LIST)).mean() >= 2
        raise GameStuckError('Resonance buy list did not settle after scrolling')

    def _buy_page_occluded(self):
        """Return True when a modal, report, or popup occludes the exchange buy screen."""
        if (self.appear(assets.TRADE_BUY_REPORT, offset=OFFSET, similarity=0.82)
                or self.appear(assets.TRADE_SELL_REPORT, offset=OFFSET, similarity=0.82)
                or self.appear(assets.TRADE_RESTOCK_MODAL, offset=OFFSET)
                or self.appear(assets.TRADE_ITEMS_MODAL, offset=OFFSET)
                or self.appear(assets.FATIGUE_MODAL_CHECK, offset=OFFSET)
                or self.appear(assets.FATIGUE_CONFIRM_MODAL, offset=OFFSET)
                or self.appear(assets.PRESTIGE_MODAL_CHECK, offset=OFFSET)
                or self.appear(assets.LOGIN_REWARD, offset=OFFSET)
                or self.appear(assets.NETWORK_RECONNECT_MODAL, offset=(10, 10))
                or self.appear(assets.NETWORK_RECONNECT_MODAL_WIDE, offset=(10, 10))
                or self.appear(assets.SERVER_RETRY_MODAL, offset=(10, 10))
                or self.appear(assets.LOGIN_UPDATE_MODAL, offset=(20, 20))):
            return True
        if self.appear(assets.ITEM_DETAIL_MODAL, offset=(10, 10), similarity=0.90):
            bar = self.device.image[168:171, 100:1180].astype(np.int16)
            if float(((bar[:, :, 2] > 160) & (bar[:, :, 2] - bar[:, :, 0] > 100)).mean()) >= 0.8:
                return True
        return False

    def _wait_card_stage_result(self, name, cargo_before, cancel_before=True, timeout=3):
        """
        Wait on fresh frames for a clicked buy card to visibly stage.

        Returns:
            str: `'staged'` when confirmed, `'not_staged'` when the same card,
            unchanged valid cargo, and unchanged cart state remained visible on
            an unoccluded buy page until timeout, or `'uncertain'` when readouts
            were incomplete, occluded, or ambiguous.
        """
        self._last_stage_delta = None
        valid_before = _is_valid_buy_cargo(cargo_before)
        loop_timeout = timeout if isinstance(timeout, Timer) else Timer(timeout, count=2)
        unchanged_frames = 0
        last_buy_frame = False
        last_visible = False
        last_cargo = None
        last_cancel = False

        for _ in self.loop(skip_first=False, timeout=loop_timeout):
            if self.appear(assets.TRADE_BUY_CHECK, offset=OFFSET) and not self._buy_page_occluded():
                cargo_now = self.read_cargo()
                cancel_now = self.appear(assets.TRADE_CANCEL_ALL, offset=OFFSET)
                if _cargo_staged_increased(cargo_before, cargo_now):
                    self._last_stage_delta = cargo_now[1] - cargo_before[1]
                    return 'staged'

                visible = any(match_buy_target(card_name, (name,)) for card_name, _, _, _ in self.visible_buy_cards())
                if not cancel_before and cancel_now and name:
                    if cargo_now is None:
                        self._last_stage_delta = None
                        return 'staged'
                    if _is_valid_buy_cargo(cargo_now):
                        if cargo_now[1] > 0 and not valid_before:
                            self._last_stage_delta = cargo_now[1]
                            return 'staged'
                        if not visible:
                            self._last_stage_delta = (
                                (cargo_now[1] - cargo_before[1])
                                if (valid_before and cargo_now[1] > cargo_before[1])
                                else None
                            )
                            return 'staged'

                cargo_unchanged = valid_before and cargo_now == cargo_before
                cancel_unchanged = cancel_now == cancel_before
                last_buy_frame = True
                last_cargo = cargo_now
                last_visible = visible
                last_cancel = cancel_now
                unchanged_frames = unchanged_frames + 1 if (visible and cargo_unchanged and cancel_unchanged) else 0
            else:
                unchanged_frames = 0
                last_buy_frame = False
                last_visible = False
                last_cargo = None
                last_cancel = False

        if (last_buy_frame and last_visible and valid_before and last_cargo == cargo_before
                and last_cancel == cancel_before and unchanged_frames >= 1):
            return 'not_staged'
        return 'uncertain'

    def _wait_card_staged(self, name, cargo_before, cancel_before=True, timeout=3):
        """Wait until clicking a buy card updates cargo or confirms disappearance."""
        return self._wait_card_stage_result(
            name, cargo_before, cancel_before=cancel_before, timeout=timeout,
        ) == 'staged'

    def _stage_card_with_retry(self, name, btn):
        """Click a target card and retry once only when confirmed not staged."""
        cargo_before = self.read_cargo()
        if getattr(self, '_last_buy_initial_cargo', None) is None and not getattr(self, '_last_buy_staged', None):
            self._last_buy_initial_cargo = cargo_before if _is_valid_buy_cargo(cargo_before) else False
        cancel_before = self.appear(assets.TRADE_CANCEL_ALL, offset=OFFSET)
        self.device.click(btn)  # alas-lint: allow - caller verified page_resonance_trade_buy and matched btn from visible_buy_cards()
        status = self._wait_card_stage_result(name, cargo_before, cancel_before=cancel_before)
        if status == 'not_staged':
            if self.device.image is None:
                return 'uncertain'
            if self.appear(assets.TRADE_BUY_CHECK, offset=OFFSET) and not self._buy_page_occluded():
                cargo_retry = self.read_cargo()
                if _cargo_staged_increased(cargo_before, cargo_retry):
                    self._last_stage_delta = cargo_retry[1] - cargo_before[1]
                    return 'staged'
                cancel_retry = self.appear(assets.TRADE_CANCEL_ALL, offset=OFFSET)
                if not _is_valid_buy_cargo(cargo_retry) or cargo_retry != cargo_before or cancel_retry != cancel_before:
                    return 'uncertain'
                retry_btn = next(
                    (card_btn for card_name, card_btn, _, _ in self.visible_buy_cards()
                     if match_buy_target(card_name, (name,)) is not None),
                    None,
                )
                if retry_btn is None:
                    return 'uncertain'
                self.device.click(retry_btn)  # alas-lint: allow - retry_btn re-matched from visible_buy_cards() after confirmed not_staged
                return self._wait_card_stage_result(name, cargo_retry, cancel_before=cancel_retry)
            return 'uncertain'
        return status

    def _stage_visible_targets(self, target_names, unresolved=None, staged=None):
        """Click visible stocked cards matching target_names until none remain in view."""
        if unresolved is None:
            unresolved = set()
        if staged is None:
            staged = set()
        for _ in range(16):
            pending = target_names - unresolved
            if not pending or self.cargo_remaining() == 0:
                return staged, unresolved
            if self.ui_page_appear(page_resonance_trade_buy, offset=OFFSET) and not self._buy_page_occluded():
                match = next(((tgt, btn) for card_name, btn, _, _ in self.visible_buy_cards()
                              for tgt in (match_buy_target(card_name, pending),) if tgt is not None), None)
                if match is None:
                    return staged, unresolved
                name, btn = match
                status = self._stage_card_with_retry(name, btn)
                if status == 'staged':
                    target_names.discard(name)
                    staged.add(name)
                    staged_lots = getattr(self, '_last_buy_staged_lots', None)
                    delta = getattr(self, '_last_stage_delta', None)
                    if isinstance(staged_lots, dict) and isinstance(delta, int) and delta > 0:
                        staged_lots[name] = delta
                else:
                    if status == 'uncertain':
                        logger.warning('Resonance buy card %s staging uncertain; keeping target without retry', name)
                    else:
                        logger.warning('Resonance buy card %s did not visibly stage after retry', name)
                    unresolved.add(name)
            else:
                return staged, unresolved
        return staged, unresolved

    def _observe_buy_unlock_status(self, city_products):
        """Record unlock state for visible buy cards into `_last_buy_unlock_updates`."""
        if not city_products or self.device.image is None:
            return
        updates = getattr(self, '_last_buy_unlock_updates', None)
        if updates is None:
            updates = {}
            self._last_buy_unlock_updates = updates
        updates.update(scan_visible_buy_lock_status(self.device.image, city_products=city_products))

    def _scan_all_buy_unlock_status(self, city_products):
        """Scroll buy list top-to-bottom to collect lock states before spending restock books."""
        if not city_products:
            return
        for _ in range(16):
            if not self.scroll_buy_list(1):
                break
        for _ in range(16):
            self._observe_buy_unlock_status(city_products)
            if not self.scroll_buy_list(-1):
                break

    def _select_buy_targets(self, target_names, city_products=None):
        """Scroll buy list top-to-bottom and stage all matching target_names."""
        self._last_buy_selection_ran = True
        staged, unresolved = set(), set()
        if not target_names:
            return staged, unresolved
        for _ in range(16):
            if not self.scroll_buy_list(1):
                break
        for _ in range(16):
            self._observe_buy_unlock_status(city_products)
            self._stage_visible_targets(target_names, unresolved=unresolved, staged=staged)
            if not (target_names - unresolved) or self.cargo_remaining() == 0:
                break
            if not self.scroll_buy_list(-1):
                break
        if isinstance(getattr(self, '_last_buy_staged', None), set):
            self._last_buy_staged.update(staged)
        if isinstance(getattr(self, '_last_buy_unconfirmed', None), set):
            self._last_buy_unconfirmed.update(unresolved)
        return staged, unresolved

    def buy_plan(self, plan_or_items, restock_books=None, bargain_target=0, max_fatigue_ratio=0.95,
                 reserve_fatigue=0, reserve_books=0, route_restock_books=None, measure_fatigue=False,
                 city_products=None, check_locked_targets=False):
        """Enter exchange buy tab, restock if needed, stage plan items, bargain, and buy."""
        full_names, tail_name = split_buy_targets(plan_or_items)
        planned_lots = {}
        available_lots = {}
        if isinstance(plan_or_items, dict):
            for item in plan_or_items.get('combinations', ()):
                if not isinstance(item, dict):
                    continue
                norm = normalize_name(item.get('name', ''))
                if not norm:
                    continue
                buy_lot = item.get('buy_lot')
                if isinstance(buy_lot, int) and not isinstance(buy_lot, bool) and buy_lot > 0:
                    planned_lots[norm] = planned_lots.get(norm, 0) + buy_lot
                    avail = item.get('available_lot', buy_lot)
                    if not (isinstance(avail, int) and not isinstance(avail, bool) and avail > 0):
                        avail = buy_lot
                    available_lots[norm] = available_lots.get(norm, 0) + avail
        if restock_books is None and isinstance(plan_or_items, dict):
            restock_books = plan_or_items.get('restock', 0)
        restock_books = restock_books or 0
        self._last_restock_used = 0
        self._last_restock_owned = None
        self._last_buy_cargo_full = False
        self._last_buy_cargo_full_early = False
        self._last_buy_unlock_updates = {}
        self._last_buy_staged = set()
        self._last_buy_staged_lots = {}
        self._last_buy_short_lots = {}
        self._last_buy_unknown_lots = set()
        self._last_buy_over_lots = {}
        self._last_buy_over_plan_lots = {}
        self._last_buy_unconfirmed = set()
        self._last_buy_missing = set()
        self._last_buy_partial = False
        self._last_buy_selection_ran = False
        self._last_buy_initial_cargo = None

        self.enter_exchange(page_resonance_trade_buy)
        self.ensure_max_mode(page_resonance_trade_buy)
        if measure_fatigue:
            self._last_buy_fatigue = self.observe_trade_fatigue(self.device.image)
        if self.cargo_remaining() == 0:
            self._last_buy_cargo_full = True
            logger.warning('货舱已满，跳过使用进货书与买货')
            return False
        if city_products:
            self._observe_buy_unlock_status(city_products)
            updates = self._last_buy_unlock_updates
            if restock_books > 0 and (check_locked_targets or any(v is False for v in updates.values())):
                self._scan_all_buy_unlock_status(city_products)
            planned_names = set(full_names) | ({tail_name} if tail_name else set())
            locked_hits = sorted(n for n in planned_names if updates.get(n) is False)
            if locked_hits:
                logger.info('检测到计划商品 %s 尚未解锁，取消本轮投书与买货以重新规划', ', '.join(locked_hits))
                return False
        if restock_books > 0:
            restock_kwargs = {}
            if reserve_books:
                restock_kwargs['reserve_books'] = int(reserve_books)
            if route_restock_books is not None:
                restock_kwargs['min_required'] = int(route_restock_books)
            self._last_restock_used = self.use_restock_books(restock_books, **restock_kwargs)
        full_pending = set(full_names)
        tail_pending = {tail_name} if tail_name else set()
        if city_products:
            self._select_buy_targets(full_pending, city_products=city_products)
            if tail_pending and self.cargo_remaining() != 0:
                self._select_buy_targets(tail_pending, city_products=city_products)
        else:
            self._select_buy_targets(full_pending)
            if tail_pending and self.cargo_remaining() != 0:
                self._select_buy_targets(tail_pending)
        if self._last_buy_selection_ran:
            self._last_buy_missing = (full_pending | tail_pending) - self._last_buy_unconfirmed
            self._last_buy_cargo_full_early = bool(self._last_buy_missing and self.cargo_remaining() == 0)
        if self.appear(assets.TRADE_CANCEL_ALL, offset=OFFSET):
            if self._last_buy_selection_ran:
                if not self._last_buy_staged and (self._last_buy_unconfirmed or self._last_buy_missing):
                    logger.warning(
                        'Resonance buy did not confirm any staged items (unconfirmed=%s, missing=%s)',
                        ', '.join(sorted(self._last_buy_unconfirmed)),
                        ', '.join(sorted(self._last_buy_missing)),
                    )
                    return False
                for name in self._last_buy_staged:
                    norm = normalize_name(name)
                    if norm not in planned_lots:
                        continue
                    planned_qty = planned_lots[norm]
                    avail_qty = available_lots.get(norm, planned_qty)
                    actual_qty = self._last_buy_staged_lots.get(name)
                    if actual_qty is None:
                        actual_qty = self._last_buy_staged_lots.get(norm)
                    if not isinstance(actual_qty, int) or isinstance(actual_qty, bool) or actual_qty <= 0:
                        self._last_buy_unknown_lots.add(norm)
                    elif avail_qty > 0 and actual_qty > avail_qty:
                        self._last_buy_over_lots[norm] = (actual_qty, avail_qty)
                    elif actual_qty < planned_qty:
                        self._last_buy_short_lots[norm] = (actual_qty, planned_qty)
                    elif actual_qty > planned_qty:
                        self._last_buy_over_plan_lots[norm] = (actual_qty, planned_qty)
                self._last_buy_cargo_full_early = bool(
                    (self._last_buy_missing or self._last_buy_short_lots) and self.cargo_remaining() == 0
                )
                self._last_buy_partial = bool(
                    self._last_buy_staged and (
                        self._last_buy_unconfirmed
                        or self._last_buy_missing
                        or self._last_buy_short_lots
                        or self._last_buy_unknown_lots
                        or self._last_buy_over_lots
                        or self._last_buy_over_plan_lots
                    )
                )
                if self._last_buy_partial:
                    logger.warning(
                        'Resonance buy partial cart (confirmed=%s, unconfirmed=%s, missing=%s, '
                        'short_lots=%s, unknown_lots=%s, over_lots=%s, over_plan_lots=%s, cargo_full_early=%s)',
                        ', '.join(sorted(self._last_buy_staged)),
                        ', '.join(sorted(self._last_buy_unconfirmed)),
                        ', '.join(sorted(self._last_buy_missing)),
                        self._last_buy_short_lots,
                        ', '.join(sorted(self._last_buy_unknown_lots)),
                        self._last_buy_over_lots,
                        self._last_buy_over_plan_lots,
                        self._last_buy_cargo_full_early,
                    )
            if bargain_target > 0:
                neg_kwargs = {'is_buy': True, 'target_pct': bargain_target, 'max_fatigue_ratio': max_fatigue_ratio}
                if reserve_fatigue > 0:
                    neg_kwargs['reserve_fatigue'] = int(reserve_fatigue)
                self.negotiate(**neg_kwargs)
            self._confirm_and_dismiss_report(assets.TRADE_BUY_CHECK, assets.TRADE_BUY_CONFIRM, assets.TRADE_BUY_REPORT)
            return True
        logger.warning('Resonance buy staged no items for plan')
        return False

    def _compute_warehouse_capacity(self, image):
        """Run one OCR read on the private warehouse capacity bar."""
        if image is None:
            return None
        raw = WAREHOUSE_CAP_OCR.ocr(image)
        if isinstance(raw, list):
            raw = raw[0] if raw else ''
        frac = parse_fraction_text(raw)
        if frac is None and re.match(r'^\s*0\s*/', str(raw or '')):
            return 0, 0
        return frac

    @cached_on_screenshot
    def _warehouse_capacity_in_frame(self):
        return self._compute_warehouse_capacity(self.device.image)

    def read_warehouse_capacity(self):
        """Read `(used, capacity)` from the private warehouse bottom bar, or None."""
        if isinstance(self.device, DeviceBase):
            return self._warehouse_capacity_in_frame
        return self._compute_warehouse_capacity(self.device.image)

    def ensure_warehouse_max_mode(self):
        """Ensure the right-hand private warehouse panel uses '最大' mode."""
        self.interval_clear(WAREHOUSE_MAX_BTN)
        x0, y0, x1, y1 = WAREHOUSE_MAX_DOT
        for _ in self.loop(timeout=6):
            if self.ui_page_appear(page_resonance_trade_warehouse, offset=OFFSET):
                if float(self.device.image[y0:y1, x0:x1].mean()) > 160.0:
                    return True
                if self.interval_is_reached(WAREHOUSE_MAX_BTN, interval=1.5):
                    self.device.click(WAREHOUSE_MAX_BTN)
                    self.interval_reset(WAREHOUSE_MAX_BTN)
        return False

    def open_trade_hub_page(self, entry_button, target_page, locked_label):
        """Open a trade-hub child page cleanly, skipping without clicking when locked."""
        if self.ui_page_appear(page_resonance_trade_hub):
            self.wait_until_still(
                (entry_button.area[0], entry_button.area[1], 1140, entry_button.area[3]),
                timeout=1.5, threshold=2, skip_first_screenshot=True,
            )
            if is_trade_hub_row_locked(self.device.image, entry_button):
                logger.info('当前车站%s尚未解锁，跳过', locked_label)
                return False
            self.interval_clear(entry_button)
            for _ in self.loop(skip_first=True, timeout=12):
                if self.ui_page_appear(target_page, offset=OFFSET):
                    self.ui_current = target_page
                    return True
                if self.ui_page_appear(page_resonance_trade_hub):
                    if is_trade_hub_row_locked(self.device.image, entry_button):
                        logger.info('当前车站%s尚未解锁，跳过', locked_label)
                        return False
                    if self.appear_then_click(entry_button, offset=OFFSET, interval=2):
                        continue
                if self.ui_additional():
                    continue
            raise GameStuckError(
                'Resonance trade hub entry %s did not open %s' % (entry_button.name, target_page.name)
            )
        self.ui_ensure(target_page, skip_first_screenshot=True)
        return True

    def withdraw_private_warehouse(self, city_name=None, max_clicks=20):
        """Move stocked goods from city private warehouse into train cargo; return move count."""
        if self.appear(assets.TRADE_WAREHOUSE_CHECK, offset=OFFSET):
            self.enter_exchange(page_resonance_trade_warehouse, city_name=city_name)
        else:
            self.enter_exchange(page_resonance_trade_hub, city_name=city_name)
            if not self.open_trade_hub_page(assets.TRADE_HUB_WAREHOUSE, page_resonance_trade_warehouse, '私人仓库'):
                return 0
        cap = self.read_warehouse_capacity()
        if cap is not None and cap[0] <= 0:
            return 0
        self.ensure_warehouse_max_mode()
        moved = 0
        px0, py0, px1, py1 = WAREHOUSE_PANE_AREA
        for _ in range(max_clicks):
            cap_before = self.read_warehouse_capacity()
            if cap_before is not None and cap_before[0] <= 0:
                break
            slot = _find_warehouse_occupied_slot(self.device.image)
            if slot is None:
                break
            before = self.device.image[py0:py1, px0:px1].copy()
            if self.ui_page_appear(page_resonance_trade_warehouse, offset=OFFSET):
                self.device.click(slot[2])
                self.wait_until_still(WAREHOUSE_PANE_AREA, timeout=1.5, skip_first_screenshot=False)
            else:
                break
            cap_after = self.read_warehouse_capacity()
            changed = (
                float(cv2.absdiff(before, self.device.image[py0:py1, px0:px1]).mean()) >= 1.5
                or (cap_before is not None and cap_after is not None and cap_after != cap_before)
            )
            if not changed:
                break
            moved += 1
        return moved
