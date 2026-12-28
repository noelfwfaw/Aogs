# -*- coding: utf-8 -*-
"""手动跑「工具」页的任务，走与 Scheduler 相同的任务入口。

    python -m dev_tools.run_tool Starsavior2
    python -m dev_tools.run_tool Starsavior2 --reset          # 先把号重置回标题页
    python -m dev_tools.run_tool Starsavior2 --step settle    # 只跑某一段（卡住时复现）
    python -m dev_tools.run_tool Starsavior2 --config chaoszero

工具任务不在 `scheduler_priority` 中，所以 `dev_tools.run_task` 不会自动挑它。
"""
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
os.chdir(ROOT)

from module.main import Scheduler  # noqa: E402


def main():
    args = [x for x in sys.argv[1:] if not x.startswith('--')]
    flags = [x for x in sys.argv[1:] if x.startswith('--')]
    if not args:
        print(__doc__)
        return 1

    task = args[0]
    config_name = 'aogs'
    if '--config' in flags:
        config_name = args[1] if len(args) > 1 else 'aogs'

    scheduler = Scheduler(config_name=config_name)

    if '--reset' in flags:
        from module.config.server import set_server

        device = scheduler.device
        set_server('starsavior')

        from module.starsavior.reroll.task import Starsavior2

        task_object = Starsavior2(config=scheduler.config, device=device)
        ok = task_object.reset()
        print('[tool] reset -> %s' % ok, flush=True)
        return 0 if ok else 1

    if '--step' in flags:
        from module.config.server import set_server

        device = scheduler.device
        set_server('starsavior')

        from module.starsavior.reroll.task import Starsavior2

        scheduler.config.task = 'Starsavior2'
        scheduler.config.init_task()
        task_object = Starsavior2(config=scheduler.config, device=device)
        task_object.load_plan()
        device.screenshot()
        for step in args[1:]:
            received = getattr(task_object, step)()
            print('[tool] %s -> %s' % (step, received), flush=True)
        return 0

    scheduler.config.task = task
    scheduler.config.init_task()
    ok = scheduler._run_task(task)
    print('[tool] %s -> %s' % (task, ok), flush=True)
    return 0 if ok else 1


if __name__ == '__main__':
    sys.exit(main())
