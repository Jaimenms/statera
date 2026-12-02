"""Published files: the tables that are files in a channel, not rows in an engine.

A table produced inside the repository's process lives in an engine, and `cat.table(name)` reads it there.
A table published OUTSIDE the process (`externalProduction`, `manualProduction`) is not in any engine the
repository knows: it is a file on an FTP server, behind an HTTP address or in a shared drive, one or
several per reference period, often inside an archive. Reading it means fetching the file. What says where
the files are is already declared (specification 04): the distributions of the product, each with the
`ports` it carries and the pattern of its `files`.

    cat = catalog.open()
    cat.files("microdata.flows")                           # what the channel holds: period, file, size
    t = cat.table("microdata.flows", period="2024-01")     # fetched, opened, with the contract's columns
    cat.sheet("tables.flows_by_region", period="2026-10")  # a presentation table: the tab as published
    for f in cat.published(product="flows", distribution="release-files", period="2018-03"):
        f.fetch()                                          # any file of any distribution, as a local path
        f.read()                                           # and opened, when it is tabular

This module is the part that does not know about contracts: listing a distribution for some periods,
fetching a file into a local cache, taking it out of its archive, and opening it by what it is.

    channel    ftp://, http(s)://, a path or file://; any other scheme is a READER of the repository or of
               a package (`[consumption.readers]`, entry point `statera.readers`), and a channel that
               cannot be listed is a LISTER (`[observation.listers]`), which may give each file's
               `download` address
    archive    .zip .gz .bz2 .xz and tar with the standard library; .7z (and whatever else `7z` opens)
               with the `7z` program, or the `py7zr` package when it is installed
    content    delimited text, read the way the layout of its period declares (`contracts.reading_at`)
               and, for what it does not declare, the way the file itself shows; workbooks (.xlsx,
               .xlsm, .xls, .ods), Parquet, and .rds / .sav / .dta when their readers are installed

The distributions of a product are the ways its tables are published. When several carry a table and
publish the period asked for, the FIRST DECLARED is read (the order of the descriptor is the product's
preference) and a warning names the others; `distribution` chooses another.

The cache is `$STATERA_CACHE`, else `~/.cache/statera` (`$XDG_CACHE_HOME`): one copy per address, shared
by every repository of the computer, fetched again only when the channel says the size changed. What is
taken out of an archive stays next to it, and text is many times the size of its archive: `cache_size()`
says how much there is, and `clear_cache(extracted_only=True)` frees it without fetching anything again.
"""

from __future__ import annotations

import bz2
import fnmatch
import ftplib
import functools
import gzip
import inspect
import logging
import lzma
import os
import re
import shutil
import subprocess
import tarfile
import urllib.request
import zipfile
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import quote

import pandas as pd

from statera import access, coverage, headers
from statera.consume import connection
from statera.project import Project, Unit

log = logging.getLogger("statera.files")

CACHE_ENV = "STATERA_CACHE"
DEFAULT_LIMIT_MB = 1024  # what `cat.table` fetches without being told it may fetch more
COMPRESSED = {".gz": gzip.open, ".bz2": bz2.open, ".xz": lzma.open}
TAR = (".tar", ".tar.gz", ".tgz", ".tar.bz2", ".tar.xz")
ARCHIVES = (".zip", ".7z", ".rar", *COMPRESSED, *TAR)
WORKBOOKS = (".xlsx", ".xlsm", ".xls", ".ods")
TEXT = (".csv", ".txt", ".tsv", ".tab", ".dat")
OTHER_TABLES = (".parquet", ".rds", ".sav", ".dta")
DOCUMENTS = (".pdf", ".doc", ".docx", ".ppt", ".pptx", ".odt", ".odp", ".htm", ".html", ".png", ".jpg", ".jpeg")
SEVEN_ZIP = ("7z", "7zz", "7za", "7zr")
START = 60_000  # bytes read to tell what a file is


class FilesError(RuntimeError):
    """A published file cannot be listed, fetched or opened."""


class NotPublishedAsFiles(FilesError):
    """No distribution says where the files of the table are."""


class TooLarge(FilesError):
    """What was asked for is more than the limit: say which files, or raise the limit."""


class NotTabular(FilesError):
    """The file is not a table (a document, an image, an unknown format): use its path."""


# ---------------------------------------------------------------------------
# Periods
# ---------------------------------------------------------------------------


def periods_of(period=None, periods=None) -> list[str] | None:
    """The periods asked for: one, a list, or a range `(first, last)`; None when none was said."""
    if periods is not None:
        first, last = (str(p) for p in periods)
        return coverage.between(first, last)
    if period is None:
        return None
    wanted = [period] if isinstance(period, str | int) else list(period)
    wanted = [str(p) for p in wanted]
    for p in wanted:
        coverage.granularity(p)  # raises on what is not a period
    return wanted


def within(found: str, asked: str) -> bool:
    """A file's period answers the period asked for: the same, or inside it (a month of the year asked)."""
    return found == asked or (len(asked) == 4 and found[:4] == asked)


# ---------------------------------------------------------------------------
# What a distribution publishes
# ---------------------------------------------------------------------------


def carried(distribution: dict) -> list[str]:
    return list(distribution.get("ports") or [])


def fixed_addresses(distribution: dict) -> list[str]:
    """The files of a distribution that is not a series of files by period: its `download` address (or
    addresses), or its `url` when that already names a file (not a page about it)."""
    declared = distribution.get("download")
    if declared:
        return [declared] if isinstance(declared, str) else [str(address) for address in declared]
    url = str(distribution.get("url") or "")
    return [url] if kind(coverage.split(url)[2]) in ("text", "workbook", "table", "archive") else []


def readable(distribution: dict) -> bool:
    """The distribution says where its files are: a `files` pattern, or fixed files (`download`, `url`)."""
    return bool(coverage.patterns(distribution)) or bool(fixed_addresses(distribution))


def covers(distribution: dict, unit: Unit, period: str) -> bool:
    """The declared coverage of the distribution includes the period (the rule, not the channel). A
    distribution that declares no coverage is taken to cover it."""
    cov = coverage.of(distribution, unit)
    if cov is None or not cov.start:
        return True
    try:
        year_only = coverage.granularity(period) == "year" and coverage.granularity(cov.start) != "year"
        if year_only:  # a year asked of files by month: any month of it
            return cov.start[:4] <= period <= (cov.end[:4] if cov.end else "9999")
        at = coverage.ordinal(period)
        return (
            coverage.ordinal(cov.start) <= at
            and (not cov.end or at <= coverage.ordinal(cov.end))
            and period not in cov.gaps
        )
    except coverage.CoverageError:
        return True


def carriers(unit: Unit, port: str) -> list[dict]:
    """The distributions that carry an output port and say where their files are, as declared."""
    return [d for d in access.declared_distributions(unit) if port in carried(d) and readable(d)]


def distribution_of(unit: Unit, name: str) -> dict:
    declared = access.declared_distributions(unit)
    for d in declared:
        if name in (d.get("id"), d.get("title")):
            return d
    raise FilesError(f"{unit.name}: no distribution '{name}' (declared: {[d.get('id') for d in declared]})")


@dataclass(frozen=True)
class PublishedFile:
    """One file a distribution publishes: where it is, and how to have it here."""

    product: str
    distribution: str
    period: str | None
    url: str
    bytes: int | None = None
    modified: str | None = None
    download: str | None = None
    project: Project | None = field(default=None, compare=False, repr=False)

    @property
    def name(self) -> str:
        return Path(coverage.split(self.url)[2]).name or self.url

    @property
    def address(self) -> str:
        """Where the file is fetched from."""
        return self.download or self.url

    @property
    def cached(self) -> Path:
        return cache_path(self.url)

    def fetch(self, refresh: bool = False) -> Path:
        """The file in the local cache, fetched when it is not there, when the channel says another size,
        or when `refresh` asks for it."""
        path = self.cached
        fresh = path.exists() and not refresh and (self.bytes is None or path.stat().st_size == self.bytes)
        if not fresh:
            log.info("fetching %s (%s)", self.address, size_text(self.bytes))
            download(self.address, path, self.project)
        return path

    def members(self, refresh: bool = False) -> list[Path]:
        """The files to open: what is inside the archive, taken out next to it, or the file itself."""
        return extract(self.fetch(refresh))

    def member(self, pattern: str | None = None, kinds: tuple[str, ...] = ("text", "workbook", "table")) -> Path:
        """The one member to open: the one whose name matches `pattern`, else the only one of those kinds."""
        found = self.members()
        if pattern:
            chosen = [m for m in found if fnmatch.fnmatch(m.name.lower(), pattern.lower())]
        else:
            chosen = [m for m in found if kind(m) in kinds] or [m for m in found if tabular(m)] or found
        if len(chosen) != 1:
            names = [m.name for m in (chosen or found)]
            what = f"files inside match {pattern!r}" if pattern else "files inside could be the one"
            raise FilesError(
                f"{self.name}: {len(chosen) or 'none of the'} {what}; say which with `member` (inside: {names})"
            )
        return chosen[0]

    def read(self, member: str | None = None, sheet: str | int | None = None, rows: int | None = None):
        """The content as published, with nothing interpreted: a DataFrame of text for a delimited file, a
        DataFrame per tab for a workbook (`{tab: DataFrame}`, or one tab with `sheet`), a DataFrame for
        Parquet, .rds, .sav and .dta. `member` names the file inside an archive that holds several."""
        return read(self.member(member), sheet=sheet, rows=rows)

    def describe(self) -> dict:
        return {"product": self.product, "distribution": self.distribution, "period": self.period,
                "file": self.name, "bytes": self.bytes, "modified": self.modified, "url": self.url}  # fmt: skip


def _listed(project: Project, unit: Unit, distribution: dict, wanted: list[str] | None) -> list[tuple]:
    """(entry, period) of what the channel has for the distribution, only for the periods wanted."""
    cov = coverage.of(distribution, unit)
    found: list[tuple[coverage.Entry, str]] = []
    made = [coverage.Pattern(p, project.month_names) for p in coverage.patterns(distribution)]
    if lister := distribution.get("lister"):
        function = coverage._custom_lister(project, lister)
        # a lister that takes `periods` lists only their folders; one that does not lists the whole channel
        takes_periods = "periods" in inspect.signature(function).parameters
        entries = function(distribution, project, periods=wanted) if takes_periods else function(distribution, project)
        for entry in (e if isinstance(e, coverage.Entry) else coverage.Entry(**e) for e in entries):
            path = coverage.split(entry.url)[2]
            period = next((p.period_of(path) for p in made if p.period_of(path) is not None), None)
            if period is not None:
                found.append((entry, period))
        return found
    for pattern in made:
        here = pattern.bound(wanted) if wanted else pattern
        if pattern.scheme == "ftp":
            try:
                listed = coverage.list_ftp(here)
            except ftplib.error_perm:
                if not wanted:
                    raise
                listed = []  # this pattern's folder of the period is not there: nothing of it was published
        elif pattern.scheme == "file":
            listed = coverage.list_files(here, project.root)
        elif pattern.scheme in ("http", "https"):
            if not pattern.listable:
                raise FilesError(
                    f"'{pattern.text}': an http(s) address cannot be listed; write the pattern without "
                    "{?} or {*}, or declare a lister for the channel"
                )
            asked = wanted
            if asked is None:
                asked = cov.expected(coverage.current_period(pattern.granularity)) if cov else []
            elif any(coverage.granularity(p) != pattern.granularity for p in asked):
                raise FilesError(
                    f"'{pattern.text}' has one file per {pattern.granularity}: an http(s) channel cannot be "
                    f"listed, so ask for periods of that kind (asked: {asked})"
                )
            listed = coverage.list_http(pattern, asked)
        else:
            raise FilesError(f"'{pattern.text}': no lister for '{pattern.scheme}://' (declare one: `lister`)")
        for entry in listed:
            if (period := pattern.period_of(coverage.split(entry.url)[2])) is not None:
                found.append((entry, period))
    return found


ATTEMPTS = 3  # a channel that drops the connection is asked again


def _again(work, what: str):
    """Runs `work`, again when the network fails (a timeout, a connection dropped), up to three times. What
    the channel REFUSES (a folder that is not there, an address that answers 404) is not asked again."""
    import time

    for attempt in range(1, ATTEMPTS + 1):
        try:
            return work()
        except (ftplib.error_perm, FileNotFoundError):
            raise
        except (OSError, EOFError, ftplib.Error) as error:
            if attempt == ATTEMPTS:
                raise
            log.info("%s: %s; trying again (%d of %d)", what, error, attempt + 1, ATTEMPTS)
            time.sleep(2 * attempt)
    raise AssertionError("unreachable")


def published(
    project: Project, unit: Unit, distribution: dict, period=None, periods=None, file: str | None = None
) -> list[PublishedFile]:
    """The files a distribution has in its channel right now, for the periods asked (all, when none is).
    `file` keeps those whose name matches (a pattern as in a shell: `*NORTE*`). Nothing is fetched."""
    wanted = periods_of(period, periods)
    name = distribution.get("id") or distribution.get("title", "")
    if not coverage.patterns(distribution):
        addresses = fixed_addresses(distribution)
        if not addresses:
            raise NotPublishedAsFiles(
                f"{unit.name}/{name} does not say where its files are: declare `files` (the pattern of each "
                "period's files) or `download` (the address of its file, when it is one for every period) in "
                "the distribution"
            )
        if wanted:
            raise FilesError(f"{unit.name}/{name} is not published by period: read it without `period`")
        fixed = [PublishedFile(unit.name, name, None, address, project=project) for address in addresses]
        return [f for f in fixed if not file or fnmatch.fnmatch(f.name.lower(), file.lower())]
    try:
        listed = _again(lambda: _listed(project, unit, distribution, wanted), f"{unit.name}/{name}")
    except coverage.CoverageError as error:
        raise FilesError(f"{unit.name}/{name}: {error}") from error
    except ftplib.error_perm as error:
        if wanted:  # the period's folder is not there: nothing was published for it
            return []
        raise FilesError(f"{unit.name}/{name}: the channel refused the declared files: {error}") from error
    except (OSError, EOFError, ftplib.Error) as error:
        raise FilesError(f"{unit.name}/{name}: the channel could not be listed: {error}") from error
    found = []
    for entry, at in listed:
        if wanted and not any(within(at, asked) for asked in wanted):
            continue
        made = PublishedFile(unit.name, name, at, entry.url, entry.bytes, entry.modified, entry.download, project)
        if not file or fnmatch.fnmatch(made.name.lower(), file.lower()):
            found.append(made)
    unique = {(f.period, f.url): f for f in found}  # two patterns of a distribution may match the same file
    return sorted(unique.values(), key=lambda f: (coverage.ordinal(f.period), f.name))


class DistributionChoice(UserWarning):
    """A table read from one of several distributions that publish the period: which one, and the others."""


def frame(found: Iterable[PublishedFile]) -> pd.DataFrame:
    columns = ["product", "distribution", "period", "file", "bytes", "modified", "url"]
    return pd.DataFrame([f.describe() for f in found], columns=columns)


def size_text(n: int | None) -> str:
    if n is None:
        return "size not told by the channel"
    return f"{n / 1e6:,.1f} MB" if n >= 1e5 else f"{n / 1e3:,.1f} kB"


def check_size(found: list[PublishedFile], limit_mb: float | None, what: str) -> None:
    total = sum(f.bytes or 0 for f in found if not f.cached.exists())
    if limit_mb is not None and total > limit_mb * 1e6:
        listing = "\n".join(f"    {f.period}  {f.name}  {size_text(f.bytes)}" for f in found)
        raise TooLarge(
            f"{what}: {len(found)} file(s) to fetch, {size_text(total)}, more than the limit of {limit_mb:g} MB.\n"
            f"{listing}\nPick some with `file` (a name pattern, as '*NORTE*') or raise the limit (`max_mb`, None "
            "for no limit)."
        )


# ---------------------------------------------------------------------------
# The cache and the fetch
# ---------------------------------------------------------------------------


def cache_root() -> Path:
    if value := os.environ.get(CACHE_ENV):
        return Path(value).expanduser()
    base = os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache"
    return Path(base).expanduser() / "statera"


def cache_size() -> int:
    """Bytes the cache holds: the files fetched and what was taken out of their archives."""
    root = cache_root()
    return sum(p.stat().st_size for p in root.rglob("*") if p.is_file()) if root.exists() else 0


def clear_cache(extracted_only: bool = False) -> int:
    """Empties the cache and returns the bytes freed. With `extracted_only`, keeps the files as fetched
    and removes what was taken out of the archives (text many times their size), which the next read
    takes out again without fetching anything."""
    root, before = cache_root(), cache_size()
    if not root.exists():
        return 0
    if extracted_only:
        for folder in [p for p in root.rglob("*.d") if p.is_dir() and (p / ".complete").exists()]:
            shutil.rmtree(folder, ignore_errors=True)
    else:
        shutil.rmtree(root, ignore_errors=True)
    return before - cache_size()


def cache_path(url: str) -> Path:
    """Where the copy of an address is kept: `<cache>/<scheme>/<host>/<path>`, readable by a person."""
    scheme, host, path = coverage.split(url)
    parts = [re.sub(r'[<>:"|?*\\\x00-\x1f]', "_", part) for part in path.split("/") if part not in ("", ".", "..")]
    host = re.sub(r"[^A-Za-z0-9._-]", "_", host.rpartition("@")[2]) or "local"
    return cache_root().joinpath(scheme, host, *parts)


def _from_ftp(host: str, path: str, out) -> None:
    name, _, port = host.rpartition("@")[2].partition(":")
    ftp = ftplib.FTP(timeout=300, encoding="latin-1")
    ftp.connect(name, int(port or 21))
    ftp.login()
    try:
        failure: Exception | None = None
        for raw in coverage.raw_candidates(path):  # the name as UTF-8 bytes, then as Latin-1 bytes
            try:
                out.seek(0)
                out.truncate()
                ftp.retrbinary("RETR " + raw, out.write, blocksize=1 << 20)
                return
            except ftplib.error_perm as error:
                failure = error
        raise FilesError(f"ftp://{host}{path}: {failure}")
    finally:
        ftp.close()


def download(address: str, destination: Path, project: Project | None = None) -> Path:
    """Fetches an address into a file, whole or not at all (it is written beside and renamed). A scheme
    with a reader of the repository or of a package is read by it; ftp, http(s) and paths, by Statera. A
    failure of the network (a timeout, a connection dropped) is tried again, up to three times."""
    import time
    import urllib.error

    for attempt in range(1, ATTEMPTS + 1):
        try:
            return _download(address, destination, project)
        except FilesError as error:
            cause = error.__cause__
            refused = isinstance(cause, urllib.error.HTTPError | ftplib.error_perm | FileNotFoundError)
            network = isinstance(cause, OSError | EOFError | ftplib.Error) and not refused
            if not network or attempt == ATTEMPTS:
                raise
            log.info("%s: %s; trying again (%d of %d)", address, cause, attempt + 1, ATTEMPTS)
            time.sleep(2 * attempt)
    raise AssertionError("unreachable")


def _download(address: str, destination: Path, project: Project | None = None) -> Path:
    scheme, host, path = coverage.split(address)
    destination.parent.mkdir(parents=True, exist_ok=True)
    partial = destination.with_name(destination.name + ".part")
    reader = connection.readers(project).get(scheme) if project is not None else None
    try:
        if reader is not None:
            content = connection.read_bytes(address, project)
            partial.write_bytes(content)
        elif scheme == "ftp":
            with partial.open("wb") as out:
                _from_ftp(host, path, out)
        elif scheme in ("http", "https"):
            # the query of an address (a drive's `?id=`) is part of it; only the path is quoted
            head, mark, query = address.partition("?")
            head_scheme, head_host, head_path = coverage.split(head)
            url = f"{head_scheme}://{head_host}{quote(head_path, safe='/%:@')}{mark}{query}"
            request = urllib.request.Request(url, headers={"User-Agent": "statera"})
            with urllib.request.urlopen(request, timeout=300) as response, partial.open("wb") as out:  # noqa: S310
                shutil.copyfileobj(response, out, length=1 << 20)
        elif scheme == "file":
            source = Path(path)
            if not source.is_absolute() and project is not None:
                source = project.root / path
            shutil.copyfile(source, partial)
        else:
            raise FilesError(
                f"{address}: Statera does not fetch {scheme}:// by itself: declare a reader for '{scheme}' "
                f"([consumption.readers] in statera.toml, or a package with a '{connection.READER_ENTRY_POINTS}' "
                "entry point)"
            )
        partial.replace(destination)
    except FilesError:
        partial.unlink(missing_ok=True)
        raise
    except Exception as error:  # noqa: BLE001 (the network, the server or the reader: said with the address)
        partial.unlink(missing_ok=True)
        raise FilesError(f"{address} could not be fetched: {error}") from error
    return destination


# ---------------------------------------------------------------------------
# Archives
# ---------------------------------------------------------------------------


def _suffix(path: Path | str) -> str:
    name = Path(str(path)).name.lower()
    return next((s for s in TAR if name.endswith(s) and "." in s[1:]), Path(name).suffix)


def seven_zip() -> str | None:
    return next((found for program in SEVEN_ZIP if (found := shutil.which(program))), None)


def _with_7z(archive: Path, folder: Path) -> None:
    if program := seven_zip():
        done = subprocess.run(
            [program, "x", "-y", f"-o{folder}", str(archive)], capture_output=True, text=True, errors="replace"
        )
        if done.returncode != 0:
            said = (done.stderr or done.stdout).strip().splitlines()
            raise FilesError(f"{archive.name}: 7z could not open it ({said[-1] if said else done.returncode})")
        return
    try:
        import py7zr
    except ImportError:
        raise FilesError(
            f"{archive.name}: opening this archive needs the `7z` program on the PATH (7-Zip, p7zip) or the "
            "py7zr package (statera[files])"
        ) from None
    with py7zr.SevenZipFile(archive) as opened:
        opened.extractall(folder)


def _safe(folder: Path, name: str) -> Path:
    target = (folder / name).resolve()
    if folder.resolve() not in target.parents:
        raise FilesError(f"the archive names a file outside its own folder ({name}): not opened")
    return target


def extract(path: Path) -> list[Path]:
    """The files inside an archive, taken out to a folder next to it (`<file>.d/`) once; a file that is
    not an archive is itself. Archives inside archives are not opened."""
    suffix = form(path)
    if suffix not in ARCHIVES:
        return [path]
    folder = path.with_name(path.name + ".d")
    done = folder / ".complete"
    if not (done.exists() and done.stat().st_mtime >= path.stat().st_mtime):
        shutil.rmtree(folder, ignore_errors=True)
        folder.mkdir(parents=True)
        try:
            if suffix == ".zip":
                try:
                    with zipfile.ZipFile(path) as archive:
                        for member in archive.namelist():
                            _safe(folder, member)
                        archive.extractall(folder)
                except (NotImplementedError, zipfile.BadZipFile):  # a method zipfile lacks (Deflate64…)
                    shutil.rmtree(folder, ignore_errors=True)
                    folder.mkdir(parents=True)
                    _with_7z(path, folder)
            elif suffix in TAR:
                with tarfile.open(path) as archive:
                    archive.extractall(folder, filter="data")
            elif suffix in COMPRESSED:
                inner = path.stem if path.suffix.lower() == suffix else path.name + ".out"
                with COMPRESSED[suffix](path) as source, (folder / inner).open("wb") as out:
                    shutil.copyfileobj(source, out, length=1 << 20)
            else:
                _with_7z(path, folder)
        except FilesError:
            shutil.rmtree(folder, ignore_errors=True)
            raise
        except Exception as error:  # noqa: BLE001 (a damaged archive: said with its name)
            shutil.rmtree(folder, ignore_errors=True)
            raise FilesError(f"{path.name} could not be opened: {error}") from error
        done.write_text("", encoding="utf-8")
    return sorted(p for p in folder.rglob("*") if p.is_file() and p.name != ".complete")


# ---------------------------------------------------------------------------
# What a file is, and opening it
# ---------------------------------------------------------------------------


MAGIC = (
    (b"7z\xbc\xaf\x27\x1c", ".7z"),
    (b"Rar!", ".rar"),
    (b"\x1f\x8b", ".gz"),
    (b"BZh", ".bz2"),
    (b"\xfd7zXZ\x00", ".xz"),
    (b"PAR1", ".parquet"),
    (b"%PDF", ".pdf"),
)
OLE = b"\xd0\xcf\x11\xe0"  # a workbook of the old format, but also a document, slides or a thumbnail cache
OLE_WORKBOOK = ("Workbook".encode("utf-16-le"), "Book".encode("utf-16-le"))


def form(path: Path | str) -> str:
    """The format of a file, as a suffix: the one in its name when it is a known one, else what its first
    bytes say (an address that ends in `export?format=xlsx` names no file type). Empty when unknown."""
    suffix = _suffix(path)
    known = (*TEXT, *WORKBOOKS, *OTHER_TABLES, *ARCHIVES, *DOCUMENTS)
    if suffix in known or not isinstance(path, Path) or not path.is_file():
        return suffix if suffix in known else ""
    with path.open("rb") as source:
        start = source.read(8)
    if start.startswith(b"PK"):
        try:
            with zipfile.ZipFile(path) as archive:
                names = set(archive.namelist())
        except zipfile.BadZipFile:
            return ".zip"
        return ".xlsx" if "xl/workbook.xml" in names else ".ods" if "content.xml" in names else ".zip"
    if start.startswith(OLE):  # a workbook names its stream "Workbook" (or "Book") in the file's directory
        content = path.read_bytes() if path.stat().st_size < (64 << 20) else b""
        return ".xls" if any(name in content for name in OLE_WORKBOOK) else ""
    return next((found for magic, found in MAGIC if start.startswith(magic)), "")


def kind(path: Path | str) -> str:
    """`text` (delimited), `workbook`, `table` (Parquet, .rds, .sav, .dta), `archive`, `document`, or
    `unknown` (text or not is told by looking inside: `sniff`)."""
    suffix = form(path)
    if suffix in TEXT:
        return "text"
    if suffix in WORKBOOKS:
        return "workbook"
    if suffix in OTHER_TABLES:
        return "table"
    if suffix in ARCHIVES:
        return "archive"
    return "document" if suffix in DOCUMENTS else "unknown"


def tabular(path: Path) -> bool:
    """The file can be opened as a table: delimited text (whatever its name), a workbook, Parquet…"""
    what = kind(path)
    return what in ("text", "workbook", "table") or (what == "unknown" and sniff(path) is not None)


@dataclass(frozen=True)
class Text:
    """How a delimited text file is written."""

    encoding: str
    separator: str
    header: tuple[str, ...]  # the names in its first line (as sniffed)
    line_terminator: str | None = None  # "\r\n", "\n" or "\r"
    quote: str = '"'
    has_header: bool = True


def line_terminator_of(start: bytes) -> str | None:
    """How the lines of a text end, from its beginning."""
    if b"\r\n" in start:
        return "\r\n"
    return "\n" if b"\n" in start else "\r" if b"\r" in start else None


NOT_ASCII = re.compile(rb"[\x80-\xff]")
SCANNED = 512 << 20  # how far a file is searched for a character that tells its encoding


def encoding_of(path: Path) -> str:
    """UTF-8 or Latin-1, told by the first character that is not plain ASCII, wherever it is: a file of
    codes begins the same in both, and a name with an accent may only come many lines later. A file with
    none is UTF-8; one too long to search to the end is taken as Latin-1, which reads any byte."""
    searched = 0
    with path.open("rb") as source:
        while searched < SCANNED:
            chunk = source.read(4 << 20)
            if not chunk:
                return "utf-8"
            if found := NOT_ASCII.search(chunk):
                window = chunk[found.start() : found.start() + 64]
                window += source.read(64 - len(window)) if len(window) < 64 else b""
                for cut in range(4):  # the window may end inside a character
                    try:
                        window[: len(window) - cut].decode("utf-8")
                        return "utf-8"
                    except UnicodeDecodeError:
                        continue
                return "latin-1"
            searched += len(chunk)
    return "latin-1"


def sniff(path: Path) -> Text | None:
    """Encoding, separator, header and line ending of a delimited text file, read from the file; None
    when the file is not text."""
    stat = path.stat()
    return _sniff(path, stat.st_size, stat.st_mtime_ns)


@functools.lru_cache(maxsize=512)
def _sniff(path: Path, size: int, modified: int) -> Text | None:  # looked at once, while the file is the same
    with path.open("rb") as source:
        start = source.read(START)
    if b"\x00" in start or not start.strip():
        return None
    text, encoding = headers._decode(start)
    if start.isascii():  # nothing in the beginning tells the encoding: look further
        encoding = encoding_of(path)
    lines = text.splitlines()
    if not lines:
        return None
    columns, separator = headers.columns_of(lines[0])
    return Text(encoding, separator, tuple(columns), line_terminator_of(start))


def text_of(path: Path, reading: dict | None = None) -> Text:
    """How to read a delimited text file: what its layout DECLARES for the period (`contracts.reading_at`:
    encoding, delimiter, line terminator, quote character, header), and, for what it does not declare,
    what the beginning of the file shows."""
    reading = reading or {}
    dialect = reading.get("dialect") or {}
    found = sniff(path) if kind(path) in ("text", "unknown") else None
    if found is None:
        raise NotTabular(f"{path.name} is not delimited text ({kind(path)}): open it from its path, {path}")
    return Text(
        encoding=str(reading.get("encoding") or found.encoding),
        separator=str(dialect.get("delimiter") or found.separator),
        header=found.header,
        line_terminator=dialect.get("lineTerminator") or found.line_terminator,
        quote=str(dialect["quoteChar"]) if "quoteChar" in dialect else found.quote,
        has_header=bool(dialect.get("header", True)),
    )


def _literal(value: str) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def _quoted(name: str) -> str:
    return '"' + str(name).replace('"', '""') + '"'


ENCODINGS = {"utf8": "utf-8", "utf-8": "utf-8", "latin1": "latin-1", "latin-1": "latin-1", "iso-8859-1": "latin-1",
             "iso8859-1": "latin-1", "utf-16": "utf-16", "utf16": "utf-16"}  # fmt: skip


def scan_sql(path: Path, how: Text | None = None, names: list[str] | None = None) -> str:
    """The DuckDB `read_csv(…)` that reads a delimited text file as text, every column, as it is written.
    `names` are the columns of a file with no header row, in the file's order."""
    how = how or text_of(path)
    options = [
        f"delim={_literal(how.separator)}",
        f"header={'true' if how.has_header else 'false'}",
        "all_varchar=true",
        f"encoding={_literal(ENCODINGS.get(how.encoding.lower(), how.encoding))}",
        f"quote={_literal(how.quote)}",
        f"escape={_literal(how.quote)}",
        "strict_mode=false",
        "null_padding=true",
    ]
    if how.line_terminator:
        options.append("new_line=" + {"\r\n": "'\\r\\n'", "\n": "'\\n'", "\r": "'\\r'"}[how.line_terminator])
    if names and not how.has_header:
        options.append("names=[" + ", ".join(_literal(n) for n in names) + "]")
    return f"read_csv({_literal(path)}, {', '.join(options)})"


def _engine():
    import duckdb

    return duckdb.connect()


def _workbook(path: Path, sheet: str | int | None):
    try:
        return pd.read_excel(path, sheet_name=sheet, header=None, dtype=object)
    except ImportError as error:
        raise FilesError(_needs(path)) from error
    except ValueError as error:  # the tab asked for is not in the workbook
        raise FilesError(f"{path.name}: {error} (tabs: {tabs(path)})") from error
    except Exception as error:  # noqa: BLE001 (a damaged or protected workbook: said with its name)
        raise FilesError(f"{path.name} could not be opened as a workbook: {error}") from error


def tabs(path: Path) -> list[str]:
    """The names of a workbook's tabs, in order."""
    try:
        with pd.ExcelFile(path) as book:
            return [str(name) for name in book.sheet_names]
    except ImportError as error:
        raise FilesError(_needs(path)) from error


def _needs(path: Path) -> str:
    suffix = form(path)
    package = {".xls": "xlrd", ".ods": "odfpy"}.get(suffix, "openpyxl")
    return f"{path.name}: reading {suffix} needs the {package} package (statera[files])"


def read(path: Path, sheet: str | int | None = None, rows: int | None = None):
    """Opens a local file as published, with nothing interpreted (see `PublishedFile.read`)."""
    what = kind(path)
    if what == "workbook":
        found = _workbook(path, sheet)
        if isinstance(found, dict):
            return {str(name): (table.head(rows) if rows else table) for name, table in found.items()}
        return found.head(rows) if rows else found
    if what == "table":
        suffix = form(path)
        try:
            if suffix == ".parquet":
                found = pd.read_parquet(path)
            elif suffix == ".rds":
                import pyreadr

                found = next(iter(pyreadr.read_r(str(path)).values()))
            elif suffix == ".sav":
                found = pd.read_spss(path)
            else:
                found = pd.read_stata(path)
        except ImportError as error:
            needs = {".rds": "pyreadr (statera[legacy-r])", ".sav": "pyreadstat (statera[legacy-spss])"}
            raise FilesError(f"{path.name}: reading {suffix} needs {needs.get(suffix, 'its reader')}") from error
        return found.head(rows) if rows else found
    if what == "archive":
        raise FilesError(f"{path.name} is an archive inside an archive: open it from its path, {path}")
    how = text_of(path)
    con = _engine()
    try:
        limit = f" limit {int(rows)}" if rows else ""
        return con.execute(f"select * from {scan_sql(path, how)}{limit}").df()
    finally:
        con.close()


# ---------------------------------------------------------------------------
# A table over the files: the contract's columns, whatever each period's file calls them
# ---------------------------------------------------------------------------


def plain_name(name: str) -> str:
    """A header as it is compared: without case, accents, quotes or the spaces around and inside."""
    return " ".join(coverage.plain(str(name)).strip().strip('"').casefold().split())


def cast_sql(column: str, logical: str | None, reading: dict | None = None) -> str:
    """The published text of a column as the type its contract says. The text is trimmed (these files pad
    values to a fixed width); the layout's `missingValues` and what is not a value of the type (the
    producer's own marks for "not classified", an empty cell) are NULL. A number is read with the layout's
    `decimalChar` and `groupChar`; when the layout declares none, a comma in it is the decimal mark."""
    reading = reading or {}
    text = f"nullif(trim(cast({column} as varchar)), '')"
    if missing := [str(v).strip() for v in reading.get("missingValues") or []]:
        text = f"case when {text} in ({', '.join(_literal(v) for v in missing)}) then null else {text} end"
    if logical == "integer":
        if group := reading.get("groupChar"):
            text = f"replace({text}, {_literal(group)}, '')"
        return f"try_cast({text} as bigint)"
    if logical == "number":
        decimal, group = reading.get("decimalChar"), reading.get("groupChar")
        if decimal:
            number = f"replace({text}, {_literal(group)}, '')" if group else text
            number = number if decimal == "." else f"replace({number}, {_literal(decimal)}, '.')"
        else:
            number = f"case when contains({text}, ',') then replace(replace({text}, '.', ''), ',', '.') else {text} end"
        return f"try_cast({number} as double)"
    if logical == "boolean":
        return f"try_cast({text} as boolean)"
    if logical == "date":
        return f"cast(try_strptime({text}, ['%d/%m/%Y', '%Y-%m-%d', '%d%m%Y', '%Y%m%d']) as date)"
    if logical in ("timestamp", "time"):
        return f"try_cast({text} as {logical})"
    return text


def header_of(path: Path, reading: dict | None = None) -> tuple[str, ...] | None:
    """The header of a delimited text file as it is written (a repeated name is repeated); None for what
    is not delimited text, or has no header row."""
    if kind(path) not in ("text", "unknown"):
        return None
    how = text_of(path, reading)
    if not how.has_header:
        return None
    if how.separator == (found := sniff(path)).separator:
        return found.header
    with path.open("rb") as source:  # the layout declares another separator than the one the file suggests
        first = source.readline(START).decode(how.encoding, errors="replace")
    return tuple(c.strip().strip('"') for c in first.rstrip("\r\n").lstrip("\ufeff").split(how.separator))


def source_sql(
    path: Path, con, sheet: str | int | None = None, reading: dict | None = None, names: list[str] | None = None
) -> str:
    """What to select from, for one local file: `read_csv(…)` for delimited text, read as text the way
    its layout declares (`reading`) or the file shows; for a workbook (its first tab, or `sheet`, with the
    first row as the header), Parquet, .rds, .sav and .dta, the content registered in the connection."""
    what = kind(path)
    if what in ("workbook", "table"):
        if what == "workbook":
            try:
                content = pd.read_excel(path, sheet_name=0 if sheet is None else sheet, dtype=object)
            except ImportError as error:
                raise FilesError(_needs(path)) from error
        else:
            content = read(path)
        content.columns = [str(c) for c in content.columns]
        name = "f_" + re.sub(r"\W", "_", str(path))[-80:] + f"_{len(con.execute('show tables').fetchall())}"
        con.register(name, content)
        return _quoted(name)
    return scan_sql(path, text_of(path, reading), names)


def select_sql(
    source: str,
    columns: list[tuple] | None,
    con,
    origin: tuple[str | None, str] | None = None,
    reading: dict | None = None,
    written: tuple[str, ...] | list[str] | None = None,
) -> tuple[str, list[str]]:
    """One file (`source_sql`) as a `select`. `columns` is the contract's (`contracts.headers_at`: name,
    the header it has in this file's period or None when the period does not have it, logical type,
    declared position): the result has those columns, in that order, typed, NULL where the period lacks
    one; what the file has beyond them comes after, as it is. Without `columns`, the file as it is.

    `written` is the header as the file writes it. A file may repeat a header (two columns called the
    same): the contract's columns that answer to it take its occurrences in order, or the one at their
    declared position. Returns the SQL and the headers of the file no column answers for."""
    real = [row[0] for row in con.execute(f"describe select * from {source}").fetchall()]
    extra = ""
    if origin:
        extra = f", {_literal(origin[0]) if origin[0] else 'null'} as _period, {_literal(origin[1])} as _file"
    if columns is None:
        return f"select *{extra} from {source}", []
    shown = list(written) if written and len(written) == len(real) else real  # the engine renames a repeated header
    occurrences: dict[str, list[str]] = {}
    for header, name in zip(shown, real, strict=True):
        occurrences.setdefault(plain_name(header), []).append(name)
    taken: set[str] = set()

    def answer(header: str | None, position: int | None) -> str | None:
        if header is None:
            return None
        if position and 1 <= position <= len(real) and plain_name(shown[position - 1]) == plain_name(header):
            return real[position - 1] if real[position - 1] not in taken else None
        return next((name for name in occurrences.get(plain_name(header), []) if name not in taken), None)

    pieces = []
    for name, header, logical, *rest in columns:
        position = rest[0] if rest else None
        found = answer(header, position)
        if found is None and header is not None:
            found = answer(name, None)  # the file already uses the contract's own name
        if found is None:
            null_type = {"integer": "bigint", "number": "double", "boolean": "boolean", "date": "date"}
            pieces.append(f"cast(null as {null_type.get(logical or '', 'varchar')}) as {_quoted(name)}")
            continue
        taken.add(found)
        pieces.append(f"{cast_sql(_quoted(found), logical, reading)} as {_quoted(name)}")
    names = {column[0] for column in columns}
    strangers = [name for name in real if name not in taken]
    pieces += [f"{_quoted(name)} as {_quoted(name)}" for name in strangers if name not in names]
    return f"select {', '.join(pieces)}{extra} from {source}", strangers
