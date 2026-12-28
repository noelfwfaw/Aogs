"""Import an ALGS JSON instance config into an Aogs Alasio SQLite database.

Usage:
    python -m dev_tools.import_algs_config --json ../ALGS/config/alas.json --name aogs
"""

import argparse
import json
from pathlib import Path

from alasio.ext import env

from module.config.config import Config, _normalize_legacy_key


def import_algs_json(json_path, config_name, mod_root=None):
    """
    Import keys from an ALGS `config/<name>.json` into Aogs SQLite config.

    Args:
        json_path (str | Path): Path to the source ALGS JSON file.
        config_name (str): Target Aogs SQLite config name.
        mod_root (str | Path | None): Optional project root override.

    Returns:
        tuple[int, list[str]]: (imported_count, skipped_keys)
    """
    if mod_root is not None:
        env.set_project_root(str(mod_root))

    data = json.loads(Path(json_path).read_text(encoding='utf-8'))
    cfg = Config(config_name)
    imported = 0
    skipped = []

    with cfg.batch_set():
        for task_name, task_data in data.items():
            if not isinstance(task_data, dict):
                continue
            for group_name, group_data in task_data.items():
                if not isinstance(group_data, dict):
                    continue
                for arg_name, value in group_data.items():
                    raw_key = f'{task_name}.{group_name}.{arg_name}'
                    norm_task, norm_group, norm_arg = _normalize_legacy_key(raw_key)
                    group_ref = cfg._resolve_group_ref(norm_task, norm_group)
                    if group_ref is None or getattr(group_ref, 'task', None) is None:
                        skipped.append(raw_key)
                        continue
                    obj = cfg._cross_get_group(norm_task, norm_group)
                    if obj is None or not hasattr(obj, norm_arg):
                        skipped.append(raw_key)
                        continue
                    cfg.cross_set(norm_task, norm_group, norm_arg, value)
                    imported += 1

    return imported, skipped


def main():
    parser = argparse.ArgumentParser(description='Import ALGS JSON config into Aogs SQLite DB')
    parser.add_argument('--json', required=True, help='Path to source ALGS config JSON file')
    parser.add_argument('--name', required=True, help='Target Aogs config name')
    args = parser.parse_args()

    root = Path(__file__).resolve().parent.parent
    imported, skipped = import_algs_json(args.json, args.name, mod_root=root)
    print(f'Imported {imported} keys into config "{args.name}". Skipped {len(skipped)} keys.')
    if skipped:
        for key in skipped[:20]:
            print(f'  skipped: {key}')
        if len(skipped) > 20:
            print(f'  ... and {len(skipped) - 20} more')


if __name__ == '__main__':
    main()
