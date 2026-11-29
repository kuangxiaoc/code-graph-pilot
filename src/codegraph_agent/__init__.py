"""Gate A control plane for code-graph-pilot."""

from __future__ import annotations

import os
from pathlib import Path
from tempfile import gettempdir

# mini-SWE-agent creates its global configuration directory during import.
# Keep that side effect inside a disposable directory and preserve explicit
# overrides for interactive CLI use.
os.environ.setdefault(
    "MSWEA_GLOBAL_CONFIG_DIR",
    str(Path(gettempdir()) / "code-graph-pilot-mini-swe-agent"),
)
os.environ.setdefault("MSWEA_SILENT_STARTUP", "1")

__version__ = "0.1.0"
