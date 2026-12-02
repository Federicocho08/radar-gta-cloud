"""Allow running the package with python -m radar_gta."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
