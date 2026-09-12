"""Test-only Uvicorn import target that remains alive without binding a port.

The Stage 6 lifecycle test uses this module to exercise cleanup after a health
timeout.  It intentionally sleeps during import, before Uvicorn can create a
listener; it is never part of the product application's routing surface.
"""

from __future__ import annotations

import time


time.sleep(30)
