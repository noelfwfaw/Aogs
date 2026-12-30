"""Config write hooks keeping Device.EmulatorInfo synced with Device.Emulator.Serial."""

from __future__ import annotations


def _sync_emulator_info_for_serial(mod, config_name: str, serial) -> list:
    """Refill Device.EmulatorInfo from the resolved emulator instance, or reset to auto/empty."""
    from alasio.config.entry.model import ConfigSetEvent
    from alasio.logger import logger

    from module.device.platform.platform_base import resolve_emulator_info_for_serial

    try:
        resolved = resolve_emulator_info_for_serial(serial)
        if resolved is not None:
            events = [
                ConfigSetEvent(task='Device', group='EmulatorInfo', arg=k, value=v)
                for k, v in resolved.items()
            ]
            ok, info_resps = mod.config_batch_set(config_name, events, post_edit=False)
            if ok:
                logger.info(
                    f'[AlasioPatch] Synced Device.EmulatorInfo for "{config_name}" '
                    f'serial={serial!r} -> {resolved}'
                )
                return list(info_resps)
        reset_resps = mod.config_group_reset(
            config_name,
            ConfigSetEvent(task='Device', group='EmulatorInfo', arg='', value=None),
        )
        logger.info(
            f'[AlasioPatch] Reset Device.EmulatorInfo for "{config_name}" '
            f'(serial={serial!r} did not resolve to a unique emulator instance)'
        )
        return list(reset_resps or [])
    except Exception as e:
        logger.warning(
            f'[AlasioPatch] Failed to sync Device.EmulatorInfo for "{config_name}" '
            f'serial={serial!r}: {e}'
        )
        return []


def install_config_hooks() -> bool:
    """Idempotently hook ModLoader config mutations to sync Device.EmulatorInfo on Serial changes."""
    from alasio.config.entry.loader import ModLoader
    from alasio.logger import logger

    if getattr(ModLoader.gui_config_set, '_aogs_config_hooks_patched', False):
        return False

    orig_gui_config_set = ModLoader.gui_config_set
    orig_gui_config_batch_set = ModLoader.gui_config_batch_set
    orig_gui_config_group_reset = ModLoader.gui_config_group_reset
    orig_gui_config_reset = ModLoader.gui_config_reset

    def _patched_gui_config_set(self, mod_name, config_name, task_name, group_name, arg_name, value):
        success, responses = orig_gui_config_set(self, mod_name, config_name, task_name, group_name, arg_name, value)
        if success and task_name == 'Device' and group_name == 'Emulator' and arg_name == 'Serial':
            mod = self.dict_mod.get(mod_name)
            if mod is not None:
                new_serial = value
                for resp in responses:
                    if resp.task == 'Device' and resp.group == 'Emulator' and resp.arg == 'Serial':
                        new_serial = resp.value
                        break
                extra = _sync_emulator_info_for_serial(mod, config_name, new_serial)
                if extra:
                    responses = list(responses) + extra
        return success, responses

    def _patched_gui_config_batch_set(self, mod_name, config_name, events):
        success, responses = orig_gui_config_batch_set(self, mod_name, config_name, events)
        if success and events:
            serial_event = next(
                (e for e in events if e.task == 'Device' and e.group == 'Emulator' and e.arg == 'Serial'),
                None,
            )
            has_info = any(e.task == 'Device' and e.group == 'EmulatorInfo' for e in events)
            if serial_event is not None and not has_info:
                mod = self.dict_mod.get(mod_name)
                if mod is not None:
                    new_serial = serial_event.value
                    for resp in responses:
                        if resp.task == 'Device' and resp.group == 'Emulator' and resp.arg == 'Serial':
                            new_serial = resp.value
                            break
                    extra = _sync_emulator_info_for_serial(mod, config_name, new_serial)
                    if extra:
                        responses = list(responses) + extra
        return success, responses

    def _patched_gui_config_group_reset(self, mod_name, config_name, task_name, group_name):
        responses = orig_gui_config_group_reset(self, mod_name, config_name, task_name, group_name)
        if responses and task_name == 'Device' and group_name == 'Emulator':
            mod = self.dict_mod.get(mod_name)
            if mod is not None:
                extra = _sync_emulator_info_for_serial(mod, config_name, 'auto')
                if extra:
                    responses = list(responses) + extra
        return responses

    def _patched_gui_config_reset(self, mod_name, config_name, task_name, group_name, arg_name):
        resp = orig_gui_config_reset(self, mod_name, config_name, task_name, group_name, arg_name)
        if resp is not None and task_name == 'Device' and group_name == 'Emulator' and arg_name == 'Serial':
            mod = self.dict_mod.get(mod_name)
            if mod is not None:
                extra = _sync_emulator_info_for_serial(mod, config_name, resp.value)
                if extra:
                    try:
                        from alasio.backend.topic.config import _config_event

                        _config_event.on_config_event(config_name, extra)
                    except Exception as e:
                        logger.warning(
                            f'[AlasioPatch] Failed to broadcast EmulatorInfo reset for "{config_name}": {e}'
                        )
        return resp

    for fn in (
        _patched_gui_config_set,
        _patched_gui_config_batch_set,
        _patched_gui_config_group_reset,
        _patched_gui_config_reset,
    ):
        fn._aogs_config_hooks_patched = True

    ModLoader.gui_config_set = _patched_gui_config_set
    ModLoader.gui_config_batch_set = _patched_gui_config_batch_set
    ModLoader.gui_config_group_reset = _patched_gui_config_group_reset
    ModLoader.gui_config_reset = _patched_gui_config_reset
    return True
