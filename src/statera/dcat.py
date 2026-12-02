"""The catalog in DCAT 3, as JSON-LD: what the repository publishes, in the words a data portal harvests.

`statera docs` writes `docs/catalog.jsonld`, built by the loaders the commands use (the descriptors, the
series, the editions register). It holds only what is **public**:

    the repository                          dcat:Catalog
    a product with `visibility: public`     dcat:Dataset; with a series (`series.yaml`), dcat:DatasetSeries
    a registered edition of a series        dcat:Dataset, `dcat:inSeries` the product, one dcat:Distribution per
                                            file of its Data Package (size, hash, where it is downloaded from)
    a declared distribution (04)            dcat:Distribution of the product
    a query application                     dcat:DataService that serves the product
    a dashboard or a chart                  foaf:page of the product

Internal products, reference tables and the distributions that carry a table that is not `sharing: broad`
are left out. Every `@id` is a URN made from the product's own (`urn:statera:<urn>…`) and nothing says
"now", so two runs over the same repository write the same file.

How each key of a distribution reads in DCAT is specified in 04 ("Declared distributions").
"""

from __future__ import annotations

import calendar
import json
import re
from pathlib import Path
from urllib.parse import quote

from statera import access, contracts, coverage, ports
from statera.disseminate import registry
from statera.project import Project, Unit, current

FILE = "catalog.jsonld"

CONTEXT = {
    "dcat": "http://www.w3.org/ns/dcat#",
    "dct": "http://purl.org/dc/terms/",
    "foaf": "http://xmlns.com/foaf/0.1/",
    "vcard": "http://www.w3.org/2006/vcard/ns#",
    "spdx": "http://spdx.org/rdf/terms#",
    "xsd": "http://www.w3.org/2001/XMLSchema#",
}

# The controlled vocabularies of the Publications Office of the EU, which DCAT-AP profiles use
_FREQUENCY = "http://publications.europa.eu/resource/authority/frequency/"
FREQUENCIES = {
    "monthly": "MONTHLY",
    "quarterly": "QUARTERLY",
    "semiannual": "ANNUAL_2",
    "annual": "ANNUAL",
    "biweekly": "BIWEEKLY",
}  # on-demand: no periodicity to state
_ACCESS = "http://publications.europa.eu/resource/authority/access-right/"
ACCESS_RIGHTS = {"open": "PUBLIC", "registration": "RESTRICTED", "agreement": "RESTRICTED"}
_MEDIA_TYPES = "https://www.iana.org/assignments/media-types/"


# ---------------------------------------------------------------------------
# Small pieces
# ---------------------------------------------------------------------------


def _ref(iri: str) -> dict:
    return {"@id": iri}


def _iri(address: str) -> str:
    """An address as an IRI: what a published path has that an IRI may not (spaces, accents) is escaped."""
    return quote(str(address).strip(), safe=":/?#[]@!$&'()*+,;=%~-._")


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", coverage.plain(str(text)).lower()).strip("-") or "x"


def _text(value) -> str:
    return " ".join(str(value or "").split())


def _typed(value: str, kind: str) -> dict:
    return {"@value": value, "@type": f"xsd:{kind}"}


def _days(period: str) -> tuple[str, str]:
    """First and last day of a reference period (YYYY, YYYY-MM, YYYY-Qn, YYYY-Sn)."""
    kind = coverage.granularity(period)
    months = 12 // coverage.PER_YEAR[kind]
    year, index = divmod(coverage.ordinal(period), coverage.PER_YEAR[kind])
    first, last = index * months + 1, index * months + months
    return f"{year}-{first:02d}-01", f"{year}-{last:02d}-{calendar.monthrange(year, last)[1]:02d}"


def _period_of_time(start: str, end: str | None) -> dict | None:
    try:
        node = {"@type": "dct:PeriodOfTime", "dcat:startDate": _typed(_days(start)[0], "date")}
        if end:
            node["dcat:endDate"] = _typed(_days(end)[1], "date")
    except coverage.CoverageError:
        return None  # a declaration validation already reports
    return node


def _access_rights(access_: str | None) -> dict | None:
    return _ref(_ACCESS + ACCESS_RIGHTS[access_]) if access_ in ACCESS_RIGHTS else None


def _unique(taken: set[str], wanted: str) -> str:
    name, n = wanted, 1
    while name in taken:
        n += 1
        name = f"{wanted}-{n}"
    taken.add(name)
    return name


def _put(node: dict, **properties) -> dict:
    """Adds what has a value: an empty text, list or None says nothing."""
    for key, value in properties.items():
        if value not in (None, "", [], {}):
            node[key.replace("__", ":")] = value
    return node


# ---------------------------------------------------------------------------
# What is public
# ---------------------------------------------------------------------------


def _broad_ports(unit: Unit) -> dict[str, bool]:
    """Each output port of the product: whether its table is for broad sharing."""
    by_id = {c.get("id"): c for _, c in contracts.all_(unit.project).values()}
    out = {}
    for port in ports.output_ports(unit):
        classification = contracts.custom_property_of(by_id.get(port.get("contractId")) or {}, "classification", {})
        out[port["name"]] = (classification or {}).get("sharing") == "broad"
    return out


def _public(declared: dict, broad: dict[str, bool]) -> bool:
    """A distribution or a visualization goes in unless it carries a table that is not for broad sharing."""
    return all(broad.get(p, False) for p in declared.get("ports") or [])


# ---------------------------------------------------------------------------
# Products
# ---------------------------------------------------------------------------


def _contact_points(unit: Unit) -> list[dict]:
    points = []
    for s in unit.odps.get("support") or []:
        url = s.get("url")
        if not url:
            continue
        node = _put({"@type": "vcard:Kind"}, vcard__fn=_text(s.get("description") or s.get("channel")))
        node["vcard:hasEmail" if str(url).startswith("mailto:") else "vcard:hasURL"] = _ref(_iri(url))
        points.append(node)
    return points


def _declared_distributions(
    unit: Unit, base: str, broad: dict[str, bool]
) -> tuple[list[dict], list[coverage.Coverage]]:
    nodes, coverages, taken = [], [], set()
    for d in access.declared_distributions(unit):
        if not _public(d, broad):
            continue
        name = _unique(taken, _slug(d.get("id") or d.get("title") or "distribution"))
        node = _put(
            {"@id": f"{base}:distribution:{name}", "@type": "dcat:Distribution"},
            dct__identifier=d.get("id"),
            dct__title=_text(d.get("title")),
            dct__format=_text(d.get("format")),
            dcat__accessURL=_ref(_iri(d["url"])) if d.get("url") else None,
            dct__accessRights=_access_rights(d.get("access")),
        )
        download = d.get("download")
        downloads = [download] if isinstance(download, str) else list(download or [])
        _put(node, dcat__downloadURL=[_ref(_iri(u)) for u in downloads])
        if cov := coverage.of(d, unit):
            _put(node, dct__temporal=_period_of_time(cov.start, cov.end))
            coverages.append(cov)
        nodes.append(node)
    return nodes, coverages


def _union(coverages: list[coverage.Coverage]) -> dict | None:
    """From the first period any distribution has to the last one; no end while one of them is open.
    Coverages of different kinds (one by month, one by year) are compared by their days."""
    spans = []
    for c in coverages:
        try:
            spans.append((_days(c.start)[0], c.start, _days(c.end)[1] if c.end else None, c.end))
        except coverage.CoverageError:
            continue
    if not spans:
        return None
    start = min(spans, key=lambda s: s[0])[1]
    end = None if any(s[2] is None for s in spans) else max(spans, key=lambda s: s[2])[3]
    return _period_of_time(start, end)


def _edition(unit: Unit, base: str, package: dict, series: dict) -> tuple[dict, list[dict]]:
    x = package.get("x-statera") or {}
    period = str(x.get("period"))
    edition = f"{base}:edition:{period}"
    page, files_url = series.get("page"), series.get("files_url")
    license_ = (series.get("license") or {}).get("path") or next(
        (item.get("path") for item in package.get("licenses") or [] if item.get("path")), None
    )
    distributions, taken = [], set()
    for r in package.get("resources") or []:
        # the classification of a published table, as the package states it: "broad · aggregated · none"
        stated = str((r.get("x-statera") or {}).get("classification") or "broad")
        if stated.split(" · ")[0] != "broad":
            continue
        name = _unique(taken, _slug(r.get("name") or r.get("path")))
        download = None
        if files_url and r.get("path"):
            download = files_url.format(product=unit.name, period=period).rstrip("/") + "/" + r["path"]
        algorithm, _, digest = str(r.get("hash") or "").rpartition(":")
        checksum = None
        if digest:
            checksum = {
                "@type": "spdx:Checksum",
                "spdx:algorithm": _ref(f"{CONTEXT['spdx']}checksumAlgorithm_{algorithm or 'md5'}"),
                "spdx:checksumValue": _typed(digest, "hexBinary"),
            }
        distributions.append(
            _put(
                {"@id": f"{edition}:distribution:{name}", "@type": "dcat:Distribution"},
                dct__title=_text(r.get("title") or r.get("name")),
                dct__description=_text(r.get("description")),
                dct__format=r.get("format"),
                dcat__mediaType=_ref(_MEDIA_TYPES + r["mediatype"]) if r.get("mediatype") else None,
                dcat__byteSize=_typed(str(r["bytes"]), "nonNegativeInteger") if r.get("bytes") is not None else None,
                spdx__checksum=checksum,
                dcat__accessURL=_ref(_iri(page or download)) if (page or download) else None,
                dcat__downloadURL=_ref(_iri(download)) if download else None,
                dct__accessRights=_access_rights("open"),
                dct__license=_ref(_iri(license_)) if license_ else None,
            )
        )
    node = _put(
        {"@id": edition, "@type": "dcat:Dataset"},
        dct__identifier=f"{unit.urn}:{period}",
        dct__title=_text(package.get("title") or f"{unit.odps.get('name', unit.name)} — {period}"),
        dct__description=_text(package.get("description")),
        dcat__inSeries=_ref(base),
        dcat__version=package.get("version"),
        dct__issued=_typed(str(package["created"]), "dateTime") if package.get("created") else None,
        dct__temporal=_period_of_time(period, period),
        dct__license=_ref(_iri(license_)) if license_ else None,
        dcat__landingPage=_ref(_iri(page)) if page else None,
        dcat__distribution=[_ref(d["@id"]) for d in distributions],
    )
    return node, distributions


def _visualizations(unit: Unit, manifest: dict | None) -> list[dict]:
    """What the public opens: declared in the descriptor, or a dbt exposure for broad sharing (04)."""
    found = [dict(v) for v in access.declared_visualizations(unit)]
    for e in access.visualizations(manifest) if manifest else []:
        meta = e.get("meta") or {}
        if meta.get("product") == unit.name and meta.get("sharing") == "broad":
            title = e.get("label") or e.get("description") or e["name"]
            found.append(
                {"title": title, "visualization": meta["visualization"], "url": e.get("url"), "access": "open"}
            )
    return [v for v in found if v.get("url") and v.get("visualization") in access.VISUALIZATIONS]


def _product(unit: Unit, manifest: dict | None, publisher: dict) -> tuple[list[dict], list[dict]]:
    """(the datasets of the product: itself and its editions; the other nodes: distributions, services)."""
    base = f"urn:statera:{unit.urn}"
    odps, broad = unit.odps, _broad_ports(unit)
    series = registry.series_config(unit) if unit.has("series.yaml") else None
    description = odps.get("description") or {}
    keywords = list(dict.fromkeys(str(k) for k in [*(odps.get("tags") or []), unit.custom_property("theme")] if k))
    frequency = FREQUENCIES.get(unit.custom_property("frequency") or (series or {}).get("frequency"))

    distributions, coverages = _declared_distributions(unit, base, broad)
    pages, services, taken = [], [], set()
    for v in _visualizations(unit, manifest):
        if not _public(v, broad):
            continue
        if v["visualization"] == "application":
            name = _unique(taken, _slug(v.get("title") or "application"))
            services.append(
                _put(
                    {"@id": f"{base}:service:{name}", "@type": "dcat:DataService"},
                    dct__title=_text(v.get("title")),
                    dct__description=_text(v.get("note")),
                    dcat__endpointURL=_ref(_iri(v["url"])),
                    dcat__servesDataset=[_ref(base)],
                    dct__accessRights=_access_rights(v.get("access")),
                    dct__publisher=publisher,
                )
            )
        else:
            pages.append(_put({"@id": _iri(v["url"]), "@type": "foaf:Document"}, dct__title=_text(v.get("title"))))
        if cov := coverage.of(v, unit):
            coverages.append(cov)

    editions, edition_distributions = [], []
    packages = registry.editions(unit) if series else []
    for package in packages:
        node, files = _edition(unit, base, package, series)
        if editions:
            node["dcat:prev"] = _ref(editions[-1]["@id"])
        editions.append(node)
        edition_distributions += files
    temporal = _union(coverages)
    if series and not temporal:  # a series says since when: it is live, so it has no end
        start = (
            series.get("start") or (packages[0].get("x-statera") or {}).get("period")
            if packages
            else series.get("start")
        )
        temporal = _period_of_time(str(start), None) if start else None

    license_ = ((series or {}).get("license") or {}).get("path")
    page = (series or {}).get("page")
    dataset = _put(
        {"@id": base, "@type": "dcat:DatasetSeries" if series else "dcat:Dataset"},
        dct__identifier=unit.urn,
        dct__title=_text(odps.get("name") or unit.name),
        dct__description=_text(description.get("purpose")),
        dcat__keyword=keywords,
        dct__accrualPeriodicity=_ref(_FREQUENCY + frequency) if frequency else None,
        dct__temporal=temporal,
        dct__publisher=publisher,
        dcat__contactPoint=_contact_points(unit),
        dcat__landingPage=_ref(_iri(page)) if page else None,
        dct__license=_ref(_iri(license_)) if license_ else None,
        dcat__distribution=[_ref(d["@id"]) for d in distributions],
        foaf__page=pages,
    )
    if editions:
        dataset["dcat:first"], dataset["dcat:last"] = _ref(editions[0]["@id"]), _ref(editions[-1]["@id"])
    return [dataset, *editions], [*distributions, *edition_distributions, *services]


# ---------------------------------------------------------------------------
# The catalog
# ---------------------------------------------------------------------------


def build(project: Project | None = None, manifest: dict | None = None) -> dict:
    """The catalog as a JSON-LD document. `manifest` (dbt) adds the visualizations declared as exposures."""
    project = project or current()
    publisher = {"@type": "foaf:Agent", "foaf:name": project.organization or project.name}
    datasets, others = [], []
    for unit in project.products():
        if unit.internal:
            continue
        own, rest = _product(unit, manifest, publisher)
        datasets += own
        others += rest
    services = [n for n in others if n["@type"] == "dcat:DataService"]
    catalog = _put(
        {"@id": f"urn:statera:{project.namespace}", "@type": "dcat:Catalog"},
        dct__identifier=project.namespace,
        dct__title=project.organization or project.name,
        dct__description="SYNTHETIC DATA: an example, not a statistic." if project.synthetic else None,
        dct__publisher=publisher,
        dcat__dataset=[_ref(d["@id"]) for d in datasets],
        dcat__service=[_ref(s["@id"]) for s in services],
    )
    return {"@context": CONTEXT, "@graph": [catalog, *datasets, *others]}


def write(project: Project | None = None, manifest: dict | None = None) -> Path:
    project = project or current()
    destination = project.docs / FILE
    destination.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(build(project, manifest), indent=2, ensure_ascii=False)
    destination.write_text(text + "\n", encoding="utf-8")
    return destination
