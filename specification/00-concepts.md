# 00 — Concepts

Every term the other chapters use, defined once. A chapter number in parentheses says where the term is
specified. Where another standard has a word for the same thing, it is named, so that someone who comes
from that standard finds their footing.

## The picture

```
source system ──► SOURCE-ALIGNED product ──► AGGREGATE product ──► DISSEMINATION product ──► the public
                  bronze tables              silver tables         gold tables
                  batches, then a CUT        one set per CUT       one EDITION per reference period
                  └──────────── internal: read by who they authorize ───────────┘
reference tables (ref) are read by all of them
```

A repository does not need the whole picture. One that only **describes what is published today** (a
spreadsheet built by hand, the releases of another organization) has dissemination products at level 1
and nothing to the left of them (04, 08).

## What there is

| Term | Meaning |
|---|---|
| **Data repository** | The git repository of an organization or statistical program: `content/`, `publications/`, `docs/` (01) |
| **Unit** | A product or a reference table: what has a folder, a name and owners (01) |
| **Product** | A statistic with an owner: its tables, their contracts, the rules that make its numbers and the process that produces it. Described by `product.odps.yaml` (ODPS: *data product*) |
| **Alignment** | What a product is for, in Data Mesh terms: `source` (extraction from a source system), `aggregate` (a canonical entity several products read) or `consumer` (09) |
| **Dissemination product** | A product with `alignment: consumer`: the one that publishes. The only kind that has a calendar of releases, a series and editions. Also called *consumer-aligned* |
| **Internal product** | A source-aligned or an aggregate product. It is not published: it releases cuts to the consumers it authorizes (09) |
| **Reference table** | A classification or a list of territories shared by every product: a CSV with a contract, in `references/` (09) |
| **Layer** | Where a table stands between the source and the release: `bronze` (as it arrived), `silver` (cleaned, row by row), `gold` (what is released), `ref` (reference tables). Declared in the contract; it follows the product's alignment (04) |
| **Contract** | What a table promises: what a row is, each column and its type, the classification, the quality rules. One ODCS file per table (04) |
| **Port** | A table as a product exposes it (output port) or reads it from another (input port); each names a contract. The input ports are the dependencies between products (ODPS: *input/output port*) |

## Time

| Term | Meaning |
|---|---|
| **Reference period** | The period a number is about: `YYYY`, `YYYY-MM`, `YYYY-Qn` or `YYYY-Sn` (ISO 8601 for years and months; the SDMX reporting periods for quarters and semesters). Called `period` everywhere |
| **Cut-off date** | The date up to which what arrived from the source counts. The same reference period gives another number at a later cut-off date, because records arrive late |
| **Batch** | What one extraction received since the previous one: immutable, each record stored once (09) |
| **Cut** | What an internal product releases for one cut-off date: an immutable manifest over the batches. Two consumers that ask for the same date read the same cut (09). Statistical offices call the same idea a *vintage* |
| **Edition** | What a dissemination product publishes for one reference period, computed from the cuts pinned at its cut-off date. A published edition is never changed; a correction is a new version of it |
| **Calendar** | The cut-off date and the release date of each edition (`calendar.yaml`); for an internal product, the cuts its consumers ask for, generated (01) |
| **Series** | What every edition of a product publishes, and under which policies (`series.yaml`, 06). DCAT calls it a *dataset series*, and each edition a dataset in it |
| **Editions register** | `publications/`: one Data Package per published edition, with the hash of every file, the cuts read and the version of the code (04) |

## The process

| Term | Meaning |
|---|---|
| **Process** | The one process of a product, `process/process.yaml`: a YAML mirror of BPMN 2.0 that is also what `statera run` executes (05) |
| **Task** | A step of the process. *Automatic*: a class runs it. *Manual*: a person does it and `statera resume` records the decision. *Semi-automatic*: a person decides and the class runs |
| **Await** | An event the process waits for (a cut released, a file arrived) |
| **Role** | A team, not a person (`governance/roles.yaml`). A lane of the process belongs to a role; the owners of a unit are roles (`owners.yaml`, the one place that says who answers for it), and `.github/CODEOWNERS` is generated from them |
| **GSBPM sub-process** | What kind of statistical work a task or a check is (`6.2`, `5.3-5.7`). The phases describe the work; they do not name folders (01) |

## What verifies what

Seven things are checked, at different moments. They are easy to mistake for one another:

| What | Declared in | When | A failure |
|---|---|---|---|
| **Validation** | the framework | `statera validate` (and so `statera check` and CI), without data | fails the pull request |
| **Contract quality** | the contract (`quality`, ODCS) | every edition, against the engine | fails the gate |
| **dbt tests** | generated from the contracts and from the rule cases; `checks/dbt-tests/` | every edition, when the models are built | fails the build |
| **Business rule** and its **cases** | `rules/<id>/rule.md` and `cases.yaml` | with the model (SQL) or by validation (Python) | fails the build or the validation |
| **Control** | `controls.yaml`: a `Check` class with its parameters | every edition, in the `Gate` task; it compares with the editions already published | `error` blocks the edition, `warning` is recorded (05, 06) |
| **Publication gate** | the classification of each table | when the edition's package is generated | the table is not published openly (03) |
| **Indicator** and its **alert** | `indicators.yaml` | every edition, before the human review | a person acknowledges the alert before approving, or the edition stops (06) |

Two words carry two meanings each. A **gate** is a task of the process that runs the controls (`Gate`);
the **publication gate** is the rule of classification that decides what may be published openly. A
**check** is a class a control names (`Check`); `statera check` is the command that runs what CI runs.

## Published outside the process

For a table the repository describes and does not produce (04):

| Term | Meaning |
|---|---|
| **Distribution** | One way the public gets the files of a product: where, in which format, since when (DCAT: *distribution*) |
| **Channel** | Where a distribution is: portal, FTP, shared drive, open data portal, API, on request |
| **Coverage** | The rule of which periods a distribution has (start, frequency, end when closed), never a list of them. `statera observe` compares it with what the channel holds |
| **Layout** | How the file of a table is read in a span of periods: separator, encoding, archive (Data Package: *table dialect*) |
| **Header evidence** | What `statera headers` read in the published files themselves, kept in `headers/`; the contract is held to it |
| **Presentation table** | A table laid out for people in a spreadsheet tab. Its contract describes the logical table: one row per combination of the **dimensions**, with the **measures** as columns (the words of SDMX and of the RDF Data Cube) |
| **Visualization** | A dashboard, a chart or a query application the public opens |
| **Known consumer** | Who is known to read a channel from outside: a library, another organization's pipeline |
| **Not accessible** | What exists at the producer and the repository cannot see, declared with the reason |
| **Lister**, **reader**, **connector** | The three extensions of a repository: a lister names the files of a channel the framework cannot list; a reader fetches from a storage it does not know; a connector opens an engine it does not know (07) |

## Reading the data

| Term | Meaning |
|---|---|
| **Engine** | Where the tables are: the local one production writes to, or the shared one those who only read use (07) |
| **Read mode** | Current (the tables as they are now), cut-off date (as they were at one cut), published edition (exactly what was released, hash checked), published files (the producer's file of a period) (07) |
| **Recurring query** | A calculation asked for again and again: parameterized SQL with metadata, a test, an owner and a status (07) |
| **Metric** | A number defined once, with the dimensions it may be broken down by (07) |
| **Recipe** | An example to start from, run in CI (07) |

## Governance

| Term | Meaning |
|---|---|
| **Classification** | Four independent dimensions of a table: `sharing` (who may receive it), `nature` (what it contains), `secrecy` and `disclosureControl`. On a column, `classification` is the sharing level alone (03) |
| **Approval** | The classification as the data protection officer approved it (`classification.yaml`). Validation requires that it matches the contract: whoever writes the contract does not approve their own classification |
| **Disclosure control** | What keeps a small group from being identified in a result: cell suppression in aggregates, k-anonymity in de-identified microdata (GSBPM 6.4) |
| **Authorized consumer** | A product, a query or a role an internal product allows to read it, with the purpose (09) |
| **Conformance level** | How much of the standard a product follows: 1 cataloged, 2 reproducible, 3 controlled, 4 evaluated; 0 is a draft (08) |

## Conventions of the files

- **Names of keys.** Inside a file of another standard (`*.odcs.yaml`, `product.odps.yaml`, a Data
  Package), Statera's keys follow that standard's style, camelCase (`conformanceLevel`,
  `disclosureControl`). In Statera's own files (`owners.yaml`, `calendar.yaml`, `query.yaml`…), keys are
  snake_case (`cut_date`, `legal_basis`). The same idea therefore has two spellings: `notAccessible` in
  the descriptor, `not_accessible` in a file of the product.
- **Names of units, ports and ids**: lowercase with hyphens (`employment-flows`). Table and column names
  belong to the content and follow the organization's own conventions.
- **What is still true has no end.** A span of periods (a coverage, a layout, the periods of a column)
  omits its end while it holds, so nothing in the repository changes when a new period is published.
- **A declaration holds what does not change with each release.** What the channel has today, the
  version of a consumer or how many people use something are observed, not declared.
