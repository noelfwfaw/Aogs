"""Helper to populate Alasio `<nav>_i18n.json` and `nav.index.json` from ALGS i18n JSONs.

Usage:
    python -m dev_tools.sync_algs_i18n --algs ../ALGS --nav promilia starsavior
"""

import argparse
import json
from pathlib import Path

from alasio.ext.file.jsonfile import write_json_custom_indent


def _load_algs_i18n(algs_root: Path):
    out = {}
    for lang in ('zh-CN', 'en-US'):
        path = algs_root / 'module' / 'config' / 'i18n' / f'{lang}.json'
        out[lang] = json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}
    return out


def sync_nav_i18n(aogs_root: Path, algs_root: Path, nav_names):
    algs_i18n = _load_algs_i18n(algs_root)

    for nav in nav_names:
        i18n_file = aogs_root / 'module' / 'config' / nav / f'{nav}_i18n.json'
        if not i18n_file.exists():
            continue
        data = json.loads(i18n_file.read_text(encoding='utf-8'))
        changed = False

        for group_name, group_dict in data.items():
            if not isinstance(group_dict, dict):
                continue
            # Group _info (fallback to ALGS Task.<group_name> for empty-group task cards)
            if '_info' in group_dict and isinstance(group_dict['_info'], dict):
                for lang in ('zh-CN', 'en-US'):
                    src_group = algs_i18n[lang].get(group_name)
                    src_info = None
                    if isinstance(src_group, dict) and isinstance(src_group.get('_info'), dict):
                        src_info = src_group['_info']
                    else:
                        task_info = algs_i18n[lang].get('Task', {}).get(group_name)
                        if isinstance(task_info, dict):
                            src_info = task_info
                    if isinstance(src_info, dict):
                        dst_info = group_dict['_info'].get(lang)
                        if isinstance(dst_info, dict):
                            if src_info.get('name'):
                                dst_info['name'] = src_info['name']
                                changed = True
                            if src_info.get('help') is not None:
                                dst_info['help'] = src_info['help']
                                changed = True

            # Args
            for arg_name, arg_dict in group_dict.items():
                if arg_name == '_info' or not isinstance(arg_dict, dict):
                    continue
                for lang in ('zh-CN', 'en-US'):
                    src_group = algs_i18n[lang].get(group_name)
                    if not isinstance(src_group, dict):
                        continue
                    src_arg = src_group.get(arg_name)
                    if not isinstance(src_arg, dict):
                        continue
                    dst_arg = arg_dict.get(lang)
                    if not isinstance(dst_arg, dict):
                        continue
                    if src_arg.get('name'):
                        dst_arg['name'] = src_arg['name']
                        changed = True
                    if src_arg.get('help') is not None:
                        dst_arg['help'] = src_arg['help']
                        changed = True
                    if isinstance(dst_arg.get('option_i18n'), dict):
                        for opt_key in list(dst_arg['option_i18n'].keys()):
                            if opt_key in src_arg and isinstance(src_arg[opt_key], str):
                                dst_arg['option_i18n'][opt_key] = src_arg[opt_key]
                                changed = True

        if changed:
            write_json_custom_indent(str(i18n_file), data)

    # Also update nav.index.json entries from ALGS Menu / Task.<name>
    nav_index_file = aogs_root / 'module' / 'config' / '_index' / 'nav.index.json'
    if nav_index_file.exists():
        nav_data = json.loads(nav_index_file.read_text(encoding='utf-8'))
        changed = False
        for nav in nav_names:
            nav_block = nav_data.get(nav)
            if not isinstance(nav_block, dict):
                continue
            menu_key = nav.capitalize()
            if '_info' in nav_block and isinstance(nav_block['_info'].get('i18n'), dict):
                for lang in ('zh-CN', 'en-US'):
                    menu = algs_i18n[lang].get('Menu', {})
                    entry = menu.get(menu_key) or menu.get(nav)
                    if isinstance(entry, dict) and entry.get('name'):
                        nav_block['_info']['i18n'][lang] = entry['name']
                        changed = True
            for card_key, card_val in nav_block.items():
                if card_key == '_info' or not isinstance(card_val, dict):
                    continue
                i18n_map = card_val.get('i18n')
                if not isinstance(i18n_map, dict):
                    continue
                parts = card_key.split('-', 2)
                if len(parts) != 3:
                    continue
                _, task_name, group_name = parts
                for lang in ('zh-CN', 'en-US'):
                    task_entry = algs_i18n[lang].get('Task', {}).get(task_name)
                    group_entry = algs_i18n[lang].get(group_name, {}).get('_info')
                    if isinstance(task_entry, dict) and task_entry.get('name'):
                        i18n_map[lang] = task_entry['name']
                        changed = True
                    elif isinstance(group_entry, dict) and group_entry.get('name'):
                        i18n_map[lang] = group_entry['name']
                        changed = True
        if changed:
            write_json_custom_indent(str(nav_index_file), nav_data)


def main():
    parser = argparse.ArgumentParser(description='Sync ALGS i18n JSON strings into Aogs nav i18n files')
    parser.add_argument('--algs', default='../ALGS', help='Path to ALGS repository root')
    parser.add_argument('--nav', nargs='+', required=True, help='Nav names to sync')
    args = parser.parse_args()

    aogs_root = Path(__file__).resolve().parent.parent
    algs_root = (aogs_root / args.algs).resolve()
    sync_nav_i18n(aogs_root, algs_root, args.nav)
    print(f'Synced i18n for navs: {", ".join(args.nav)}')


if __name__ == '__main__':
    main()
