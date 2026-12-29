import os
import time
from collections import deque
from datetime import datetime

import cv2
import numpy as np
from PIL import Image

from alasio.backend.worker.bridge import BackendBridge
from alasio.base.scheduler.scheduler import SchedulerStop
from alasio.ext.cache import cached_property_threadsafe

from module.base.decorator import cached_property
from module.base.timer import Timer
from module.base.utils import get_color, image_size, limit_in, save_image
from module.device.method.adb import Adb
from module.device.method.ascreencap import AScreenCap
from module.device.method.droidcast import DroidCast
from module.device.method.ldopengl import LDOpenGL
from module.device.method.nemu_ipc import (
    NemuIpc,
    NemuScreenshotRecoverableError,
)
from module.device.method.scrcpy import Scrcpy
from module.device.method.utils import get_serial_pair
from module.device.method.wsa import WSA
from module.exception import EmulatorNotRunningError, RequestHumanTakeover, ScriptError
from module.log_retention import prune_diagnostics
from module.logger import logger

NEMU_ADB_FALLBACK_COOLDOWN = 30
NEMU_OFFLINE_RESTART_LIMIT = 2


class Screenshot(Adb, WSA, DroidCast, AScreenCap, Scrcpy, NemuIpc, LDOpenGL):
    _nemu_retry_at = 0.
    _nemu_consecutive_failures = 0
    _nemu_offline_restarts = 0
    _screen_size_checked = False
    _screen_black_checked = False
    _minicap_uninstalled = False
    _screenshot_interval = Timer(0.1)
    _last_save_time = {}
    image: np.ndarray

    @cached_property
    def screenshot_methods(self):
        return {
            'ADB': self.screenshot_adb,
            'ADB_nc': self.screenshot_adb_nc,
            'uiautomator2': self.screenshot_uiautomator2,
            'aScreenCap': self.screenshot_ascreencap,
            'aScreenCap_nc': self.screenshot_ascreencap_nc,
            'DroidCast': self.screenshot_droidcast,
            'DroidCast_raw': self.screenshot_droidcast_raw,
            'scrcpy': self.screenshot_scrcpy,
            'nemu_ipc': self.screenshot_nemu_ipc,
            'ldopengl': self.screenshot_ldopengl,
        }

    @cached_property
    def screenshot_method_override(self) -> str:
        return ''

    def _get_int_attr(self, name: str, default: int = 0) -> int:
        val = self.__dict__.get(name, getattr(type(self), name, default))
        return val if isinstance(val, int) and not isinstance(val, bool) else default

    def _get_float_attr(self, name: str, default: float = 0.0) -> float:
        val = self.__dict__.get(name, getattr(type(self), name, default))
        return float(val) if isinstance(val, (int, float)) and not isinstance(val, bool) else default

    def _invalidate_cached_image(self):
        self.image = None
        if hasattr(self, '_on_new_screenshot'):
            try:
                self._on_new_screenshot()
            except Exception:
                pass

    def _is_stop_requested(self):
        """Return `(stopping, reason)` from config stop_event or BackendBridge."""
        cfg = getattr(self, 'config', None)
        stop_event = getattr(cfg, 'stop_event', None) if cfg is not None else None
        if stop_event is not None and callable(getattr(stop_event, 'is_set', None)):
            try:
                if stop_event.is_set():
                    return True, 'config_stop_event'
            except Exception:
                pass
        try:
            bridge = BackendBridge()
            if bridge.scheduler_stopping.is_set():
                return True, 'scheduler_stopping'
            if bridge.inited and not bridge.running:
                return True, 'backend_closed'
        except Exception:
            pass
        return False, 'none'

    def _get_queue_lease_status(self) -> str:
        """
        Inspect emulator queue / device lease state without mutating runtime files.

        Returns:
            str: 'held', 'lost', 'closing', 'halted', 'failed', 'unmanaged', or 'unavailable'
        """
        cfg = getattr(self, 'config', None)
        config_name = getattr(cfg, 'config_name', '') if cfg is not None else ''
        if not isinstance(config_name, str):
            config_name = ''
        config_name = config_name.strip()

        custom_queue = self.__dict__.get('_emulator_queue')
        explicit_lease_expected = bool(self.__dict__.get('_lease_expected', False))
        if not config_name or (config_name == 'template' and custom_queue is None):
            return 'unmanaged'

        queue = custom_queue
        if queue is None:
            try:
                from module.scheduler.emulator_queue import emulator_queue
                queue = emulator_queue
            except Exception:
                return 'unavailable'

        try:
            config_path = getattr(queue, 'config_path', '')
            runtime_path = getattr(queue, 'runtime_path', '')
            if (
                custom_queue is None
                and config_path
                and runtime_path
                and not os.path.exists(config_path)
                and not os.path.exists(runtime_path)
            ):
                return 'lost' if explicit_lease_expected else 'unmanaged'

            with queue._lock():
                qcfg = queue.load_config()
                runtime = queue._load_runtime_locked()
        except Exception as e:
            logger.warning(f'Failed to inspect queue lease status for {config_name}: {e}')
            return 'unavailable'

        managed = bool(qcfg.get('enabled', False)) and (
            qcfg.get('members') is None or config_name in qcfg.get('members')
        )
        leases = runtime.get('device_leases') if isinstance(runtime.get('device_leases'), dict) else {}
        lease = leases.get(config_name)

        if managed:
            if runtime.get('halted', False):
                return 'halted'
            if config_name in (runtime.get('failures') or {}):
                return 'failed'
            holder = (runtime.get('holders') or {}).get(config_name)
            if not isinstance(holder, dict):
                return 'lost'
            if holder.get('closing', False):
                return 'closing'
            if isinstance(lease, dict) and lease.get('closing', False):
                return 'closing'
            if explicit_lease_expected and not isinstance(lease, dict):
                return 'lost'
            return 'held'

        if isinstance(lease, dict):
            if lease.get('closing', False):
                return 'closing'
            return 'held'
        if explicit_lease_expected or custom_queue is not None:
            return 'lost'
        return 'unmanaged'

    def _check_device_online(self) -> str:
        """
        Verify the same configured device instance is online via ADB.

        Returns:
            str: 'online', 'offline', 'unauthorized', 'over_http', 'adb_error', or 'unknown'
        """
        if getattr(self, 'is_over_http', False) is True:
            return 'over_http'

        serial = getattr(self, 'serial', '')
        if not isinstance(serial, str) or not serial.strip():
            cfg_emu = getattr(getattr(self, 'config', None), 'Emulator', None)
            serial = getattr(cfg_emu, 'Serial', '') if cfg_emu is not None else ''
        if not isinstance(serial, str) or not serial.strip() or serial.strip() == 'auto':
            return 'unknown'
        serial = serial.strip()

        cached_inst = self.__dict__.get('emulator_instance')
        if cached_inst is not None and hasattr(self, '_serial_matches_instance'):
            cfg_info = getattr(getattr(self, 'config', None), 'EmulatorInfo', None)
            cfg_name = getattr(cfg_info, 'Name', '') if cfg_info is not None else ''
            if not isinstance(cfg_name, str):
                cfg_name = ''
            if not self._serial_matches_instance(serial, cached_inst, configured_name=cfg_name):
                return 'offline'

        list_device = getattr(self, 'list_device', None)
        if not callable(list_device):
            return 'unknown'

        try:
            devices = list_device()
        except Exception as e:
            logger.warning(f'Failed to query ADB device list for {serial}: {e}')
            return 'adb_error'

        if devices is None:
            return 'offline'

        port_serial, emu_serial = get_serial_pair(serial)
        allowed_serials = {serial}
        if port_serial:
            allowed_serials.add(port_serial)
        if emu_serial:
            allowed_serials.add(emu_serial)

        matched_status = None
        for dev in devices:
            dev_serial = getattr(dev, 'serial', '')
            if dev_serial in allowed_serials:
                status = str(getattr(dev, 'status', '') or '').strip().lower()
                if status == 'device':
                    return 'online'
                matched_status = status

        if matched_status == 'unauthorized':
            return 'unauthorized'
        return 'offline'

    def _can_trigger_offline_restart(self, lease_status: str):
        if lease_status != 'held':
            return False, f'lease_{lease_status}'
        err_cfg = getattr(getattr(self, 'config', None), 'Error', None)
        if not bool(getattr(err_cfg, 'HandleError', False)):
            return False, 'handle_error_disabled'
        if not bool(getattr(self, 'is_emulator', False)):
            return False, 'not_emulator'
        matcher = getattr(self, 'emulator_instance_matches_config', None)
        if callable(matcher):
            try:
                if not matcher():
                    return False, 'target_unconfirmed'
            except Exception as e:
                logger.warning(f'Failed to confirm emulator target for offline restart: {e}')
                return False, 'target_check_error'
        restarts = self._get_int_attr('_nemu_offline_restarts', 0)
        if restarts >= NEMU_OFFLINE_RESTART_LIMIT:
            return False, f'restart_limit_reached:{restarts}/{NEMU_OFFLINE_RESTART_LIMIT}'
        return True, f'allowed:{restarts + 1}/{NEMU_OFFLINE_RESTART_LIMIT}'

    def _format_nemu_diagnostics(
        self,
        *,
        stage: str,
        error_code,
        online_status: str,
        lease_status: str,
        stop_intent: str,
        consecutive: int,
        extra: str = '',
    ) -> str:
        serial = getattr(self, 'serial', '')
        if not isinstance(serial, str) or not serial.strip():
            cfg_emu = getattr(getattr(self, 'config', None), 'Emulator', None)
            serial = getattr(cfg_emu, 'Serial', '') if cfg_emu is not None else ''
        parts = [
            f'serial={serial or "unknown"}',
            f'stage={stage or "unknown"}',
            f'error_code={error_code if error_code is not None else "none"}',
            f'online={online_status}',
            f'lease={lease_status}',
            f'stop_intent={stop_intent}',
            f'consecutive={consecutive}',
        ]
        if extra:
            parts.append(extra)
        return ', '.join(parts)

    def _validate_fallback_image(self, image, previous_image=None):
        """
        Validate that a fallback ADB screenshot is fresh, 1280x720, and non-black.

        Returns:
            tuple[Optional[np.ndarray], str]: `(validated_image, reason)`
        """
        if image is None:
            return None, 'empty_image'
        if not isinstance(image, np.ndarray):
            return None, f'invalid_type:{type(image).__name__}'
        if image.ndim != 3 or image.shape[2] < 3 or image.size == 0:
            return None, f'invalid_shape:{image.shape}'
        if previous_image is not None and image is previous_image:
            return None, 'stale_image'

        try:
            image = self._handle_orientated_image(image)
        except Exception as e:
            return None, f'orientation_error:{type(e).__name__}'

        width, height = image_size(image)
        if width == 720 and height == 1280 and callable(getattr(self, 'get_orientation', None)):
            try:
                self.get_orientation()
                image = self._handle_orientated_image(image)
                width, height = image_size(image)
            except Exception as e:
                return None, f'orientation_error:{type(e).__name__}'

        if width != 1280 or height != 720:
            return None, f'invalid_size:{width}x{height}'

        color = get_color(image, area=(0, 0, 1280, 720))
        if sum(color) < 1:
            return None, 'black_screen'

        return image, 'ok'

    def _handle_nemu_screenshot_failure(self, exc: NemuScreenshotRecoverableError, previous_image=None):
        self._invalidate_cached_image()
        consecutive = self._get_int_attr('_nemu_consecutive_failures', 0) + 1
        self._nemu_consecutive_failures = consecutive
        stage = getattr(exc, 'stage', 'capture') or 'capture'
        error_code = getattr(exc, 'error_code', None)
        stop_requested, stop_intent = self._is_stop_requested()
        lease_status = self._get_queue_lease_status()
        online_status = 'skipped_stopping' if stop_requested else self._check_device_online()

        diag = self._format_nemu_diagnostics(
            stage=stage,
            error_code=error_code,
            online_status=online_status,
            lease_status=lease_status,
            stop_intent=stop_intent,
            consecutive=consecutive,
        )
        logger.warning(f'MuMu IPC screenshot recoverable failure: {diag}')

        if stop_requested:
            logger.info(f'MuMu IPC screenshot aborted due to stop intent: {diag}')
            raise SchedulerStop

        if lease_status not in ('held', 'unmanaged'):
            logger.critical(f'MuMu IPC screenshot aborted due to queue lease status: {diag}')
            raise RequestHumanTakeover(f'MuMu IPC screenshot aborted ({diag})')

        if online_status == 'offline':
            can_restart, restart_reason = self._can_trigger_offline_restart(lease_status)
            if can_restart:
                self._nemu_offline_restarts = self._get_int_attr('_nemu_offline_restarts', 0) + 1
                logger.warning(
                    f'MuMu instance offline during IPC screenshot, triggering bounded restart '
                    f'({restart_reason}): {diag}'
                )
                raise EmulatorNotRunningError(f'MuMu instance offline during nemu_ipc screenshot ({diag})')
            logger.critical(
                f'MuMu instance offline and restart declined ({restart_reason}): {diag}'
            )
            raise RequestHumanTakeover(f'MuMu instance offline ({diag}, restart={restart_reason})')

        if online_status not in ('online', 'over_http'):
            logger.critical(f'MuMu instance online status unconfirmed, refusing ADB fallback: {diag}')
            raise RequestHumanTakeover(f'MuMu instance not confirmed online ({diag})')

        try:
            fallback_image = self.screenshot_adb()
        except SchedulerStop:
            self._invalidate_cached_image()
            raise
        except EmulatorNotRunningError as adb_err:
            self._invalidate_cached_image()
            stop_now, stop_now_reason = self._is_stop_requested()
            if stop_now:
                logger.info(f'MuMu IPC ADB fallback aborted due to stop intent ({stop_now_reason}): {diag}')
                raise SchedulerStop
            can_restart, restart_reason = self._can_trigger_offline_restart(lease_status)
            if can_restart:
                self._nemu_offline_restarts = self._get_int_attr('_nemu_offline_restarts', 0) + 1
                logger.warning(
                    f'MuMu instance went offline during ADB fallback, triggering bounded restart '
                    f'({restart_reason}): {diag}'
                )
                raise EmulatorNotRunningError(f'MuMu instance offline during ADB fallback ({diag})') from adb_err
            logger.critical(
                f'MuMu instance offline during ADB fallback and restart declined ({restart_reason}): {diag}'
            )
            raise RequestHumanTakeover(
                f'MuMu instance offline during ADB fallback ({diag}, restart={restart_reason})'
            ) from adb_err
        except Exception as adb_err:
            self._invalidate_cached_image()
            stop_now, stop_now_reason = self._is_stop_requested()
            if stop_now:
                logger.info(f'MuMu IPC ADB fallback aborted due to stop intent ({stop_now_reason}): {diag}')
                raise SchedulerStop
            logger.critical(
                f'MuMu IPC ADB fallback failed ({type(adb_err).__name__}: {adb_err}): {diag}'
            )
            raise RequestHumanTakeover(
                f'MuMu IPC and ADB screenshot both failed ({diag}, adb={type(adb_err).__name__})'
            ) from adb_err

        validated, reason = self._validate_fallback_image(fallback_image, previous_image=previous_image)
        if validated is None:
            self._invalidate_cached_image()
            logger.critical(f'MuMu IPC ADB fallback returned invalid frame ({reason}): {diag}')
            raise RequestHumanTakeover(f'MuMu IPC ADB fallback returned invalid frame ({diag}, adb={reason})')

        self._nemu_retry_at = time.monotonic() + NEMU_ADB_FALLBACK_COOLDOWN
        logger.warning(f'MuMu IPC screenshot degraded to ADB for {NEMU_ADB_FALLBACK_COOLDOWN}s: {diag}')
        return validated

    def _screenshot_nemu_adb_cooldown(self, previous_image=None):
        stop_requested, stop_intent = self._is_stop_requested()
        lease_status = self._get_queue_lease_status()
        consecutive = self._get_int_attr('_nemu_consecutive_failures', 0)
        if stop_requested:
            self._invalidate_cached_image()
            diag = self._format_nemu_diagnostics(
                stage='adb_cooldown',
                error_code='none',
                online_status='skipped_stopping',
                lease_status=lease_status,
                stop_intent=stop_intent,
                consecutive=consecutive,
            )
            logger.info(f'MuMu ADB cooldown screenshot aborted due to stop intent: {diag}')
            raise SchedulerStop

        if lease_status not in ('held', 'unmanaged'):
            self._invalidate_cached_image()
            diag = self._format_nemu_diagnostics(
                stage='adb_cooldown',
                error_code='none',
                online_status='skipped_lease',
                lease_status=lease_status,
                stop_intent=stop_intent,
                consecutive=consecutive,
            )
            logger.critical(f'MuMu ADB cooldown screenshot aborted due to queue lease status: {diag}')
            raise RequestHumanTakeover(f'MuMu ADB cooldown screenshot aborted ({diag})')

        self._invalidate_cached_image()
        try:
            fallback_image = self.screenshot_adb()
        except SchedulerStop:
            self._invalidate_cached_image()
            raise
        except EmulatorNotRunningError as adb_err:
            self._invalidate_cached_image()
            stop_now, _ = self._is_stop_requested()
            if stop_now:
                raise SchedulerStop
            can_restart, restart_reason = self._can_trigger_offline_restart(lease_status)
            if can_restart:
                self._nemu_offline_restarts = self._get_int_attr('_nemu_offline_restarts', 0) + 1
                raise EmulatorNotRunningError(
                    f'MuMu instance offline during ADB cooldown ({restart_reason})'
                ) from adb_err
            raise RequestHumanTakeover(
                f'MuMu instance offline during ADB cooldown (restart={restart_reason})'
            ) from adb_err
        except Exception as adb_err:
            self._invalidate_cached_image()
            stop_now, _ = self._is_stop_requested()
            if stop_now:
                raise SchedulerStop
            logger.critical(f'MuMu ADB cooldown screenshot failed ({type(adb_err).__name__}: {adb_err})')
            raise RequestHumanTakeover(
                f'MuMu ADB cooldown screenshot failed ({type(adb_err).__name__})'
            ) from adb_err

        validated, reason = self._validate_fallback_image(fallback_image, previous_image=previous_image)
        if validated is None:
            self._invalidate_cached_image()
            logger.critical(f'MuMu ADB cooldown screenshot returned invalid frame ({reason})')
            raise RequestHumanTakeover(f'MuMu ADB cooldown screenshot invalid frame ({reason})')
        return validated

    def screenshot(self):
        """
        Returns:
            np.ndarray:
        """
        self._screenshot_interval.wait()
        self._screenshot_interval.reset()

        for _ in range(2):
            if self.screenshot_method_override:
                method = self.screenshot_method_override
            else:
                method = self.config.Emulator.ScreenshotMethod

            previous_image = self.__dict__.get('image', None)
            nemu_retry_at = self._get_float_attr('_nemu_retry_at', 0.0)
            using_nemu_fallback = False
            if method == 'nemu_ipc' and time.monotonic() < nemu_retry_at:
                method = 'ADB'
                using_nemu_fallback = True

            if using_nemu_fallback:
                self.image = self._screenshot_nemu_adb_cooldown(previous_image=previous_image)
            else:
                try:
                    new_image = self.screenshot_methods.get(method, self.screenshot_adb)()
                except NemuScreenshotRecoverableError as e:
                    if method != 'nemu_ipc':
                        raise
                    new_image = self._handle_nemu_screenshot_failure(e, previous_image=previous_image)
                    using_nemu_fallback = True
                except RequestHumanTakeover:
                    if method == 'nemu_ipc':
                        self._invalidate_cached_image()
                    raise
                else:
                    if method == 'nemu_ipc':
                        was_degraded = nemu_retry_at > 0 or self._get_int_attr('_nemu_consecutive_failures', 0) > 0
                        self._nemu_retry_at = 0.
                        self._nemu_consecutive_failures = 0
                        self._nemu_offline_restarts = 0
                        if was_degraded:
                            logger.info('MuMu IPC screenshot recovered after ADB fallback cooldown')
                self.image = new_image

            if self.config.Emulator.ScreenshotDedithering:
                # This will take 40-60ms
                cv2.fastNlMeansDenoising(self.image, self.image, h=17, templateWindowSize=1, searchWindowSize=2)
            self.image = self._handle_orientated_image(self.image)

            if self.config.Error.SaveError:
                self.screenshot_deque.append({'time': datetime.now(), 'image': self.image})

            self._image_time = time.time()
            if hasattr(self, '_on_new_screenshot'):
                self._on_new_screenshot()
            if hasattr(self, 'backend_send_preview'):
                try:
                    self.backend_send_preview()
                except Exception:
                    pass

            if using_nemu_fallback:
                break
            if self.check_screen_size() and self.check_screen_black():
                break
            else:
                continue

        return self.image

    @property
    def has_cached_image(self):
        return hasattr(self, 'image') and self.image is not None

    def _handle_orientated_image(self, image):
        """
        Args:
            image (np.ndarray):

        Returns:
            np.ndarray:
        """
        width, height = image_size(image)
        if width == 1280 and height == 720:
            return image

        # Rotate screenshots only when they're not 1280x720
        if self.orientation == 0:
            pass
        elif self.orientation == 1:
            image = cv2.rotate(image, cv2.ROTATE_90_COUNTERCLOCKWISE)
        elif self.orientation == 2:
            image = cv2.rotate(image, cv2.ROTATE_180)
        elif self.orientation == 3:
            image = cv2.rotate(image, cv2.ROTATE_90_CLOCKWISE)
        else:
            raise ScriptError(f'Invalid device orientation: {self.orientation}')

        return image

    @cached_property_threadsafe
    def screenshot_deque(self):
        try:
            length = int(self.config.Error.ScreenshotLength)
        except ValueError:
            logger.error(f'Error.ScreenshotLength={self.config.Error.ScreenshotLength} is not an integer')
            raise RequestHumanTakeover
        # Limit in 1~300
        length = max(1, min(length, 300))
        return deque(maxlen=length)

    def save_screenshot(self, genre='items', interval=None, to_base_folder=False):
        """Save a screenshot. Use millisecond timestamp as file name.

        Args:
            genre (str, optional): Screenshot type.
            interval (int, float): Seconds between two save. Saves in the interval will be dropped.
            to_base_folder (bool): If save to base folder.

        Returns:
            bool: True if save succeed.
        """
        now = time.time()
        if interval is None:
            interval = self.config.SCREEN_SHOT_SAVE_INTERVAL

        if now - self._last_save_time.get(genre, 0) > interval:
            fmt = 'png'
            file = '%s.%s' % (int(now * 1000), fmt)

            folder = self.config.SCREEN_SHOT_SAVE_FOLDER_BASE if to_base_folder else self.config.SCREEN_SHOT_SAVE_FOLDER
            folder = os.path.join(folder, genre)
            if not os.path.exists(folder):
                # 父目录 ./log/error 不一定存在（首次运行 / 清过 log），只 mkdir 一层
                # 会抛 FileNotFoundError，把真正的任务结果盖掉。
                os.makedirs(folder, exist_ok=True)

            file = os.path.join(folder, file)
            self.image_save(file)
            prune_diagnostics(folder, 'screenshot')
            self._last_save_time[genre] = now
            return True
        else:
            self._last_save_time[genre] = now
            return False

    def screenshot_last_save_time_reset(self, genre):
        self._last_save_time[genre] = 0

    def screenshot_interval_set(self, interval=None):
        """
        Args:
            interval (int, float, str):
                Minimum interval between 2 screenshots in seconds.
                Or None for Optimization.ScreenshotInterval, 'combat' for Optimization.CombatScreenshotInterval
        """
        if interval is None:
            origin = self.config.Optimization.ScreenshotInterval
            interval = limit_in(origin, 0.1, 0.3)
            if interval != origin:
                logger.warning(f'Optimization.ScreenshotInterval {origin} is revised to {interval}')
                self.config.Optimization.ScreenshotInterval = interval
            # Allow nemu_ipc to have a lower default
            if self.config.Emulator.ScreenshotMethod in ['nemu_ipc', 'ldopengl']:
                interval = limit_in(origin, 0.1, 0.2)
        elif interval == 'combat':
            origin = self.config.Optimization.CombatScreenshotInterval
            interval = limit_in(origin, 0.3, 1.0)
            if interval != origin:
                logger.warning(f'Optimization.CombatScreenshotInterval {origin} is revised to {interval}')
                self.config.Optimization.CombatScreenshotInterval = interval
        elif isinstance(interval, (int, float)):
            # No limitation for manual set in code
            pass
        else:
            logger.warning(f'Unknown screenshot interval: {interval}')
            raise ScriptError(f'Unknown screenshot interval: {interval}')
        # Screenshot interval in scrcpy is meaningless,
        # video stream is received continuously no matter you use it or not.
        if self.config.Emulator.ScreenshotMethod == 'scrcpy':
            interval = 0.1

        if interval != self._screenshot_interval.limit:
            logger.info(f'Screenshot interval set to {interval}s')
            self._screenshot_interval.limit = interval

    def image_show(self, image=None):
        if image is None:
            image = self.image
        Image.fromarray(image).show()

    def image_save(self, file=None):
        if file is None:
            file = f'{int(time.time() * 1000)}.png'
        save_image(self.image, file)

    def check_screen_size(self):
        """
        Screen size must be 1280x720.
        Take a screenshot before call.
        """
        if self._screen_size_checked:
            return True

        orientated = False
        for _ in range(2):
            # Check screen size
            width, height = image_size(self.image)
            logger.attr('Screen_size', f'{width}x{height}')
            if width == 1280 and height == 720:
                self._screen_size_checked = True
                return True
            elif not orientated and (width == 720 and height == 1280):
                logger.info('Received orientated screenshot, handling')
                self.get_orientation()
                self.image = self._handle_orientated_image(self.image)
                if hasattr(self, '_on_new_screenshot'):
                    self._on_new_screenshot()
                orientated = True
                width, height = image_size(self.image)
                if width == 720 and height == 1280:
                    logger.info('Unable to handle orientated screenshot, continue for now')
                    return True
                else:
                    continue
            elif self.config.Emulator.Serial == 'wsa-0':
                self.display_resize_wsa(0)
                return False
            elif hasattr(self, 'app_is_running') and not self.app_is_running():
                logger.warning('Received orientated screenshot, game not running')
                return True
            else:
                logger.critical(f'Resolution not supported: {width}x{height}')
                logger.critical('Please set emulator resolution to 1280x720')
                raise RequestHumanTakeover

    def check_screen_black(self):
        if self._screen_black_checked:
            return True
        # Check screen color
        # May get a pure black screenshot on some emulators.
        color = get_color(self.image, area=(0, 0, 1280, 720))
        if sum(color) < 1:
            if self.config.Emulator.Serial == 'wsa-0':
                for _ in range(2):
                    display = self.get_display_id()
                    if display == 0:
                        return True
                logger.info(f'Game running on display {display}')
                logger.warning('Game not running on display 0, will be restarted')
                self.app_stop_uiautomator2()
                return False
            elif self.config.Emulator.ScreenshotMethod == 'uiautomator2':
                logger.warning(f'Received pure black screenshots from emulator, color: {color}')
                logger.warning('Uninstall minicap and retry')
                self.uninstall_minicap()
                self._screen_black_checked = False
                return False
            else:
                logger.warning(f'Received pure black screenshots from emulator, color: {color}')
                logger.warning(f'Screenshot method `{self.config.Emulator.ScreenshotMethod}` '
                               f'may not work on emulator `{self.serial}`, or the emulator is not fully started')
                if self.is_mumu_family:
                    if self.config.Emulator.ScreenshotMethod == 'DroidCast':
                        self.droidcast_stop()
                    else:
                        logger.warning('If you are using MuMu X, please upgrade to version >= 12.1.5.0')
                self._screen_black_checked = False
                return False
        else:
            self._screen_black_checked = True
            return True
