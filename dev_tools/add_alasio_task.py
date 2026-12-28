"""AST helper to add `@alasio_task('TaskName')` decorators to migrated ALGS task classes."""

import ast
import sys
from pathlib import Path

IMPORT_LINE = 'from alasio.base.scheduler.task_entry import alasio_task'


def patch_task(rel_path, cls_name, task_name):
    p = Path(rel_path)
    text = p.read_text(encoding='utf-8')
    tree = ast.parse(text, filename=rel_path)
    target_cls = next((n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls_name), None)
    if target_cls is None:
        raise RuntimeError(f'{rel_path}: class {cls_name} not found')
    target_run = next((n for n in target_cls.body if isinstance(n, ast.FunctionDef) and n.name == 'run'), None)
    if target_run is None:
        raise RuntimeError(f'{rel_path}: {cls_name}.run not found')

    lines = text.splitlines(keepends=True)
    dec_line = target_run.lineno - 1
    indent = lines[dec_line][:len(lines[dec_line]) - len(lines[dec_line].lstrip())]
    marker = f"@alasio_task('{task_name}')"
    if marker not in text:
        lines.insert(dec_line, f"{indent}{marker}\n")

    if IMPORT_LINE not in text:
        insert_idx = 0
        for node in tree.body:
            if isinstance(node, ast.Expr) and isinstance(getattr(node, 'value', None), ast.Constant) and isinstance(node.value.value, str):
                insert_idx = node.end_lineno
                continue
            if isinstance(node, ast.ImportFrom) and node.module == '__future__':
                insert_idx = node.end_lineno
                continue
            break
        lines.insert(insert_idx, IMPORT_LINE + '\n')

    p.write_text(''.join(lines), encoding='utf-8')
    print(f'OK {task_name} -> {rel_path}:{cls_name}.run')


def main():
    # Args: spec strings of form "rel/path.py:ClassName:TaskName"
    for spec in sys.argv[1:]:
        rel, cls_name, task_name = spec.split(':', 2)
        patch_task(rel, cls_name, task_name)


if __name__ == '__main__':
    main()
