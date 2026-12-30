"""Shared multi-game scheduling constants for Aogs."""

# Seconds within which a second session claim is skipped.
SESSION_CLAIM_INTERVAL = 10 * 60

# Closing the emulator is not worth its boot time for a short queue gap.
EMULATOR_CLOSE_MIN_WAIT = 180

# Namespace -> (module, class name) of each game's UI class.
GAME_REGISTRY = {
    'hazeworld': ('module.hazeworld.hazeworld_ui', 'HazeworldUI'),
    'lostsword': ('module.lostsword.lostsword_ui', 'LostswordUI'),
    'browndust': ('module.browndust.browndust_ui', 'BrowndustUI'),
    'chaoszero': ('module.chaoszero.chaoszero_ui', 'ChaoszeroUI'),
    'crosscore': ('module.crosscore.crosscore_ui', 'CrosscoreUI'),
    'starsavior': ('module.starsavior.starsavior_ui', 'StarsaviorUI'),
    'trickcal': ('module.trickcal.trickcal_ui', 'TrickcalUI'),
    'resonance': ('module.resonance.resonance_ui', 'ResonanceUI'),
    'promilia': ('module.promilia.promilia_ui', 'PromiliaUI'),
}

# Standalone tool tasks (never auto-scheduled).
TOOL_TASKS = frozenset(('Starsavior2', 'CrosscoreStory'))

# Archived tasks kept in code/assets but skipped by the scheduler.
ARCHIVED_TASKS = frozenset(('Hazeworldevent', 'HazeworldSnowstorm', 'BrowndustSummon', 'BrowndustHunt', 'BrowndustTask'))
