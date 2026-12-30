"""WorkerManager and lifespan hooks for serial emulator queue coordination."""

from __future__ import annotations

import contextlib
import threading

from deploy.patches import state as patch_state
from deploy.patches import updater as updater_patch


def _cleanup_idle_emulators_async(queue, all_instances: list[str] | None = None) -> None:
    from alasio.logger import logger

    def _worker() -> None:
        try:
            ok, failed = queue.close_idle_member_emulators(all_instances=all_instances)
            if not ok:
                queue.halt(
                    failed,
                    kind='shutdown',
                    reason=f'关闭未排期串行实例 [{failed}] 的模拟器失败，已暂停串行调度以避免多开',
                )
                logger.warning(f'Serial queue halted: failed to stop unscheduled emulator [{failed}]')
        except Exception as e:
            logger.warning(f'Serial queue idle emulator cleanup failed: {e}')
        finally:
            with patch_state._SERIAL_HOOK_LOCK:
                patch_state._ACTIVE_ASYNC_SHUTDOWNS = max(0, patch_state._ACTIVE_ASYNC_SHUTDOWNS - 1)

    with patch_state._SERIAL_HOOK_LOCK:
        patch_state._ACTIVE_ASYNC_SHUTDOWNS += 1
    try:
        threading.Thread(target=_worker, daemon=True).start()
    except Exception:
        with patch_state._SERIAL_HOOK_LOCK:
            patch_state._ACTIVE_ASYNC_SHUTDOWNS = max(0, patch_state._ACTIVE_ASYNC_SHUTDOWNS - 1)
        raise


def _finalize_manual_stop_holder(manager, config_name: str, queue=None) -> None:
    if queue is None:
        from module.scheduler.emulator_queue import emulator_queue as queue

    close_on_stop = bool(queue.load_config().get('close_emulator_on_manual_stop', False))
    if close_on_stop:
        def _close_and_release() -> None:
            try:
                try:
                    if queue.has_active_holder_on_same_emulator(config_name):
                        queue.release(config_name)
                        manager.on_worker_info(
                            config_name,
                            f'[{config_name}] 与其他运行实例共用模拟器，已跳过关闭并释放串行队列名额',
                        )
                        return
                    stopped = bool(queue._stop_emulator(config_name))
                except Exception as e:
                    queue.halt(
                        config_name,
                        kind='shutdown',
                        reason=f'手动停止时关闭模拟器失败（{e}），已暂停串行调度',
                    )
                    manager.on_worker_info(
                        config_name,
                        f'[{config_name}] 手动停止关闭模拟器失败，已暂停串行调度：{e}',
                    )
                    return
                if stopped:
                    queue.release(config_name)
                    manager.on_worker_info(
                        config_name,
                        f'[{config_name}] 手动停止已关闭模拟器，释放串行队列名额',
                    )
                else:
                    queue.halt(
                        config_name,
                        kind='shutdown',
                        reason='手动停止时关闭模拟器失败，已暂停串行调度',
                    )
                    manager.on_worker_info(
                        config_name,
                        f'[{config_name}] 手动停止未能确认模拟器已关闭，已暂停串行调度',
                    )
            finally:
                with patch_state._SERIAL_HOOK_LOCK:
                    patch_state._ACTIVE_ASYNC_SHUTDOWNS = max(0, patch_state._ACTIVE_ASYNC_SHUTDOWNS - 1)

        with patch_state._SERIAL_HOOK_LOCK:
            patch_state._ACTIVE_ASYNC_SHUTDOWNS += 1
        try:
            threading.Thread(target=_close_and_release, daemon=True).start()
        except Exception:
            with patch_state._SERIAL_HOOK_LOCK:
                patch_state._ACTIVE_ASYNC_SHUTDOWNS = max(0, patch_state._ACTIVE_ASYNC_SHUTDOWNS - 1)
            raise
    else:
        queue.halt(
            config_name,
            kind='manual_stop',
            reason='手动停止运行中的实例（保留模拟器），已暂停串行调度',
        )
        manager.on_worker_info(
            config_name,
            f'[{config_name}] 手动停止运行中的实例（保留模拟器），已暂停串行调度',
        )


def _snapshot_queue_runtime_readonly(queue) -> dict:
    """Read queue runtime snapshot without triggering dead-PID failure pruning or emulator shutdown."""
    lock_fn = getattr(queue, '_lock', None)
    load_fn = getattr(queue, '_load_runtime_locked', None)
    if callable(lock_fn) and callable(load_fn):
        with lock_fn():
            runtime = load_fn()
            return {
                'holders': dict(runtime.get('holders') or {}),
                'waiters': dict(runtime.get('waiters') or {}),
                'failures': dict(runtime.get('failures') or {}),
                'halted': bool(runtime.get('halted', False)),
                'halt_kind': str(runtime.get('halt_kind', '') or ''),
                'halt_instance': str(runtime.get('halt_instance', '') or ''),
                'halt_reason': str(runtime.get('halt_reason', '') or ''),
            }
    return queue.get_status()


def _reset_serial_queue_on_startup(queue=None) -> dict:
    """Record pre-/post-restart queue failures & halted state while running startup reset."""
    if queue is None:
        from module.scheduler.emulator_queue import emulator_queue as queue

    pre_status = _snapshot_queue_runtime_readonly(queue)
    queue.reset_runtime_on_startup()
    post_status = _snapshot_queue_runtime_readonly(queue)
    return updater_patch.record_startup_cleanup(pre_status, post_status)


def _install_worker_serial_hooks() -> bool:
    import trio
    from alasio.backend.app import app as app_mod
    from alasio.backend.worker.manager import WorkerManager
    from alasio.logger import logger

    changed = False

    if not getattr(app_mod.lifespan, '_aogs_serial_patched', False):
        orig_lifespan = app_mod.lifespan

        @contextlib.asynccontextmanager
        async def _lifespan_with_serial_reset(app):
            try:
                await trio.to_thread.run_sync(_reset_serial_queue_on_startup)
            except Exception as e:
                logger.warning(f'[AlasioPatch] Serial queue startup reset failed: {e}')
            try:
                from module.webui.remote_access import RemoteAccess

                await trio.to_thread.run_sync(RemoteAccess.on_backend_startup)
            except Exception as e:
                logger.warning(f'[AlasioPatch] RemoteAccess startup failed: {e}')
            try:
                async with orig_lifespan(app):
                    yield
            finally:
                try:
                    from module.webui.remote_access import RemoteAccess

                    await trio.to_thread.run_sync(RemoteAccess.on_backend_shutdown)
                except Exception as e:
                    logger.warning(f'[AlasioPatch] RemoteAccess shutdown failed: {e}')

        _lifespan_with_serial_reset._aogs_serial_patched = True
        app_mod.lifespan = _lifespan_with_serial_reset
        changed = True

    if not getattr(WorkerManager.worker_start, '_aogs_serial_patched', False):
        orig_worker_start = WorkerManager.worker_start
        orig_scheduler_stop = WorkerManager.worker_scheduler_stop
        orig_scheduler_continue = WorkerManager.worker_scheduler_continue
        orig_worker_kill = WorkerManager.worker_kill
        orig_worker_force_kill = WorkerManager.worker_force_kill
        orig_handle_disconnect = WorkerManager._handle_disconnect

        def _worker_is_active_for_manual_stop(manager, config: str) -> bool:
            with manager._lock:
                state = manager.state.get(config, None)
                return bool(
                    state is not None
                    and state.state not in ('idle', 'error', 'disconnected')
                    and not state.pending_restart
                )

        def _patched_worker_start(self, mod, config, project_root='', mod_root='', path_main=''):
            from module.scheduler.emulator_queue import emulator_queue

            with patch_state._SERIAL_HOOK_LOCK:
                is_tool_run = config in patch_state._ACTIVE_TOOL_RUNS
            if is_tool_run:
                return orig_worker_start(self, mod, config, project_root, mod_root, path_main)

            with self._lock:
                state = self.state.get(config, None)
                inactive = state is None or state.state in patch_state._STOPPED_WORKER_STATES
            if inactive:
                with patch_state._SERIAL_HOOK_LOCK:
                    patch_state._PENDING_MANUAL_STOP_HOLDERS.discard(config)
                    patch_state._MANUAL_STOP_CONFIGS.discard(config)
                try:
                    emulator_queue.clear_failure(config)
                    if emulator_queue.is_managed(config) and emulator_queue.is_halted_by(config):
                        emulator_queue.resume()
                except Exception as e:
                    logger.warning(f'[AlasioPatch] Serial queue start hook failed for "{config}": {e}')
            ok, msg = orig_worker_start(self, mod, config, project_root, mod_root, path_main)
            if ok:
                updater_patch.clear_resume_cancelled(config, reason='manual_start_requested')
            return ok, msg

        def _patched_worker_scheduler_stop(self, config, restart_resume=False):
            from module.scheduler.emulator_queue import emulator_queue

            with patch_state._SERIAL_HOOK_LOCK:
                is_tool_run = config in patch_state._ACTIVE_TOOL_RUNS
            if is_tool_run:
                return orig_scheduler_stop(self, config, restart_resume=restart_resume)

            with self._lock:
                st_before = self.state.get(config, None)
                prev_state = str(getattr(st_before, 'state', '') or '') if st_before is not None else ''
                was_pending_restart = bool(getattr(st_before, 'pending_restart', False))
                is_update_stop = bool(
                    was_pending_restart and prev_state not in ('restarting', 'updating', 'resuming')
                )
                is_parked_cancel = bool(
                    not restart_resume and prev_state in ('restarting', 'updating', 'resuming')
                )

            ok, msg = orig_scheduler_stop(self, config, restart_resume=restart_resume)
            if ok and not restart_resume and not is_update_stop and not is_parked_cancel:
                try:
                    emulator_queue.clear_failure(config)
                    serial_managed = emulator_queue.is_managed(config)
                    is_holder = False
                    if serial_managed:
                        emulator_queue.cancel_wait(config)
                        if emulator_queue.is_holding(config):
                            emulator_queue.mark_holder_closing(config)
                            is_holder = True
                    with patch_state._SERIAL_HOOK_LOCK:
                        patch_state._MANUAL_STOP_CONFIGS.add(config)
                        if is_holder:
                            patch_state._PENDING_MANUAL_STOP_HOLDERS.add(config)
                except Exception as e:
                    logger.warning(f'[AlasioPatch] Serial queue scheduler_stop hook failed for "{config}": {e}')
            return ok, msg

        def _patched_worker_scheduler_continue(self, config):
            from module.scheduler.emulator_queue import emulator_queue

            with patch_state._SERIAL_HOOK_LOCK:
                is_tool_run = config in patch_state._ACTIVE_TOOL_RUNS
            if is_tool_run:
                return orig_scheduler_continue(self, config)

            ok, msg = orig_scheduler_continue(self, config)
            if ok:
                with patch_state._SERIAL_HOOK_LOCK:
                    was_pending_holder = config in patch_state._PENDING_MANUAL_STOP_HOLDERS
                    patch_state._PENDING_MANUAL_STOP_HOLDERS.discard(config)
                    patch_state._MANUAL_STOP_CONFIGS.discard(config)
                if was_pending_holder:
                    try:
                        emulator_queue.unmark_holder_closing(config)
                    except Exception as e:
                        logger.warning(
                            f'[AlasioPatch] Serial queue scheduler_continue hook failed for "{config}": {e}'
                        )
            return ok, msg

        def _prepare_manual_kill(manager, config: str) -> bool:
            from module.scheduler.emulator_queue import emulator_queue

            if not _worker_is_active_for_manual_stop(manager, config):
                return False
            with patch_state._SERIAL_HOOK_LOCK:
                pending_holder = config in patch_state._PENDING_MANUAL_STOP_HOLDERS
                patch_state._PENDING_MANUAL_STOP_HOLDERS.discard(config)
                patch_state._MANUAL_STOP_CONFIGS.add(config)
                patch_state._KILLING_IN_PROGRESS.add(config)
            try:
                serial_managed = emulator_queue.is_managed(config)
                was_holding = pending_holder or (serial_managed and emulator_queue.is_holding(config))
                emulator_queue.clear_failure(config)
                if serial_managed:
                    emulator_queue.cancel_wait(config)
                if was_holding:
                    emulator_queue.mark_holder_closing(config)
                return was_holding
            except Exception as e:
                logger.warning(f'[AlasioPatch] Serial queue kill prep failed for "{config}": {e}')
                return pending_holder

        def _patched_worker_kill(self, config, restart_resume=False):
            with patch_state._SERIAL_HOOK_LOCK:
                is_tool_run = config in patch_state._ACTIVE_TOOL_RUNS
            if restart_resume or is_tool_run:
                return orig_worker_kill(self, config, restart_resume=restart_resume)
            with self._lock:
                st_before = self.state.get(config, None)
                prev_state = str(getattr(st_before, 'state', '') or '') if st_before is not None else ''
                had_pending_restart = bool(getattr(st_before, 'pending_restart', False))
            was_holding = _prepare_manual_kill(self, config)
            try:
                ok, msg = orig_worker_kill(self, config, restart_resume=False)
            finally:
                with patch_state._SERIAL_HOOK_LOCK:
                    patch_state._KILLING_IN_PROGRESS.discard(config)
            if ok and had_pending_restart and prev_state not in ('restarting', 'updating', 'resuming'):
                updater_patch.record_resume_cancelled(
                    config, prev_state=prev_state, reason='manual_kill_during_update', manual=True
                )
            if ok and was_holding:
                _finalize_manual_stop_holder(self, config)
            elif not ok and was_holding:
                with patch_state._SERIAL_HOOK_LOCK:
                    patch_state._MANUAL_STOP_CONFIGS.discard(config)
                try:
                    from module.scheduler.emulator_queue import emulator_queue

                    emulator_queue.unmark_holder_closing(config)
                except Exception:
                    pass
            return ok, msg

        def _patched_worker_force_kill(self, config, restart_resume=False):
            with patch_state._SERIAL_HOOK_LOCK:
                nested_kill = config in patch_state._KILLING_IN_PROGRESS
                is_tool_run = config in patch_state._ACTIVE_TOOL_RUNS
            if restart_resume or nested_kill or is_tool_run:
                return orig_worker_force_kill(self, config, restart_resume=restart_resume)
            with self._lock:
                st_before = self.state.get(config, None)
                prev_state = str(getattr(st_before, 'state', '') or '') if st_before is not None else ''
                had_pending_restart = bool(getattr(st_before, 'pending_restart', False))
            was_holding = _prepare_manual_kill(self, config)
            try:
                ok, msg = orig_worker_force_kill(self, config, restart_resume=False)
            finally:
                with patch_state._SERIAL_HOOK_LOCK:
                    patch_state._KILLING_IN_PROGRESS.discard(config)
            if ok and had_pending_restart and prev_state not in ('restarting', 'updating', 'resuming'):
                updater_patch.record_resume_cancelled(
                    config, prev_state=prev_state, reason='manual_force_kill_during_update', manual=True
                )
            if ok and was_holding:
                _finalize_manual_stop_holder(self, config)
            elif not ok and was_holding:
                with patch_state._SERIAL_HOOK_LOCK:
                    patch_state._MANUAL_STOP_CONFIGS.discard(config)
                try:
                    from module.scheduler.emulator_queue import emulator_queue

                    emulator_queue.unmark_holder_closing(config)
                except Exception:
                    pass
            return ok, msg

        def _patched_handle_disconnect(self, state):
            from module.scheduler.emulator_queue import emulator_queue

            orig_handle_disconnect(self, state)
            config = state.config
            pending_restart = bool(state.pending_restart)
            final_state = state.state
            with patch_state._SERIAL_HOOK_LOCK:
                was_tool = patch_state._ACTIVE_TOOL_RUNS.pop(config, None) if not pending_restart else None
                was_pending_holder = config in patch_state._PENDING_MANUAL_STOP_HOLDERS
                patch_state._PENDING_MANUAL_STOP_HOLDERS.discard(config)
                was_manual = config in patch_state._MANUAL_STOP_CONFIGS
                patch_state._MANUAL_STOP_CONFIGS.discard(config)
            if pending_restart:
                return
            try:
                emulator_queue.release_device_lease(config)
            except Exception as e:
                logger.warning(f'[AlasioPatch] Device lease release failed for "{config}": {e}')
            if was_tool:
                return
            if was_pending_holder:
                _finalize_manual_stop_holder(self, config)
                return
            if not was_manual:
                try:
                    if emulator_queue.is_managed(config):
                        if final_state == 'error':
                            emulator_queue.fail(config, '实例进程异常退出')
                        else:
                            emulator_queue.cancel_wait(config)
                except Exception as e:
                    logger.warning(f'[AlasioPatch] Serial queue disconnect hook failed for "{config}": {e}')

        _patched_worker_start._aogs_serial_patched = True
        _patched_worker_scheduler_stop._aogs_serial_patched = True
        _patched_worker_scheduler_continue._aogs_serial_patched = True
        _patched_worker_kill._aogs_serial_patched = True
        _patched_worker_force_kill._aogs_serial_patched = True
        _patched_handle_disconnect._aogs_serial_patched = True

        WorkerManager.worker_start = _patched_worker_start
        WorkerManager.worker_scheduler_stop = _patched_worker_scheduler_stop
        WorkerManager.worker_scheduler_continue = _patched_worker_scheduler_continue
        WorkerManager.worker_kill = _patched_worker_kill
        WorkerManager.worker_force_kill = _patched_worker_force_kill
        WorkerManager._handle_disconnect = _patched_handle_disconnect
        changed = True

    if updater_patch.install_update_recovery_hooks():
        changed = True

    return changed
