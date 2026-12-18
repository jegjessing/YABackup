"""Entry script for the PyInstaller build: the same as the `yabackup` command."""

import sys

from yabackup.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
