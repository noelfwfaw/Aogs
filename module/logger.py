"""
Compatibility logger module wrapping Alasio's logger.

Legacy ALGS modules import `from module.logger import logger` and occasionally:
- call stdlib-style `logger.info('msg %s', arg)` (whereas `AlasioLogger` takes one event arg)
- call `set_file_logger` / `set_func_logger`

Also installs process-wide redaction on `AlasioLogger._emit` so sensitive config
values (such as `Error.OnePushConfig` tokens/webhooks) are redacted before being
written to stdout, log files, or the WebUI backend stream.
"""

import re

from alasio.logger import logger as _alasio_logger

_FMT_METHODS = frozenset(('debug', 'info', 'warning', 'error', 'critical', 'raw'))
_ONEPUSH_ASSIGN_RE = re.compile(
    r'((?:\b[A-Za-z0-9_]+\.)?(?:Error[._])?OnePushConfig'
    r'(?:\x1b\[[0-9;]*m)*\s*=\s*(?:\x1b\[[0-9;]*m)*)'
)
_ANSI_CSI_RE = re.compile(r'\x1b\[[0-9;]*m')
_NEXT_KV_RE = re.compile(r',\s*[A-Za-z_][A-Za-z0-9_.]*=')
_REDACTED_VALUE = "'<redacted>'"


def _consume_ansi(text, pos):
    m = _ANSI_CSI_RE.match(text, pos)
    return m.end() if m else pos


def _scan_sensitive_value_end(text, pos):
    """Return `(end_pos, replacement)` for the assigned value starting at `pos`."""
    n = len(text)
    if pos >= n:
        return pos, _REDACTED_VALUE

    # Escaped quote inside a list/string repr, e.g. ['Device.Error.OnePushConfig=\'provider: ...\'']
    if text[pos] == '\\' and pos + 1 < n and text[pos + 1] in ("'", '"'):
        q = text[pos + 1]
        i = pos + 2
        while i < n:
            if text[i] == '\\':
                if i + 1 < n and text[i + 1] == q:
                    return _consume_ansi(text, i + 2), f'\\{q}<redacted>\\{q}'
                i += 2
                continue
            i += 1
        return n, f'\\{q}<redacted>\\{q}'

    # Python triple-quoted or single-quoted string repr
    if text[pos] in ("'", '"'):
        q = text[pos]
        if text[pos:pos + 3] == q * 3:
            delim = q * 3
            i = pos + 3
            while i < n:
                if text[i] == '\\':
                    i += 2
                    continue
                if text[i:i + 3] == delim:
                    return _consume_ansi(text, i + 3), _REDACTED_VALUE
                i += 1
            return n, _REDACTED_VALUE

        i = pos + 1
        while i < n:
            ch = text[i]
            if ch == '\\':
                i += 2
                continue
            if ch == q:
                return _consume_ansi(text, i + 1), _REDACTED_VALUE
            i += 1
        return n, _REDACTED_VALUE

    # Bracketed containers: dict/list/tuple repr
    if text[pos] in ('{', '[', '('):
        pairs = {'{': '}', '[': ']', '(': ')'}
        stack = [pairs[text[pos]]]
        i = pos + 1
        quote = None
        while i < n and stack:
            ch = text[i]
            if quote is not None:
                if ch == '\\':
                    i += 2
                    continue
                if ch == quote:
                    quote = None
                i += 1
                continue
            if ch in ("'", '"'):
                quote = ch
            elif ch in pairs:
                stack.append(pairs[ch])
            elif ch == stack[-1]:
                stack.pop()
            i += 1
        return _consume_ansi(text, i), _REDACTED_VALUE

    # Unquoted scalar value: stop at next `key=`, closing container, newline, or EOF
    m_next = _NEXT_KV_RE.search(text, pos)
    end = m_next.start() if m_next else n
    for delim in ('\n', ']', '}'):
        idx = text.find(delim, pos, end)
        if idx != -1:
            end = idx
    return end, _REDACTED_VALUE


def redact_sensitive_log_text(text):
    """Mask assigned `OnePushConfig` values while keeping field names and surrounding logs intact."""
    if not isinstance(text, str) or 'OnePushConfig' not in text:
        return text

    parts = []
    cursor = 0
    changed = False
    n = len(text)
    while cursor < n:
        match = _ONEPUSH_ASSIGN_RE.search(text, cursor)
        if match is None:
            parts.append(text[cursor:])
            break
        parts.append(text[cursor:match.end()])
        val_end, replacement = _scan_sensitive_value_end(text, match.end())
        parts.append(replacement)
        cursor = val_end
        changed = True
    return ''.join(parts) if changed else text


def install_log_redaction():
    """Idempotently wrap `AlasioLogger._emit` to redact sensitive config fields."""
    logger_cls = type(_alasio_logger)
    if getattr(logger_cls, '_aogs_redaction_installed', False):
        return False

    orig_emit = logger_cls._emit

    def _redacting_emit(self, text_rich, text_plain, backend_event):
        redacted_plain = redact_sensitive_log_text(text_plain)
        if text_rich == text_plain:
            redacted_rich = redacted_plain
        else:
            redacted_rich = redact_sensitive_log_text(text_rich)

        if isinstance(backend_event, dict):
            new_event = backend_event
            for key in ('m', 'e'):
                val = backend_event.get(key)
                if isinstance(val, str):
                    redacted_val = redact_sensitive_log_text(val)
                    if redacted_val != val:
                        if new_event is backend_event:
                            new_event = backend_event.copy()
                        new_event[key] = redacted_val
            backend_event = new_event

        return orig_emit(self, redacted_rich, redacted_plain, backend_event)

    logger_cls._emit = _redacting_emit
    logger_cls._aogs_redaction_installed = True
    return True


install_log_redaction()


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

__all__ = [
    'install_log_redaction',
    'logger',
    'redact_sensitive_log_text',
    'set_file_logger',
    'set_func_logger',
]


def set_file_logger(name=''):
    """No-op compatibility shim; Alasio manages log files directly."""
    return None


def set_func_logger(func=None):
    """No-op compatibility shim; Alasio streams logs via its backend."""
    return None
