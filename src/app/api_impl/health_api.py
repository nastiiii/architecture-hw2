from __future__ import annotations

from typing import Dict


def healthGet() -> Dict[str, str]:
    return {"status": "ok"}
