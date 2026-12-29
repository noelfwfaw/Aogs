"""Fast offline parity, accounting, and decorator-pruning tests for cache benchmark."""

import ast
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np

from dev_tools import bench_cache_gains as bench
from module.config import server

REPO_ROOT = Path(__file__).resolve().parents[1]


def _method_decorator_names(rel_path: str, class_name: str, method_name: str) -> list[str]:
    source = (REPO_ROOT / rel_path).read_text(encoding='utf-8')
    tree = ast.parse(source, filename=rel_path)
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            for item in node.body:
                if isinstance(item, ast.FunctionDef) and item.name == method_name:
                    names = []
                    for dec in item.decorator_list:
                        if isinstance(dec, ast.Name):
                            names.append(dec.id)
                        elif isinstance(dec, ast.Call) and isinstance(dec.func, ast.Name):
                            names.append(dec.func.id)
                        else:
                            names.append(ast.unparse(dec))
                    return names
    raise AssertionError(f'{class_name}.{method_name} not found in {rel_path}')


class TestCacheBenchmark(unittest.TestCase):
    def setUp(self):
        self.addCleanup(server.set_server, server.server)

    def test_zero_hit_decorators_pruned_from_shop_grid_and_twilight(self):
        self.assertNotIn(
            'cached_method_on_screenshot',
            _method_decorator_names('module/hazeworld/shop_grid.py', 'ShopGrid', 'shop_cards'),
        )
        self.assertNotIn(
            'cached_method_on_screenshot',
            _method_decorator_names('module/chaoszero/twilight.py', 'ChaoszeroTwilight', '_read_result_title'),
        )

        server.set_server('hazeworld')
        from module.hazeworld.shop_grid import ShopGrid
        self.assertFalse(hasattr(ShopGrid.shop_cards, '_screenshot_cache_prop'))
        self.assertFalse(hasattr(ShopGrid.shop_cards, '__wrapped__'))

        server.set_server('chaoszero')
        from module.chaoszero.twilight import ChaoszeroTwilight
        self.assertFalse(hasattr(ChaoszeroTwilight._read_result_title, '_screenshot_cache_prop'))
        self.assertFalse(hasattr(ChaoszeroTwilight._read_result_title, '__wrapped__'))

    def test_resonance_cargo_parity_and_cache_hit_rate(self):
        server.set_server('resonance')
        from module.resonance import assets
        from module.resonance.trade import CARGO_AREA, CARGO_OCR

        def _make_frame(label: str) -> np.ndarray:
            canvas = np.zeros((720, 1280, 3), dtype=np.uint8)
            for btn in (assets.TRADE_BUY_CHECK, assets.TRADE_CANCEL_ALL, assets.TRADE_BUY_CONFIRM):
                x1, y1, x2, y2 = btn.area
                from module.base.utils import load_image
                canvas[y1:y2, x1:x2] = load_image(btn.file, btn.area)
            # Encode stage id inside CARGO_AREA so lightweight mock OCR reads deterministically.
            marker = {'0+0/500': 10, '0+10/500': 20, '0+20/500': 30}[label]
            x1, y1, x2, y2 = CARGO_AREA
            canvas[y1:y2, x1:x2] = marker
            return canvas

        frames = {label: _make_frame(label) for label in ('0+0/500', '0+10/500', '0+20/500')}
        decode = {10: '0+0/500', 20: '0+10/500', 30: '0+20/500'}

        def fake_ocr(images, direct_ocr=True):
            return [decode[int(img[0, 0, 0])] for img in images]

        with patch.object(CARGO_OCR, 'ocr', side_effect=fake_ocr):
            u_metrics, u_trace = bench.run_resonance_cargo_once('uncached', frames=frames, verify_ocr=True)
            c_metrics, c_trace = bench.run_resonance_cargo_once('cached', frames=frames, verify_ocr=True)

        self.assertEqual(u_trace, c_trace)
        self.assertTrue(u_trace['outcome'])
        self.assertEqual(u_trace['settlement'], {'confirmed': True, 'confirm_btn': 'TRADE_BUY_CONFIRM'})
        self.assertGreater(c_metrics['same_frame_repeats'], 0)
        self.assertEqual(c_metrics['eligible'], c_metrics['requests'])
        self.assertEqual(c_metrics['bypasses'], 0)
        self.assertGreaterEqual(c_metrics['hit_rate'], 0.5)
        self.assertLess(c_metrics['actual_ocr_calls'], u_metrics['actual_ocr_calls'])
        self.assertEqual(u_metrics['eligible'], 0)
        self.assertEqual(u_metrics['bypasses'], u_metrics['requests'])
        self.assertEqual(u_metrics['hit_rate'], 0.0)

    def test_hazeworld_shop_parity_and_zero_repeats(self):
        server.set_server('hazeworld')
        import module.hazeworld.shop_grid as shop_grid_mod

        shelf = np.zeros((720, 1280, 3), dtype=np.uint8)
        shelf[390:420, 280:500] = 245
        shelf[390:420, 560:780] = 245
        frames = {'shelf': shelf}

        def fake_read_text(image, area, **kwargs):
            return '核心芯片' if area[0] < 450 else '绝密报告'

        with patch.object(shop_grid_mod, 'read_text', side_effect=fake_read_text):
            u_metrics, u_trace = bench.run_hazeworld_shop_once('uncached', frames=frames, verify_ocr=True)
            c_metrics, c_trace = bench.run_hazeworld_shop_once('cached', frames=frames, verify_ocr=True)

        self.assertEqual(u_trace, c_trace)
        self.assertEqual(u_trace['settlement'], {'bought': ['绝密报告'], 'out_of_money': False})
        self.assertEqual(c_metrics['same_frame_repeats'], 0)
        self.assertEqual(c_metrics['cache_hits'], 0)
        self.assertEqual(c_metrics['hit_rate'], 0.0)
        self.assertEqual(c_metrics['actual_ocr_calls'], u_metrics['actual_ocr_calls'])

    def test_chaoszero_twilight_parity_and_zero_repeats(self):
        server.set_server('chaoszero')
        from module.chaoszero.ocr import ChaoszeroOcr

        frames = bench.build_chaoszero_twilight_frames()
        with patch.object(ChaoszeroOcr, 'ocr', return_value='挑戰成功'):
            u_metrics, u_trace = bench.run_chaoszero_twilight_once('uncached', frames=frames, verify_ocr=True)
            c_metrics, c_trace = bench.run_chaoszero_twilight_once('cached', frames=frames, verify_ocr=True)

        self.assertEqual(u_trace, c_trace)
        self.assertEqual(u_trace['outcome'], 'victory')
        self.assertEqual(u_trace['settlement'], {'final_phase': 'blank', 'outcome': 'victory'})
        self.assertEqual(c_metrics['same_frame_repeats'], 0)
        self.assertEqual(c_metrics['cache_hits'], 0)
        self.assertEqual(c_metrics['hit_rate'], 0.0)
        self.assertEqual(c_metrics['actual_ocr_calls'], u_metrics['actual_ocr_calls'])

    def test_bypass_calls_excluded_from_eligible_denominator(self):
        server.set_server('resonance')
        from module.resonance.trade import FATIGUE_OCR, ResonanceTrade

        blank = np.zeros((720, 1280, 3), dtype=np.uint8)
        alt = np.full((720, 1280, 3), 20, dtype=np.uint8)

        # 1) Cached DeviceBase: 2 eligible no-arg calls (1 miss + 1 hit) + 2 explicit image= bypasses.
        dev_cached = bench._make_device('cached', image=blank)
        task = ResonanceTrade.__new__(ResonanceTrade)
        task.device = dev_cached
        acc = bench._CallAccountant(dev_cached)

        orig_compute = task._compute_fatigue

        def tracked_compute(image, update_known_max=True):
            acc.record_eval()
            return orig_compute(image, update_known_max=update_known_max)

        task._compute_fatigue = tracked_compute
        with patch.object(FATIGUE_OCR, 'ocr', side_effect=['120/900', '333/900', '444/900']) as mock_ocr:
            for call_kwargs in ({}, {}, {'image': alt}, {'image': alt}):
                is_el, t0 = acc.begin_call(kwargs=call_kwargs)
                try:
                    task.read_fatigue(**call_kwargs)
                finally:
                    acc.end_call(is_el, t0)
                if call_kwargs:
                    acc.record_ocr()
        self.assertEqual(mock_ocr.call_count, 3)  # 1 cached eval + 2 explicit-image bypasses
        self.assertEqual(acc.requests, 4)
        self.assertEqual(acc.eligible, 2)
        self.assertEqual(acc.bypasses, 2)
        self.assertEqual(acc.cache_hits, 1)
        self.assertAlmostEqual(acc.hit_rate, 0.5)

        # 2) Non-DeviceBase wrapper: all calls are bypasses -> eligible == 0, hit_rate == 0.0.
        dev_uncached = bench._make_device('uncached', image=blank)
        acc_u = bench._CallAccountant(dev_uncached)
        for _ in range(3):
            is_el, t0 = acc_u.begin_call()
            acc_u.record_eval()
            acc_u.end_call(is_el, t0)
        self.assertEqual(acc_u.requests, 3)
        self.assertEqual(acc_u.eligible, 0)
        self.assertEqual(acc_u.bypasses, 3)
        self.assertEqual(acc_u.cache_hits, 0)
        self.assertEqual(acc_u.hit_rate, 0.0)


if __name__ == '__main__':
    unittest.main()
