import sys
import typing as t

from pydantic import BaseModel

from module.base.decorator import cached_property, del_cached_property
from module.device.connection import Connection
from module.device.method.utils import get_serial_pair
from module.device.platform.emulator_base import EmulatorInstanceBase, EmulatorManagerBase, remove_duplicated_path
from module.logger import logger
from module.base.grids import SelectedGrids


class EmulatorInfo(BaseModel):
    emulator: str = ''
    name: str = ''
    path: str = ''

    # For APIs of chinac.com, a phone cloud platform.
    # access_key: SecretStr = ''
    # secret: SecretStr = ''


def _local_port(serial: str) -> t.Optional[int]:
    """Return TCP port for a loopback serial (`127.0.0.1:<port>` or `localhost:<port>`)."""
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


def serial_to_id(serial: str):
    """
    Predict instance ID from serial
    E.g.
        "127.0.0.1:16384" -> 0
        "127.0.0.1:16416" -> 1
        Port from 16414 to 16418 -> 1

    Returns:
        int: instance_id, or None if failed to predict
    """
    try:
        port = int(serial.split(':')[1])
    except (IndexError, ValueError):
        return None
    index, offset = divmod(port - 16384 + 16, 32)
    offset -= 16
    if 0 <= index < 32 and offset in [-2, -1, 0, 1, 2]:
        return index
    else:
        return None


def resolve_emulator_info_for_serial(
        serial: str,
        instances: t.Optional[t.Iterable[EmulatorInstanceBase]] = None,
) -> t.Optional[dict]:
    """Resolve unique local emulator identity (`Emulator`, `Name`, `Path`) for one ADB serial.

    Returns None when serial is empty/`auto`, non-Windows (unless `instances` is supplied),
    no instance matches, or multiple instances match ambiguously.
    """
    serial_str = str(serial or '').strip()
    if not serial_str or serial_str.lower() == 'auto':
        return None
    port_serial, _ = get_serial_pair(serial_str)
    search_serial = port_serial or serial_str

    if instances is None:
        if sys.platform != 'win32':
            return None
        try:
            from module.device.platform.emulator_windows import EmulatorManager
            instances = EmulatorManager().all_emulator_instances
        except Exception as e:
            logger.warning(f'Failed to scan emulator instances for serial "{serial_str}": {e}')
            return None

    grid = SelectedGrids(list(instances))
    if not grid:
        return None

    instance = None
    select = grid.select(serial=search_serial)
    if select.count == 1:
        instance = select[0]
    elif select.count == 0:
        instance_id = serial_to_id(search_serial)
        if instance_id is not None:
            mumu_matches = [
                inst for inst in grid
                if getattr(inst, 'MuMuPlayer12_id', None) == instance_id
            ]
            if len(mumu_matches) == 1 and PlatformBase._serial_matches_instance(search_serial, mumu_matches[0]):
                instance = mumu_matches[0]
    else:
        instance_id = serial_to_id(search_serial)
        if instance_id is not None:
            mumu_matches = [
                inst for inst in grid
                if getattr(inst, 'MuMuPlayer12_id', None) == instance_id
            ]
            if len(mumu_matches) == 1:
                instance = mumu_matches[0]

    if instance is None:
        return None
    return {
        'Emulator': str(getattr(instance, 'type', '') or 'auto'),
        'Name': str(getattr(instance, 'name', '') or ''),
        'Path': str(getattr(instance, 'path', '') or ''),
    }


class PlatformBase(Connection, EmulatorManagerBase):
    """
    Base interface of a platform, platform can be various operating system or phone clouds.
    For each `Platform` class, the following APIs must be implemented.
    - all_emulators()
    - all_emulator_instances()
    - emulator_start()
    - emulator_stop()
    """

    def emulator_start(self):
        """
        Start a emulator, until startup completed.
        - Retry is required.
        - Using bored sleep to wait startup is forbidden.
        """
        logger.info(f'Current platform {sys.platform} does not support emulator_start, skip')

    def emulator_stop(self):
        """
        Stop a emulator.
        """
        logger.info(f'Current platform {sys.platform} does not support emulator_stop, skip')

    def mumu_app_launch(self, package_name: str) -> bool:
        return False

    def mumu_app_close(self, package_name: str) -> bool:
        return False

    @staticmethod
    def _parse_emulator_info(value):
        if isinstance(value, str):
            value = value.strip().replace('\n', '')
            if value in ['None', 'False', 'True']:
                value = ''
            return value
        return ''

    def get_emulator_target(self, config=None):
        """Return the configured serial, type, name and path of one emulator target."""
        config = self.config if config is None else config
        emulator_info = getattr(config, 'EmulatorInfo', None)
        emulator_cfg = getattr(config, 'Emulator', None)
        emulator = self._parse_emulator_info(getattr(emulator_info, 'Emulator', ''))
        if emulator == 'auto':
            emulator = ''
        return (
            self._parse_emulator_info(getattr(emulator_cfg, 'Serial', '')),
            emulator,
            self._parse_emulator_info(getattr(emulator_info, 'Name', '')),
            self._parse_emulator_info(getattr(emulator_info, 'Path', '')),
        )

    @staticmethod
    def _serial_matches_instance(
            serial: str,
            instance: EmulatorInstanceBase,
            configured_name: str = '',
    ) -> bool:
        """Match a configured serial to an instance, allowing MuMu12 loopback ±2 port drift."""
        if not serial or instance is None:
            return False
        inst_serial = getattr(instance, 'serial', '')
        port_serial, _ = get_serial_pair(serial)
        if inst_serial in (serial, port_serial):
            return True
        if getattr(instance, 'type', '') == 'MuMuPlayer12':
            cfg_port = _local_port(serial)
            inst_port = _local_port(inst_serial)
            if cfg_port is None or inst_port is None or abs(inst_port - cfg_port) > 2:
                return False
            cfg_id = serial_to_id(serial)
            inst_id = serial_to_id(inst_serial)
            if cfg_id is None or inst_id is None or cfg_id != inst_id:
                return False
            if configured_name:
                return getattr(instance, 'name', '') == configured_name
            mumu_id = getattr(instance, 'MuMuPlayer12_id', None)
            return mumu_id is None or mumu_id == cfg_id
        return False

    def emulator_instance_matches_config(self):
        """Confirm the cached instance is the emulator described by the config."""
        serial, emulator, name, path = self.get_emulator_target()
        if not serial or serial == 'auto':
            return False
        instance = self.emulator_instance
        if instance is None:
            return False
        if not self._serial_matches_instance(serial, instance, configured_name=name):
            return False
        if emulator and instance.type != emulator:
            return False
        if name and instance.name != name:
            return False
        if path and instance.path != path:
            return False
        return True

    @cached_property
    def emulator_info(self) -> EmulatorInfo:
        emulator = self._parse_emulator_info(self.config.EmulatorInfo.Emulator)
        if emulator == 'auto':
            emulator = ''

        return EmulatorInfo(
            emulator=emulator,
            name=self._parse_emulator_info(self.config.EmulatorInfo.Name),
            path=self._parse_emulator_info(self.config.EmulatorInfo.Path),
        )

    @cached_property
    def emulator_instance(self) -> t.Optional[EmulatorInstanceBase]:
        """
        Returns:
            EmulatorInstanceBase: Emulator instance or None
        """
        self._emulator_instance_mismatch = None
        data = self.emulator_info
        old_info = dict(
            emulator=data.emulator,
            path=data.path,
            name=data.name,
        )
        # Redirect emulator-5554 to 127.0.0.1:5555
        serial = self.serial
        port_serial, _ = get_serial_pair(self.serial)
        if port_serial is not None:
            serial = port_serial

        instance = self.find_emulator_instance(
            serial=serial,
            name=data.name,
            path=data.path,
            emulator=data.emulator,
        )

        # Explicit identity fields must not be overwritten by a serial-only match.
        if instance is not None and (
                (data.emulator and instance.type != data.emulator)
                or (data.name and instance.name != data.name)
                or (data.path and instance.path != data.path)
        ):
            self._emulator_instance_mismatch = (instance, data)
            logger.warning(
                f'Emulator instance does not match configured target: found {instance}, '
                f'configured EmulatorInfo(emulator="{data.emulator}", name="{data.name}", path="{data.path}"). '
                f'If you changed Emulator.Serial, reset EmulatorInfo to auto/empty.'
            )
            return None

        # Write complete emulator data
        if instance is not None:
            new_info = dict(
                emulator=instance.type,
                path=instance.path,
                name=instance.name,
            )
            if new_info != old_info:
                with self.config.batch_set():
                    self.config.EmulatorInfo.Emulator = instance.type
                    self.config.EmulatorInfo.Name = instance.name
                    self.config.EmulatorInfo.Path = instance.path
                del_cached_property(self, 'emulator_info')

        return instance

    def find_emulator_instance(
            self,
            serial: str,
            name: str = None,
            path: str = None,
            emulator: str = None
    ) -> t.Optional[EmulatorInstanceBase]:
        """
        Args:
            serial: Serial like "127.0.0.1:5555"
            name: Instance name like "Nougat64"
            path: Emulator install path like "C:/Program Files/BlueStacks_nxt/HD-Player.exe"
            emulator: Emulator type defined in Emulator class, like "BlueStacks5"

        Returns:
            EmulatorInstance: Emulator instance or None if no instances not found.
        """
        logger.hr('Find emulator instance', level=2)
        instances = SelectedGrids(self.all_emulator_instances)
        for instance in instances:
            logger.info(instance)
        search_args = dict(serial=serial)

        # Search by serial
        select = instances.select(**search_args)
        if select.count == 0:
            instance_id = serial_to_id(serial)
            if instance_id is not None:
                mumu_select = instances.select(MuMuPlayer12_id=instance_id)
                if mumu_select.count == 1 and self._serial_matches_instance(
                    serial, mumu_select[0], configured_name=name or ''
                ):
                    instance = mumu_select[0]
                    logger.hr('Emulator instance', level=2)
                    logger.info(f'Found emulator instance: {instance}')
                    return instance
            logger.warning(f'No emulator instance with {search_args}, serial invalid')
            return None
        if select.count == 1:
            instance = select[0]
            logger.hr('Emulator instance', level=2)
            logger.info(f'Found emulator instance: {instance}')
            return instance

        # Additional fixup for MuMu12
        # MuMu12 may have 127.0.0.1:7555 in vbox config but user setting serial=127.0.0.1:16xxx
        # If that happens, we check if serial pairs with instance_id
        instance_id = serial_to_id(self.serial)
        if instance_id is not None:
            select = instances.select(MuMuPlayer12_id=instance_id)
            # No logs for if select.count == 1:
            # because this is just a trial
            if select.count == 1:
                instance = select[0]
                logger.hr('Emulator instance', level=2)
                logger.info(f'Found emulator instance: {instance}')
                return instance

        # search by emulator type first, which is the easiest setting for user to setup, so more trustworthy
        # Multiple instances in given serial, name and path, search by emulator
        if emulator:
            search_args['type'] = emulator
            select = instances.select(**search_args)
            if select.count == 0:
                logger.warning(f'No emulator instances with {search_args}, type invalid')
                search_args.pop('type')
            elif select.count == 1:
                instance = select[0]
                logger.hr('Emulator instance', level=2)
                logger.info(f'Found emulator instance: {instance}')
                return instance

        # Multiple instances in given serial, search by name
        if name:
            search_args['name'] = name
            select = instances.select(**search_args)
            if select.count == 0:
                logger.warning(f'No emulator instances with {search_args}, name invalid')
                search_args.pop('name')
            elif select.count == 1:
                instance = select[0]
                logger.hr('Emulator instance', level=2)
                logger.info(f'Found emulator instance: {instance}')
                return instance

        # Multiple instances in given serial and name, search by path
        if path:
            search_args['path'] = path
            select = instances.select(**search_args)
            if select.count == 0:
                logger.warning(f'No emulator instances with {search_args}, path invalid')
                search_args.pop('path')
            elif select.count == 1:
                instance = select[0]
                logger.hr('Emulator instance', level=2)
                logger.info(f'Found emulator instance: {instance}')
                return instance

        # Still too many instances, search from running emulators
        running = remove_duplicated_path(list(self.iter_running_emulator()))
        logger.info('Running emulators')
        for exe in running:
            logger.info(exe)
        if len(running) == 1:
            logger.info('Only one running emulator')
            # Same as searching path
            search_args['path'] = running[0]
            select = instances.select(**search_args)
            if select.count == 0:
                logger.warning(f'No emulator instances with {search_args}, path invalid')
                search_args.pop('path')
            elif select.count == 1:
                instance = select[0]
                logger.hr('Emulator instance', level=2)
                logger.info(f'Found emulator instance: {instance}')
                return instance

        # Still too many instances
        logger.warning(f'Found multiple emulator instances with {search_args}')
        return None
