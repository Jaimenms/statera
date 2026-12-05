# The catalog page

This guide covers the page `statera docs --page` writes (where it goes, a query's parameters as a form,
themes) and the cataloged queries from the command line; it is for those who publish the page and those who
read the data.

Back to the [README](../README.md).

The page is the generated documentation: `statera docs` writes it to `content/docs/catalog.html`, in git, with
the DCAT catalog beside it (`[docs] folder` in `statera.toml` names another folder), and `--output <file>`
writes it anywhere else, such as the folder an intranet serves. The example has one to see without
installing anything:
[`examples/foo-bar/content/docs/catalog.html`](../examples/foo-bar/content/docs/catalog.html) (download it and
open it in a browser).

A query's parameters are a form. Each value is validated by its declared type, as the command does, and the
page gives the SQL filled in, the command, and the call in Python, R and PSPP, each with a copy button; a
query cannot be copied while a value is missing or invalid, and the address keeps the values, so a filled-in
query can be sent to someone.

<p align="center">
  <img src="../assets/readme/page-query.png" alt="The catalog page of the query uf-series: its status, owner and the classification of what it returns, its limitations, a field for the parameter uf filled with RJ, and the SQL with the table gold.bar_uf_monthly and the value RJ in place, with tabs for the SQL as written, the terminal, Python, R and PSPP, and a copy button." width="92%">
</p>

The page is made to live on an institution's intranet, so its look is chosen when it is made:
`statera docs --page --theme <folder>`. A theme is a folder of the repository with a `theme.toml` (the name,
a notice such as "Internal use", the logo, the colors of the light and the dark mode, the fonts, the words of
the first page, links back to the intranet) and, for what those keys do not reach, a `theme.css`
([the example's](../examples/foo-bar/content/governance/themes/institute/)). The logo and the CSS go inside the
page, which stays a single file; a repository declares its own theme once, in `statera.toml`.

<p align="center">
  <img src="../assets/readme/page-theme.png" alt="The same catalog page with the theme of a fictitious institute: a notice of internal use above a dark blue bar with the institute's logo, the name Data catalog and links to the intranet and to the data office; the first page with the institute's own title and introduction, and the ways in with squarer boxes and a blue line on top." width="92%">
</p>
