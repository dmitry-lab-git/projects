"""Точка входа CLI для SI Connection."""

import sys
from pathlib import Path

_CORE = Path(__file__).resolve().parents[2]
_PROJECTS = _CORE.parent
sys.path[:] = [p for p in sys.path if not p or Path(p).resolve() != _PROJECTS]
if str(_CORE) not in sys.path:
    sys.path.insert(0, str(_CORE))

from si_connection.chat.loop import run_chat

if __name__ == "__main__":
    run_chat()
