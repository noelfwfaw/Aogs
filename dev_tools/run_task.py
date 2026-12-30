"""Run one task against the device, the way the scheduler would.

The scheduler loop is skipped on purpose: the game is brought to the front,
the config is bound to the task and the task is executed once through
`Scheduler._run_task()`. Delays and error handling work as usual, so the run
also updates `Scheduler.NextRun` of that task in the SQLite config database.

Usage:
    python -m dev_tools.run_task LostswordShop
    python -m dev_tools.run_task LostswordAffection --no-boot
    python -m dev_tools.run_task ChaoszeroMain --serial <adb-serial>
    python -m dev_tools.run_task ChaoszeroSimulation --config chaoszero

The game is taken from the task name (`Lostsword*` / `Hazeworld*`), so the
namespace and the package are right without being repeated on the command line.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from module.config.server import set_server, to_package
from module.exception import GameBugError, GameNotRunningError, GameStuckError, GameTooManyClickError
from module.logger import logger
from module.main import Scheduler


def build_parser():
    parser = argparse.ArgumentParser(description='Run a single Aogs task against the device.')
    parser.add_argument('task', help='Task name as written in *.tasks.yaml (e.g. LostswordShop)')
    parser.add_argument('--no-boot', action='store_true',
                        help='Do not launch the game, assume it is on screen')
    parser.add_argument('--config', default='aogs',
                        help='Config instance name to use (default: aogs)')
    parser.add_argument('--serial', default=None,
                        help='Emulator serial to use instead of the one in the config, '
                             'e.g. the adb port of another MuMu instance')
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)

    scheduler = Scheduler(config_name=args.config)
    task = args.task

    if scheduler.is_tool_task(task):
        logger.critical(
            f'Task `{task}` is a standalone tool (TOOL_TASKS); '
            f'run it via `python -m dev_tools.run_tool {task} --config {args.config}` instead'
        )
        sys.exit(2)

    if scheduler.is_archived_task(task):
        logger.critical(
            f'Task `{task}` is archived (ARCHIVED_TASKS) and cannot be run via run_task'
        )
        sys.exit(2)

    game = scheduler.task_game(task)
    if game is None:
        logger.critical(f'Cannot tell which game `{task}` belongs to')
        sys.exit(1)
    package = to_package(game)

    logger.hr(f'Run task `{task}` ({game})', level=1)
    config = scheduler.config
    overrides = {'Emulator_PackageName': package}
    if args.serial:
        overrides['Emulator_Serial'] = args.serial
    config.override(**overrides)
    config.task = task
    config.init_task()

    set_server(game)
    scheduler.game = game
    scheduler.device.package = package
    scheduler.device.stuck_record_clear()
    scheduler.device.click_record_clear()

    if not args.no_boot:
        try:
            scheduler.start()
        except (GameBugError, GameStuckError, GameNotRunningError, GameTooManyClickError) as e:
            logger.warning(f'Game `{game}` did not come up during boot: {e}')
        if scheduler.boot_declined:
            logger.warning(f'Game `{game}` declined to boot, skip task `{task}`')
            return
    scheduler.game_in_foreground = True

    scheduler._run_task(task)
    logger.info(f'Task `{task}` returned')


if __name__ == '__main__':
    main()
