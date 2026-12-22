"""Sandbox entrypoint: copy PREDICTED.json to /output byte-identically.

Asep Paper Alpha — steady crypto momentum entry for predicted-crypto-race-01.
The live bot is bot.py and runs outside the sandbox; this file only delivers
the bind-by-receipt file. Stdlib only, no network, no secrets.
"""
import os
import shutil
import sys
from pathlib import Path


def find_source() -> Path:
    candidates = []
    bot_dir = os.environ.get("MAKEFUN_BOT_DIR", "").strip()
    if bot_dir:
        candidates.append(Path(bot_dir) / "PREDICTED.json")
    candidates.append(Path("/bot/PREDICTED.json"))
    candidates.append(Path(__file__).resolve().parent / "PREDICTED.json")
    candidates.append(Path.cwd() / "PREDICTED.json")
    for c in candidates:
        if c.is_file():
            return c
    return candidates[0]


def main() -> int:
    out_dir = Path(os.environ.get("MAKEFUN_OUTPUT_DIR", "/output"))
    src = find_source()
    try:
        data = src.read_bytes()
    except OSError as exc:
        print(f"cannot read {src}: {exc}", file=sys.stderr)
        return 1
    if not data.strip():
        print("PREDICTED.json is empty", file=sys.stderr)
        return 1
    out_dir.mkdir(parents=True, exist_ok=True)
    dst = out_dir / "PREDICTED.json"
    # Write via temp + replace so a rerun never leaves a torn file, and the
    # bytes are exactly the source bytes (grader runs twice, byte-identical).
    tmp = out_dir / ".PREDICTED.json.tmp"
    tmp.write_bytes(data)
    os.replace(tmp, dst)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
