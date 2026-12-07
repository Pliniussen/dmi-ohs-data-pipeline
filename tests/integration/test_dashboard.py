"""Run every SQL query in the Grafana dashboard against the test database.

Grafana fills in its macros and variables before sending a query. Here they
are replaced with plain SQL, and each query must run and return rows for the
saved Odense sample. That catches SQL errors and misspelt parameter IDs
without starting Grafana.
"""

import json
import re
from pathlib import Path

import pytest

from dmi_ohs.database import get_connection
from dmi_ohs.extract_transform import load_catalog, parse_observations
from dmi_ohs.load import load, upsert_catalog

ROOT = Path(__file__).resolve().parents[2]
DASHBOARD = ROOT / "grafana" / "dashboards" / "dmi-ohs.json"
FIXTURE = ROOT / "sample_data" / "odense-observations-2026-10-07.json"
TABLES = ["observations", "parameter_value_codes", "parameters", "stations"]


def dashboard():
    return json.loads(DASHBOARD.read_text(encoding="utf-8"))


def panel_queries():
    return [
        pytest.param(target["rawSql"], id=f"{panel['title']} {target['refId']}")
        for panel in dashboard()["panels"]
        for target in panel["targets"]
    ]


def as_plain_sql(sql: str) -> str:
    """Replace Grafana's macros and variables the way Grafana would, roughly."""
    sql = re.sub(r"\$__timeGroupAlias\(([\w.]+),[^)]*\)", "date_trunc('hour', \\1) AS \"time\"", sql)
    # The sample is from 2026-10-07, so the time filter keeps every row.
    sql = re.sub(r"\$__timeFilter\(([\w.]+)\)", r"\1 IS NOT NULL", sql)
    sql = sql.replace("$station", "06120")
    assert "$" not in sql, f"unreplaced Grafana macro or variable in:\n{sql}"
    return sql


@pytest.fixture(scope="module")
def connection():
    connection = get_connection()
    clear(connection)
    catalog = load_catalog()
    upsert_catalog(connection, catalog)
    load(connection, parse_observations(json.loads(FIXTURE.read_text(encoding="utf-8"))))
    yield connection
    clear(connection)
    connection.close()


def clear(connection):
    with connection.cursor() as cursor:
        cursor.execute(f"TRUNCATE {', '.join(TABLES)}")
    connection.commit()


@pytest.mark.parametrize("sql", panel_queries())
def test_panel_query_returns_rows(connection, sql):
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute(as_plain_sql(sql))
        rows = cursor.fetchall()
    assert rows, "query returned no rows for the sample data"


def test_station_variable_lists_stored_stations(connection):
    (variable,) = dashboard()["templating"]["list"]
    with connection.transaction(), connection.cursor() as cursor:
        cursor.execute(variable["query"])
        assert cursor.fetchall() == [("06120",)]


def test_panels_use_the_provisioned_datasource():
    datasource = {"type": "grafana-postgresql-datasource", "uid": "dmi-ohs-postgres"}
    for panel in dashboard()["panels"]:
        assert panel["datasource"] == datasource, panel["title"]
        for target in panel["targets"]:
            assert target["datasource"] == datasource, panel["title"]
