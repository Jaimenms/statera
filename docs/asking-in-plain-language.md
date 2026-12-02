# Asking in plain language (optional)

This guide covers the copilot: setting up the local model, what is checked before a proposal is shown and
what is asked before it runs; it is for those who know the question and not the command.

Back to the [README](../README.md).

The command line grew with the standard. `statera copilot` is a way in for someone who knows the question
and not the command: a language model **running on your own computer** looks up the repository's catalog
and answers with the command to run, or, when nothing cataloged answers, with the SQL.

```bash
brew install ollama && ollama serve          # once: https://ollama.com/download (Windows: the installer)
ollama pull qwen2.5-coder:7b                 # once: the model, 4.7 GB
statera copilot "how many records did São Paulo have in 2026?"
statera copilot                              # a conversation: "and by month?", "now for Minas Gerais"
```

```
$ statera copilot "how many records did São Paulo have in 2026?"
  · choose: query:uf-series
  · query: {"uf": "SP"}
      ✘ it does not return what was asked (the query returns a monthly series for a UF; it has no year…)
  · choose: table:gold.bar_uf_monthly

  SELECT
    SUM(records) AS total_records
  FROM gold.bar_uf_monthly
  WHERE
    uf_abbr = 'SP' AND period LIKE '2026-%'
  · assumed: 2026 is every reference period starting with '2026-'
  · assumed: São Paulo is 'SP' in the uf_abbr column
  · reads: gold.bar_uf_monthly (ad hoc SQL: no cataloged query or metric answers this)
  Run it? [Y/n, e: edit, ?: explain]

 total_records
           412
```

- **Nothing leaves the computer.** The model is served by Ollama on `localhost`; Statera has no client for a
  hosted model and refuses an address that is not local.
- **What it proposes is checked, not trusted.** A command must be accepted by the real command line (the
  query, the metric and the product exist, the parameters are valid); SQL must be one read-only `SELECT` over
  cataloged tables you may read, accepted by the engine, filtering by values the data has. What fails goes
  back to the model, not to you.
- **It cannot name what does not exist.** The model chooses among the repository's own queries, metrics,
  tables and commands, and fills in only the parameters and options they declare.
- **It prefers what is cataloged**: a recurring query (reviewed, tested, with disclosure control) or an
  official metric when one returns exactly what was asked, SQL of its own otherwise.
- **It asks before running.** What only reads runs after a yes (`--yes` gives it in advance); what produces
  or changes asks every time; what records a person's decision (`resume`, `--approve`) or deletes (`clean`,
  `demo`) it shows and never runs.
- **You may ask what it does, or change it.** At that question, `?` explains the proposal part by part (each
  option, each filter) and `e` lets you edit it (↑ brings the line). What you write goes through the same
  checks, and an edit does not change who may run it.

It is a small model: it gets things wrong, which is why it shows what it assumed and what it read. A larger
local model answers better (`--model`, or `[copilot] model` in `statera.toml`). See
[specification 07](../specification/07-consumption.md#copilot-optional).
