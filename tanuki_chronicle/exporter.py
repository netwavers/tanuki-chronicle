"""
Standalone HTML Exporter for TANUKI Chronicle World Tree Dashboard.

Generates portable, zero-external-network, self-contained HTML files
embedding the execution trace, CSS styles, and interactive JS engine.
"""

from __future__ import annotations
import json
from pathlib import Path
from typing import Optional, Union

from .models import ExecutionTrace
from .storage import StorageBackend
from .trace import TraceAnalyzer


WEB_DIR = Path(__file__).parent / "web"


def export_standalone_html(
    trace_or_storage: Union[ExecutionTrace, StorageBackend],
    run_id: Optional[str] = None,
    output_path: Optional[Union[str, Path]] = None,
) -> str:
    """
    Generate a standalone single-file HTML document for the given trace.

    :param trace_or_storage: An ExecutionTrace instance or a StorageBackend to load from.
    :param run_id: Required if trace_or_storage is a StorageBackend.
    :param output_path: Optional file path to write the resulting HTML to.
    :return: The generated HTML string.
    """
    if isinstance(trace_or_storage, StorageBackend):
        if not run_id:
            raise ValueError("run_id must be provided when passing a StorageBackend")
        trace = trace_or_storage.get_trace(run_id)
    else:
        trace = trace_or_storage

    analyzer = TraceAnalyzer(trace)
    summaries = analyzer.get_stage_summaries()

    trace_json = {
        "run_id": trace.run_id,
        "events": [ev.model_dump() for ev in trace.events],
        "stages": summaries,
        "roots": [ev.event_id for ev in analyzer.get_roots()],
        "leaves": [ev.event_id for ev in analyzer.get_leaves()],
        "dag_adjacency": trace.get_dag(),
    }

    # Read base web assets
    index_html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    app_css = (WEB_DIR / "app.css").read_text(encoding="utf-8")
    app_js = (WEB_DIR / "app.js").read_text(encoding="utf-8")

    # Replace <link rel="stylesheet" href="app.css"> with inline <style>
    inline_css = f"<style>\n{app_css}\n</style>"
    html_with_css = index_html.replace('<link rel="stylesheet" href="app.css">', inline_css)

    # Inject embedded trace data and inline script
    injected_data_script = f"""
<script>
window.__EMBEDDED_CHRONICLE_TRACE__ = {json.dumps(trace_json, ensure_ascii=False)};
</script>
<script>
{app_js}

// Auto-load embedded trace on standalone startup
document.addEventListener('DOMContentLoaded', () => {{
  if (window.__EMBEDDED_CHRONICLE_TRACE__) {{
    setTimeout(() => {{
      const select = document.getElementById('run-select');
      if (select) {{
        select.innerHTML = '<option value="{trace.run_id}">{trace.run_id} (Embedded)</option>';
      }}
    }}, 50);
  }}
}});
</script>
"""

    standalone_html = html_with_css.replace('<script src="app.js"></script>', injected_data_script)

    if output_path:
        out_file = Path(output_path)
        out_file.parent.mkdir(parents=True, exist_ok=True)
        out_file.write_text(standalone_html, encoding="utf-8")

    return standalone_html
