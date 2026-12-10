# Security Evidence Collector

A read-only Python metadata reader for digital forensics and incident response practice.
Inspect a single file or inventory the regular files in a directory, regardless of their
extensions. JPEG, JPS, HEIC, RAW images, video, audio, documents, archives, unusual
extensions, and extensionless files all appear in the basic inventory.

## Quick start

Clone the repo and run with Python 3.10 or newer. The filesystem reader uses only the
standard library.

```powershell
git clone https://github.com/Yuvraj-26-k/security-evidence-collector.git
cd security-evidence-collector
python inventory.py "C:\Evidence\photo.jps"
python inventory.py "C:\Evidence" --recursive --sha256 --output inventory.json
```

Run `python security.py` or `python inventory.py` without arguments in a terminal to
choose a file or directory interactively. On macOS and Linux, use your local paths and
`python3` if needed.

## Embedded metadata

Install [ExifTool](https://exiftool.org/) and add `exiftool` to your PATH. On Windows,
keep its support folder next to the executable. If the portable executable is outside
your PATH, pass its full path with `--exiftool`.

```powershell
python inventory.py "C:\Evidence\photo.jps" --embedded
python inventory.py "C:\Evidence" --recursive --embedded --sha256 --output metadata.json
python inventory.py "C:\Evidence" --exiftool "C:\Tools\exiftool.exe"
```

Embedded results can include EXIF, GPS, IPTC, XMP, image dimensions and camera settings,
audio and video tags, and document properties. The tags depend on the file contents and
[ExifTool’s readable formats](https://exiftool.org/#supported). Unsupported, encrypted,
or damaged files still receive filesystem metadata. Available parser tags, status, and
errors are recorded per file.

## What a report contains

- **Filesystem metadata** includes relative path, extension and suffixes, byte size,
  permissions, link count, and available UTC timestamps and owner IDs.
- **Type hints** are inferred from the filename. With `--embedded`, ExifTool can also
  identify file formats from their contents.
- **Integrity** is optional. `--sha256` reads the file and records a digest.
- **Scope** defaults to one directory level. `--recursive` includes subdirectories.
  Symbolic links and directory junctions are skipped.
- **Output** defaults to JSON on stdout. `--output` creates a new file and refuses
  to overwrite an existing report. Per-file read failures appear in `errors` and
  cause an exit status of 1 after the report is written.

Use `--summary` for counts by extension without filenames or embedded tags.
`--redact-root` omits the absolute scan root, while relative filenames and any
requested embedded tags remain. Deep reports can contain GPS coordinates, authors,
and camera identifiers. Scan a working copy when access times need to be preserved.

Maintained by [Yuvraj Singh](https://github.com/Yuvraj-26-k).
