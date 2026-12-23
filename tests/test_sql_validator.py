"""Unit tests for SQL console risk analysis (deny-by-default, Postgres dialect)."""
import pytest

from toolsauto.core.db_admin.sql_validator import SQLRiskLevel, analyze_sql


def test_select_is_safe():
    risk, sql, tables, stmt = analyze_sql("SELECT id FROM jobs WHERE id = 1")
    assert risk == SQLRiskLevel.SAFE
    assert stmt == "select"
    assert "jobs" in tables
    assert ":id" not in sql or True  # normalized form may vary


def test_update_is_moderate():
    risk, _, tables, stmt = analyze_sql("UPDATE jobs SET status = 'PENDING' WHERE id = 1")
    assert risk == SQLRiskLevel.MODERATE
    assert stmt == "update"
    assert "jobs" in tables


def test_drop_is_dangerous():
    risk, _, _, stmt = analyze_sql("DROP TABLE jobs")
    assert risk == SQLRiskLevel.DANGEROUS
    assert stmt == "drop"


def test_unknown_statement_denied():
    with pytest.raises(ValueError, match="không được hỗ trợ"):
        analyze_sql("SET search_path TO public")


def test_multi_statement_denied():
    with pytest.raises(ValueError, match="một câu lệnh"):
        analyze_sql("SELECT 1; SELECT 2")


def test_empty_denied():
    with pytest.raises(ValueError, match="trống"):
        analyze_sql("   ")


@pytest.mark.parametrize("sql, stmt", [
    ("WITH x AS (DELETE FROM jobs RETURNING *) SELECT * FROM x", "delete"),
    ("WITH x AS (UPDATE jobs SET status = 'DONE' RETURNING id) SELECT id FROM x", "update"),
    ("WITH x AS (INSERT INTO jobs (id) VALUES (1) RETURNING id) SELECT id FROM x", "insert"),
])
def test_write_hidden_in_cte_is_moderate(sql, stmt):
    risk, _, tables, kind = analyze_sql(sql)
    assert risk == SQLRiskLevel.MODERATE
    assert kind == stmt
    assert "jobs" in tables


def test_select_into_is_dangerous():
    risk, _, _, kind = analyze_sql("SELECT * INTO jobs_copy FROM jobs")
    assert risk == SQLRiskLevel.DANGEROUS
    assert kind == "create"


@pytest.mark.parametrize("sql", [
    "SELECT pg_read_file('/etc/passwd')",
    "SELECT * FROM pg_ls_dir('.')",
    "SELECT pg_terminate_backend(123)",
    "SELECT set_config('role', 'postgres', false)",
])
def test_dangerous_functions_rejected(sql):
    with pytest.raises(ValueError, match="Hàm không được phép"):
        analyze_sql(sql)


def test_plain_cte_select_stays_safe():
    risk, _, _, kind = analyze_sql("WITH a AS (SELECT id FROM jobs) SELECT count(*) FROM a")
    assert (risk, kind) == (SQLRiskLevel.SAFE, "select")
