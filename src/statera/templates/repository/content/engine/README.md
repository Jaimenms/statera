# What the engine needs before the first run

`statera run` creates the tables and views of each product. What it does **not** create is what only an
administrator of the engine can: the databases or schemas, the roles, the service user and the grants.
This folder says, for each engine, what has to be done once per environment, and in which order. The
framework reads nothing here.

| Engine | What to do before | Where |
|---|---|---|
| DuckDB (the default, `[engine]` in `statera.toml`) | nothing: the file and its schemas are created on the first run | — |

Another engine gets a folder named after it (`postgres/`, `teradata/`), with the scripts in the order they
run (`00_database.sql`), and a row in the table above.
