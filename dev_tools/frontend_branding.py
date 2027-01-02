"""Apply Aogs components to the shared Alasio frontend only for the duration of a build."""

from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

UI = Path(__file__).with_name('frontend')
CONFIG = 'routes/(private)/config/[config_name]'
COMPONENTS = 'lib/components'


def _patches() -> Iterator[tuple[str, str, str]]:
    """Keep Alasio's reactive state, routing, window geometry and input handlers intact."""
    yield 'app.html', '<head>', '<head>\n    <title>Aogs</title>'
    yield 'routes/+layout.svelte', 'import "../app.css";', 'import "../app.css";\n  import "$lib/aogs/theme.css";'
    yield f'{COMPONENTS}/header/Header.svelte', 'import AppHeader from "./AppHeader.svelte";', (
        'import AppHeader from "./AppHeader.svelte";\n  import Versions from "$lib/aogs/Versions.svelte";'
    )
    yield f'{COMPONENTS}/header/Header.svelte', '<!-- Other header content -->', (
        '<div class="aogs-brand"><img src="/static/icon/aogs-brand.svg" alt="" />Aogs</div>\n  <Versions />'
    )
    yield f'{COMPONENTS}/aside/ModIcon.svelte', '{#if mod && !failed}', '{#if mod && mod !== "aogs" && !failed}'
    yield f'{COMPONENTS}/aside/ModIcon.svelte', 'icons/play"', 'icons/panels-top-left"'
    yield f'{COMPONENTS}/aside/ConfigItem.svelte', 'onclick={handleClick}', (
        'aria-current={active ? "page" : undefined}\n  onclick={handleClick}'
    )
    yield f'{COMPONENTS}/aside/ConfigAside.svelte', 'onclick={handleSettings}', (
        'aria-current={isSettingsActive ? "page" : undefined}\n      onclick={handleSettings}'
    )
    yield f'{COMPONENTS}/scheduler/Scheduler.svelte', 'data-slot="scheduler"', (
        'data-slot="scheduler" data-worker={workerState}'
    )
    yield f'{COMPONENTS}/scheduler/ActionStart.svelte', '<script lang="ts">', (
        '<script lang="ts">\n  import Play from "@lucide/svelte/icons/play";'
    )
    yield f'{COMPONENTS}/scheduler/ActionStart.svelte', '{title}', '<Play size={14} fill="currentColor" /> {title}'
    yield f'{CONFIG}/+layout.svelte', 'import { onDestroy, untrack }', 'import { onDestroy, setContext, untrack }'
    yield f'{CONFIG}/+layout.svelte', 'NavContext.use(nav);', (
        'NavContext.use(nav);\n  setContext("aogs.openCard", onCardClick);'
    )
    nav = f'{CONFIG}/ConfigNav.svelte'
    yield nav, '<script lang="ts">', '<script lang="ts">\n  import GameIcon from "$lib/aogs/GameIcon.svelte";'
    yield nav, '<SafeBold active={ui.isOverview}', '<GameIcon name="overview" />\n      <SafeBold active={ui.isOverview}'
    yield nav, '<SidebarAccordionTrigger>', '<SidebarAccordionTrigger>\n              <GameIcon name={nav.key} />'
    yield f'{CONFIG}/overview/+page.svelte', 'class="h-full w-full" {@attach elementSize(containerSize)}', (
        'class="aogs-overview h-full w-full" {@attach elementSize(containerSize)}'
    )
    yield f'{CONFIG}/overview/PreviewDisplay.svelte', 'class={cn(\n    "neushadow group', (
        'data-slot="screen-preview" data-empty={!showImage}\n  class={cn(\n    "neushadow group'
    )
    yield f'{CONFIG}/overview/PreviewDisplay.svelte', '{#if !showImage}', (
        '{#if !showImage}\n    <span class="aogs-preview-title">{t.Aogs.Preview()}</span>'
    )
    yield f'{CONFIG}/overview/Dashboard.svelte', '<script lang="ts">', (
        '<script lang="ts">\n  import Games from "$lib/aogs/Games.svelte";'
    )
    yield f'{CONFIG}/overview/Dashboard.svelte', '<DashboardCard ', (
        '{#if Object.keys(itemList).length === 0}\n  <Games class={className} />\n{:else}\n  <DashboardCard '
    )
    yield f'{CONFIG}/overview/Dashboard.svelte', 'items={itemList} />', 'items={itemList} />\n{/if}'
    yield 'routes/(public)/auth/+page.svelte', '{t.Auth.LoginToAlasio()}', '{t.Auth.LoginToAlasio().replace("Alasio", "Aogs")}'


@contextmanager
def frontend_branding(alasio_dir: Path) -> Iterator[None]:
    """Restore patched sources byte for byte, including after a failed frontend build."""
    src = alasio_dir / 'frontend' / 'src'
    extra = src / 'lib' / 'aogs'
    files = {
        src / CONFIG / 'overview' / 'Progress.svelte': UI / 'Progress.svelte',
        src / CONFIG / 'overview' / 'Log.svelte': UI / 'Log.svelte',
        src / 'i18n' / 'Aogs.json': UI / 'Aogs.json',
    }
    for name in ('theme.css', 'dusk.svg', 'GameIcon.svelte', 'Games.svelte', 'Versions.svelte'):
        files[extra / name] = UI / name
    changes: dict[Path, str] = {}
    for name, old, new in _patches():
        path = src / name
        source = changes[path] if path in changes else path.read_text(encoding='utf-8')
        if source.count(old) != 1:
            raise RuntimeError(f'Expected one Aogs patch anchor in {path}: {old!r}')
        changes[path] = source.replace(old, new)
    for path, source_path in files.items():
        if path.is_file() and (path.parent == extra or path.suffix == '.json'):
            raise FileExistsError(path)
        changes[path] = source_path.read_text(encoding='utf-8')

    # Alasio's i18n plugin also rewrites the tracked entry point when it finds Aogs.json.
    generated = [src / 'i18ngen' / name for name in ('index.ts', 'constants.ts', 'Aogs.ts', 'Overview.ts')]
    generated.append(src / 'i18n' / 'Overview.json')
    originals = {path: path.read_bytes() if path.is_file() else None for path in generated}
    extra.mkdir()
    try:
        for path, source in changes.items():
            originals[path] = path.read_bytes() if path.is_file() else None
            path.write_bytes(source.encode('utf-8'))
        yield
    finally:
        for path, original in originals.items():
            if original is None:
                path.unlink(missing_ok=True)
            else:
                path.write_bytes(original)
        extra.rmdir()
