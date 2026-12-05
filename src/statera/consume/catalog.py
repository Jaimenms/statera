"""Library for querying all medallion layers, for those who analyze the data.

    from statera.consume import catalog

    cat = catalog.open()
    cat.search(theme="formal-employment", layer="gold")   # discovery along the call's axes
    print(cat.describe("gold.balance_by_uf_monthly"))     # purpose, columns, limitations, classification

    t = cat.table("gold.balance_by_uf_monthly")           # CURRENT mode: Ibis table (lazy)
    t.filter(t.period >= "2026-01").group_by("region").agg(balance=t.balance.sum()).to_pandas()

    cat.table("bronze.source_events", cut_date="2026-07-20")   # CUT-OFF DATE mode
    ed = cat.edition("employment", "2026-06")                    # PUBLISHED EDITION mode
    ed.table("balance-by-uf"); ed.provenance                     # hash checked

    cat.metric("balance", by=["region"], period="2026-06")
    cat.query("balance-series-by-uf", uf="SP", period_start="2026-01", period_end="2026-06")

    cat.files("microdata.flows")                           # PUBLISHED FILES mode: what the channel holds
    cat.table("microdata.flows", period="2024-01")         # fetched from the channel, the contract's columns
    cat.sheet("tables.flows_by_region", period="2026-10")  # a presentation table: the tab as published

Where the data is read from (statera.consume.connection): the shared engine the data team declares in
statera.toml ([consumption] engine) or STATERA_ENGINE, else the local engine built by `statera run`;
`catalog.open(engine="local")` forces the local one. Published editions are read from the local
publication folder or, when it is not here, from the publication storage of the series (`files_url` in
series.yaml), with the hash checked either way.

A table published OUTSIDE the process (`externalProduction`, `manualProduction`) is in no engine: it is a
file in a channel (FTP, HTTP, a shared drive), one or several per period. `cat.table(name, period=…)`
fetches the files of the distribution that carries the table into a local cache, opens them (archives
included) and returns the same lazy Ibis table, with the contract's columns and types whatever each
period's file calls them (statera.consume.files).

Ibis translates the same code into the SQL of other engines (PostgreSQL, Trino, Spark): the analysis
written in the notebook with DuckDB runs on the server without rewriting. The contract's classification is
SHOWN and raises a warning, but the real protection belongs to the engine (permissions generated from the
contracts): the library is a convenience, not a security boundary.
"""

from __future__ import annotations

import fnmatch
import hashlib
import io
import json
import warnings
from dataclasses import dataclass, field
from pathlib import Path

import ibis
import pandas as pd

from statera import classification, contracts, presentation
from statera.consume import connection, metrics, queries
from statera.consume import files as _files
from statera.disseminate import registry
from statera.project import Project, current


class ClassificationWarning(UserWarning):
    """The table read is not for broad sharing: be careful with what leaves the organization."""


class ContractWarning(UserWarning):
    """A published file does not look like what its contract says for that period."""


class AccessDenied(PermissionError):
    """The given role has no authorization within its validity period to read the internal product."""


class CutNotAvailable(LookupError):
    """The engine does not keep the table at that cut-off date."""


@dataclass
class Description:
    table: str
    urn: str
    unit: str
    layer: str
    purpose: str
    usage: str
    limitations: str
    classification: str
    columns: list[dict] = field(default_factory=list)
    reading: str = ""  # the line of code that reads it
    layouts: list[str] = field(default_factory=list)  # how each period's published file is read

    def __str__(self) -> str:
        lines = [
            f"{self.table}  ({self.urn})",
            f"  unit: {self.unit} · layer: {self.layer} · classification: {self.classification}",
            f"  purpose: {self.purpose}",
            f"  usage: {self.usage}",
            f"  limitations: {self.limitations}",
            *([f"  read with: {self.reading}"] if self.reading else []),
            *(f"  file {text}" for text in self.layouts),
            "  columns:",
        ]
        lines += [
            f"    - {c['name']:<28} {c['type']:<10} {c['sharing']:<11}{' personal' if c['personal'] else ''}"
            f"  {c['description']}"
            for c in self.columns
        ]
        return "\n".join(lines)


@dataclass
class PublishedEdition:
    product: str
    period: str
    datapackage: dict
    folder: Path
    period_column: str = "period"
    files_url: str | None = None  # publication storage of the edition's files, when they are not local
    project: Project | None = None  # whose readers open the publication storage

    @property
    def provenance(self) -> dict:
        x = self.datapackage["x-statera"]
        return {
            "product": x["product"],
            "period": x["period"],
            "cut_date": x["cutDate"],
            "version": self.datapackage["version"],
            "run": x.get("run"),
            "code_version": x.get("codeVersion"),
            "corrects": (x.get("corrects") or {}).get("version"),
            # cut of each internal product read: {product: run that released the cut}
            "cuts": {name: c["run"] for name, c in (x.get("cuts") or {}).items()},
        }

    def ports(self) -> list[str]:
        return [r["name"] for r in self.datapackage["resources"] if r["format"] == "csv"]

    def table(self, port: str) -> ibis.Table:
        """The file exactly as it was published; the Data Package hash is checked."""
        resource = next((r for r in self.datapackage["resources"] if r["name"] == port), None)
        if resource is None:
            raise KeyError(f"port '{port}' is not in the edition; available: {self.ports()}")
        where, content = self._read(resource["path"])
        actual = "sha256:" + hashlib.sha256(content).hexdigest()
        if actual != resource["hash"]:
            raise ValueError(
                f"{where}: hash differs from the recorded one ({resource['hash']}); file changed after publication"
            )
        return ibis.memtable(pd.read_csv(io.BytesIO(content), dtype={self.period_column: str}))

    def _read(self, path: str) -> tuple[str, bytes]:
        """The published file: local (production folder) or from the publication storage."""
        local = self.folder / path
        if local.exists():
            return str(local), local.read_bytes()
        if not self.files_url:
            raise FileNotFoundError(
                f"the files of {self.product} {self.period} are not here ({local}) and the series declares no "
                f"publication storage (files_url in {self.product}/series.yaml)"
            )
        base = self.files_url.format(product=self.product, period=self.period)
        url = base.rstrip("/") + "/" + path
        return url, connection.read_bytes(url, self.project or current())


class Catalog:
    def __init__(self, project: Project, role: str | None = None, engine: str | None = None):
        self.project = project
        self.role = role
        self.engine = engine
        self._contracts = {contracts.physical_table(c): (path, c) for path, c in contracts.all_(project).values()}
        self._con = None
        self._files_con = None  # an engine of its own, in memory, for what is read from published files
        self._listings: dict[tuple, list[_files.PublishedFile]] = {}
        self._views = 0

    @property
    def _cut_column(self) -> str:
        return self.project.conventions["cut_date_column"]

    @property
    def con(self):
        if self._con is None:
            self._con = connection.connect(self.project, self.engine)
        return self._con

    @property
    def source(self) -> str:
        """Which engine this catalog reads (credentials hidden)."""
        return connection.describe(self.project, self.engine)

    # --- discovery ----------------------------------------------------------------------------
    def search(
        self, theme: str | None = None, layer: str | None = None, product: str | None = None, text: str | None = None
    ) -> pd.DataFrame:
        """Catalog tables, filtered by theme, layer, product or text (in the name and in the purpose)."""
        themes = {p.name: (p.read("product.odps.yaml") or {}) for p in self.project.products()}
        themes = {
            n: {c["property"]: c["value"] for c in o.get("customProperties", [])}.get("theme")
            for n, o in themes.items()
        }
        lines = []
        for table, (path, c) in sorted(self._contracts.items()):
            unit = self.project.unit_of(path)
            line = {
                "table": table,
                "layer": contracts.layer(c),
                "unit": unit.name if unit else "",
                "theme": themes.get(unit.name) if unit else None,
                "classification": classification.summary(classification.of_table(c)),
                "purpose": " ".join(c["description"]["purpose"].split()),
            }
            if layer and line["layer"] != layer:
                continue
            if product and line["unit"] != product:
                continue
            if theme and line["theme"] != theme:
                continue
            if text and text.lower() not in (table + line["purpose"]).lower():
                continue
            lines.append(line)
        return pd.DataFrame(lines)

    def _contract(self, table: str) -> dict:
        if table not in self._contracts:
            raise KeyError(f"'{table}' has no contract in the catalog; tables: {sorted(self._contracts)}")
        return self._contracts[table][1]

    def _urn(self, table: str) -> str | None:
        """The table's identifier in the namespace, derived from the unit that holds its contract."""
        path, contract = self._contracts[table]
        unit = self.project.unit_of(path)
        return contracts.urn(unit, contract) if unit else None

    def describe(self, name: str) -> Description:
        table = name
        c = self._contract(table)
        unit = self.project.unit_of(self._contracts[table][0])
        columns = [
            {
                "name": p["name"],
                "type": p.get("logicalType", ""),
                "sharing": p.get("classification", ""),
                "personal": bool(classification.personal_column(p)),
                "description": p.get("description", ""),
                "categories": contracts.categories(p),
                "periods": contracts.periods_text(p),
            }
            for p in c["schema"][0]["properties"]
        ]
        return Description(
            table=table,
            urn=contracts.urn(unit, c) if unit else "",
            unit=unit.name if unit else "",
            layer=contracts.layer(c) or "",
            purpose=" ".join(c["description"]["purpose"].split()),
            usage=" ".join(c["description"].get("usage", "").split()),
            limitations=" ".join(c["description"].get("limitations", "").split()),
            classification=classification.summary(classification.of_table(c)),
            columns=columns,
            reading=self.reading(table)["call"],
            layouts=[
                (f"{s['from']} to {s['to']}" if s.get("to") else f"since {s['from']}")
                + ": "
                + (contracts.reading_text({k: s[k] for k in contracts.READING_FIELDS if k in s}) or s.get("format", ""))
                for s in contracts.layouts(c)
            ],
        )

    def notes(self, name: str) -> list[str]:
        """What to mind when reading the table, from what its contract declares: what a row is, how its
        period and cut-off date columns are read, and its cuts. The copilot's cards and the catalog page
        show the same notes."""
        c = self._contract(name)
        columns = [p["name"] for p in c["schema"][0]["properties"]]
        conventions, notes = self.project.conventions, []
        if grain := c["schema"][0].get("dataGranularityDescription"):
            notes.append(f"grain: {' '.join(str(grain).split())}.")
        if (reading := self.reading(name))["mode"] != "engine":
            notes.append(reading["note"])
        if in_spreadsheet := presentation.note(c):
            notes.append(in_spreadsheet)
        if classification.of_table(c).get("nature") == "aggregated":
            notes.append(
                "aggregated: a row is a group, not an individual; add up its measures (sum), count(*) counts groups."
            )
        if conventions["period_column"] in columns:
            column = conventions["period_column"]
            notes.append(f"`{column}` is the reference period, text YYYY-MM (a whole year: {column} like '2026-%').")
        if conventions["cut_date_column"] in columns:
            notes.append(f"`{conventions['cut_date_column']}` is when the data was cut off, not a period to filter by.")
        if contracts.custom_property_of(c, "partitionedBy"):
            notes.append(
                f"One partition per cut: read ONE cut ({conventions['cut_date_column']} = (select "
                f"max({conventions['cut_date_column']}) from {name})), never add up across cuts."
            )
        return notes

    # --- reading --------------------------------------------------------------------------------
    def _caution(self, table: str, c: dict) -> str | None:
        dims = classification.of_table(c)
        if dims.get("sharing") != "broad" or dims.get("nature") in ("personal", "sensitive-personal"):
            return (
                f"{table} is {classification.summary(dims)}: internal use, under the contract's rules; "
                "aggregate and apply disclosure control before sharing any result."
            )
        return None

    def _warn(self, table: str, c: dict) -> None:
        if caution := self._caution(table, c):
            warnings.warn(caution, ClassificationWarning, stacklevel=3)

    def check_access(self, name: str) -> str | None:
        """What `table` checks before reading, for someone who writes their own SQL (`sql`): the table has a
        contract and the role may read it (else KeyError, AccessDenied). Returns the classification
        caution, when the table is not for broad sharing."""
        c = self._contract(name)
        self._authorize(name)
        return self._caution(name, c)

    def _authorize(self, table: str) -> None:
        """With a role (someone outside the owner team), reading an internal product requires a valid authorization."""
        if not self.role:
            return
        from statera import ports

        owner = self.project.unit_of(self._contracts[table][0])
        if owner is None or not owner.internal:
            return
        if not ports.current_authorization(owner, self.role):
            raise AccessDenied(
                f"role '{self.role}' has no valid authorization to read {table} (internal product "
                f"{owner.name}). Use a cataloged query or request authorization, with purpose and term, "
                "in the product's authorizedConsumers."
            )

    def cuts(self, name: str) -> list[str]:
        """RELEASED cuts of the table (manifests of the owner internal product), from oldest to newest."""
        table = name
        from statera.collect import released_cuts

        owner = self.project.unit_of(self._contracts[table][0])
        return released_cuts(owner) if owner and owner.internal else []

    def table(
        self,
        name: str,
        cut_date: str | None = None,
        *,
        period=None,
        periods: tuple[str, str] | None = None,
        distribution: str | None = None,
        file: str | None = None,
        raw: bool = False,
        origin: bool = False,
        max_mb: float | None = _files.DEFAULT_LIMIT_MB,
        refresh: bool = False,
    ) -> ibis.Table:
        """Ibis table (lazy).

        A table of the process is read from the engine. Without cut_date: the current data (in a per-cut
        table, the last RELEASED cut). With cut_date: bronze rebuilt at that cut, or that cut's partition.

        A table published outside the process is read from its PUBLISHED FILES: those of `period` (one, a
        list, or the range `periods=(first, last)`; a year asks for every file dated inside it) are fetched
        from the channel of the distribution that carries the table, kept in the local cache and opened as
        the contract's layout says that period's file is read. The result has the contract's columns, with
        its types, whatever each period's file calls them: a column the period does not have is NULL.

        `distribution` chooses among several that publish the period (without it, the first declared is
        read and a warning names the others); `file` keeps the files whose name matches (`*NORTE*`);
        `raw=True` gives the files as they are (their own headers, everything text); `origin=True` adds
        `_period` and `_file`; `max_mb` (None: no limit) refuses to fetch more than that; `refresh=True`
        fetches again."""
        table = name
        c = self._contract(table)
        self._authorize(table)
        self._warn(table, c)
        outside = contracts.outside_production(c)
        if outside or period is not None or periods is not None:
            if not outside:
                raise _files.FilesError(
                    f"{table} is produced by the process: it is read from the engine (cat.table(name)), and what "
                    "was published, from its editions (cat.edition(product, period))"
                )
            if cut_date:
                raise _files.FilesError(f"{table} is read from published files: it has periods, not cut-off dates")
            return self._published_table(table, c, period, periods, distribution, file, raw, origin, max_mb, refresh)
        schema, name = table.split(".")
        if cut_date and contracts.layer(c) == "bronze":
            return self._bronze(table, c, name, cut_date)
        t = self.con.table(name, database=schema)
        partition = contracts.custom_property_of(c, "partitionedBy")
        if partition and not cut_date:
            released = self.cuts(table)
            if not released and not connection.is_local(self.project, self.engine):
                raise CutNotAvailable(
                    f"{table} is partitioned by cut, and the released cuts are recorded where the data is "
                    f"produced, not here: give cut_date (cuts in the engine: {_cut_dates(t, self._cut_column)})"
                )
            if not released:
                raise CutNotAvailable(f"{table}: no cut released yet")
            cut_date = released[-1]
        if cut_date:
            if self._cut_column not in t.columns:
                raise CutNotAvailable(f"{table} does not record a cut-off date")
            released = self.cuts(table)
            if partition and released and cut_date not in released:
                # partition computed but not released (e.g. blocked in validation): not read
                raise CutNotAvailable(f"{table}: cut {cut_date} was not released (released: {released})")
            filtered = t.filter(t[self._cut_column] == ibis.literal(cut_date).cast("date"))
            if filtered.count().execute() == 0:
                available = self.cuts(table) or _cut_dates(t, self._cut_column)
                raise CutNotAvailable(
                    f"{table} at cut {cut_date} is not available (cuts: {available}). Dissemination "
                    "tables keep only the latest processing; for the published figure, use cat.edition(...)."
                )
            return filtered
        return t

    def _bronze(self, table: str, contract: dict, name: str, cut_date: str) -> ibis.Table:
        """Bronze at the cut: batches up to the manifest's and reception up to the date. Without a manifest,
        rebuilds by reception date (with a warning: a late batch could change the result)."""
        from statera.collect import extraction, read_cut

        source = next(f for f in extraction.sources(self.project) if f.table == name)
        manifest = read_cut(source.product, cut_date)
        max_batch = ((manifest or {}).get("sources") or {}).get(name, {}).get("batch")
        if max_batch is None:
            warnings.warn(f"{table}: cut {cut_date} was not marked; rebuilt by reception date only",
                          ClassificationWarning, stacklevel=3)  # fmt: skip
        files = [
            str(source.batch_file(m["batch"])) for m in source.batches() if max_batch is None or m["batch"] <= max_batch
        ]
        if not files:
            raise CutNotAvailable(f"{table}: no batch extracted up to {cut_date}")
        t = self.con.read_parquet(files, table_name=f"{name}_{cut_date.replace('-', '')}", hive_partitioning=False)
        return t.filter(t[source.received_at_column].cast("date") <= ibis.literal(cut_date).cast("date"))

    def provenance(self, name: str) -> dict:
        table = name
        c = self._contract(table)
        t = self.con.table(table.split(".")[1], database=table.split(".")[0])
        col = self._cut_column
        cuts = self.cuts(table) or (_cut_dates(t, col) if col in t.columns else [])
        return {
            "table": table,
            "urn": self._urn(table),
            "contract": c["id"],
            "contract_version": c["version"],
            "cut_dates": cuts,
            "engine": self.project.data_namespace,
            "source": self.source,
        }

    def edition(self, product: str, period: str) -> PublishedEdition:
        unit = self.project.product(product)
        path = registry.edition_path(unit, period)
        if not path.exists():
            raise LookupError(f"{product} {period} was not published (no record at {path})")
        return PublishedEdition(
            product,
            period,
            json.loads(path.read_text(encoding="utf-8")),
            unit.data("editions") / period,
            self.project.conventions["period_column"],
            registry.series_config(unit).get("files_url") if registry.series_file(unit).exists() else None,
            self.project,
        )

    def editions(self, product: str) -> pd.DataFrame:
        path = registry.index_path(self.project.product(product))
        return pd.read_csv(path, dtype=str) if path.exists() else pd.DataFrame()

    # --- published files --------------------------------------------------------------------------
    @property
    def files_con(self):
        if self._files_con is None:
            self._files_con = ibis.duckdb.connect()
        return self._files_con

    def _port(self, table: str) -> tuple:
        """(the unit that owns the table, the name of its output port)."""
        from statera import ports

        path, c = self._contracts[table]
        unit = self.project.unit_of(path)
        port = next((p["name"] for p in ports.output_ports(unit) if p.get("contractId") == c["id"]), None)
        return unit, port

    def _carriers(self, table: str, distribution: str | None = None) -> tuple:
        """(unit, the distributions that carry the table and say where their files are)."""
        from statera import access

        self._contract(table)
        unit, port = self._port(table)
        found = _files.carriers(unit, port) if port else []
        if distribution:
            found = [d for d in found if distribution in (d.get("id"), d.get("title"))]
        if not found:
            carry = [d.get("id") for d in access.declared_distributions(unit) if port in _files.carried(d)]
            if distribution and distribution not in carry:
                why = f"distribution '{distribution}' does not carry it (those that do: {carry})"
            elif carry:
                why = f"the distributions that carry it ({carry}) do not say where their files are (`files`)"
            else:
                why = "no distribution of the product lists it in `ports`"
            raise _files.NotPublishedAsFiles(f"{table} cannot be read from published files: {why}")
        return unit, found

    def _published(self, unit, distribution: dict, period, periods, file: str | None) -> list[_files.PublishedFile]:
        wanted = _files.periods_of(period, periods)
        key = (unit.name, distribution.get("id") or distribution.get("title"), tuple(wanted or ()), file)
        if key not in self._listings:
            self._listings[key] = _files.published(self.project, unit, distribution, period, periods, file)
        return self._listings[key]

    def published(
        self,
        name: str | None = None,
        *,
        product: str | None = None,
        distribution: str | None = None,
        period=None,
        periods: tuple[str, str] | None = None,
        file: str | None = None,
    ) -> list[_files.PublishedFile]:
        """The files a channel holds right now, without fetching any: those of a table (`name`), or of a
        distribution of a product (`product`, `distribution`), whatever it carries: a release's own
        spreadsheets and documents are files too. Each one can be fetched (`.fetch()`, a local path) and,
        when it is tabular, opened as published (`.read()`)."""
        if name is not None:
            unit, found = self._carriers(name, distribution)
        elif product is not None:
            from statera import access

            unit = self.project.product(product)
            declared = access.declared_distributions(unit)
            found = [_files.distribution_of(unit, distribution)] if distribution else [
                d for d in declared if _files.readable(d)
            ]  # fmt: skip
        else:
            raise TypeError("say what to list: a table (name) or a product (product=, and its distribution=)")
        listed: list[_files.PublishedFile] = []
        for d in found:
            fixed = not _files.coverage.patterns(d)
            if fixed and (period is not None or periods is not None) and len(found) > 1:
                continue  # not published by period: it answers no particular period
            listed += self._published(unit, d, period, periods, file)
        return listed

    def files(self, name: str | None = None, **where) -> pd.DataFrame:
        """What `published` lists, as a table: product, distribution, period, file, bytes, modified, url."""
        return _files.frame(self.published(name, **where))

    def _selection(self, table, period, periods, distribution, file, max_mb) -> list[_files.PublishedFile]:
        """The files of one distribution that answer a read of the table."""
        unit, carriers = self._carriers(table, distribution)
        wanted = _files.periods_of(period, periods)
        dated = [d for d in carriers if _files.coverage.patterns(d)]
        if wanted is None and dated and len(dated) == len(carriers):
            ids = [d.get("id") for d in carriers]
            raise _files.FilesError(
                f"{table} is published one period at a time ({ids}): say which, cat.table(name, period=…); "
                "cat.files(name) lists what the channel holds"
            )
        # the first declared distribution that has files for what was asked is the one read
        usable = [d for d in carriers if bool(_files.coverage.patterns(d)) == (wanted is not None)]
        found, chosen = [], None
        for d in usable:
            found = self._published(unit, d, period, periods, file)
            if found:
                chosen = d
                break
        if not found:
            asked = f" for {wanted}" if wanted else ""
            raise _files.FilesError(
                f"{table}: the channel has no file{asked}{f' named like {file!r}' if file else ''}; "
                "cat.files(name) lists what it holds"
            )
        others = [
            d.get("id")
            for d in usable
            if d is not chosen and (wanted is None or any(_files.covers(d, unit, p) for p in wanted))
        ]
        if others and not distribution:
            warnings.warn(
                f"{table}: read from the distribution '{chosen.get('id')}' ({chosen.get('title', '')}); "
                f"{others} also publish it: they are other files of the same table, chosen with `distribution`",
                _files.DistributionChoice,
                stacklevel=4,
            )
        _files.check_size(found, max_mb, table)
        return found

    def _published_table(
        self, table, contract, period, periods, distribution, file, raw, origin, max_mb, refresh
    ) -> ibis.Table:
        if presentation.of(contract) and not raw:
            raise _files.FilesError(
                f"{table} is a presentation table: its contract describes the logical table, and the published "
                "file holds a tab laid out to be read by people. Read the tab as published with "
                "cat.sheet(name, period=…)"
            )
        found = self._selection(table, period, periods, distribution, file, max_mb)
        con = self.files_con.con
        selects, unread = [], []
        for item in found:
            columns = None if raw else contracts.headers_at(contract, item.period)
            reading = contracts.reading_at(contract, item.period)  # how the layout says the file is read
            members = [m for m in item.members(refresh) if _files.tabular(m)]
            if inner := reading.get("innerPath"):
                members = [m for m in members if fnmatch.fnmatch(m.name.lower(), str(inner).lower())]
            if not members:
                unread.append(item.name)
            for member in members:
                unnamed = contracts.columns_at(contract, item.period) if item.period else None
                source = _files.source_sql(member, con, reading=reading, names=unnamed)
                label = item.name if member.name == item.name else f"{item.name}/{member.name}"
                written = _files.header_of(member, reading)
                sql, strangers = _files.select_sql(
                    source, columns, con, (item.period, label) if origin else None, reading, written
                )
                selects.append(sql)
                if strangers:
                    warnings.warn(
                        f"{table}: {label} has columns the contract does not describe for {item.period}: "
                        f"{strangers} (kept, as published, after the contract's)",
                        ContractWarning,
                        stacklevel=3,
                    )
        if not selects:
            raise _files.NotTabular(
                f"{table}: none of the files fetched holds a table ({unread}); cat.published(name, …) gives "
                "their local paths"
            )
        self._views += 1
        view = f"{table.replace('.', '__')}__{self._views}"
        con.execute(f'create or replace temp view "{view}" as ' + " union all by name ".join(selects))
        return self.files_con.table(view)

    def sheet(
        self,
        name: str,
        period=None,
        *,
        tab: str | int | None = None,
        distribution: str | None = None,
        file: str | None = None,
        member: str | None = None,
        max_mb: float | None = _files.DEFAULT_LIMIT_MB,
        refresh: bool = False,
    ) -> pd.DataFrame | dict[str, pd.DataFrame]:
        """The tab of the published workbook that holds a table, exactly as published: every cell, no
        header guessed, as a DataFrame. For a presentation table the tab is the one its contract names
        (`customProperties.presentation`, where `{yyyy}`, `{mm}` and `{month}` stand for the period of the
        file); `tab` says another (a name, or a position from 0), and `tab="*"` gives every tab of the
        workbook, `{name: DataFrame}`. A table that the workbook spreads over several tabs names them all in
        its contract, and comes the same way, `{name: DataFrame}`, with the tabs this period's file has. The contract
        describes the LOGICAL table; turning the tab into it is the reader's work, and the contract's
        `limitations` say what to mind."""
        c = self._contract(name)
        self._authorize(name)
        self._warn(name, c)
        found = self._selection(name, period, None, distribution, file, max_mb)
        if len(found) != 1:
            listing = [f"{f.period} {f.name}" for f in found]
            raise _files.FilesError(f"{name}: {len(found)} files answer that ({listing}): say which with `file`")
        found[0].fetch(refresh)
        book = found[0].member(member, kinds=("workbook",))
        if _files.kind(book) != "workbook":
            raise _files.NotTabular(f"{name}: {book.name} is not a workbook; cat.published(name, …) gives its path")
        names = _files.tabs(book)
        declared = (presentation.of(c) or {}).get("tab")

        def at_period(text: str) -> str:  # a tab named after the period: "Flows - {yyyy}"
            if not found[0].period:
                return text
            pattern = _files.coverage.Pattern("x/{yyyy}", self.project.month_names)
            pattern.text = text
            return pattern.expand(found[0].period)

        by_plain = {_files.plain_name(n): n for n in names}
        if tab is None and isinstance(declared, list) and len(declared) > 1:
            # a table the workbook spreads over several tabs: the ones this period's workbook has
            wanted_tabs = [at_period(t) for t in declared]
            there = {w: w if w in names else by_plain.get(_files.plain_name(w)) for w in wanted_tabs}
            missing = [w for w, real in there.items() if real is None]
            if len(missing) == len(wanted_tabs):
                raise _files.FilesError(
                    f"{name}: the workbook {book.name} has none of the tabs the contract names ({wanted_tabs}); "
                    f'say which with `tab` (a name, a position, or "*" for all of them; tabs: {names})'
                )
            if missing:
                warnings.warn(
                    f"{name}: the workbook {book.name} has no tab {missing} (the contract names them; tabs: {names})",
                    ContractWarning,
                    stacklevel=2,
                )
            return {real: _files.read(book, sheet=real) for real in there.values() if real is not None}
        if isinstance(declared, list):
            declared = declared[0] if declared else None
        if isinstance(declared, str):
            declared = at_period(declared)
        wanted = tab if tab is not None else declared if declared is not None else 0
        if wanted == "*":
            return _files.read(book)
        if isinstance(wanted, int):
            chosen = wanted
        else:
            chosen = wanted if wanted in names else by_plain.get(_files.plain_name(wanted))
            if chosen is None:
                raise _files.FilesError(
                    f"{name}: the workbook {book.name} has no tab '{wanted}'; say which with `tab` (a name, a "
                    f'position, or "*" for all of them; tabs: {names})'
                )
        return _files.read(book, sheet=chosen)

    def reading(self, name: str) -> dict:
        """How the table is read: from the `engine`, from published `files`, as a `sheet` of a published
        workbook, or `nowhere` (published outside the process, with no distribution that says where the
        files are). With the distributions that carry it and the line of code that reads it."""
        from statera import access, coverage

        c = self._contract(name)
        if not contracts.outside_production(c):
            return {"mode": "engine", "distributions": [], "call": f'cat.table("{name}")', "note": ""}
        unit, port = self._port(name)
        carriers = _files.carriers(unit, port) if (unit and port) else []
        if not carriers:
            declared = access.declared_distributions(unit) if unit else []
            carry = [d.get("id") for d in declared if port in _files.carried(d)]
            note = (
                "published outside the process and not readable from here: "
                + (f"its distributions ({', '.join(map(str, carry))}) do not say where their files are" if carry
                   else "no distribution lists it")
                + "."
            )  # fmt: skip
            return {"mode": "nowhere", "distributions": carry, "call": "", "note": note}
        first = carriers[0]
        dated = bool(coverage.patterns(first))
        cov = coverage.of(first, unit)
        example = f', period="{cov.end or cov.start}"' if (dated and cov) else ', period="…"' if dated else ""
        mode = "sheet" if presentation.of(c) else "files"
        call = f'cat.{"sheet" if mode == "sheet" else "table"}("{name}"{example})'
        ids = ", ".join(f"{d.get('id')} ({d.get('channel', 'channel not declared')})" for d in carriers)
        note = f"read from published files, not from an engine: {call} fetches them from {ids}" + (
            "; it returns the tab as published, not the logical table." if mode == "sheet" else "."
        )
        return {"mode": mode, "distributions": [d.get("id") for d in carriers], "call": call, "note": note}

    # --- metrics, queries and SQL ----------------------------------------------------------------
    def metrics(self) -> pd.DataFrame:
        return pd.DataFrame(
            [
                {"metric": n, "label": m["label"], "type": m["type"], "description": m["description"]}
                for n, m in metrics.definitions(self.project).items()
            ]
        )

    def metric(
        self,
        name: str,
        by: list[str] | None = None,
        period: str | None = None,
        periods: tuple[str, str] | None = None,
        filters: dict | None = None,
    ) -> pd.DataFrame:
        """Official metric (metrics.yaml): grouped by `by`, for one period or a range (`periods`)."""
        return metrics.compute(name, by, period, periods, filters, self.project, self.engine)

    def queries(self) -> pd.DataFrame:
        return pd.DataFrame(
            [
                {
                    "id": c.id,
                    "title": c.title,
                    **{e: c.meta.get(e) for e in ("theme", "product", "frequency", "purpose", "status")},
                }
                for c in queries.load(self.project)
            ]
        )

    def query(self, query_id: str, **params) -> pd.DataFrame:
        """Runs a cataloged query; the parameters are those declared in its query.yaml."""
        return queries.run(query_id, params, project=self.project, engine=self.engine)

    def sql(self, text: str) -> pd.DataFrame:
        """Raw SQL on the engine (read-only)."""
        return connection.run_sql(self.con, text)

    def close(self) -> None:
        if self._con is not None:
            self._con.disconnect()
            self._con = None
        if self._files_con is not None:
            self._files_con.disconnect()
            self._files_con = None


def _cut_dates(t: ibis.Table, column: str) -> list[str]:
    return sorted(t.select(d=t[column].cast("string")).distinct().to_pandas()["d"].tolist())


def open(project: Project | None = None, role: str | None = None, engine: str | None = None) -> Catalog:
    """Opens the catalog. `role` (or STATERA_ROLE) identifies someone outside the team that owns the
    internal products: reading them then requires a valid authorization. In production, the reader is
    identified by their engine login, and the engine's permissions (generated grants) are the real boundary.
    `engine`: where to read the data (statera.consume.connection); by default, the shared engine declared
    in statera.toml, else the local one. The connection opens on the first read."""
    import os

    return Catalog(project or current(), role or os.environ.get("STATERA_ROLE") or None, engine)
