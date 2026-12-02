"""Create a metadata inventory of files directly inside a local directory."""

import argparse
import json
import os
import stat
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

EXTENSIONS = {".txt", ".log", ".pdf", ".docx", ".exe", ".bat", ".ps1"}


def inventory(directory):
    files = []
    errors = []
    with os.scandir(directory) as entries:
        for entry in sorted(entries, key=lambda item: (item.name.casefold(), item.name)):
            extension = Path(entry.name).suffix.lower()
            if extension not in EXTENSIONS:
                continue
            try:
                metadata = entry.stat(follow_symlinks=False)
            except OSError as error:
                errors.append({"name": entry.name, "error": str(error)})
                continue
            if not stat.S_ISREG(metadata.st_mode):
                continue
            files.append({
                "name": entry.name,
                "extension": extension,
                "size_bytes": metadata.st_size,
                "modified_at_utc": datetime.fromtimestamp(
                    metadata.st_mtime, timezone.utc
                ).isoformat(),
            })
    return {
        "schema_version": 1,
        "directory": str(directory),
        "collected_at_utc": datetime.now(timezone.utc).isoformat(),
        "file_count": len(files),
        "files": files,
        "errors": errors,
    }


def input_directory():
    print("Directory: ", end="", file=sys.stderr, flush=True)
    return input().strip()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?", type=Path, help="Directory to inventory")
    parser.add_argument("-o", "--output", type=Path, help="Create a new JSON report file")
    parser.add_argument("--animate", action="store_true", help="Show progress on a terminal")
    args = parser.parse_args()
    if args.directory is None:
        if not sys.stdin.isatty():
            parser.error("provide a directory when running without a terminal")
        print("+-----------------------------------+", file=sys.stderr)
        print("|  EVIDENCE COLLECTOR / INVENTORY   |", file=sys.stderr)
        print("+-----------------------------------+", file=sys.stderr)
        try:
            while True:
                print("\n[1] Inventory a directory  [0] Exit", file=sys.stderr)
                print("> ", end="", file=sys.stderr, flush=True)
                choice = input().strip()
                if choice in {"", "0"}:
                    return 0
                if choice == "1":
                    directory = input_directory()
                    if directory:
                        args.directory = Path(directory)
                        break
                else:
                    print("Choose 1 or 0.", file=sys.stderr)
        except (EOFError, KeyboardInterrupt):
            return 0
    if args.animate and sys.stderr.isatty():
        print("Preparing inventory", end="", file=sys.stderr, flush=True)
        for _ in range(3):
            time.sleep(0.12)
            print(".", end="", file=sys.stderr, flush=True)
        print(file=sys.stderr)
    try:
        report = inventory(args.directory.resolve(strict=True))
        result = json.dumps(report, indent=2) + "\n"
        if args.output:
            with args.output.open("x", encoding="utf-8") as output:
                output.write(result)
        else:
            sys.stdout.write(result)
    except OSError as error:
        parser.exit(1, f"inventory: {error}\n")
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
