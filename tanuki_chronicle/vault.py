"""
Documents Vault & AST Knowledge Base Synchronizer for TANUKI Chronicle.

Bridges execution traces, Merkle lineage, and runtime metrics to the
Documents Vault (Archive/Devlog, Archive/Telemetry) and coordinates
AST compilation for TANUKI Knowledge Base (knowledge.db).
"""

from __future__ import annotations
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from typing import Any, Dict, List, Optional, Tuple, Union

from .models import ExecutionTrace, TanukiChronicleEvent, EventType, EventStatus
from .trace import TraceAnalyzer


def generate_tanuki_hash(content: str) -> str:
    """Generate SHA-256 integrity hash for stripped UTF-8 Markdown."""
    return hashlib.sha256(content.strip().encode("utf-8")).hexdigest()


class VaultExporter:
    """
    Exports Chronicle traces to Documents Vault and synchronizes with
    the TANUKI AST Knowledge Base.
    """

    def __init__(
        self,
        vault_dir: Optional[Union[str, Path]] = None,
        devlog_dir: Optional[Union[str, Path]] = None,
        telemetry_dir: Optional[Union[str, Path]] = None,
        tanuki_dir: Optional[Union[str, Path]] = None,
    ):
        # Resolve root locations
        if vault_dir is not None:
            self.vault_dir = Path(vault_dir).resolve()
        else:
            # Default to standard PyProjects/Documents if present
            std_vault = Path("/home/tanuki/PyProjects/Documents")
            self.vault_dir = std_vault if std_vault.is_dir() else Path.cwd() / "Documents"

        self.devlog_dir = (
            Path(devlog_dir).resolve()
            if devlog_dir is not None
            else self.vault_dir / "Archive" / "Devlog"
        )
        self.telemetry_dir = (
            Path(telemetry_dir).resolve()
            if telemetry_dir is not None
            else self.vault_dir / "Archive" / "Telemetry"
        )
        self.tanuki_dir = (
            Path(tanuki_dir).resolve()
            if tanuki_dir is not None
            else (
                Path("/home/tanuki/PyProjects/TANUKI")
                if Path("/home/tanuki/PyProjects/TANUKI").is_dir()
                else self.vault_dir.parent / "TANUKI"
            )
        )

    def _ensure_analyzer(
        self, trace_or_analyzer: Union[ExecutionTrace, TraceAnalyzer]
    ) -> TraceAnalyzer:
        if isinstance(trace_or_analyzer, TraceAnalyzer):
            return trace_or_analyzer
        return TraceAnalyzer(trace_or_analyzer)

    def format_devlog_content(
        self,
        trace_or_analyzer: Union[ExecutionTrace, TraceAnalyzer],
        title: str,
        summary: Optional[str] = None,
        changes: Optional[Union[str, List[str]]] = None,
        verify: Optional[str] = None,
        decisions: Optional[str] = None,
        next_steps: Optional[Union[str, List[str]]] = None,
        scope: str = "PyProjects",
        session_type: str = "実装",
        record_date: Optional[datetime.date] = None,
    ) -> Tuple[str, str]:
        """
        Format trace into standard TanukiJournal format v2 Markdown with SHA-256 hash.
        Returns tuple of (full_markdown_content, tanuki_hash).
        """
        analyzer = self._ensure_analyzer(trace_or_analyzer)
        today = record_date or datetime.date.today()
        date_str = today.strftime("%Y%m%d")

        def _clean_str(val: Optional[str]) -> str:
            if not val:
                return ""
            return val.replace("\\n", "\n").strip()

        # Normalize summary
        if not summary:
            stage_sums = analyzer.get_stage_summaries()
            stages_text = ", ".join([f"Stage {s['stage_id']}" for s in stage_sums])
            summary = (
                f"TANUKI Chronicle 実行トレース `{analyzer.trace.run_id}` を書庫へ同期。"
                f"（総イベント数: {analyzer.event_count}件, ステージ: {stages_text or '単一'}）"
            )
        else:
            summary = _clean_str(summary)

        def _format_list_items(items: Union[str, List[str]]) -> str:
            if isinstance(items, str):
                cleaned = _clean_str(items)
                return cleaned if cleaned else "- なし"
            if not items:
                return "- なし"
            formatted = []
            for item in items:
                c = _clean_str(item)
                if not c:
                    continue
                if c.startswith("- "):
                    formatted.append(c)
                else:
                    formatted.append(f"- {c}")
            return "\n".join(formatted) if formatted else "- なし"

        # Normalize changes
        if changes is not None:
            changes_block = _format_list_items(changes)
        else:
            # Auto-generate from tool calls and artifacts
            auto_changes = []
            for ev in analyzer.trace.events:
                if ev.event_type == EventType.TOOL_CALL_COMPLETED and ev.tool_call:
                    auto_changes.append(f"ツール実行: `{ev.tool_call.tool_name}` ({ev.tool_call.result_summary or '完了'})")
                elif ev.event_type == EventType.ARTIFACT_CREATED:
                    arts = ", ".join(ev.output_artifact_ids)
                    auto_changes.append(f"成果物生成: `{arts}`")
            changes_block = "\n".join(f"- {c}" for c in auto_changes) if auto_changes else "- なし"

        # Normalize verify
        if not verify:
            failures = sum(1 for ev in analyzer.trace.events if ev.status == EventStatus.FAILURE or ev.event_type == EventType.FAILURE_CAPTURED)
            verify = f"- Chronicle トレース検証: 正常完了 (総イベント数: {analyzer.event_count}, 失敗検知: {failures}件)"
        else:
            verify = _clean_str(verify)

        # Normalize next steps
        next_block = _format_list_items(next_steps) if next_steps is not None else "- なし"

        decisions_str = _clean_str(decisions)

        body = f"""# 🐾 開発日誌_{date_str}_{title}

## 📅 メタ
- 記録日: {today.isoformat()}
- スコープ: {scope}
- セッション種別: {session_type}
- Chronicle Run ID: `{analyzer.trace.run_id}`

## 🌟 概要
{summary.strip()}

## 🛠 変更
{changes_block.strip()}

## ✅ 検証
{verify.strip()}
"""
        if decisions_str:
            body += f"""
## ⚠️ 決定・制約
{decisions_str}
"""
        body += f"""
## 🚀 次回
{next_block.strip()}

---
"""
        tanuki_hash = generate_tanuki_hash(body)
        full_content = body + f"<!-- Tanuki-Hash: {tanuki_hash} -->\n"
        return full_content, tanuki_hash

    def export_devlog(
        self,
        trace_or_analyzer: Union[ExecutionTrace, TraceAnalyzer],
        title: str,
        summary: Optional[str] = None,
        changes: Optional[Union[str, List[str]]] = None,
        verify: Optional[str] = None,
        decisions: Optional[str] = None,
        next_steps: Optional[Union[str, List[str]]] = None,
        scope: str = "PyProjects",
        session_type: str = "実装",
        update_index: bool = True,
        run_compiler: bool = False,
        record_date: Optional[datetime.date] = None,
    ) -> Path:
        """
        Export Chronicle trace as a Format v2 Devlog in Documents/Archive/Devlog/YYYY/MM/.
        """
        today = record_date or datetime.date.today()
        month_dir = self.devlog_dir / str(today.year) / f"{today.month:02d}"
        month_dir.mkdir(parents=True, exist_ok=True)

        clean_title = re.sub(r'[\\/:*?"<>|]', '_', title)
        filename = f"開発日誌_{today.strftime('%Y%m%d')}_{clean_title}.md"
        file_path = month_dir / filename
        rel_path = f"{today.year}/{today.month:02d}/{filename}"

        content, _ = self.format_devlog_content(
            trace_or_analyzer=trace_or_analyzer,
            title=clean_title,
            summary=summary,
            changes=changes,
            verify=verify,
            decisions=decisions,
            next_steps=next_steps,
            scope=scope,
            session_type=session_type,
            record_date=today,
        )

        with open(file_path, "w", encoding="utf-8") as f:
            f.write(content)

        if update_index:
            self.update_devlog_index(clean_title, rel_path, today)

        if run_compiler:
            self.trigger_compiler()

        return file_path

    def update_devlog_index(
        self, title: str, rel_path: str, record_date: Optional[datetime.date] = None
    ) -> None:
        """Update Devlog_Index.md with new entry link."""
        index_file = self.devlog_dir / "Devlog_Index.md"
        if not index_file.exists():
            return

        today = record_date or datetime.date.today()
        new_entry = f"- [[{rel_path}|開発日誌_{today.strftime('%Y%m%d')}_{title}]]"

        with open(index_file, "r", encoding="utf-8") as f:
            lines = f.readlines()

        # Check if already present
        for line in lines:
            if rel_path in line or f"開発日誌_{today.strftime('%Y%m%d')}_{title}" in line:
                return

        updated_lines = []
        inserted_recent = False
        inserted_month = False
        target_month_header = f"### 📂 {today.month:02d}月"

        for line in lines:
            updated_lines.append(line)
            if "## 🚀 最近の記録" in line and not inserted_recent:
                updated_lines.append(new_entry + "\n")
                inserted_recent = True
            if target_month_header in line and not inserted_month:
                updated_lines.append(new_entry + "\n")
                inserted_month = True

        with open(index_file, "w", encoding="utf-8") as f:
            f.writelines(updated_lines)

    def export_telemetry(
        self,
        trace_or_analyzer: Union[ExecutionTrace, TraceAnalyzer],
        extra_metrics: Optional[Dict[str, Any]] = None,
        record_datetime: Optional[datetime.datetime] = None,
    ) -> Path:
        """
        Export Chronicle trace metrics into Documents/Archive/Telemetry JSON format.
        """
        analyzer = self._ensure_analyzer(trace_or_analyzer)
        now = record_datetime or datetime.datetime.now(datetime.timezone.utc)
        ts_str = now.strftime("%Y%m%d_%H%M%S")

        self.telemetry_dir.mkdir(parents=True, exist_ok=True)
        clean_run_id = re.sub(r'[\\/:*?"<>|]', '_', analyzer.trace.run_id)
        filename = f"telemetry_{ts_str}_{clean_run_id}.json"
        file_path = self.telemetry_dir / filename

        # Compute durations and statistics
        start_ts = None
        end_ts = None
        tool_counts: Dict[str, int] = {}
        tool_durations: Dict[str, float] = {}
        failures = 0
        artifacts_created = 0

        for ev in analyzer.trace.events:
            if not start_ts:
                start_ts = ev.timestamp
            end_ts = ev.timestamp

            if ev.status == EventStatus.FAILURE or ev.event_type == EventType.FAILURE_CAPTURED:
                failures += 1
            if ev.event_type == EventType.ARTIFACT_CREATED:
                artifacts_created += len(ev.output_artifact_ids)
            if ev.event_type == EventType.TOOL_CALL_COMPLETED and ev.tool_call:
                tname = ev.tool_call.tool_name
                tool_counts[tname] = tool_counts.get(tname, 0) + 1
                if ev.tool_call.duration_ms:
                    tool_durations[tname] = tool_durations.get(tname, 0.0) + ev.tool_call.duration_ms

        telemetry_data = {
            "run_id": analyzer.trace.run_id,
            "timestamp": now.isoformat(),
            "start_time": start_ts,
            "end_time": end_ts,
            "total_events": analyzer.event_count,
            "root_events_count": len(analyzer.get_roots()),
            "leaf_events_count": len(analyzer.get_leaves()),
            "stages_count": len(analyzer.get_stage_summaries()),
            "artifacts_created_count": artifacts_created,
            "failures_count": failures,
            "status": "failure" if failures > 0 else "success",
            "tool_call_counts": tool_counts,
            "tool_call_durations_ms": {k: round(v, 2) for k, v in tool_durations.items()},
            "stage_summaries": analyzer.get_stage_summaries(),
        }

        if extra_metrics:
            telemetry_data["extra_metrics"] = extra_metrics

        with open(file_path, "w", encoding="utf-8") as f:
            json.dump(telemetry_data, f, indent=2, ensure_ascii=False)

        return file_path

    def trigger_compiler(self) -> bool:
        """Trigger tanuki-compiler to re-index knowledge database."""
        cargo_toml = self.tanuki_dir / "Cargo.toml"
        if not cargo_toml.exists():
            return False

        env = os.environ.copy()
        env["TANUKI_NO_REDUCE"] = "1"
        try:
            res = subprocess.run(
                ["cargo", "run", "--bin", "tanuki-compiler", "--", "compile"],
                cwd=str(self.tanuki_dir),
                env=env,
                capture_output=True,
                text=True,
                check=False,
            )
            return res.returncode == 0
        except Exception:
            return False
