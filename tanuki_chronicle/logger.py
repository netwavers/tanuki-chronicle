"""
Low-Invasive Event Logger & Trace API for TANUKI Chronicle.

Provides clean, ergonomic APIs for recording workflow events, tool call spans,
artifact lineage (CAS), and hypothesis branching.
"""

from __future__ import annotations
import contextvars
from datetime import datetime, timezone
import functools
import inspect
from pathlib import Path
import time
from typing import Any, Callable, Dict, List, Optional, Tuple, Union
import uuid

from .cas import CASStore
from .models import (
    ArtifactNode,
    EventStatus,
    EventType,
    TanukiChronicleEvent,
    ToolCallPayload,
    WorldTreeContext,
)
from .storage import StorageBackend, JsonlStorageBackend, DualStorageBackend, get_storage

_CURRENT_LOGGER: contextvars.ContextVar[Optional[ChronicleLogger]] = contextvars.ContextVar(
    "current_chronicle_logger", default=None
)


def get_current_logger() -> Optional[ChronicleLogger]:
    """Retrieve logger instance from active context."""
    return _CURRENT_LOGGER.get()


def set_current_logger(logger: Optional[ChronicleLogger]) -> None:
    """Set active context logger."""
    _CURRENT_LOGGER.set(logger)


class NoOpToolTraceContext:
    """Safe no-op context when no active ChronicleLogger exists."""

    def __init__(
        self,
        tool_name: str = "noop",
        arguments: Optional[Dict[str, Any]] = None,
        call_id: Optional[str] = None,
    ):
        self.tool_name = tool_name
        self.arguments = arguments or {}
        self.call_id = call_id or str(uuid.uuid4())
        self.result_summary: Optional[str] = None
        self.output_artifact_ids: List[str] = []
        self.metadata: Dict[str, Any] = {}
        self.error: Optional[str] = None
        self.status: EventStatus = EventStatus.SUCCESS
        self.start_event: Optional[TanukiChronicleEvent] = None
        self.completion_event: Optional[TanukiChronicleEvent] = None

    def set_result(
        self,
        summary: Optional[str] = None,
        output_artifact_ids: Optional[List[str]] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        if summary is not None:
            self.result_summary = summary
        if output_artifact_ids:
            self.output_artifact_ids.extend(output_artifact_ids)
        if metadata:
            self.metadata.update(metadata)

    def set_error(self, error_message: str) -> None:
        self.error = error_message
        self.status = EventStatus.FAILURE

    def __enter__(self) -> NoOpToolTraceContext:
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> bool:
        return False


class ToolTraceContext:
    """Context object yielded by `trace_tool` context manager."""

    def __init__(
        self,
        logger: ChronicleLogger,
        tool_name: str,
        arguments: Optional[Dict[str, Any]] = None,
        input_artifact_ids: Optional[List[str]] = None,
        parent_event_ids: Optional[List[str]] = None,
        call_id: Optional[str] = None,
    ):
        self.logger = logger
        self.tool_name = tool_name
        self.arguments = arguments or {}
        self.input_artifact_ids = list(input_artifact_ids or [])
        self.parent_event_ids = list(parent_event_ids or [])
        self.call_id = call_id or str(uuid.uuid4())

        self.result_summary: Optional[str] = None
        self.output_artifact_ids: List[str] = []
        self.metadata: Dict[str, Any] = {}
        self.error: Optional[str] = None
        self.status: EventStatus = EventStatus.SUCCESS

        self.start_event: Optional[TanukiChronicleEvent] = None
        self.completion_event: Optional[TanukiChronicleEvent] = None
        self._start_perf_time: float = 0.0

    def set_result(
        self,
        summary: Optional[str] = None,
        output_artifact_ids: Optional[List[str]] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Set execution result metadata before exiting context."""
        if summary is not None:
            self.result_summary = summary
        if output_artifact_ids:
            self.output_artifact_ids.extend(output_artifact_ids)
        if metadata:
            self.metadata.update(metadata)

    def set_error(self, error_message: str) -> None:
        """Mark tool execution as failed with error message."""
        self.error = error_message
        self.status = EventStatus.FAILURE

    def __enter__(self) -> ToolTraceContext:
        self._start_perf_time = time.perf_counter()
        # Record start event
        start_payload = ToolCallPayload(
            tool_name=self.tool_name,
            call_id=self.call_id,
            arguments=self.arguments,
        )
        self.start_event = self.logger.record_event(
            event_type=EventType.TOOL_CALL_STARTED,
            status=EventStatus.IN_PROGRESS,
            parent_event_ids=self.parent_event_ids if self.parent_event_ids else None,
            input_artifact_ids=self.input_artifact_ids,
            tool_call=start_payload,
            metadata={"call_id": self.call_id},
        )
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> bool:
        duration_ms = (time.perf_counter() - self._start_perf_time) * 1000.0

        if exc_val is not None:
            self.status = EventStatus.FAILURE
            self.error = f"{exc_type.__name__}: {str(exc_val)}"

        comp_payload = ToolCallPayload(
            tool_name=self.tool_name,
            call_id=self.call_id,
            arguments=self.arguments,
            result_summary=self.result_summary,
            duration_ms=round(duration_ms, 3),
            error=self.error,
        )

        parents = [self.start_event.event_id] if self.start_event else []
        self.completion_event = self.logger.record_event(
            event_type=EventType.TOOL_CALL_COMPLETED,
            status=self.status,
            parent_event_ids=parents,
            input_artifact_ids=self.input_artifact_ids,
            output_artifact_ids=self.output_artifact_ids,
            tool_call=comp_payload,
            metadata=self.metadata,
        )
        # Propagate exception
        return False


class ChronicleLogger:
    """
    High-level, low-invasive event logger for TANUKI Chronicle.
    Supports causal DAG chaining, Content-Addressable Storage (CAS),
    and dual streaming backends (JSONL + SQLite).
    """

    def __init__(
        self,
        run_id: Optional[str] = None,
        stage_id: Union[str, int] = 1,
        agent_id: str = "default",
        agent_name: Optional[str] = None,
        storage: Optional[Union[StorageBackend, str]] = None,
        cas: Optional[CASStore] = None,
        auto_link_parents: bool = True,
    ):
        self.run_id = run_id or f"run-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}-{uuid.uuid4().hex[:6]}"
        self.stage_id = stage_id
        self.agent_id = agent_id
        self.agent_name = agent_name

        if storage is None:
            self.storage = DualStorageBackend()
        elif isinstance(storage, str):
            self.storage = get_storage(storage)
        else:
            self.storage = storage

        self.cas = cas or CASStore()
        self.auto_link_parents = auto_link_parents

        self.last_event_id: Optional[str] = None
        self._previous_logger: Optional[ChronicleLogger] = None
        self._completed: bool = False

    def __enter__(self) -> ChronicleLogger:
        self._previous_logger = get_current_logger()
        set_current_logger(self)
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> bool:
        try:
            if exc_val is not None:
                self.record_failure(f"{exc_type.__name__}: {str(exc_val)}")
            elif not self._completed:
                self.task_completed()
        finally:
            set_current_logger(self._previous_logger)
        return False

    def set_stage(self, stage_id: Union[str, int]) -> None:
        """Update current stage index or identifier."""
        self.stage_id = stage_id

    def set_agent(self, agent_id: str, agent_name: Optional[str] = None) -> None:
        """Update current agent context."""
        self.agent_id = agent_id
        if agent_name:
            self.agent_name = agent_name

    def record_event(
        self,
        event_type: Union[EventType, str],
        status: EventStatus = EventStatus.SUCCESS,
        parent_event_ids: Optional[List[str]] = None,
        input_artifact_ids: Optional[List[str]] = None,
        output_artifact_ids: Optional[List[str]] = None,
        tool_call: Optional[ToolCallPayload] = None,
        world_tree: Optional[WorldTreeContext] = None,
        metadata: Optional[Dict[str, Any]] = None,
        event_id: Optional[str] = None,
        timestamp: Optional[str] = None,
    ) -> TanukiChronicleEvent:
        """
        Record a generic Chronicle event. Automatically links parent DAG if enabled.
        """
        ev_type = event_type if isinstance(event_type, EventType) else EventType(event_type)

        # Determine causal parents
        if parent_event_ids is not None:
            resolved_parents = list(parent_event_ids)
        elif self.auto_link_parents and self.last_event_id:
            resolved_parents = [self.last_event_id]
        else:
            resolved_parents = []

        ev = TanukiChronicleEvent(
            event_id=event_id or str(uuid.uuid4()),
            run_id=self.run_id,
            stage_id=self.stage_id,
            agent_id=self.agent_id,
            agent_name=self.agent_name,
            parent_event_ids=resolved_parents,
            event_type=ev_type,
            timestamp=timestamp or datetime.now(timezone.utc).isoformat(),
            input_artifact_ids=input_artifact_ids or [],
            output_artifact_ids=output_artifact_ids or [],
            tool_call=tool_call,
            status=status,
            world_tree=world_tree,
            metadata=metadata or {},
        )

        self.storage.append_event(ev)
        self.last_event_id = ev.event_id
        return ev

    def task_init(
        self,
        title: str,
        description: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> TanukiChronicleEvent:
        """Record task initiation."""
        meta = {"title": title}
        if description:
            meta["description"] = description
        if metadata:
            meta.update(metadata)
        return self.record_event(
            event_type=EventType.TASK_INIT,
            status=EventStatus.SUCCESS,
            metadata=meta,
        )

    def task_completed(
        self,
        summary: Optional[str] = None,
        output_artifact_ids: Optional[List[str]] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> TanukiChronicleEvent:
        """Record task completion."""
        self._completed = True
        meta = {}
        if summary:
            meta["summary"] = summary
        if metadata:
            meta.update(metadata)
        return self.record_event(
            event_type=EventType.TASK_COMPLETED,
            status=EventStatus.SUCCESS,
            output_artifact_ids=output_artifact_ids,
            metadata=meta,
        )

    def stage_transition(
        self,
        new_stage_id: Union[str, int],
        reason: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> TanukiChronicleEvent:
        """Record transition to next pipeline stage."""
        old_stage = self.stage_id
        self.set_stage(new_stage_id)
        meta = {"from_stage": old_stage, "to_stage": new_stage_id}
        if reason:
            meta["reason"] = reason
        if metadata:
            meta.update(metadata)
        return self.record_event(
            event_type=EventType.STAGE_TRANSITION,
            status=EventStatus.SUCCESS,
            metadata=meta,
        )

    def agent_invoked(
        self,
        target_agent_id: str,
        target_agent_name: Optional[str] = None,
        prompt_or_task: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> TanukiChronicleEvent:
        """Record invocation or handoff to a specific agent."""
        meta = {"target_agent_id": target_agent_id}
        if target_agent_name:
            meta["target_agent_name"] = target_agent_name
        if prompt_or_task:
            meta["prompt_or_task"] = prompt_or_task
        if metadata:
            meta.update(metadata)
        return self.record_event(
            event_type=EventType.AGENT_INVOKED,
            status=EventStatus.SUCCESS,
            metadata=meta,
        )

    def trace_tool(
        self,
        tool_name: str,
        arguments: Optional[Dict[str, Any]] = None,
        input_artifact_ids: Optional[List[str]] = None,
        parent_event_ids: Optional[List[str]] = None,
        call_id: Optional[str] = None,
    ) -> ToolTraceContext:
        """Context manager to measure and log tool call execution spans."""
        return ToolTraceContext(
            logger=self,
            tool_name=tool_name,
            arguments=arguments,
            input_artifact_ids=input_artifact_ids,
            parent_event_ids=parent_event_ids,
            call_id=call_id,
        )

    def record_artifact(
        self,
        name: str,
        content: Union[str, bytes],
        mime_type: str = "text/markdown",
        input_artifact_ids: Optional[List[str]] = None,
        metadata: Optional[Dict[str, Any]] = None,
        ext: Optional[str] = None,
    ) -> Tuple[ArtifactNode, TanukiChronicleEvent]:
        """
        Store artifact content in Content-Addressable Storage (CAS), compute
        SHA-256 Merkle hash, and log an `artifact_created` event.
        """
        extension = ext or ("md" if mime_type == "text/markdown" else "bin")
        if isinstance(content, str):
            content_hash, file_path = self.cas.store_text(content, ext=extension)
            size_bytes = len(content.encode("utf-8"))
        else:
            content_hash, file_path = self.cas.store_bytes(content, ext=extension)
            size_bytes = len(content)

        artifact_id = f"tanuki://artifact/{content_hash}"

        ev = self.record_event(
            event_type=EventType.ARTIFACT_CREATED,
            status=EventStatus.SUCCESS,
            input_artifact_ids=input_artifact_ids or [],
            output_artifact_ids=[artifact_id],
            metadata={"artifact_name": name, "content_hash": content_hash, "mime_type": mime_type},
        )

        node = ArtifactNode(
            artifact_id=artifact_id,
            content_hash=content_hash,
            uri=str(file_path),
            name=name,
            mime_type=mime_type,
            size_bytes=size_bytes,
            created_at=ev.timestamp,
            created_by_event_id=ev.event_id,
            derived_from_artifact_ids=list(input_artifact_ids or []),
            metadata=metadata or {},
        )

        return node, ev

    def record_decision(
        self,
        summary: str,
        rationale: Optional[str] = None,
        choices: Optional[List[str]] = None,
        selected: Optional[str] = None,
        input_artifact_ids: Optional[List[str]] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> TanukiChronicleEvent:
        """Record an agent's decision, evaluation, or filter step."""
        meta = {"summary": summary}
        if rationale:
            meta["rationale"] = rationale
        if choices is not None:
            meta["choices"] = choices
        if selected is not None:
            meta["selected"] = selected
        if metadata:
            meta.update(metadata)
        return self.record_event(
            event_type=EventType.REVIEW_EVALUATED,
            status=EventStatus.SUCCESS,
            input_artifact_ids=input_artifact_ids,
            metadata=meta,
        )

    def record_hypothesis_branch(
        self,
        branch_id: str,
        hypothesis_id: str,
        parent_commit_ids: Optional[List[str]] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> TanukiChronicleEvent:
        """Record creation of a hypothesis exploration branch in the World Tree."""
        wt = WorldTreeContext(
            branch_id=branch_id,
            hypothesis_id=hypothesis_id,
            parent_commit_ids=parent_commit_ids or [],
        )
        return self.record_event(
            event_type=EventType.HYPOTHESIS_BRANCHED,
            status=EventStatus.SUCCESS,
            world_tree=wt,
            metadata=metadata,
        )

    def record_branch_merge(
        self,
        branch_id: str,
        merged_parent_event_ids: List[str],
        summary: Optional[str] = None,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> TanukiChronicleEvent:
        """Record merging of parallel hypothesis branches (Multi-parent Fan-in)."""
        wt = WorldTreeContext(branch_id=branch_id)
        meta = {"merge_summary": summary} if summary else {}
        if metadata:
            meta.update(metadata)
        return self.record_event(
            event_type=EventType.BRANCH_MERGED,
            status=EventStatus.SUCCESS,
            parent_event_ids=merged_parent_event_ids,
            world_tree=wt,
            metadata=meta,
        )

    def record_failure(
        self,
        error: str,
        falsification_note: Optional[str] = None,
        event_type: EventType = EventType.FAILURE_CAPTURED,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> TanukiChronicleEvent:
        """
        Record a failure or hypothesis falsification as reusable knowledge.
        """
        wt = WorldTreeContext(falsification_note=falsification_note) if falsification_note else None
        meta = {"error": error}
        if metadata:
            meta.update(metadata)
        return self.record_event(
            event_type=event_type,
            status=EventStatus.FAILURE,
            world_tree=wt,
            metadata=meta,
        )

    def record_review(
        self,
        target_stage_or_artifact: str,
        approved: bool,
        evaluation_notes: str,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> TanukiChronicleEvent:
        """Record formal stage or artifact review evaluation."""
        meta = {
            "target": target_stage_or_artifact,
            "approved": approved,
            "evaluation_notes": evaluation_notes,
        }
        if metadata:
            meta.update(metadata)
        return self.record_event(
            event_type=EventType.REVIEW_EVALUATED,
            status=EventStatus.SUCCESS if approved else EventStatus.BLOCKED,
            metadata=meta,
        )

    def close(self) -> None:
        """Flush and close storage resources."""
        if hasattr(self.storage, "close"):
            self.storage.close()


# -----------------------------------------------------------------------------
# Ergonomic Top-Level Helpers & Context Managers
# -----------------------------------------------------------------------------

class ChronicleRunContext:
    """Helper context manager for running an agent task with chronicle logging."""

    def __init__(
        self,
        title: Optional[str] = None,
        run_id: Optional[str] = None,
        stage_id: Union[str, int] = 1,
        agent_id: str = "default",
        agent_name: Optional[str] = None,
        storage: Optional[Union[StorageBackend, str]] = None,
        cas: Optional[CASStore] = None,
        metadata: Optional[Dict[str, Any]] = None,
        description: Optional[str] = None,
    ):
        self.logger = ChronicleLogger(
            run_id=run_id,
            stage_id=stage_id,
            agent_id=agent_id,
            agent_name=agent_name,
            storage=storage,
            cas=cas,
        )
        self.title = title or f"Task Run {self.logger.run_id}"
        self.description = description
        self.metadata = metadata

    def __enter__(self) -> ChronicleLogger:
        self.logger.__enter__()
        self.logger.task_init(
            title=self.title,
            description=self.description,
            metadata=self.metadata,
        )
        return self.logger

    def __exit__(self, exc_type, exc_val, exc_tb) -> bool:
        return self.logger.__exit__(exc_type, exc_val, exc_tb)


def chronicle_run(
    title: Optional[str] = None,
    run_id: Optional[str] = None,
    stage_id: Union[str, int] = 1,
    agent_id: str = "default",
    agent_name: Optional[str] = None,
    storage: Optional[Union[StorageBackend, str]] = None,
    cas: Optional[CASStore] = None,
    metadata: Optional[Dict[str, Any]] = None,
    description: Optional[str] = None,
) -> ChronicleRunContext:
    """
    Convenient context manager to start and trace an agent run.
    
    Usage:
        with chronicle_run(title="Daily News Update", agent_name="tanuki-news") as logger:
            with trace_tool("fetch_rss", arguments={"url": url}):
                ...
    """
    return ChronicleRunContext(
        title=title,
        run_id=run_id,
        stage_id=stage_id,
        agent_id=agent_id,
        agent_name=agent_name,
        storage=storage,
        cas=cas,
        metadata=metadata,
        description=description,
    )


def trace_tool(
    tool_name_or_func: Optional[Union[str, Callable]] = None,
    *,
    tool_name: Optional[str] = None,
    arguments: Optional[Dict[str, Any]] = None,
    input_artifact_ids: Optional[List[str]] = None,
    parent_event_ids: Optional[List[str]] = None,
    call_id: Optional[str] = None,
) -> Union[ToolTraceContext, NoOpToolTraceContext, Callable]:
    """
    Universal trace tool helper. Works both as a context manager and as a decorator.

    Usage as Context Manager:
        with trace_tool("fetch_rss", arguments={"feed": "tech"}) as span:
            data = fetch()
            span.set_result(summary=f"Got {len(data)} items")

    Usage as Decorator:
        @trace_tool(tool_name="summarize_article")
        def summarize(text):
            return llm(text)

        @trace_tool
        def query_database(q):
            return db.query(q)
    """
    # 1. Used as bare decorator: @trace_tool
    if callable(tool_name_or_func):
        fn = tool_name_or_func
        name = fn.__name__

        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            logger = get_current_logger()
            if not logger:
                return fn(*args, **kwargs)

            # Build argument dictionary
            try:
                sig = inspect.signature(fn)
                bound = sig.bind(*args, **kwargs)
                bound.apply_defaults()
                clean_args = {k: repr(v)[:200] for k, v in bound.arguments.items()}
            except Exception:
                clean_args = {"args_len": len(args), "kwargs_keys": list(kwargs.keys())}

            with logger.trace_tool(tool_name=name, arguments=clean_args) as span:
                result = fn(*args, **kwargs)
                if result is not None:
                    span.set_result(summary=repr(result)[:200])
                return result

        return wrapper

    # Determine resolved tool name
    resolved_name = tool_name or (tool_name_or_func if isinstance(tool_name_or_func, str) else "tool")

    # 2. Used as decorator factory if used as @trace_tool(tool_name="custom")
    # To support both decorator factory and context manager:
    class DualTraceContextDecorator:
        def __init__(self, name: str, args: Optional[Dict[str, Any]]):
            self.name = name
            self.args = args

        def __call__(self, fn: Callable) -> Callable:
            @functools.wraps(fn)
            def wrapper(*args, **kwargs):
                logger = get_current_logger()
                if not logger:
                    return fn(*args, **kwargs)

                try:
                    sig = inspect.signature(fn)
                    bound = sig.bind(*args, **kwargs)
                    bound.apply_defaults()
                    clean_args = {k: repr(v)[:200] for k, v in bound.arguments.items()}
                except Exception:
                    clean_args = {"args_len": len(args), "kwargs_keys": list(kwargs.keys())}

                with logger.trace_tool(tool_name=self.name, arguments=clean_args) as span:
                    result = fn(*args, **kwargs)
                    if result is not None:
                        span.set_result(summary=repr(result)[:200])
                    return result

            return wrapper

        def __enter__(self):
            logger = get_current_logger()
            if logger is not None:
                self._ctx = logger.trace_tool(
                    tool_name=self.name,
                    arguments=self.args,
                    input_artifact_ids=input_artifact_ids,
                    parent_event_ids=parent_event_ids,
                    call_id=call_id,
                )
            else:
                self._ctx = NoOpToolTraceContext(
                    tool_name=self.name,
                    arguments=self.args,
                    call_id=call_id,
                )
            return self._ctx.__enter__()

        def __exit__(self, exc_type, exc_val, exc_tb):
            return self._ctx.__exit__(exc_type, exc_val, exc_tb)

    return DualTraceContextDecorator(resolved_name, arguments)


def record_artifact(
    name: str,
    content: Union[str, bytes],
    mime_type: str = "text/markdown",
    input_artifact_ids: Optional[List[str]] = None,
    metadata: Optional[Dict[str, Any]] = None,
    ext: Optional[str] = None,
) -> Tuple[Optional[ArtifactNode], Optional[TanukiChronicleEvent]]:
    """
    Module-level helper to record an artifact.
    If an active ChronicleLogger exists, saves to CAS and records lineage event.
    """
    logger = get_current_logger()
    if logger:
        return logger.record_artifact(
            name=name,
            content=content,
            mime_type=mime_type,
            input_artifact_ids=input_artifact_ids,
            metadata=metadata,
            ext=ext,
        )
    # Safe fallback if no logger active: store in default CAS without emitting event
    cas = CASStore()
    extension = ext or ("md" if mime_type == "text/markdown" else "bin")
    if isinstance(content, str):
        content_hash, file_path = cas.store_text(content, ext=extension)
        size_bytes = len(content.encode("utf-8"))
    else:
        content_hash, file_path = cas.store_bytes(content, ext=extension)
        size_bytes = len(content)

    artifact_id = f"tanuki://artifact/{content_hash}"
    node = ArtifactNode(
        artifact_id=artifact_id,
        content_hash=content_hash,
        uri=str(file_path),
        name=name,
        mime_type=mime_type,
        size_bytes=size_bytes,
        created_at=datetime.now(timezone.utc).isoformat(),
        created_by_event_id="standalone",
        derived_from_artifact_ids=list(input_artifact_ids or []),
        metadata=metadata or {},
    )
    return node, None


def record_decision(
    summary: str,
    rationale: Optional[str] = None,
    choices: Optional[List[str]] = None,
    selected: Optional[str] = None,
    input_artifact_ids: Optional[List[str]] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> Optional[TanukiChronicleEvent]:
    """Module-level helper to record a decision or evaluation."""
    logger = get_current_logger()
    if logger:
        return logger.record_decision(
            summary=summary,
            rationale=rationale,
            choices=choices,
            selected=selected,
            input_artifact_ids=input_artifact_ids,
            metadata=metadata,
        )
    return None


def record_failure(
    error: str,
    falsification_note: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> Optional[TanukiChronicleEvent]:
    """Module-level helper to record a failure event."""
    logger = get_current_logger()
    if logger:
        return logger.record_failure(
            error=error,
            falsification_note=falsification_note,
            metadata=metadata,
        )
    return None


def stage_transition(
    new_stage_id: Union[str, int],
    reason: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> Optional[TanukiChronicleEvent]:
    """Module-level helper to transition pipeline stage."""
    logger = get_current_logger()
    if logger:
        return logger.stage_transition(
            new_stage_id=new_stage_id,
            reason=reason,
            metadata=metadata,
        )
    return None


def agent_invoked(
    target_agent_id: str,
    target_agent_name: Optional[str] = None,
    prompt_or_task: Optional[str] = None,
    metadata: Optional[Dict[str, Any]] = None,
) -> Optional[TanukiChronicleEvent]:
    """Module-level helper to log an agent handoff."""
    logger = get_current_logger()
    if logger:
        return logger.agent_invoked(
            target_agent_id=target_agent_id,
            target_agent_name=target_agent_name,
            prompt_or_task=prompt_or_task,
            metadata=metadata,
        )
    return None
