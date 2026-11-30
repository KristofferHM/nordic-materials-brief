"""Package the collector plus its verified candidate set for handoff."""

import os
import zipfile

ROOT = os.path.dirname(os.path.abspath(__file__))
TARGET = os.path.join(ROOT, "nmb-collector.zip")
SKIP_DIRS = {"__pycache__", ".git"}
SKIP_EXT = {".pyc", ".sqlite-wal", ".sqlite-shm"}

count = 0
with zipfile.ZipFile(TARGET, "w", zipfile.ZIP_DEFLATED) as archive:
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS]
        for name in filenames:
            if name == os.path.basename(TARGET):
                continue
            if os.path.splitext(name)[1] in SKIP_EXT:
                continue
            full = os.path.join(dirpath, name)
            archive.write(full, os.path.relpath(full, ROOT))
            count += 1

print(f"wrote {TARGET}: {count} files, {os.path.getsize(TARGET)} bytes")
