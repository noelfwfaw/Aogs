"""Pure-ONNX single-line OCR model registry replacing legacy cnocr 1.x + mxnet."""

import cv2
import numpy as np

from module.base.decorator import cached_property, del_cached_property
from module.logger import logger

MIN_LINE_HEIGHT = 4
MIN_LINE_WIDTH = 2
WHITE_BG_THRESHOLD = 245
WHITE_INK_THRESHOLD = 220
WHITE_MARGIN_PAD_X = 12
WHITE_MARGIN_PAD_Y = 4


class OnnxLineModel:
    """
    Single-line recognizer backed by `rapidocr_onnxruntime.ch_ppocr_rec.TextRecognizer`.

    Matches the ALGS `AlOcr.atomic_ocr_for_single_lines(img_list, alphabet)` contract:
    returns `list[list[str]]` where each element is a list of recognized characters.
    """

    def __init__(self, name='cnocr'):
        self.name = name
        self._recognizer = None
        self._cand_alphabet = None

    def _ensure_recognizer(self):
        if self._recognizer is None:
            from rapidocr_onnxruntime.ch_ppocr_rec import TextRecognizer
            from rapidocr_onnxruntime.utils import LoadImage

            # Use rapidocr's bundled PP-OCR ONNX recognition model directly
            # without spinning up detection or orientation classifiers.
            import os
            import rapidocr_onnxruntime

            _ = LoadImage
            base_dir = os.path.dirname(rapidocr_onnxruntime.__file__)
            model_dir = os.path.join(base_dir, 'models')
            rec_model_path = None
            for candidate in sorted(os.listdir(model_dir)):
                if 'rec' in candidate.lower() and candidate.lower().endswith('.onnx'):
                    rec_model_path = os.path.join(model_dir, candidate)
                    break
            if rec_model_path is None:
                raise FileNotFoundError(f'No ONNX recognition model found in {model_dir}')

            config = {
                'use_cuda': False,
                'use_dml': False,
                'intra_op_num_threads': -1,
                'inter_op_num_threads': -1,
                'model_path': rec_model_path,
                'rec_batch_num': 6,
                'rec_img_shape': [3, 48, 320],
            }
            self._recognizer = TextRecognizer(config)
            logger.info(f'ONNX OCR model "{self.name}" loaded: {os.path.basename(rec_model_path)}')
        return self._recognizer

    @staticmethod
    def _trim_white_margin(arr):
        """Trim wide pure-white margins produced by `extract_letters()` on 2D crops."""
        if arr.ndim != 2 or arr.shape[0] < MIN_LINE_HEIGHT or arr.shape[1] < MIN_LINE_WIDTH:
            return arr
        if float(np.percentile(arr, 75)) < WHITE_BG_THRESHOLD:
            return arr
        mask = arr < WHITE_INK_THRESHOLD
        if not mask.any():
            mask = arr < WHITE_BG_THRESHOLD
            if not mask.any():
                return None
        ys, xs = np.where(mask)
        h, w = arr.shape
        x1 = max(0, int(xs.min()) - WHITE_MARGIN_PAD_X)
        x2 = min(w, int(xs.max()) + WHITE_MARGIN_PAD_X + 1)
        y1 = max(0, int(ys.min()) - WHITE_MARGIN_PAD_Y)
        y2 = min(h, int(ys.max()) + WHITE_MARGIN_PAD_Y + 1)
        if y2 - y1 < MIN_LINE_HEIGHT or x2 - x1 < MIN_LINE_WIDTH:
            return arr
        return arr[y1:y2, x1:x2]

    @staticmethod
    def _to_bgr(img):
        if img is None or not isinstance(img, np.ndarray) or img.size == 0:
            return None
        if img.ndim < 2 or img.shape[0] < MIN_LINE_HEIGHT or img.shape[1] < MIN_LINE_WIDTH:
            return None
        arr = img if img.dtype == np.uint8 else np.clip(img, 0, 255).astype(np.uint8)
        if arr.ndim == 2:
            arr = cv2.cvtColor(arr, cv2.COLOR_GRAY2BGR)
        elif arr.shape[2] == 4:
            arr = cv2.cvtColor(arr, cv2.COLOR_RGBA2BGR)
        elif arr.shape[2] == 3:
            arr = cv2.cvtColor(arr, cv2.COLOR_RGB2BGR)
        elif arr.shape[2] == 1:
            arr = cv2.cvtColor(arr, cv2.COLOR_GRAY2BGR)
        return arr

    @staticmethod
    def _filter_alphabet(text, alphabet):
        if not alphabet:
            return text
        allowed = set(alphabet)
        return ''.join(ch for ch in text if ch in allowed)

    def atomic_ocr_for_single_lines(self, img_list, alphabet=None):
        """Recognize a batch of single-line crops and return `list[list[str]]`."""
        if not img_list:
            return []

        prepared = []
        valid_indices = []
        for idx, img in enumerate(img_list):
            if isinstance(img, np.ndarray) and img.ndim == 2:
                arr = img if img.dtype == np.uint8 else np.clip(img, 0, 255).astype(np.uint8)
                trimmed = self._trim_white_margin(arr)
                if trimmed is None:
                    continue
                img = trimmed
            bgr = self._to_bgr(img)
            if bgr is not None:
                prepared.append(bgr)
                valid_indices.append(idx)

        results = [[] for _ in img_list]
        if not prepared:
            return results

        recognizer = self._ensure_recognizer()
        rec_out, _ = recognizer(prepared)
        for idx, item in zip(valid_indices, rec_out):
            text = item[0] if isinstance(item, (list, tuple)) and item else ''
            text = self._filter_alphabet(str(text), alphabet)
            results[idx] = list(text)
        return results

    def set_cand_alphabet(self, cand_alphabet):
        """Legacy cnocr 1.x shim: store candidate alphabet for single-line calls."""
        self._cand_alphabet = cand_alphabet

    def ocr_for_single_line(self, img_fp):
        """Legacy cnocr 1.x shim: recognize one line image with the stored alphabet."""
        return self.atomic_ocr_for_single_lines([img_fp], alphabet=self._cand_alphabet)[0]

    def ocr_for_single_lines(self, img_list):
        """Legacy cnocr 1.x shim: recognize multiple line images with the stored alphabet."""
        return self.atomic_ocr_for_single_lines(img_list, alphabet=self._cand_alphabet)


class OcrModel:
    """Lazy registry of pure-ONNX OCR models matching legacy ALGS attribute names."""

    _MODELS = ('azur_lane', 'azur_lane_jp', 'cnocr', 'jp', 'tw')

    @cached_property
    def _shared_onnx(self):
        return OnnxLineModel(name='ppocr_onnx')

    @cached_property
    def azur_lane(self):
        return self._shared_onnx

    @cached_property
    def azur_lane_jp(self):
        return self._shared_onnx

    @cached_property
    def cnocr(self):
        return self._shared_onnx

    @cached_property
    def jp(self):
        return self._shared_onnx

    @cached_property
    def tw(self):
        return self._shared_onnx

    def release(self, keep_default=False):
        """Release cached OCR model handles."""
        targets = ('jp', 'tw') if keep_default else self._MODELS + ('_shared_onnx',)
        for name in targets:
            del_cached_property(self, name)


OCR_MODEL = OcrModel()
