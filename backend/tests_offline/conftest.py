"""Offline tests must never reach a real database.

Settings also read backend/.env, which on a developer machine names the live database.
An address where nothing listens makes any accidental query fail at once instead.
"""

import os

os.environ["NEON_DATABASE_URL"] = "postgresql://offline@127.0.0.1:1/offline"
