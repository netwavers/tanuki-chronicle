"""
Artifact Lineage Tree & Visualizer for TANUKI Chronicle.

Constructs hierarchical causal lineage trees from event logs, capturing
ancestor artifacts, tool calls, agent decisions, and execution stages,
and renders them in text (ASCII/Unicode), Markdown, Mermaid, and JSON formats.
"""

from __future__ import annotations
import json
from typing import Any, Dict, List, Optional, Set, Union

from .models import (
    ArtifactLineageNode,
    ExecutionTrace,
    EventType,
    EventStatus,
    TanukiChronicleEvent,
    ToolCallPayload,
)
from .storage import StorageBackend


class ChronicleTree:
    """
    Artifact Lineage Tree and Visualizer.
    
    Extracts deterministic Merkle Lineage trees showing how artifacts were produced
    through multi-agent collaboration, tool invocations, and hypothesis evaluations.
    """

    def __init__(self, trace: ExecutionTrace):
        self.trace = trace
        self.events_by_id: Dict[str, TanukiChronicleEvent] = {
            ev.event_id: ev for ev in trace.events
        }
        # Build artifact lookup tables
        self.artifact_producers: Dict[str, TanukiChronicleEvent] = {}
        self.artifact_metadata_map: Dict[str, Dict[str, Any]] = {}

        for ev in trace.events:
            for art_id in ev.output_artifact_ids:
                # Prioritize ARTIFACT_CREATED events
                if art_id not in self.artifact_producers or ev.event_type == EventType.ARTIFACT_CREATED:
                    self.artifact_producers[art_id] = ev
                if art_id not in self.artifact_metadata_map or ev.event_type == EventType.ARTIFACT_CREATED:
                    self.artifact_metadata_map[art_id] = {
                        "name": ev.metadata.get("artifact_name") or ev.metadata.get("name"),
                        "content_hash": ev.metadata.get("content_hash"),
                        "mime_type": ev.metadata.get("mime_type", "text/markdown"),
                    }

    @classmethod
    def from_storage(cls, storage: StorageBackend, run_id: str) -> ChronicleTree:
        """Instantiate ChronicleTree by reading execution trace from storage."""
        trace = storage.get_trace(run_id)
        return cls(trace)

    @classmethod
    def from_trace(cls, trace: ExecutionTrace) -> ChronicleTree:
        """Instantiate ChronicleTree from an existing ExecutionTrace."""
        return cls(trace)

    def get_all_output_artifact_ids(self) -> List[str]:
        """List all unique artifact IDs output in this trace."""
        seen: Set[str] = set()
        result: List[str] = []
        for ev in self.trace.events:
            for art_id in ev.output_artifact_ids:
                if art_id not in seen:
                    seen.add(art_id)
                    result.append(art_id)
        return result

    def get_terminal_artifact_ids(self) -> List[str]:
        """
        Find terminal artifacts (artifacts that are not consumed as input
        by any subsequent event in this run).
        """
        consumed_ids: Set[str] = set()
        for ev in self.trace.events:
            for inp in ev.input_artifact_ids:
                consumed_ids.add(inp)

        all_outputs = self.get_all_output_artifact_ids()
        terminals = [a for a in all_outputs if a not in consumed_ids]
        return terminals or all_outputs

    def build_lineage_tree(
        self,
        artifact_id: str,
        _visited_global: Optional[Set[str]] = None,
    ) -> ArtifactLineageNode:
        """
        Extract the full lineage tree for a given artifact ID.
        Recursively resolves all input artifacts and intermediate tool calls/decisions.
        """
        if _visited_global is None:
            _visited_global = set()

        is_already_visited = artifact_id in _visited_global
        _visited_global.add(artifact_id)

        meta = self.artifact_metadata_map.get(artifact_id, {})
        art_name = meta.get("name") or artifact_id.split("/")[-1]
        content_hash = meta.get("content_hash") or (
            artifact_id.replace("tanuki://artifact/", "") if artifact_id.startswith("tanuki://") else None
        )
        mime_type = meta.get("mime_type", "text/markdown")

        producing_ev = self.artifact_producers.get(artifact_id)

        if is_already_visited:
            # Return stub node indicating shared reference to prevent cyclic/infinite expansion
            return ArtifactLineageNode(
                artifact_id=artifact_id,
                name=art_name,
                content_hash=content_hash,
                mime_type=mime_type,
                producing_event_id=producing_ev.event_id if producing_ev else None,
                producing_event_type=producing_ev.event_type if producing_ev else None,
                stage_id=producing_ev.stage_id if producing_ev else None,
                agent_id=producing_ev.agent_id if producing_ev else None,
                agent_name=producing_ev.agent_name if producing_ev else None,
                timestamp=producing_ev.timestamp if producing_ev else None,
                status=producing_ev.status if producing_ev else None,
                metadata={"shared_ref": True},
            )

        if not producing_ev:
            # External or initial input artifact without producing event in this run
            return ArtifactLineageNode(
                artifact_id=artifact_id,
                name=art_name,
                content_hash=content_hash,
                mime_type=mime_type,
                metadata={"external_input": True},
            )

        # Extract tool calls and intermediate decisions
        tool_calls: List[ToolCallPayload] = []
        intermediate_ids: List[str] = []
        decision_notes: Optional[str] = None

        if producing_ev.tool_call:
            tool_calls.append(producing_ev.tool_call)

        def _extract_decision(event: TanukiChronicleEvent) -> Optional[str]:
            if "evaluation_notes" in event.metadata:
                appr = event.metadata.get("approved", True)
                return f"Review {'Approved' if appr else 'Rejected'}: {event.metadata['evaluation_notes']}"
            elif "reason" in event.metadata:
                return event.metadata["reason"]
            elif "description" in event.metadata:
                return event.metadata["description"]
            elif "summary" in event.metadata:
                return event.metadata["summary"]
            elif "merge_summary" in event.metadata:
                return f"Merge: {event.metadata['merge_summary']}"
            elif event.world_tree and event.world_tree.falsification_note:
                return f"Falsification: {event.world_tree.falsification_note}"
            return None

        decision_notes = _extract_decision(producing_ev)

        # Backtrack preceding events in same causal branch to find intermediate tool calls / actions
        curr_parents = list(producing_ev.parent_event_ids)
        visited_ev_ids: Set[str] = {producing_ev.event_id}
        input_art_set = set(producing_ev.input_artifact_ids)

        while curr_parents:
            next_parents = []
            for pid in curr_parents:
                if pid in visited_ev_ids:
                    continue
                visited_ev_ids.add(pid)
                parent_ev = self.events_by_id.get(pid)
                if not parent_ev:
                    continue

                # If this parent event produced another artifact, register that artifact as an input
                if parent_ev.output_artifact_ids and parent_ev.event_id != producing_ev.event_id:
                    for out_a in parent_ev.output_artifact_ids:
                        if out_a != artifact_id:
                            input_art_set.add(out_a)
                    # Don't backtrack past other artifact creation boundaries on this line
                    continue

                intermediate_ids.append(parent_ev.event_id)
                if parent_ev.tool_call:
                    tool_calls.insert(0, parent_ev.tool_call)
                if not decision_notes:
                    decision_notes = _extract_decision(parent_ev)

                # Add antecedent inputs
                for inp_a in parent_ev.input_artifact_ids:
                    if inp_a != artifact_id:
                        input_art_set.add(inp_a)

                next_parents.extend(parent_ev.parent_event_ids)
            curr_parents = next_parents

        # Remove self reference
        input_art_set.discard(artifact_id)

        # Deduplicate tool calls (prefer completed spans with duration_ms/result_summary)
        unique_tool_calls: Dict[str, ToolCallPayload] = {}
        for tc in tool_calls:
            cid = tc.call_id or tc.tool_name
            if cid not in unique_tool_calls:
                unique_tool_calls[cid] = tc
            else:
                existing = unique_tool_calls[cid]
                if tc.duration_ms is not None or tc.result_summary or tc.error:
                    unique_tool_calls[cid] = tc
        tool_calls = list(unique_tool_calls.values())

        # Build parents recursively
        parent_nodes: List[ArtifactLineageNode] = []
        for inp_art_id in sorted(list(input_art_set)):
            p_node = self.build_lineage_tree(inp_art_id, _visited_global=_visited_global)
            parent_nodes.append(p_node)

        return ArtifactLineageNode(
            artifact_id=artifact_id,
            name=art_name,
            content_hash=content_hash,
            mime_type=mime_type,
            producing_event_id=producing_ev.event_id,
            producing_event_type=producing_ev.event_type,
            stage_id=producing_ev.stage_id,
            agent_id=producing_ev.agent_id,
            agent_name=producing_ev.agent_name,
            timestamp=producing_ev.timestamp,
            status=producing_ev.status,
            decision_or_notes=decision_notes,
            tool_calls=tool_calls,
            intermediate_event_ids=intermediate_ids,
            parents=parent_nodes,
            metadata=dict(producing_ev.metadata),
        )

    def render_text(
        self,
        artifact_id: Optional[str] = None,
        show_tools: bool = True,
        show_decisions: bool = True,
        unicode_box: bool = True,
    ) -> str:
        """Render lineage tree in ASCII / Unicode box-drawing format."""
        target_id = artifact_id or (self.get_terminal_artifact_ids()[0] if self.get_terminal_artifact_ids() else None)
        if not target_id:
            return "No artifacts found in chronicle trace."

        root_node = self.build_lineage_tree(target_id)
        lines: List[str] = []

        branch_char = "├── " if unicode_box else "+-- "
        last_branch_char = "└── " if unicode_box else "\\-- "
        pipe_char = "│   " if unicode_box else "|   "
        space_char = "    "

        def _format_art_header(node: ArtifactLineageNode) -> str:
            name_part = f"{node.name}" if node.name else "Artifact"
            short_id = node.artifact_id.split("/")[-1][:12]
            if node.stage_id is not None or node.agent_name or node.agent_id:
                agent_disp = node.agent_name or (node.agent_id[:8] if node.agent_id else "unknown")
                stage_part = f" [Stage {node.stage_id} | {agent_disp}]"
            else:
                stage_part = ""
            return f"📦 {name_part} ({short_id}){stage_part}"

        def _render_node(
            node: ArtifactLineageNode,
            prefix: str = "",
            is_last: bool = True,
            is_root: bool = False,
        ) -> None:
            if is_root:
                lines.append(_format_art_header(node))
            else:
                conn = last_branch_char if is_last else branch_char
                if node.metadata.get("shared_ref"):
                    lines.append(f"{prefix}{conn}{_format_art_header(node)} (shared)")
                    return
                elif node.metadata.get("external_input"):
                    lines.append(f"{prefix}{conn}📄 {node.name or node.artifact_id} (input source)")
                    return
                else:
                    lines.append(f"{prefix}{conn}{_format_art_header(node)}")

            next_prefix = prefix if is_root else prefix + (space_char if is_last else pipe_char)

            # Collect child items: decisions, tools, and parent nodes
            sub_items: List[Dict[str, Any]] = []

            if show_decisions and node.decision_or_notes:
                sub_items.append({"type": "decision", "value": node.decision_or_notes})

            if show_tools:
                for tc in node.tool_calls:
                    sub_items.append({"type": "tool", "value": tc})

            for p in node.parents:
                sub_items.append({"type": "parent", "value": p})

            for idx, item in enumerate(sub_items):
                is_last_item = idx == len(sub_items) - 1
                conn = last_branch_char if is_last_item else branch_char

                if item["type"] == "decision":
                    lines.append(f"{next_prefix}{conn}📋 Decision / Note: {item['value']}")
                elif item["type"] == "tool":
                    tc: ToolCallPayload = item["value"]
                    dur = f" [{tc.duration_ms}ms]" if tc.duration_ms is not None else ""
                    args_str = json.dumps(tc.arguments, ensure_ascii=False) if tc.arguments else "{}"
                    if len(args_str) > 40:
                        args_str = args_str[:37] + "..."
                    status_str = f" -> error: {tc.error}" if tc.error else (f" -> {tc.result_summary}" if tc.result_summary else "")
                    lines.append(f"{next_prefix}{conn}🔧 Tool: {tc.tool_name}({args_str}){dur}{status_str}")
                elif item["type"] == "parent":
                    _render_node(
                        item["value"],
                        prefix=next_prefix,
                        is_last=is_last_item,
                        is_root=False,
                    )

        _render_node(root_node, is_root=True)
        return "\n".join(lines)

    def render_markdown(
        self,
        artifact_id: Optional[str] = None,
        show_tools: bool = True,
        show_decisions: bool = True,
    ) -> str:
        """Render lineage tree as structured Markdown."""
        target_id = artifact_id or (self.get_terminal_artifact_ids()[0] if self.get_terminal_artifact_ids() else None)
        if not target_id:
            return "_No artifacts found in chronicle trace._"

        root_node = self.build_lineage_tree(target_id)
        lines: List[str] = [
            f"# Artifact Lineage Tree: `{root_node.name or root_node.artifact_id}`",
            "",
            f"- **Target Artifact ID:** `{root_node.artifact_id}`",
            f"- **MIME Type:** `{root_node.mime_type}`",
            f"- **Run ID:** `{self.trace.run_id}`",
            "",
            "## Lineage Hierarchy",
            "",
        ]

        def _render_md_node(node: ArtifactLineageNode, depth: int = 0) -> None:
            indent = "  " * depth
            name_disp = node.name or node.artifact_id.split("/")[-1]
            short_hash = (node.content_hash[:12] if node.content_hash else node.artifact_id[:16])

            if node.metadata.get("shared_ref"):
                lines.append(f"{indent}- **📦 {name_disp}** (`{short_hash}`) *(shared ancestor)*")
                return
            if node.metadata.get("external_input"):
                lines.append(f"{indent}- 📄 **Input Artifact**: `{name_disp}` (`{short_hash}`)")
                return

            agent_disp = f" — *Stage {node.stage_id}: {node.agent_name or node.agent_id}*" if node.stage_id is not None else ""
            lines.append(f"{indent}- **📦 {name_disp}** (`{short_hash}`){agent_disp}")

            child_indent = "  " * (depth + 1)
            if show_decisions and node.decision_or_notes:
                lines.append(f"{child_indent}- 📋 **Decision / Note:** {node.decision_or_notes}")

            if show_tools:
                for tc in node.tool_calls:
                    dur = f" ({tc.duration_ms}ms)" if tc.duration_ms is not None else ""
                    args_info = f" `args: {json.dumps(tc.arguments, ensure_ascii=False)}`" if tc.arguments else ""
                    err_info = f" *(Error: {tc.error})*" if tc.error else ""
                    res_info = f" — *{tc.result_summary}*" if tc.result_summary else ""
                    lines.append(f"{child_indent}- 🔧 **Tool Call:** `{tc.tool_name}`{dur}{args_info}{res_info}{err_info}")

            for p in node.parents:
                _render_md_node(p, depth + 1)

        _render_md_node(root_node, depth=0)
        return "\n".join(lines)

    def render_mermaid(self, artifact_id: Optional[str] = None) -> str:
        """Render lineage tree as Mermaid flowchart."""
        target_id = artifact_id or (self.get_terminal_artifact_ids()[0] if self.get_terminal_artifact_ids() else None)
        if not target_id:
            return "```mermaid\ngraph TD\n    Empty[\"No artifacts\"]\n```"

        root_node = self.build_lineage_tree(target_id)
        lines = ["```mermaid", "graph TD"]
        visited_nodes: Set[str] = set()

        def _mermaid_id(art_id: str) -> str:
            clean = art_id.replace("tanuki://artifact/", "").replace("-", "_").replace(".", "_")
            return f"Art_{clean[:10]}"

        def _traverse(node: ArtifactLineageNode) -> None:
            m_id = _mermaid_id(node.artifact_id)
            if m_id not in visited_nodes:
                visited_nodes.add(m_id)
                name = node.name or node.artifact_id.split("/")[-1]
                agent_info = f"<br/><i>{node.agent_name or node.agent_id} (Stage {node.stage_id})</i>" if node.stage_id is not None else ""
                lines.append(f"    {m_id}[\"📦 {name}{agent_info}\"]")

            for p in node.parents:
                p_id = _mermaid_id(p.artifact_id)
                _traverse(p)
                label = ""
                if node.tool_calls:
                    label = f"|{node.tool_calls[0].tool_name}|"
                elif node.agent_name:
                    label = f"|{node.agent_name}|"
                lines.append(f"    {p_id} -->{label} {m_id}")

        _traverse(root_node)
        lines.append("```")
        return "\n".join(lines)

    def render_json(self, artifact_id: Optional[str] = None, indent: int = 2) -> str:
        """Serialize lineage tree node hierarchy as JSON."""
        target_id = artifact_id or (self.get_terminal_artifact_ids()[0] if self.get_terminal_artifact_ids() else None)
        if not target_id:
            return "{}"
        node = self.build_lineage_tree(target_id)
        return node.model_dump_json(indent=indent)

    def dump(
        self,
        artifact_id: Optional[str] = None,
        format: str = "text",
        **kwargs,
    ) -> str:
        """
        Universal dump dispatcher for artifact lineage trees.
        Supports formats: 'text', 'markdown', 'mermaid', 'json'.
        """
        fmt = format.lower()
        if fmt in ("text", "ascii", "unicode", "tree"):
            return self.render_text(artifact_id=artifact_id, **kwargs)
        elif fmt in ("markdown", "md"):
            return self.render_markdown(artifact_id=artifact_id, **kwargs)
        elif fmt in ("mermaid", "dag"):
            return self.render_mermaid(artifact_id=artifact_id)
        elif fmt == "json":
            return self.render_json(artifact_id=artifact_id, **kwargs)
        else:
            raise ValueError(f"Unsupported lineage format: '{format}'. Use 'text', 'markdown', 'mermaid', or 'json'.")

    @classmethod
    def dump_artifact(
        cls,
        artifact_id: str,
        trace: Optional[ExecutionTrace] = None,
        storage: Optional[StorageBackend] = None,
        run_id: Optional[str] = None,
        format: str = "text",
        **kwargs,
    ) -> str:
        """
        Convenience classmethod: ChronicleTree.dump(artifact_id, trace=...)
        """
        if trace is not None:
            inst = cls(trace)
        elif storage is not None and run_id is not None:
            inst = cls.from_storage(storage, run_id)
        else:
            raise ValueError("Either 'trace' or ('storage' and 'run_id') must be provided to ChronicleTree.dump_artifact.")
        return inst.dump(artifact_id=artifact_id, format=format, **kwargs)
