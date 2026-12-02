"""Temporal coverage of what is published outside the process, and its check against the channel.

A distribution of a level 1 product (`customProperties.distributions`, specification 04) declares the
RULE of its coverage, never the list of what has been published:

    coverage:
      start: "2020-01"        first reference period published
      frequency: monthly      default: the product's frequency
      end: "2019-12"          ONLY for a series that is closed; a live series has no end
      gaps: ["2015-03"]       periods that were never published (permanent holes), if any
      note: free text
    files: "ftp://host/folder/{yyyy}/{yyyy}{mm}/FILE{yyyy}{mm}.7z"   where each period's files are

A live series keeps growing, so nothing here is updated with each new period: the declaration only
changes when the rule changes (the series closes, moves, or gets a hole). What is published right now
is not written anywhere: `statera observe` lists the channel, compares it with the rule and says where
they disagree.

`files` is a URL pattern (or a list of them, when the naming changed along the way). Tokens:

    {yyyy} {yy}   year (four or two digits)        {mm}      month, two digits
    {month}       month name ([conventions] month_names in statera.toml; default English)
    {q} {s}       quarter (1-4), half-year (1-2)   {?} {*}   one character, any run inside a path segment

Listing: `ftp://` and local paths (or `file://`) are walked folder by folder, only where the pattern
can match; `http(s)://` cannot be listed, so each expected period is asked for (HEAD), which needs a
pattern without `{?}` or `{*}`. Any other channel (a shared drive, a portal's own API) is a lister of
the repository: `[observation.listers] name = "listers/file.py:function"` in statera.toml, chosen by
the distribution's `lister: name`; the function receives `(distribution, project)` and returns the
entries (`url`, and optionally `bytes`, `modified` and `download`: the address the file is fetched from,
when `url` is only the name the pattern describes). A lister **may** take a third argument, `periods`: the
library that reads the files (statera.consume.files) then tells it which periods are wanted (None: all),
so it lists only their folders.
"""

from __future__ import annotations

import ftplib
import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path
from urllib.parse import unquote

from statera import access
from statera.project import MONTH_NAMES, Project, Unit

FREQUENCIES = ("monthly", "quarterly", "semiannual", "annual", "biweekly", "on-demand")
PERIOD = re.compile(r"^(\d{4})(?:-(\d{2}|Q[1-4]|S[12]))?$")
# What a period looks like at each frequency (biweekly and on-demand releases are dated by month or year)
GRANULARITY = {"monthly": "month", "quarterly": "quarter", "semiannual": "half", "annual": "year"}
PER_YEAR = {"month": 12, "quarter": 4, "half": 2, "year": 1}
TOKEN = re.compile(r"\{(yyyy|yy|mm|month|q|s|\?+|\*)\}")
WILDCARDS = re.compile(r"\{(\?+|\*)\}")


class CoverageError(ValueError):
    """A coverage declaration or a files pattern that cannot be used."""


# ---------------------------------------------------------------------------
# Periods
# ---------------------------------------------------------------------------


def granularity(period: str) -> str:
    m = PERIOD.match(str(period))
    if not m:
        raise CoverageError(f"'{period}' is not a period (YYYY, YYYY-MM, YYYY-Qn or YYYY-Sn)")
    part = m.group(2)
    return "year" if part is None else "quarter" if part[0] == "Q" else "half" if part[0] == "S" else "month"


def ordinal(period: str) -> int:
    """Position of the period on its own scale (months, quarters, half-years or years since year 0)."""
    m = PERIOD.match(str(period))
    kind = granularity(period)
    year, part = int(m.group(1)), m.group(2)
    index = 0 if part is None else int(part.lstrip("QS")) - 1
    return year * PER_YEAR[kind] + index


def _period(ordinal: int, kind: str) -> str:
    year, index = divmod(ordinal, PER_YEAR[kind])
    return {"year": f"{year}", "month": f"{year}-{index + 1:02d}", "quarter": f"{year}-Q{index + 1}",
            "half": f"{year}-S{index + 1}"}[kind]  # fmt: skip


def between(start: str, end: str) -> list[str]:
    """Every period from `start` to `end`, both included, at the granularity of `start`."""
    kind = granularity(start)
    if granularity(end) != kind:
        raise CoverageError(f"'{start}' and '{end}' are not periods of the same kind")
    return [_period(n, kind) for n in range(ordinal(start), ordinal(end) + 1)]


def current_period(kind: str, today: date | None = None) -> str:
    today = today or date.today()
    index = {"year": 0, "month": today.month - 1, "quarter": (today.month - 1) // 3, "half": (today.month - 1) // 6}
    return _period(today.year * PER_YEAR[kind] + index[kind], kind)


# ---------------------------------------------------------------------------
# The declaration
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Coverage:
    start: str
    frequency: str
    end: str | None = None  # only a closed series has an end
    gaps: tuple[str, ...] = ()
    note: str = ""

    @property
    def live(self) -> bool:
        return self.end is None

    def expected(self, until: str) -> list[str]:
        """The periods the rule says exist from the start up to `until` (or the end, if it is closed)."""
        last = self.end if self.end and ordinal(self.end) < ordinal(until) else until
        if ordinal(last) < ordinal(self.start):
            return []
        return [p for p in between(self.start, last) if p not in self.gaps]

    def text(self) -> str:
        """One line for the catalog: the rule, with nothing that ages."""
        span = f"since {self.start}" if self.live else f"{self.start} to {self.end} (closed)"
        gaps = f", except {', '.join(self.gaps)}" if self.gaps else ""
        return f"{span}, {self.frequency}{gaps}"


def of(distribution: dict, unit: Unit | None = None) -> Coverage | None:
    """The coverage a distribution (or a declared visualization) declares; None if it declares none."""
    c = distribution.get("coverage")
    if not c:
        return None
    frequency = c.get("frequency") or (unit.custom_property("frequency") if unit else None) or "monthly"
    return Coverage(str(c.get("start", "")), frequency, str(c["end"]) if c.get("end") else None,
                    tuple(str(g) for g in c.get("gaps") or []), " ".join(str(c.get("note") or "").split()))  # fmt: skip


def declaration_problems(distribution: dict, unit: Unit | None = None) -> list[str]:
    """What is wrong in a distribution's `coverage` and `files`, without looking at the channel."""
    problems = []
    c = distribution.get("coverage")
    if c is not None:
        if not isinstance(c, dict) or not c.get("start"):
            return ["coverage: missing 'start' (the first period published)"]
        unknown = sorted(set(c) - {"start", "end", "frequency", "gaps", "note"})
        problems += [f"coverage: unknown field '{k}'" for k in unknown]
        cov = of(distribution, unit)
        if cov.frequency not in FREQUENCIES:
            problems.append(f"coverage: frequency '{cov.frequency}' should be one of {list(FREQUENCIES)}")
        periods = [("start", cov.start), *([("end", cov.end)] if cov.end else []), *(("gaps", g) for g in cov.gaps)]
        kinds = set()
        for label, period in periods:
            try:
                kinds.add(granularity(period))
            except CoverageError as error:
                problems.append(f"coverage.{label}: {error}")
        if len(kinds) > 1:
            problems.append(f"coverage: start, end and gaps are not periods of the same kind ({sorted(kinds)})")
        expected_kind = GRANULARITY.get(cov.frequency)
        if len(kinds) == 1 and expected_kind and kinds != {expected_kind}:
            problems.append(f"coverage: a {cov.frequency} series has periods by {expected_kind}, not by {kinds.pop()}")
        if not problems and cov.end and ordinal(cov.end) < ordinal(cov.start):
            problems.append(f"coverage: end {cov.end} is before start {cov.start}")
    for pattern in patterns(distribution):
        try:
            Pattern(pattern)
        except CoverageError as error:
            problems.append(f"files: {error}")
    if distribution.get("files") and c is None:
        problems.append("files: declared without 'coverage' (the periods the files should cover)")
    return problems


# ---------------------------------------------------------------------------
# File patterns
# ---------------------------------------------------------------------------


def split(address: str) -> tuple[str, str, str]:
    """(scheme, host, path) of an address or pattern. Not `urlsplit`: in a pattern, `?` is a wildcard, not
    the start of a query."""
    if "://" not in address:
        return "file", "", address
    scheme, _, rest = address.partition("://")
    if scheme.lower() == "file":
        return "file", "", unquote(rest)
    host, slash, path = rest.partition("/")
    return scheme.lower(), host, unquote(slash + path)


def plain(text: str) -> str:
    """The text without accents and cedillas ("março" -> "marco")."""
    import unicodedata

    return "".join(c for c in unicodedata.normalize("NFKD", text) if not unicodedata.combining(c))


def patterns(distribution: dict) -> list[str]:
    files = distribution.get("files") or []
    return [files] if isinstance(files, str) else [str(f) for f in files]


def _segment_regex(
    segment: str,
    month_names: list[str],
    named: bool,
    seen: set[str] | None = None,
    values: dict[str, set[str]] | None = None,
) -> str:
    """Regex of one path segment. With `named`, period tokens become named groups, and a token that
    appears again must repeat the same text. With `values`, a period token only takes those texts."""
    out, position = [], 0
    seen = set() if seen is None else seen
    for m in TOKEN.finditer(segment):
        out.append(re.escape(segment[position : m.start()]))
        token = m.group(1)
        position = m.end()
        if token == "*":
            out.append(r"[^/]*")
            continue
        if token.startswith("?"):
            out.append(rf"[^/]{{{len(token)}}}")
            continue
        body = {"yyyy": r"\d{4}", "yy": r"\d{2}", "mm": r"\d{2}", "q": r"[1-4]", "s": r"[12]",
                "month": "|".join(re.escape(n) for n in month_names)}[token]  # fmt: skip
        if values and token in values:
            body = "|".join(re.escape(v) for v in sorted(values[token]))
        if not named:
            out.append(f"(?:{body})")
        elif token in seen:
            out.append(f"(?P={token})")
        else:
            seen.add(token)
            out.append(f"(?P<{token}>{body})")
    out.append(re.escape(segment[position:]))
    return "".join(out)


class Pattern:
    """A `files` pattern: the fixed part where the listing starts and what a matching file looks like."""

    def __init__(self, text: str, month_names: list[str] | None = None):
        self.text = text
        self.month_names = [m.lower() for m in (month_names or MONTH_NAMES)]
        # the same names without accents: folders keep "março", a portal's addresses say "marco"
        self.plain_months = [plain(m) for m in self.month_names]
        self.scheme, self.host, path = split(text)
        self.segments = [s for s in path.split("/") if s != ""]
        self.absolute = path.startswith("/")
        if not self.segments:
            raise CoverageError(f"'{text}' has no path")
        tokens = {m.group(1) for m in TOKEN.finditer(path)}
        if stray := re.findall(r"\{[^}]*\}", TOKEN.sub("", path)):
            raise CoverageError(f"'{text}': unknown token {stray[0]} (see statera.coverage)")
        if not tokens & {"yyyy", "yy"}:
            raise CoverageError(f"'{text}' has no year ({{yyyy}} or {{yy}}): a file could not be tied to a period")
        if len(tokens & {"mm", "month", "q", "s"}) > 1 and tokens & {"mm", "month", "q", "s"} != {"mm", "month"}:
            raise CoverageError(f"'{text}' mixes month, quarter and half-year tokens")
        self.tokens = tokens
        seen: set[str] = set()
        months = list(dict.fromkeys([*self.month_names, *self.plain_months]))
        full = "/".join(_segment_regex(s, months, True, seen) for s in self.segments)
        self.regex = re.compile(f"^{full}$", re.IGNORECASE)
        self.segment_regexes = [
            re.compile(f"^{_segment_regex(s, months, False)}$", re.IGNORECASE) for s in self.segments
        ]
        # the listing starts at the last folder before the first token
        self.fixed = next((i for i, s in enumerate(self.segments) if TOKEN.search(s)), len(self.segments) - 1)
        self.fixed = min(self.fixed, len(self.segments) - 1)

    @property
    def granularity(self) -> str:
        t = self.tokens
        return "month" if t & {"mm", "month"} else "quarter" if "q" in t else "half" if "s" in t else "year"

    @property
    def listable(self) -> bool:
        """Without wildcards the files of a period can be named, so they can be asked for one by one."""
        return not WILDCARDS.search(self.text)

    def root(self) -> str:
        """Where the listing starts (the fixed folders of the pattern)."""
        return ("/" if self.absolute else "") + "/".join(self.segments[: self.fixed])

    def bound(self, periods: Iterable[str]) -> Pattern:
        """The same pattern for some periods only: the period tokens take the texts of those periods, so a
        listing walks just their folders instead of the whole channel. A period coarser than the pattern (a
        year, for monthly files) leaves the finer tokens free: every month of that year. What is listed is
        still told apart by `period_of`."""
        import copy

        values: dict[str, set[str]] = {}
        for period in periods:
            m = PERIOD.match(str(period))
            if not m:
                raise CoverageError(f"'{period}' is not a period (YYYY, YYYY-MM, YYYY-Qn or YYYY-Sn)")
            year, part = m.group(1), m.group(2)
            values.setdefault("yyyy", set()).add(year)
            values.setdefault("yy", set()).add(year[2:])
            if part and part.isdigit():
                values.setdefault("mm", set()).add(part)
                names = {self.month_names[int(part) - 1], self.plain_months[int(part) - 1]}
                values.setdefault("month", set()).update(names)
            elif part:
                values.setdefault("q" if part[0] == "Q" else "s", set()).add(part[1:])
        months = list(dict.fromkeys([*self.month_names, *self.plain_months]))
        other = copy.copy(self)
        other.segment_regexes = [
            re.compile(f"^{_segment_regex(s, months, False, values=values)}$", re.IGNORECASE) for s in self.segments
        ]
        known: list[str] = []  # the folders whose tokens have one text are known: the listing starts below them
        for segment in self.segments[:-1]:
            tokens = [m.group(1) for m in TOKEN.finditer(segment)]
            if any(len(values.get(token, ())) != 1 for token in tokens):
                break
            known.append(TOKEN.sub(lambda m: next(iter(values[m.group(1)])), segment))
        other.segments = [*known, *self.segments[len(known) :]]
        other.fixed = max(self.fixed, len(known))
        return other

    def url_of(self, path: str) -> str:
        return f"{self.scheme}://{self.host}{path}" if self.scheme != "file" else path

    def period_of(self, path: str) -> str | None:
        """Reference period of a listed path ('/a/b/file'), or None when it is not a file of the pattern."""
        m = self.regex.match("/".join(s for s in path.split("/") if s != ""))
        if not m:
            return None
        g = m.groupdict()
        year = int(g["yyyy"]) if g.get("yyyy") else (1900 if int(g["yy"]) >= 70 else 2000) + int(g["yy"])
        if g.get("mm"):
            month = int(g["mm"])
        elif g.get("month"):
            name = g["month"].lower()
            month = (self.month_names.index(name) if name in self.month_names else self.plain_months.index(name)) + 1
        else:
            month = None
        if month is not None:
            return f"{year}-{month:02d}" if 1 <= month <= 12 else None
        return f"{year}-Q{g['q']}" if g.get("q") else f"{year}-S{g['s']}" if g.get("s") else f"{year}"

    def expand(self, period: str, plain_month: bool = False) -> str:
        """The URL of the period's file (only for a pattern without wildcards); with `plain_month`, the
        month name without accents."""
        m = PERIOD.match(period)
        year, part = m.group(1), m.group(2)
        values = {"yyyy": year, "yy": year[2:]}
        if part and part.isdigit():
            names = self.plain_months if plain_month else self.month_names
            values |= {"mm": part, "month": names[int(part) - 1]}
        elif part:
            values |= {"q": part[1:], "s": part[1:]}
        return TOKEN.sub(lambda t: values.get(t.group(1), t.group(0)), self.text)


# ---------------------------------------------------------------------------
# Listing a channel
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Entry:
    url: str
    bytes: int | None = None
    modified: str | None = None  # ISO date or date-time, as the channel says it
    download: str | None = None  # where the file is fetched from, when it is not `url` (a drive's file id…)


def _walk(pattern: Pattern, children: Callable[[str], Iterable[tuple[str, bool, int | None, str | None]]]) -> list:
    """Walks the folders of a hierarchical channel only where the pattern can match. `children(folder)`
    returns (name, is_folder, bytes, modified) of what is in a folder."""
    found, pending = [], [(pattern.root(), pattern.fixed)]
    while pending:
        folder, depth = pending.pop()
        last = depth == len(pattern.segments) - 1
        for name, is_folder, size, modified in children(folder):
            if not pattern.segment_regexes[depth].match(name):
                continue
            path = f"{folder.rstrip('/')}/{name}"
            if last and not is_folder:
                found.append((path, size, modified))
            elif not last and is_folder:
                pending.append((path, depth + 1))
    return sorted(found)


_WINDOWS_LIST = re.compile(r"^(\d\d)-(\d\d)-(\d\d)\s+(\d\d):(\d\d)([AP]M)\s+(<DIR>|\d+)\s+(.+)$")
_UNIX_LIST = re.compile(r"^([-dl])\S+\s+\d+\s+\S+\s+\S+\s+(\d+)\s+(\w{3}\s+\d+\s+[\d:]+)\s+(.+)$")


def parse_list_line(line: str) -> tuple[str, bool, int | None, str | None] | None:
    """One line of an FTP `LIST` answer (Windows/IIS or Unix style): (name, is_folder, bytes, modified)."""
    if m := _WINDOWS_LIST.match(line):
        month, day, year, hour, minute, half, size, name = m.groups()
        hour24 = int(hour) % 12 + (12 if half == "PM" else 0)
        century = 1900 if int(year) >= 70 else 2000
        modified = f"{century + int(year)}-{month}-{day}T{hour24:02d}:{minute}"
        return name, size == "<DIR>", None if size == "<DIR>" else int(size), modified
    if m := _UNIX_LIST.match(line):
        kind, size, when, name = m.groups()
        if name in (".", ".."):
            return None
        return name.split(" -> ")[0], kind == "d", None if kind == "d" else int(size), " ".join(when.split())
    return None


def _readable(raw: str) -> str:
    """A name read from the FTP control channel as Latin-1 (which keeps every byte): UTF-8 when the
    server sent UTF-8, Latin-1 otherwise."""
    try:
        return raw.encode("latin-1").decode("utf-8")
    except UnicodeError:
        return raw


def raw_candidates(folder: str) -> list[str]:
    """How a folder name written in the repository (UTF-8) may be known to an FTP server, as the Latin-1
    text ftplib sends byte for byte: its UTF-8 bytes and, for an older server, its Latin-1 bytes."""
    candidates = [folder.encode("utf-8").decode("latin-1")]
    if folder.isascii() or not all(ord(c) < 256 for c in folder):
        return candidates
    return [*candidates, folder]


def list_ftp(pattern: Pattern, timeout: int = 60) -> list[Entry]:
    host, _, port = pattern.host.rpartition("@")[2].partition(":")
    ftp = ftplib.FTP(timeout=timeout, encoding="latin-1")
    ftp.connect(host, int(port or 21))
    ftp.login()
    raw_of: dict[str, str] = {}  # readable path -> the bytes the server uses for it

    def enter(folder: str) -> str:
        """Changes to the folder and returns the bytes (as Latin-1 text) the server knows it by. A folder
        already listed is known; the pattern's fixed folders are tried as UTF-8 and then as Latin-1."""
        raws = [raw_of[folder]] if folder in raw_of else raw_candidates(folder)
        for raw in raws[:-1]:
            try:
                ftp.cwd(raw or "/")
            except ftplib.error_perm:
                continue
            raw_of[folder] = raw
            return raw
        ftp.cwd(raws[-1] or "/")  # the last candidate: if the server refuses it, the folder is not there
        raw_of[folder] = raws[-1]
        return raws[-1]

    def children(folder: str):
        lines: list[str] = []
        base = enter(folder).rstrip("/")
        ftp.retrlines("LIST", lines.append)
        for line in lines:
            parsed = parse_list_line(line)
            if parsed is None:
                continue
            raw_name, is_folder, size, modified = parsed
            name = _readable(raw_name)
            raw_of[f"{folder.rstrip('/')}/{name}"] = f"{base}/{raw_name}"
            yield name, is_folder, size, modified

    try:
        return [Entry(pattern.url_of(path), size, modified) for path, size, modified in _walk(pattern, children)]
    finally:
        try:
            ftp.quit()
        except Exception:  # noqa: BLE001 (the listing is already done)
            ftp.close()


def list_files(pattern: Pattern, base: Path | None = None) -> list[Entry]:
    """A local folder (or network share): paths relative to `base` (the repository root) when not absolute."""
    from datetime import datetime

    def real(folder: str) -> Path:
        return Path(folder) if pattern.absolute or base is None else base / folder

    def children(folder: str):
        here = real(folder)
        if not here.is_dir():
            return
        for child in sorted(here.iterdir()):
            stat = child.stat()
            modified = datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="minutes")
            yield child.name, child.is_dir(), None if child.is_dir() else stat.st_size, modified

    return [Entry(path, size, modified) for path, size, modified in _walk(pattern, children)]


def _exists(url: str, timeout: int) -> Entry | None:
    """Asks an HTTP server for one address: HEAD, and GET when the server refuses HEAD (nothing is read)."""
    import urllib.error
    import urllib.request
    from urllib.parse import quote

    for method in ("HEAD", "GET"):
        request = urllib.request.Request(quote(url, safe=":/?&=%"), method=method, headers={"User-Agent": "statera"})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as answer:  # noqa: S310 (declared URL)
                size = answer.headers.get("Content-Length")
                return Entry(url, int(size) if size and size.isdigit() else None, answer.headers.get("Last-Modified"))
        except urllib.error.HTTPError as error:
            if method == "HEAD" and error.code in (403, 405, 501):
                continue
            if error.code in (403, 404, 410):
                return None
            raise
    return None


def list_http(pattern: Pattern, periods: list[str], timeout: int = 30) -> list[Entry]:
    """An HTTP server does not list: each expected period is asked for, one address at a time."""
    found = []
    for period in periods:
        for url in dict.fromkeys([pattern.expand(period), pattern.expand(period, plain_month=True)]):
            if (entry := _exists(url, timeout)) is not None:
                found.append(entry)
                break
    return found


def _custom_lister(project: Project, name: str) -> Callable:
    declared = project.config.get("observation", {}).get("listers", {})
    if name in declared:
        return project.hook(declared[name])
    from importlib.metadata import entry_points

    for point in entry_points(group="statera.listers"):
        if point.name == name:
            return point.load()
    raise CoverageError(
        f"lister '{name}' is not declared ([observation.listers] in statera.toml, or a statera.listers entry point)"
    )


def entries(project: Project, unit: Unit, distribution: dict, today: date | None = None) -> Iterator[tuple[Entry, str]]:
    """What the channel has for the distribution right now: each file of its patterns, with its period."""
    cov = of(distribution, unit)
    made = [Pattern(p, project.month_names) for p in patterns(distribution)]
    if lister := distribution.get("lister"):
        listed = [
            e if isinstance(e, Entry) else Entry(**e) for e in _custom_lister(project, lister)(distribution, project)
        ]
        for entry in listed:
            path = split(entry.url)[2]
            for pattern in made:
                if (period := pattern.period_of(path)) is not None:
                    yield entry, period
                    break
        return
    for pattern in made:
        if pattern.scheme == "ftp":
            listed = list_ftp(pattern)
        elif pattern.scheme == "file":
            listed = list_files(pattern, project.root)
        elif pattern.scheme in ("http", "https"):
            if not pattern.listable:
                raise CoverageError(
                    f"'{pattern.text}': an http(s) address cannot be listed; write the pattern without "
                    "{?} or {*}, or declare a lister for the channel"
                )
            listed = list_http(pattern, cov.expected(current_period(pattern.granularity, today)) if cov else [])
        else:
            raise CoverageError(f"'{pattern.text}': no lister for '{pattern.scheme}://' (declare one: `lister`)")
        for entry in listed:
            path = split(entry.url)[2]
            if (period := pattern.period_of(path)) is not None:
                yield entry, period


# ---------------------------------------------------------------------------
# The check: the rule against what is published
# ---------------------------------------------------------------------------


@dataclass
class Observation:
    """What `statera observe` saw of one distribution. Printed, never written to the repository."""

    product: str
    distribution: str
    declared: Coverage | None
    periods: list[str] = field(default_factory=list)
    files: int = 0
    bytes: int = 0
    latest_change: str | None = None  # most recent modification date the channel reports
    problems: list[str] = field(default_factory=list)
    skipped: str | None = None  # why the channel was not looked at
    readers: list[str] = field(default_factory=list)  # known consumers of the distribution

    @property
    def first(self) -> str | None:
        return self.periods[0] if self.periods else None

    @property
    def last(self) -> str | None:
        return self.periods[-1] if self.periods else None


def compare(cov: Coverage, found: list[str]) -> list[str]:
    """Where what is published disagrees with the declared rule. A live series is expected up to the last
    period found: the check does not say how late the next one is (that is the calendar's job)."""
    if not found:
        return ["nothing published matches the declared files"]
    problems = []
    first, last = found[0], found[-1]
    if ordinal(first) < ordinal(cov.start):
        problems.append(f"published since {first}, but the declared start is {cov.start}")
    if cov.end and ordinal(last) > ordinal(cov.end):
        problems.append(f"declared closed at {cov.end}, but {last} is published: the series is live or the end moved")
    missing = [p for p in cov.expected(last) if p not in set(found)]
    if missing:
        shown = ", ".join(missing[:12]) + (f" and {len(missing) - 12} more" if len(missing) > 12 else "")
        problems.append(f"{len(missing)} period(s) not published: {shown} (declare them in coverage.gaps if permanent)")
    if cov.end and ordinal(last) < ordinal(cov.end) and cov.end not in missing:
        problems.append(f"declared up to {cov.end}, but the last period published is {last}")
    published_gaps = [g for g in cov.gaps if g in set(found)]
    if published_gaps:
        problems.append(f"declared as gaps but published: {', '.join(published_gaps)}")
    return problems


def observe_distribution(project: Project, unit: Unit, distribution: dict, today: date | None = None) -> Observation:
    name = distribution.get("id") or distribution.get("title", "")
    cov = of(distribution, unit)
    result = Observation(unit.name, name, cov)
    if not patterns(distribution):
        result.skipped = "no `files` pattern declared: nothing to list"
        return result
    if problems := declaration_problems(distribution, unit):
        result.problems = problems
        return result
    try:
        seen = list(entries(project, unit, distribution, today))
    except CoverageError as error:
        result.problems = [str(error)]
        return result
    except ftplib.error_perm as error:  # the server answered: the declared folder is not there
        result.problems = [f"the channel refused the declared files: {error}"]
        return result
    except (OSError, EOFError, ftplib.Error) as error:  # the network or the server, not the declaration
        result.skipped = f"the channel could not be listed: {error}"
        return result
    kind = granularity(cov.start)
    periods = {period for _, period in seen}
    strangers = sorted(p for p in periods if granularity(p) != kind)
    if strangers:
        result.problems.append(f"files dated by another kind of period than the coverage ({strangers[0]}…)")
    result.periods = sorted((p for p in periods if granularity(p) == kind), key=ordinal)
    result.files = len(seen)
    result.bytes = sum(e.bytes or 0 for e, _ in seen)
    dates = sorted(str(e.modified) for e, _ in seen if e.modified and re.match(r"\d{4}-\d\d-\d\d", str(e.modified)))
    result.latest_change = dates[-1][:10] if dates else None
    result.problems += compare(cov, result.periods)
    return result


def observe(project: Project, product: str | None = None, distribution: str | None = None,
            today: date | None = None) -> list[Observation]:  # fmt: skip
    """Checks the declared coverage of the distributions against their channels (`statera observe`)."""
    results = []
    for unit in project.products():
        if unit.internal or (product and unit.name != product):
            continue
        for d in access.declared_distributions(unit):
            if distribution and distribution not in (d.get("id"), d.get("title")):
                continue
            if d.get("coverage") or d.get("files"):
                results.append(observe_distribution(project, unit, d, today))
                results[-1].readers = access.readers(unit, d.get("id"))
    return results


def _size(n: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return f"{n:.0f} {unit}" if unit == "B" else f"{n:.1f} {unit}"
        n /= 1024
    return ""


def report(results: list[Observation]) -> str:
    lines = []
    for r in results:
        rule = r.declared.text() if r.declared else "no coverage declared"
        lines.append(f"{r.product} / {r.distribution}")
        lines.append(f"    declared   {rule}")
        if r.skipped:
            lines.append(f"    skipped    {r.skipped}")
        elif r.periods:
            change = f", latest change {r.latest_change}" if r.latest_change else ""
            lines.append(
                f"    published  {r.first} to {r.last}: {len(r.periods)} periods, {r.files} files, "
                f"{_size(r.bytes)}{change}"
            )
        lines += [f"    DISAGREES  {p}" for p in r.problems]
        if r.problems and r.readers:
            lines.append(f"    read by    {', '.join(r.readers)}")
        if not r.problems and not r.skipped:
            lines.append("    ok         what is published follows the declared rule")
    checked = [r for r in results if not r.skipped]
    failed = sum(bool(r.problems) for r in results)
    lines.append("")
    lines.append(
        f"{len(checked)} distribution(s) checked, {failed} disagreeing with the declaration, "
        f"{len(results) - len(checked)} skipped."
    )
    return "\n".join(lines)
