# 04 — Standards profiles

## ODCS v3.1 (contracts)

Beyond the official schema, every contract **must** have in `customProperties`:

| Property | Value |
|---|---|
| `layer` | `bronze` (source-aligned product, phase 4) · `silver` (aggregate product, phase 5) · `gold` (consumer-aligned product, phase 5) · `ref` (reference table). CI checks it against the product's alignment and the phase (09) |
| `urn` | Identifier in the namespace (02), equal to the computed one |
| `classification` | Four-dimension object (03); schema `classification-asset` |
| `dbtSource` / `dbtModel` / `dbtSeed` | dbt node that materializes the table |
| `manualProduction` (instead of the dbt node) | How the table is produced today, outside the process (e.g. a tab of a hand-built spreadsheet). Accepted only up to level 1 (08); the contract's server points to the published file (`type: custom`, `location`, `format`) |
| `externalProduction` (instead of the dbt node) | Same, for a table produced by **someone else**, whose process the repository does not see (a producer it only observes). Accepted only up to level 1 |
| `extraction` (bronze) | `{source, receivedAtColumn, sourceSystem}`: where and how the framework extracts, in incremental batches (09) |
| `partitionedBy` (aggregate silver) | Cut column (the `cut_date_column` of `[conventions]`, e.g. `cut_date`): the table keeps one set per cut (09) |
| `temporality` (ref) | `stable` · `validity` · `versioned` (09); optional `temporalNote` with the policy |
| `authority` (ref) | Who is the authority for the reference table (the national statistics office, a classification committee, a ministry…) |

Columns: `classification` (sharing: `broad` · `restricted` · `specific`) mandatory; `tags: [personal-data]` when applicable;
`relationships` (ODCS 3.1) for foreign keys to reference tables, which become dbt tests.
A coded column **may** declare what its codes mean in its own `customProperties`: `codes`, a mapping from
code to label (`{"1": "Man", "3": "Woman"}`). It is for the short lists that belong to one table; a
classification shared by several tables is a reference table. The catalog shows the codes next to the
column and searches their labels. The producer's own definition of the table (layout, data dictionary,
technical note) goes in the ODCS `authoritativeDefinitions` of the schema object, and the catalog links it.

### A table published over decades

A table that has been published for a long time changes: columns come and go, are renamed, the file
format changes. **One contract** still describes it, instead of one per format:

| Property | Where | Value |
|---|---|---|
| `periods` | column `customProperties` | The spans in which the published files have the column, in order: `{from, to, name, position}`. `name` is the header the column had in that span, when it is not the column's current name; `position` (from 1), where it came in the file, when that matters |
| `layouts` | contract `customProperties` | The formats the file went through, in order: `{from, to, format, definition, note}`, each with **how the file is read** in that span (below). `definition` is the producer's layout for that span, when it published one |

As with the coverage of a distribution, **what is still true has no end**: only the last span of a list
may omit `to`, and it then needs no update when a new period is published. A column that declares no
`periods` is in every file. Validation fails on periods that are not valid, of different kinds, out of
order or overlapping. The catalog shows, next to each column, when it is in the files and under which
names, and the formats of the file with their layouts; the library answers what a file of a given period
looks like (`contracts.columns_at(contract, "2010")`, `contracts.layout_at`).

The columns of such a contract **should** come from the published files themselves (the header of one
file per period), not from the producer's layout alone: the layout is often silent about a change, or
missing for some periods.

#### How a period's file is read

The catalog of a table published as files **must** be able to say how to open them, and that changes
along the years as the columns do: the separator, the encoding, how the lines end. A layout span
**may** declare it, in the vocabulary of the Data Package standard (resource `encoding`, Table Dialect,
Table Schema), so that any tool that knows the standard reads the same words:

| Field of a `layouts` span | Value |
|---|---|
| `encoding` | The character encoding of the file: `utf-8`, `latin-1`… |
| `dialect` | The Table Dialect: `delimiter` (one character), `lineTerminator` (`"\r\n"`, `"\n"` or `"\r"`), `quoteChar` (one character; empty: no quoting) and `header` (`false` for a file with no header row: the columns then take the contract's names, in the order of their `position`) |
| `decimalChar`, `groupChar` | The decimal mark and the thousands mark of the numbers (`","` and `"."` in a file that writes `1.234,50`) |
| `missingValues` | The texts that mean "no value" (a producer's own mark for "not classified", for example) |
| `compression` | The archive around the file: `7z` · `zip` · `gz` · `bz2` · `xz` · `rar` · `tar` · `none` |
| `innerPath` | The file inside the archive, by name or pattern (`*.txt`), when the archive holds others (a layout, a note) |

```yaml
- property: layouts
  value:
    - from: "2002"
      to: "2012"
      format: delimited text in a zip
      encoding: latin-1
      compression: zip
      dialect: {delimiter: ";", lineTerminator: "\r\n", quoteChar: '"', header: true}
      decimalChar: ","
      missingValues: ["{ñ class}"]
    - from: "2013"            # still true: no `to`
      format: delimited text in a 7z
      encoding: utf-8
      compression: 7z
      dialect: {delimiter: ","}
```

What a span declares is **followed** by the library that reads the files (07) and shown by the catalog
next to the span, for whoever opens the file with another tool. What it does not declare is read from the
file itself (the separator and the encoding from its beginning, the encoding by its first character that
is not plain ASCII). Validation fails on a declaration that cannot be followed (two characters for a
delimiter, an unknown encoding or compression) and, where the product keeps the evidence of the headers
(`statera headers`, which also records how the lines of each file end), on a span that declares another
delimiter, encoding or line terminator than the file read in it.
### Tables of a presentation spreadsheet

A dissemination spreadsheet holds **presentation tables**: a title, a header in two levels, subtotal
rows and, most of the time, one column per period, which grows with each edition. A contract of the
columns of a tab would change at every release. The contract describes the **logical table** instead:
one row per combination of the dimensions (the period is one of them), with the measures as columns.

A product **may** describe the tables of such a spreadsheet once, in `3-build/tables.yaml` (schema
`tables`), instead of writing one contract per table by hand:

| Field | Value |
|---|---|
| `prefix` | Short prefix of the identifiers: contract `gold-<prefix>-<id>`, table `<physical_schema>.<prefix>_<id>` |
| `spreadsheet` | `url` and `file` (what the file is called, in the repository's words); optionally `format` (default `xlsx`) and `channel` (one of the channels of a distribution, default `portal`) |
| `external_production` or `manual_production` | Exactly one: how the spreadsheet is made, as in the contract property of the same name |
| `classification`, `legal_basis` | The three dimensions (03) of every table of the spreadsheet, and the basis repeated in each approval. Each column takes the sharing level |
| `dimensions`, `measures` | The columns the tables share, each with `description` and `type` (`string`, the default of a dimension; `integer`, the default of a measure; `number`; `date`; `boolean`). A dimension or measure is described **once**, however many tables use it |
| `tables` | One entry per logical table: `tab` (the tab's name, where `{yyyy}`, `{mm}` and `{month}` stand for the period of the file: `"Flows - {yyyy}"`), `id`, `title`, `shape` (how it appears in the tab), `dimensions` (the key, in order), `measures`; optionally `notes` (what is true only of this table) and `descriptions` (a column described differently in this table) |
| `name`, `version`, `created`, `checked`, `physical_schema`, `tags`, `team`, `definitions` | Optional. `checked` says against which published spreadsheet the description was checked; `definitions` are the producer's technical notes (`authoritativeDefinitions`) |
| `usage`, `limitations`, `grain` | Optional sentences of every contract (`description.usage`, the start of `description.limitations`, `dataGranularityDescription`), in the repository's language. They **may** use `{tab}`, `{shape}`, `{checked}`, `{file}` and `{dimensions}` |

The framework writes **no sentence of its own** in a contract: every word in it comes from the
description. What it knows about the table in the spreadsheet goes in the contract's
`customProperties.presentation` (`{tab, shape, checked}`), which the catalog shows next to the table.
The tables are `gold`: the file is for dissemination products.

`statera sync` generates from the description:

- one contract per table, `5-process/contracts/<prefix>_<id>.odcs.yaml`, a generated file (01); the
  contract of a table that left the description is removed;
- the output ports, in `1-specify/product.odps.yaml`, and the approvals, in
  `1-specify/classification.yaml`. Those two files are written by hand, so the generated entries go
  **between two marker lines** that the repository puts once where the entries belong (inside
  `outputPorts` and inside `assets`). What is outside the marks is never touched:

```yaml
outputPorts:
  - name: microdata        # by hand
    ...
  # >>> generated by `statera sync` from 3-build/tables.yaml: edit that file, not the lines down to the mark below
  # <<< generated from 3-build/tables.yaml
```

Validation (group `generated`) fails when a contract, the ports or the approvals are out of date with
the description, when a marker line is missing, and when a table names a dimension or a measure the
file does not declare.

Quality: `quality` with metrics from the ODCS library (`rowCount`, `nullValues`, `invalidValues`…)
or SQL; checked by the framework at every edition.

## ODPS v1.0 (products)

Product `customProperties`: `alignment` (`source` · `aggregate` · `consumer`) and `visibility`
(`internal` · `public`), 09; `authorizedConsumers` (internal product, 09); `theme`, `frequency`
(`monthly` · `quarterly` · `semiannual` · `annual` · `biweekly` · `on-demand`), `purpose`
(`official-release` · `on-request` · `study` · `dashboard` · `internal-control`), `bases` (the datasets the
product is built on, in consumer-aligned products), `urn`, `process` (path to the product's process, `2-design/process.yaml`),
`conformanceLevel` (target, 08) and `legacyParity` (`done` · `in-progress` · `not-applicable` ·
`not-declared`); `sourceSystems` (source-aligned product); `distributions` (dissemination product
without a series): the list of files published today, in the DCAT vocabulary, each with `title`,
`format`, `url`, `updated` and, optionally, the `ports` it contains (see "Declared distributions" below);
`visualizations` (the dashboards, charts and query applications of a product with no dbt models) and
`notAccessible` (what the repository cannot see), both below. The `outputPorts` point to
contracts **of the unit itself** (port `customProperties`: optional `spreadsheetTab`;
`inSpreadsheet: false` leaves the port out of the xlsx, like microdata); the `inputPorts`, to contracts
of internal products and reference tables, and they define the dependencies between products (09).

## Declared distributions: channel, access and coverage

A distribution declared in the descriptor **may** also say where and since when it is published:

| Field | Value |
|---|---|
| `id` | Short identifier, unique in the product (`statera observe --distribution <id>`) |
| `channel` | `portal` · `ftp` · `file-share` (a shared drive or folder) · `open-data-portal` · `api` · `on-request` |
| `access` | `open` · `registration` (an account or password) · `agreement` (a signed instrument) |
| `coverage` | The **rule** of its temporal coverage: `start` (first reference period: `YYYY`, `YYYY-MM`, `YYYY-Qn` or `YYYY-Sn`), `frequency` (default: the product's), `end` (**only** for a series that is closed), `gaps` (periods never published) and `note` |
| `files` | Where each period's files are: a URL pattern, or a list of them when the naming changed |
| `download` | For a distribution that is **not** a series of files by period (one workbook with the whole series, rewritten at each update): the address the file is fetched from, or a list of them. Not needed when `url` already names the file |
| `lister` | Name of a lister of the repository, for a channel the framework cannot list |
| `ports` | The output ports (tables) the distribution carries. With `files` or `download`, it is what makes a table **readable**: the library fetches the table from the distribution that lists its port (07) |

The distributions of a product are the ways its tables are published, and their order is the product's
preference: when several carry a table and publish the period asked for, the library reads the first
declared and names the others.

The coverage is a rule, **never a list of what was published**: a live series has no `end` and nothing in
the repository is updated when a new period comes out. The declaration changes only when the rule does
(the series closes, moves, or gets a permanent hole). What the channel holds right now is not a fact of
the repository: `statera observe` lists the channel, compares it with the rule, prints where they
disagree (a period missing between the start and the last one published, a series declared closed that
is still growing, files before the declared start) and exits with an error; it writes nothing.

`files` tokens: `{yyyy}`, `{yy}`, `{mm}`, `{month}` (month names: `[conventions] month_names` in
`statera.toml`, default English), `{q}`, `{s}`; `{?}` (one character, `{??}` two) and `{*}` (any run
inside a path segment). A token that appears twice must repeat the same text. Matching ignores case.
`ftp://` and local paths are walked only where the pattern can match; `http(s)://` cannot be listed, so
each expected period is requested (HEAD), which needs a pattern without `{?}` or `{*}`. Any other
channel is a lister: `[observation.listers] <name> = "listers/file.py:function"` in `statera.toml` (or
the `statera.listers` entry point of a package), a function `(distribution, project)` that returns the
entries (`url`, and optionally `bytes`, `modified` and `download`: the address the file is fetched from,
when `url` is only the name the pattern describes, as in a shared drive whose files are known by an
identifier). A lister **may** take a third argument, `periods`: the periods the library wants (None:
all), so that it lists only their folders.

## Declared visualizations, known consumers and what cannot be seen

A product with no dbt models has nothing to hang an exposure on. Its dashboards, charts and query
applications are declared in the descriptor, `customProperties.visualizations`, each with `title`,
`visualization` (`dashboard` · `chart` · `application`, a tabulator or form that returns a table), `url`,
`tool`, `reads`, `updated` and, optionally, `access`, `coverage`, `ports` and `note`. `reads` is one of
the three read modes or `undeclared`, when the producer does not say what the visualization reads;
level 2 (08) does not accept `undeclared`.

What the files of each period really have is not taken on trust from the layout: `statera headers
--product <p> --table <t>` reads the header of one published file per period (the smallest that matches
the `files` of the distributions whose `ports` carry the table, or the patterns given with `--files`, for
example one file per year of a monthly series) and keeps it in the product, `3-build/headers/<t>.yaml`
(01). Validation then requires that, in every period read, the columns the contract gives through
`periods` are exactly the header of the file. A later run reads only the new periods (`--refresh` reads
all again, which is how a file the producer rewrote is noticed).

`customProperties.knownConsumers` lists who is known to read the published channels from outside the
process: a `library` that downloads them, another organization's `pipeline` that republishes them, an
`application` built on them, a recurring `publication` that cites them. Each has `title`, `consumer`
(one of the four), `url` and `distributions` (the `id`s of the distributions it reads) and, optionally,
`maintainer`, `reliesOn` (a list of what of the channel it depends on: server, folders, file names,
listing format, column names) and `note`. They read a distribution, not a table, so they cannot be dbt
exposures; the list is never complete, because what is public has readers nobody knows. The catalog
shows them under "How to access", and `statera observe` names the readers of a distribution that
disagrees with its declared coverage. Like every declaration, it holds what does not change with each
release: not the consumer's version, nor how many people use it.

`customProperties.notAccessible` maps what exists at the producer and the repository cannot see to the
reason. Besides the layers and the build, below, it takes the phases of the product (`calendar`,
`process`, `controls`, `series`, `indicators`), which then need no file of their own (01): `bronze` (the extractions), `silver` (the canonical entities), `gold` (the tables behind a
dashboard that publishes no file) and `build` (code, tests, environment). A dissemination product that
is only dashboards has no output port, and `gold` is where it says so; its declared visualizations count
as its means of access when it has no file to distribute. Together with the skeleton files that declare `not_accessible` (01), it is what the
catalog shows as "what the catalog does not hold".

## dbt `exposures` (consumers and visualizations)

Every consumer of gold tables is an `exposure`, with `meta.product` and `meta.sharing`. The
visualizations the public opens also declare `meta.visualization`:

| Field | Value |
|---|---|
| `visualization` | `dashboard` (BI: Power BI, Superset, Metabase…) · `chart` (static images on the portal) · `application` (a query application the public fills in) |
| `url` (native exposure field) | Where the public opens the visualization |
| `tool` | Tool or format |
| `reads` | `published-edition` · `cut-date` · `current` (the three read modes, 07). A visualization with `sharing: broad` **must** read `published-edition`, to show the same number as the spreadsheet |
| `updated` | When it is updated |
| `authors` (optional) | Credit to people: `name` and `unit` (07) |
| `charts` (`chart` only) | For each image: `title`, `port` (the output port with the chart's numbers as a table) and `alt_text` (WCAG 1.1.1; in Brazil, also e-MAG and Law 13,146/2015, art. 63) |

The generated catalog shows each product's distributions and visualizations under "How to access",
and the lineage links each visualization to its address.

## Frictionless Data Package 2.0 (editions and query outputs)

`x-statera` extension in the package: `product`, `urn`, `period`, `cutDate`, `codeVersion`,
`run` (OpenLineage run), `cuts` (cut and run of each internal product read), `extractions`
(source, system, cut-off date, batch, rows, hash), `references` (version, temporality, hash; 09), `series`,
`corrects` and `synthetic`. In each resource: `contract`, `urn`, `contractVersion`, `classification`,
`suppressedCells`. Query outputs carry the query, the version, the parameters and the SQL hash.

## OpenLineage 2-0-2

Run facet `statera_edition` with `product`, `period` and `cutDate`; the edition job
(`<product>.edition`) as parent of the task jobs (`<product>.<Task_…>`) and of the dbt models
(`dbt.<model>`). Events validated against the official schema before being written.
