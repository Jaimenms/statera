# Statera specification

This specification states **how an organization organizes its statistical products in a repository** so
that any tool implementing it (the `statera` framework is the reference implementation) can validate,
run and document them and federate the catalog. It does not invent formats where a standard already
exists: it uses ODCS, ODPS, Frictionless Data Package, OpenLineage, BPMN 2.0, GSBPM and dbt, and only
defines **profiles** on top of them and what is missing between them. Chapter 04 lists, file by file,
what is a standard, what is a profile and what is Statera's own.

## Where to start

Nobody needs every chapter. Read [00 — Concepts](00-concepts.md) first, then what your work asks for:

| You… | Read |
|---|---|
| **read** the data | [07](07-consumption.md): where the data is read from, queries, metrics, the library |
| **describe what is published today** (a hand-built spreadsheet, another organization's releases) | [01](01-content-repository.md) (product layout), [03](03-classification.md), [04](04-profiles.md) and level 1 of [08](08-conformance-levels.md) |
| **produce** a statistic through the process | the above, then [05](05-processes-and-execution.md), [06](06-controls-indicators-series.md) and [09](09-internal-products-cuts-and-references.md) |
| **extend** the framework (your own tasks, checks, connectors) | [05](05-processes-and-execution.md) (extension classes) and [07](07-consumption.md) (connectors, readers, listers) |

## Chapters

| Document | Subject |
|---|---|
| [00 — Concepts](00-concepts.md) | Every term, defined once; what verifies what; the conventions of the files |
| [01 — Content repository](01-content-repository.md) | Repository layout (`content/`, `publications/`, `docs/`), `statera.toml`, units, product layout, what each GSBPM phase asks for, data folders, generated files |
| [02 — Namespace](02-namespace.md) | Unique identifiers across organizations |
| [03 — Classification](03-classification.md) | Sharing, nature, confidentiality and statistical disclosure control; the publication gate |
| [04 — Standards profiles](04-profiles.md) | Which standard for what; what the profiles require beyond ODCS, ODPS, Data Package and OpenLineage; tables published outside the process |
| [05 — Processes and execution](05-processes-and-execution.md) | YAML mirroring BPMN; one process per product as the execution plan; the extension classes (`statera.extend`: Task, Check, Await, SyntheticSource) |
| [06 — Controls, indicators and series](06-controls-indicators-series.md) | Declarative formats for phases 6, 7 and 8 |
| [07 — Consumption](07-consumption.md) | Recurring queries, metrics, recipes, the library, published files, the copilot and the catalog page |
| [08 — Conformance levels](08-conformance-levels.md) | Gradual adoption: cataloged, reproducible, controlled, evaluated |
| [09 — Internal products, cuts and references over time](09-internal-products-cuts-and-references.md) | Product alignment and visibility; authorized consumers; batches, cuts and provenance; temporality of reference tables |

The schemas (JSON Schema) are in `src/statera/schemas/statera/` (own) and
`src/statera/schemas/standards/` (official, copied at the adopted version). The two profiles are schemas
as well, each the official one plus what Statera adds: `odcs-profile.schema.json` and
`odps-profile.schema.json`. A data repository has a copy of them all in `.statera/schemas/`, where its
editor reads them (01).

## Versioning and change

- **One version number.** The specification is versioned with the framework that implements it: the
  specification of Statera 0.12 is this folder at that version. A data repository says which versions it
  accepts (`content/statera.toml`, `[project] required_version`), and the commands refuse any other.
- **Before 1.0, a minor version may change a format.** [CHANGELOG.md](../CHANGELOG.md) says, version by
  version, what a data repository has to do to move to it (**Upgrading**). The chapters describe the
  current version only; how something was before is in the changelog and in git.
- **Reference implementation and public conformance tests**: the framework and its CI.
- Normative terms: **must** (mandatory at the stated level), **should** (recommended), **may**.
