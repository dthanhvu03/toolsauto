from sqlalchemy import text, inspect
from sqlalchemy.orm import Session
from toolsauto.core.database.core import engine
import logging
from toolsauto.core.db_admin.acl import check_table_permission
from toolsauto.core.db_admin.sql_validator import analyze_sql, SQLRiskLevel
from toolsauto.core.observability.audit_logger import audit_log

logger = logging.getLogger(__name__)

class DatabaseService:
    @staticmethod
    def get_all_tables_with_counts():
        inspector = inspect(engine)
        tables = inspector.get_table_names()
        results = []
        with engine.connect() as conn:
            for t in tables:
                try:
                    count = conn.execute(text(f"SELECT COUNT(*) FROM {t}")).scalar()
                    results.append({"name": t, "count": count})
                except:
                    pass
        results.sort(key=lambda x: x["name"])
        return results

    @staticmethod
    def get_table_data(table_name: str, limit: int = 50, q: str = ""):
        inspector = inspect(engine)
        if table_name not in inspector.get_table_names():
            return None

        columns_info = inspector.get_columns(table_name)
        column_names = [c['name'] for c in columns_info]
        pks = inspector.get_pk_constraint(table_name).get('constrained_columns', [])
        
        order_clause = ""
        if pks:
            order_clause = f"ORDER BY {pks[0]} DESC"
        
        where_clause = ""
        params = {}
        if q.strip():
            search_clause = " OR ".join([f"CAST({col} AS TEXT) ILIKE :q" for col in column_names])
            where_clause = f"WHERE {search_clause}"
            params["q"] = f"%{q.strip()}%"

        with engine.connect() as conn:
            query = f"SELECT * FROM {table_name} {where_clause} {order_clause} LIMIT :limit"
            params["limit"] = limit
            rows_data = conn.execute(text(query), params).mappings().all()
            rows = [dict(r) for r in rows_data]

            count_query = f"SELECT COUNT(*) FROM {table_name} {where_clause}"
            total_rows = conn.execute(text(count_query), params).scalar()

        return {
            "columns": column_names,
            "rows": rows,
            "total_rows": total_rows,
            "has_pk": len(pks) > 0,
            "pks": pks
        }

    @staticmethod
    def execute_sql(db: Session, raw_sql: str, confirmed: bool, client_host: str):
        try:
            risk, normalized_sql, tables, stmt_type = analyze_sql(raw_sql)
        except ValueError as e:
            return {"status": "error", "message": str(e)}
        
        if risk == SQLRiskLevel.DANGEROUS:
            return {"status": "error", "message": "Câu lệnh này bị chặn hoàn toàn vì lý do an toàn (DANGEROUS)."}

        # Enforce table ACL for any data-modifying statement.
        if risk == SQLRiskLevel.MODERATE:
            import toolsauto.config as _config
            if not getattr(_config, "SQL_CONSOLE_WRITES_ENABLED", False):
                return {
                    "status": "error",
                    "message": (
                        "SQL writes bị tắt (SQL_CONSOLE_WRITES_ENABLED=false). "
                        "Chỉ SELECT được phép qua console."
                    ),
                }
            if not tables:
                return {
                    "status": "error",
                    "message": "Không xác định được bảng mục tiêu — từ chối thực thi.",
                }
            for table_name in tables:
                if not check_table_permission(table_name, stmt_type):
                    return {
                        "status": "error",
                        "message": (
                            f"Bảng '{table_name}' không được phép {stmt_type.upper()} "
                            "qua SQL console (ACL)."
                        ),
                    }
            
        if risk == SQLRiskLevel.MODERATE and not confirmed:
            return {
                "status": "require_confirm", 
                "risk": risk.value, 
                "normalized": normalized_sql,
                "message": "Đây là câu lệnh thay đổi dữ liệu. Vui lòng xác nhận để thực thi."
            }
            
        user_id = 1 
        is_select = risk == SQLRiskLevel.SAFE
        
        try:
            result = db.execute(text(normalized_sql))
            
            audit_log(
                user_id=user_id,
                action="execute_sql",
                ip_address=client_host,
                sql=normalized_sql,
                risk=risk.value,
                affected_rows=result.rowcount if not is_select else 0
            )
            
            if is_select and result.returns_rows:
                cols = list(result.keys())
                rows = [dict(zip(cols, row)) for row in result.fetchmany(500)]
                db.rollback()  # read-only path never commits
                return {"status": "success", "columns": cols, "rows": rows}
            else:
                affected = result.rowcount
                db.commit()
                return {"status": "success", "affected_rows": affected}
                
        except Exception as e:
            db.rollback()
            return {"status": "error", "message": f"Lỗi thực thi SQL: {e}"}
