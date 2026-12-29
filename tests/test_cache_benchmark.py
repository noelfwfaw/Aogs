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
        self.assertTrue(c_metrics['target_cached'])
        self.assertTrue(u_metrics['target_cached'])
        self.assertGreater(c_metrics['same_frame_repeats'], 0)
        self.assertEqual(c_metrics['eligible'], c_metrics['requests'])
        self.assertEqual(c_metrics['bypasses'], 0)
        self.assertEqual(len(c_metrics['frame_recognition_durations_ms']), c_metrics['frames_observed'])
        self.assertGreaterEqual(c_metrics['hit_rate'], 0.5)
        self.assertLess(c_metrics['actual_ocr_calls'], u_metrics['actual_ocr_calls'])
        self.assertEqual(u_metrics['eligible'], 0)
        self.assertEqual(u_metrics['bypasses'], u_metrics['requests'])
        self.assertEqual(u_metrics['hit_rate'], 0.0)

        c_agg = bench._aggregate_metrics('resonance_cargo', 'warm', 'cached', [c_metrics], parity_ok=True)
        u_agg = bench._aggregate_metrics('resonance_cargo', 'warm', 'uncached', [u_metrics], parity_ok=True)
        self.assertTrue(c_agg['cache_active'])
        self.assertFalse(u_agg['cache_active'])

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
        self.assertFalse(c_metrics['target_cached'])
        self.assertFalse(u_metrics['target_cached'])
        self.assertEqual(c_metrics['eligible'], 0)
        self.assertEqual(c_metrics['bypasses'], c_metrics['requests'])
        self.assertEqual(c_metrics['same_frame_repeats'], 0)
        self.assertEqual(c_metrics['cache_hits'], 0)
        self.assertEqual(c_metrics['hit_rate'], 0.0)
        self.assertEqual(c_metrics['actual_ocr_calls'], u_metrics['actual_ocr_calls'])

        c_agg = bench._aggregate_metrics('hazeworld_shop', 'warm', 'cached', [c_metrics], parity_ok=True)
        self.assertFalse(c_agg['target_cached'])
        self.assertFalse(c_agg['cache_active'])
        self.assertEqual(c_agg['eligible_total'], 0)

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
        self.assertFalse(c_metrics['target_cached'])
        self.assertFalse(u_metrics['target_cached'])
        self.assertEqual(c_metrics['eligible'], 0)
        self.assertEqual(c_metrics['bypasses'], c_metrics['requests'])
        self.assertEqual(c_metrics['same_frame_repeats'], 0)
        self.assertEqual(c_metrics['cache_hits'], 0)
        self.assertEqual(c_metrics['hit_rate'], 0.0)
        self.assertEqual(c_metrics['actual_ocr_calls'], u_metrics['actual_ocr_calls'])

        c_agg = bench._aggregate_metrics('chaoszero_twilight', 'warm', 'cached', [c_metrics], parity_ok=True)
        self.assertFalse(c_agg['target_cached'])
        self.assertFalse(c_agg['cache_active'])
        self.assertEqual(c_agg['eligible_total'], 0)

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

    def test_fixed_duration_aggregation_and_frame_isolation(self):
        blank = np.zeros((720, 1280, 3), dtype=np.uint8)
        frame_plan = [
            (0, [6.0, 0.01, 0.01]),
            (1, [5.5, 0.01]),
            (2, [4.6, 0.01]),
        ]

        # Build deterministic timestamps (seconds) for 2 runs x 7 calls = 14 begin/end pairs.
        clock_values = []
        cursor_ms = 1000.0
        for _run in range(2):
            for _seq, durations in frame_plan:
                for dur_ms in durations:
                    clock_values.append(cursor_ms / 1000.0)
                    cursor_ms += dur_ms
                    clock_values.append(cursor_ms / 1000.0)
        clock_iter = iter(clock_values)

        samples = []
        with patch.object(bench.time, 'perf_counter', side_effect=lambda: next(clock_iter)):
            for _run in range(2):
                dev = bench._make_device('cached', image=blank.copy())
                acc = bench._CallAccountant(dev, target_cached=True)
                for frame_idx, durations in frame_plan:
                    if frame_idx > 0:
                        dev.set_image(blank.copy())
                    for call_idx, _dur_ms in enumerate(durations):
                        is_el, t0 = acc.begin_call()
                        if call_idx == 0:
                            acc.record_eval()
                            acc.record_ocr()
                        acc.end_call(is_el, t0)
                samples.append({
                    **acc.summary(),
                    'call_durations_ms': acc.call_durations_ms,
                    'frame_recognition_durations_ms': acc.frame_recognition_durations_ms,
                    'task_wall_ms': 20.0,
                    'task_cpu_ms': 18.0,
                })

        # Verify each run independently captured 3 frames (never merged across runs).
        self.assertEqual(samples[0]['frames_observed'], 3)
        self.assertEqual(samples[1]['frames_observed'], 3)
        agg = bench._aggregate_metrics('resonance_cargo', 'warm', 'cached', samples, parity_ok=True)
        self.assertEqual(agg['runs'], 2)
        self.assertTrue(agg['device_supports_cache'])
        self.assertTrue(agg['target_cached'])
        self.assertTrue(agg['cache_active'])
        self.assertEqual(agg['call_count_total'], 14)
        self.assertEqual(agg['frame_count_total'], 6)
        self.assertEqual(agg['frames_per_run'], 3)
        self.assertEqual(agg['requests_per_run'], 7)
        self.assertEqual(agg['requests_total'], 14)
        self.assertEqual(agg['same_frame_repeats_per_run'], 4)
        self.assertEqual(agg['same_frame_repeats_total'], 8)
        self.assertEqual(agg['eligible_total'], 14)
        self.assertEqual(agg['bypasses_total'], 0)
        self.assertEqual(agg['actual_ocr_calls_per_run'], 3)
        self.assertEqual(agg['actual_ocr_calls_total'], 6)
        self.assertEqual(agg['cache_hits_total'], 8)
        self.assertAlmostEqual(agg['hit_rate'], 8 / 14)
        self.assertAlmostEqual(agg['call_median_ms'], 0.01, places=3)
        self.assertAlmostEqual(agg['call_p95_ms'], 6.0, places=3)
        self.assertAlmostEqual(agg['frame_recognition_median_ms'], 5.51, places=3)
        self.assertAlmostEqual(agg['frame_recognition_p95_ms'], 6.02, places=3)
        self.assertAlmostEqual(agg['task_wall_ms_mean'], 20.0, places=3)
        self.assertAlmostEqual(agg['task_cpu_ms_mean'], 18.0, places=3)

        # Verify un-decorated method on DeviceBase reports target_cached=False, cache_active=False.
        dev_plain = bench._make_device('cached', image=blank.copy())
        acc_plain = bench._CallAccountant(dev_plain, target_cached=False)
        plain_clock = iter([1.0, 1.005, 1.006, 1.011])
        with patch.object(bench.time, 'perf_counter', side_effect=lambda: next(plain_clock)):
            is_el1, t01 = acc_plain.begin_call()
            acc_plain.record_ocr()
            acc_plain.end_call(is_el1, t01)
            is_el2, t02 = acc_plain.begin_call()
            acc_plain.record_ocr()
            acc_plain.end_call(is_el2, t02)
        plain_sample = {
            **acc_plain.summary(),
            'call_durations_ms': acc_plain.call_durations_ms,
            'frame_recognition_durations_ms': acc_plain.frame_recognition_durations_ms,
            'task_wall_ms': 11.0,
            'task_cpu_ms': 10.0,
        }
        plain_agg = bench._aggregate_metrics('hazeworld_shop', 'warm', 'cached', [plain_sample], parity_ok=True)
        self.assertTrue(plain_agg['device_supports_cache'])
        self.assertFalse(plain_agg['target_cached'])
        self.assertFalse(plain_agg['cache_active'])
        self.assertEqual(plain_agg['eligible_total'], 0)
        self.assertEqual(plain_agg['bypasses_total'], 2)
        self.assertEqual(plain_agg['cache_hits_total'], 0)
        self.assertEqual(plain_agg['hit_rate'], 0.0)
        self.assertEqual(plain_agg['frame_count_total'], 1)
        self.assertAlmostEqual(plain_agg['frame_recognition_median_ms'], 10.0, places=3)

        table = bench._format_table([agg, plain_agg])
        self.assertIn('frm_p50', table)
        self.assertIn('call_p50', table)
        self.assertIn('cache_active=False', table)

    def test_nested_calls_and_frame_drift_do_not_double_count_or_shift_bucket(self):
        blank = np.zeros((720, 1280, 3), dtype=np.uint8)
        dev = bench._make_device('cached', image=blank.copy())
        acc = bench._CallAccountant(dev, target_cached=False)
        # Outer call starts on frame_seq=1 at t=0ms, inner nested call runs 2ms..5ms,
        # device advances to frame_seq=2 before outer finishes at t=10ms.
        clock = iter([0.000, 0.002, 0.005, 0.010])
        with patch.object(bench.time, 'perf_counter', side_effect=lambda: next(clock)):
            el_outer, t_outer = acc.begin_call()
            el_inner, t_inner = acc.begin_call()
            dev.set_image(blank.copy())
            acc.end_call(el_inner, t_inner)
            acc.end_call(el_outer, t_outer)
        self.assertEqual(acc.frames_observed, 1)
        self.assertEqual(len(acc.call_durations_ms), 2)
        self.assertAlmostEqual(acc.frame_recognition_durations_ms[0], 10.0, places=3)
        self.assertIn(1, acc._frame_durations)
        self.assertNotIn(2, acc._frame_durations)

    def test_same_pixel_new_screenshot_invalidates_cache(self):
        server.set_server('resonance')
        from module.base.button import Button
        from module.resonance.trade import CARGO_OCR, ResonanceTrade

        frame = np.full((720, 1280, 3), 42, dtype=np.uint8)
        confirm_btn = Button(area=(0, 0, 10, 10), color=(0, 0, 0),
                             button=(0, 0, 10, 10), name='TRADE_BUY_CONFIRM')

        def run_sequence(mode: str):
            dev = bench._make_device(mode, image=frame.copy())
            task = ResonanceTrade.__new__(ResonanceTrade)
            task.device = dev
            acc = bench._CallAccountant(dev, target_cached=True)
            readings = []
            counts_after_step = []

            def fake_ocr(images, direct_ocr=True):
                acc.record_ocr()
                return ['0+10/500']

            with patch.object(CARGO_OCR, 'ocr', side_effect=fake_ocr):
                # Read twice on the same screenshot.
                for _ in range(2):
                    is_el, t0 = acc.begin_call()
                    try:
                        readings.append(task.read_cargo())
                    finally:
                        acc.end_call(is_el, t0)
                    counts_after_step.append(acc.actual_ocr_calls)

                # Feed a brand-new screenshot with bit-for-bit identical pixels.
                next_frame = frame.copy()
                self.assertTrue(np.array_equal(frame, next_frame))
                dev.set_image(next_frame)

                is_el, t0 = acc.begin_call()
                try:
                    readings.append(task.read_cargo())
                finally:
                    acc.end_call(is_el, t0)
                counts_after_step.append(acc.actual_ocr_calls)

                dev.click(confirm_btn)

            trace = {
                'readings': readings,
                'clicks': dev.clicks,
                'settlement': {'confirmed': True, 'confirm_btn': confirm_btn.name},
            }
            return counts_after_step, acc.summary(), trace

        u_counts, u_sum, u_trace = run_sequence('uncached')
        c_counts, c_sum, c_trace = run_sequence('cached')

        self.assertEqual(u_trace, c_trace)
        self.assertEqual(c_trace['readings'], [(0, 10, 500)] * 3)
        self.assertEqual(c_counts, [1, 1, 2])
        self.assertEqual(u_counts, [1, 2, 3])
        self.assertEqual(c_sum['frames_observed'], 2)
        self.assertEqual(c_sum['same_frame_repeats'], 1)
        self.assertEqual(c_sum['eligible'], 3)
        self.assertEqual(c_sum['actual_ocr_calls'], 2)


if __name__ == '__main__':
    unittest.main()
