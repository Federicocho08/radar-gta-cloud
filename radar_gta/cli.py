"""Command-line validation for Radar GTA Cloud."""

from __future__ import annotations

import json
from pathlib import Path
import sys


PROJECT_ROOT = Path(__file__).resolve().parents[1]
CONFIG_PATH = PROJECT_ROOT / "config" / "editorial.json"


def validate() -> int:
    """Validate local editorial settings without network access."""
    try:
        config = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        print(f"ERROR: configuration not found: {CONFIG_PATH}", file=sys.stderr)
        return 1
    except json.JSONDecodeError as exc:
        print(f"ERROR: invalid JSON: {exc}", file=sys.stderr)
        return 1

    required = {"channel_name", "language", "video", "production", "editorial", "publishing"}
    missing = sorted(required.difference(config))
    if missing:
        print("ERROR: missing keys: " + ", ".join(missing), file=sys.stderr)
        return 1

    video = config["video"]
    if video.get("width") != 1080 or video.get("height") != 1920:
        print("ERROR: expected vertical output of 1080x1920.", file=sys.stderr)
        return 1
    if not isinstance(video.get("fps"), int) or video["fps"] <= 0:
        print("ERROR: video.fps must be a positive integer.", file=sys.stderr)
        return 1

    editorial = config["editorial"]
    if editorial.get("source_required") is not True:
        print("ERROR: editorial.source_required must be true.", file=sys.stderr)
        return 1
    if editorial.get("require_human_review_before_publish") is not True:
        print("ERROR: human review must remain enabled.", file=sys.stderr)
        return 1
    if config["publishing"].get("enabled") is not False:
        print("ERROR: publishing must remain disabled in this bootstrap version.", file=sys.stderr)
        return 1

    print("Radar GTA Cloud configuration: OK")
    print(f"Channel: {config['channel_name']}")
    print(f"Language: {config['language']}")
    print(f"Video: {video['width']}x{video['height']} @ {video['fps']} FPS")
    print("Publishing: disabled")
    print("Human review: required")
    return 0


def main() -> int:
    """Run the requested command."""
    command = sys.argv[1] if len(sys.argv) > 1 else "validate"
    if command == "validate":
        return validate()

    print(f"Unknown command: {command}", file=sys.stderr)
    print("Usage: python -m radar_gta validate", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
