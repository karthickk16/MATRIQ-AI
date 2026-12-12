"""Print safe startup diagnostics only: never credentials, hashes or DB contents.

Run before Uvicorn to distinguish password validation failures on hosted services.
No database is opened and the existing access validation remains authoritative.
"""
import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend.access import AccessSettings
from backend.runtime import startup_diagnostics


def main():
    report = startup_diagnostics()
    try:
        settings = AccessSettings.from_environment()
    except ValueError:
        # Keep diagnostics allowlisted rather than printing environment values
        # or exception messages from present/future validation implementations.
        report['configuration_valid'] = False
        report['protected_mode'] = None
    else:
        report['configuration_valid'] = True
        report['protected_mode'] = settings.protected
    print(json.dumps(report), flush=True)
    return 0 if report['configuration_valid'] and report['protected_mode'] else 1


if __name__ == '__main__':
    sys.exit(main())
