"""
Compatibility logger module wrapping Alasio's logger.

Legacy ALGS modules import `from module.logger import logger` and occasionally:
- call stdlib-style `logger.info('msg %s', arg)` (whereas `AlasioLogger` takes one event arg)
- call `set_file_logger` / `set_func_logger`
"""

from alasio.logger import logger as _alasio_logger

_FMT_METHODS = frozenset(('debug', 'info', 'warning', 'error', 'critical', 'raw'))


class _CompatLogger:
    """Thin proxy forwarding to AlasioLogger while supporting printf-style `%` args."""

    def __init__(self, target):
        self._target = target

    def _call_fmt(self, method_name, msg, *args, **kwargs):
        fn = getattr(self._target, method_name)
        if args:
            try:
                msg = msg % args
            except Exception:
                msg = f'{msg} {args}'
        return fn(msg, **kwargs)

    def __getattr__(self, item):
        if item in _FMT_METHODS:
            def wrapper(msg, *args, **kwargs):
                return self._call_fmt(item, msg, *args, **kwargs)
            return wrapper
        return getattr(self._target, item)


logger = _CompatLogger(_alasio_logger)

__all__ = ['logger', 'set_file_logger', 'set_func_logger']


def set_file_logger(name=''):
    """No-op compatibility shim; Alasio manages log files directly."""
    return None


def set_func_logger(func=None):
    """No-op compatibility shim; Alasio streams logs via its backend."""
    return None
