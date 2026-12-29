"""Aogs state classes built on Alasio's typed state primitives."""

from alasio.base.state import GameStateBase, GlobalState, TaskState


class AogsGameState(GameStateBase):
    """Global game namespace state synced with `module.config.server.set_server()`."""

    server: str = 'hazeworld'
    lang: str = 'zh-CN'


class TaskRuntimeState(TaskState):
    """Per-task runtime flags auto-reset on task switch and idle by `AogsScheduler`."""

    current_task: str = ''
    current_game: str = ''
    boot_declined: bool = False
    boot_download_started: bool = False
    boot_client_updated: bool = False


__all__ = (
    'AogsGameState',
    'GameStateBase',
    'GlobalState',
    'TaskRuntimeState',
    'TaskState',
)
