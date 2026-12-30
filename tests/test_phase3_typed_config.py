"""Phase 3 tests: typed Alasio config migration, Storage JSON bridge, StubConfig, and AST audit."""

import ast
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from alasio.config.base import AlasioConfigBase
from alasio.db.conn import SQLITE_POOL
from alasio.ext import env

from module.config._index.config_generated import ConfigGenerated
from module.config.config import Config
from tests.helpers import StubConfig, make_config

REPO_ROOT = Path(__file__).resolve().parent.parent

EXTRA_GROUPS = {
    'Emulator',
    'EmulatorInfo',
    'Error',
    'Optimization',
    'Game',
    'IdleOptimization',
    'DropRecord',
    'Scheduler',
    'Storage',
}
KNOWN_GROUPS = set(ConfigGenerated.__annotations__.keys()) | EXTRA_GROUPS
GROUP_PREFIXES = tuple(f'{g}_' for g in sorted(KNOWN_GROUPS, key=len, reverse=True))


# ---------------------------------------------------------------------------
# 1. Config 3-arg cross_get Storage.Storage JSON deserialization
# ---------------------------------------------------------------------------


class TestStorageCrossGetDeserialization:
    def test_template_storage_returns_dict(self):
        cfg = Config('template')
        assert cfg.cross_get('CrosscoreBase', 'Storage', 'Storage', default={}) == {}

    def test_blank_and_invalid_json_return_default(self):
        cfg = Config('template')
        sentinel = {'fallback': True}

        with patch.object(AlasioConfigBase, 'cross_get', return_value=''):
            assert cfg.cross_get('CrosscoreBase', 'Storage', 'Storage', default=sentinel) == sentinel

        with patch.object(AlasioConfigBase, 'cross_get', return_value='   \n\t  '):
            assert cfg.cross_get('CrosscoreBase', 'Storage', 'Storage', default=sentinel) == sentinel

        with patch.object(AlasioConfigBase, 'cross_get', return_value='{not-valid-json'):
            assert cfg.cross_get('CrosscoreBase', 'Storage', 'Storage', default=sentinel) == sentinel

        with patch.object(AlasioConfigBase, 'cross_get', return_value='{"ok": 42}'):
            assert cfg.cross_get('CrosscoreBase', 'Storage', 'Storage', default={}) == {'ok': 42}

    def test_keyword_args_deserialize_and_preserve_call_signature(self):
        cfg = Config('template')
        with patch.object(AlasioConfigBase, 'cross_get', return_value='{"a": 1}') as mock_get:
            res = cfg.cross_get(task='CrosscoreBase', group='Storage', arg='Storage', default={})
            assert res == {'a': 1}
            mock_get.assert_called_once_with(
                task='CrosscoreBase', group='Storage', arg='Storage', default={}
            )

    def test_sqlite_roundtrip_with_four_arg_cross_set(self, tmp_path):
        config_name = '_tmp_phase3_storage_roundtrip'
        db_path = REPO_ROOT / 'config' / f'{config_name}.db'
        for p in (db_path, db_path.with_suffix('.db-wal'), db_path.with_suffix('.db-shm')):
            p.unlink(missing_ok=True)
        orig_root = env.PROJECT_ROOT
        try:
            env.set_project_root(str(REPO_ROOT))
            payload = {'team': 2, 'last_run': '2026-12-29T08:00:00', 'items': ['a', 'b']}
            cfg = Config(config_name)
            cfg.cross_set('CrosscoreBase', 'Storage', 'Storage', payload)

            reloaded = Config(config_name)
            assert reloaded.cross_get('CrosscoreBase', 'Storage', 'Storage', default={}) == payload

            # Non-empty valid JSON string roundtrip via raw storage
            reloaded.cross_set('CrosscoreBase', 'Storage', 'Storage', json.dumps({'x': 9}))
            reloaded2 = Config(config_name)
            assert reloaded2.cross_get('CrosscoreBase', 'Storage', 'Storage', default={}) == {'x': 9}
        finally:
            SQLITE_POOL.release_all()
            env.set_project_root(str(orig_root))
            for p in (db_path, db_path.with_suffix('.db-wal'), db_path.with_suffix('.db-shm')):
                p.unlink(missing_ok=True)


# ---------------------------------------------------------------------------
# 2. StubConfig / make_config unit tests
# ---------------------------------------------------------------------------


class TestStubConfig:
    def test_typed_nested_read_write_and_batch_set(self):
        cfg = make_config(
            Emulator={'Serial': '127.0.0.1:16384', 'ControlMethod': 'MaaTouch'},
            Error={'HandleError': True},
            scheduler_priority='TaskA > TaskB',
        )
        assert isinstance(cfg, StubConfig)
        assert isinstance(cfg.Emulator, SimpleNamespace)
        assert cfg.Emulator.Serial == '127.0.0.1:16384'
        assert cfg.Error.HandleError is True
        assert cfg.SCHEDULER_PRIORITY == 'TaskA > TaskB'

        with cfg.batch_set():
            cfg.Emulator.Serial = '127.0.0.1:16416'
        assert cfg.Emulator.Serial == '127.0.0.1:16416'

        assert isinstance(cfg.task_delay, Mock)
        assert isinstance(cfg.task_stop, Mock)
        assert isinstance(cfg.override, Mock)

    def test_three_arg_cross_get_and_four_arg_cross_set(self):
        cfg = make_config(
            tasks={
                'CrosscoreBase': {
                    'Storage': {'Storage': {'team': 1}},
                },
            }
        )
        assert cfg.cross_get('CrosscoreBase', 'Storage', 'Storage', default={}) == {'team': 1}
        assert cfg.cross_get('MissingTask', 'Storage', 'Storage', default={'d': 1}) == {'d': 1}
        assert cfg.cross_get('CrosscoreBase', 'MissingGroup', 'Arg', default=False) is False

        cfg.cross_set('CrosscoreBase', 'Storage', 'Storage', {'team': 3})
        assert cfg.cross_get('CrosscoreBase', 'Storage', 'Storage', default={}) == {'team': 3}

        cfg.cross_set('LostswordRedeem', 'Coupon', 'ClearRecord', False)
        assert cfg.cross_get('LostswordRedeem', 'Coupon', 'ClearRecord', default=True) is False

    def test_legacy_group_arg_raises_attribute_error(self):
        cfg = make_config(
            Emulator={'Serial': '127.0.0.1:16384'},
            Error={'HandleError': True},
        )
        with pytest.raises(AttributeError):
            _ = cfg.Emulator_Serial
        with pytest.raises(AttributeError):
            _ = cfg.Error_HandleError


# ---------------------------------------------------------------------------
# 3. Phase 3 AST audit across module/**/*.py
# ---------------------------------------------------------------------------


def _iter_module_py_files():
    module_dir = REPO_ROOT / 'module'
    for path in sorted(module_dir.rglob('*.py')):
        rel = path.relative_to(REPO_ROOT)
        if rel.parts[:2] == ('module', 'config'):
            continue
        if path.name.startswith('assets') and path.suffix == '.py':
            continue
        yield path, rel.as_posix()


def _matches_legacy_group_prefix(text):
    if not text or text.isupper():
        return False
    return text.startswith(GROUP_PREFIXES)


def _extract_attr_name_candidates(node):
    """Collect constant string fragments from getattr/setattr/hasattr 2nd arg."""
    candidates = []
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        candidates.append(node.value)
    elif isinstance(node, ast.JoinedStr):
        parts = []
        for value in node.values:
            if isinstance(value, ast.Constant) and isinstance(value.value, str):
                parts.append(value.value)
                candidates.append(value.value)
        if parts:
            candidates.append(''.join(parts))
    elif isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Mod)):
        candidates.extend(_extract_attr_name_candidates(node.left))
        if isinstance(node.op, ast.Add):
            candidates.extend(_extract_attr_name_candidates(node.right))
    return candidates


DEPLOY_YAML_DATA_ALLOWLIST = {
    ('module/webui/remote_access.py', '_get_deploy_model'),
}


def _audit_source(source, rel_path):
    tree = ast.parse(source, filename=rel_path)
    violations = []

    def _visit(node, enclosing_func=None):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            enclosing_func = node.name
        elif isinstance(node, ast.Attribute):
            attr = node.attr
            # 1) Legacy Group_Arg attribute access (excluding ALL-CAPS constants)
            if attr and attr[0].isupper() and '_' in attr and not attr.isupper():
                group = attr.split('_', 1)[0]
                if group in KNOWN_GROUPS:
                    violations.append(
                        f'{rel_path}:{node.lineno}: legacy attribute access `.{attr}`'
                    )

            # 2) Legacy .multi_set attribute access
            if attr == 'multi_set':
                violations.append(
                    f'{rel_path}:{node.lineno}: legacy `.multi_set` access'
                )

            # 3) Legacy config.data / cfg.data attribute access (except explicit DeployConfig helper)
            if attr == 'data' and (rel_path, enclosing_func) not in DEPLOY_YAML_DATA_ALLOWLIST:
                val = node.value
                is_cfg = (
                    (isinstance(val, ast.Name) and val.id in ('config', 'cfg'))
                    or (isinstance(val, ast.Attribute) and val.attr in ('config', 'cfg'))
                )
                if is_cfg:
                    violations.append(
                        f'{rel_path}:{node.lineno}: legacy `{ast.unparse(val)}.data` access'
                    )

        elif isinstance(node, ast.Call):
            func = node.func
            # 4) getattr/setattr/hasattr targeting <Group>_*
            if isinstance(func, ast.Name) and func.id in ('getattr', 'setattr', 'hasattr'):
                if len(node.args) >= 2:
                    for cand in _extract_attr_name_candidates(node.args[1]):
                        if _matches_legacy_group_prefix(cand):
                            violations.append(
                                f'{rel_path}:{node.lineno}: legacy {func.id}() targeting `{cand}`'
                            )
                            break

            # 5) Legacy cross_get / cross_set arity
            if isinstance(func, ast.Attribute) and func.attr in ('cross_get', 'cross_set'):
                kw_names = {kw.arg for kw in node.keywords if kw.arg is not None}
                if func.attr == 'cross_get':
                    has_named = bool({'task', 'group', 'arg'} & kw_names)
                    if not has_named and len(node.args) < 3:
                        violations.append(
                            f'{rel_path}:{node.lineno}: legacy `cross_get()` with {len(node.args)} positional arg(s)'
                        )
                else:
                    has_named = bool({'task', 'group', 'arg', 'value'} & kw_names)
                    if not has_named and len(node.args) < 4:
                        violations.append(
                            f'{rel_path}:{node.lineno}: legacy `cross_set()` with {len(node.args)} positional arg(s)'
                        )

        for child in ast.iter_child_nodes(node):
            _visit(child, enclosing_func=enclosing_func)

    _visit(tree)
    return violations


def test_ast_audit_no_legacy_config_usage():
    all_violations = []
    for path, rel_path in _iter_module_py_files():
        source = path.read_text(encoding='utf-8')
        all_violations.extend(_audit_source(source, rel_path))

    assert not all_violations, (
        f'Found {len(all_violations)} legacy config usage(s):\n'
        + '\n'.join(all_violations)
    )


def test_ast_audit_deploy_yaml_data_allowlist_is_narrow():
    allowed_src = (
        'class RemoteAccess:\n'
        '    @classmethod\n'
        '    def _get_deploy_model(cls, cfg=None):\n'
        '        return cfg.data\n'
    )
    assert _audit_source(allowed_src, 'module/webui/remote_access.py') == []

    # Any other function in the same file must still be flagged.
    other_func_src = (
        'class RemoteAccess:\n'
        '    @classmethod\n'
        '    def other_method(cls, cfg):\n'
        '        return cfg.data.Backend\n'
    )
    violations_same_file = _audit_source(other_func_src, 'module/webui/remote_access.py')
    assert len(violations_same_file) == 1
    assert 'cfg.data' in violations_same_file[0]

    # Other files under module/webui/ and game modules must still be flagged.
    other_file_src = 'def f(config):\n    return config.data\n'
    for bad_path in ('module/webui/other.py', 'module/resonance/foo.py'):
        violations = _audit_source(other_file_src, bad_path)
        assert len(violations) == 1
        assert 'config.data' in violations[0]
