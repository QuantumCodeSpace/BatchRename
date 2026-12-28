"""Package and verify portable release, sources, commit log and hashes."""

import argparse
import hashlib
import shutil
import subprocess
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from batchrename import VERSION

parser = argparse.ArgumentParser()
parser.add_argument(
    "--portable-only", action="store_true", help="Skip git source archive"
)
args = parser.parse_args()
root = Path(__file__).resolve().parent
out = root / "release"
out.mkdir(exist_ok=True)
dist = root / "dist" / VERSION / "BatchRename"
if (dist / "data").exists():
    raise SystemExit("Cannot ship local history")
for name in ("README.md", "TEST_REPORT.md"):
    shutil.copy2(root / name, dist / name)


def git(*args):
    return subprocess.check_output(["git", *args], cwd=root)


portable = out / f"BatchRename-{VERSION}-win-x64.zip"
archives = [portable]
if not args.portable_only:
    if git("status", "--porcelain").strip():
        raise SystemExit("Commit changes first or use --portable-only")
    log = git("log", "--format=%h %s")
    (out / f"COMMITS-{VERSION}.txt").write_bytes(log)
    source = out / f"BatchRename-{VERSION}-source.zip"
    git("archive", "--format=zip", "--prefix=BatchRename/", "-o", str(source), "HEAD")
    with ZipFile(source, "a", ZIP_DEFLATED) as z:
        z.writestr("BatchRename/COMMITS.txt", log)
    archives.append(source)
with ZipFile(portable, "w", ZIP_DEFLATED, compresslevel=6) as z:
    for p in dist.rglob("*"):
        if p.is_file():
            z.write(p, p.relative_to(dist.parent))
with (out / f"SHA256SUMS-{VERSION}.txt").open("w", encoding="utf-8") as report:
    for p in archives:
        with ZipFile(p) as z:
            assert z.testzip() is None
            assert not any(n.startswith("BatchRename/data/") for n in z.namelist())
            if p == portable:
                assert (
                    z.read("BatchRename/BatchRename.exe")
                    == (dist / "BatchRename.exe").read_bytes()
                )
                assert "BatchRename/_internal/python312.dll" in z.namelist()
                assert "BatchRename/licenses/Pillow.txt" in z.namelist()
                for doc in ("README.md", "TEST_REPORT.md"):
                    assert z.read(f"BatchRename/{doc}") == (root / doc).read_bytes()
            else:
                assert "BatchRename/main.py" in z.namelist()
            print(p.name, len(z.namelist()), p.stat().st_size, "verified")
        report.write(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.name}\n")
