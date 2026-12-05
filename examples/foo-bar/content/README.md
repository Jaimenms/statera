# statera-foo-bar — minimal content repository example

> **Example with SYNTHETIC DATA and fictitious names.** Use it as a reference when starting a new
> repository following the statera standard (`statera init`).

The smallest repository that still goes through the whole cycle: batch extraction, cut, transformation,
controls, statistical disclosure control, publication and editions register. It also shows the three ways
to compute a product: **SQL** (dbt), **Python** (pandas, dbt Python model) and **legacy code**
(SPSS syntax run by GNU PSPP and an R script run by Rscript, called from a Python model). And it shows a
product the repository does **not** make: `qux`, published by another organization as files on its
server, cataloged here and read from there.

```
Foo System ──► foo (internal, source: batches and cuts) ──cut──► bar (dissemination; SQL + pandas)   level 3
                                                    ref_uf ─┤
                                                            └─► baz (dissemination; legacy SPSS and R) level 2

Qux Agency ──publishes files──► qux (observed; microdata, a spreadsheet and a series, read where they are) level 1
```

| Unit | Purpose | Files |
|---|---|---|
| [products/foo/](products/foo/product.odps.yaml) | Extracts the Foo System in immutable batches and releases **cuts** | descriptor, classification, owners, process, [synthetic source](../src/foo_bar/foo/synthetic.py), bronze contract, staging |
| [products/bar/](products/bar/product.odps.yaml) | Publishes records and value by UF and month (SQL) and the change over the previous month ([Python model](products/bar/models/marts/bar/bar_uf_monthly_change.py), pandas) | descriptor, classification, owners, calendar, process, 2 gold contracts, 3 models, 2 rules with cases, 2 controls (one a [product check](../src/foo_bar/bar/checks.py) with cases), series, summary, 1 query |
| [products/baz/](products/baz/product.odps.yaml) | Mean value by UF, from the [legacy SPSS script](products/baz/models/marts/baz/baz_uf_monthly.sps) that the [Python model](products/baz/models/marts/baz/baz_uf_monthly.py) runs in GNU PSPP; and median by UF, from the [legacy R script](products/baz/models/marts/baz/baz_uf_monthly_median.R) that the [Python model](products/baz/models/marts/baz/baz_uf_monthly_median.py) runs in Rscript | level 2: no executable process yet; **requires PSPP and R** (`apt install pspp r-base-core`), so it is left out of the demo |
| [products/qux/](products/qux/product.odps.yaml) | What the fictional Qux Agency publishes: microdata whose format changed in 2026-01, the spreadsheet of each release and one file with the whole series. The folder [`../ftp/`](../ftp/README.md) stands in for the agency's server | descriptor (with the distributions and what is not accessible), classification, owners, a [microdata contract](products/qux/contracts/qux_records.odcs.yaml) that says how each period's file is read, the [headers read](products/qux/headers/qux_records.yaml) from the files, the [tables of the spreadsheet](products/qux/tables.yaml) and the contracts generated from them |
| [references/uf/](references/uf/ref_uf.odcs.yaml) | UFs (IBGE) | CSV and contract |
| [governance/](governance/roles.yaml) | Roles and shared owners | 2 files |
| `statera.toml` | Name, namespace `org.example.foo-bar`, engine, register, demo | 1 file |

The processes name the steps by class (`statera.extend`, specification 05): the framework's `Extract`,
`Gate`, `MarkCut`, `PinCut`, `DbtBuild`, `Package` and `Publish`, and the controls name checks: the
framework's `RevisionBetweenEditions` and bar's own `NoRecordsLost` (`src/foo_bar/bar/checks.py`, with its
cases in the product, `checks/cases/`). foo's `FooSystem` (`src/foo_bar/foo/synthetic.py`) is the
`SyntheticSource` that stands in for the Foo System in the demo.

The Python is not content: it is in the repository's code package, [`../src/foo_bar/`](../src/foo_bar/)
(`[project] code` in `statera.toml`), one subpackage per product. What is here is what an analyst reads and
writes: descriptors, contracts, models, processes and configuration.

Generated (do not edit by hand): `dbt_project.yml`, `dbt/generated/`, the `.bpmn` files,
`.github/CODEOWNERS` and `docs/`. In `qux`, the contracts of the two tables of the spreadsheet are derived,
without a file, from `tables/tables.yaml` (named after the distribution `tables`, which publishes the
spreadsheet).

Each product folder holds only what that product has, each thing under the name of what it is:

```
products/bar/   product.odps.yaml  owners.yaml  classification.yaml  calendar.yaml  controls.yaml
                series.yaml  summary.md.j2  contracts/  process/  models/  rules/  checks/
products/foo/   product.odps.yaml  owners.yaml  classification.yaml  calendar.yaml
                contracts/  process/  models/
products/qux/   product.odps.yaml  owners.yaml  classification.yaml  tables/  contracts/  headers/

../src/foo_bar/ foo/synthetic.py  bar/checks.py        (the code package: no Python in content/)
```

## Run

From any folder of `examples/foo-bar/` (with `statera` installed globally, or prefixing `uv run`):

```bash
statera doctor                 # environment, pinned version, legacy tools
statera check                  # validation, lint and tests (what CI runs)
statera demo                   # synthetic data, 2 editions of bar (each first releases the foo cut it needs)
statera synthetic --fault resent-january   # the source sends January twice: bar's control CK-01 blocks 2026-02
                                           # (the correction, as a rule with its case: ../incident/resent-january.patch)
statera conformance            # level of each product and what is missing for the next one
statera rules test             # rule cases in Python models (the baz ones require PSPP and R)
statera docs --open            # the whole catalog as one page, in the browser (content/target/catalog.html)
statera docs --open --theme governance/themes/institute   # the same page with an institution's look (an example)
statera docs --page --output content/docs/catalog.html    # from examples/foo-bar/: the page this example keeps in git
statera docs --interactive     # the dbt project as a browsable page (content/target/static_index.html)
```

Editions are registered in `../publications`.

## Read what someone else publishes

`qux` is in no engine: its tables are files on the agency's server (here, the folder `../ftp/`). The same
library that reads `bar` from the engine fetches them from there, into a local cache:

```python
from statera.consume import catalog

cat = catalog.open()
print(cat.describe("microdata.qux_records"))  # the columns, and how each period's file is read
cat.files("microdata.qux_records")  # what the channel has: period, file, size

cat.table("microdata.qux_records", period="2025-11")  # a zip: ";" between fields, Latin-1, decimal comma
cat.table("microdata.qux_records", period="2026-01")  # a csv.gz: UTF-8, decimal point, one more column
cat.table("microdata.qux_records", periods=("2025-11", "2026-02"))  # both, with the contract's columns
cat.table("tables.qux_totals")  # one file with the whole series: no period
cat.sheet("tables.qux_records_by_uf", period="2026-02")  # a tab of the spreadsheet, as published
```

```bash
statera files microdata.qux_records             # the same listing, from the command line
statera observe --product qux                   # what is published against the declared coverage
statera headers --product qux --table qux_records   # the headers of the files, kept as evidence
```

## Start your own from this one

1. Copy the folder and change the `[project]` table in `statera.toml` (name, acronym, namespace).
2. Replace `foo` with your source system. The bronze contract says where to extract from
   (`customProperties.extraction`), and the reception column defines the cut.
3. Replace `bar` with your dissemination product. To create another product, use
   `uv run statera new-product <name>`: it starts at level 1.
4. Run `uv run statera sync && uv run statera validate`.
