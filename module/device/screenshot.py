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
    _nemu_fallback_baseline = None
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

    @staticmethod
    def _clean_str(value) -> str:
        return value.strip() if isinstance(value, str) else ''

    @staticmethod
    def _clean_info_str(value) -> str:
        if not isinstance(value, str):
            return ''
        text = value.strip().replace('\n', '')
        if text in ('None', 'False', 'True'):
            return ''
        return text

    @staticmethod
    def _parse_positive_pid(value):
        if isinstance(value, bool):
            return None
        if isinstance(value, int):
            return value if value > 0 else None
        if isinstance(value, str):
            raw = value.strip()
            if raw.isdigit():
                parsed = int(raw)
                return parsed if parsed > 0 else None
        return None

    @staticmethod
    def _normalize_target_path(path: str) -> str:
        raw = str(path or '').strip()
        if not raw:
            return ''
        return os.path.normcase(os.path.normpath(raw)).replace('\\', '/').rstrip('/')

    @staticmethod
    def _local_serial_port(serial: str):
        raw = str(serial or '').strip().lower()
        if raw.startswith('127.0.0.1:'):
            port_str = raw[len('127.0.0.1:'):]
        elif raw.startswith('localhost:'):
            port_str = raw[len('localhost:'):]
        else:
            return None
        try:
            return int(port_str)
        except ValueError:
            return None

    @classmethod
    def _mumu12_serial_to_id(cls, serial: str):
        port = cls._local_serial_port(serial)
        if port is None:
            return None
        index, offset = divmod(port - 16384 + 16, 32)
        offset -= 16
        if 0 <= index < 32 and offset in (-2, -1, 0, 1, 2):
            return index
        return None

    @staticmethod
    def _serial_aliases(serial: str):
        s = str(serial or '').strip()
        if not s or s.lower() == 'auto':
            return set()
        s_low = s.lower()
        aliases = {s_low}
        if s_low.startswith('localhost:'):
            aliases.add('127.0.0.1:' + s_low[len('localhost:'):])
        elif s_low.startswith('127.0.0.1:'):
            aliases.add('localhost:' + s_low[len('127.0.0.1:'):])
        port_serial, emu_serial = get_serial_pair(s)
        if port_serial:
            ps_low = port_serial.lower()
            aliases.add(ps_low)
            if ps_low.startswith('127.0.0.1:'):
                aliases.add('localhost:' + ps_low[len('127.0.0.1:'):])
        if emu_serial:
            aliases.add(emu_serial.lower())
        if s_low.startswith('emulator-'):
            try:
                port = int(s_low[9:])
                aliases.add(f'127.0.0.1:{port + 1}')
                aliases.add(f'localhost:{port + 1}')
            except ValueError:
                pass
        elif s_low.startswith('127.0.0.1:') or s_low.startswith('localhost:'):
            try:
                port = int(s_low.split(':', 1)[1])
                if 5555 <= port <= 5585 and port % 2 == 1:
                    aliases.add(f'emulator-{port - 1}')
            except ValueError:
                pass
        return aliases

    @classmethod
    def _serials_match(cls, serial_a: str, serial_b: str, *, emulator_a: str = '', emulator_b: str = '') -> bool:
        aliases_a = cls._serial_aliases(serial_a)
        aliases_b = cls._serial_aliases(serial_b)
        if not aliases_a or not aliases_b:
            return False
        if aliases_a & aliases_b:
            return True
        if emulator_a in ('', 'auto', 'MuMuPlayer12') and emulator_b in ('', 'auto', 'MuMuPlayer12'):
            p1 = cls._local_serial_port(serial_a)
            p2 = cls._local_serial_port(serial_b)
            id1 = cls._mumu12_serial_to_id(serial_a)
            id2 = cls._mumu12_serial_to_id(serial_b)
            if p1 is not None and p2 is not None and id1 is not None and id1 == id2 and abs(p1 - p2) <= 2:
                return True
        return False

    @classmethod
    def _normalize_target_dict(cls, target) -> dict:
        if not isinstance(target, dict):
            return {'serial': '', 'emulator': '', 'name': '', 'path': ''}
        serial = cls._clean_info_str(target.get('serial', ''))
        if serial.lower() == 'auto':
            serial = ''
        emulator = cls._clean_info_str(target.get('emulator', ''))
        if emulator.lower() == 'auto':
            emulator = ''
        name = cls._clean_info_str(target.get('name', ''))
        path = cls._normalize_target_path(cls._clean_info_str(target.get('path', '')))
        return {
            'serial': serial,
            'emulator': emulator,
            'name': name,
            'path': path,
        }

    @classmethod
    def _lease_target_matches_device(cls, device_target: dict, lease_target) -> bool:
        if not isinstance(lease_target, dict):
            return False
        cur = cls._normalize_target_dict(device_target)
        lease = cls._normalize_target_dict(lease_target)

        cur_inst_key = (cur['emulator'], cur['name'], cur['path']) if (
            cur['emulator'] and cur['name'] and cur['path']
        ) else None
        lease_inst_key = (lease['emulator'], lease['name'], lease['path']) if (
            lease['emulator'] and lease['name'] and lease['path']
        ) else None

        if not (cur['serial'] or cur_inst_key) or not (lease['serial'] or lease_inst_key):
            return False

        # Every explicit identity field present on both sides must agree.
        if cur['emulator'] and lease['emulator'] and cur['emulator'] != lease['emulator']:
            return False
        if cur['name'] and lease['name'] and cur['name'] != lease['name']:
            return False
        if cur['path'] and lease['path'] and cur['path'] != lease['path']:
            return False

        serial_matched = False
        if cur['serial'] and lease['serial']:
            if not cls._serials_match(
                cur['serial'],
                lease['serial'],
                emulator_a=cur['emulator'],
                emulator_b=lease['emulator'],
            ):
                return False
            serial_matched = True

        inst_matched = (
            cur_inst_key is not None
            and lease_inst_key is not None
            and cur_inst_key == lease_inst_key
        )
        return serial_matched or inst_matched

    def _get_config_name(self) -> str:
        cfg = getattr(self, 'config', None)
        return self._clean_str(getattr(cfg, 'config_name', '')) if cfg is not None else ''

    def _build_device_target(self) -> dict:
        cfg = getattr(self, 'config', None)
        cfg_emu = getattr(cfg, 'Emulator', None) if cfg is not None else None
        cfg_info = getattr(cfg, 'EmulatorInfo', None) if cfg is not None else None

        dev_serial = self._clean_info_str(getattr(self, 'serial', ''))
        if dev_serial.lower() == 'auto':
            dev_serial = ''
        cfg_serial = self._clean_info_str(getattr(cfg_emu, 'Serial', '')) if cfg_emu is not None else ''
        if cfg_serial.lower() == 'auto':
            cfg_serial = ''
        cfg_emulator = self._clean_info_str(getattr(cfg_info, 'Emulator', '')) if cfg_info is not None else ''
        if cfg_emulator.lower() == 'auto':
            cfg_emulator = ''
        cfg_name = self._clean_info_str(getattr(cfg_info, 'Name', '')) if cfg_info is not None else ''
        cfg_path = self._clean_info_str(getattr(cfg_info, 'Path', '')) if cfg_info is not None else ''

        cached_inst = self.__dict__.get('emulator_instance')
        inst_serial = self._clean_info_str(getattr(cached_inst, 'serial', '')) if cached_inst is not None else ''
        if inst_serial.lower() == 'auto':
            inst_serial = ''
        inst_type = self._clean_info_str(getattr(cached_inst, 'type', '')) if cached_inst is not None else ''
        if inst_type.lower() == 'auto':
            inst_type = ''
        inst_name = self._clean_info_str(getattr(cached_inst, 'name', '')) if cached_inst is not None else ''
        inst_path = self._clean_info_str(getattr(cached_inst, 'path', '')) if cached_inst is not None else ''

        return {
            'serial': dev_serial or cfg_serial or inst_serial,
            'emulator': cfg_emulator or inst_type,
            'name': cfg_name or inst_name,
            'path': cfg_path or inst_path,
        }

    def _collect_device_identity(self):
        """
        Verify target device identity consistency and produce a comparable fingerprint.

        Returns:
            tuple[bool, str, dict, tuple]: `(ok, reason, target_dict, fingerprint)`
        """
        is_over_http = getattr(self, 'is_over_http', False) is True
        is_emulator = bool(getattr(self, 'is_emulator', False))
        cfg = getattr(self, 'config', None)
        cfg_emu = getattr(cfg, 'Emulator', None) if cfg is not None else None
        cfg_info = getattr(cfg, 'EmulatorInfo', None) if cfg is not None else None

        dev_serial = self._clean_info_str(getattr(self, 'serial', ''))
        if dev_serial.lower() == 'auto':
            dev_serial = ''
        cfg_serial = self._clean_info_str(getattr(cfg_emu, 'Serial', '')) if cfg_emu is not None else ''
        if cfg_serial.lower() == 'auto':
            cfg_serial = ''
        cfg_emulator = self._clean_info_str(getattr(cfg_info, 'Emulator', '')) if cfg_info is not None else ''
        if cfg_emulator.lower() == 'auto':
            cfg_emulator = ''
        cfg_name = self._clean_info_str(getattr(cfg_info, 'Name', '')) if cfg_info is not None else ''
        cfg_path = self._clean_info_str(getattr(cfg_info, 'Path', '')) if cfg_info is not None else ''
        norm_cfg_path = self._normalize_target_path(cfg_path)

        cached_inst = self.__dict__.get('emulator_instance')
        effective_serial = dev_serial or cfg_serial

        def _extract_inst_info(inst):
            if inst is None:
                return None, '', '', '', '', ''
            inst_serial = self._clean_info_str(getattr(inst, 'serial', ''))
            if inst_serial.lower() == 'auto':
                inst_serial = ''
            inst_type = self._clean_info_str(getattr(inst, 'type', ''))
            if inst_type.lower() == 'auto':
                inst_type = ''
            inst_name = self._clean_info_str(getattr(inst, 'name', ''))
            inst_path = self._clean_info_str(getattr(inst, 'path', ''))
            norm_inst_path = self._normalize_target_path(inst_path)
            inst_fingerprint = (inst_serial.lower(), inst_type, inst_name, norm_inst_path)
            return inst_fingerprint, inst_serial, inst_type, inst_name, inst_path, norm_inst_path

        def _build_identity(inst):
            inst_fingerprint, inst_serial, inst_type, inst_name, inst_path, norm_inst_path = _extract_inst_info(inst)
            target = {
                'serial': effective_serial or inst_serial,
                'emulator': cfg_emulator or inst_type,
                'name': cfg_name or inst_name,
                'path': cfg_path or inst_path,
            }
            fingerprint = (
                is_over_http,
                dev_serial.lower(),
                cfg_serial.lower(),
                cfg_emulator,
                cfg_name,
                norm_cfg_path,
                inst_fingerprint,
            )
            return target, fingerprint, inst_serial, inst_type, inst_name, norm_inst_path

        def _check_inst_mismatch(inst, inst_serial, inst_type, inst_name, norm_inst_path):
            if inst is None:
                return None
            if effective_serial:
                if hasattr(self, '_serial_matches_instance'):
                    if not self._serial_matches_instance(effective_serial, inst, configured_name=cfg_name):
                        return 'instance_serial_mismatch'
                elif inst_serial and not self._serials_match(
                    effective_serial, inst_serial, emulator_a=cfg_emulator, emulator_b=inst_type
                ):
                    return 'instance_serial_mismatch'
            if cfg_emulator and inst_type and inst_type != cfg_emulator:
                return 'instance_emulator_mismatch'
            if cfg_name and inst_name and inst_name != cfg_name:
                return 'instance_name_mismatch'
            if norm_cfg_path and norm_inst_path and norm_inst_path != norm_cfg_path:
                return 'instance_path_mismatch'
            return None

        target, fingerprint, inst_serial, inst_type, inst_name, norm_inst_path = _build_identity(cached_inst)

        if dev_serial and cfg_serial and not self._serials_match(
            dev_serial, cfg_serial, emulator_a=cfg_emulator, emulator_b=cfg_emulator
        ):
            return False, 'serial_config_mismatch', target, fingerprint

        if not is_over_http and not effective_serial:
            return False, 'serial_unconfirmed', target, fingerprint

        mismatch = _check_inst_mismatch(cached_inst, inst_serial, inst_type, inst_name, norm_inst_path)
        if mismatch is not None:
            return False, mismatch, target, fingerprint

        if is_emulator and not is_over_http:
            matcher = getattr(self, 'emulator_instance_matches_config', None)
            if callable(matcher):
                try:
                    if not matcher():
                        return False, 'target_unconfirmed', target, fingerprint
                except Exception as e:
                    logger.warning(f'Failed to confirm emulator target: {e}')
                    return False, 'target_check_error', target, fingerprint
                resolved_inst = self.__dict__.get('emulator_instance')
                if resolved_inst is not cached_inst:
                    target, fingerprint, inst_serial, inst_type, inst_name, norm_inst_path = _build_identity(resolved_inst)
                    mismatch = _check_inst_mismatch(resolved_inst, inst_serial, inst_type, inst_name, norm_inst_path)
                    if mismatch is not None:
                        return False, mismatch, target, fingerprint

        return True, 'ok', target, fingerprint

    def _is_stop_requested(self):
        """Return `(stopping, reason)` from config/device stop_event or BackendBridge."""
        cfg = getattr(self, 'config', None)
        stop_event = getattr(cfg, 'stop_event', None) if cfg is not None else None
        if stop_event is not None and callable(getattr(stop_event, 'is_set', None)):
            try:
                if stop_event.is_set():
                    return True, 'config_stop_event'
            except Exception:
                pass
        dev_stop_event = self.__dict__.get('stop_event')
        if (
            dev_stop_event is not None
            and dev_stop_event is not stop_event
            and callable(getattr(dev_stop_event, 'is_set', None))
        ):
            try:
                if dev_stop_event.is_set():
                    return True, 'device_stop_event'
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

    def _inspect_queue_lease(self, device_target=None, current_pid=None) -> dict:
        """
        Inspect emulator queue / device lease ownership without mutating runtime files.

        Checks config name, expected queue mode, halted/failed state, holder PID,
        device lease PID, closing flags, and target device identity.
        """
        config_name = self._get_config_name()
        custom_queue = self.__dict__.get('_emulator_queue')
        explicit_lease_expected = bool(self.__dict__.get('_lease_expected', False))
        expected_queue_mode = self._clean_str(self.__dict__.get('_expected_queue_mode', ''))
        pid = os.getpid() if current_pid is None else int(current_pid)
        is_over_http = getattr(self, 'is_over_http', False) is True
        if device_target is None and not is_over_http:
            device_target = self._build_device_target()

        def _result(status: str, queue_mode: str, *, holder_pid=None, lease_pid=None, lease_target=None):
            return {
                'status': status,
                'queue_mode': queue_mode,
                'config_name': config_name,
                'pid': pid,
                'holder_pid': holder_pid,
                'lease_pid': lease_pid,
                'lease_expected': explicit_lease_expected,
                'lease_target': lease_target,
            }

        if not config_name:
            if explicit_lease_expected or custom_queue is not None or expected_queue_mode in ('managed', 'lease_only'):
                return _result('config_missing', 'unknown')
            return _result('unmanaged', 'unmanaged')
        if config_name == 'template' and custom_queue is None:
            if explicit_lease_expected or expected_queue_mode in ('managed', 'lease_only'):
                return _result('lost', 'unknown')
            return _result('unmanaged', 'unmanaged')

        queue = custom_queue
        if queue is None:
            try:
                from module.scheduler.emulator_queue import emulator_queue
                queue = emulator_queue
            except Exception:
                return _result('unavailable', 'unknown')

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
                if explicit_lease_expected or expected_queue_mode in ('managed', 'lease_only'):
                    return _result('lost', 'unknown')
                return _result('unmanaged', 'unmanaged')

            with queue._lock():
                qcfg = queue.load_config()
                runtime = queue._load_runtime_locked()
        except Exception as e:
            logger.warning(f'Failed to inspect queue lease status for {config_name}: {e}')
            return _result('unavailable', 'unknown')

        managed = bool(qcfg.get('enabled', False)) and (
            qcfg.get('members') is None or config_name in qcfg.get('members')
        )
        holders = runtime.get('holders') if isinstance(runtime.get('holders'), dict) else {}
        leases = runtime.get('device_leases') if isinstance(runtime.get('device_leases'), dict) else {}
        holder = holders.get(config_name)
        lease = leases.get(config_name)
        lease_present = isinstance(lease, dict)
        holder_pid = self._parse_positive_pid(holder.get('pid')) if isinstance(holder, dict) else None
        lease_pid = self._parse_positive_pid(lease.get('pid')) if lease_present else None
        norm_lease_target = (
            self._normalize_target_dict(lease.get('target'))
            if lease_present and isinstance(lease.get('target'), dict)
            else None
        )

        if managed:
            actual_mode = 'managed'
        elif lease_present or explicit_lease_expected or custom_queue is not None:
            actual_mode = 'lease_only'
        else:
            actual_mode = 'unmanaged'

        if expected_queue_mode and actual_mode != expected_queue_mode:
            return _result(
                'queue_mode_mismatch',
                actual_mode,
                holder_pid=holder_pid,
                lease_pid=lease_pid,
                lease_target=norm_lease_target,
            )

        if managed:
            if runtime.get('halted', False):
                return _result('halted', actual_mode, holder_pid=holder_pid, lease_pid=lease_pid, lease_target=norm_lease_target)
            if config_name in (runtime.get('failures') or {}):
                return _result('failed', actual_mode, holder_pid=holder_pid, lease_pid=lease_pid, lease_target=norm_lease_target)
            if not isinstance(holder, dict):
                return _result('lost', actual_mode, holder_pid=holder_pid, lease_pid=lease_pid, lease_target=norm_lease_target)
            if holder.get('closing', False):
                return _result('closing', actual_mode, holder_pid=holder_pid, lease_pid=lease_pid, lease_target=norm_lease_target)
            if lease_present and lease.get('closing', False):
                return _result('closing', actual_mode, holder_pid=holder_pid, lease_pid=lease_pid, lease_target=norm_lease_target)
            if explicit_lease_expected and not lease_present:
                return _result('lost', actual_mode, holder_pid=holder_pid, lease_pid=lease_pid, lease_target=norm_lease_target)

            holder_pid_ok = holder_pid == pid
            lease_pid_ok = (lease_pid == pid) if lease_present else True
            if not holder_pid_ok and not lease_pid_ok:
                return _result('pid_mismatch', actual_mode, holder_pid=holder_pid, lease_pid=lease_pid, lease_target=norm_lease_target)
            if not holder_pid_ok:
                return _result('holder_pid_mismatch', actual_mode, holder_pid=holder_pid, lease_pid=lease_pid, lease_target=norm_lease_target)
            if not lease_pid_ok:
                return _result('lease_pid_mismatch', actual_mode, holder_pid=holder_pid, lease_pid=lease_pid, lease_target=norm_lease_target)

            if lease_present and device_target is not None:
                if not self._lease_target_matches_device(device_target, lease.get('target')):
                    return _result('target_mismatch', actual_mode, holder_pid=holder_pid, lease_pid=lease_pid, lease_target=norm_lease_target)
            return _result('held', actual_mode, holder_pid=holder_pid, lease_pid=lease_pid, lease_target=norm_lease_target)

        if lease_present:
            if lease.get('closing', False):
                return _result('closing', actual_mode, holder_pid=holder_pid, lease_pid=lease_pid, lease_target=norm_lease_target)
            if lease_pid != pid:
                return _result('lease_pid_mismatch', actual_mode, holder_pid=holder_pid, lease_pid=lease_pid, lease_target=norm_lease_target)
            if device_target is not None:
                if not self._lease_target_matches_device(device_target, lease.get('target')):
                    return _result('target_mismatch', actual_mode, holder_pid=holder_pid, lease_pid=lease_pid, lease_target=norm_lease_target)
            return _result('held', actual_mode, holder_pid=holder_pid, lease_pid=lease_pid, lease_target=norm_lease_target)
        if explicit_lease_expected or custom_queue is not None:
            return _result('lost', actual_mode, holder_pid=holder_pid, lease_pid=lease_pid, lease_target=norm_lease_target)
        return _result('unmanaged', actual_mode, holder_pid=holder_pid, lease_pid=lease_pid, lease_target=norm_lease_target)

    def _get_queue_lease_status(self) -> str:
        """
        Inspect emulator queue / device lease state without mutating runtime files.

        Returns:
            str: 'held', 'lost', 'closing', 'halted', 'failed', 'pid_mismatch',
                 'holder_pid_mismatch', 'lease_pid_mismatch', 'target_mismatch',
                 'config_missing', 'queue_mode_mismatch', 'unmanaged', or 'unavailable'
        """
        return self._inspect_queue_lease()['status']

    def _evaluate_fallback_guard(self, *, baseline=None) -> dict:
        """
        Evaluate stop signal, target device identity, config name, expected queue mode,
        current PID (both holder and device lease), and lease ownership without mutating state.
        """
        stop_requested, stop_intent = self._is_stop_requested()
        current_pid = os.getpid()
        if stop_requested:
            return {
                'stop_requested': True,
                'stop_intent': stop_intent,
                'ok': False,
                'reason': f'stop:{stop_intent}',
                'config_name': self._get_config_name(),
                'queue_mode': 'skipped_stopping',
                'lease_status': 'skipped_stopping',
                'pid': current_pid,
                'holder_pid': None,
                'lease_pid': None,
                'lease_expected': bool(self.__dict__.get('_lease_expected', False)),
                'device_target': None,
                'id_fingerprint': None,
                'lease_target': None,
            }

        id_ok, id_reason, device_target, id_fingerprint = self._collect_device_identity()
        is_over_http = getattr(self, 'is_over_http', False) is True
        lease_info = self._inspect_queue_lease(
            device_target=None if is_over_http else device_target,
            current_pid=current_pid,
        )

        ok = True
        reason = 'ok'
        if not id_ok:
            ok = False
            reason = f'device_identity:{id_reason}'
        elif lease_info['status'] not in ('held', 'unmanaged'):
            ok = False
            reason = f'lease:{lease_info["status"]}'
        elif baseline is not None:
            if lease_info['config_name'] != baseline['config_name']:
                ok = False
                reason = 'config_name_changed'
            elif lease_info['queue_mode'] != baseline['queue_mode']:
                ok = False
                reason = 'queue_mode_changed'
            elif lease_info['lease_expected'] != baseline['lease_expected']:
                ok = False
                reason = 'lease_expectation_changed'
            elif lease_info['pid'] != baseline['pid']:
                ok = False
                reason = 'pid_changed'
            elif id_fingerprint != baseline['id_fingerprint']:
                ok = False
                reason = 'device_identity_changed'
            elif lease_info['lease_target'] != baseline['lease_target']:
                ok = False
                reason = 'lease_target_changed'

        return {
            'stop_requested': False,
            'stop_intent': stop_intent,
            'ok': ok,
            'reason': reason,
            'config_name': lease_info['config_name'],
            'queue_mode': lease_info['queue_mode'],
            'lease_status': lease_info['status'],
            'pid': current_pid,
            'holder_pid': lease_info['holder_pid'],
            'lease_pid': lease_info['lease_pid'],
            'lease_expected': lease_info['lease_expected'],
            'device_target': device_target,
            'id_fingerprint': id_fingerprint,
            'lease_target': lease_info['lease_target'],
        }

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

    def _can_trigger_offline_restart(self, lease_status: str, *, identity_confirmed: bool = False):
        if lease_status != 'held':
            return False, f'lease_{lease_status}'
        err_cfg = getattr(getattr(self, 'config', None), 'Error', None)
        if not bool(getattr(err_cfg, 'HandleError', False)):
            return False, 'handle_error_disabled'
        if not bool(getattr(self, 'is_emulator', False)):
            return False, 'not_emulator'
        if not identity_confirmed:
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
        guard: dict = None,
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
        if isinstance(guard, dict):
            if guard.get('config_name'):
                parts.append(f'config={guard["config_name"]}')
            if guard.get('queue_mode'):
                parts.append(f'queue_mode={guard["queue_mode"]}')
            if guard.get('pid') is not None:
                parts.append(f'pid={guard["pid"]}')
            if guard.get('holder_pid') is not None:
                parts.append(f'holder_pid={guard["holder_pid"]}')
            if guard.get('lease_pid') is not None:
                parts.append(f'lease_pid={guard["lease_pid"]}')
            if guard.get('reason') and guard.get('reason') != 'ok':
                parts.append(f'guard={guard["reason"]}')
        if extra:
            parts.append(extra)
        return ', '.join(parts)

    def _validate_fallback_image(self, image, previous_image=None, guard_baseline=None):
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
            if guard_baseline is not None:
                mid_guard = self._evaluate_fallback_guard(baseline=guard_baseline)
                if mid_guard['stop_requested']:
                    self._invalidate_cached_image()
                    raise SchedulerStop
                if not mid_guard['ok']:
                    return None, f'ownership_lost:{mid_guard["reason"]}'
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

    def _clear_nemu_fallback_cooldown(self):
        self._nemu_retry_at = 0.0
        self._nemu_fallback_baseline = None

    def _handle_nemu_screenshot_failure(self, exc: NemuScreenshotRecoverableError, previous_image=None):
        self._invalidate_cached_image()
        self._clear_nemu_fallback_cooldown()
        consecutive = self._get_int_attr('_nemu_consecutive_failures', 0) + 1
        self._nemu_consecutive_failures = consecutive
        stage = getattr(exc, 'stage', 'capture') or 'capture'
        error_code = getattr(exc, 'error_code', None)
        pre_guard = self._evaluate_fallback_guard()
        stop_requested = pre_guard['stop_requested']
        stop_intent = pre_guard['stop_intent']
        lease_status = pre_guard['lease_status']

        if stop_requested:
            diag = self._format_nemu_diagnostics(
                stage=stage,
                error_code=error_code,
                online_status='skipped_stopping',
                lease_status=lease_status,
                stop_intent=stop_intent,
                consecutive=consecutive,
                guard=pre_guard,
            )
            logger.warning(f'MuMu IPC screenshot recoverable failure: {diag}')
            logger.info(f'MuMu IPC screenshot aborted due to stop intent: {diag}')
            raise SchedulerStop

        if not pre_guard['ok']:
            diag = self._format_nemu_diagnostics(
                stage=stage,
                error_code=error_code,
                online_status='skipped_ownership',
                lease_status=lease_status,
                stop_intent=stop_intent,
                consecutive=consecutive,
                guard=pre_guard,
            )
            logger.warning(f'MuMu IPC screenshot recoverable failure: {diag}')
            logger.critical(f'MuMu IPC screenshot aborted due to ownership guard: {diag}')
            raise RequestHumanTakeover(f'MuMu IPC screenshot aborted ({diag})')

        online_status = self._check_device_online()
        diag = self._format_nemu_diagnostics(
            stage=stage,
            error_code=error_code,
            online_status=online_status,
            lease_status=lease_status,
            stop_intent=stop_intent,
            consecutive=consecutive,
            guard=pre_guard,
        )
        logger.warning(f'MuMu IPC screenshot recoverable failure: {diag}')

        if online_status == 'offline':
            offline_guard = self._evaluate_fallback_guard(baseline=pre_guard)
            if offline_guard['stop_requested']:
                self._invalidate_cached_image()
                logger.info(
                    f'MuMu IPC offline handling aborted due to stop intent ({offline_guard["stop_intent"]}): {diag}'
                )
                raise SchedulerStop
            if not offline_guard['ok']:
                self._invalidate_cached_image()
                offline_diag = self._format_nemu_diagnostics(
                    stage=stage,
                    error_code=error_code,
                    online_status=online_status,
                    lease_status=offline_guard['lease_status'],
                    stop_intent=offline_guard['stop_intent'],
                    consecutive=consecutive,
                    guard=offline_guard,
                )
                logger.critical(
                    f'MuMu instance offline and restart aborted by ownership guard: {offline_diag}'
                )
                raise RequestHumanTakeover(f'MuMu instance offline ({offline_diag})')
            can_restart, restart_reason = self._can_trigger_offline_restart(
                offline_guard['lease_status'],
                identity_confirmed=True,
            )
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
            post_guard = self._evaluate_fallback_guard(baseline=pre_guard)
            if post_guard['stop_requested']:
                logger.info(
                    f'MuMu IPC ADB fallback aborted due to stop intent ({post_guard["stop_intent"]}): {diag}'
                )
                raise SchedulerStop
            if not post_guard['ok']:
                post_diag = self._format_nemu_diagnostics(
                    stage=stage,
                    error_code=error_code,
                    online_status='offline_during_adb',
                    lease_status=post_guard['lease_status'],
                    stop_intent=post_guard['stop_intent'],
                    consecutive=consecutive,
                    guard=post_guard,
                )
                logger.critical(
                    f'MuMu instance offline during ADB fallback and restart aborted by ownership guard: {post_diag}'
                )
                raise RequestHumanTakeover(
                    f'MuMu instance offline during ADB fallback ({post_diag})'
                ) from adb_err
            can_restart, restart_reason = self._can_trigger_offline_restart(
                post_guard['lease_status'],
                identity_confirmed=True,
            )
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

        validated, reason = self._validate_fallback_image(
            fallback_image,
            previous_image=previous_image,
            guard_baseline=pre_guard,
        )
        if validated is None:
            self._invalidate_cached_image()
            stop_now, stop_now_reason = self._is_stop_requested()
            if stop_now:
                logger.info(f'MuMu IPC ADB fallback aborted due to stop intent ({stop_now_reason}): {diag}')
                raise SchedulerStop
            logger.critical(f'MuMu IPC ADB fallback returned invalid frame ({reason}): {diag}')
            raise RequestHumanTakeover(f'MuMu IPC ADB fallback returned invalid frame ({diag}, adb={reason})')

        post_guard = self._evaluate_fallback_guard(baseline=pre_guard)
        if post_guard['stop_requested']:
            self._invalidate_cached_image()
            post_diag = self._format_nemu_diagnostics(
                stage=stage,
                error_code=error_code,
                online_status=online_status,
                lease_status=post_guard['lease_status'],
                stop_intent=post_guard['stop_intent'],
                consecutive=consecutive,
                guard=post_guard,
            )
            logger.info(f'MuMu IPC ADB fallback discarded frame due to stop intent after capture: {post_diag}')
            raise SchedulerStop
        if not post_guard['ok']:
            self._invalidate_cached_image()
            post_diag = self._format_nemu_diagnostics(
                stage=stage,
                error_code=error_code,
                online_status=online_status,
                lease_status=post_guard['lease_status'],
                stop_intent=post_guard['stop_intent'],
                consecutive=consecutive,
                guard=post_guard,
            )
            logger.critical(f'MuMu IPC ADB fallback discarded frame due to ownership loss after capture: {post_diag}')
            raise RequestHumanTakeover(f'MuMu IPC ADB fallback ownership changed after capture ({post_diag})')

        self._nemu_retry_at = time.monotonic() + NEMU_ADB_FALLBACK_COOLDOWN
        self._nemu_fallback_baseline = post_guard
        logger.warning(f'MuMu IPC screenshot degraded to ADB for {NEMU_ADB_FALLBACK_COOLDOWN}s: {diag}')
        return validated

    def _screenshot_nemu_adb_cooldown(self, previous_image=None):
        self._invalidate_cached_image()
        consecutive = self._get_int_attr('_nemu_consecutive_failures', 0)
        stored_baseline = self.__dict__.get('_nemu_fallback_baseline')
        pre_guard = self._evaluate_fallback_guard(baseline=stored_baseline)

        if pre_guard['stop_requested']:
            self._clear_nemu_fallback_cooldown()
            diag = self._format_nemu_diagnostics(
                stage='adb_cooldown',
                error_code='none',
                online_status='skipped_stopping',
                lease_status=pre_guard['lease_status'],
                stop_intent=pre_guard['stop_intent'],
                consecutive=consecutive,
                guard=pre_guard,
            )
            logger.info(f'MuMu ADB cooldown screenshot aborted due to stop intent: {diag}')
            raise SchedulerStop

        if not pre_guard['ok']:
            self._clear_nemu_fallback_cooldown()
            diag = self._format_nemu_diagnostics(
                stage='adb_cooldown',
                error_code='none',
                online_status='skipped_ownership',
                lease_status=pre_guard['lease_status'],
                stop_intent=pre_guard['stop_intent'],
                consecutive=consecutive,
                guard=pre_guard,
            )
            logger.critical(f'MuMu ADB cooldown screenshot aborted due to ownership guard: {diag}')
            raise RequestHumanTakeover(f'MuMu ADB cooldown screenshot aborted ({diag})')

        try:
            fallback_image = self.screenshot_adb()
        except SchedulerStop:
            self._invalidate_cached_image()
            self._clear_nemu_fallback_cooldown()
            raise
        except EmulatorNotRunningError as adb_err:
            self._invalidate_cached_image()
            post_guard = self._evaluate_fallback_guard(baseline=pre_guard)
            if post_guard['stop_requested']:
                self._clear_nemu_fallback_cooldown()
                raise SchedulerStop
            if not post_guard['ok']:
                self._clear_nemu_fallback_cooldown()
                post_diag = self._format_nemu_diagnostics(
                    stage='adb_cooldown',
                    error_code='none',
                    online_status='offline_during_adb',
                    lease_status=post_guard['lease_status'],
                    stop_intent=post_guard['stop_intent'],
                    consecutive=consecutive,
                    guard=post_guard,
                )
                logger.critical(
                    f'MuMu instance offline during ADB cooldown and restart aborted by ownership guard: {post_diag}'
                )
                raise RequestHumanTakeover(
                    f'MuMu instance offline during ADB cooldown ({post_diag})'
                ) from adb_err
            can_restart, restart_reason = self._can_trigger_offline_restart(
                post_guard['lease_status'],
                identity_confirmed=True,
            )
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
                self._clear_nemu_fallback_cooldown()
                raise SchedulerStop
            logger.critical(f'MuMu ADB cooldown screenshot failed ({type(adb_err).__name__}: {adb_err})')
            raise RequestHumanTakeover(
                f'MuMu ADB cooldown screenshot failed ({type(adb_err).__name__})'
            ) from adb_err

        validated, reason = self._validate_fallback_image(
            fallback_image,
            previous_image=previous_image,
            guard_baseline=pre_guard,
        )
        if validated is None:
            self._invalidate_cached_image()
            stop_now, _ = self._is_stop_requested()
            if stop_now:
                self._clear_nemu_fallback_cooldown()
                raise SchedulerStop
            logger.critical(f'MuMu ADB cooldown screenshot returned invalid frame ({reason})')
            raise RequestHumanTakeover(f'MuMu ADB cooldown screenshot invalid frame ({reason})')

        post_guard = self._evaluate_fallback_guard(baseline=pre_guard)
        if post_guard['stop_requested']:
            self._invalidate_cached_image()
            self._clear_nemu_fallback_cooldown()
            post_diag = self._format_nemu_diagnostics(
                stage='adb_cooldown',
                error_code='none',
                online_status='online',
                lease_status=post_guard['lease_status'],
                stop_intent=post_guard['stop_intent'],
                consecutive=consecutive,
                guard=post_guard,
            )
            logger.info(f'MuMu ADB cooldown discarded frame due to stop intent after capture: {post_diag}')
            raise SchedulerStop
        if not post_guard['ok']:
            self._invalidate_cached_image()
            self._clear_nemu_fallback_cooldown()
            post_diag = self._format_nemu_diagnostics(
                stage='adb_cooldown',
                error_code='none',
                online_status='online',
                lease_status=post_guard['lease_status'],
                stop_intent=post_guard['stop_intent'],
                consecutive=consecutive,
                guard=post_guard,
            )
            logger.critical(f'MuMu ADB cooldown discarded frame due to ownership loss after capture: {post_diag}')
            raise RequestHumanTakeover(f'MuMu ADB cooldown ownership changed after capture ({post_diag})')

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
                except SchedulerStop:
                    if method == 'nemu_ipc':
                        self._invalidate_cached_image()
                        self._clear_nemu_fallback_cooldown()
                    raise
                except RequestHumanTakeover:
                    if method == 'nemu_ipc':
                        self._invalidate_cached_image()
                        self._clear_nemu_fallback_cooldown()
                    raise
                else:
                    if method == 'nemu_ipc':
                        was_degraded = nemu_retry_at > 0 or self._get_int_attr('_nemu_consecutive_failures', 0) > 0
                        self._clear_nemu_fallback_cooldown()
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
