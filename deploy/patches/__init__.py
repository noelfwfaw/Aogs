"""Modular runtime patches for upstream Alasio 2.0.12 backend."""

from __future__ import annotations


def install_alasio_patches() -> bool:
    """Idempotently patch Alasio's ``ScanTable`` and mount Aogs's queue UI overlay."""
    from alasio.logger import logger

    from deploy.patches.config_hooks import install_config_hooks
    from deploy.patches.electron_auth import install_backend_electron_auth_patches
    from deploy.patches.overlay import _install_frontend_overlay_patches
    from deploy.patches.scan_table import install_scan_table_patches
    from deploy.patches.serial_hooks import _install_worker_serial_hooks

    changed = False
    if install_backend_electron_auth_patches():
        logger.info('[AlasioPatch] Installed Electron token rotation & stdout isolation patches')
        changed = True

    if install_scan_table_patches():
        logger.info('[AlasioPatch] Installed ScanTable config_rename/config_del patches')
        changed = True

    if install_config_hooks():
        logger.info('[AlasioPatch] Installed ModLoader Device.EmulatorInfo sync hooks')
        changed = True

    if _install_worker_serial_hooks():
        logger.info('[AlasioPatch] Installed WorkerManager serial queue hooks')
        changed = True

    if _install_frontend_overlay_patches():
        logger.info('[AlasioPatch] Installed Aogs queue API and frontend overlay patches')
        changed = True

    return changed


__all__ = ['install_alasio_patches']
