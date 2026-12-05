# Cataloging what is published outside the process

This guide shows how a repository describes tables made outside its process, compares the description with
what is published and reads the files; it is for those who describe what is published today, as it is.

Back to the [README](../README.md).

## What a catalog entry needs

One file, the descriptor. Everything else exists only when there is something to say:

| File | When |
|---|---|
| `product.odps.yaml` | always: what the product is, where the public finds it (`distributions`, `visualizations`) and what the repository cannot see (`notAccessible`) |
| `tables/<distribution>.yaml` | the product publishes a presentation spreadsheet: one description, named after the distribution that publishes it, gives the contract, the output port and the classification of every table of it (two spreadsheets, two files) |
| `contracts/files/<table>.odcs.yaml`, `headers/` | the product publishes a table in files (microdata): its columns over the years, and the evidence read from the files |
| `owners.yaml` | someone other than the shared owners (`governance/shared-owners.yaml`) answers for the product |
| `classification.yaml` | the repository itself produces a table of the product: its classification needs an approval |

What can be worked out is not written: the `urn` of the product and of each table (from the namespace and
the names), `alignment: consumer`, `visibility: public` and `conformanceLevel: 1` (the defaults), and the
approval of a table the producer already publishes (its contract says `externalProduction`, and may say
what the classification rests on in `classification.legalBasis`).

## Where it is published

```yaml
- property: distributions
  value:
    - id: microdata
      title: Microdata, records declared on time
      format: txt in 7z
      channel: ftp
      access: open
      url: "ftp://ftp.example.org/pub/microdata/"
      files: "ftp://ftp.example.org/pub/microdata/{yyyy}/{yyyy}{mm}/MOV{yyyy}{mm}.7z"
      coverage: {start: "2020-01", frequency: monthly}   # a live series has no end
```

The coverage is a rule, not a list of what was published, so it does not age with each new period.
`statera observe` lists the channel, compares it with the rule and says where they disagree; it writes
nothing.

`statera headers --product <p> --table <t>` reads the header of one published file per period and keeps it
in the product (`headers/`): validation then holds the contract to what the files really have, period
by period, instead of to the layout the producer published.

A table published this way is in no engine: it is files in a channel. The library reads it from there.
`cat.table("microdata.flows", period="2024-01")` lists the channel for that period, fetches the files of
the distribution that carries the table into a local cache, opens the archive and returns the same lazy
table as any other, with the contract's columns and types whatever that period's file calls them. How
each period's file is read (separator, encoding, line ending, decimal mark, archive) is declared in the
contract, span by span, and shown in the catalog; it works for FTP, HTTP and, through a lister, a shared
drive.

The tables of a dissemination spreadsheet (a header in two levels, one column per month) are described
once in `tables/<distribution>.yaml`, the file named after the distribution that publishes the spreadsheet
(its address, format and channel are the distribution's, and are not repeated): the dimensions and measures
the tables share, and each table's tab and shape. That file is their contract: the framework derives from it the contract of each logical table, its output
port and its approval, and writes none of them (`statera contracts --export <folder>` gives the ODCS files
to a tool that wants them).

```console
$ statera observe
flows / microdata
    declared   since 2020-01, monthly
    published  2020-01 to 2026-10: 82 periods, 82 files, 3.5 GB, latest change 2026-11-30
    ok         what is published follows the declared rule
```

What the repository cannot see (the producer's process, code, the layers before the published tables) is
declared as `not_accessible`, with the reason, and the catalog lists it: the gap is information too.
