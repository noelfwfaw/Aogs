"""Custom backend spawn entry installing Aogs's Git updater bridge.

Kept stdlib-only at module level so multiprocessing pickling stays lightweight
and supervisor / worker processes never import the web stack.
"""


def aogs_backend_entry(args):
    """Run Alasio backend entry after installing Aogs's Git updater bridge."""
    from alasio.backend.app import asgi
    from alasio.backend.entry import backend_entry

    if not getattr(asgi.create_config, '_aogs_git_bridge_wrapped', False):
        orig_create_config = asgi.create_config

        def _create_config_with_git_bridge(cfg_args=None):
            config = orig_create_config(cfg_args)
            # env.PROJECT_ROOT is now configured, before create_app() / MOD_LOADER import.
            from deploy.alasio_patches import install_alasio_patches
            from deploy.git_updater_bridge import install_git_updater_bridge

            install_git_updater_bridge()
            install_alasio_patches()
            try:
                from module.webui.remote_access import RemoteAccess, parse_bind_string

                binds = list(getattr(config, 'bind', None) or ())
                parsed = parse_bind_string(binds[0]) if binds else None
                ssl_enabled = bool(getattr(config, 'keyfile', None) and getattr(config, 'certfile', None))
                if parsed is not None:
                    RemoteAccess.set_runtime_binding(parsed[0], parsed[1], ssl_enabled=ssl_enabled)
            except Exception:
                pass
            return config

        _create_config_with_git_bridge._aogs_git_bridge_wrapped = True
        asgi.create_config = _create_config_with_git_bridge

    return backend_entry(args)
