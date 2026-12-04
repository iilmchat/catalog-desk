"""S24 schema v3 -> v4 migration implementation.

The migration is invoked by s24.schema_v1.apply_schema. It upgrades only the
two existing detail-stream tables, preserving their rows, IDs, AUTOINCREMENT
high-water marks, indexes, triggers and foreign keys. The new price/condition
evidence tables are created in the same transaction.
"""
from __future__ import annotations

import re
import sqlite3
from typing import Any

from .schema_v1 import RETAILERS

BASE_SCHEMA_VERSION = 3
SCHEMA_VERSION = 4

DETAIL_IMPORTS = "retailer_product_detail_imports"
DETAIL_OBSERVATIONS = "retailer_product_detail_observations"
PRICE_OBSERVATIONS = "retailer_product_detail_price_observations"
CONDITION_EVIDENCE = "retailer_product_detail_condition_evidence"

_DETAIL_TABLES = (DETAIL_IMPORTS, DETAIL_OBSERVATIONS)
_TEMP_PREFIX = "__s24_v4_rebuild_"

_OLD_DETAIL_REQUIRED_COLUMNS = {
    DETAIL_IMPORTS: {
        "detail_import_id", "retailer_key", "source_file_name", "source_sha256",
        "source_size_bytes", "source_mtime_ns", "source_mtime_utc",
        "imported_at_utc", "source_record_count", "committed_record_count",
        "enriched_record_count", "identity_only_record_count", "import_status",
    },
    DETAIL_OBSERVATIONS: {
        "detail_observation_id", "detail_import_id", "source_record_index",
        "retailer_key", "catalog_product_id", "source_external_product_id",
        "source_external_id_type", "source_external_id_raw_json", "source_product_url",
        "scraped_at_raw", "scraped_at_utc", "scraped_at_status",
        "detail_record_state", "raw_record_json", "created_at_utc",
    },
}

_V4_REQUIRED_COLUMNS = {
    DETAIL_IMPORTS: _OLD_DETAIL_REQUIRED_COLUMNS[DETAIL_IMPORTS],
    DETAIL_OBSERVATIONS: _OLD_DETAIL_REQUIRED_COLUMNS[DETAIL_OBSERVATIONS],
    PRICE_OBSERVATIONS: {
        "detail_price_observation_id", "detail_observation_id", "source_price_index",
        "value_decimal_text", "currency_code", "price_role", "source_label",
        "source_context", "evidence_type", "visual_visibility_confirmed",
        "parts_match", "fallback_scope", "fallback_basis", "fallback_confidence",
        "raw_price_evidence_json", "created_at_utc",
    },
    CONDITION_EVIDENCE: {
        "detail_condition_evidence_id", "detail_observation_id", "source_condition_index",
        "condition_text", "condition_kind", "minimum_quantity",
        "linked_detail_price_observation_id", "association_status",
        "raw_condition_evidence_json", "created_at_utc",
    },
}

_DETAIL_RETAILER_CHECK_RE = re.compile(
    r"CHECK\s*\(\s*retailer_key\s+IN\s*\((?P<values>[^()]*)\)\s*\)",
    flags=re.IGNORECASE | re.DOTALL,
)


def _schema_marker(conn: sqlite3.Connection) -> str | None:
    row = conn.execute(
        "SELECT meta_value FROM retailer_catalog_meta WHERE meta_key='schema_version'"
    ).fetchone()
    return None if row is None else str(row[0])


def _table_exists(conn: sqlite3.Connection, name: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)
    ).fetchone() is not None


def _table_sql(conn: sqlite3.Connection, table: str) -> str:
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type='table' AND name=?", (table,)
    ).fetchone()
    if row is None or not row[0]:
        raise RuntimeError(f"Missing CREATE TABLE SQL for {table}")
    return str(row[0])


def _retailer_check_values_from_sql(create_sql: str, table: str) -> tuple[str, ...]:
    matches = list(_DETAIL_RETAILER_CHECK_RE.finditer(create_sql))
    if len(matches) != 1:
        raise RuntimeError(
            f"Expected exactly one retailer_key CHECK constraint in {table}; found {len(matches)}"
        )
    raw = matches[0].group("values")
    values = re.findall(r"'((?:''|[^'])*)'", raw)
    residue = re.sub(r"'(?:''|[^'])*'|[\s,]", "", raw)
    if residue or not values:
        raise RuntimeError(f"Unsupported retailer_key CHECK expression in {table}")
    return tuple(value.replace("''", "'") for value in values)


def _retailer_check_values(conn: sqlite3.Connection, table: str) -> tuple[str, ...]:
    return _retailer_check_values_from_sql(_table_sql(conn, table), table)


def _validate_columns(conn: sqlite3.Connection, table: str, required: set[str]) -> None:
    actual = {
        str(row[1]) for row in conn.execute(f'PRAGMA table_info("{table}")').fetchall()
    }
    missing = required - actual
    if missing:
        raise RuntimeError(f"S24 v4 table {table} is missing columns: {sorted(missing)}")


def _replace_table_name(create_sql: str, old_name: str, new_name: str) -> str:
    escaped = re.escape(old_name)
    pattern = re.compile(
        r"^(\s*CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?)"
        + r'(?:"' + escaped + r'"|`' + escaped + r'`|\[' + escaped + r'\]|' + escaped + r')'
        + r"(\s*\()",
        flags=re.IGNORECASE | re.DOTALL,
    )
    rewritten, count = pattern.subn(
        lambda match: match.group(1) + '"' + new_name + '"' + match.group(2),
        create_sql,
        count=1,
    )
    if count != 1:
        raise RuntimeError(f"Cannot safely rewrite CREATE TABLE statement for {old_name}")
    return rewritten


def _replace_single_retailer_check(
    create_sql: str,
    old_values: tuple[str, ...],
    new_values: tuple[str, ...],
    table: str,
) -> str:
    matches = list(_DETAIL_RETAILER_CHECK_RE.finditer(create_sql))
    if len(matches) != 1:
        raise RuntimeError(f"Cannot safely rewrite retailer CHECK for {table}")
    actual = _retailer_check_values_from_sql(create_sql, table)
    if actual != old_values:
        raise RuntimeError(
            f"Unexpected retailer CHECK in {table}: expected {old_values}, found {actual}"
        )
    rendered = "CHECK (retailer_key IN (" + ",".join(
        "'" + item.replace("'", "''") + "'" for item in new_values
    ) + "))"
    match = matches[0]
    return create_sql[:match.start()] + rendered + create_sql[match.end():]


def _sequence_value(conn: sqlite3.Connection, table: str) -> int | None:
    row = conn.execute(
        "SELECT seq FROM sqlite_sequence WHERE name=?", (table,)
    ).fetchone()
    return None if row is None else int(row[0])


def _restore_sequence_floor(
    conn: sqlite3.Connection, table: str, old_sequence: int | None
) -> None:
    if old_sequence is None:
        return
    current = _sequence_value(conn, table)
    desired = max(old_sequence, current or 0)
    if current is None:
        conn.execute(
            "INSERT INTO sqlite_sequence(name,seq) VALUES(?,?)", (table, desired)
        )
    elif current < desired:
        conn.execute(
            "UPDATE sqlite_sequence SET seq=? WHERE name=?", (desired, table)
        )


def _split_sql_statements(script: str):
    statement = ""
    for line in script.splitlines():
        statement += line + "\n"
        if sqlite3.complete_statement(statement):
            sql = statement.strip()
            statement = ""
            if sql:
                yield sql
    if statement.strip():
        raise sqlite3.OperationalError("Incomplete S24 v4 DDL statement")


PRICE_AND_CONDITION_DDL = r"""
CREATE TABLE retailer_product_detail_price_observations (
    detail_price_observation_id INTEGER PRIMARY KEY AUTOINCREMENT,
    detail_observation_id INTEGER NOT NULL,
    source_price_index INTEGER NOT NULL CHECK (source_price_index >= 0),
    value_decimal_text TEXT NOT NULL CHECK (length(trim(value_decimal_text)) > 0),
    currency_code TEXT,
    price_role TEXT NOT NULL CHECK (price_role IN ('old','current','promotional','unknown')),
    source_label TEXT,
    source_context TEXT,
    evidence_type TEXT NOT NULL CHECK (length(trim(evidence_type)) > 0),
    visual_visibility_confirmed INTEGER NOT NULL CHECK (visual_visibility_confirmed IN (0,1)),
    parts_match INTEGER CHECK (parts_match IS NULL OR parts_match IN (0,1)),
    fallback_scope TEXT,
    fallback_basis TEXT,
    fallback_confidence TEXT,
    raw_price_evidence_json TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    UNIQUE (detail_observation_id, source_price_index),
    UNIQUE (detail_price_observation_id, detail_observation_id),
    FOREIGN KEY (detail_observation_id)
        REFERENCES retailer_product_detail_observations(detail_observation_id) ON DELETE RESTRICT
);
CREATE INDEX idx_retailer_detail_price_product
    ON retailer_product_detail_price_observations(detail_observation_id, price_role);
CREATE TRIGGER trg_retailer_detail_price_source_immutable
BEFORE UPDATE ON retailer_product_detail_price_observations
BEGIN
    SELECT RAISE(ABORT, 'detail price evidence is immutable');
END;

CREATE TABLE retailer_product_detail_condition_evidence (
    detail_condition_evidence_id INTEGER PRIMARY KEY AUTOINCREMENT,
    detail_observation_id INTEGER NOT NULL,
    source_condition_index INTEGER NOT NULL CHECK (source_condition_index >= 0),
    condition_text TEXT NOT NULL CHECK (length(trim(condition_text)) > 0),
    condition_kind TEXT NOT NULL DEFAULT 'unknown'
        CHECK (condition_kind IN ('quantity_threshold','promotion_text','other','unknown')),
    minimum_quantity INTEGER CHECK (minimum_quantity IS NULL OR minimum_quantity > 0),
    linked_detail_price_observation_id INTEGER,
    association_status TEXT NOT NULL DEFAULT 'unlinked'
        CHECK (association_status IN ('unlinked','source_explicit','reviewed')),
    raw_condition_evidence_json TEXT NOT NULL,
    created_at_utc TEXT NOT NULL,
    UNIQUE (detail_observation_id, source_condition_index),
    CHECK (
        (association_status='unlinked' AND linked_detail_price_observation_id IS NULL) OR
        (association_status IN ('source_explicit','reviewed') AND linked_detail_price_observation_id IS NOT NULL)
    ),
    FOREIGN KEY (detail_observation_id)
        REFERENCES retailer_product_detail_observations(detail_observation_id) ON DELETE RESTRICT,
    FOREIGN KEY (linked_detail_price_observation_id, detail_observation_id)
        REFERENCES retailer_product_detail_price_observations(detail_price_observation_id, detail_observation_id)
        ON DELETE RESTRICT
);
CREATE INDEX idx_retailer_detail_condition_product
    ON retailer_product_detail_condition_evidence(detail_observation_id, association_status);
CREATE TRIGGER trg_retailer_detail_condition_source_immutable
BEFORE UPDATE ON retailer_product_detail_condition_evidence
BEGIN
    SELECT RAISE(ABORT, 'detail condition evidence is immutable');
END;
"""


def _collect_ancillary_objects(conn: sqlite3.Connection, table: str) -> list[str]:
    rows = conn.execute(
        "SELECT sql FROM sqlite_master "
        "WHERE tbl_name=? AND type IN ('index','trigger') AND sql IS NOT NULL "
        "ORDER BY type,name",
        (table,),
    ).fetchall()
    return [str(row[0]) for row in rows]


def _rebuild_shared_detail_tables(conn: sqlite3.Connection) -> None:
    if not conn.in_transaction:
        raise RuntimeError("S24 v4 table rebuild requires an active transaction")
    if int(conn.execute("PRAGMA foreign_keys").fetchone()[0]) != 0:
        raise RuntimeError("S24 v4 table rebuild requires PRAGMA foreign_keys=OFF")

    captured: dict[str, dict[str, Any]] = {}
    temp_names = {table: _TEMP_PREFIX + table for table in _DETAIL_TABLES}

    for table in _DETAIL_TABLES:
        temp = temp_names[table]
        if conn.execute("SELECT 1 FROM sqlite_master WHERE name=?", (temp,)).fetchone():
            raise RuntimeError(f"Temporary S24 v4 table already exists: {temp}")
        create_sql = _table_sql(conn, table)
        actual_retailers = _retailer_check_values_from_sql(create_sql, table)
        if actual_retailers != ("dixy",):
            raise RuntimeError(
                f"Refusing unexpected v3 retailer CHECK in {table}: {actual_retailers}"
            )
        _validate_columns(conn, table, _OLD_DETAIL_REQUIRED_COLUMNS[table])
        columns = [
            str(row[1]) for row in conn.execute(f'PRAGMA table_info("{table}")').fetchall()
        ]
        ancillary = _collect_ancillary_objects(conn, table)
        count = int(conn.execute(f'SELECT COUNT(*) FROM "{table}"').fetchone()[0])
        captured[table] = {
            "create_sql": create_sql,
            "columns": columns,
            "ancillary": ancillary,
            "row_count": count,
            "sequence": _sequence_value(conn, table),
        }

    # Create/copy both replacement tables before dropping either original.
    # The observation FK continues to name the stable final imports table name.
    for table in (DETAIL_IMPORTS, DETAIL_OBSERVATIONS):
        temp = temp_names[table]
        rewritten = _replace_table_name(captured[table]["create_sql"], table, temp)
        rewritten = _replace_single_retailer_check(
            rewritten, ("dixy",), tuple(RETAILERS), table
        )
        conn.execute(rewritten)
        columns = captured[table]["columns"]
        quoted = ",".join('"' + col.replace('"', '""') + '"' for col in columns)
        conn.execute(
            f'INSERT INTO "{temp}" ({quoted}) SELECT {quoted} FROM "{table}"'
        )
        copied = int(conn.execute(f'SELECT COUNT(*) FROM "{temp}"').fetchone()[0])
        if copied != captured[table]["row_count"]:
            raise RuntimeError(
                f"S24 v4 copy mismatch for {table}: "
                f"before={captured[table]['row_count']}, copied={copied}"
            )

    # Child first, then parent. Foreign keys are disabled for this transaction only.
    conn.execute(f'DROP TABLE "{DETAIL_OBSERVATIONS}"')
    conn.execute(f'DROP TABLE "{DETAIL_IMPORTS}"')
    conn.execute(f'ALTER TABLE "{temp_names[DETAIL_IMPORTS]}" RENAME TO "{DETAIL_IMPORTS}"')
    conn.execute(
        f'ALTER TABLE "{temp_names[DETAIL_OBSERVATIONS]}" RENAME TO "{DETAIL_OBSERVATIONS}"'
    )

    # Recreate the original detail-observation indexes/trigger verbatim.
    for table in _DETAIL_TABLES:
        for sql in captured[table]["ancillary"]:
            conn.execute(sql)
        _restore_sequence_floor(conn, table, captured[table]["sequence"])


def _validate_v4_schema(conn: sqlite3.Connection) -> None:
    marker = _schema_marker(conn)
    if marker != str(SCHEMA_VERSION):
        raise RuntimeError(f"Expected S24 schema marker '4', found {marker!r}")

    for table, required in _V4_REQUIRED_COLUMNS.items():
        if not _table_exists(conn, table):
            raise RuntimeError(f"S24 v4 table is missing: {table}")
        _validate_columns(conn, table, required)

    for table in (DETAIL_IMPORTS, DETAIL_OBSERVATIONS):
        actual = _retailer_check_values(conn, table)
        if actual != tuple(RETAILERS):
            raise RuntimeError(
                f"S24 v4 table {table} has wrong retailer CHECK: {actual}"
            )

    fk_imports = {
        str(row[2]) for row in conn.execute(f'PRAGMA foreign_key_list("{DETAIL_OBSERVATIONS}")')
    }
    if not {DETAIL_IMPORTS, "retailer_catalog_products"}.issubset(fk_imports):
        raise RuntimeError("S24 v4 detail-observation foreign keys are incomplete")

    price_fks = {
        str(row[2]) for row in conn.execute(f'PRAGMA foreign_key_list("{PRICE_OBSERVATIONS}")')
    }
    if DETAIL_OBSERVATIONS not in price_fks:
        raise RuntimeError("S24 v4 price-evidence foreign key is missing")

    condition_fks = {
        str(row[2]) for row in conn.execute(f'PRAGMA foreign_key_list("{CONDITION_EVIDENCE}")')
    }
    if not {DETAIL_OBSERVATIONS, PRICE_OBSERVATIONS}.issubset(condition_fks):
        raise RuntimeError("S24 v4 condition-evidence foreign keys are incomplete")

    required_triggers = {
        "trg_retailer_product_detail_source_immutable",
        "trg_retailer_detail_price_source_immutable",
        "trg_retailer_detail_condition_source_immutable",
    }
    actual_triggers = {
        str(row[0]) for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='trigger'"
        ).fetchall()
    }
    missing_triggers = required_triggers - actual_triggers
    if missing_triggers:
        raise RuntimeError(f"S24 v4 immutable triggers are missing: {sorted(missing_triggers)}")


def migrate_v3_to_v4(conn: sqlite3.Connection) -> bool:
    """Upgrade a disposable S24 v3 connection to v4; return False when already v4.

    The caller must provide a connection with foreign_keys=ON and no active
    transaction. The function temporarily disables FK enforcement before
    BEGIN IMMEDIATE because SQLite cannot toggle it inside a transaction.
    """
    if conn.in_transaction:
        raise RuntimeError("S24 v3->v4 migration requires a connection with no active transaction")
    if int(conn.execute("PRAGMA foreign_keys").fetchone()[0]) != 1:
        raise RuntimeError("S24 v3->v4 migration requires PRAGMA foreign_keys=ON initially")

    marker = _schema_marker(conn)
    if marker == str(SCHEMA_VERSION):
        _validate_v4_schema(conn)
        return False
    if marker != str(BASE_SCHEMA_VERSION):
        raise RuntimeError(
            f"S24 v3->v4 migration requires schema_version='3'; found {marker!r}"
        )

    for table in _DETAIL_TABLES:
        if not _table_exists(conn, table):
            raise RuntimeError(f"S24 v3 detail table is missing: {table}")
        if _retailer_check_values(conn, table) != ("dixy",):
            raise RuntimeError(f"S24 v3 detail table has unexpected retailer CHECK: {table}")
    for table in (PRICE_OBSERVATIONS, CONDITION_EVIDENCE):
        if _table_exists(conn, table):
            raise RuntimeError(f"S24 v4 target table already exists: {table}")

    conn.execute("PRAGMA foreign_keys=OFF")
    if int(conn.execute("PRAGMA foreign_keys").fetchone()[0]) != 0:
        raise RuntimeError("Could not disable SQLite foreign keys before S24 v4 migration")

    try:
        conn.execute("BEGIN IMMEDIATE")
        _rebuild_shared_detail_tables(conn)
        for statement in _split_sql_statements(PRICE_AND_CONDITION_DDL):
            conn.execute(statement)

        updated = conn.execute(
            "UPDATE retailer_catalog_meta SET meta_value=? "
            "WHERE meta_key='schema_version' AND meta_value=?",
            (str(SCHEMA_VERSION), str(BASE_SCHEMA_VERSION)),
        )
        if updated.rowcount != 1:
            raise RuntimeError("Could not advance S24 schema marker from v3 to v4")

        _validate_v4_schema(conn)
        violations = conn.execute("PRAGMA foreign_key_check").fetchall()
        if violations:
            raise RuntimeError(
                f"S24 v3->v4 migration produced {len(violations)} foreign-key violation(s)"
            )
        quick_check = str(conn.execute("PRAGMA quick_check").fetchone()[0])
        if quick_check != "ok":
            raise RuntimeError(f"S24 v3->v4 migration quick_check failed: {quick_check}")
        conn.commit()
    except Exception:
        if conn.in_transaction:
            conn.rollback()
        raise
    finally:
        if conn.in_transaction:
            conn.rollback()
        conn.execute("PRAGMA foreign_keys=ON")
        if int(conn.execute("PRAGMA foreign_keys").fetchone()[0]) != 1:
            raise RuntimeError("Could not restore PRAGMA foreign_keys=ON after S24 v4 migration")

    return True


__all__ = [
    "BASE_SCHEMA_VERSION", "SCHEMA_VERSION", "DETAIL_IMPORTS",
    "DETAIL_OBSERVATIONS", "PRICE_OBSERVATIONS", "CONDITION_EVIDENCE",
    "PRICE_AND_CONDITION_DDL", "migrate_v3_to_v4",
]
