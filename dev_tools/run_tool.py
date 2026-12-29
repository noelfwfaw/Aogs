# -*- coding: utf-8 -*-
"""手动跑「工具」页的任务，走与 WebUI 独立工具按钮相同的 ToolScheduler 入口。

    python -m dev_tools.run_tool Starsavior2 --config aogs
    python -m dev_tools.run_tool Starsavior2 --reset --config aogs
    python -m dev_tools.run_tool Starsavior2 --step settle --config chaoszero
    python -m dev_tools.run_tool CrosscoreStory --config aogs

工具任务不在 `scheduler_priority` 中，所以 `dev_tools.run_task` 不会自动挑它。
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)


def parse_cli_args(argv):
    """Parse tool name, `--config <name>`, `--reset`, and `--step <steps...>`."""
    config_name = 'aogs'
    reset = False
    step_mode = False
    steps = []
    positional = []

    i = 0
    while i < len(argv):
        tok = argv[i]
        if tok == '--config':
            if i + 1 < len(argv):
                config_name = argv[i + 1]
                i += 2
                continue
            raise ValueError('Missing value after --config')
        if tok.startswith('--config='):
            config_name = tok.split('=', 1)[1] or config_name
            i += 1
            continue
        if tok == '--reset':
            reset = True
            i += 1
            continue
        if tok == '--step':
            step_mode = True
            i += 1
            continue
        if tok.startswith('--'):
            i += 1
            continue
        positional.append(tok)
        i += 1

    task = positional[0] if positional else ''
    if step_mode:
        steps = positional[1:]
    return task, config_name, reset, step_mode, steps


def main(argv=None):
    raw_argv = sys.argv[1:] if argv is None else list(argv)
    try:
        task, config_name, reset, step_mode, steps = parse_cli_args(raw_argv)
    except ValueError as e:
        print(f'[tool] {e}', flush=True)
        return 1

    if not task:
        print(__doc__)
        return 1

    from module.tools.runner import ToolScheduler

    scheduler = ToolScheduler(config_name=config_name)
    scheduler.tool_name = task

    if reset:
        from module.config.server import set_server
        from module.starsavior.reroll.task import Starsavior2

        device = scheduler.device
        set_server('starsavior')
        task_object = Starsavior2(config=scheduler.config, device=device)
        ok = task_object.reset()
        print('[tool] reset -> %s' % ok, flush=True)
        return 0 if ok else 1

    if step_mode:
        from module.config.server import set_server
        from module.starsavior.reroll.task import Starsavior2

        device = scheduler.device
        set_server('starsavior')
        scheduler.config.task = 'Starsavior2'
        scheduler.config.init_task()
        task_object = Starsavior2(config=scheduler.config, device=device)
        task_object.load_plan()
        device.screenshot()
        for step in steps:
            received = getattr(task_object, step)()
            print('[tool] %s -> %s' % (step, received), flush=True)
        return 0

    scheduler.config.task = task
    scheduler.config.init_task()
    try:
        ok = scheduler._run_standalone_tool(task)
    finally:
        scheduler._release_device_lease()
    print('[tool] %s -> %s' % (task, ok), flush=True)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
