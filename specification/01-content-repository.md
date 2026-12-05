# 01 — Content repository

## Repository layout

An organization (or statistical program) has **one data repository**, created by `statera init <folder>`:

```
<repository>/
├── content/          the content: statera.toml, products/, references/, queries/, recipes/, governance/,
│                     engine/, dbt/ and docs/ (generated documentation). What is not Python
├── src/<package>/    the code: the repository's Python package, one subpackage per product ("The code
│                     package"), with tests/, the tests of the repository and of that code
├── publications/     register of published editions (written by the process, never by hand)
├── docs/             studies, technical notes and decisions that are not code (free text)
├── pyproject.toml    the Python environment: Statera as a dependency, at the pinned tag; the production
│                     tools as dependency groups (see "Who installs what")
├── uv.lock           the exact versions (Statera included); .python-version, the Python version
├── .gitattributes    LF line endings on every checkout (`* text=auto eol=lf`), binary files
├── .vscode/          recommended extensions, YAML schemas, and tasks for the day-to-day commands
├── .statera/         the schemas the editor reads, copied from the installed Statera (outside git)
└── .github/          CODEOWNERS (generated) and CI workflows
```

The tests are code: they are in `src/tests/`, so that outside `src/` there is no Python of the process.

`statera init` creates **every** folder above, and those of `content/`, from the start: one that has
nothing yet has a `README.md` that says what goes in it (never an empty `.gitkeep`), so whoever opens the
repository sees where each thing will go.
(Inside a product it is the opposite: a file or a folder exists only when it has content.)

`statera` commands run from **any folder** of the repository: the framework finds `statera.toml` (or
`content/statera.toml`) from the current folder upward. A globally installed `statera` hands each command
off to the version the repository pins (`uv run --project <repository> statera …`), so every computer and
CI run the same rules. `statera doctor` checks the computer and the repository; `statera check` runs what
CI runs (validation, lint and tests).

### The code package

**Content is not code.** Whoever opens `content/` finds what an analyst reads and writes: descriptors,
contracts, descriptions of tables, processes, models and configuration. The Python a product needs (the
steps its process names that the framework does not provide, its checks, the stand-ins for its sources,
the renderers of its documents) is in the repository's **code package**, which `statera.toml` names:

```toml
[project]
code = "../src/labor_stats"   # a folder, relative to statera.toml; its name is the package's
```

```
src/labor_stats/
├── employment_flows/      the product `employment-flows` (its name in snake case)
│   ├── tasks.py           its Task and Await classes (05)
│   ├── checks.py          its Check classes (05, 06)
│   ├── synthetic.py       its SyntheticSource classes (05)
│   └── workbook/          anything else its code needs, imported as usual (`from .workbook import write`)
├── listers/drive.py       a function statera.toml names: "labor_stats.listers.drive:list_files"
└── common.py              what several products share (`from ..common import land`)
```

It is an ordinary package, imported by its own name: the framework puts its parent folder on `sys.path`,
and the repository's tests (`pythonpath = ["src"]` in pytest's configuration) import the very modules the
process runs. In the generated `CODEOWNERS` the package answers to the shared technical owner
(`governance/shared-owners.yaml`), whoever answers for each product's content. Only the three modules
above are read for a product's classes; a class defined in another
module of the product's subpackage and imported into one of them is the product's. The code reads the
product's configuration from the content (`ctx.content`, the product's folder, 05).

The folder **may** be anywhere (`src/` beside `content/`, or inside it); the repository **must not** keep
those modules in a product's folder: validation (group `processes`) says where each one goes. Two kinds of
Python remain in `content/`, because they are models or queries, not process code: the dbt Python models
(`models/*.py`) and the recipes (07).

### The generated documentation

`statera docs` writes ONE view for people and one for machines, in `content/docs/` (or the folder
`[docs] folder` names, relative to `statera.toml`: a repository whose content is at its root keeps `docs/`
for what people write): the catalog page, `catalog.html` (07), which holds the catalog, the lineage, each
product's process and what it lacks for its next conformance level; and `catalog.jsonld`, the catalog in
DCAT (04). They are kept in git, for whoever will not run anything. The Markdown files of 0.18 and earlier
(`catalog.md`, `lineage.md`, `conformance.md` and the others), which said the same again, are written only
with `[docs] markdown = true`, and the page then goes to `target/`.

### What the engine needs before the first run

`content/engine/` holds what must exist in the engine before `statera run` can write to it, and that the
process cannot create for itself: the databases or schemas, the roles, the service user and the grants an
administrator runs once per environment. One folder per engine type (`engine/teradata/`,
`engine/postgres/`), with the scripts in the order they run (`00_database.sql`) and a `README.md` that
says, for each engine, what has to be done. The framework reads nothing there.

The editor validates each YAML file against its schema as it is typed: `.vscode/settings.json` maps the
files to the schemas in `.statera/schemas/`, a copy of the ones the installed Statera has. `statera doctor`,
`statera sync` and `statera init` write the copy, and write it again when the version changes; it is
outside git and has the same path on every computer, whatever the system and the Python version.

The repository's CI validates and tests the content on every pull request: the
`.github/workflows/ci.yml` generated by `statera init` (`uv run --locked --all-groups statera check --all`),
or the framework's reusable workflow, `.github/workflows/validate-repository.yml`.

### Who installs what

Most people who open a data repository only **read** the data. The repository's dependencies are therefore
only what reading needs (`statera`: catalog, queries, metrics, recipes, validation); the production tools
are **dependency groups**, with `default-groups = []` so that `uv sync` leaves them out:

| Group | Extra | For |
|---|---|---|
| `produce` | `statera[produce]` | the data team: dbt (the process) and Copier (`new-product`) |
| `legacy-r` | `statera[legacy-r]` | products with `.R` models (reads and writes `.rds`; R itself is installed apart) |
| `legacy-spss` | `statera[legacy-spss]` | products with `.sps` models (reads and writes `.sav`; GNU PSPP is installed apart) |
| `dev` | — | pytest and ruff, for `statera check` |
| `copilot` | `statera[copilot]` | optional: `statera copilot` (07); the model runs on each person's computer, through Ollama, installed apart |

The legacy groups are declared only by repositories whose products use that language; `statera doctor`
says when one is missing. The global `statera` hands the commands that produce or check (check, run, sync,
docs…) off with `--all-groups`, so the data team gets every group the first time it needs it; the commands
that only read (doctor, query, metric, recipes, status, cuts, evaluate) run with the dependencies alone;
`statera copilot`, with the `copilot` group, when the repository declares it.
A shared engine other than DuckDB needs its Ibis backend: `statera[postgres]`, `statera[trino]` or
`statera[athena]`; any other source is a connector of the repository or of a package (07).

On Windows, product folders can exceed the 260-character path limit: `statera init` sets
`git config core.longpaths true` and `statera doctor` reports when long paths are disabled.

## `statera.toml`

At the root of `content/`. It identifies the organization and tells the framework where things are. Paths
are relative to the folder of `statera.toml`. Only `[project]` is required; this is every section the
framework reads:

```toml
[project]
name = "labor-stats"
organization = "Labor statistics"   # avoid department names: they change
acronym = "labor-stats"
namespace = "org.example.labor-stats"   # 02-namespace.md
required_version = "~=0.12.0"        # Statera versions accepted (PEP 440); commands refuse others
repository_root = ".."               # repository root, where .github/CODEOWNERS lives (default: the git root)
synthetic = false                    # true marks all output as SYNTHETIC DATA

[engine]                             # where production writes
type = "duckdb"                      # or postgres, trino...
path = "dbt/data/warehouse.duckdb"

[consumption]                        # where those who only read the data read it from (07)
engine = "s3://labor-stats/warehouse.duckdb"   # a DuckDB file (path, https://, s3://) or an engine URL

code = "../src/labor_stats"          # the code package ("The code package"); without it, no code of its own

[consumption.connectors]             # an engine the framework does not know, by URL scheme (07)
"parquet+s3" = "labor_stats.connectors.parquet_s3:connect"   # a function of the code package

[consumption.readers]                # a storage of published editions it does not know, by URL scheme (07)
s3 = "labor_stats.readers.s3:read"

[observation.listers]                # a channel it cannot list, by the name a distribution gives (04)
shared-drive = "labor_stats.listers.shared_drive:list_files"

[delivery.targets.public-ftp]        # where a delivery sends an edition's files (04, 05): the environment's
channel = "sftp"                     # `folder` is built in; any other is a channel below
access = "open"                      # open, registration, agreement or internal
host = "ftp.example.org"
password = "env:PUBLIC_FTP_PASSWORD" # a credential only as env:VARIABLE, never written here

[delivery.targets.team-share]
channel = "folder"
access = "internal"
root = "{data}/delivered/team-share" # {data}: the product's data folder (the default root, outside git)

[delivery.channels]                  # a channel it does not have, by the name a target gives (05)
sftp = "labor_stats.delivery.sftp:send"

[conventions]                        # names of the convention columns in the organization's data (English defaults)
period_column = "reference_month"    # reference period (default: period)
cut_date_column = "snapshot_date"    # cut-off date (default: cut_date)
valid_from_column = "effective_from" # start of the reference tables' validity period (default: valid_from)
valid_to_column = "effective_to"     # end of the validity period (default: valid_to)
month_names = ["janeiro", "fevereiro", "…"]   # the twelve names `{month}` stands for in file patterns (04)

[dbt]
folder = "dbt"                       # macros/, generated/, dbt_packages/; dbt_project.yml lives in content/
project = "statera_labor_stats"      # dbt project name (default: the name, with _)
profile = "statera_labor_stats"      # (default: same)

[registry]
editions = "../publications"         # edition-by-edition register (default: ../publications)

[openlineage]
namespace = "org.example.labor-stats"   # (default: the project's namespace)

[page]
theme = "governance/themes/institute"   # the look of the catalog page (07)

[copilot]                            # optional (07)
model = "qwen2.5-coder:7b"
url = "http://localhost:11434"
context = 8192

[demo]                               # only for `statera demo`
editions = [                         # in order; each edition first releases the missing cuts (09)
  { product = "employment-flows", period = "2026-05" },
  { product = "monthly-earnings", period = "2026-03" },
]
```

The synthetic data of the demo comes from the products' `SyntheticSource` classes
(`synthetic.py` in each product's subpackage of the code package, run by `statera synthetic`, 05).

A function of the repository (a connector, a reader, a lister, a delivery channel) is named
`package.module:function`, a module of the code package; `path/file.py:function`, a file relative to
`statera.toml`, is still read.

Environment variables override the file where a value belongs to a computer or to a person, not to the
repository:

| Variable | What |
|---|---|
| `STATERA_ENGINE` | The engine to read (a URL with credentials **must not** go into git); `local` forces the local engine (07) |
| `STATERA_ROLE` | The role the person reads and decides as (09) |
| `STATERA_DATA`, `STATERA_REGISTRY` | Where the `data/` folders and the editions register go (tests, ephemeral environments) |
| `STATERA_CACHE` | Where published files are fetched to (default `~/.cache/statera`, 07) |
| `STATERA_PROJECT` | The content folder, instead of searching for `statera.toml` from the current folder |
| `STATERA_REQUIRE` | In CI: the legacy tools whose cases must run, not be skipped (`pspp,r`) |
| `STATERA_PSPP`, `STATERA_R` | The command that runs GNU PSPP and Rscript (a container with a pinned version) |
| `STATERA_COPILOT_MODEL`, `STATERA_COPILOT_URL` | The copilot's local model and its loopback address (07) |

Column names belong to the content and may follow the organization's own language and conventions; the
`[conventions]` section tells the framework which columns play the role of reference period, cut-off date and validity period (09).

The CLI only assumes a default product when the repository has a single dissemination product; with
more than one, `--product` is required (`run`, `resume`, `status`, `evaluate`).

**Names.** The repository name and the namespace **must not** carry the name of a department or
business unit: the organizational structure changes with every reorganization, and the statistical
products remain. A single repository holds the content (`content/`), the editions register
(`publications/`) and the studies and documentation that are not code (`docs/`, such as the
assessment of the current situation).

## Units

A **unit** is a product or a reference table. Its name is unique within the organization (lowercase and
hyphens) and forms part of the identifier (02). A product declares, in `product.odps.yaml`, its
**alignment** (`alignment`) and **visibility** (`visibility`) (09): dissemination, or internal
(source-aligned or aggregate), read by other products in released cuts.

| Type | Folder | Recognized by | What it typically has |
|---|---|---|---|
| Dissemination product (`alignment: consumer`) | `products/<name>/` | `product.odps.yaml` | everything below (its recurring queries live in `queries/`, with `product` naming it, 07) |
| Source-aligned internal product (`alignment: source`) | `products/<name>/` | same | descriptor, process, synthetic source, bronze contracts, staging models; cuts in `data/` |
| Aggregate internal product (`alignment: aggregate`) | `products/<name>/` | same | descriptor, process, silver contracts, models and rules, controls; cuts in `data/` |
| Reference table | `references/<name>/` | a `*.odcs.yaml` in the folder | CSV + contract with temporality (09) |

What several products share is an aggregate internal product, not a folder of common code: it has an
owner, an output contract, authorized consumers and cuts (09).

## Product layout

Inside a product, each file and folder is **named after what it holds**. A thing the product has only one
of is a file at the root of the product; a thing that comes in several has a folder. Whoever opens a
product reads what it has from the names, without knowing in which phase of the work each thing is made.

```
products/<name>/
├── product.odps.yaml     the descriptor: what the product is, its ports, distributions and consumers
├── owners.yaml           who answers for it, when it is not the shared owners
├── classification.yaml   the approved classification of each table the repository produces
├── calendar.yaml         cut-off and release dates of each edition
├── controls.yaml         controls across editions
├── series.yaml           the publication series
├── indicators.yaml       quality indicators and action plan
├── metrics.yaml          metrics over the product's tables
├── summary.md.j2         template of the edition's summary
├── tables/               <distribution>.yaml: the tables of each published spreadsheet (contracts, ports, approvals)
├── contracts/            one ODCS contract per table: <layer>/ for the engine, files/ for published files
├── headers/              evidence of what the published files really have
├── process/              process.yaml and what is generated from it (.bpmn, .svg, .html)
├── models/               dbt models
├── rules/                business rules, each with its cases
├── macros/               dbt macros of the product
├── checks/               cases/ and dbt-tests/ of the product's checks
└── data/                 what the runs produce, outside version control
```

A product only has what applies to it and what it already has content for (see "Product skeleton"). Its
Python is not here: `tasks.py`, `checks.py`, `synthetic.py` and whatever they import are in the product's
subpackage of the code package ("The code package"), and their tests with the repository's tests.

| Here | What | Schema |
|---|---|---|
| `product.odps.yaml`, `classification.yaml`, `owners.yaml`, `calendar.yaml` | descriptor; the approved classification of the tables the repository produces (03); the owners, when they are not the shared ones (`governance/shared-owners.yaml` answers for a product without the file); the calendar of a dissemination product is written by hand, that of an internal product is generated | ODPS 1.0 (profile 04); `classification`, `owners`, `calendar` |
| `process/` | `process.yaml`, the product's single process, and next to it what is generated from it: `process.bpmn`, the diagram `process.svg` and the viewer `process.html` | `process` (05) |
| `contracts/` | `*.odcs.yaml`, one per table, in a subfolder that says where the table is: `contracts/<layer>/` (`bronze`, `silver`, `gold`) for a table in the engine, built by a dbt node; `contracts/files/` for a table published in files, produced by someone else or by hand (`externalProduction`, `manualProduction`), such as the tables of a presentation spreadsheet. The layer is declared in the contract (`layer`, 04), and the folder agrees with it: bronze in a source-aligned product, silver in an aggregate one, gold in a dissemination one, which may also contract the silver tables it builds for its own gold (09). A document (a PDF, a slide deck, a workbook as a whole) is not a table and has no contract: it is a distribution of the product (04) | ODCS 3.1 (profile 04) |
| `models/`, `macros/` | dbt: `.sql`, or `.py` with pandas; legacy `.sps` or `.R` called by a `.py` | — |
| `rules/` | `<RN>/{rule.md,cases.yaml}` | `rule-cases` |
| `metrics.yaml` | metrics (07) | `metrics` |
| `controls.yaml`, `checks/` | controls; `checks/cases/<Check>.yaml`, the cases of each of the product's `Check` classes (05; the classes are in `checks.py`, in the code package) and `checks/dbt-tests/*.sql` | `controls` (06); check cases (05) |
| `series.yaml`, `summary.md.j2` | publication series and summary template (dissemination) | `publication-series` (06) |
| `indicators.yaml` | quality or service indicators | `indicators` (06) |
| `tables/`, `headers/` | `tables/<distribution>.yaml`, the tables of the spreadsheet that distribution publishes (04); `headers/<table>.yaml`, evidence of the published files (below) | `tables` |

### The GSBPM phases

The phases of GSBPM 5.1 organize the **work**, and the standard keeps them where the work is described,
not in the names of folders. Each step of a product's process declares its sub-process (`gsbpm: '6.2'`,
05), and so does each `Task` and `Check` class. The table below says what each phase asks of a product,
for whoever plans the work by phase; `statera.project.LAYOUT` holds the same correspondence.

| Phase | Asks for |
|---|---|
| 1 Specify needs | `product.odps.yaml`, `owners.yaml`, `classification.yaml`, `calendar.yaml` |
| 2 Design | `process/` |
| 3 Build | the product's subpackage of the code package (`tasks.py`, `checks.py`, `synthetic.py`) and its tests; for what is published outside the process, `tables/` and `headers/` |
| 4 Collect | the bronze contracts in `contracts/` (source-aligned product); `data/source/`, `data/bronze/` |
| 5 Process | `contracts/`, `models/`, `rules/`, `macros/`, `metrics.yaml` |
| 6 Analyse | `controls.yaml`, `checks/`; `data/checks/` |
| 7 Disseminate | `series.yaml`, `summary.md.j2`; `data/editions/` (dissemination) or `data/cuts/` (internal) |
| 8 Evaluate | `indicators.yaml`; `data/evaluation/`, `data/runs/` |

Cross-cutting: `governance/` (`roles.yaml`, `shared-owners.yaml`, ADRs, `processes/`),
`queries/`, `recipes/` (07), `dbt/` and `docs/` (generated documentation), all in `content/`.

There is a single dbt project, and it **must** have `dbt_project.yml`, `packages.yml` (generated by
`statera sync` with the path of the installed package, outside git) and `profiles.yml` at the root
of `content/` (next to `statera.toml`), so that the units' models, seeds and tests are inside the
project. `dbt/` holds only `macros/`, `generated/` and `dbt_packages/`.

## Python models and legacy code (SPSS and R)

A dbt model **may** be written in Python (dbt Python model, with pandas) when the transformation is
clearer that way. The `<model>.py` file sits in the same folder as the SQL models and **must**
isolate the rule in a pure function, `transform(inputs, variables) -> DataFrame`, called by
`model(dbt, session)`. This way, the Python model gets the same treatment as SQL: contract, tests,
group and access, lineage and execution by the process (`dbt:build`). Differences:

- names in `dbt.ref()` **must** be literals (dbt reads them from the code to build the lineage), and
  dbt variables arrive through the model's `config` in the `.yml` (`cut_date: "{{ var('cut_date') }}"`);
- dbt only runs *unit tests* for SQL: the rule cases of a Python model are run by the framework,
  calling `transform` (`statera rules test`, and the `rules` validation group);
- the rule is cited in the model's `meta`: `dbt.config(meta={"rules": [...]})`.

**Legacy SPSS syntax** runs without rewriting through **GNU PSPP**, called from a Python model
(`statera.legacy.pspp.run`). The only adaptation of the `.sps` is replacing file paths with
FILE HANDLEs (`GET FILE=records.` … `SAVE OUTFILE=result.`), which the framework defines with
the inputs written as `.sav`. The rule cases declare `requires: [pspp]`: without PSPP, they are left
not run (`not-run`); CI installs it and **requires** them (`STATERA_REQUIRE=pspp,r`). PSPP is not SPSS:
before its result replaces SPSS's, equivalence **must** be certified by a script that compares both
outputs on the same inputs.

**Legacy R scripts** run the same way, through `Rscript --vanilla`, called from a Python model
(`statera.legacy.r.run`). Inputs go as `.rds` and the framework defines, at the start of the script,
`inputs$<name>` (path of each input) and `output` (where to write the result): the adaptation is
replacing paths with `readRDS(inputs$records)` and `saveRDS(result, output)`. The framework
does not require R packages; those the script uses must be installed in the environment. The cases
declare `requires: [r]`.

## Product skeleton

Every product keeps each thing in the same place, so that whoever opens any product knows where to look.
The place exists **when there is something to put in it**: a product with no process, controls, series or
indicators yet simply has no such file, and no such folder. Nothing is created only to say that it is
empty. Conformance (08) says what each level still asks for.

A file may still say why it has no content, when that is worth recording next to the place itself:
`not_applicable: <reason>` (it does not apply to this product) or `not_accessible: <reason>` (it exists at
the producer and this repository cannot see it). Neither is required. A repository that only observes
what **someone else produces** (a ministry's public releases described by an observatory, an auditor, a
consultant) says the same in one place, the descriptor: `notAccessible` (04) maps the layers, the build
and the files of the skeleton (`calendar`, `process`, `controls`, `series`, `indicators`) to the reason. The catalog
lists what was declared, each with its reason, under "what the catalog does not hold".

| File | Dissemination | Internal (source-aligned or aggregate) |
|---|---|---|
| `calendar.yaml` | cut-off and release dates of each edition | **generated**: the cuts requested by the consumers' calendars, including through other internal products |
| `process/process.yaml` | the product's process (execution plan) | same |
| `controls.yaml` | controls across editions | controls of the load or of the cut, when the quality is not all in the contracts |
| `series.yaml` | publication series | **never**: an internal product is not disseminated |
| `indicators.yaml` | quality indicators and action plan | service indicators (delay, completeness) |

`headers/<table>.yaml` is the evidence `statera headers` keeps of what the published files of a
table really have: the header of one file per period, grouped into eras (runs of consecutive periods with
exactly the same header). Validation (group `headers`) fails where a contract says, for a period, columns
other than the ones read (04). A repository may keep a hand-written companion next to it
(`<table>.map.yaml`), which is not evidence and is not read by the framework.

`tables/<distribution>.yaml` describes, once, the tables of the spreadsheet that distribution publishes
(the dimensions and measures they share, and each table's tab and shape). It is their contract: the
framework derives from it the ODCS contract of each table, its output port and its approval (04), and
writes none of them. A product that publishes two spreadsheets has two distributions and two files.

The product template (`statera new-product <name> --alignment consumer|aggregate|source`) creates only
the descriptor and a README, and the product starts with
`conformanceLevel: 0` (draft, 08): `statera conformance` shows what is missing. Validation (group
`skeleton`) fails when a `not_applicable` or `not_accessible` has no reason, when an internal product has
a series, when the calendar of an internal product is not the generated one and when a product still has
a folder named after a GSBPM phase (`1-specify/` … `8-evaluate/`, the layout before 0.12).

## Data

Each unit **must** keep what runs produce in its `data/` folder, outside version control, in a folder
named after what it holds:

| Folder | What |
|---|---|
| `data/source/`, `data/bronze/` | what the extraction read and the immutable batches it wrote (09) |
| `data/work/<period>/` | files a task of the product writes for an edition, when it is not one of the below |
| `data/checks/<period>/` | results of the contracts, controls and tests of the edition |
| `data/editions/<period>/` | the package of each edition (dissemination product) |
| `data/cuts/<date>/cut.json` | the manifest of each released cut (internal product, 09) |
| `data/evaluation/<period>/` | the evaluation of the edition |
| `data/runs/` | the log of the runs: state, durations, OpenLineage events |

A task's own folder (`ctx.folder`, 05) follows the GSBPM phase of the task: the checks for phase 6, the
edition's package (or the cut) for phase 7, the evaluation for phase 8, `data/work/<period>/` otherwise.
With the `STATERA_DATA` variable, every `data/` folder moves to
`$STATERA_DATA/<products|references>/<unit>/` (tests, ephemeral environments). The engine stays where
`statera.toml` says.

## Generated files

They are not edited by hand; CI **must** fail if they are out of date:
`dbt_project.yml`, `dbt/generated/*.yml`, the `calendar.yaml` of internal products,
`**/process/*.bpmn`, `.github/CODEOWNERS` (at the repository root,
`[project] repository_root`). The diagram and viewer next to each process (`process/process.svg` and
`.html`) and the documentation in `content/docs/` (the catalog page, `catalog.html`, 07, and the catalog
in DCAT, `catalog.jsonld`, 04) are also generated, but not checked by CI;
`statera sync` regenerates them all except the documentation (`statera docs`).

Each generated file **must** start with the framework notice (`statera.generated`), as a comment in the
format's syntax (a JSON file, which has no comments, carries none). The notice says that the file is
generated, by which command, from which sources and how to change it. The content repository **must** mark the same files as
`linguist-generated=true` in `.gitattributes`, and **may** open them read-only in the editor
(`files.readonlyInclude` in VS Code). The `.bpmn` files are left out of that list, because people
draw in them and then import the change into the YAML.
