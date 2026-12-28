"""
Compatibility logger module re-exporting Alasio's logger.

Legacy ALGS modules import `from module.logger import logger` and occasionally
call `set_file_logger` / `set_func_logger`.
"""

from alasio.logger import logger

__all__ = ['logger', 'set_file_logger', 'set_func_logger']


def set_file_logger(name=''):
    """No-op compatibility shim; Alasio manages log files directly."""
    return None


def set_func_logger(func=None):
    """No-op compatibility shim; Alasio streams logs via its backend."""
    return None
