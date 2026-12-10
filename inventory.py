"""Read metadata from a local file or every regular file in a directory."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import mimetypes
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import time


def utc(timestamp):
    return datetime.fromtimestamp(timestamp, timezone.utc).isoformat()


def is_link(metadata):
    return stat.S_ISLNK(metadata.st_mode) or (
        getattr(metadata, "st_reparse_tag", None) == stat.IO_REPARSE_TAG_MOUNT_POINT
    )


def file_entries(target, root, recursive, errors):
    metadata = target.lstat()
    if is_link(metadata):
        raise ValueError("Select a regular file or directory instead of a link.")
    if stat.S_ISREG(metadata.st_mode):
        yield target, metadata
        return
    if not stat.S_ISDIR(metadata.st_mode):
        raise ValueError("Select a regular file or directory.")

    pending = [target]
    while pending:
        directory = pending.pop()
        try:
            with os.scandir(directory) as entries:
                children = sorted(entries, key=lambda entry: (entry.name.casefold(), entry.name))
        except OSError as error:
            if directory == target:
                raise
            errors.append({
                "name": directory.relative_to(root).as_posix(),
                "error": error.strerror or type(error).__name__,
            })
            continue
        subdirectories = []
        for entry in children:
            path = Path(entry.path)
            try:
                metadata = path.lstat()
            except OSError as error:
                errors.append({
                    "name": path.relative_to(root).as_posix(),
                    "error": error.strerror or type(error).__name__,
                })
                continue
            if is_link(metadata):
                continue
            if stat.S_ISREG(metadata.st_mode):
                yield path, metadata
            elif recursive and stat.S_ISDIR(metadata.st_mode):
                subdirectories.append(path)
        pending.extend(reversed(subdirectories))


def file_metadata(path, root, metadata):
    mime, encoding = mimetypes.guess_type(path.name, strict=False)
    result = {
        "name": path.name,
        "relative_path": path.relative_to(root).as_posix(),
        "extension": path.suffix.lower(),
        "suffixes": [suffix.lower() for suffix in path.suffixes],
        "size_bytes": metadata.st_size,
        "mime_type_guess": mime,
        "content_encoding_guess": encoding,
        "modified_at_utc": utc(metadata.st_mtime),
        "accessed_at_utc": utc(metadata.st_atime),
        "permissions": stat.filemode(metadata.st_mode),
        "hard_link_count": metadata.st_nlink,
    }
    birth = getattr(metadata, "st_birthtime", None)
    if birth is None and os.name == "nt":
        birth = metadata.st_ctime
    if birth is not None:
        result["created_at_utc"] = utc(birth)
    if os.name != "nt":
        result["status_changed_at_utc"] = utc(metadata.st_ctime)
        result["owner_uid"] = metadata.st_uid
        result["owner_gid"] = metadata.st_gid
    return result


def embedded_metadata(path, exiftool):
    # Use read-only options and disable automatic loading of ExifTool config files.
    command = [
        exiftool, "-config", "", "-j", "-G1:4", "-a", "-u", "-struct",
        "-ee", "-api", "RequestAll=3", "-x", "System:all",
    ]
    if os.name == "nt":
        # The Windows build accepts Unicode filenames in a UTF-8 argfile.
        command.extend(["-charset", "filename=UTF8", "-@", "-"])
        arguments = f"--\n{path}\n".encode("utf-8")
    else:
        command.extend(["--", str(path)])
        arguments = b""

    try:
        process = subprocess.run(command, input=arguments, capture_output=True, timeout=30)
    except subprocess.TimeoutExpired:
        return {"status": "error", "error": "Embedded metadata read timed out."}
    except OSError as error:
        return {"status": "error", "error": error.strerror or type(error).__name__}

    try:
        tags, = json.loads(process.stdout)
        if not isinstance(tags, dict):
            raise ValueError("Unexpected ExifTool output")
    except (ValueError, TypeError):
        return {"status": "error", "error": "ExifTool returned no readable metadata response."}
    tags.pop("SourceFile", None)
    error = tags.pop("ExifTool:Error", None) or tags.pop("Error", None)
    if error and str(error).lower().startswith(("unknown file type", "unsupported file type")):
        return {"status": "unsupported", "tags": tags}
    if error or process.returncode:
        return {"status": "error", "error": str(error or "ExifTool reported an error."), "tags": tags}
    return {"status": "read", "tags": tags}


def sha256_file(path, metadata):
    digest = hashlib.sha256()
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NOFOLLOW", 0)
    flags |= getattr(os, "O_NONBLOCK", 0)
    with os.fdopen(os.open(path, flags), "rb") as source:
        before = os.fstat(source.fileno())
        if not stat.S_ISREG(before.st_mode) or not os.path.samestat(metadata, before):
            raise ValueError("File was replaced before hashing.")
        for chunk in iter(lambda: source.read(1024 * 1024), b""):
            digest.update(chunk)
        after = os.fstat(source.fileno())
    if (metadata.st_size, metadata.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
        raise ValueError("File changed during the inventory.")
    return digest.hexdigest()


def inventory(directory, *, redact_root=False, recursive=False, exiftool=None, sha256=False):
    target = Path(os.path.abspath(directory))
    root = target if target.is_dir() else target.parent
    files = []
    errors = []
    for path, metadata in file_entries(target, root, recursive, errors):
        item = file_metadata(path, root, metadata)
        if exiftool:
            embedded = embedded_metadata(path, exiftool)
            item["embedded_metadata"] = embedded
            if embedded["status"] == "error":
                errors.append({"name": item["relative_path"], "error": embedded["error"]})
        if sha256:
            try:
                item["sha256"] = sha256_file(path, metadata)
            except OSError as error:
                errors.append({
                    "name": item["relative_path"],
                    "error": error.strerror or type(error).__name__,
                })
            except ValueError as error:
                errors.append({"name": item["relative_path"], "error": str(error)})
        files.append(item)

    return {
        "schema_version": 1,
        "directory": None if redact_root else str(root),
        "collected_at_utc": datetime.now(timezone.utc).isoformat(),
        "file_count": len(files),
        "files": files,
        "errors": errors,
    }


def prompt_target():
    print("+-----------------------------------+", file=sys.stderr)
    print("|  EVIDENCE COLLECTOR / METADATA    |", file=sys.stderr)
    print("+-----------------------------------+", file=sys.stderr)
    try:
        while True:
            print("\n[1] Read a file or directory  [2] Read current directory  [0] Exit", file=sys.stderr)
            print("> ", end="", file=sys.stderr, flush=True)
            choice = input().strip()
            if choice in {"", "0"}:
                return None
            if choice == "1":
                print("File or directory: ", end="", file=sys.stderr, flush=True)
                target = input().strip().strip('"')
                if target:
                    return Path(target)
            elif choice == "2":
                return Path.cwd()
            else:
                print("Choose 1, 2, or 0.", file=sys.stderr)
    except (EOFError, KeyboardInterrupt):
        return None


def summary(report):
    counts = Counter(item["extension"] or "(no extension)" for item in report["files"])
    rows = [f"{ext:<14} {count:>5}" for ext, count in sorted(counts.items())]
    heading = f'INVENTORY  /  {report["file_count"]} files, {len(report["errors"])} errors'
    return "\n".join([heading, *rows]) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", nargs="?", type=Path, help="File or directory to read")
    parser.add_argument("-o", "--output", type=Path, help="Create a new report file")
    parser.add_argument("-r", "--recursive", action="store_true", help="Include subdirectories")
    parser.add_argument("--embedded", action="store_true", help="Read embedded tags with ExifTool from PATH")
    parser.add_argument("--exiftool", help="Path to ExifTool; enables embedded tags")
    parser.add_argument("--sha256", action="store_true", help="Compute a SHA-256 digest for each file")
    parser.add_argument("--animate", action="store_true", help="Show progress on a terminal")
    parser.add_argument("--redact-root", action="store_true", help="Omit the absolute scan root from JSON")
    parser.add_argument("--summary", action="store_true", help="Show counts by extension without filenames")
    args = parser.parse_args()

    exiftool = None
    if not args.summary and (args.embedded or args.exiftool):
        exiftool = shutil.which(args.exiftool or "exiftool")
        if not exiftool:
            parser.error("ExifTool was not found. Install it or supply its executable with --exiftool.")
        exiftool = os.path.abspath(exiftool)

    if args.target is None:
        if not sys.stdin.isatty():
            parser.error("provide a file or directory when running without a terminal")
        args.target = prompt_target()
        if args.target is None:
            return 0

    if args.animate and sys.stderr.isatty():
        print("Preparing inventory", end="", file=sys.stderr, flush=True)
        for _ in range(3):
            time.sleep(0.12)
            print(".", end="", file=sys.stderr, flush=True)
        print(file=sys.stderr)

    try:
        report = inventory(
            args.target, redact_root=args.redact_root, recursive=args.recursive,
            exiftool=exiftool, sha256=args.sha256 and not args.summary,
        )
        result = summary(report) if args.summary else json.dumps(report, indent=2) + "\n"
        if args.output:
            descriptor = os.open(args.output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(descriptor, "w", encoding="utf-8") as output:
                output.write(result)
        else:
            sys.stdout.write(result)
    except (OSError, ValueError) as error:
        parser.exit(1, f"inventory: {error}\n")
    return 1 if report["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
