# -*- coding: utf-8 -*-
"""Read-only query model for the S24 retailer catalog.

This module never creates, migrates, or writes to a database. Every public
query opens SQLite in URI mode=ro and sets PRAGMA query_only=ON.
"""
from __future__ import annotations

import json
import sqlite3
from contextlib import closing
from pathlib import Path
from typing import Any

RETAILERS = ("auchan", "globus", "dixy", "chizhik", "perekrestok", "5ka", "magnit")
RETAILER_TITLES = {
    "auchan": "Ашан",
    "globus": "Глобус",
    "dixy": "Дикси",
    "chizhik": "Чижик",
    "perekrestok": "Перекрёсток",
    "5ka": "Пятёрочка",
    "magnit": "Магнит",
}
REQUIRED_TABLES = {
    "retailer_catalog_meta",
    "retailer_catalog_imports",
    "retailer_catalog_products",
    "retailer_product_observations",
    "retailer_product_identity_candidates",
    "retailer_identity_resolution_events",
    "retailer_product_price_observations",
    "retailer_product_category_observations",
    "retailer_product_asset_observations",
}


def open_readonly(database: str | Path) -> sqlite3.Connection:
    """Open an existing SQLite database in strict read-only/query-only mode."""
    path = Path(database).expanduser().resolve()
    if not path.is_file():
        raise FileNotFoundError(f"Database file does not exist: {path}")
    uri = path.as_uri() + "?mode=ro"
    conn = sqlite3.connect(uri, uri=True, timeout=5.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA query_only=ON")
    conn.execute("PRAGMA foreign_keys=ON")
    if int(conn.execute("PRAGMA query_only").fetchone()[0]) != 1:
        conn.close()
        raise RuntimeError("SQLite query_only could not be enabled")
    return conn


def _schema_state(conn: sqlite3.Connection) -> tuple[bool, str | None]:
    present = {
        str(row[0])
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table'"
        ).fetchall()
    }
    missing = sorted(REQUIRED_TABLES - present)
    if missing:
        return False, "S24 schema is not installed; missing: " + ", ".join(missing)
    row = conn.execute(
        "SELECT meta_value FROM retailer_catalog_meta WHERE meta_key='schema_version'"
    ).fetchone()
    if row is None:
        return False, "S24 schema version marker is missing"
    if str(row[0]) not in {"1", "2"}:
        return False, f"Unsupported S24 schema version: {row[0]}"
    return True, None


def _count(conn: sqlite3.Connection, sql: str, args: tuple = ()) -> int:
    row = conn.execute(sql, args).fetchone()
    return int(row[0] if row else 0)


def _group_counts(conn: sqlite3.Connection, sql: str, key: str) -> dict[str, int]:
    return {str(row[key]): int(row["records"]) for row in conn.execute(sql).fetchall()}


def get_summary(database: str | Path) -> dict[str, Any]:
    """Return S24 aggregate counts without mutating the database."""
    with closing(open_readonly(database)) as conn:
        available, reason = _schema_state(conn)
        if not available:
            return {
                "available": False,
                "schema_version": None,
                "reason": reason,
                "retailers": [],
                "totals": {},
            }

        schema_version = int(conn.execute(
            "SELECT meta_value FROM retailer_catalog_meta WHERE meta_key='schema_version'"
        ).fetchone()[0])

        products = _group_counts(
            conn,
            "SELECT retailer_key, COUNT(*) AS records "
            "FROM retailer_catalog_products GROUP BY retailer_key",
            "retailer_key",
        )
        imports = {
            str(row["retailer_key"]): dict(row)
            for row in conn.execute(
                """
                SELECT retailer_key,
                       COUNT(*) AS import_count,
                       SUM(CASE WHEN import_status='committed' THEN 1 ELSE 0 END) AS committed_imports,
                       SUM(source_record_count) AS source_records,
                       SUM(committed_record_count) AS committed_records,
                       MAX(imported_at_utc) AS last_imported_at
                FROM retailer_catalog_imports
                GROUP BY retailer_key
                """
            ).fetchall()
        }
        observations = {
            (str(row["retailer_key"]), str(row["identity_status"])): int(row["records"])
            for row in conn.execute(
                """
                SELECT retailer_key, identity_status, COUNT(*) AS records
                FROM retailer_product_observations
                GROUP BY retailer_key, identity_status
                """
            ).fetchall()
        }
        prices = _group_counts(
            conn,
            """
            SELECT o.retailer_key, COUNT(*) AS records
            FROM retailer_product_price_observations p
            JOIN retailer_product_observations o USING(observation_id)
            GROUP BY o.retailer_key
            """,
            "retailer_key",
        )
        categories = _group_counts(
            conn,
            """
            SELECT o.retailer_key, COUNT(*) AS records
            FROM retailer_product_category_observations c
            JOIN retailer_product_observations o USING(observation_id)
            GROUP BY o.retailer_key
            """,
            "retailer_key",
        )
        assets = {
            (str(row["retailer_key"]), str(row["verification_status"])): int(row["records"])
            for row in conn.execute(
                """
                SELECT o.retailer_key, a.verification_status, COUNT(*) AS records
                FROM retailer_product_asset_observations a
                JOIN retailer_product_observations o USING(observation_id)
                GROUP BY o.retailer_key, a.verification_status
                """
            ).fetchall()
        }
        candidates = {
            (str(row["retailer_key"]), str(row["candidate_status"])): int(row["records"])
            for row in conn.execute(
                """
                SELECT o.retailer_key, c.candidate_status, COUNT(*) AS records
                FROM retailer_product_identity_candidates c
                JOIN retailer_product_observations o USING(observation_id)
                GROUP BY o.retailer_key, c.candidate_status
                """
            ).fetchall()
        }

        retailer_rows = []
        for key in RETAILERS:
            imp = imports.get(key, {})
            resolved = observations.get((key, "resolved"), 0)
            pending = observations.get((key, "pending"), 0)
            invalid = observations.get((key, "invalid"), 0)
            retailer_rows.append({
                "retailer_key": key,
                "title": RETAILER_TITLES[key],
                "import_count": int(imp.get("import_count") or 0),
                "committed_imports": int(imp.get("committed_imports") or 0),
                "source_records": int(imp.get("source_records") or 0),
                "committed_records": int(imp.get("committed_records") or 0),
                "last_imported_at": imp.get("last_imported_at"),
                "confirmed_products": products.get(key, 0),
                "observations": resolved + pending + invalid,
                "resolved_observations": resolved,
                "pending_observations": pending,
                "invalid_observations": invalid,
                "price_observations": prices.get(key, 0),
                "category_observations": categories.get(key, 0),
                "asset_observations": sum(v for (r, _), v in assets.items() if r == key),
                "verified_assets": assets.get((key, "verified_image"), 0),
                "unverified_assets": assets.get((key, "unverified"), 0),
                "identity_candidates": sum(v for (r, _), v in candidates.items() if r == key),
                "unverified_candidates": candidates.get((key, "unverified"), 0),
                "collision_candidates": candidates.get((key, "collision"), 0),
            })

        totals = {
            "imports": _count(conn, "SELECT COUNT(*) FROM retailer_catalog_imports"),
            "confirmed_products": _count(conn, "SELECT COUNT(*) FROM retailer_catalog_products"),
            "observations": _count(conn, "SELECT COUNT(*) FROM retailer_product_observations"),
            "resolved_observations": _count(conn, "SELECT COUNT(*) FROM retailer_product_observations WHERE identity_status='resolved'"),
            "pending_observations": _count(conn, "SELECT COUNT(*) FROM retailer_product_observations WHERE identity_status='pending'"),
            "invalid_observations": _count(conn, "SELECT COUNT(*) FROM retailer_product_observations WHERE identity_status='invalid'"),
            "price_observations": _count(conn, "SELECT COUNT(*) FROM retailer_product_price_observations"),
            "category_observations": _count(conn, "SELECT COUNT(*) FROM retailer_product_category_observations"),
            "asset_observations": _count(conn, "SELECT COUNT(*) FROM retailer_product_asset_observations"),
            "verified_assets": _count(conn, "SELECT COUNT(*) FROM retailer_product_asset_observations WHERE verification_status='verified_image'"),
            "unverified_assets": _count(conn, "SELECT COUNT(*) FROM retailer_product_asset_observations WHERE verification_status='unverified'"),
            "identity_candidates": _count(conn, "SELECT COUNT(*) FROM retailer_product_identity_candidates"),
            "unverified_candidates": _count(conn, "SELECT COUNT(*) FROM retailer_product_identity_candidates WHERE candidate_status='unverified'"),
            "collision_candidates": _count(conn, "SELECT COUNT(*) FROM retailer_product_identity_candidates WHERE candidate_status='collision'"),
        }
        return {
            "available": True,
            "schema_version": schema_version,
            "retailers": retailer_rows,
            "totals": totals,
        }


def _decode_json(value: str | None) -> Any:
    if value is None:
        return None
    try:
        return json.loads(value)
    except (TypeError, ValueError):
        return value


def _attach_related(conn: sqlite3.Connection, rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    if not rows:
        return rows
    ids = [int(row["observation_id"]) for row in rows]
    marks = ",".join("?" for _ in ids)
    params = tuple(ids)

    prices: dict[int, list[dict[str, Any]]] = {item: [] for item in ids}
    for row in conn.execute(
        f"""
        SELECT observation_id, field_name, raw_value_json, value_state,
               parsed_decimal_text, parse_status, value_quality, semantic_role,
               currency_code, currency_status
        FROM retailer_product_price_observations
        WHERE observation_id IN ({marks})
        ORDER BY observation_id, field_name
        """,
        params,
    ).fetchall():
        item = dict(row)
        item["raw_value"] = _decode_json(item["raw_value_json"])
        prices[int(item["observation_id"])].append(item)

    categories: dict[int, list[dict[str, Any]]] = {item: [] for item in ids}
    for row in conn.execute(
        f"""
        SELECT observation_id, source_field, path_position, raw_label_json, label_text
        FROM retailer_product_category_observations
        WHERE observation_id IN ({marks})
        ORDER BY observation_id, source_field, path_position
        """,
        params,
    ).fetchall():
        item = dict(row)
        item["raw_label"] = _decode_json(item["raw_label_json"])
        categories[int(item["observation_id"])].append(item)

    assets: dict[int, list[dict[str, Any]]] = {item: [] for item in ids}
    for row in conn.execute(
        f"""
        SELECT asset_observation_id, observation_id, source_field, asset_url,
               url_classification, classification_method, verification_status
        FROM retailer_product_asset_observations
        WHERE observation_id IN ({marks})
        ORDER BY observation_id, asset_observation_id
        """,
        params,
    ).fetchall():
        assets[int(row["observation_id"])].append(dict(row))

    candidates: dict[int, list[dict[str, Any]]] = {item: [] for item in ids}
    for row in conn.execute(
        f"""
        SELECT candidate_id, observation_id, candidate_value, candidate_source,
               candidate_status, created_at_utc
        FROM retailer_product_identity_candidates
        WHERE observation_id IN ({marks})
        ORDER BY observation_id, candidate_id
        """,
        params,
    ).fetchall():
        candidates[int(row["observation_id"])].append(dict(row))

    for row in rows:
        key = int(row["observation_id"])
        row["price_fields"] = prices[key]
        row["categories"] = categories[key]
        row["assets"] = assets[key]
        row["identity_candidates"] = candidates[key]
    return rows


def list_observations(
    database: str | Path,
    *,
    retailer_key: str = "all",
    identity_status: str = "all",
    candidate_status: str = "all",
    query: str = "",
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    """List source observations (not deduplicated stable products)."""
    retailer_key = str(retailer_key or "all").strip().lower()
    identity_status = str(identity_status or "all").strip().lower()
    candidate_status = str(candidate_status or "all").strip().lower()
    query = str(query or "").strip()[:160]
    if retailer_key not in {"all", *RETAILERS}:
        raise ValueError("Unknown retailer_key")
    if identity_status not in {"all", "resolved", "pending", "invalid"}:
        raise ValueError("Unknown identity_status")
    if candidate_status not in {"all", "unverified", "collision", "rejected", "promoted"}:
        raise ValueError("Unknown candidate_status")
    try:
        page = max(1, int(page))
        page_size = min(100, max(10, int(page_size)))
    except (TypeError, ValueError):
        raise ValueError("page and page_size must be integers") from None

    where = []
    args: list[Any] = []
    if retailer_key != "all":
        where.append("o.retailer_key=?")
        args.append(retailer_key)
    if identity_status != "all":
        where.append("o.identity_status=?")
        args.append(identity_status)
    if query:
        like = f"%{query}%"
        where.append(
            "(o.product_name LIKE ? OR o.brand LIKE ? OR "
            "o.source_external_product_id LIKE ? OR o.product_url LIKE ? OR "
            "o.category_slug LIKE ?)"
        )
        args.extend([like] * 5)
    if candidate_status != "all":
        where.append(
            "EXISTS (SELECT 1 FROM retailer_product_identity_candidates c "
            "WHERE c.observation_id=o.observation_id AND c.candidate_status=?)"
        )
        args.append(candidate_status)
    clause = " WHERE " + " AND ".join(where) if where else ""

    with closing(open_readonly(database)) as conn:
        available, reason = _schema_state(conn)
        if not available:
            return {"available": False, "reason": reason, "items": [], "total": 0, "page": page, "page_size": page_size}
        total = _count(
            conn,
            """
            SELECT COUNT(*)
            FROM retailer_product_observations o
            LEFT JOIN retailer_catalog_imports i ON i.import_id=o.import_id
            """ + clause,
            tuple(args),
        )
        offset = (page - 1) * page_size
        selected = conn.execute(
            """
            SELECT o.observation_id, o.import_id, o.source_record_index, o.retailer_key,
                   o.source_retailer_label, o.catalog_product_id, o.identity_status,
                   o.source_external_product_id, o.source_external_id_type,
                   o.source_external_id_field, o.product_name, o.brand, o.product_url,
                   o.image_url, o.uom, o.category_slug, o.category_id,
                   o.scraped_at_raw, o.scraped_at_utc, o.scraped_at_status,
                   i.source_file_name, i.imported_at_utc
            FROM retailer_product_observations o
            LEFT JOIN retailer_catalog_imports i ON i.import_id=o.import_id
            """ + clause + """
            ORDER BY o.observation_id DESC
            LIMIT ? OFFSET ?
            """,
            tuple(args) + (page_size, offset),
        ).fetchall()
        items = _attach_related(conn, [dict(row) for row in selected])
        return {
            "available": True,
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "pages": (total + page_size - 1) // page_size,
        }


def get_observation(database: str | Path, observation_id: int) -> dict[str, Any] | None:
    """Return one observation, its source payload and related provenance rows."""
    try:
        observation_id = int(observation_id)
    except (TypeError, ValueError):
        raise ValueError("observation_id must be an integer") from None
    if observation_id < 1:
        raise ValueError("observation_id must be positive")

    with closing(open_readonly(database)) as conn:
        available, reason = _schema_state(conn)
        if not available:
            return {"available": False, "reason": reason}
        found = conn.execute(
            """
            SELECT o.*, i.source_file_name, i.source_sha256, i.imported_at_utc,
                   i.import_status, i.source_record_count
            FROM retailer_product_observations o
            LEFT JOIN retailer_catalog_imports i ON i.import_id=o.import_id
            WHERE o.observation_id=?
            """,
            (observation_id,),
        ).fetchone()
        if found is None:
            return None
        rows = _attach_related(conn, [dict(found)])
        result = rows[0]
        result["raw_record"] = _decode_json(result.pop("raw_record_json"))
        return result


def list_imports(database: str | Path, *, limit: int = 50) -> dict[str, Any]:
    """List immutable source import metadata in reverse import order."""
    try:
        limit = min(200, max(1, int(limit)))
    except (TypeError, ValueError):
        raise ValueError("limit must be an integer") from None
    with closing(open_readonly(database)) as conn:
        available, reason = _schema_state(conn)
        if not available:
            return {"available": False, "reason": reason, "items": []}
        rows = conn.execute(
            """
            SELECT import_id, retailer_key, source_file_name, source_sha256,
                   source_size_bytes, source_mtime_utc, imported_at_utc,
                   source_record_count, committed_record_count, import_status
            FROM retailer_catalog_imports
            ORDER BY import_id DESC
            LIMIT ?
            """,
            (limit,),
        ).fetchall()
        return {"available": True, "items": [dict(row) for row in rows]}



def list_catalog_facets(
    database: str | Path,
    *,
    retailer_key: str = "all",
    limit: int = 250,
) -> dict[str, Any]:
    """Return bounded brand/category facet options for the latest confirmed catalog."""
    retailer_key = str(retailer_key or "all").strip().lower()
    if retailer_key not in {"all", *RETAILERS}:
        raise ValueError("Unknown retailer_key")
    try:
        limit = min(500, max(1, int(limit)))
    except (TypeError, ValueError):
        raise ValueError("limit must be an integer") from None

    latest_from = """
        FROM retailer_catalog_products p
        JOIN retailer_product_observations o
          ON o.observation_id=(
              SELECT o2.observation_id
              FROM retailer_product_observations o2
              WHERE o2.catalog_product_id=p.catalog_product_id
                AND o2.identity_status='resolved'
              ORDER BY COALESCE(o2.scraped_at_utc,o2.created_at_utc) DESC,
                       o2.observation_id DESC
              LIMIT 1
          )
    """
    where = []
    args: list[Any] = []
    if retailer_key != "all":
        where.append("p.retailer_key=?")
        args.append(retailer_key)
    clause = " WHERE " + " AND ".join(where) if where else ""

    with closing(open_readonly(database)) as conn:
        available, reason = _schema_state(conn)
        if not available:
            return {
                "available": False, "reason": reason, "retailer_key": retailer_key,
                "brands": [], "categories": [],
            }

        brand_rows = conn.execute(
            """
            SELECT TRIM(o.brand) AS value, COUNT(*) AS product_count
            """ + latest_from + clause + ((" AND " if clause else " WHERE ")
                + "o.brand IS NOT NULL AND TRIM(o.brand)<>''") + """
            GROUP BY TRIM(o.brand) COLLATE NOCASE
            ORDER BY product_count DESC, value COLLATE NOCASE ASC
            LIMIT ?
            """,
            tuple(args) + (limit,),
        ).fetchall()

        category_rows = conn.execute(
            """
            SELECT TRIM(c.label_text) AS value,
                   COUNT(DISTINCT p.catalog_product_id) AS product_count
            """ + latest_from + """
            JOIN retailer_product_category_observations c
              ON c.observation_id=o.observation_id
            """ + clause + ((" AND " if clause else " WHERE ")
                + "c.label_text IS NOT NULL AND TRIM(c.label_text)<>''") + """
            GROUP BY TRIM(c.label_text) COLLATE NOCASE
            ORDER BY product_count DESC, value COLLATE NOCASE ASC
            LIMIT ?
            """,
            tuple(args) + (limit,),
        ).fetchall()

        slug_rows = conn.execute(
            """
            SELECT TRIM(o.category_slug) AS value, COUNT(*) AS product_count
            """ + latest_from + clause + ((" AND " if clause else " WHERE ")
                + "o.category_slug IS NOT NULL AND TRIM(o.category_slug)<>''") + """
            GROUP BY TRIM(o.category_slug) COLLATE NOCASE
            ORDER BY product_count DESC, value COLLATE NOCASE ASC
            LIMIT ?
            """,
            tuple(args) + (limit,),
        ).fetchall()

        category_counts: dict[str, int] = {}
        for row in category_rows:
            value = str(row["value"])
            category_counts[value] = max(category_counts.get(value, 0), int(row["product_count"]))
        for row in slug_rows:
            value = str(row["value"])
            category_counts[value] = max(category_counts.get(value, 0), int(row["product_count"]))

        brands = [
            {"value": str(row["value"]), "product_count": int(row["product_count"])}
            for row in brand_rows
        ]
        categories = [
            {"value": value, "product_count": count}
            for value, count in sorted(
                category_counts.items(), key=lambda item: (-item[1], item[0].casefold())
            )[:limit]
        ]
        return {
            "available": True,
            "retailer_key": retailer_key,
            "brands": brands,
            "categories": categories,
            "brands_truncated": len(brand_rows) == limit,
            "categories_truncated": (
                len(category_rows) == limit or len(slug_rows) == limit
                or len(category_counts) > limit
            ),
        }


def list_confirmed_products(
    database: str | Path,
    *,
    retailer_key: str = "all",
    query: str = "",
    category: str = "",
    brand: str = "",
    sort_by: str = "recent",
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    """List one row per source-confirmed retailer-scoped product identity.

    The latest observation is a representative snapshot only. It does not imply
    cross-retailer identity or normalize source price semantics.
    """
    retailer_key = str(retailer_key or "all").strip().lower()
    query = str(query or "").strip()[:160]
    category = str(category or "").strip()[:120]
    brand = str(brand or "").strip()[:120]
    sort_by = str(sort_by or "recent").strip().lower()
    if retailer_key not in {"all", *RETAILERS}:
        raise ValueError("Unknown retailer_key")
    order_by = {
        "recent": "COALESCE(o.scraped_at_utc,o.created_at_utc) DESC, p.catalog_product_id DESC",
        "name": "COALESCE(o.product_name,'') COLLATE NOCASE ASC, p.retailer_key, p.external_product_id",
        "brand": "COALESCE(o.brand,'') COLLATE NOCASE ASC, COALESCE(o.product_name,''), p.external_product_id",
        "id": "p.external_product_id COLLATE NOCASE ASC, p.retailer_key",
        "observations": "(SELECT COUNT(*) FROM retailer_product_observations oc "
                       "WHERE oc.catalog_product_id=p.catalog_product_id) DESC, "
                       "COALESCE(o.product_name,'') COLLATE NOCASE ASC",
    }.get(sort_by)
    if order_by is None:
        raise ValueError("Unknown sort_by")
    try:
        page = max(1, int(page))
        page_size = min(100, max(10, int(page_size)))
    except (TypeError, ValueError):
        raise ValueError("page and page_size must be integers") from None

    where: list[str] = []
    args: list[Any] = []
    if retailer_key != "all":
        where.append("p.retailer_key=?")
        args.append(retailer_key)
    if query:
        like = f"%{query}%"
        where.append(
            "(p.external_product_id LIKE ? OR o.product_name LIKE ? OR o.brand LIKE ? "
            "OR o.category_slug LIKE ? OR EXISTS (SELECT 1 FROM retailer_product_category_observations c "
            "WHERE c.observation_id=o.observation_id AND "
            "(COALESCE(c.label_text,'') LIKE ? OR c.raw_label_json LIKE ?)))"
        )
        args.extend([like] * 6)
    if category:
        like_category = f"%{category}%"
        where.append(
            "(o.category_slug LIKE ? OR EXISTS (SELECT 1 FROM retailer_product_category_observations c "
            "WHERE c.observation_id=o.observation_id AND "
            "(COALESCE(c.label_text,'') LIKE ? OR c.raw_label_json LIKE ?)))"
        )
        args.extend([like_category] * 3)
    if brand:
        where.append("LOWER(TRIM(COALESCE(o.brand,'')))=LOWER(?)")
        args.append(brand)
    clause = " WHERE " + " AND ".join(where) if where else ""
    latest_from = """
        FROM retailer_catalog_products p
        JOIN retailer_product_observations o
          ON o.observation_id=(
              SELECT o2.observation_id
              FROM retailer_product_observations o2
              WHERE o2.catalog_product_id=p.catalog_product_id
                AND o2.identity_status='resolved'
              ORDER BY COALESCE(o2.scraped_at_utc,o2.created_at_utc) DESC,
                       o2.observation_id DESC
              LIMIT 1
          )
        LEFT JOIN retailer_catalog_imports i ON i.import_id=o.import_id
    """

    with closing(open_readonly(database)) as conn:
        available, reason = _schema_state(conn)
        if not available:
            return {
                "available": False, "reason": reason, "items": [], "total": 0,
                "page": page, "page_size": page_size, "pages": 0,
            }
        total = _count(conn, "SELECT COUNT(*) " + latest_from + clause, tuple(args))
        offset = (page - 1) * page_size
        selected = conn.execute(
            """
            SELECT p.catalog_product_id,p.retailer_key,p.external_product_id,
                   p.first_external_id_type,p.first_seen_at_utc,p.last_seen_at_utc,
                   (SELECT COUNT(*) FROM retailer_product_observations oc
                    WHERE oc.catalog_product_id=p.catalog_product_id) AS observations_count,
                   o.observation_id,o.import_id,o.source_record_index,o.identity_status,
                   o.source_external_id_field,o.product_name,o.brand,o.product_url,o.image_url,
                   o.uom,o.category_slug,o.category_id,o.scraped_at_raw,o.scraped_at_utc,
                   o.scraped_at_status,i.source_file_name,i.imported_at_utc
            """ + latest_from + clause + f"""
            ORDER BY {order_by}
            LIMIT ? OFFSET ?
            """,
            tuple(args) + (page_size, offset),
        ).fetchall()
        items = _attach_related(conn, [dict(row) for row in selected])
        return {
            "available": True,
            "items": items,
            "total": total,
            "page": page,
            "page_size": page_size,
            "pages": (total + page_size - 1) // page_size,
            "sort_by": sort_by,
            "retailer_key": retailer_key,
            "brand": brand,
        }


def get_confirmed_product(
    database: str | Path,
    catalog_product_id: int,
    *,
    observation_limit: int = 30,
) -> dict[str, Any] | None:
    """Return one confirmed product and its most recent source observations."""
    try:
        catalog_product_id = int(catalog_product_id)
        observation_limit = min(100, max(1, int(observation_limit)))
    except (TypeError, ValueError):
        raise ValueError("catalog_product_id and observation_limit must be integers") from None
    if catalog_product_id < 1:
        raise ValueError("catalog_product_id must be positive")

    with closing(open_readonly(database)) as conn:
        available, reason = _schema_state(conn)
        if not available:
            return {"available": False, "reason": reason}
        product_row = conn.execute(
            """
            SELECT catalog_product_id,retailer_key,external_product_id,
                   first_external_id_type,first_seen_at_utc,last_seen_at_utc
            FROM retailer_catalog_products WHERE catalog_product_id=?
            """,
            (catalog_product_id,),
        ).fetchone()
        if product_row is None:
            return None
        observations = conn.execute(
            """
            SELECT o.*,i.source_file_name,i.source_sha256,i.imported_at_utc,
                   i.import_status,i.source_record_count
            FROM retailer_product_observations o
            LEFT JOIN retailer_catalog_imports i ON i.import_id=o.import_id
            WHERE o.catalog_product_id=? AND o.identity_status='resolved'
            ORDER BY COALESCE(o.scraped_at_utc,o.created_at_utc) DESC,o.observation_id DESC
            LIMIT ?
            """,
            (catalog_product_id, observation_limit),
        ).fetchall()
        items = _attach_related(conn, [dict(row) for row in observations])
        for item in items:
            item["raw_record"] = _decode_json(item.pop("raw_record_json"))
        return {
            "available": True,
            "product": dict(product_row),
            "observations": items,
            "observations_total": _count(
                conn,
                "SELECT COUNT(*) FROM retailer_product_observations "
                "WHERE catalog_product_id=? AND identity_status='resolved'",
                (catalog_product_id,),
            ),
        }


def compare_confirmed_products(
    database: str | Path,
    catalog_product_ids: list[int] | tuple[int, ...],
) -> dict[str, Any]:
    """Read a user-selected set of source products for manual side-by-side review.

    This function deliberately makes no cross-retailer matching claim.
    """
    try:
        ids = [int(value) for value in catalog_product_ids]
    except (TypeError, ValueError):
        raise ValueError("Product IDs must be integers") from None
    if len(ids) < 2 or len(ids) > 6 or len(set(ids)) != len(ids):
        raise ValueError("Select between two and six different confirmed products")
    if any(value < 1 for value in ids):
        raise ValueError("Product IDs must be positive")

    placeholders = ",".join("?" for _ in ids)
    with closing(open_readonly(database)) as conn:
        available, reason = _schema_state(conn)
        if not available:
            return {"available": False, "reason": reason, "items": []}
        selected = conn.execute(
            f"""
            SELECT p.catalog_product_id,p.retailer_key,p.external_product_id,
                   p.first_external_id_type,p.first_seen_at_utc,p.last_seen_at_utc,
                   (SELECT COUNT(*) FROM retailer_product_observations oc
                    WHERE oc.catalog_product_id=p.catalog_product_id) AS observations_count,
                   o.observation_id,o.import_id,o.source_record_index,o.identity_status,
                   o.product_name,o.brand,o.product_url,o.image_url,o.uom,
                   o.category_slug,o.category_id,o.scraped_at_raw,o.scraped_at_utc,
                   o.scraped_at_status,i.source_file_name,i.imported_at_utc
            FROM retailer_catalog_products p
            JOIN retailer_product_observations o
              ON o.observation_id=(
                  SELECT o2.observation_id FROM retailer_product_observations o2
                  WHERE o2.catalog_product_id=p.catalog_product_id
                    AND o2.identity_status='resolved'
                  ORDER BY COALESCE(o2.scraped_at_utc,o2.created_at_utc) DESC,
                           o2.observation_id DESC LIMIT 1
              )
            LEFT JOIN retailer_catalog_imports i ON i.import_id=o.import_id
            WHERE p.catalog_product_id IN ({placeholders})
            """,
            tuple(ids),
        ).fetchall()
        by_id = {int(row["catalog_product_id"]): dict(row) for row in selected}
        missing = [value for value in ids if value not in by_id]
        if missing:
            raise ValueError("Confirmed products not found: " + ", ".join(map(str, missing)))
        ordered = [by_id[value] for value in ids]
        items = _attach_related(conn, ordered)
        return {
            "available": True,
            "items": items,
            "manual_selection": True,
            "cross_retailer_identity_confirmed": False,
        }
