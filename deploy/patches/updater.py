"""Update recovery intent tracking, deduplication, and lifecycle logging hooks."""

from __future__ import annotations

import os
import secrets
import threading
from typing import Any

_RECOVERY_LOCK = threading.Lock()
_MANUAL_CANCELLED_CONFIGS: set[str] = set()
_RESUMED_IN_SESSION: set[str] = set()
_AWAITING_FIRST_SLOT: set[str] = set()
_FIRST_SLOT_RECORDED: set[str] = set()
_CURRENT_TRACE_ID: str = ''
_ACTIVE_HANDOFF_ID: str = ''
_INSTANCE_TRACES: dict[str, list[dict[str, Any]]] = {}
_STARTUP_CLEANUP_HISTORY: list[dict[str, Any]] = []
_UPDATE_CHECK_FAILURES: list[dict[str, Any]] = []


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


def _ensure_trace_id_locked() -> str:
    global _CURRENT_TRACE_ID
    if not _CURRENT_TRACE_ID:
        _CURRENT_TRACE_ID = secrets.token_hex(6)
    return _CURRENT_TRACE_ID


def _append_trace_event(config: str, stage: str, **fields: Any) -> tuple[str, str]:
    cfg = str(config or '').strip()
    with _RECOVERY_LOCK:
        trace_id = _ensure_trace_id_locked()
        handoff_id = _ACTIVE_HANDOFF_ID
        if cfg:
            _INSTANCE_TRACES.setdefault(cfg, []).append(
                {'config': cfg, 'stage': stage, 'trace_id': trace_id, 'handoff_id': handoff_id, **fields}
            )
    return trace_id, handoff_id


def _log_trace_stage(stage: str, config: str, **fields: Any) -> None:
    """Append a per-instance trace event and emit a structured [UpdateRecovery] log line."""
    from alasio.logger import logger

    trace_id, handoff_id = _append_trace_event(config, stage, **fields)
    parts = [f'config="{config}"', f'trace="{trace_id}"']
    if handoff_id:
        parts.append(f'handoff="{handoff_id}"')
    for key, val in fields.items():
        if isinstance(val, bool):
            parts.append(f'{key}={str(val).lower()}')
        else:
            parts.append(f'{key}="{val}"')
    logger.info(f'[UpdateRecovery][{stage}] ' + ' '.join(parts))


def reset_recovery_tracking(*, clear_traces: bool = True) -> None:
    """Reset per-cycle recovery tracking sets (startup / tests)."""
    global _CURRENT_TRACE_ID, _ACTIVE_HANDOFF_ID
    with _RECOVERY_LOCK:
        _MANUAL_CANCELLED_CONFIGS.clear()
        _RESUMED_IN_SESSION.clear()
        _AWAITING_FIRST_SLOT.clear()
        _FIRST_SLOT_RECORDED.clear()
        _ACTIVE_HANDOFF_ID = ''
        if clear_traces:
            _CURRENT_TRACE_ID = ''
            _INSTANCE_TRACES.clear()
            _STARTUP_CLEANUP_HISTORY.clear()
            _UPDATE_CHECK_FAILURES.clear()


def get_recovery_trace(config: str | None = None) -> Any:
    """Return a snapshot of recorded per-instance lifecycle trace events."""
    with _RECOVERY_LOCK:
        if config is not None:
            return [dict(ev) for ev in _INSTANCE_TRACES.get(str(config), ())]
        return {cfg: [dict(ev) for ev in evs] for cfg, evs in _INSTANCE_TRACES.items()}


def get_startup_cleanup_history() -> list[dict[str, Any]]:
    """Return recorded pre-/post-restart serial queue cleanup snapshots."""
    with _RECOVERY_LOCK:
        return [dict(item) for item in _STARTUP_CLEANUP_HISTORY]


def get_update_check_failures() -> list[dict[str, Any]]:
    """Return recorded update-check / update-apply failure entries."""
    with _RECOVERY_LOCK:
        return [dict(item) for item in _UPDATE_CHECK_FAILURES]


def classify_update_check_error(error: BaseException | str) -> str:
    """Classify an update check/apply failure separately from recovery handoffs."""
    msg = str(error or '').strip()
    lower = msg.lower()
    err_type = type(error).__name__ if isinstance(error, BaseException) else ''
    if '未提交改动' in msg or 'dirty' in lower:
        return 'dirty_workspace'
    if '128' in lower and ('git' in lower or 'exit' in lower or 'status' in lower or 'fatal:' in lower):
        return 'git_exit_128'
    if isinstance(error, TimeoutError) or 'timed out' in lower or 'timeout' in lower:
        return 'timeout'
    if any(tok in lower for tok in (
        'could not resolve', 'unable to access', 'connection', 'ssl', 'proxy',
        'network', 'mirror', 'dns', 'http', 'reset by peer',
    )):
        return 'network_error'
    if 'git' in err_type.lower() or 'git' in lower or 'fatal:' in lower:
        return 'git_error'
    return 'unknown_error'


def record_update_check_failure(mod: str, error: BaseException | str, *, stage: str = 'check') -> dict[str, Any]:
    """Record and log an update-check failure separately from UpdateRecovery."""
    from alasio.logger import logger

    mod_name = str(mod or '').strip() or 'unknown'
    detail = str(error or '').strip() or 'unknown error'
    err_type = type(error).__name__ if isinstance(error, BaseException) else 'Error'
    category = classify_update_check_error(error)
    entry = {'mod': mod_name, 'stage': stage, 'category': category, 'error_type': err_type, 'reason': detail}
    with _RECOVERY_LOCK:
        _UPDATE_CHECK_FAILURES.append(entry)
    logger.warning(
        f'[UpdateCheck][check_failed] mod="{mod_name}" stage="{stage}" '
        f'category="{category}" error_type="{err_type}" reason="{detail}"'
    )
    return dict(entry)


def _summarize_queue_snapshot(status: dict | None) -> dict[str, Any]:
    st = status if isinstance(status, dict) else {}
    failures = st.get('failures') if isinstance(st.get('failures'), dict) else {}
    holders = st.get('holders') if isinstance(st.get('holders'), dict) else {}
    waiters = st.get('waiters') if isinstance(st.get('waiters'), dict) else {}
    return {
        'failures': {str(k): dict(v) if isinstance(v, dict) else {'reason': str(v)} for k, v in failures.items()},
        'failure_configs': sorted(str(k) for k in failures.keys()),
        'halted': bool(st.get('halted', False)),
        'halt_kind': str(st.get('halt_kind', '') or ''),
        'halt_instance': str(st.get('halt_instance', '') or ''),
        'holders': sorted(str(k) for k in holders.keys()),
        'waiters': sorted(str(k) for k in waiters.keys()),
    }


def record_startup_cleanup(pre_status: dict | None, post_status: dict | None) -> dict[str, Any]:
    """Record and log pre-/post-restart serial queue failures and halted state."""
    from alasio.logger import logger

    pre = _summarize_queue_snapshot(pre_status)
    post = _summarize_queue_snapshot(post_status)
    with _RECOVERY_LOCK:
        trace_id = _CURRENT_TRACE_ID
        handoff_id = _ACTIVE_HANDOFF_ID
        entry = {'trace_id': trace_id, 'handoff_id': handoff_id, 'pre': pre, 'post': post}
        _STARTUP_CLEANUP_HISTORY.append(entry)
    logger.info(
        f'[UpdateRecovery][startup_cleanup] trace="{trace_id}" handoff="{handoff_id}" '
        f'pre_failures={pre["failure_configs"]} pre_halted={pre["halted"]} '
        f'pre_halt_kind="{pre["halt_kind"]}" pre_halt_instance="{pre["halt_instance"]}" '
        f'pre_holders={pre["holders"]} pre_waiters={pre["waiters"]} '
        f'post_failures={post["failure_configs"]} post_halted={post["halted"]} '
        f'post_holders={post["holders"]} post_waiters={post["waiters"]}'
    )
    return entry


def record_resume_cancelled(config: str, *, prev_state: str = '', reason: str = 'manual_stop', manual: bool = True) -> None:
    """Record and log auto-resume cancellation for a single instance."""
    cfg = str(config or '').strip()
    if not cfg:
        return
    with _RECOVERY_LOCK:
        if manual:
            _MANUAL_CANCELLED_CONFIGS.add(cfg)
        _AWAITING_FIRST_SLOT.discard(cfg)
    _log_trace_stage('resume_cancelled', cfg, prev_state=prev_state, reason=reason, manual=bool(manual))


def clear_resume_cancelled(config: str, *, reason: str = '') -> None:
    """Clear manual-cancel mark when the user explicitly starts a config again."""
    cfg = str(config or '').strip()
    if not cfg:
        return
    with _RECOVERY_LOCK:
        was_cancelled = cfg in _MANUAL_CANCELLED_CONFIGS
        _MANUAL_CANCELLED_CONFIGS.discard(cfg)
    if was_cancelled and reason:
        _log_trace_stage('intent_restored', cfg, reason=reason)


def record_first_slot_acquired(
    config: str, *, task: str = '', reason: str = 'acquired', source: str = 'try_acquire',
) -> bool:
    """Log the first serial slot acquisition after update recovery, at most once per session."""
    from alasio.logger import logger

    cfg = str(config or '').strip()
    if not cfg:
        return False
    with _RECOVERY_LOCK:
        if cfg not in _AWAITING_FIRST_SLOT or cfg in _FIRST_SLOT_RECORDED:
            return False
        _AWAITING_FIRST_SLOT.discard(cfg)
        _FIRST_SLOT_RECORDED.add(cfg)
        trace_id = _ensure_trace_id_locked()
        handoff_id = _ACTIVE_HANDOFF_ID
        _INSTANCE_TRACES.setdefault(cfg, []).append({
            'config': cfg, 'stage': 'first_slot_acquire', 'trace_id': trace_id,
            'handoff_id': handoff_id, 'task': str(task or ''), 'source': str(source or ''), 'reason': str(reason or ''),
        })
    logger.info(
        f'[UpdateRecovery][first_slot_acquire] config="{cfg}" trace="{trace_id}" '
        f'handoff="{handoff_id}" task="{task}" source="{source}" reason="{reason}"'
    )
    return True


def install_update_recovery_hooks() -> bool:
    """Idempotently install lifecycle logging and deduplication hooks for update recovery."""
    from alasio.backend.app.restart.restart_step import RestartStep
    from alasio.backend.app.restart.resume_file import RESUME_TOKEN_ENV, ResumeFiles
    from alasio.backend.app.restart.update_check import ModUpdateCheck
    from alasio.backend.worker.manager import WorkerManager
    from alasio.logger import logger
    from module.scheduler.emulator_queue import EmulatorQueue

    changed = False

    # 1) Lifecycle point 1: Update/restart stop request
    if not getattr(WorkerManager.restart_begin, '_aogs_update_recovery_patched', False):
        orig_restart_begin = WorkerManager.restart_begin

        def _patched_restart_begin(self):
            with self._lock:
                already_restarting = self._restart is not None
                park_state = str(getattr(self, 'park_state', 'restarting') or 'restarting')
                pre_snapshot = {cfg: (str(st.state), bool(st.pending_restart)) for cfg, st in self.state.items()}
            if not already_restarting:
                reset_recovery_tracking(clear_traces=True)
                with _RECOVERY_LOCK:
                    _ensure_trace_id_locked()
            waiting = orig_restart_begin(self)
            for cfg in sorted(pre_snapshot):
                prev_state, _ = pre_snapshot[cfg]
                if prev_state in ('starting', 'running', 'scheduler-waiting'):
                    _log_trace_stage(
                        'stop_request', cfg, park_state=park_state, prev_state=prev_state,
                        intent='resume', reason='update_stop_requested',
                    )
                elif prev_state == 'resuming':
                    _log_trace_stage(
                        'stop_request', cfg, park_state=park_state, prev_state=prev_state,
                        intent='resume', reason='queued_resume_carried',
                    )
                elif prev_state in ('scheduler-stopping', 'killing', 'force-killing'):
                    _log_trace_stage(
                        'stop_request', cfg, park_state=park_state, prev_state=prev_state,
                        intent='skip', reason='already_stopping_manually',
                    )
            return waiting

        _patched_restart_begin._aogs_update_recovery_patched = True
        WorkerManager.restart_begin = _patched_restart_begin
        changed = True

    # 2a) Lifecycle point 2: Auto-resume cancellation on parked/resuming configs
    if not getattr(WorkerManager._cancel_or_keep_resume, '_aogs_update_recovery_patched', False):
        orig_cancel_or_keep = WorkerManager._cancel_or_keep_resume

        def _patched_cancel_or_keep_resume(self, state, restart_resume):
            cfg, prev_state = state.config, str(state.state)
            result = orig_cancel_or_keep(self, state, restart_resume)
            if result is not None and result[0] is True and (
                prev_state == 'resuming' or (prev_state in ('restarting', 'updating') and not restart_resume)
            ):
                record_resume_cancelled(cfg, prev_state=prev_state, reason='manual_stop_cancelled_auto_resume', manual=True)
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
                record_resume_cancelled(cfg, prev_state=prev_state, reason='restart_flow_cancelled', manual=False)

        _patched_restart_cancel._aogs_update_recovery_patched = True
        WorkerManager.restart_cancel = _patched_restart_cancel
        changed = True

    # 3) Lifecycle point 3: Handoff payload generation (dedupe + filter manual cancels)
    if not getattr(ResumeFiles._write_and_announce, '_aogs_update_recovery_patched', False):
        orig_write_and_announce = ResumeFiles._write_and_announce

        def _patched_write_and_announce(self, configs, owner, actions, updated_all_at):
            global _ACTIVE_HANDOFF_ID
            unique, duplicates = dedupe_configs(configs)
            with _RECOVERY_LOCK:
                cancelled = set(_MANUAL_CANCELLED_CONFIGS)
            final_configs = [cfg for cfg in unique if cfg not in cancelled]
            skipped_cancelled = [cfg for cfg in unique if cfg in cancelled]

            file_path, credential = orig_write_and_announce(
                self, final_configs, owner, actions, updated_all_at
            )
            handoff_id = str(credential or '').partition('-')[0][:12]
            with _RECOVERY_LOCK:
                _ACTIVE_HANDOFF_ID = handoff_id
                trace_id = _ensure_trace_id_locked()

            for cfg in duplicates:
                _log_trace_stage('handoff_write', cfg, owner=owner, intent='dedup', reason='duplicate_in_handoff')
            for cfg in skipped_cancelled:
                _log_trace_stage('handoff_write', cfg, owner=owner, intent='skip', reason='cancelled_before_handoff')
            for cfg in final_configs:
                _log_trace_stage('handoff_write', cfg, owner=owner, intent='resume', reason='handoff_recorded')
            if not final_configs:
                logger.info(
                    f'[UpdateRecovery][handoff_write] trace="{trace_id}" handoff="{handoff_id}" '
                    f'owner="{owner}" configs=0 status="ok" reason="no_intended_configs"'
                )
            return file_path, credential

        _patched_write_and_announce._aogs_update_recovery_patched = True
        ResumeFiles._write_and_announce = _patched_write_and_announce
        changed = True

    # 4a) Lifecycle point 4: Deduplicate handoff payload on read and reset per-session tracking
    if not getattr(ResumeFiles.read, '_aogs_update_recovery_patched', False):
        orig_read = ResumeFiles.read

        def _patched_read(self):
            global _ACTIVE_HANDOFF_ID, _CURRENT_TRACE_ID
            handoff_id = str(os.environ.get(RESUME_TOKEN_ENV, '') or '').partition('-')[0][:12]
            record = orig_read(self)
            if record is not None:
                reset_recovery_tracking(clear_traces=False)
                with _RECOVERY_LOCK:
                    _ACTIVE_HANDOFF_ID = handoff_id
                    if not _CURRENT_TRACE_ID and handoff_id:
                        _CURRENT_TRACE_ID = handoff_id
                unique, duplicates = dedupe_configs(record.configs)
                for cfg in duplicates:
                    _log_trace_stage('handoff_received', cfg, owner=record.owner, intent='dedup', reason='duplicate_in_handoff')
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
            with _RECOVERY_LOCK:
                trace_id, handoff_id = _CURRENT_TRACE_ID, _ACTIVE_HANDOFF_ID
            if record is None:
                logger.info('[UpdateRecovery][handoff_received] configs=0 status="ok" recovery_failure=false reason="no_handoff_record"')
                return None
            if not record.configs:
                logger.info(
                    f'[UpdateRecovery][handoff_received] trace="{trace_id}" handoff="{handoff_id}" '
                    f'owner="{record.owner}" configs=0 status="ok" recovery_failure=false reason="empty_handoff"'
                )
                return record
            manager = self.worker_manager
            with manager._lock:
                state_map = {cfg: str(st.state) for cfg, st in manager.state.items()}
            for cfg in record.configs:
                cur_state = state_map.get(cfg, 'idle')
                if cur_state == 'resuming':
                    _log_trace_stage('handoff_received', cfg, owner=record.owner, intent='queued', reason='handoff_accepted')
                else:
                    _log_trace_stage('handoff_received', cfg, owner=record.owner, intent='skip', state=cur_state, reason='already_active_or_restarting')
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
                trace_id = _CURRENT_TRACE_ID
                handoff_id = _ACTIVE_HANDOFF_ID
            if already_resumed:
                msg = f'Worker already resumed in this recovery session: "{config}"'
                logger.info(
                    f'[UpdateRecovery][resume_start] config="{config}" trace="{trace_id}" '
                    f'handoff="{handoff_id}" mod="{mod}" status="skipped" reason="already_resumed_in_session"'
                )
                return False, msg
            if manually_cancelled:
                msg = f'Auto resume was cancelled for "{config}"'
                logger.info(
                    f'[UpdateRecovery][resume_start] config="{config}" trace="{trace_id}" '
                    f'handoff="{handoff_id}" mod="{mod}" status="skipped" reason="cancelled_by_manual_stop"'
                )
                return False, msg
            try:
                ok, msg = orig_worker_resume(self, mod, config, project_root, mod_root, path_main)
            except Exception as e:
                logger.error(
                    f'[UpdateRecovery][resume_start] config="{config}" trace="{trace_id}" '
                    f'handoff="{handoff_id}" mod="{mod}" status="error" reason="{e}"'
                )
                raise
            if ok:
                with _RECOVERY_LOCK:
                    _RESUMED_IN_SESSION.add(config)
                    _AWAITING_FIRST_SLOT.add(config)
                _log_trace_stage(
                    'resume_start', config, mod=str(mod), status='started', reason='auto_resume_started',
                )
            else:
                logger.info(
                    f'[UpdateRecovery][resume_start] config="{config}" trace="{trace_id}" '
                    f'handoff="{handoff_id}" mod="{mod}" status="skipped" reason="{msg}"'
                )
            return ok, msg

        _patched_worker_resume._aogs_update_recovery_patched = True
        WorkerManager.worker_resume = _patched_worker_resume
        changed = True

    # 6a) Lifecycle point 6: First serial slot acquisition (direct try_acquire)
    if not getattr(EmulatorQueue.try_acquire, '_aogs_update_recovery_patched', False):
        orig_try_acquire = EmulatorQueue.try_acquire

        def _patched_try_acquire(self, instance, task='', is_long_task=None, pid=None):
            acquired, reason = orig_try_acquire(self, instance, task=task, is_long_task=is_long_task, pid=pid)
            if acquired:
                record_first_slot_acquired(instance, task=task, reason=reason, source='try_acquire')
            return acquired, reason

        _patched_try_acquire._aogs_update_recovery_patched = True
        EmulatorQueue.try_acquire = _patched_try_acquire
        changed = True

    # 6b) Lifecycle point 6: First serial slot acquisition (cross-process status observation)
    if not getattr(EmulatorQueue.get_status, '_aogs_update_recovery_patched', False):
        orig_get_status = EmulatorQueue.get_status

        def _patched_get_status(self):
            status = orig_get_status(self)
            holders = status.get('holders') if isinstance(status, dict) else None
            if isinstance(holders, dict) and holders:
                with _RECOVERY_LOCK:
                    awaiting = set(_AWAITING_FIRST_SLOT)
                for cfg in sorted(awaiting):
                    holder = holders.get(cfg)
                    if isinstance(holder, dict) and not holder.get('closing', False):
                        record_first_slot_acquired(
                            cfg, task=str(holder.get('task', '') or ''),
                            reason='observed_holder', source='queue_status',
                        )
            return status

        _patched_get_status._aogs_update_recovery_patched = True
        EmulatorQueue.get_status = _patched_get_status
        changed = True

    # 7a) Separate update-check failure logging (distinct from empty handoffs)
    if not getattr(ModUpdateCheck._request_check, '_aogs_update_recovery_patched', False):
        orig_request_check = ModUpdateCheck._request_check

        async def _patched_request_check(self):
            import trio

            try:
                return await orig_request_check(self)
            except trio.Cancelled:
                raise
            except Exception as e:
                record_update_check_failure(self.name, e, stage='check')
                raise

        _patched_request_check._aogs_update_recovery_patched = True
        ModUpdateCheck._request_check = _patched_request_check
        changed = True

    # 7b) Separate update-apply failure logging
    if not getattr(RestartStep.update_mod_repo, '_aogs_update_recovery_patched', False):
        orig_update_mod_repo = RestartStep.update_mod_repo

        async def _patched_update_mod_repo(self, name, flow=None):
            result = await orig_update_mod_repo(self, name, flow=flow)
            if result is None:
                mod = self.update_check.mods.get(name, None)
                if mod is not None and mod.mirrors is not None and mod.info.state == 'error' and mod.info.error:
                    record_update_check_failure(name, mod.info.error, stage='apply')
            return result

        _patched_update_mod_repo._aogs_update_recovery_patched = True
        RestartStep.update_mod_repo = _patched_update_mod_repo
        changed = True

    return changed
