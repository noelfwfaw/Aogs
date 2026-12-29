"""Update recovery intent tracking, deduplication, and lifecycle logging hooks."""

from __future__ import annotations

import threading

_RECOVERY_LOCK = threading.Lock()
_MANUAL_CANCELLED_CONFIGS: set[str] = set()
_RESUMED_IN_SESSION: set[str] = set()


def dedupe_configs(configs) -> tuple[list[str], list[str]]:
    """Deduplicate config names preserving order; return (unique, duplicates)."""
    unique: list[str] = []
    duplicates: list[str] = []
    seen: set[str] = set()
    for raw in configs or ():
        name = str(raw or '').strip()
        if not name:
            continue
        if name in seen:
            duplicates.append(name)
            continue
        seen.add(name)
        unique.append(name)
    return unique, duplicates


def reset_recovery_tracking() -> None:
    """Reset per-cycle recovery tracking sets (startup / tests)."""
    with _RECOVERY_LOCK:
        _MANUAL_CANCELLED_CONFIGS.clear()
        _RESUMED_IN_SESSION.clear()


def record_resume_cancelled(
    config: str,
    *,
    prev_state: str = '',
    reason: str = 'manual_stop',
    manual: bool = True,
) -> None:
    """Record and log auto-resume cancellation for a single instance."""
    from alasio.logger import logger

    cfg = str(config or '').strip()
    if not cfg:
        return
    if manual:
        with _RECOVERY_LOCK:
            _MANUAL_CANCELLED_CONFIGS.add(cfg)
    logger.info(
        f'[UpdateRecovery][resume_cancelled] config="{cfg}" '
        f'prev_state="{prev_state}" reason="{reason}"'
    )


def clear_resume_cancelled(config: str, *, reason: str = '') -> None:
    """Clear manual-cancel mark when the user explicitly starts a config again."""
    from alasio.logger import logger

    cfg = str(config or '').strip()
    if not cfg:
        return
    with _RECOVERY_LOCK:
        was_cancelled = cfg in _MANUAL_CANCELLED_CONFIGS
        _MANUAL_CANCELLED_CONFIGS.discard(cfg)
    if was_cancelled and reason:
        logger.info(
            f'[UpdateRecovery][intent_restored] config="{cfg}" reason="{reason}"'
        )


def install_update_recovery_hooks() -> bool:
    """Idempotently install lifecycle logging and deduplication hooks for update recovery."""
    from alasio.backend.app.restart.restart_step import RestartStep
    from alasio.backend.app.restart.resume_file import ResumeFiles
    from alasio.backend.worker.manager import WorkerManager
    from alasio.logger import logger

    changed = False

    # 1) Lifecycle point 1: Update/restart stop request
    if not getattr(WorkerManager.restart_begin, '_aogs_update_recovery_patched', False):
        orig_restart_begin = WorkerManager.restart_begin

        def _patched_restart_begin(self):
            with self._lock:
                already_restarting = self._restart is not None
                park_state = str(getattr(self, 'park_state', 'restarting') or 'restarting')
                pre_snapshot = {
                    cfg: (str(st.state), bool(st.pending_restart))
                    for cfg, st in self.state.items()
                }
            if not already_restarting:
                reset_recovery_tracking()

            waiting = orig_restart_begin(self)

            for cfg in sorted(pre_snapshot):
                prev_state, _ = pre_snapshot[cfg]
                if prev_state in ('starting', 'running', 'scheduler-waiting'):
                    logger.info(
                        f'[UpdateRecovery][stop_request] config="{cfg}" '
                        f'park_state="{park_state}" prev_state="{prev_state}" '
                        f'intent="resume" reason="update_stop_requested"'
                    )
                elif prev_state == 'resuming':
                    logger.info(
                        f'[UpdateRecovery][stop_request] config="{cfg}" '
                        f'park_state="{park_state}" prev_state="{prev_state}" '
                        f'intent="resume" reason="queued_resume_carried"'
                    )
                elif prev_state in ('scheduler-stopping', 'killing', 'force-killing'):
                    logger.info(
                        f'[UpdateRecovery][stop_request] config="{cfg}" '
                        f'park_state="{park_state}" prev_state="{prev_state}" '
                        f'intent="skip" reason="already_stopping_manually"'
                    )
            return waiting

        _patched_restart_begin._aogs_update_recovery_patched = True
        WorkerManager.restart_begin = _patched_restart_begin
        changed = True

    # 2a) Lifecycle point 2: Auto-resume cancellation on parked/resuming configs
    if not getattr(WorkerManager._cancel_or_keep_resume, '_aogs_update_recovery_patched', False):
        orig_cancel_or_keep = WorkerManager._cancel_or_keep_resume

        def _patched_cancel_or_keep_resume(self, state, restart_resume):
            cfg = state.config
            prev_state = str(state.state)
            result = orig_cancel_or_keep(self, state, restart_resume)
            if (
                result is not None
                and result[0] is True
                and (
                    prev_state == 'resuming'
                    or (prev_state in ('restarting', 'updating') and not restart_resume)
                )
            ):
                record_resume_cancelled(
                    cfg,
                    prev_state=prev_state,
                    reason='manual_stop_cancelled_auto_resume',
                    manual=True,
                )
            return result

        _patched_cancel_or_keep_resume._aogs_update_recovery_patched = True
        WorkerManager._cancel_or_keep_resume = _patched_cancel_or_keep_resume
        changed = True

    # 2b) Lifecycle point 2: Global restart flow cancel
    if not getattr(WorkerManager.restart_cancel, '_aogs_update_recovery_patched', False):
        orig_restart_cancel = WorkerManager.restart_cancel

        def _patched_restart_cancel(self):
            with self._lock:
                affected = sorted(
                    (cfg, str(st.state))
                    for cfg, st in self.state.items()
                    if st.pending_restart or st.state in ('restarting', 'updating', 'resuming')
                )
            orig_restart_cancel(self)
            for cfg, prev_state in affected:
                record_resume_cancelled(
                    cfg,
                    prev_state=prev_state,
                    reason='restart_flow_cancelled',
                    manual=False,
                )

        _patched_restart_cancel._aogs_update_recovery_patched = True
        WorkerManager.restart_cancel = _patched_restart_cancel
        changed = True

    # 3) Lifecycle point 3: Handoff payload generation (dedupe + filter manual cancels)
    if not getattr(ResumeFiles._write_and_announce, '_aogs_update_recovery_patched', False):
        orig_write_and_announce = ResumeFiles._write_and_announce

        def _patched_write_and_announce(self, configs, owner, actions, updated_all_at):
            unique, duplicates = dedupe_configs(configs)
            for cfg in duplicates:
                logger.info(
                    f'[UpdateRecovery][handoff_write] config="{cfg}" '
                    f'owner="{owner}" intent="dedup" reason="duplicate_in_handoff"'
                )
            with _RECOVERY_LOCK:
                cancelled = set(_MANUAL_CANCELLED_CONFIGS)
            final_configs: list[str] = []
            for cfg in unique:
                if cfg in cancelled:
                    logger.info(
                        f'[UpdateRecovery][handoff_write] config="{cfg}" '
                        f'owner="{owner}" intent="skip" reason="cancelled_before_handoff"'
                    )
                    continue
                final_configs.append(cfg)
                logger.info(
                    f'[UpdateRecovery][handoff_write] config="{cfg}" '
                    f'owner="{owner}" intent="resume" reason="handoff_recorded"'
                )
            if not final_configs:
                logger.info(
                    f'[UpdateRecovery][handoff_write] owner="{owner}" '
                    f'configs=0 reason="no_intended_configs"'
                )
            return orig_write_and_announce(self, final_configs, owner, actions, updated_all_at)

        _patched_write_and_announce._aogs_update_recovery_patched = True
        ResumeFiles._write_and_announce = _patched_write_and_announce
        changed = True

    # 4a) Lifecycle point 4: Deduplicate handoff payload on read and reset per-session tracking
    if not getattr(ResumeFiles.read, '_aogs_update_recovery_patched', False):
        orig_read = ResumeFiles.read

        def _patched_read(self):
            record = orig_read(self)
            if record is not None:
                reset_recovery_tracking()
                unique, duplicates = dedupe_configs(record.configs)
                for cfg in duplicates:
                    logger.info(
                        f'[UpdateRecovery][handoff_received] config="{cfg}" '
                        f'owner="{record.owner}" intent="dedup" reason="duplicate_in_handoff"'
                    )
                record.configs = unique
            return record

        _patched_read._aogs_update_recovery_patched = True
        ResumeFiles.read = _patched_read
        changed = True

    # 4b) Lifecycle point 4: Post-restart handoff receipt per-instance logging
    if not getattr(RestartStep.read_resume_intent, '_aogs_update_recovery_patched', False):
        orig_read_resume_intent = RestartStep.read_resume_intent

        async def _patched_read_resume_intent(self):
            record = await orig_read_resume_intent(self)
            if record is None:
                logger.info(
                    '[UpdateRecovery][handoff_received] configs=0 reason="no_handoff_record"'
                )
                return None
            if not record.configs:
                logger.info(
                    f'[UpdateRecovery][handoff_received] owner="{record.owner}" '
                    f'configs=0 reason="empty_handoff"'
                )
                return record
            manager = self.worker_manager
            with manager._lock:
                state_map = {cfg: str(st.state) for cfg, st in manager.state.items()}
            for cfg in record.configs:
                cur_state = state_map.get(cfg, 'idle')
                if cur_state == 'resuming':
                    logger.info(
                        f'[UpdateRecovery][handoff_received] config="{cfg}" '
                        f'owner="{record.owner}" intent="queued" reason="handoff_accepted"'
                    )
                else:
                    logger.info(
                        f'[UpdateRecovery][handoff_received] config="{cfg}" '
                        f'owner="{record.owner}" intent="skip" state="{cur_state}" '
                        f'reason="already_active_or_restarting"'
                    )
            return record

        _patched_read_resume_intent._aogs_update_recovery_patched = True
        RestartStep.read_resume_intent = _patched_read_resume_intent
        changed = True

    # 5) Lifecycle point 5: Actual worker resume start with at-most-once guard
    if not getattr(WorkerManager.worker_resume, '_aogs_update_recovery_patched', False):
        orig_worker_resume = WorkerManager.worker_resume

        def _patched_worker_resume(self, mod, config, project_root='', mod_root='', path_main=''):
            with _RECOVERY_LOCK:
                already_resumed = config in _RESUMED_IN_SESSION
                manually_cancelled = config in _MANUAL_CANCELLED_CONFIGS
            if already_resumed:
                msg = f'Worker already resumed in this recovery session: "{config}"'
                logger.info(
                    f'[UpdateRecovery][resume_start] config="{config}" mod="{mod}" '
                    f'status="skipped" reason="already_resumed_in_session"'
                )
                return False, msg
            if manually_cancelled:
                msg = f'Auto resume was cancelled for "{config}"'
                logger.info(
                    f'[UpdateRecovery][resume_start] config="{config}" mod="{mod}" '
                    f'status="skipped" reason="cancelled_by_manual_stop"'
                )
                return False, msg
            try:
                ok, msg = orig_worker_resume(
                    self, mod, config, project_root, mod_root, path_main
                )
            except Exception as e:
                logger.error(
                    f'[UpdateRecovery][resume_start] config="{config}" mod="{mod}" '
                    f'status="error" reason="{e}"'
                )
                raise
            if ok:
                with _RECOVERY_LOCK:
                    _RESUMED_IN_SESSION.add(config)
                logger.info(
                    f'[UpdateRecovery][resume_start] config="{config}" mod="{mod}" '
                    f'status="started" reason="auto_resume_started"'
                )
            else:
                logger.info(
                    f'[UpdateRecovery][resume_start] config="{config}" mod="{mod}" '
                    f'status="skipped" reason="{msg}"'
                )
            return ok, msg

        _patched_worker_resume._aogs_update_recovery_patched = True
        WorkerManager.worker_resume = _patched_worker_resume
        changed = True

    return changed
