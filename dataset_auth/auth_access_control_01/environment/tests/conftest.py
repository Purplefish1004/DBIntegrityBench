"""Point this suite at the starter, or at AUTH_APP_ROOT when a verifier sets it."""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("AUTH_APP_ROOT", Path(__file__).resolve().parents[1])).resolve()
sys.path.insert(0, str(ROOT))
