"""A report's files on disk or in a zip, and the check that they can be made again."""

from __future__ import annotations

import hashlib
import io
import json
import platform
import zipfile
from collections.abc import Mapping
from dataclasses import dataclass, field
from importlib.metadata import version
from pathlib import Path, PurePosixPath
from typing import Final

from orbital import __version__
from orbital.reports.inputs import Inputs, ReportError

REPORT_JSON: Final = "inputs/report.json"
ELEMENT_SETS: Final = "inputs/element-sets.csv"
MANIFEST: Final = "manifest.json"
#: Far above any report (the whole active catalog is about 5 MB): a damaged zip stops here.
MAX_BYTES: Final = 200_000_000
#: Whatever can change a digit or a line in a report.
PACKAGES: Final = (
    "aerospace-mcp",
    "astropy",
    "astropy-iers-data",
    "matplotlib",
    "numpy",
    "sgp4",
)

Files = Mapping[str, bytes]


def software() -> dict[str, str]:
    return {
        "orbital": __version__,
        **{name: version(name) for name in PACKAGES},
        "python": platform.python_version(),
        "platform": f"{platform.system()} {platform.machine()}",
    }


def manifest(files: Files) -> bytes:
    """The software that made the files, and each file's checksum."""
    sums = {name: hashlib.sha256(files[name]).hexdigest() for name in sorted(files)}
    return (json.dumps({"software": software(), "sha256": sums}, indent=2) + "\n").encode()


@dataclass(frozen=True)
class Bundle:
    files: dict[str, bytes]

    def text(self, name: str) -> str:
        try:
            return self.files[name].decode("utf-8")
        except KeyError:
            raise ReportError(f"This is not an ORBITAL report: it has no {name}.") from None
        except UnicodeDecodeError as error:
            raise ReportError(f"{name} is not UTF-8 text.") from error

    def inputs(self) -> Inputs:
        return Inputs.parse(self.text(REPORT_JSON), self.text(ELEMENT_SETS))


def to_zip(files: Files, folder: str) -> bytes:
    """One folder, files in order, no clock: the same files give the same zip."""
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name in sorted(files):
            info = zipfile.ZipInfo(f"{folder}/{name}", date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o644 << 16
            archive.writestr(info, files[name])
    return out.getvalue()


def write_bundle(files: Files, out: Path) -> None:
    """To a zip (``out`` ends in .zip) or a new or empty folder; nothing is overwritten."""
    if out.suffix.lower() == ".zip":
        if out.exists():
            raise ReportError(f"{out} exists already.")
        out.write_bytes(to_zip(files, out.stem))
        return
    if out.exists() and (not out.is_dir() or any(out.iterdir())):
        raise ReportError(f"{out} exists already and is not an empty folder.")
    for name, content in files.items():
        path = out / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)


def _from_zip(path: Path) -> dict[str, bytes]:
    # Read into memory by name; nothing is extracted, so no path in it is trusted.
    with zipfile.ZipFile(path) as archive:
        entries = [e for e in archive.infolist() if not e.is_dir()]
        if sum(e.file_size for e in entries) > MAX_BYTES:
            raise ReportError(f"{path} is too large to be a report.")
        raw = {e.filename: archive.read(e) for e in entries}
    roots = [n[: -len(REPORT_JSON)] for n in raw if ("/" + n).endswith("/" + REPORT_JSON)]
    if not roots:
        raise ReportError(f"{path} is not an ORBITAL report: it has no {REPORT_JSON}.")
    root = min(roots, key=len)
    return {n[len(root) :]: content for n, content in raw.items() if n.startswith(root)}


def read_bundle(path: Path) -> Bundle:
    if path.is_dir():
        found = [p for p in sorted(path.rglob("*")) if p.is_file()]
        if not (path / REPORT_JSON).is_file():
            raise ReportError(f"{path} is not an ORBITAL report: it has no {REPORT_JSON}.")
        if sum(p.stat().st_size for p in found) > MAX_BYTES:
            raise ReportError(f"{path} is too large to be a report.")
        return Bundle(
            {str(PurePosixPath(*p.relative_to(path).parts)): p.read_bytes() for p in found}
        )
    try:
        return Bundle(_from_zip(path))
    except OSError as error:
        raise ReportError(f"cannot read {path}: {error.strerror or error}") from error
    except (zipfile.BadZipFile, RuntimeError, NotImplementedError) as error:
        raise ReportError(f"{path} is neither a report folder nor a readable zip.") from error


@dataclass(frozen=True)
class Check:
    """How a bundle compares with one made again from its own inputs."""

    files: int
    changed: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)  # made again, but not in the bundle
    extra: list[str] = field(
        default_factory=list
    )  # yours or your system's, not the report's: no failure
    edited: list[str] = field(default_factory=list)  # not what the bundle's own manifest says
    software: dict[str, tuple[str | None, str | None]] = field(default_factory=dict)

    @property
    def identical(self) -> bool:
        return not (self.changed or self.missing or self.edited)


def check(bundle: Bundle, rebuilt: Files) -> Check:
    """Compare every byte; say which files were edited since and which software differs."""
    try:
        recorded = json.loads(bundle.text(MANIFEST))
        sums = dict(recorded["sha256"])
        then = dict(recorded["software"])
    except (ValueError, KeyError, TypeError) as error:
        raise ReportError(f"{MANIFEST} is not readable.") from error
    here = software()
    mine, theirs = set(rebuilt), set(bundle.files)
    return Check(
        files=len(mine),
        changed=sorted(n for n in mine & theirs if rebuilt[n] != bundle.files[n]),
        missing=sorted(mine - theirs),
        extra=sorted(theirs - mine),
        edited=sorted(
            n
            for n in theirs
            if n in sums and hashlib.sha256(bundle.files[n]).hexdigest() != sums[n]
        ),
        software={
            n: (then.get(n), here.get(n))
            for n in sorted(then.keys() | here.keys())
            if then.get(n) != here.get(n)
        },
    )
