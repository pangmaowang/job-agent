"""The date words moved into the app. The tool-calling evaluation keeps importing them here."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from app.daywords import dates_in  # noqa: F401
