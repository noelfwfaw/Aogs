import re

import msgspec

from alasio.config.entry.mod_entry import ModEntry
from alasio.config_dev.gen_index import IndexGenerator
from alasio.ext import env
from alasio.ext.cache import cached_property
from alasio.ext.deep import deep_get, deep_set
from alasio.ext.file.jsonfile import NoIndent
from alasio.logger import logger

QUEUE_GAME_PREFIX = {
    'alas': {'zh-CN': '', 'en-US': ''},
    'hazeworld': {'zh-CN': '苍雾', 'en-US': 'Hazeworld'},
    'lostsword': {'zh-CN': '失落', 'en-US': 'Lost Sword'},
    'browndust': {'zh-CN': '棕尘', 'en-US': 'Brown Dust'},
    'crosscore': {'zh-CN': '交错', 'en-US': 'Cross Core'},
    'chaoszero': {'zh-CN': '卡厄思', 'en-US': 'Chaos Zero'},
    'trickcal': {'zh-CN': '嘟嘟', 'en-US': 'Trickcal'},
    'resonance': {'zh-CN': '雷索', 'en-US': 'Resonance'},
    'promilia': {'zh-CN': '星原', 'en-US': 'Promilia'},
    'starsavior': {'zh-CN': '星救', 'en-US': 'Star Savior'},
}

_ZH_STRIP_PREFIXES = (
    '失落之剑', '失落', '棕尘', '交错', '卡厄思', '嘟嘟', '雷索纳斯', '雷索', '琐呐', '苍雾', '蓝色星原', '星原', '星之救援者', '星救',
)
_EN_STRIP_PREFIXES = (
    'Brown Dust:', 'Brown Dust', 'Chaos Zero:', 'Chaos Zero', 'Cross Core:', 'Cross Core',
    'Hazeworld:', 'Hazeworld', 'Lost Sword:', 'Lost Sword', 'Lostsword',
    'Promilia:', 'Promilia', 'Resonance:', 'Resonance', 'Star Savior:', 'Star Savior',
    'Trickcal:', 'Trickcal',
)


def _format_queue_label(nav_name: str, raw_title: str, lang: str) -> str:
    """Format a compact, game-prefixed task label for the scheduler queue UI."""
    text = str(raw_title or '').strip()
    prefix = QUEUE_GAME_PREFIX.get(nav_name, {}).get(lang, '')
    if not text:
        return text

    if lang == 'zh-CN':
        stripped = re.sub(r'（[^）]*）', '', text).strip()
        if stripped:
            text = stripped
        if text.endswith('设置') and len(text) > 2:
            text = text[:-2].strip()
        for lead in _ZH_STRIP_PREFIXES:
            if text.startswith(lead) and len(text) > len(lead):
                text = text[len(lead):].lstrip(' ·:：-')
                break
        return f'{prefix}·{text}' if prefix else text

    if lang == 'en-US':
        stripped = re.sub(r'\s*\([^)]*\)', '', text).strip()
        if stripped:
            text = stripped
        stripped = re.sub(r'\s+settings$', '', text, flags=re.IGNORECASE).strip()
        if stripped:
            text = stripped
        lower = text.lower()
        for lead in _EN_STRIP_PREFIXES:
            if lower.startswith(lead.lower()) and len(text) > len(lead):
                candidate = text[len(lead):].lstrip(' :·-')
                if candidate:
                    text = candidate
                break
        return f'{prefix}: {text}' if prefix else text

    return text


class Generator(IndexGenerator):
    def generate_gui_file(self, gitadd=None):
        """Keep Aogs's customized gui.py (with process-wide log redaction) instead of Alasio defaults."""
        return

    def _generate_deploy_template(self, gitadd=None):
        """Keep Aogs's customized deploy.template.yaml instead of Alasio defaults."""
        return

    @cached_property
    def tasks_data(self):
        """Rebind Device.EmulatorInfo to AogsEmulatorInfo so LDPlayer14 is accepted."""
        out = super().tasks_data
        device_task = out.get('Device')
        if device_task is not None and 'EmulatorInfo' in device_task.groups:
            groups = dict(device_task.groups)
            groups['EmulatorInfo'] = msgspec.structs.replace(
                groups['EmulatorInfo'], model='AogsEmulatorInfo'
            )
            out = dict(out)
            out['Device'] = msgspec.structs.replace(device_task, groups=groups)
        return out

    @cached_property
    def task_index_data(self):
        """Point Device and global EmulatorInfo lookups to alas/alas_model.py:AogsEmulatorInfo."""
        out = super().task_index_data
        override = NoIndent({'file': 'alas/alas_model.py', 'cls': 'AogsEmulatorInfo', 'task': 'Device'})
        for key in ('Device', '_global_bind'):
            if key in out and 'group' in out[key] and 'EmulatorInfo' in out[key]['group']:
                out[key]['group']['EmulatorInfo'] = override
        return out

    @cached_property
    def queue_index_data(self):
        """Populate readable game-prefixed task labels from nav.index.json card titles."""
        nav_data = self.nav_index_data
        task_meta = {}
        for nav_name, cards in nav_data.items():
            if not isinstance(cards, dict):
                continue
            for card_name, meta in cards.items():
                if card_name == '_info' or not isinstance(meta, dict):
                    continue
                if card_name.startswith('card-'):
                    i18n = meta.get('i18n')
                    if isinstance(i18n, dict):
                        task_meta[card_name] = (nav_name, i18n)

        out = {}

        def iter_tasks_data():
            if self.alasio:
                yield from self.alasio.tasks_data.items()
            yield from self.tasks_data.items()

        for task_name, task_data in iter_tasks_data():
            if not task_data.has_scheduler:
                continue
            hit = (
                task_meta.get(f'card-{task_name}-{task_name}')
                or task_meta.get(f'card-{task_name}Display-{task_name}')
            )
            for lang in self.entry.gui_language:
                if hit is not None:
                    nav_name, i18n = hit
                    raw_title = deep_get(i18n, [lang], default='') or task_name
                    value = _format_queue_label(nav_name, raw_title, lang)
                else:
                    value = task_name
                deep_set(out, [task_name, lang], value)
        return out


if __name__ == '__main__':
    env.set_project_root(__file__, up=3)
    logger.mute(fd=True)
    entry = ModEntry.create(__file__, uppath=3)
    logger.info(f'ModEntry: {entry.data}')
    self = Generator(entry)
    self.generate()
