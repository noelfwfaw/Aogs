"""Frontend overlay injection and route registration for Alasio backend."""

from __future__ import annotations

import gzip
import hashlib
import tomllib
from pathlib import Path

from deploy.patches import (
    api_chaoszero_rogue,
    api_queue_and_games,
    api_remote_access,
    api_resonance,
    api_serial_queue,
    api_tools,
)
from deploy.patches import state as patch_state
from deploy.patches.remote_relay import RemoteRelayMiddleware

_OVERLAY_DIR = Path(__file__).resolve().parent.parent / 'frontend_overlay'
_OVERLAY_FILES = {
    'queue_ui.css': 'text/css; charset=utf-8',
    'queue_ui.js': 'text/javascript; charset=utf-8',
}
_OVERLAY_TAGS = (
    '\n    <link rel="stylesheet" href="/aogs_ui/queue_ui.css" />'
    '\n    <script defer src="/aogs_ui/queue_ui.js"></script>\n'
)


async def _aogs_overlay_asset(request):
    from starlette.responses import JSONResponse, Response

    filename = request.path_params.get('filename', '')
    if filename == 'version.json':
        from alasio import __version__
        from alasio.ext.env import PROJECT_ROOT

        try:
            project = tomllib.loads((Path(str(PROJECT_ROOT)) / 'pyproject.toml').read_text(encoding='utf-8'))
        except (OSError, ValueError):
            project = {}
        return JSONResponse(
            {'aogs': project.get('project', {}).get('version'), 'alasio': __version__},
            headers=patch_state._NO_CACHE_HEADERS,
        )
    media_type = _OVERLAY_FILES.get(filename)
    if media_type is None:
        return Response('Not found', status_code=404)
    path = _OVERLAY_DIR / filename
    if not path.is_file():
        return Response('Not found', status_code=404)
    return Response(
        path.read_bytes(),
        media_type=media_type,
        headers=patch_state._NO_CACHE_HEADERS,
    )


def _overlay_digest_salt() -> bytes:
    hasher = hashlib.sha1()
    for name in sorted(_OVERLAY_FILES):
        p = _OVERLAY_DIR / name
        if p.is_file():
            hasher.update(name.encode('utf-8'))
            hasher.update(p.read_bytes())
    return hasher.digest()


def _install_frontend_overlay_patches() -> bool:
    from alasio.backend.app import app as app_mod
    from alasio.backend.app import frontend as frontend_mod
    from starlette.routing import Route

    changed = False

    if not getattr(frontend_mod.FrontendSite._prepare, '_aogs_overlay_patched', False):
        orig_prepare = frontend_mod.FrontendSite._prepare

        def _prepare_with_overlay(self, path, record):
            body = orig_prepare(self, path, record)
            if path != frontend_mod.INDEX_HTML or not isinstance(body, frontend_mod.FrontendBody):
                return body
            raw = gzip.decompress(body.body) if body.encoding == 'gzip' else body.body
            html = raw.decode('utf-8', errors='replace')
            if '/aogs_ui/queue_ui.js' in html or '</head>' not in html:
                return body
            patched_html = html.replace('</head>', f'{_OVERLAY_TAGS}</head>', 1)
            content = patched_html.encode('utf-8')
            digest = hashlib.sha1(content + _overlay_digest_salt()).hexdigest()
            compressed = gzip.compress(content, compresslevel=9)
            if len(compressed) < len(content):
                return frontend_mod.FrontendBody(
                    body=compressed,
                    encoding='gzip',
                    media_type=body.media_type,
                    csp=body.csp,
                    digest=digest,
                )
            return frontend_mod.FrontendBody(
                body=content,
                encoding='',
                media_type=body.media_type,
                csp=body.csp,
                digest=digest,
            )

        _prepare_with_overlay._aogs_overlay_patched = True
        frontend_mod.FrontendSite._prepare = _prepare_with_overlay
        changed = True

    if not getattr(app_mod.create_app, '_aogs_overlay_patched', False):
        orig_create_app = app_mod.create_app

        def _create_app_with_overlay():
            app = orig_create_app()
            api_routes = [
                *api_queue_and_games.get_queue_routes(),
                *api_serial_queue.get_routes(),
                *api_queue_and_games.get_game_routes(),
                *api_resonance.get_routes(),
                *api_chaoszero_rogue.get_routes(),
                *api_tools.get_routes(),
                *api_remote_access.get_routes(),
            ]
            overlay_route = Route('/aogs_ui/{filename}', _aogs_overlay_asset, methods=['GET', 'HEAD'])

            # Insert /api/aogs/* before the /api/{path:path} catch-all,
            # and /aogs_ui/* before the static "/" mount.
            api_insert_idx = len(app.routes)
            static_insert_idx = len(app.routes)
            for idx, route in enumerate(app.routes):
                rpath = getattr(route, 'path', '')
                rname = getattr(route, 'name', '')
                if api_insert_idx == len(app.routes) and rpath in ('/api', '/api/{path:path}'):
                    api_insert_idx = idx
                # Starlette normalizes app.mount('/', SITE, name='static') to path == ''.
                if static_insert_idx == len(app.routes) and (rname == 'static' or rpath in ('', '/')):
                    static_insert_idx = idx
            app.routes[api_insert_idx:api_insert_idx] = api_routes
            if static_insert_idx >= api_insert_idx:
                static_insert_idx += len(api_routes)
            app.routes.insert(static_insert_idx, overlay_route)
            app.add_middleware(RemoteRelayMiddleware)
            return app

        _create_app_with_overlay._aogs_overlay_patched = True
        app_mod.create_app = _create_app_with_overlay
        changed = True

    return changed
