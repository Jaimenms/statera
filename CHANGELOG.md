# Changelog

What changed in each version of Statera, newest first. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/); versions follow
[Semantic Versioning](https://semver.org/) as it applies before 1.0: a minor version (0.x) may ask
something of the data repositories that use it, and says so under **Upgrading**; a patch version does not.

A data repository pins the version it uses (`pyproject.toml`) and the range it accepts
(`required_version` in `statera.toml`). To move to a newer version, read the **Upgrading** notes of every
version in between.

## [0.19.0] - 2026-12-05

The generated documentation says each thing once.

### Changed

- **`statera docs` writes one page for people and one file for machines**: the catalog page
  (`docs/catalog.html`) and the DCAT catalog (`docs/catalog.jsonld`). The Markdown files that said the same
  again (`catalog.md`, `lineage.md` with its `.mmd` and `.svg`, `processes.md`, `conformance.md`, `rules.md`,
  `series.md`, `queries.md`, `metrics.md`, `recipes.md`, `README.md`) are no longer written (01, 07). The
  page is kept in git, in the docs folder, not in `target/`; `statera docs --page` writes the page alone.
- **The page shows what each product lacks for its next conformance level**, which only `conformance.md`
  said.
- **`statera init` gives a folder with nothing yet a `README.md`** that says what goes in it (`content/engine/`
  now has one), and no `.gitkeep`; the tests it creates are in `src/tests/`, so that outside `src/` there is
  no Python of the process.

### Added

- `[docs] folder` in `statera.toml`: where the generated documentation goes (default `docs`). A repository
  whose content is at its root, beside `src/`, keeps `docs/` for what people write and names another
  folder (`catalog`).
- `[docs] markdown = true`: the Markdown files of 0.18 and earlier, for a platform that only renders
  Markdown; the page then goes to `target/`, as before.

### Upgrading

Run `statera docs` and remove from the docs folder the Markdown, Mermaid and SVG files it no longer writes
(or set `[docs] markdown = true` to keep them). A link to `docs/catalog.md`, `docs/lineage.md` or
`docs/conformance.md` becomes a link to `docs/catalog.html`. A command that wrote the page into git
(`statera docs --page --output docs/catalog.html`) is now just `statera docs`.

## [0.18.0] - 2026-12-05

Content is not code, and a spreadsheet belongs to the distribution that publishes it.

### Changed

- **The Python of a product is no longer in its folder.** It is in the repository's code package, which
  `statera.toml` names (`[project] code = "../src/acme"`), one subpackage per product, named after it in
  snake case: `src/acme/monthly_sales/tasks.py`, `checks.py` (before, `checks/checks.py`) and
  `synthetic.py` (01, 05). It is an ordinary package, imported by its own name: its modules import one
  another as usual, products may share code, and the repository's tests import the very modules the process
  runs. `content/` keeps what an analyst reads and writes; of Python, only the dbt models and the recipes.
- **A function of the repository is named by its module**: `package.module:function` for a connector, a
  reader, a lister or a delivery channel. `path/file.py:function` is still read.
- **The tables of a spreadsheet are described per distribution**: `tables/<distribution>.yaml`, named after
  the distribution that publishes the spreadsheet, replaces the product's single `tables.yaml` (04). The
  address, the format and the channel are the distribution's and are no longer repeated in a `spreadsheet`
  block (`file` keeps what the file is called, when the distribution's `files` does not say it); the
  distribution carries the ports of its tables without listing them. A product that publishes two
  spreadsheets has two distributions and two descriptions.

### Added

- `TaskContext.content`: the product's folder in the content repository, where a task finds the
  configuration its code reads.
- The generated `CODEOWNERS` gives the code package to the shared technical owner: the content is reviewed
  by who answers for each product, the Python by who maintains the code.
- `statera init` creates every folder of the repository layout, `content/engine/` and the code package
  (`src/<name>/`) included; an empty one is kept in git by a `.gitkeep`.
- `content/engine/`: by convention, what an administrator must do in the engine before the first run
  (databases, roles, grants), one folder per engine type (01). The framework reads nothing there.
- `customProperties.presentation.distribution` in the contract of a presentation table.

### Upgrading

1. Move each product's Python out of `content/`: `products/<p>/tasks.py`, `checks/checks.py`, `synthetic.py`
   and what they import go to `<code>/<p in snake case>/` (`checks/checks.py` becomes `checks.py`), and
   `statera.toml` gets `[project] code = "<folder of the package>"`. Validation (group `processes`) names
   each file still in a product and where it goes. Relative imports keep working; the tests of that code
   import it by its name, with the parent of the package on pytest's `pythonpath`. Code that found its
   configuration next to itself (`Path(__file__).parent / "config"`) reads it from `ctx.content`.
2. Move each `products/<p>/tables.yaml` to `products/<p>/tables/<id of the distribution>.yaml`, remove its
   `spreadsheet` block (keep `file:` at the top if the name needs words the distribution's `files` does
   not have) and remove from that distribution the `ports` of the tables. Validation (group `generated`)
   says what is left. A contract derived from it now names its server after the distribution's `channel`.

## [0.17.0] - 2026-12-04

Less to write: what the framework can work out is no longer a file or a line of the repository. A product
that is only cataloged needs one file, its descriptor.

### Changed

- **The contracts of a presentation spreadsheet are derived, not generated.** `tables.yaml` is the contract
  of those tables: each time the framework reads the product it derives from it the ODCS contract of each
  table, its output port and its approved classification, and writes none of them (04). The contract
  files, and the lines between two marks in `product.odps.yaml` and `classification.yaml`, are gone.
  `statera contracts --export <folder>` writes the derived contracts for a tool that wants the files.
- **`prefix` is optional in `tables.yaml`.** Without it a table is named after the product,
  `<product>__<id>`, and its contract `<product>-<id>`.
- **The `urn` is derived.** That of a product is the namespace and its folder; that of a table, the unit
  that holds its contract, the layer and the table's name (02). A table named `<unit>__<table>` does not
  repeat the unit in it. `customProperties.urn` is optional in descriptors and contracts; when written,
  it must still be the derived one.
- **`owners.yaml` is optional.** A product without it answers to the shared owners
  (`governance/shared-owners.yaml`); level 1 no longer asks for the file (08).
- **An approval is asked of what the repository produces.** A table with `externalProduction` needs none,
  and what its classification rests on may be written in the contract (`classification.legalBasis`); the
  tables of a presentation spreadsheet have theirs in `tables.yaml` (03). A product with nothing to approve
  has no `classification.yaml`, and level 1 no longer asks for the file.
- **`statera new-product` creates the descriptor and a README**, and no longer an `owners.yaml` and an empty
  `classification.yaml`.

### Upgrading

Run `statera sync`: it removes the contracts generated from each `tables.yaml` and the marked lines of the
descriptors and approvals. Nothing else is required: a `urn`, an `owners.yaml` or an approval that is still
written keeps working (and a written `urn` or approval must still match). To write less, delete the `urn`
lines, the `owners.yaml` that only repeat the shared owners and the approvals of externally produced tables
(moving each `legal_basis` to the contract's `classification.legalBasis`). The Data Package of an edition
and the dbt `meta` carry the derived `urn`: for a table named `<unit>__<table>` it is shorter than before.

## [0.16.0] - 2026-12-04

### Added

- **Delivery: the process sends the edition's files where the product says.** A product declares in
  `customProperties.deliveries` which files of an edition go where: `files` (a glob with the period tokens),
  `target`, `path` under it, `release` and, when it feeds a public channel, the `distribution` that
  `statera observe` checks (04). The targets belong to the environment: `[delivery.targets.<name>]` in
  `statera.toml`, with `channel`, `access` and what the channel needs (01). The new framework step `Deliver`
  (GSBPM 7.3) makes the deliveries, all of them or those named in `params.deliveries`, and records each file
  in the edition's state (`deliveries`) and as an output of its OpenLineage run (05). It never transforms a
  file, leaves alone a file already delivered with the same SHA-256, and replaces one only with `--force`.
- **The `folder` channel**, built in: it copies the file under the target's `root` (default
  `{data}/delivered/<target>`, the product's data folder, outside git). Any other channel (SFTP, a network
  share, SharePoint) is a function of the repository, `[delivery.channels]`, or of a package, the
  `statera.delivery_channels` entry point.
- **`release: immediate`**, the only release a delivery has for now: the files go as soon as the step runs.
  Waiting for the release date of the calendar (an embargo) comes later.

### Changed

- **Validation group `delivery`.** It fails when a delivery names a target, release, distribution or period
  token that does not exist, when two share an id, when a product declares deliveries and no `Deliver` step
  makes them (or a `Deliver` step names one it does not declare), when an internal product declares
  deliveries, and when a target has an unknown channel or access or a credential written in `statera.toml`
  instead of `env:<VARIABLE>`.
- **`Deliver` refuses to send to an `open` target a file that reads a table not shared broadly**, by the
  lineage the edition holds for each file.

### Upgrading

Nothing is asked of a repository that does not deliver. To deliver, declare the targets in `statera.toml`,
the deliveries in the product and a `Deliver` step in its process, after the approval.

## [0.15.0] - 2026-12-04

### Added

- **A product's code may span several modules.** The product's folder is now a Python package: `tasks.py`,
  `synthetic.py` and `checks/checks.py` are modules of it and import the product's other modules with relative
  imports (`from .channels import workbook`; `from .tasks import Source` in `synthetic.py`, which before had
  to repeat what `tasks.py` already knew). A class defined in one of those modules and imported into an
  extension file is the product's. The package is imported again when any of its modules changes.
- **A task records the files it writes for the edition.** `TaskContext.file(name, title, description)` gives
  where to write (`folder / name`); when the task ends without failing, the executor records each file that
  exists — path, size, SHA-256, the task and the tables it declares reading — in the edition's state
  (`files`) and as outputs of the task's OpenLineage run. The `Package` step keeps the files that the
  product's dissemination tasks wrote in the package folder (it used to empty the folder) and lists each one
  in the Data Package, with its task and inputs in `x-statera`. A workbook, a slide deck or a report made by
  the product's own code is thus part of the edition, with its lineage, and has no contract (01).
- **`TaskContext.read(table, columns=None, where=None)`** reads only some columns, or the rows that satisfy a
  condition, of a declared table.
- **Media types** of the Data Package for `docx`, `pptx`, `csv`, `txt`, `json`, `pdf`, `zip`, `7z` and
  `parquet`.

### Changed

- **A dissemination task reads only the gold and reference tables.** Validation fails when a task of GSBPM
  phase 7 in a consumer-aligned product declares reading a table of another layer (09). What a product
  publishes in files then comes from its gold, as with the dbt exposures, and the gold and the files that come
  from it stay in one product.
- **`files_per_edition.spreadsheet` and `files_per_edition.summary` are optional.** A product whose own tasks
  write its workbook and report leaves them out, and the `Package` step does not generate them.

### Upgrading

1. In `content/statera.toml`, `required_version = "~=0.15.0"`.
2. A test that imported a product's module with `__import__(cls.__module__)` gets the parent package now; use
   `sys.modules[cls.__module__]`.
3. A file in an edition's package folder that no task recorded with `TaskContext.file` is removed by the
   `Package` step, as before; write such files with `ctx.file(...)` to keep them.

## [0.14.0] - 2026-12-04

### Changed

- **A product keeps each contract in a subfolder that says where the table is.** `contracts/<layer>/`
  (`bronze`, `silver`, `gold`) holds the tables in the engine, built by a dbt node; `contracts/files/` holds
  the tables published in files, produced by someone else or by hand (`externalProduction`,
  `manualProduction`), such as the tables of a presentation spreadsheet. The two kinds change for different
  reasons (the code of the pipeline; a promise to whoever downloads the file) and are checked against
  different things (the engine, at every edition; the published files, by `statera observe` and
  `statera headers`), and a flat folder mixed them. Validation reports a contract outside its folder and says
  where to move it. A document (a PDF, a slide deck, a workbook as a whole) is not a table and has no
  contract: it is a distribution of the product (01).
- **The contracts of a presentation spreadsheet are generated in `contracts/files/`.** `statera sync` removes
  the ones it had generated in `contracts/`.

### Fixed

- **The example repository accepts the version it ships with.** In 0.13.0 its `required_version` still said
  `~=0.12.0`, so the example refused to run; a test now keeps them together.

### Upgrading

1. In `content/statera.toml`, `required_version = "~=0.14.0"`.
2. Run `statera sync`: the contracts generated from `tables.yaml` move to `contracts/files/`.
3. Move the contracts written by hand: the ones with `dbtSource`, `dbtModel` or `dbtSeed` to
   `contracts/<layer>/`, the ones with `externalProduction` or `manualProduction` to `contracts/files/`.
   `statera validate` lists each one with its destination.
4. Paths in `owners.yaml` that name a contract file follow the move.

## [0.13.0] - 2026-12-04

### Changed

- **A contract's `id` is the table's name with hyphens, without the layer.** The contracts that `statera sync`
  generates from `tables.yaml` were `gold-<prefix>-<id>`; they are now `<prefix>-<id>`, the physical table's
  name with hyphens. The layer is declared in the contract (`layer`) and carried by the identifier
  (`<namespace>.<unit>.<layer>.<table>`, 02), so repeating it in the short `id` added nothing, and a product
  that keeps silver and gold contracts (0.12.3) read better without it. Specification 02 recommends the same
  for the contracts written by hand, and the example repository follows it (`foo-records`, `bar-uf-monthly`).

### Upgrading

Run `statera sync`: the contracts of the presentation tables, their output ports and the approvals in
`classification.yaml` (between the generated markers) are rewritten with the new ids. Then replace the old
ids where they are written by hand: other ports (`inputPorts`), process data stores (`asset`), dbt `meta`
(`contract:`) and the product's own code. Renaming the contracts written by hand is recommended, not
required: validation does not check the form of the `id`.

## [0.12.3] - 2026-12-04

### Changed

- **A dissemination product may contract the silver tables it builds for its own gold.** Until now every
  contract of a consumer-aligned product had to be `gold`, so the intermediate tables of a statistic (its
  adjusted base, for instance) were dbt models without a contract: no schema checked, no classification, no
  quality rules. Now a consumer-aligned product owns `silver` and `gold` contracts, and its tasks may write
  both layers. Its silver stays internal to it (09): a silver contract cannot be an output port of the
  product, and no other product may read it through its input ports (what several products read is an
  aggregate product).

### Added

- **A contract's layer must be the layer of the dbt model it describes** (`dbtModel`): a `silver` contract
  for a staging or intermediate model, a `gold` one for a mart. Validation reports the mismatch.
- **The output ports of a product are in the layer it releases**: bronze (source-aligned), silver
  (aggregate), gold (consumer-aligned).
- **The bronze reaches the engine under the contract's `physicalName`, as a view or as a table.** The
  batches were always exposed as views in a schema named `bronze`, whatever the contract said; a repository
  whose layers live in other schemas (`lake_bronze`, one database per layer) had to publish them again in its
  own tasks. Now the extraction, the cut wait (`PinCut`) and any task that calls
  `extraction.publish_bronze_to_warehouse` use the contract's schema and table, and
  `customProperties.extraction.materialization: table` loads the batches into a table, batch by batch (what a
  production engine keeps), instead of a view over the files. A batch rewritten before its cut is released is
  replaced (`reload`); on a new engine every batch is loaded again. The lineage of the extraction names the
  same table.
- **Reference tables are recreated at every build** (`+full_refresh` on the seeds): a column type changed in a
  reference contract reaches the engine without a `dbt seed --full-refresh` by hand, which the gate would
  otherwise refuse.

### Fixed

- **A contract that does not fix a type's precision accepts any.** `physicalType: DECIMAL` now matches
  `DECIMAL(15,2)` in the engine; `DECIMAL(9,2)` still has to be exactly that.

### Upgrading

Nothing to do: the defaults keep the old behavior (a view; the schema `bronze`, which is what a contract
named `bronze.<table>` says). A repository that wants its consumer products' silver under contract writes the
contracts (`layer: silver`, `dbtModel: <intermediate model>`) and approves their classification. Run
`statera sync`: `dbt_project.yml` gains `+full_refresh` on the seeds.

## [0.12.2] - 2026-12-02

### Added

- **A presentation table may be spread over several tabs.** In `tables.yaml`, `tab` is the name of the
  tab or a list of names (one tab per breakdown, for instance), each with the period tokens. The contract
  keeps the list (`customProperties.presentation.tab`), and `cat.sheet` returns one frame per tab,
  `{name: DataFrame}`, with the tabs that period's workbook has; it warns of the ones it lacks. Until now
  such a table could only describe its tabs in words, and was read with `tab="*"`.

## [0.12.1] - 2026-12-02

### Fixed

- **Statera is installed by https.** Its repository is public, and the addresses in the README, in the
  messages of the commands and in a new repository's `pyproject.toml` were `ssh://`, which asks for a
  GitHub key even to read. A repository created by `statera init` also got a CI that failed before
  installing anything, asking for a `STATERA_SSH_KEY` secret. The default source is now
  `https://github.com/Jaimenms/statera.git`; the CI of a new repository has the ssh step only when
  `--statera-source` is an ssh address (a private fork).

### Upgrading

Optional. In `pyproject.toml`, `[tool.uv.sources]`, replace `ssh://git@github.com/Jaimenms/statera.git` by
`https://github.com/Jaimenms/statera.git`, and remove the `webfactory/ssh-agent` step from
`.github/workflows/ci.yml`.

## [0.12.0] - 2026-12-02

The folders of a product are named after what they hold. The GSBPM phases stay where the work is
described (the sub-process of every step and check, and a table in the specification), and no longer
name folders.

### Changed

- **Product layout** (specification 01). The phase folders (`1-specify/` … `8-evaluate/`) are gone. A
  thing the product has one of is a file at its root; a thing that comes in several has a folder:

  | Before | Now |
  |---|---|
  | `1-specify/product.odps.yaml`, `classification.yaml`, `owners.yaml`, `calendar.yaml` | the same files, at the root of the product |
  | `2-design/process.yaml` (and `.bpmn`, `.svg`, `.html`) | `process/` |
  | `3-build/synthetic.py`, `3-build/tables.yaml`, `3-build/headers/` | `synthetic.py`, `tables.yaml`, `headers/` |
  | `4-collect/contracts/`, `5-process/contracts/` | `contracts/` (the layer is declared in each contract) |
  | `5-process/models/`, `rules/`, `macros/`, `metrics.yaml` | `models/`, `rules/`, `macros/`, `metrics.yaml` |
  | `6-analyse/controls.yaml` | `controls.yaml` |
  | `6-analyse/checks.py`, `check-cases/`, `dbt-tests/` | `checks/checks.py`, `checks/cases/`, `checks/dbt-tests/` |
  | `7-disseminate/series.yaml`, `summary.md.j2` | `series.yaml`, `summary.md.j2` |
  | `8-evaluate/indicators.yaml` | `indicators.yaml` |
  | `<phase>/tasks.py` | `tasks.py` |

- **One `data/` folder per product**, by what it holds: `data/source/`, `data/bronze/`,
  `data/work/<period>/`, `data/checks/<period>/`, `data/editions/<period>/`, `data/cuts/<date>/`,
  `data/evaluation/<period>/`, `data/runs/`. `STATERA_DATA` moves them to
  `$STATERA_DATA/<products|references>/<unit>/`. A task's folder (`ctx.folder`) follows the GSBPM phase of
  the task: checks (6), the edition's package or the cut (7), the evaluation (8), `data/work/` otherwise.
- **The layer of a contract is checked against the product's alignment alone** (bronze in a
  source-aligned product, silver in an aggregate one, gold in a dissemination one), no longer against the
  folder the contract is in.
- `Unit.phase(n)` and `Unit.data(n)` are gone: `Unit.folder / "<name>"`, `Unit.data("<what>")` and
  `Unit.output_data`; `Edition.data_folder("<what>")`. `statera.project.LAYOUT` says, for each file and
  folder of a product, which GSBPM phase asks for it.
- `statera headers` writes a line ending between double quotes (`"\n"`), so that it can be read.
- **Who answers for a unit is declared once, in its `owners.yaml`.** The catalog, the generated
  documentation and the dbt groups take the owner from there (a reference table, which has no
  `owners.yaml`, from the shared owners of its folder), no longer from the `team` of the contract or of the
  descriptor. `team` is optional: it names who **produces**, when that is someone else, and the page and
  the group's description show it next to the owner. A member written as `role:<id>` must be a role of
  `governance/roles.yaml`. The example drops the `team` blocks that only repeated `owners.yaml`.
- The `purpose` of a product or of a query may be `thematic-analysis` (a recurring publication on one
  subject).
- **What the codes of a column mean is declared as `categories`**, the word and the form of the Table
  Schema of Data Package: a list of `{value, label}` in the column's `customProperties`, in place of the
  mapping `codes`. `contracts.codes()` is `contracts.categories()`, and a described column
  (`cat.describe(…).columns`) carries `categories`. Validation (group `profile`) refuses `codes`, an item
  that is not `{value, label}` and a value that is repeated.

### Added

- **The foo-bar example has a product published by someone else**, `qux`: microdata whose format changed
  in the middle of the series (a zip of text in Latin-1 with `;` and decimal comma, then a `csv.gz` in
  UTF-8), the spreadsheet of each release and one file with the whole series. A folder of the example
  stands in for the producer's server, so it runs without a network; `cat.table`, `cat.sheet`,
  `cat.files`, `statera observe` and `statera headers` work on it, and the catalog page shows how each
  period's file is read.
- Validation (group `skeleton`) fails where a phase folder of the earlier layout is still in a product.
- **The catalog in DCAT.** `statera docs` writes `content/docs/catalog.jsonld`, a DCAT 3 catalog in JSON-LD
  of what the repository publishes: each public product as a dataset with its declared distributions
  (address, format, access rights, temporal coverage), a product with a series as a dataset series with
  each registered edition and the size and hash of every published file, a query application as a data
  service. Internal products and tables that are not for broad sharing are left out (specification 04).
  No new dependency; `statera.dcat.build()` returns the document.
- **The profiles are JSON Schemas**: `odcs-profile.schema.json` and `odps-profile.schema.json`, each the
  official schema plus the shape of what Statera keeps in `customProperties` (the properties every file
  has, the values each accepts, the fields of a distribution, a layout, a span, a category). `statera
  validate` and the editor hold contracts and descriptors to them; a schema error names what it is about
  (`customProperties/7/value/2 (distributions, microdata)`), and a property the profile does not know
  stays allowed. A layer that is not one of the four and a classification without its dimensions are now
  reported by the group `schemas` alone.
- **Python 3.14 and 3.15.** The framework, the example end to end (dbt included) and a new data
  repository accept Python 3.11 to 3.15 (`requires-python = ">=3.11,<3.16"`); CI tests the five versions.
- **The specification starts with the concepts and a reading path.** `specification/00-concepts.md`
  defines every term once (with the word another standard uses for the same thing), says what verifies
  what (validation, contract quality, dbt tests, rule cases, controls, the publication gate, indicators)
  and states the conventions of the files. `specification/README.md` says which chapters to read for
  what you do; the README has the same table and the commands grouped by use.
- **Which standard for what** (specification 04): file by file, what is a standard, what is generated in
  a standard format and what is Statera's own, with the reason and the vocabulary each own format
  borrows; how a declared distribution reads in DCAT.
- **The README is a front page, and the long parts are guides** in `docs/`: an edition step by step, the
  catalog page, the catalog of queries, cataloging what is published outside the process, asking in plain
  language, extending.

### Fixed

- The specification described the same thing in two ways in places, one of them from an earlier version:
  the controls (by `type` in 06, by `check` in 05), the tasks of a cut (09) and of the evaluation (06).
  The chapters now describe the current version only; what came before is in this file.
- `statera.toml` is described in one place (01), with every section the framework reads
  (`[consumption.connectors]`, `[consumption.readers]`, `[observation.listers]`, `[page]`, `[copilot]`,
  `month_names`) and the environment variables.
- The example of a connector in `statera.toml` was not valid TOML: a scheme with a `+` is a quoted key
  (`"parquet+s3" = …`).
- One spelling: *cataloged* (the level was written *catalogued*).
- **The editor did not find the schemas on Windows, nor under a Python other than 3.12**:
  `.vscode/settings.json` named them inside the environment (`.venv/lib/python3.12/site-packages/…`).
  `statera doctor`, `statera sync` and `statera init` now copy them to `.statera/schemas/` (outside git,
  the same path on every computer, written again when the version changes), and the settings of a new
  repository name them there.
- **Where a table made outside the process is could be said twice and differently**: in the product's
  distributions and in the `servers` of its contract. The distributions are the one place; validation
  (group `access`) fails when a server's `location` is not the `url` (or a `download`) of a declared
  distribution, or is that of one whose `ports` leave the table out. `servers` stays optional there.
- A step that lists `models` is checked against the dbt project whatever names it: a `DbtBuild` step that
  pointed to a model that does not exist passed validation.

### Removed

- The `2-design/processes/` folder of 0.5 (`to-be.yaml`) is no longer read, and validation no longer
  says how to move it.
- **The forms kept since 0.5 for compatibility**, so that a step, a control and a synthetic source are
  each named in one way:
  - `implementation: py:<module>.<function>`, `implementation: dbt:build` and `awaits: py:…` in a
    process: a step names a class (`Extract`, `PinCut`, `DbtBuild`, `Gate`, `Package`, `Publish`,
    `MarkCut`, `Evaluate`, or one of the product's);
  - `type: revision-between-editions` and `type: outlier` in `controls.yaml`: a control names its check
    (`check: RevisionBetweenEditions`, `check: Outlier`);
  - the `[demo] synthetic = "file.py:function"` hook of `statera.toml`: the synthetic data comes from
    `SyntheticSource` classes (`<product>/synthetic.py`).

  Validation says which name to use where it finds one of them.
- `[project] specification` in `statera.toml` is no longer used: the specification is versioned with the
  framework, and `required_version` is the one number a repository declares.

### Upgrading

Move the files of each product as in the table above (`git mv`), and what `data/` held with them or
delete it (`statera clean`). Then `statera sync` rewrites the generated files with the new paths
(`dbt_project.yml`, CODEOWNERS, the `.bpmn` and the diagrams). Paths written by hand need the same
change: `owners.yaml` (`paths`), `.gitattributes`, `.vscode/settings.json` (the YAML schemas), the
`process` property of a descriptor and the `[demo]` section of `statera.toml`. Set
`required_version = "~=0.12.0"`.

A process, a `controls.yaml` or a `statera.toml` that still uses one of the removed forms fails
validation with the name to write instead. `[project] specification` may be deleted from `statera.toml`.

In each contract, rewrite `property: codes` as `property: categories`, with one `- {value: "<code>",
label: <meaning>}` per entry of the mapping, in the same order. Where a contract of a table made outside
the process has `servers`, its `location` must be the `url` (or a `download`) of one of the product's
distributions.

For the editor: in `.vscode/settings.json`, replace `.venv/lib/python3.12/site-packages/statera/schemas/`
by `.statera/schemas/` everywhere, and map the contracts and the descriptors to the profiles:

```json
".statera/schemas/statera/odcs-profile.schema.json": ["**/*.odcs.yaml"],
".statera/schemas/statera/odps-profile.schema.json": "content/products/*/product.odps.yaml",
```

Add `.statera/` to `.gitignore` and run `statera doctor`, which writes the folder. A `team` that only
repeats the unit's `owners.yaml` may be deleted from contracts and descriptors; after it, `statera sync`
rewrites `dbt/generated/_groups.yml` with the owner each product has in `owners.yaml`.

## [0.11.0] - 2026-12-01

Cataloging what is published outside the process: by hand, or by another organization that the
repository only observes. And reading it: a table published as files is fetched from its channel by the
same library that reads the engine.

### Added

- **Channel, access and coverage of a declared distribution** (`customProperties.distributions`):
  `id`, `channel` (portal, ftp, file-share, open-data-portal, api, on-request), `access` (open,
  registration, agreement), `files` (a URL pattern for each period's files) and `coverage`. The coverage
  is a rule (`start`, `frequency`, `end` only for a closed series, `gaps`), never a list of what was
  published, so it does not age with each new period.
- **`statera observe`**: lists the channel of each distribution, compares it with the declared coverage
  and says where they disagree (a period missing, a series declared closed that keeps growing, files
  before the declared start). It writes nothing. FTP and local folders are walked only where the pattern
  can match; an HTTP server is asked for each expected period (HEAD, then GET when HEAD is refused); any
  other channel is a lister of the repository (`[observation.listers]` in `statera.toml`, or the
  `statera.listers` entry point). `--product`, `--distribution`, `--json`. It runs in the environment
  that only reads the data, without the production tools.
- **`files` pattern tokens**: `{yyyy}`, `{yy}`, `{mm}`, `{month}`, `{q}`, `{s}`, `{?}` and `{*}`. Month
  names come from `[conventions] month_names` and also match without accents.
- **Declared visualizations** (`customProperties.visualizations`): the dashboards, charts and query
  applications of a product with no dbt models to hang an exposure on. New kind `application` (a
  tabulator or form that returns a table); `reads: undeclared` when the producer does not say what the
  visualization reads.
- **`statera headers`**: reads the header of one published file per period of a table and keeps it in
  the product as evidence (`3-build/headers/<table>.yaml`, eras of consecutive periods with the same
  header). Validation (group `headers`) fails where the contract's columns of a period (`periods`) are not
  exactly the header read. `--product`, `--table`, `--distribution`, `--files`, `--refresh`. Zip and gz are
  read with the standard library; 7z needs the `7z` program. Like `statera observe`, it needs no
  production tools.
- **Published files: a table made outside the process is read from its channel** (specification 07,
  `statera.consume.files`). Such a table is in no engine: it is files on an FTP server, behind an HTTP
  address or in a shared drive. `cat.table(name, period=…)` lists the channel for the periods asked for,
  fetches the files of the distribution that carries the table into a local cache
  (`$STATERA_CACHE`, else `~/.cache/statera`), opens them and returns the same lazy Ibis table as any
  other, with the contract's columns and types whatever each period's file calls them: a column the
  period does not have is NULL, and a column of the file the contract does not describe is kept and
  warned about.
  - `period` is one, a list or a range (`periods=(first, last)`); a year asks for every file dated
    inside it. `file="*NORTH*"` keeps the files whose name matches, `raw=True` gives the files as they
    are, `origin=True` adds `_period` and `_file`, `max_mb` (default 1024) refuses to fetch more than
    that without being told, `refresh=True` fetches again.
  - `cat.files(name)` lists what the channel holds without fetching; `cat.published(…)` gives the files
    of a table or of any distribution of a product (a release's own workbooks and documents too), each
    with `.fetch()` (a local path) and `.read()`; `cat.sheet(name, period=…)` returns the tab of the
    published workbook that holds a presentation table, as published; `cat.reading(name)` says how a
    table is read (`engine`, `files`, `sheet` or `nowhere`), and so do `describe`, the notes of the
    table, `docs/catalog.md` and the catalog page.
  - When several distributions carry the table and publish the period, the first declared is read and a
    warning names the others; `distribution` chooses.
  - Archives: `.zip`, `.gz`, `.bz2`, `.xz` and tar with the standard library (a zip in a method it lacks
    goes to `7z`); `.7z` with the `7z` program or the `py7zr` package. Content: delimited text, workbooks
    (`.xlsx`, `.xlsm`, `.xls`, `.ods`), Parquet, `.rds`, `.sav`, `.dta`. A file is told by its name and,
    when the name does not say, by what is inside. A fetch is whole or not at all, and a failure of the
    network is tried again.
  - New extra `statera[files]`: the readers of the less common formats (`xlrd`, `odfpy`, `pyreadr`,
    `py7zr`).
- **How each period's file is read, declared in the contract** (specification 04). A `layouts` span
  **may** say, in the vocabulary of the Data Package standard, the `encoding`, the `dialect`
  (`delimiter`, `lineTerminator`, `quoteChar`, `header`), the `decimalChar` and `groupChar` of the
  numbers, the `missingValues`, the `compression` and the `innerPath` of the file inside the archive.
  The library follows it and reads from the file itself what the span does not declare; the catalog
  shows it next to each span; validation refuses a declaration that cannot be followed and, where the
  product keeps the evidence of the headers, one that disagrees with the file read (delimiter, encoding,
  line terminator). `statera headers` now records how the lines of each file end (`line_terminator`).
- **`download`** in a declared distribution: the address (or addresses) of a distribution that is not a
  series of files by period, such as one workbook with the whole series. With `ports`, its tables are
  read without a period.
- **A lister may give each file's `download` address** (a shared drive knows its files by an identifier,
  not by the name the pattern describes) and **may take `periods`**, to list only the folders of the
  periods asked for.
- **`statera files <table> [--period …] [--file …] [--fetch]`**: the same listing and fetch from the
  command line, for a table or for a distribution (`--product`, `--distribution`); `--cache` says where
  the local cache is and how much it holds, `--clear-cache [extracted]` empties it. It runs without the
  production tools.
- `Pattern.bound(periods)`: a `files` pattern for some periods only, so that a listing walks just their
  folders.
- **Tables of a presentation spreadsheet** (`3-build/tables.yaml`, schema `tables`, specification 04).
  A dissemination spreadsheet holds presentation tables (a header in two levels, one column per period),
  so a contract of a tab's columns would change at every release. The file describes them once: the
  dimensions and measures the tables share, and each table's tab, shape, key and measures. From it,
  `statera sync` generates
  - one contract per **logical** table (one row per combination of the dimensions, the measures as
    columns), in `5-process/contracts/<prefix>_<id>.odcs.yaml`; the contract of a table that left the
    description is removed;
  - the output ports in the descriptor and the approvals in `classification.yaml`, between two marker
    lines the repository puts once in each file. What is outside the marks is never touched.

  The file says how the spreadsheet is made (`external_production` or `manual_production`), its
  classification and legal basis, and, optionally, the physical schema, the tags and the sentences of
  every contract (`usage`, `limitations`, `grain`, which may use `{tab}`, `{shape}`, `{checked}`,
  `{file}` and `{dimensions}`): the framework writes no sentence of its own in a contract. Each contract
  carries `customProperties.presentation` (`{tab, shape, checked}`), which the catalog shows next to the
  table. Validation (group `generated`) fails when a contract, the ports or the approvals are out of
  date, when a marker line is missing and when a table names a dimension or measure the file does not
  declare. The repository template maps the schema in the editor.
- **Known consumers** (`customProperties.knownConsumers`): who is known to read a product's published
  channels from outside the process (a library, another organization's pipeline, an application, a
  publication), which distributions each reads and what of the channel it relies on. Shown in the
  catalog; `statera observe` names the readers of a distribution that disagrees with its coverage.
- **`not_accessible: <reason>`** in a skeleton file, next to `not_applicable`: the thing exists at the
  producer and the repository cannot see it. `customProperties.notAccessible` declares the same for
  `bronze`, `silver`, `gold` and `build`. The catalog lists both under "What the catalog does not hold".
- **A product that is only dashboards** has no output port; `notAccessible.gold` says that the tables
  behind the dashboards are not published. Its declared visualizations count as the means of access
  that level 1 asks for.
- **`externalProduction`** in a contract, next to `manualProduction`: a table produced by someone else,
  whose process the repository does not see. Level 1 only.
- **Codes of a column** (`codes` in the column's `customProperties`): what each code means, shown next
  to the column in the catalog and searched in the page. The producer's own definition of a table
  (`authoritativeDefinitions`) is linked from the catalog.
- **A table published over decades in one contract**: `periods` on a column (the spans in which the
  published files have it, and the name it had in each) and `layouts` on the contract (the formats the
  file went through, each with the producer's layout when there is one). The last span has no end.
  `contracts.columns_at(contract, period)` and `contracts.layout_at` answer what the file of a period
  looks like; the catalog shows both.
- Catalog (`docs/catalog.md` and the page): channel, access and coverage of each distribution; the
  declared visualizations; what the catalog does not hold; codes and definitions of each table; where a
  presentation table is in the spreadsheet.

### Changed

- **No file kept only to say it is empty.** A product no longer needs every phase file: a product with
  no process, controls, series or indicators yet has no such file and no such folder. `not_applicable`
  and `not_accessible` stay valid in a file, but nothing requires them, and `statera new-product` creates
  only `1-specify/` (descriptor, classification, owners). `notAccessible` in the descriptor also takes
  the phases (`calendar`, `process`, `controls`, `series`, `indicators`), so an observed product says
  why in one place; conformance shows that reason when the level asks for the file.
- The catalog page shows a table read from published files with the call that fetches it, in the place
  of the SQL of an engine it is not in, and the reference speaks of four ways to read.
- `statera doctor` says how many tables are read from published files and, when some come as `.7z`,
  whether this computer can open them; a repository whose tables are all read from files is no longer
  told that it has no engine.
- `statera headers` fetches the files the way the library does (the same code, tried again on a failure
  of the network).
- The tab of a presentation table (`tab` in `3-build/tables.yaml`) may name the period of the file:
  `"Flows - {yyyy}"`.
- `statera sync` also writes what is generated from `3-build/tables.yaml`, and the `generated` group of
  `statera check` holds it to the description. A repository with no such file sees no difference.
- The contract checks against the engine skip a table with `externalProduction`, as they already did
  for `manualProduction`: the table is not in the engine.
- Conformance level 2 does not accept a declared visualization with `reads: undeclared`.
- `docs/catalog.md` leaves out the "Reference tables over time" section when there are none.

### Fixed

- `statera docs` no longer fails in a repository with no dbt nodes (the lineage drawing was empty).
- Links to addresses with spaces (an FTP folder, a file name) in `docs/catalog.md`.
- The reason of a skeleton file without content is shown on one line in `statera conformance`.
- The schemas of the skeleton files (calendar, process, controls, series, indicators) accept a file that
  only declares `not_applicable` or `not_accessible`: an editor that validates with them no longer marks
  such a file as wrong.

### Upgrading

- Set `required_version = "~=0.11.0"` in `statera.toml`. Nothing else is required: every new field is
  optional.
- Optional: the phase files that only declare `not_applicable` or `not_accessible` may be deleted (an
  observed product says the reason once, in the descriptor's `notAccessible`).
- Optional, to read from here the tables published as files: list each table's port in the `ports` of
  the distribution that publishes it and give that distribution its `files` pattern (or `download`);
  declare how each period's file is read in the contract's `layouts`; add `statera[files]` to the
  repository's dependencies when the files come as `.xls`, `.ods`, `.rds`, or as `.7z` where the `7z`
  program is not installed. `cat.reading(name)` says which tables are still read from nowhere.
- Optional, for a repository that adopts `3-build/tables.yaml`: put the two marker lines in the
  product's descriptor (inside `outputPorts`) and `classification.yaml` (inside `assets`), run
  `statera sync`, and map the schema in the editor (`.vscode/settings.json`, `yaml.schemas`):
  `".venv/lib/python3.12/site-packages/statera/schemas/statera/tables.schema.json": "content/products/*/3-build/tables.yaml"`.

## [0.10.1] - 2026-11-20

### Added

- `statera docs --page --output <file>` writes the catalog page to another file or folder (the folder an
  intranet serves, or `docs/catalog.html` for a repository that keeps its page in git).
- The example keeps its page in git (`examples/foo-bar/content/docs/catalog.html`); a test fails when
  the template changes and the page was not written again.

## [0.10.0] - 2026-11-20

### Added

- **The catalog page**: `statera docs --page` (`--open` opens it) writes one self-contained HTML file with
  everything the repository declares (queries, metrics, recipes, products with editions and calendar,
  tables with columns, business rules with their cases, code, lineage, the command line), one search over
  all of it, and addresses that can be sent to someone else. Metadata and code, never data.
- A query's parameters are filled in the page, validated by the rules of `statera query run`; the same
  query is shown as SQL and as the call from the terminal, Python, R and PSPP.
- **Themes** for the page: a folder with `theme.toml` and an optional `theme.css`, chosen with `--theme`
  or `[page] theme` in `statera.toml`; `statera validate` checks the declared one.
- `Catalog.notes()`: what to mind when reading a table, said once to the copilot and to the page.

### Changed

- Without dbt (an environment that only reads the data) the page is still written, and says the lineage
  was left out and why.

## [0.9.3] - 2026-11-15

### Fixed

- A test that depended on argparse's wording of an invalid choice, which differs between Python patch
  versions. Versions 0.9.0 to 0.9.2 were tagged with it failing in CI; nothing else changed.
- Editor: dbt Power User finds dbt in the development environment.

## [0.9.2] - 2026-11-15

### Added

- README: a tour of what the framework gives, one edition of the example from the cut-off date to
  publication, and the edition the analysis stops.
- Example: the fault `resent-january` of the synthetic source (`statera synthetic --fault`) and the
  correction kept apart, so the incident can be reproduced.
- LICENSE (MIT).

### Fixed

- `statera resume` of an edition that is not waiting says so, instead of a traceback.

## [0.9.1] - 2026-11-15

### Fixed

- `statera status`: the next edition the calendar expects is never before the latest edition the product
  has.

## [0.9.0] - 2026-11-15

### Added

- **`statera tasks`**: the human tasks of every edition still open, the role each belongs to, since when
  it waits and the command that takes each one on. `--role`, `--product`, `--all`.
- `statera status` shows the next edition the calendar expects, marked `due` or `late`, with the command
  that starts it.

## [0.8.1] - 2026-11-15

### Added

- `statera copilot`: at "Run it?", `?` explains the proposal part by part and `e` edits it; what the
  person writes goes through the same checks as what the model proposes.

## [0.8.0] - 2026-11-15

### Added

- **`statera copilot`**: plain-language questions answered with what to run (a cataloged query, an
  official metric, another command, or SQL over the cataloged tables), by a model that runs on the
  person's computer through Ollama. Every proposal is checked before a person sees it; what only reads
  runs after a yes, and what decides for a person (`resume`, `--approve`, `--force`) is never run.
  Optional extra and dependency group `copilot`.
- `cli.parser()` and `cli.parse()`; `Catalog.check_access`.

## [0.7.0] - 2026-11-15

### Added

- `statera query show <id>` prints the plain SQL a query runs; `query show|run|test <id> --help`
  explains one query and its parameters.

### Changed

- Every recurring query lives in `queries/<theme>/<slug>/`, including those of a single product (the
  `product` axis says which).

### Upgrading

- Move `products/<p>/queries/<slug>/` to `queries/<theme>/<slug>/` (validation says where).

## [0.6.2] - 2026-11-15

### Changed

- `statera sync` renders each process diagram and viewer next to the process
  (`2-design/process.svg`, `process.html`); what earlier versions generated in `docs/processes/` is removed.

### Fixed

- `statera.analyse.controls.run` accepts the `check:` form of the framework checks.

## [0.6.1] - 2026-11-15

### Changed

- Flows never join on a task or event: a process models an explicit join (an exclusive gateway with one
  outgoing flow). Generated diagrams pass the usual BPMN linters; `.bpmnlintrc` in the repository template.

### Upgrading

- Add a join gateway before every task or event that receives more than one flow (`statera validate`
  lists them).

## [0.6.0] - 2026-11-15

### Added

- **Extension classes** (`statera.extend`): `Task`, `Check`, `Await` and `SyntheticSource`, in fixed
  files of the product, named by the process. Framework classes: `DbtBuild`, `Extract`, `Gate`, `Package`,
  `Publish`, `MarkCut`, `Evaluate`, `PinCut`; checks `RevisionBetweenEditions` and `Outlier`.
- Check cases (`6-analyse/check-cases/`) and static validation of the declarations.
- `statera synthetic [--product] [--fault]`.

### Changed

- **One process per product**: `2-design/process.yaml`, with no `processes/` folder and no as-is/to-be
  split.

### Deprecated

- `py:` implementations in a process and the `[demo] synthetic` hook: use the classes.

### Upgrading

- Move `2-design/processes/to-be.yaml` to `2-design/process.yaml` and take as-is processes out of the
  products.

## [0.5.0] - 2026-11-15

### Added

- An indicator may declare `alert: {..., blocking: true}`: the edition follows the exception path or is
  blocked.
- `statera status` without arguments lists every product's latest edition or cut.

### Changed

- Evaluation alerts must be acknowledged with a note before a human task approves the edition
  (`statera resume --acknowledge-alerts "<note>"`); the acknowledgement is published with the edition.

### Upgrading

- Approving an edition with alerts now requires `--acknowledge-alerts`.

## [0.4.0] - 2026-11-15

### Added

- **Connectors** (`[consumption.connectors]`, entry point `statera.connectors`): any source Statera does
  not open by itself. **Readers** (`[consumption.readers]`, `statera.readers`): the same for the
  editions' publication storage.
- Amazon Athena, with the `statera[athena]` extra.

## [0.3.1] - 2026-11-15

### Fixed

- A test that assumed `STATERA_REQUIRE` was unset. Same package as 0.3.0, released from a commit whose
  CI passes.

## [0.3.0] - 2026-11-15

### Added

- Configurable consumption engine (`[consumption] engine`, `STATERA_ENGINE`); published editions are
  read from the series' `files_url`, with the hash checked.

### Changed

- **Reading the data needs no production tools**: the core installs only what reading and validating
  need; `produce`, `legacy-r`, `legacy-spss`, `postgres` and `trino` are extras, and data repositories
  list the production tools as dependency groups.
- Queries resolve `ref()` without dbt.

### Upgrading

- Add `produce = ["statera[produce]"]` (and `legacy-r` / `legacy-spss` when the products use them) to
  `[dependency-groups]` in the repository's `pyproject.toml`.

## [0.2.0] - 2026-11-15

### Added

- `statera check` (what CI runs) and `statera doctor`.
- The global `statera` hands off to the version each data repository pins (`required_version`).
- Lineage by product, with impact analysis and the owners to notify.

### Changed

- **Everything in English**: modules, identifiers, messages, generated documentation, specification and
  the example. The `statera` command line replaces the Makefile.

### Upgrading

- Breaking for 0.1 repositories: layout, environment variables, persisted keys and identifiers changed;
  see the specification.

## [0.1.0] - 2026-11-14

- First version: a platform for repositories of statistical products.

[0.11.0]: https://github.com/Jaimenms/statera/compare/v0.10.1...HEAD
[0.10.1]: https://github.com/Jaimenms/statera/compare/v0.10.0...v0.10.1
[0.10.0]: https://github.com/Jaimenms/statera/compare/v0.9.3...v0.10.0
[0.9.3]: https://github.com/Jaimenms/statera/compare/v0.9.2...v0.9.3
[0.9.2]: https://github.com/Jaimenms/statera/compare/v0.9.1...v0.9.2
[0.9.1]: https://github.com/Jaimenms/statera/compare/v0.9.0...v0.9.1
[0.9.0]: https://github.com/Jaimenms/statera/compare/v0.8.1...v0.9.0
[0.8.1]: https://github.com/Jaimenms/statera/compare/v0.8.0...v0.8.1
[0.8.0]: https://github.com/Jaimenms/statera/compare/v0.7.0...v0.8.0
[0.7.0]: https://github.com/Jaimenms/statera/compare/v0.6.2...v0.7.0
[0.6.2]: https://github.com/Jaimenms/statera/compare/v0.6.1...v0.6.2
[0.6.1]: https://github.com/Jaimenms/statera/compare/v0.6.0...v0.6.1
[0.6.0]: https://github.com/Jaimenms/statera/compare/v0.5.0...v0.6.0
[0.5.0]: https://github.com/Jaimenms/statera/compare/v0.4.0...v0.5.0
[0.4.0]: https://github.com/Jaimenms/statera/compare/v0.3.1...v0.4.0
[0.3.1]: https://github.com/Jaimenms/statera/compare/v0.3.0...v0.3.1
[0.3.0]: https://github.com/Jaimenms/statera/compare/v0.2.0...v0.3.0
[0.2.0]: https://github.com/Jaimenms/statera/compare/v0.1.0...v0.2.0
[0.1.0]: https://github.com/Jaimenms/statera/releases/tag/v0.1.0
