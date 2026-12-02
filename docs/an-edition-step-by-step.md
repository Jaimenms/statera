# One edition, from the cut-off date to publication

This guide takes one edition through its process, on the path where everything goes well and on the one
where a control stops it; it is for the team that produces a product.

Back to the [README](../README.md).

This follows the February 2026 edition of the product `bar`, of the example, through every task of its
process: the machine's part, the two moments in which a person decides, and the publication. The outputs
are what the commands printed (`…` shortens a folder of this computer).

<p align="center">
  <img src="../examples/foo-bar/content/products/bar/process/process.svg" alt="The process of the product bar: in the pipeline lane, the calendar cut-off date, the wait for the cut of foo, compute the product tables, check contracts and controls, generate the package; in the team lane, investigate the failure (the exception), review and approve the release, publish the package, edition published." width="100%">
</p>
<p align="center">
  <img src="../assets/readme/edition.svg" alt="Terminal animation of the whole edition: statera run releases the cut of foo, computes the tables of bar, checks contracts and controls (one warns that January was revised), generates the package and stops at the human task Review and approve the release; a first statera resume approves it and the process stops at Publish the package; a second statera resume publishes it and the edition is done." width="100%">
</p>

| In the diagram | Who | What happens |
|---|---|---|
| Calendar cut-off date | — | the edition starts: `statera run`, by a person or by the organization's scheduler |
| foo cut available | pipeline | the edition waits for the cut of the product it reads and pins it; with `--with-dependencies`, that cut is released first (extract, check the bronze contract, mark the cut) |
| Compute the product tables | pipeline | `dbt build`: the models and their tests |
| Check contracts and controls across editions | pipeline | the ODCS contracts against the data, then the product's controls; a failure takes the other way out of the gateway |
| Generate xlsx, summary and Data Package | pipeline | the edition package, with disclosure control applied |
| Review and approve the release | **a person** of `bar-team` | the process stops and waits for the decision |
| Publish the package | **a person** of `bar-team` | completing the task runs the publication and records the edition |
| Investigate the failure | **a person** of `bar-team` | only when a control fails: the edition is blocked there |

**1. The edition is started, and the machine goes as far as it can.**

```
$ statera run --product bar --period 2026-02 --with-dependencies
[statera] Edition bar 2026-02 — cut-off date 2026-03-10 — process products/bar/process/process.yaml
[statera]   cut 2026-03-10 pinned: foo (run 339f3fd0)
[statera] Task_Transform — Compute the product tables (dbt build)
[statera]   dbt build: PASS=11 WARN=0 ERROR=0 SKIP=0 NO-OP=0 REUSED=0 TOTAL=11
[statera] Task_Controls — Check contracts and controls across editions
[statera]   ODCS contracts: 19 checks on 3 contracts, at cut 2026-03-10
[statera]   [warning] CK-01 Revision of already released reference months: 6 key(s) revised beyond tolerance: records 34 -> 38 (11.8%); records 103 -> 123 (19.4%); records 23 -> 31 (34.8%)
[statera]   [ok] CK-02 No records lost between editions: 7 key(s) released before: none lost records
[statera] Task_Package — Generate xlsx, summary and Data Package
[statera]   package: products/bar/data/editions/2026-02 (version 1.0.0; 0 cells suppressed)
[statera] Awaiting 'Review and approve the release' (bar-team). Complete it with: statera resume
```

It stops at the first human task and saves its state: nothing is published yet, and the review can happen
tomorrow, on another computer. (The lines of the cut of `foo`, released first, are in the animation.)

**2. The team sees it is its turn, and looks at what was produced.** `statera tasks` lists the task for
`bar-team` with the command that completes it ([in the README](../README.md#knowing-who-has-to-do-what)); `statera status` says
how the edition got there, and the control that warned is what the reviewer has to judge:

```
$ statera status --product bar --period 2026-02
bar 2026-02 (cut-off date 2026-03-10): waiting, pending: Task_Approve
  Event_Cut              ok
  Task_Transform         ok
  Task_Controls          warning
  Task_Package           ok
```

The package to review is in the folder the run printed: `bar-2026-02.xlsx`, `by-uf.csv`,
`change-by-uf.csv`, `summary.md`, and its metadata, `datapackage.json` and `ckan.json`.

**3. A person approves.**

```
$ statera resume --product bar --period 2026-02
[statera] Task_Approve — Review and approve the release: approved
[statera] Awaiting 'Publish the package' (bar-team). Complete it with: statera resume
```

`statera resume --reject` records a rejection instead, and the process follows the "no" of the gateway,
back to the review. When the edition's evaluation has indicators in alert, approving requires
`--acknowledge-alerts "<why the edition goes on>"`, and the note is published with the edition.

**4. A person publishes.** The last task is semi-automatic: the person decides, the framework does it.

```
$ statera resume --product bar --period 2026-02
[statera] Task_Publish — Publish the package: approved
[statera]   registry: …/registry/bar/2026-02.datapackage.json (series page: …/registry/bar/README.md)
[statera] Edition bar 2026-02: done (Edition published).
```

**What is left.** The edition is in the editions register (in a data repository, the `publications/`
folder: [the example's](../examples/foo-bar/publications/bar/)): its Data Package, with the hash of every
file, the cut it read and the version of the code that produced it; a line in the series index; and the
series page. `statera tasks --all` keeps what each human task decided, and when:

```
$ statera tasks --all --product bar
product  edition  task                                           role      state     when (UTC)
-------  -------  ---------------------------------------------  --------  --------  ----------------
bar      2026-01  Review and approve the release (Task_Approve)  bar-team  approved  2026-11-15 19:32
bar      2026-01  Publish the package (Task_Publish)             bar-team  approved  2026-11-15 19:32
bar      2026-02  Review and approve the release (Task_Approve)  bar-team  approved  2026-11-15 19:43
bar      2026-02  Publish the package (Task_Publish)             bar-team  approved  2026-11-15 19:43
```

## When the analysis stops the edition

The path above is the one in which everything goes well. The controls of phase 6 (Analyse) exist for the
other one. In the example, the synthetic source can reproduce an incident: the source system sends the
whole of January a second time, after the first edition was published.

```
$ statera synthetic --fault resent-january
Synthetic source foo/FooSystem: foo_records=1838 (injected fault: resent-january)
```

Nothing in the extraction or in the contracts can tell: the rows are valid. What notices is the control of
`bar` that compares each edition with the previous one (`CK-01`, in `controls.yaml`): January,
already published, would more than double.

<p align="center">
  <img src="../assets/readme/blocked.svg" alt="Terminal animation: statera run for the edition bar 2026-02 releases the cut of foo and computes the tables, then the control CK-01, revision of already released reference months, fails with 7 keys revised beyond tolerance (records 55 to 118, 34 to 77, 103 to 246), and the edition is blocked awaiting Investigate the failure, of bar-team." width="100%">
</p>

The gateway "Controls OK?" takes the "no": the package is not generated, the review is not reached, nothing
is published. The edition stays `blocked` at the exception task, with the failure recorded:

```
$ statera status --product bar --period 2026-02
bar 2026-02 (cut-off date 2026-03-10): blocked, pending: Task_Investigate
  Event_Cut              ok
  Task_Transform         ok
  Task_Controls          failed

Failures:
  - control CK-01 Revision of already released reference months: 7 key(s) revised beyond tolerance: records 55 -> 118 (114.5%); records 34 -> 77 (126.5%); records 103 -> 246 (138.8%)
```

and `statera tasks` puts the investigation on the team's list, ahead of the two tasks the edition did not
reach:

```
$ statera tasks
product  edition  task                                           role      state        when (UTC)
-------  -------  ---------------------------------------------  --------  -----------  -----------------------------
bar      2026-02  Investigate the failure (Task_Investigate)     bar-team  blocked      since 2026-11-15 19:51, 0 min
bar      2026-02  Review and approve the release (Task_Approve)  bar-team  not reached
bar      2026-02  Publish the package (Task_Publish)             bar-team  not reached

To do now:
  bar-team — Bar technical team, @org-example/bar-team
    statera run --product bar --period 2026-02
        Investigate the failure: runs it again, once what `statera status --product bar --period 2026-02` lists is fixed
```

A blocked edition cannot be approved around the control: `statera resume` refuses it.

```
$ statera resume --product bar --period 2026-02
[statera] EDITION NOT RESUMED
Edition bar 2026-02 is not awaiting a human task or an event (status: blocked). Once its failures are dealt with, run it again: statera run
```

**The correction is a change in the repository.** Batches and cuts are immutable, so the delivery that
came wrong is not erased: the team writes down what to do with it, as a business rule of the product
(`BR-BAR-003`, "a record counts once") with a case that proves it, implemented in the product's model:

```diff
 -- products/bar/models/intermediate/bar/int_bar__records.sql
+--   BR-BAR-003  a record counts once: a record the source sends again does not count again
+
+{{ config(meta={'rules': ['BR-BAR-003'], 'gsbpm': '5.4'}) }}
 
 select
     record_id,
     uf_id,
     period,
     value,
     cut_date
 from {{ ref('stg_foo__records') }}
+qualify row_number() over (partition by record_id order by received_at) = 1
```

```yaml
# products/bar/rules/BR-BAR-003-counts-once/cases.yaml
rule: BR-BAR-003
model: int_bar__records
variables: {period: "2026-02", cut_date: "2026-03-10"}
cases:
  - id: resent_record_counts_once
    description: R1 is received in January and sent again in February; R2 is received once.
    inputs:
      stg_foo__records:
        - {record_id: R1, uf_id: 35, period: "2026-01", value: 100.00, cut_date: "2026-03-10", received_at: "2026-01-20"}
        - {record_id: R1, uf_id: 35, period: "2026-01", value: 100.00, cut_date: "2026-03-10", received_at: "2026-02-20"}
        - {record_id: R2, uf_id: 35, period: "2026-01", value: 300.00, cut_date: "2026-03-10", received_at: "2026-01-25"}
    expected:
      - {record_id: R1, uf_id: 35, period: "2026-01", value: 100.00}
      - {record_id: R2, uf_id: 35, period: "2026-01", value: 300.00}
```

`statera sync` turns the case into a test that runs with the model, `statera check` validates the
repository with the new rule, and the change is reviewed like any other. The example is kept as it was
before this change, so that the incident can be reproduced; the whole change (the model, the rule and its
case) is in [`examples/foo-bar/incident/resent-january.patch`](../examples/foo-bar/incident/resent-january.patch),
for `git apply`.

**Then the edition is run again**, from the start, through the same controls:

<p align="center">
  <img src="../assets/readme/recovered.svg" alt="Terminal animation: with the rule in place, statera run for the edition bar 2026-02 computes the tables with one more test passing, the control CK-01 only warns about the usual revision of January, the package is generated and the edition stops at Review and approve the release; a first statera resume approves it, a second one publishes it, and the edition is done." width="100%">
</p>

The build now has one more test passing (the case of the new rule), `CK-01` is back to the warning any
edition gets (January is revised by what arrived late, as in the first path), and from there the edition is
like any other: it waits for the review, a person approves it, a person publishes it.

## `statera status` and `statera tasks`

`statera status` shows, for every product, where its latest edition (or cut) is in the BPMN process,
the role that has to act, the evaluation alerts and the next edition its calendar expects (with the
command to start the ones already due); `--product x` lists every edition of one product, and
`--product x --period y` details one edition.

`statera tasks` is the work list: the human tasks of every edition still open (not only the latest of
each product), the role each one belongs to, since when it waits and, under "To do now", the command that
takes each one on, by role. `--role x` shows one role's; `--all` adds the editions already done.
