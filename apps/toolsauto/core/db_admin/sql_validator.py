import sqlglot
from enum import Enum
from sqlglot import exp
from typing import List, Tuple


class SQLRiskLevel(Enum):
    SAFE = "safe"           # SELECT
    MODERATE = "moderate"   # INSERT, UPDATE, DELETE
    DANGEROUS = "dangerous" # DROP, TRUNCATE, ALTER, CREATE


# Statements that modify data but keep schema intact
MODERATE_STATEMENTS = {"insert", "update", "delete"}

# Statements that modify schema or permissions
DANGEROUS_STATEMENTS = {
    "drop", "truncate", "alter", "create",
    "grant", "revoke", "analyze", "vacuum",
}

# Data-modifying nodes that can hide inside a SELECT (e.g. `WITH x AS (DELETE ... RETURNING *) SELECT ...`).
_NESTED_WRITE_NODES = (
    (exp.Delete, "delete"),
    (exp.Update, "update"),
    (exp.Insert, "insert"),
    (exp.Merge, "update"),
)

# Server-side functions that read files, run commands, change settings or kill sessions.
BLOCKED_FUNCTIONS = {
    "pg_read_file", "pg_read_binary_file", "pg_ls_dir", "pg_stat_file",
    "lo_import", "lo_export", "lo_get", "lo_put", "lo_from_bytea",
    "dblink", "dblink_exec", "dblink_connect",
    "pg_terminate_backend", "pg_cancel_backend", "pg_reload_conf",
    "pg_rotate_logfile", "set_config", "pg_sleep",
    "query_to_xml", "query_to_xml_and_xmlschema",
}


def _function_names(stmt) -> set:
    names = set()
    for node in stmt.find_all(exp.Func):
        if isinstance(node, exp.Anonymous):
            name = node.name
        else:
            name = node.sql_name()
        if name:
            names.add(name.lower())
    return names


def analyze_sql(raw_sql: str) -> Tuple[SQLRiskLevel, str, List[str], str]:
    """
    Parse AST for absolute validation.
    Returns (risk_level, normalized_sql, table_names, statement_type).
    Raises ValueError for invalid, multi-statement, or unsupported queries.
    """
    if not raw_sql.strip():
        raise ValueError("Câu lệnh SQL không được để trống.")

    try:
        # Runtime DB is PostgreSQL — parse with matching dialect.
        statements = sqlglot.parse(raw_sql, read="postgres")
    except sqlglot.errors.ParseError as e:
        raise ValueError(f"SQL không hợp lệ: {e}")

    if len(statements) > 1:
        raise ValueError("Chỉ cho phép thực thi một câu lệnh mỗi lần.")

    stmt = statements[0]
    if stmt is None:
        raise ValueError("Câu lệnh SQL không hợp lệ.")

    stmt_type = (stmt.key or "").lower()
    normalized_sql = stmt.sql(dialect="postgres")
    tables = sorted({
        (t.name or "").lower()
        for t in stmt.find_all(exp.Table)
        if t.name
    })

    blocked = sorted(_function_names(stmt) & BLOCKED_FUNCTIONS)
    if blocked:
        raise ValueError(f"Hàm không được phép qua SQL console: {', '.join(blocked)}")

    if stmt_type in DANGEROUS_STATEMENTS:
        return SQLRiskLevel.DANGEROUS, normalized_sql, tables, stmt_type

    # `SELECT ... INTO new_table` creates a table — treat like CREATE.
    if stmt.find(exp.Into) is not None:
        return SQLRiskLevel.DANGEROUS, normalized_sql, tables, "create"

    # A write hidden in a CTE/subquery makes the whole statement a write.
    if stmt_type == "select":
        for node_type, write_type in _NESTED_WRITE_NODES:
            if stmt.find(node_type) is not None:
                return SQLRiskLevel.MODERATE, normalized_sql, tables, write_type

    if stmt_type in MODERATE_STATEMENTS:
        return SQLRiskLevel.MODERATE, normalized_sql, tables, stmt_type

    if stmt_type == "select":
        return SQLRiskLevel.SAFE, normalized_sql, tables, stmt_type

    # Deny-by-default: unknown / unsupported statement types are blocked.
    raise ValueError(f"Loại câu lệnh không được hỗ trợ: {stmt_type or 'unknown'}")
