"""Create a metadata inventory of files directly inside a local directory."""

import argparse
import json
import os
import stat
import sys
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


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="Directory to inventory")
    parser.add_argument("-o", "--output", type=Path, help="Create a new JSON report file")
    args = parser.parse_args()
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
