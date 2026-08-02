from __future__ import annotations

import sys


def main() -> int:
    from src.app import Application
    from src.config import load_config

    cfg = load_config()
    app = Application(cfg)
    app.run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
