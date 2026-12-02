# The FTP server of the Qux Agency (a stand-in)

This folder is not part of the data repository. It stands in for the server on which another
organization, the fictional Qux Agency, publishes its statistics, so that the example runs without a
network. The product `qux`, in `content/products/qux/`, describes what is here and reads it from here;
with a real producer the addresses would start with `ftp://` or `https://`, and nothing else would change.

```
pub/qux/
  microdata/<year>/QUX<yyyymm>.zip      up to 2025-12: text in a zip, ";" between fields, Latin-1, CRLF
  microdata/<year>/QUX<yyyymm>.csv.gz   from 2026-01: CSV in UTF-8, LF, one more column
  tables/qux-tables-<yyyy-mm>.xlsx      the spreadsheet of each release, one tab per table
  series/qux-totals.csv                 one file with the whole series
```

SYNTHETIC DATA.
