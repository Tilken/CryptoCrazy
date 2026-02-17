"""
Shared sys.path configuration for all API routes.

All route files (backend/api/routes/*.py) should use this helper
instead of manual sys.path manipulation:

    from paths import setup_paths
    setup_paths()

This ensures consistent imports of:
    - CryptoQuant.xxx  (needs CryptoCrazy/ in sys.path)
    - database.xxx     (needs backend/ in sys.path)
    - websocket.xxx    (needs backend/ in sys.path)
"""

import sys
from pathlib import Path

# paths.py lives at CryptoQuant/backend/api/paths.py
# parents[0] = api/
# parents[1] = backend/       — for `from database.xxx`, `from websocket.xxx`
# parents[2] = CryptoQuant/
# parents[3] = CryptoCrazy/   — for `from CryptoQuant.xxx`
WORKSPACE_ROOT = Path(__file__).resolve().parents[3]
BACKEND_ROOT = Path(__file__).resolve().parents[1]


def setup_paths():
    """Add workspace root and backend root to sys.path (idempotent)."""
    for p in (WORKSPACE_ROOT, BACKEND_ROOT):
        s = str(p)
        if s not in sys.path:
            sys.path.insert(0, s)
