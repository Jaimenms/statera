# 07 — Consumption

Principle: **the same number, the same way, in any tool.** Consumption reuses the production
definitions (contracts, rules, metrics) instead of each analyst recomputing them.

Corollary: **reading needs nothing that producing needs.** Someone outside the data team installs only
`statera` (no dbt, no Copier, no legacy-code readers; 01, "Who installs what") and reads from a shared
engine; they never run the process to get the data.

A table is read from **where it is**. One the process produces is rows in an engine. One published
outside the process (`externalProduction`, `manualProduction`, 04) is in no engine the repository
knows: it is **files in a channel**, and reading it is fetching them ("Published files", below).

## Where the data is read from

Production writes to the local engine (`[engine]`, built by `statera run`). Those who only read use a
**shared engine** that the data team keeps up to date, declared in `statera.toml`:

```toml
[consumption]
engine = "s3://labor-stats/warehouse.duckdb"      # a DuckDB file: a path (network share), https://, s3://
# engine = "postgres://reader@db.example.org/stats"   # or any engine Ibis connects to
# engine = "athena://?s3_staging_dir=s3://results/statera/&region_name=us-east-1&work_group=analysts"
```

The engine read is, in order: the explicit choice (`catalog.open(engine=…)`, `--engine` in `statera query`,
`metric` and `recipes`), the `STATERA_ENGINE` variable (for a URL with credentials, which **must not** go
into git), `[consumption] engine`, and the local engine. `local` forces the local engine. A DuckDB file is
attached **read-only**; in the other engines, the reader's login and the generated grants are the
boundary. Every output records which engine it read (`engine` in the provenance). With no local engine
and no shared one, reading fails saying whom to ask; `statera doctor` reports it too.

### Connectors: other sources are an extension

Statera reads every engine through one interface, an Ibis backend (`ibis.BaseBackend`): what the
catalog, the queries and the metrics use. It opens by itself a DuckDB file and, through `ibis.connect`,
every engine Ibis has a backend for (PostgreSQL, Trino, MySQL, SQLite, Snowflake, BigQuery, Amazon
Athena…; each with its Ibis backend installed, e.g. `statera[athena]`). Any other source (MariaDB under its
own scheme, H2, Parquet files in a bucket, an internal API…) is **not** Statera's: whoever uses Statera adds
a **connector**, a function that receives the URL and the project and returns an Ibis backend:

```python
# content/connectors/parquet_s3.py: Parquet files in a bucket, <prefix>/<schema>/<table>/*.parquet
from urllib.parse import urlsplit

import ibis
from statera import contracts


def connect(url, project):
    parts = urlsplit(url)  # parquet+s3://bucket/prefix
    con = ibis.duckdb.connect()
    con.raw_sql("CREATE SECRET (TYPE s3, PROVIDER credential_chain)")
    for table in contracts.by_table(project):  # every table with a contract: gold.x, ref.y…
        schema, name = table.split(".")
        if schema not in ("silver", "gold", "ref"):  # what queries may read
            continue
        files = f"s3://{parts.netloc}{parts.path}/{schema}/{name}/*.parquet"
        con.raw_sql(f"CREATE SCHEMA IF NOT EXISTS {schema}")
        con.raw_sql(f"CREATE VIEW {table} AS SELECT * FROM read_parquet('{files}')")
    return con
```

The connector is chosen by the URL's **scheme**, from, in order:

1. the **repository**, in `statera.toml`, as a `file.py:function` of the content (validation checks that
   the function exists, without running it):

   ```toml
   [consumption.connectors]
   "parquet+s3" = "connectors/parquet_s3.py:connect"
   ```

2. an **installed package**, by its entry points in the group `statera.connectors` (one package serves
   every repository of an organization):

   ```toml
   [project.entry-points."statera.connectors"]
   h2 = "acme_connectors.h2:connect"
   ```

3. Statera's own behavior (DuckDB file, else `ibis.connect`).

A repository connector overrides a package's, and both override the built-in behavior for their scheme.
The connector **must** open the source read-only, and **must not** take credentials from the URL
written in `statera.toml` (use `STATERA_ENGINE` or the source's own credential chain). `statera doctor`
shows which connector opened the engine.

**Published editions** are read from the local publication folder or, when it is not there, from the
publication storage declared in the series (`files_url` in `series.yaml`, with `{period}` and optionally
`{product}`). By itself, Statera reads a network path, `file://` and `https://`; any other storage (S3, GCS,
Azure Blob, an internal service…) is a **reader**, an extension in the same way as the connectors: a function
`read(url, project) -> bytes`, chosen by the URL's scheme, from the repository (`[consumption.readers]` in
`statera.toml`) or from an installed package (entry points `statera.readers`):

```python
# content/readers/s3.py, declared as: [consumption.readers] s3 = "readers/s3.py:read"
from urllib.parse import urlsplit

import boto3


def read(url, project):
    parts = urlsplit(url)
    return boto3.client("s3").get_object(Bucket=parts.netloc, Key=parts.path.lstrip("/"))["Body"].read()
```

Whatever reads the file, it is checked against the hash in the editions register, so a file changed after
publication is refused.

Partitioned tables (cuts of internal products, 09): the released cuts are recorded where the data is
produced. Read from a shared engine, the cut **must** be given explicitly.

## Recurring queries

```
queries/<theme>/<slug>/
├── query.yaml        schema `query`: id in the namespace, the five catalog axes (theme, product,
│                     bases, frequency, purpose), typed parameters, rules, limitations,
│                     output classification (with disclosure control), owner, status, version
├── <slug>.sql        dbt analysis (file name = slug with underscores): ref() and var('<parameter>', default)
└── test.yaml         schema `query-test`: synthetic inputs per ref, parameters, expected output
```

- Every recurring query lives in `queries/<theme>/<slug>/`, including the ones that serve a single
  product: the `product` axis says which (the lineage and the documentation group it with that product;
  `governance/shared-owners.yaml` may give its review to the product's team). A
  `products/<p>/queries/` folder fails validation.
- `statera query show|run <id> --help` explains one query: what it answers, each parameter (type, format,
  required or default), limitations, output classification and commands to copy (Python:
  `statera.consume.queries.describe`). A missing or undeclared parameter points to it.
- `statera query show <id> [--param name=value]` prints the plain SQL that `statera query run` executes:
  `ref()` resolved to the engine's tables and `var()` to the validated parameters (defaults where not
  given), with a header line naming the query, its version and the parameters; `run --output` saves it
  as `query.sql` next to the result (Python: `statera.consume.queries.compiled_sql`).
- Parameter types: `period`, `date`, `cut`, `ibge-code`, `uf`, `integer`, `short-text`. Values
  are validated by type **before** reaching the SQL; an undeclared parameter is rejected.
- Queries only read silver, gold and ref (never bronze or staging).
- Running a query needs no dbt: `ref()` is resolved by the same rules the generated `dbt_project.yml`
  gives dbt (schema by layer folder, seeds in `ref`, name = file name). Validation **must** fail when a
  model read by a query overrides its schema or alias, so that both resolutions never diverge.
- The output goes through the disclosure control of `output_classification`; when written to a file,
  it goes out with a provenance Data Package.
- Status (`status`): `exploratory` → `cataloged` → `certified` → `deprecated`.
- `authors` (optional, `name` and `unit`): credit to people, beyond the `owner` role, including those
  outside the data team. It goes into the output as `contributors` (role `author`) of the Data Package.

## Metrics (`<unit>/metrics.yaml`)

An own format, with the words of the dbt semantic layer (MetricFlow) and not its files (04): `simple` (`aggregation` of an `expression`,
with the possible `sources` and the `dimensions` each source allows) and `ratio` (`numerator` and
`denominator`, times a `factor`). Aggregations: `sum`, `average`, `count`, `min`, `max`. The framework
picks the first source that covers the requested dimensions. Filters go as engine parameters.

## Recipes (`recipes/`)

`.py` files in cells (`# %%`) or `.sql`, with a `Recipe:`, `Layers:`, `Classification:` header.
They **must** be run in CI against synthetic data.

## Library

`statera.consume.catalog` (Python, on top of Ibis) with four read modes and provenance in every output:

| Mode | Question | Source |
|---|---|---|
| current | "What is the latest data?" | silver and gold in the engine |
| cut-off date | "What did it look like in the July 20 extraction?" | bronze partition; silver/gold only if the engine keeps that date |
| published edition | "What number was published?" | the edition's file, with the Data Package hash verified |
| published files | "What does the producer's file of that period hold?" | the files of the distribution that carries the table, fetched from its channel |

The library **must** show the classification and warn when reading what is not broad; it is not a
security boundary. An R library (dbplyr) would follow the same logic.

## Published files

A table made outside the process is published as files: on an FTP server, behind an HTTP address, in a
shared drive; one or several per reference period, often inside an archive, sometimes one workbook for
the whole series. The same call that reads a table of the engine reads it:

```python
cat = catalog.open()
cat.files("microdata.flows")  # what the channel holds: period, file, size
t = cat.table("microdata.flows", period="2024-01")  # an Ibis table, as lazy as any other
t = cat.table("microdata.flows", periods=("2019", "2021"), file="*NORTH*", origin=True)
cat.sheet("tables.flows_by_region", period="2026-10")  # a presentation table: the tab as published
for f in cat.published(product="flows", distribution="release-files", period="2018-03"):
    f.fetch()  # any file of any distribution: a local path
```

What makes a table readable is declared in the descriptor (04): a distribution lists the table's port in
`ports` and says where its files are (`files`, or `download` for one file with the whole series). The
library **must**:

- list the channel only for the periods asked for, and fetch only the files that answer them (`file`
  keeps those whose name matches; a year asks for every file dated inside it), into a **local cache**
  (`$STATERA_CACHE`, else `~/.cache/statera`), one copy per address, fetched again only when the channel
  says another size or `refresh` asks; a fetch is whole or not at all, and a failure of the network is
  tried again;
- refuse to fetch more than `max_mb` (default 1024) without being told to, saying the files and their
  sizes: a period of microdata may be many gigabytes;
- open the file the way the **layout of its period** declares (04, "How a period's file is read") and,
  for what the layout does not declare, the way the file itself shows;
- return the **contract's columns**, in the contract's order and with its types, whatever each period's
  file calls them (`periods`): a column the period does not have is NULL, a text that is not a value of
  the column's type is NULL, texts are trimmed; a column of the file that the contract does not describe
  for the period is kept after the contract's, and warned about. `raw=True` gives the files as they are;
- when several distributions carry the table and publish the period, read the **first declared** and
  name the others in a warning; `distribution` chooses.

Archives: `.zip`, `.gz`, `.bz2`, `.xz` and tar are opened with the standard library; `.7z` (and what
else it opens) with the `7z` program or, where it is not installed, the `py7zr` package. A file is told
by its name and, when the name does not say, by what is inside. The extra `statera[files]` brings the
readers of the less common formats (`.xls`, `.ods`, `.rds`, `py7zr`).

A **presentation table** (04) is the exception that the mode makes visible: its contract describes the
logical table, and the published workbook holds a tab laid out for people. `cat.table` says so, and
`cat.sheet` returns the tab the contract names, every cell, no header guessed; when the contract names
several, because the workbook spreads the table over them, it returns one frame per tab, with the tabs
that period's workbook has.

A channel the library does not know is an extension, like an engine it does not know: a **reader**
(`[consumption.readers]`, entry point `statera.readers`) fetches a scheme, and a **lister**
(`[observation.listers]`) names the files of a channel that cannot be listed, with the address each one
is fetched from. `statera files <table> --period … [--fetch]` does the same from the command line, and
`statera files --cache` and `--clear-cache [extracted]` say how much the cache holds and empty it (what
is taken out of an archive is many times its size).

## Copilot (optional)

`statera copilot "<question>"` answers a question in plain language with what to run. It is a convenience
over everything above, not another way to compute a number: it is installed apart (extra and dependency
group `copilot`) and nothing else depends on it.

**The model runs on the person's computer.** It is served by [Ollama](https://ollama.com) on a loopback
address; an address that is not local is refused, and the framework has no client for a hosted model. The
catalog and the values of the data that the model sees therefore never leave the computer.

```toml
[copilot]                            # all optional
model = "qwen2.5-coder:7b"           # any model the local Ollama has (STATERA_COPILOT_MODEL, --model)
url = "http://localhost:11434"       # loopback only (STATERA_COPILOT_URL)
context = 8192                       # context window, in tokens
```

**What it answers with**: a cataloged query (`statera query run`) or an official metric (`statera metric`)
when one returns exactly what was asked; another command (status, run, validation…) when the request is
about operating the repository; and, when nothing cataloged returns what was asked, a SQL query of its own
over the cataloged tables. It may also ask back, or explain what a card says.

**What it knows** is built from the repository at each start, with nothing to index or keep up to date: one
card per command (from the command line itself), per table (its contract: purpose, columns, classification,
the grain of a row), per cataloged query, per metric and per product.

**How it decides**: in small steps, each one held by the model server to a JSON schema built from the
repository, so that a small local model cannot write what does not exist:

1. it **chooses** what answers, among the ids of the cards (a repository too big to list is first searched
   by the words of the question, and the model may ask for another search);
2. it **fills in** only what it chose, seeing only that card: the parameters a query declares, the dimensions
   a metric's sources allow, the options the command has, or the SQL. It also says whether the query really
   returns what was asked (if not, it chooses again without it), and a flag it turned on is kept only when,
   asked again, the request asks for what the flag does;
3. the result is **checked** before a person sees it; what fails goes back to the model with the reason:

| Proposal | Must |
|---|---|
| a command | be accepted by the real command line; name a query, a metric and a product that exist, with parameters valid by their declared type |
| SQL | be one statement, a `SELECT` with nothing that writes and no function that reads files; read only tables with a contract that the role may read (`authorizedConsumers`, as in the catalog); be accepted by the engine (`EXPLAIN`: it binds columns and types without reading the data); filter by values the column has |

To check that last point the copilot looks a value up in its column, and tells the model what the column
holds when the value is not there (the code that goes with a name, for instance). It never looks at a
personal column, and in a table that is not for broad sharing it only shows values that several rows share.

SQL that counts the rows of an aggregated table (`count(*)` where a row is a group) is valid and usually
not what was asked: the model is asked once whether it means it. An answer in SQL names the tables read
and repeats their classification warning, as `cat.table` does; it does **not** go through disclosure
control (as raw SQL in the library does not): a number that will be shared belongs in a cataloged query.

**What it may run**:

| The command… | Examples | Runs |
|---|---|---|
| only reads | `query`, `metric`, `status`, `validate`, SQL (the engine is opened read-only) | after a yes; `--yes` gives it in advance |
| produces or changes | `run`, `sync`, `docs`, `new-product` | after a yes, asked every time; never without a terminal |
| records a person's decision, or deletes | `resume`, `--approve`, `--force`, `clean`, `demo` | never: shown for the person to run |

Where it asks, the person may also reply `?`, to have the proposal explained part by part from the cards
of what it names (the command and its query, metric or product; the tables of a SQL query), or `e`, to
edit it. An edited command or SQL query goes through the checks above and is shown again as what it now
is, under the same table: an edit that turns a query into `resume` is not run. Two of those checks become
cautions in SQL the person wrote, who decides knowing them: a value the data does not have, and the count
of the rows of an aggregated table.

The human tasks of a process stay human: the copilot can say how to approve an edition, never approve it.

## The catalog page (`statera docs`)

`statera docs` writes `docs/catalog.html` (01, "The generated documentation"): the whole catalog as ONE page,
to browse and to search, with the DCAT catalog beside it; `statera docs --page` writes the page alone.
It is the one door for someone who analyzes the data (`--open` also opens it in the browser).

- **What it shows**, in three questions. *What you can ask*: the recurring queries, the metrics and the
  recipes. *What there is*: the products (calendar, published editions, who may read an internal one) and
  the tables (what a row is, each column, the classification, what to mind when reading it: the same notes
  the copilot is shown). *How it is made*: the business rules with their cases, the code (SQL, Python and
  the R and SPSS they call) and the lineage. It also has the vocabulary every product shares (edition,
  cut-off date, classification, disclosure control) and the commands of someone who only reads.
- **One file, nothing fetched.** It opens from disk, with no server, and loads nothing by address (no
  script, style or font). It holds metadata and code, never data: the rows shown under a rule or a query
  are their synthetic cases.
- **A view, not a source.** It is built by the loaders the commands use, so it says what they do. It lives
  in `target/` (outside git): the Markdown in `docs/` remains what a pull request reviews. For a machine,
  `statera docs` also writes what is public as a DCAT catalog, `docs/catalog.jsonld` (04).
- **Written elsewhere when asked.** `--output <file>` writes it to another file instead: the folder an
  intranet serves, or `docs/catalog.html` for a repository that chooses to keep its page in git (a path
  with no extension is a folder, and the page is `catalog.html` in it). Kept in git, it is a generated
  file like the rest of `docs/`, written again by the same command, and what it says of the calendar is
  of the day it was written.
- **A query is filled in as `statera query show` fills it.** Each parameter is a field, validated by the
  declared type, with the declared default; the page gives the plain SQL, the command, and the call in
  Python, R and PSPP (in R and PSPP, Statera runs the query and the script reads `result.csv`: the
  disclosure control stays in one place). A query **must not** be copied while a value is missing or
  invalid. The values go in the address, so a filled-in query can be sent to someone.
- That is possible when the SQL is only `ref()` and `var()` with literal arguments. A query whose SQL
  depends on a parameter (`{% if %}`, a filter on `var()`) is shown as written, with the command that
  fills it.
- **A metric** offers the dimensions its sources allow and one period or a range, and gives the command and
  the Python call; a combination of dimensions no source allows is refused there, as in the command.
- **Search** over names, identifiers, columns, parameters and the text of rules and code: every word
  must be there, accents and case aside.
- **The lineage needs the production tools** (it is drawn from the dbt project). Without them the page is
  still written: it says so, shows the drawing `statera docs` last left in `docs/`, and leaves out what
  each table is made from.

### The look of the page

The page is made to be put where an institution's people look for things (an intranet, a shared folder),
so its look is chosen when it is made: `statera docs --page --theme <folder>`. Without `--theme`, the look
is the repository's own (`[page] theme = "<folder>"` in `statera.toml`, a path from the content folder;
`statera validate` checks it) or, when it declares none, the framework's. `--theme default` gives the
framework's whatever the repository declares.

A **theme is a folder**, reviewed and versioned like the rest of the repository:

```
<theme>/
├── theme.toml    what is said and how it looks; every key is optional
├── logo.svg      the images theme.toml names (svg, png, jpg, webp, gif; ico for the favicon)
└── theme.css     optional: CSS added after the page's own, for what the keys do not reach
```

| Key of `theme.toml` | What it changes |
|---|---|
| `name` | The name on the bar and in the browser's tab, instead of the repository's |
| `notice` | A strip above every page (e.g. "Internal use") |
| `footer` | A line at the foot of every page (who keeps the catalog, whom to ask) |
| `mode` | `auto` (light or dark, as the reader's system asks; default) · `light` · `dark` |
| `favicon` | The icon of the browser's tab |
| `[logo]` `file`, `dark`, `alt`, `height`, `alone` | The logo on the bar; another one for the dark mode; its height in pixels (12 to 120); `alone = true` when the logo already says the name |
| `[colors]` | `background` · `surface` · `sidebar` · `text` · `muted` · `border` · `accent` · `accent_soft` · `header` · `header_text` · `code_background` · `warning` · `warning_soft` |
| `[colors.dark]` | The same keys, for the dark mode |
| `[fonts]` `text`, `code` | The font families (they must exist on the readers' computers) |
| `[home]` `title`, `lead` | The first page, in the institution's words |
| `[[links]]` `label`, `url` | Links on the bar (back to the intranet, who to ask): `https://`, `mailto:` or a path of the same site |

- Everything goes **inside** the page: the images as data, the CSS as text. The page stays one file that
  fetches nothing. (A `theme.css` that names an address, a font of the intranet for instance, is the
  institution's choice: the page then asks for it.)
- A theme that gives only light colors keeps the framework's dark ones, with its own `header`;
  `mode = "light"` keeps the page light for everyone. `accent_soft`, when not given, is derived from
  `accent` over the background.
- In `theme.css`, the page's CSS variables (`--accent`, `--bg`, `--panel`, `--line`, `--ink`…) are what a
  theme can rely on from one version to the next; the class names may change.
- A theme is refused, with the file and the key, when it has an unknown key, a color or a font that is
  more than a color or a font, an image outside its folder or over 512 kB, a link that is not an address
  or CSS that would end its own block: what a theme writes ends up in a page other people open.
- The texts of the page itself are in English; what the repository declares (descriptions, rules, titles)
  appears in the language it was written in.

## Contribution and authorship

Consumption evolves with contributions from people outside the data team (InnerSource model):

- **Entry points without git:** issues "New query proposal" and "Contribute an analysis, a
  calculation or a chart"; curation turns them into a pull request.
- **Destinations:** cataloged query (recurring calculation), recipe (executable step by step) or
  declared visualization (`exposure` with `meta.visualization`, 04).
- **Authorship:** `authors` in the query, `Authors:` in the recipe header and `meta.authors` in the
  visualization, published only with consent.
- **Browsable catalog:** the catalog page above, for those who use the data; and, for those who work on
  the models, `statera docs --interactive`, which generates `dbt docs` as a single page, with search,
  lineage and each table's `meta` (product, contract, URN, classification), generated from the
  contracts.
