<p align="center">
  <img src="assets/statera-logo.jpg" alt="Statera logo: a Roman steelyard balance. Standard and framework for data product repositories." width="560">
</p>

# Statera

**Statera** is a standard and a framework for data product repositories, designed for statistical
products: data, rules, processes and publications organized as data products, with contracts,
information classification, an executable process, statistical disclosure control and a register of
every published edition.

> *Statera* is the Roman steelyard: a measuring instrument with a calibrated, public weight.

<p align="center">
  <a href="#one-page-for-those-who-use-the-data"><img src="assets/readme/page-home.png" alt="The catalog page of the example: a menu in three questions (what you can ask, what there is, how it is made), six ways in (a number that is already defined, explore the data yourself, what was published, how a number is made, an example to start from, new here), and a table with the latest edition and the next one of each product." width="92%"></a>
</p>
<p align="center">
  <sub>Everything a repository declares, in one page to browse and search, made by <code>statera docs --page</code>.<br>
  This one is <a href="examples/foo-bar/content/docs/catalog.html">the example's</a>: a single file, to download and open in a browser.</sub>
</p>

The framework is **generic**: it knows no product. Everything that belongs to an organization (products,
reference tables, queries, recipes, governance) lives in the organization's **data repository**, which
declares Statera as a dependency. An improvement to the framework reaches everyone through a version
upgrade.

```
SPECIFICATION   specification/               formats, profiles, namespace, classification, levels, cuts
     │ implemented by
FRAMEWORK       src/statera/                 Python package + CLI · dbt package · CI workflow · templates (Copier)
     │ used by
DATA            <org>/content/               products · references · queries · recipes · governance
REPOSITORY      <org>/publications/          register of published editions
```

## Where to start

Statera does several things, and nobody needs all of them on the first day. Start from what you came to do:

| You came to… | Start with | Then |
|---|---|---|
| **read** the data of a repository | [Only reading the data](#only-reading-the-data): `statera doctor`, `statera docs --page --open` | [the library](#library), [asking in plain language](docs/asking-in-plain-language.md) |
| **describe what is published today**, as it is: a hand-built spreadsheet, another organization's releases | [Cataloging what is published outside the process](docs/cataloging-what-is-published.md) | conformance level 1 ([specification 08](specification/08-conformance-levels.md)) |
| **produce** a statistic: rules, process, editions | [the example](#example) (`statera demo`), then [one edition, step by step](docs/an-edition-step-by-step.md) | [starting a repository](#starting-a-data-repository) |
| **judge** whether to adopt it | [why a standard inside a framework](#why-a-standard-inside-a-framework) | [which standard for what](specification/04-profiles.md#which-standard-for-what) |

The words used everywhere (product, edition, cut, contract, control) are defined once, in
[specification 00](specification/00-concepts.md).

**In this page:** [what it gives you](#what-it-gives-you) ·
[why a standard inside a framework](#why-a-standard-inside-a-framework) ·
[installing](#installing) · [only reading the data](#only-reading-the-data) ·
[starting a repository](#starting-a-data-repository) · [example](#example) ·
[command line](#command-line) · [library](#library) · [documentation](#documentation)

## What it gives you

Every image below comes from the example repository in [`examples/foo-bar/`](examples/foo-bar/content/README.md):
the diagrams are the files the framework generates there, and the terminals show what the commands printed.

### A process you can read, and that is what runs

Each product has one process, written in YAML that mirrors BPMN 2.0 (`process/process.yaml`). From it the
framework generates the `.bpmn` (it opens in Camunda Modeler or bpmn.io), this diagram and a viewer; and
`statera run` executes **that same process**: the automatic tasks run, the gateways follow the outcome, and
the edition stops at each human task until someone completes it. Every task carries its GSBPM sub-process
and its expected duration, so the diagram also says how much human work an edition takes.

<p align="center">
  <img src="examples/foo-bar/content/products/bar/process/process.svg" alt="BPMN diagram of the monthly production of the product bar: a pipeline lane with the automatic tasks (compute the tables with dbt, check contracts and controls, generate the package) and a team lane with the human tasks (investigate a failure, review and approve the release, publish the package), each task with its GSBPM sub-process and duration." width="100%">
</p>

### Knowing who has to do what

The process stops at a human task and waits, even for days and on another computer. `statera status` says
where every product's edition is and which edition the calendar expects next; `statera tasks` is the work
list: the human tasks of every open edition, the role each belongs to, since when it waits, and the command
that takes it on.

<p align="center">
  <img src="assets/readme/tasks.svg" alt="Terminal: statera tasks lists the human tasks of the open edition bar 2026-02 (review and approve the release: waiting; publish the package: not reached), the role bar-team, and under To do now the command statera resume --product bar --period 2026-02." width="100%">
</p>

More: [One edition, from the cut-off date to publication](docs/an-edition-step-by-step.md)

### Lineage, and what a change reaches

The lineage is not drawn by hand: it comes from the contracts, the dbt models and the declared consumers,
with the layer and the classification of every table. `statera lineage --impact` answers the question that
comes before a change: which products are downstream, and which team to tell.

<p align="center">
  <img src="assets/readme/lineage.svg" alt="Data lineage by layer of the example: the source system Foo System, the bronze table, the silver models, the reference table of UFs, the gold tables of the products bar and baz, and their consumers (the monthly release and two cataloged queries); each table shows its classification and whether it has an ODCS contract." width="86%">
</p>
<p align="center">
  <img src="assets/readme/impact.svg" alt="Terminal: statera lineage --impact foo lists the two products affected by a change in foo (bar and baz), their tables by layer, their consumers, and the team to notify." width="72%">
</p>

### Documentation generated from the repository

`statera docs` writes the documentation from the metadata the repository already has, as ONE page for people
(`docs/catalog.html`, below: catalog, lineage, processes, rules, series, queries, metrics, recipes and what
each product lacks for its next conformance level) and one file for machines. Nothing says the same twice:
what a pull request reviews is the change to the sources. For those who work on the models, `statera docs --interactive` adds dbt's own browsable
page, where every table shows its layer, product, contract, URN, classification and owner next to its
columns and code.

`statera docs` also writes what the repository publishes as a DCAT 3 catalog (`docs/catalog.jsonld`,
[the example's](examples/foo-bar/content/docs/catalog.jsonld)): each public product, its distributions and
every published edition, in the vocabulary an open data portal harvests.

<p align="center">
  <img src="assets/readme/catalog.png" alt="The browsable catalog: the page of the table bar_uf_monthly, with its layer (gold), product, ODCS contract, URN, classification (broad, aggregated), business rules, owner, description and columns." width="92%">
</p>

### One page for those who use the data

`statera docs` puts the whole catalog in **one page**, the one door for an analyst: what there is
(products, tables and their contracts, published editions), what can be asked of it (recurring queries,
metrics, recipes) and how each number is made (business rules with their worked cases, the code in SQL,
Python, R and SPSS, the lineage, each product's process). It is a single file that opens from disk: no
server, nothing fetched from outside, and no data in it, only metadata and code. Everything is linked to
what it relates to, and one search covers names, columns, parameters and the text of rules and code. Its
first page is the image at the top of this README; this is the page of a table:

<p align="center">
  <img src="assets/readme/page-table.png" alt="The catalog page of the table gold.bar_uf_monthly: its layer, classification and product, what a row is, its use and its limitations, what to mind when reading it (it is aggregated; period is the reference period; cut_date is when the data was cut off), its seven columns with type and sharing, and the SQL and the Python that read it, with a copy button." width="92%">
</p>

More: [The catalog page](docs/the-catalog-page.md)

### A catalog of queries, with the SQL at hand

The questions people ask again and again become **cataloged queries**. Each one is a folder in
`queries/<theme>/<name>/` ([the example's](examples/foo-bar/content/queries/)) with its metadata
(`query.yaml`: what it returns, its parameters, its limitations, the classification of its output, its
owner), a test, and the SQL, written once over the products' tables and with the parameters as variables:

```sql
-- examples/foo-bar/content/queries/foo/uf-series/uf_series.sql
select
    period,
    uf_abbr,
    records,
    total_value,
    cut_date
from {{ ref('bar_uf_monthly') }}
where uf_abbr = '{{ var("uf", "SP") }}'
order by period
```

More: [A catalog of queries](docs/recurring-queries.md)

### Asking in plain language

The command line grew with the standard. With the optional copilot, someone who knows the question and not
the command asks in their own words; a language model **running on their own computer** finds the cataloged
query or writes the SQL, which is checked before anyone sees it, explained on request and run only after a
yes.

<p align="center">
  <img src="assets/readme/copilot.svg" alt="Terminal animation: statera copilot is asked how many records São Paulo had in 2026; it sets aside a cataloged query that does not answer, writes a SQL query over the gold table, lists what it assumed and what it reads, explains the query when asked, and after a yes prints the result, 412." width="100%">
</p>

More: [Asking in plain language (optional)](docs/asking-in-plain-language.md)

### Cataloging what is published outside the process

Not everything starts inside the framework. A spreadsheet still built by hand, or the releases of another
organization that the repository only observes, enter the catalog at level 1: a contract for each
published table (with the producer's own layout linked, and the meaning of each code next to its column),
where the public finds it (portal, FTP, shared drive, dashboards and query applications) and since when.

More: [Cataloging what is published outside the process](docs/cataloging-what-is-published.md)

### And, under all of it

- **Contracts for every table** (ODCS), checked against the data at every edition.
- **Information classification on every asset** and an open publication gate: a table is only published
  openly when its classification allows it, with statistical disclosure control (cell suppression,
  k-anonymity) applied where the table declares it.
- **Immutable cuts and a register of every published edition**: what was read, with which code version, and
  the hash of each file, so any published number can be reproduced and verified.
- **Business rules with executable cases**, in SQL and Python, and legacy SPSS and R code brought under the
  same process.
- **Quality indicators per edition**, with alerts that a person must acknowledge before approving.
- **A library to read it all** (Ibis): the catalog, the published editions, the cuts, and official metrics
  defined once.

## Why a standard inside a framework

Statistical production already has good standards; what is usually missing is having them **together, in
one place, checked by a machine**. Statera invents no format where a standard exists: it adopts the
standard and defines only a profile on top of it.

| For… | Statera adopts | and adds, as a profile |
|---|---|---|
| the contract of every table | [ODCS](https://bitol-io.github.io/open-data-contract-standard/) v3.1 | layer, URN, classification, the dbt node that builds the table |
| the description of every product | [ODPS](https://bitol-io.github.io/open-data-product-standard/) v1.0 | alignment, visibility, authorized consumers, target conformance level |
| the production process | BPMN 2.0 | a YAML mirror that is also the execution plan; the type, GSBPM sub-process and duration of each task |
| the phases of the work | GSBPM 5.1 | the sub-process of every task and check; what each phase asks of a product (the folders of a product are named after what they hold, not after the phase) |
| the transformations | [dbt](https://www.getdbt.com/) | the project and the tests of the business rules, generated from the products |
| what ran, on what | [OpenLineage](https://openlineage.io/) | the edition and the cut of every run |
| every published edition | [Data Package](https://datapackage.org/) 2.0 | the editions register: version, correction, hashes, code version |
| the catalog, for a portal to harvest | [DCAT](https://www.w3.org/TR/vocab-dcat-3/) 3 | generated: each public product, its distributions and every published edition with the hash of each file |
| a file published outside the process | Data Package (Table Dialect, Table Schema) | how the file of each span of periods is read, and what the codes of a column mean (`categories`) |
| who answers for what | CODEOWNERS | generated from the roles and owners the repository declares |
| reading the data | [Ibis](https://ibis-project.org/) | one catalog over DuckDB, PostgreSQL, Trino, Athena and others |

Where no standard describes something (the approval of a classification, a release calendar with a
cut-off date, a control across editions), the format is Statera's own, kept small, and the specification
says which vocabulary it borrows ([which standard for what](specification/04-profiles.md#which-standard-for-what)).
The two profiles are themselves JSON Schemas, the official one plus what Statera adds, so an editor holds a
contract or a descriptor to them as it is typed.

What that buys:

- **One way of doing it, for every product.** A new product starts from a template, and someone who knows
  one product of the organization finds their way in any other: same folders, same files, same commands.
- **Checked, not promised.** `statera check` validates every product against the standard in CI, without
  data: contracts, classification, processes, rules, lineage. What the standard asks for is either there
  or the build says what is missing.
- **Adopted gradually.** Four conformance levels (cataloged, reproducible, controlled, evaluated) let a
  team start by describing what it publishes today, even a hand-built spreadsheet, and `statera conformance`
  says what is left for the next level.
- **Generated instead of kept by hand.** The dbt project, the tests of the business rules, the BPMN, the
  CODEOWNERS, the calendars of internal products and the documentation are generated from the same
  metadata, so they do not drift apart; for the first four, CI fails when the file is out of date.
- **An improvement reaches everyone.** The rules live in the framework, not copied into each repository:
  a repository pins a Statera version and gets the next one by upgrading it.
- **Standard files, other tools.** A contract, a process, a run event and an edition are files in open
  formats, which the tools made for those formats can read without Statera.
- **People's decisions stay people's, and recorded.** Approving and rejecting are tasks of the process,
  recorded with the decision and when it was made; an alert of the evaluation has to be acknowledged by
  someone, with a note, before an edition is approved. The automation never takes these over.

## Installing

Requires [uv](https://docs.astral.sh/uv/). Works the same on Windows,
Linux and Mac. What you install depends on what you do:

| You… | Install | Gets you |
|---|---|---|
| only **read** the data (analysts, other teams) | `statera` | catalog, queries, metrics, recipes, published editions |
| **produce** it (the data team) | `statera[produce]` | dbt (the process) and Copier (`init`, `new-product`) |
| keep products with legacy **R** code | `statera[legacy-r]` | reading and writing `.rds` (R itself is installed apart) |
| keep products with legacy **SPSS** code | `statera[legacy-spss]` | reading and writing `.sav` (GNU PSPP is installed apart) |
| read a shared PostgreSQL, Trino or Amazon Athena engine | `statera[postgres]`, `statera[trino]`, `statera[athena]` | the Ibis backend |
| want to **ask in plain language** instead of remembering commands | `statera[copilot]` | `statera copilot`, with a model that runs on your computer ([Ollama](https://ollama.com), installed apart) |

In a data repository you rarely choose: its `pyproject.toml` lists only what reading needs, and the
production tools as dependency groups (`produce`, `legacy-r`, `legacy-spss`) that the commands which produce
install by themselves. Someone who clones the repository to query it never downloads dbt. The copilot is a
group too (`copilot`), installed the first time someone runs `statera copilot`.

The global command (optional) is installed once per computer; the data team, who creates repositories,
installs it with the production tools:

```bash
uv tool install git+https://github.com/Jaimenms/statera.git                              # to read
uv tool install "statera[produce] @ git+https://github.com/Jaimenms/statera.git"         # to produce
uv tool upgrade statera                                                                     # later, rarely needed
```

The global `statera` command does almost nothing by itself: inside a data repository it finds the
repository root and hands the command off to the Statera version that repository pins
(`uv run --project <root> statera …`; uv updates the environment when needed, adding the production groups
only for the commands that produce). Every repository keeps its own version, and a computer never runs old
rules by accident. Outside a repository (`statera init`) it runs itself. `uv run statera …` works too, with
nothing installed globally; CI uses that form (`uv run --all-groups statera check --all`).

## Only reading the data

Inside a data repository (no production tools needed):

```bash
statera doctor                                   # says where the data is read from, or whom to ask
statera query list
statera query run uf-series --param uf=SP --output result/
```

The data comes from the shared engine the data team declares in `statera.toml` (`[consumption] engine`);
`STATERA_ENGINE` overrides it, for example with credentials. Statera opens a DuckDB file (on a share,
https:// or s3://) and any engine Ibis knows (PostgreSQL, Trino, Amazon Athena, MySQL, Snowflake…).
Any other source (MariaDB, H2, Parquet in a bucket, an internal API…) is an extension of the organization,
not of Statera: a **connector**, a function that receives the URL and returns an Ibis backend, declared in
`statera.toml` (`[consumption.connectors]`) or shipped in a package (entry point `statera.connectors`).
Published editions are read from the series' publication storage (`files_url`: a share or https:// by
itself; S3 and others through a **reader**, the same kind of extension), with every file checked against
the hash in the register. See [specification 07](specification/07-consumption.md).

## Starting a data repository

```bash
statera init my-org --name example-stats --namespace org.example --organization "Example statistics"
cd my-org
statera doctor      # checks the computer and the repository, and says how to fix each problem
statera check       # validation, lint and fast tests: the repository starts out valid
```

Then create the products with `statera new-product <name>`. The README generated in the repository
explains the day-to-day workflow; in VS Code the same commands are available as tasks, and `statera doctor`
puts the schemas where the editor finds them (`.statera/schemas/`, the same path on Windows, Linux and Mac).

Inside a product, each file and folder is named after what it holds, and exists only when there is
something to put in it. This is `bar`, the dissemination product of the example:

```
products/bar/
├── product.odps.yaml     what the product is, its ports and consumers
├── owners.yaml           who answers for it, when it is not the shared owners
├── classification.yaml   the approved classification of each table
├── calendar.yaml         cut-off and release dates
├── controls.yaml         controls across editions
├── series.yaml           the publication series
├── summary.md.j2         template of the edition's summary
├── contracts/            one contract per table: <layer>/ in the engine, files/ published in files
├── process/              the process, and its diagram
├── models/               dbt models
├── rules/                business rules, each with its cases
├── checks/               the product's own checks and their cases
└── data/                 what the runs produce (outside git)
```

The GSBPM phases describe the work, not the folders: every step of the process and every check declares
its sub-process, and the specification says what each phase asks of a product
([01](specification/01-content-repository.md)).

## Example

[`examples/foo-bar/`](examples/foo-bar/content/README.md) is the smallest data repository that goes
through the whole cycle: a source-aligned product (`foo`), a dissemination product in SQL and pandas
(`bar`) and one computed by legacy SPSS and R code (`baz`). A fourth product, `qux`, is published by
another organization as files on its server: the repository only catalogs it, and the library reads it
from there (`cat.table("microdata.qux_records", period="2026-01")`).

```bash
cd examples/foo-bar
uv run statera demo
```

## Command line

Commands work from any folder of a data repository; `statera <command> --help` describes each one.

| To… | Commands |
|---|---|
| **read** the data | `doctor` (where the data comes from) · `docs --page` (the catalog as one page) · `query list\|show\|run` · `metric` · `recipes` · `files` (a table published as files) · `copilot` (ask in plain language) |
| **describe** what is published outside the process | `new-product` · `observe` (the declared coverage against the channel) · `headers` (what the published files really have) · `conformance` |
| **produce** an edition | `run` · `status` · `tasks` · `resume` · `cuts` · `evaluate` |
| **change** the repository | `sync` (regenerates the generated files) · `check` (what CI runs: validation, lint, tests) · `lineage --impact` · `docs` |
| **start**, or see it working | `init` · `new-product` · `synthetic` · `demo` · `clean` |

`check` is `validate` followed by lint and tests, and `sync` is `dbt`, `bpmn` and `codeowners` together:
each part can be run alone. `contracts` checks the contracts against the data in the engine, and
`rules test`, `query test` and `recipes test` run the cases of the rules, the queries and the recipes.

More: [`statera status` and `statera tasks`](docs/an-edition-step-by-step.md#statera-status-and-statera-tasks)

## Library

```python
from statera.consume import catalog

cat = catalog.open()  # the shared engine of statera.toml; engine="local" reads your own runs
cat.search(theme="formal-employment", layer="gold")
t = cat.table("gold.employment_flows_uf_monthly")  # Ibis table (current)
ed = cat.edition("employment-flows", "2026-06")  # what was published (local or files_url), hash verified
ed.table("net-change-by-uf")
ed.provenance
cat.table("microdata.flows", period="2024-01")  # made outside the process: fetched from its channel
cat.sheet("tables.flows_by_region", period="2026-10")  # a presentation table: the tab as published
```

## Documentation

The guides in [docs/](docs/README.md) hold what this page only names:

| Guide | What it covers |
|---|---|
| [One edition, from the cut-off date to publication](docs/an-edition-step-by-step.md) | An edition of the example through every task of its process, what happens when a control stops it, and what `statera status` and `statera tasks` show |
| [The catalog page](docs/the-catalog-page.md) | Where `statera docs --page` writes the page, a query's parameters as a form, and themes |
| [A catalog of queries](docs/recurring-queries.md) | The cataloged queries from the command line: the list, the SQL filled in, running one |
| [Cataloging what is published outside the process](docs/cataloging-what-is-published.md) | Describing tables the repository does not produce: where they are published, `statera observe`, `statera headers`, reading the files, `tables.yaml` |
| [Asking in plain language (optional)](docs/asking-in-plain-language.md) | The copilot: setting up the local model, what is checked before a proposal is shown, what it never runs |
| [Extending](docs/extending.md) | A product's own tasks, checks and synthetic sources, and what each module of the framework does, by GSBPM phase |

[specification/](specification/README.md): the concepts, file formats, ODCS and ODPS profiles, namespace,
classification, processes, controls, consumption, conformance levels and internal products. It starts
with a reading path by what you do, and it is versioned with the framework.

## Development

```bash
uv sync && uv run pytest -q && uv run ruff check .   # the dev group includes every extra
```

The framework tests depend on no organization. CI also runs the `foo-bar` example end to end and, where
available, the SPSS syntax (GNU PSPP) and the R scripts.

Every version has an entry in [CHANGELOG.md](CHANGELOG.md), with what a data repository has to do to
move to it (**Upgrading**); a test fails when the current version has none.

## License

[MIT](LICENSE). The JSON Schemas of the adopted standards in `src/statera/schemas/standards/` are copies of
the official ones and keep their own licenses.
