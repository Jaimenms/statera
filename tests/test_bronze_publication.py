"""The bronze reaches the engine under the contract's physicalName, as a view or as a table (09)."""

import json

import duckdb
import pyarrow as pa
import pyarrow.parquet as pq

from statera.analyse.verification import _check_property
from statera.collect import extraction
from statera.process import dbt


def _batch(source: extraction.Source, number: int, values: list[int]) -> None:
    file = source.batch_file(number)
    file.parent.mkdir(parents=True, exist_ok=True)
    table = pa.table({"id": pa.array(values, pa.int32()), "batch": pa.array([number] * len(values), pa.int32())})
    pq.write_table(table, file)
    meta = {"batch": number, "window_end": f"2026-0{number}-10", "rows": len(values), "sha256": "x"}
    (file.parent / "_metadata.json").write_text(json.dumps(meta))


def _source(project, materialization: str) -> extraction.Source:
    return extraction.Source(
        contract_id="bronze-records",
        table="records",
        origin="records.parquet",
        received_at_column="received_at",
        system="System",
        description="Records",
        product=project.product("base-data"),
        physical_name="lake_bronze.records",
        materialization=materialization,
    )


def _rows(project) -> tuple[str, list[tuple]]:
    con = duckdb.connect(str(project.warehouse), read_only=True)
    try:
        kind = con.execute(
            "select table_type from information_schema.tables where table_schema = 'lake_bronze' and table_name = 'records'"
        ).fetchone()[0]
        return kind, con.execute("select batch, id from lake_bronze.records order by batch, id").fetchall()
    finally:
        con.close()


def test_the_bronze_is_a_view_under_the_contracts_physical_name_by_default(minimal_project):
    source = _source(minimal_project, "view")
    _batch(source, 1, [1, 2])
    extraction.publish_bronze_to_warehouse([source], minimal_project)
    assert _rows(minimal_project) == ("VIEW", [(1, 1), (1, 2)])


def test_a_table_bronze_loads_each_batch_once_and_replaces_a_rewritten_one(minimal_project):
    source = _source(minimal_project, "table")
    _batch(source, 1, [1, 2])
    extraction.publish_bronze_to_warehouse([source], minimal_project)
    _batch(source, 2, [3])
    extraction.publish_bronze_to_warehouse([source], minimal_project)  # batch 1 is not loaded again
    assert _rows(minimal_project) == ("BASE TABLE", [(1, 1), (1, 2), (2, 3)])
    _batch(source, 2, [3, 4])  # rewritten before its cut was released
    extraction.publish_bronze_to_warehouse([source], minimal_project, reload={"records": {2}})
    assert _rows(minimal_project) == ("BASE TABLE", [(1, 1), (1, 2), (2, 3), (2, 4)])


def test_a_table_bronze_is_rebuilt_on_a_new_engine_and_replaces_a_former_view(minimal_project):
    source = _source(minimal_project, "view")
    _batch(source, 1, [1])
    _batch(source, 2, [2])
    extraction.publish_bronze_to_warehouse([source], minimal_project)
    extraction.publish_bronze_to_warehouse([_source(minimal_project, "table")], minimal_project)
    assert _rows(minimal_project) == ("BASE TABLE", [(1, 1), (2, 2)])
    minimal_project.warehouse.unlink()
    extraction.publish_bronze_to_warehouse([_source(minimal_project, "table")], minimal_project)
    assert _rows(minimal_project) == ("BASE TABLE", [(1, 1), (2, 2)])


def test_a_contract_without_precision_accepts_any_precision():
    def fails(physical: str, actual: str) -> bool:
        results = _check_property(None, "c", "t", {"name": "v", "physicalType": physical}, {"v": actual})
        return any(r.verification == "v.physical_type" and not r.ok for r in results)

    assert not fails("DECIMAL", "DECIMAL(15,2)")
    assert not fails("decimal(15, 2)", "DECIMAL(15,2)")
    assert fails("DECIMAL(9,2)", "DECIMAL(15,2)")
    assert fails("DECIMAL", "DOUBLE")


def test_reference_tables_are_recreated_at_every_build(minimal_project):
    assert "+full_refresh: true" in dbt.generate_project(minimal_project)
