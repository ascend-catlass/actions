"""Add Requires-Dist entries to an already-built wheel and refresh its RECORD."""
import argparse
import base64
import csv
import hashlib
import io
from pathlib import Path
import zipfile


def _record_hash(data: bytes) -> str:
    digest = base64.urlsafe_b64encode(hashlib.sha256(data).digest()).rstrip(b"=").decode("ascii")
    return "sha256=" + digest


def add_requirement(wheel: Path, requirements: list[str]) -> None:
    with zipfile.ZipFile(wheel) as archive:
        entries = [(info, archive.read(info.filename)) for info in archive.infolist()]
    by_name = {info.filename: content for info, content in entries}
    metadata_names = [name for name in by_name if name.endswith(".dist-info/METADATA")]
    record_names = [name for name in by_name if name.endswith(".dist-info/RECORD")]
    if len(metadata_names) != 1 or len(record_names) != 1:
        raise ValueError(f"{wheel.name} must contain exactly one METADATA and one RECORD")
    metadata_name, record_name = metadata_names[0], record_names[0]

    headers, separator, body = by_name[metadata_name].partition(b"\n\n")
    if not separator:
        raise ValueError(f"{metadata_name} has no header/body separator")
    existing = {line.strip().lower() for line in headers.splitlines()
                if line.lower().startswith(b"requires-dist:")}
    additions = []
    for requirement in requirements:
        line = f"Requires-Dist: {requirement}"
        if line.lower().encode("utf-8") not in existing:
            additions.append(line.encode("utf-8"))
    if not additions:
        return
    new_metadata = headers.rstrip(b"\n") + b"\n" + b"\n".join(additions) + b"\n\n" + body

    rows = list(csv.reader(io.StringIO(by_name[record_name].decode("utf-8"))))
    for row in rows:
        if row and row[0] == metadata_name:
            row[1] = _record_hash(new_metadata)
            row[2] = str(len(new_metadata))
            break
    else:
        raise ValueError(f"{record_name} has no entry for {metadata_name}")
    output = io.StringIO()
    csv.writer(output, lineterminator="\n").writerows(rows)
    new_record = output.getvalue().encode("utf-8")

    temporary = wheel.with_suffix(".tmp.whl")
    with zipfile.ZipFile(temporary, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for info, content in entries:
            if info.filename == metadata_name:
                content = new_metadata
            elif info.filename == record_name:
                content = new_record
            archive.writestr(info, content)
    temporary.replace(wheel)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheels", nargs="+", type=Path)
    parser.add_argument("--requirement", action="append", default=[], required=True,
                        help="PEP 508 requirement to add as Requires-Dist")
    args = parser.parse_args()
    for wheel in args.wheels:
        add_requirement(wheel, args.requirement)
        print(f"Requires-Dist updated: {wheel.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
