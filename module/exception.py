"""
Unified exception definitions for Aogs.

Re-exports Alasio's core scheduler exceptions so runtime and scheduler checks
share identical classes, plus ALGS-specific domain exceptions used across
Layer 1-3 migrations.
"""

from alasio.base.exception import (
    EmulatorNotRunningError,
    GameBugError,
    GameNotRunningError,
    GamePageUnknownError,
    GameStuckError,
    GameTooManyClickError,
    RequestHumanTakeover,
    ScriptError,
    TaskStop,
)


class TaskFailed(Exception):
    """Expected task stop on a recoverable or business-level failure."""
    pass


# Alias matching ALGS convention (in Alasio, TaskStop is the normal task exit signal)
TaskEnd = TaskStop


class ScriptEnd(Exception):
    """Legacy script termination exception retained for migration compatibility."""
    pass


class CampaignEnd(Exception):
    pass


class OilExhausted(Exception):
    pass


class OilMaxed(Exception):
    pass


class MapDetectionError(Exception):
    pass


class MapWalkError(Exception):
    pass


class MapEnemyMoved(Exception):
    pass


class CampaignNameError(Exception):
    pass


class HardNotSatisfied(RequestHumanTakeover):
    pass


__all__ = [
    'EmulatorNotRunningError',
    'GameBugError',
    'GameNotRunningError',
    'GamePageUnknownError',
    'GameStuckError',
    'GameTooManyClickError',
    'RequestHumanTakeover',
    'ScriptError',
    'TaskStop',
    'TaskEnd',
    'TaskFailed',
    'ScriptEnd',
    'CampaignEnd',
    'OilExhausted',
    'OilMaxed',
    'MapDetectionError',
    'MapWalkError',
    'MapEnemyMoved',
    'CampaignNameError',
    'HardNotSatisfied',
]
