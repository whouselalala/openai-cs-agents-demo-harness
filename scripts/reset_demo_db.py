from __future__ import annotations

from pathlib import Path


for name in ("harness.db", "domain.db"):
    path = Path("data") / name
    if path.exists():
        path.unlink()
        print(f"Deleted {path}")
