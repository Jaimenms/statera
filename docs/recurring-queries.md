# A catalog of queries, with the SQL at hand

For those who read the data: listing the cataloged queries, seeing the SQL of one filled in, and running it.

Back to the [README](../README.md)

`statera query list` shows the catalog, and `statera query show <id> --param name=value` prints the SQL
**filled in**: the table resolved to where it really is and the parameters in place, ready to read, review
or paste into any SQL client.

<p align="center">
  <img src="../assets/readme/queries.svg" alt="Terminal: statera query list shows the two cataloged queries of the example; statera query show uf-series --param uf=SP prints the SQL with the table gold.bar_uf_monthly and the filter uf_abbr = 'SP' filled in." width="96%">
</p>

`statera query show <id> --help` describes a query (parameters, limitations, classification, owner), and
`statera query run <id> --param name=value` runs it; with `--output <folder>` it also writes the result and
its provenance (query version, parameters, engine, hash of the SQL).
