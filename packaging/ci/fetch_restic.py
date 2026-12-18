"""CI helper: download and verify restic for this runner, print the binary's path.

Uses the same download and SHA256SUMS check as packaging/build.py.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import build  # noqa: E402

version = sys.argv[1] if len(sys.argv) > 1 else build.DEFAULT_RESTIC_VERSION
path = build.fetch_restic(version, build.host_os(), build.host_arch())
print(path)
