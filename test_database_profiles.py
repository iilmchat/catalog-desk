"""Тесты независимых профилей SQLite для S24 и Grocery — 9 сетей.

Все тестовые базы создаются во временных каталогах. Реальные рабочие БД
используются только для чтения в диагностических сценариях и не изменяются.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sqlite3
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location(
    "catalog_ui_server_profiles", ROOT / "catalog_ui_server_v14.py"
)
mod = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(mod)


def create_base_db(path: Path, chain: str, name: str, plu: str = "100001") -> None:
    """Создать минимальную legacy-базу во временном файле."""
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE exports(
            chain TEXT, source_hash TEXT PRIMARY KEY, file_name TEXT, category TEXT,
            source_url TEXT, sap_code TEXT, captured_at TEXT, imported_at TEXT,
            product_rows INTEGER, unique_products INTEGER, page_number TEXT
        );
        CREATE TABLE products(
            chain TEXT NOT NULL, sap_code TEXT NOT NULL, plu TEXT NOT NULL,
            name TEXT, current_price REAL, regular_price REAL, promo_price REAL,
            discount_pct REAL, promo_label TEXT, categories TEXT, image_url TEXT,
            image_file TEXT, product_url TEXT, first_seen_at TEXT, last_seen_at TEXT,
            last_source_hash TEXT, first_imported_at TEXT, last_imported_at TEXT,
            PRIMARY KEY(chain, sap_code, plu)
        );
        CREATE TABLE product_categories(
            chain TEXT NOT NULL, sap_code TEXT NOT NULL, plu TEXT NOT NULL,
            category TEXT NOT NULL, first_seen_at TEXT, last_seen_at TEXT,
            PRIMARY KEY(chain, sap_code, plu, category)
        );
        CREATE TABLE price_history(
            chain TEXT, id INTEGER PRIMARY KEY AUTOINCREMENT, source_hash TEXT,
            sap_code TEXT, plu TEXT, category TEXT, captured_at TEXT,
            current_price REAL, regular_price REAL, promo_price REAL,
            discount_pct REAL, promo_label TEXT, raw_text TEXT, source_url TEXT,
            file_name TEXT, imported_at TEXT, product_name TEXT, image_url TEXT,
            product_url TEXT
        );
        """
    )
    sap = mod.get_store(chain)["default_sap"]
    conn.execute(
        """INSERT INTO products(
            chain,sap_code,plu,name,current_price,categories,product_url,
            first_seen_at,last_seen_at,first_imported_at,last_imported_at
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
        (
            chain, sap, plu, name, 100.0, "Тесты",
            f"https://example.test/{chain}/{plu}",
            "2026-12-04", "2026-12-04", "2026-12-04", "2026-12-04",
        ),
    )
    conn.execute(
        "INSERT INTO product_categories(chain,sap_code,plu,category,first_seen_at,last_seen_at) "
        "VALUES(?,?,?,?,?,?)",
        (chain, sap, plu, "Тесты", "2026-12-04", "2026-12-04"),
    )
    conn.commit()
    conn.close()


def add_s24_schema(path: Path) -> None:
    """Добавить минимальные таблицы S24, достаточные для определения профиля."""
    conn = sqlite3.connect(path)
    try:
        for table in sorted(mod.S24_REQUIRED_TABLES - {"retailer_catalog_meta"}):
            conn.execute(f'CREATE TABLE IF NOT EXISTS "{table}" (id INTEGER)')
        conn.execute(
            "CREATE TABLE IF NOT EXISTS retailer_catalog_meta("
            "meta_key TEXT PRIMARY KEY, meta_value TEXT NOT NULL)"
        )
        conn.execute(
            "INSERT OR REPLACE INTO retailer_catalog_meta(meta_key,meta_value) "
            "VALUES('schema_version','2')"
        )
        conn.commit()
    finally:
        conn.close()


def prepare_db(path: Path, chain: str, name: str, *, s24: bool = False) -> None:
    create_base_db(path, chain, name)
    write_profile = mod.build_database_profile(
        path, key="prepare", title="prepare", read_only=False,
        chain_scope="configured",
    )
    token = mod.activate_profile(write_profile)
    try:
        mod.ensure_ui_columns()
    finally:
        mod.deactivate_profile(token)
    if s24:
        add_s24_schema(path)


def make_profile(path: Path, key: str, title: str, read_only: bool, scope: str):
    return mod.build_database_profile(
        path, key=key, title=title, read_only=read_only, chain_scope=scope
    )


class DatabaseProfileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_default_launch_selects_s24_database(self):
        default_db = self.root / "s24.sqlite3"
        prepare_db(default_db, "5ka", "S24 товар", s24=True)
        old_default = mod.DEFAULT_DATABASE_PATH
        mod.DEFAULT_DATABASE_PATH = default_db
        try:
            profile = mod._build_profile_from_args(argparse.Namespace(
                database=None, profile_key=None, profile_name=None,
                read_only=False, read_write=False,
            ))
        finally:
            mod.DEFAULT_DATABASE_PATH = old_default
        self.assertEqual(profile.key, "s24")
        self.assertEqual(profile.title, "S24")
        self.assertEqual(profile.db_path, default_db.resolve())
        self.assertFalse(profile.read_only)

    def test_explicit_database_selects_grocery_profile(self):
        db = self.root / "grocery.sqlite3"
        prepare_db(db, "auchan", "Grocery товар")
        profile = mod._build_profile_from_args(argparse.Namespace(
            database=str(db), profile_key="grocery_9chains",
            profile_name="Grocery — 9 сетей", read_only=True, read_write=False,
        ))
        self.assertEqual(profile.db_path, db.resolve())
        self.assertEqual(profile.title, "Grocery — 9 сетей")
        self.assertTrue(profile.read_only)
        self.assertEqual(profile.available_chains, ("auchan",))
        self.assertFalse(profile.supports_s24)

    def test_invalid_path_is_controlled_and_creates_no_file(self):
        missing = self.root / "missing.sqlite3"
        with self.assertRaises(FileNotFoundError) as ctx:
            make_profile(missing, "custom", "Custom", True, "database")
        self.assertIn("не найден", str(ctx.exception).lower())
        self.assertFalse(missing.exists())

    def test_empty_sqlite_is_not_created_for_missing_path(self):
        missing = self.root / "never-created.sqlite3"
        with self.assertRaises(FileNotFoundError):
            mod.inspect_database(missing)
        self.assertFalse(missing.exists())

    def test_two_profiles_have_distinct_paths_and_settings(self):
        db_a = self.root / "a.sqlite3"
        db_b = self.root / "b.sqlite3"
        prepare_db(db_a, "5ka", "A", s24=True)
        prepare_db(db_b, "auchan", "B")
        profile_a = make_profile(db_a, "s24", "S24", False, "configured")
        profile_b = make_profile(db_b, "grocery_9chains", "Grocery — 9 сетей", True, "database")
        self.assertNotEqual(profile_a.db_path, profile_b.db_path)
        self.assertFalse(profile_a.read_only)
        self.assertTrue(profile_b.read_only)
        self.assertTrue(profile_a.supports_s24)
        self.assertFalse(profile_b.supports_s24)

        token = mod.activate_profile(profile_a)
        try:
            self.assertEqual(mod.active_db_path(), db_a.resolve())
            self.assertFalse(mod.active_read_only())
        finally:
            mod.deactivate_profile(token)
        token = mod.activate_profile(profile_b)
        try:
            self.assertEqual(mod.active_db_path(), db_b.resolve())
            self.assertTrue(mod.active_read_only())
        finally:
            mod.deactivate_profile(token)

    def test_health_reports_profile_and_database_file(self):
        db = self.root / "grocery.sqlite3"
        prepare_db(db, "auchan", "Grocery товар")
        profile = make_profile(db, "grocery_9chains", "Grocery — 9 сетей", True, "database")
        health = mod.health_data(profile)
        self.assertTrue(health["ok"])
        self.assertEqual(health["profile"], "Grocery — 9 сетей")
        self.assertEqual(health["profile_key"], "grocery_9chains")
        self.assertEqual(health["database"], str(db.resolve()))
        self.assertEqual(health["database_file"], "grocery.sqlite3")
        self.assertEqual(health["access_mode"], "read-only")
        self.assertTrue(health["connection_ok"])
        self.assertEqual(health["available_chains"], ["auchan"])
        self.assertEqual(health["stores_endpoint"], "/api/stores")

    def test_queries_do_not_mix_two_profiles(self):
        db_a = self.root / "a.sqlite3"
        db_b = self.root / "b.sqlite3"
        prepare_db(db_a, "5ka", "Товар только из A")
        prepare_db(db_b, "auchan", "Товар только из B")
        profile_a = make_profile(db_a, "s24", "S24", True, "configured")
        profile_b = make_profile(db_b, "grocery_9chains", "Grocery — 9 сетей", True, "database")

        token = mod.activate_profile(profile_a)
        try:
            items_a = mod.products_data({"chain": ["5ka"], "limit": ["10"]})
        finally:
            mod.deactivate_profile(token)
        token = mod.activate_profile(profile_b)
        try:
            items_b = mod.products_data({"chain": ["auchan"], "limit": ["10"]})
        finally:
            mod.deactivate_profile(token)

        self.assertEqual([x["name"] for x in items_a["items"]], ["Товар только из A"])
        self.assertEqual([x["name"] for x in items_b["items"]], ["Товар только из B"])

    def test_repeated_connections_keep_profiles_isolated(self):
        db_a = self.root / "a.sqlite3"
        db_b = self.root / "b.sqlite3"
        prepare_db(db_a, "5ka", "A")
        prepare_db(db_b, "auchan", "B")
        profile_a = make_profile(db_a, "s24", "S24", True, "configured")
        profile_b = make_profile(db_b, "grocery_9chains", "Grocery — 9 сетей", True, "database")
        for _ in range(3):
            token = mod.activate_profile(profile_a)
            try:
                self.assertEqual(mod.products_data({"chain": ["5ka"]})["total"], 1)
            finally:
                mod.deactivate_profile(token)
            token = mod.activate_profile(profile_b)
            try:
                self.assertEqual(mod.products_data({"chain": ["auchan"]})["total"], 1)
                with self.assertRaises(ValueError):
                    mod.products_data({"chain": ["5ka"]})
            finally:
                mod.deactivate_profile(token)


class HTTPProfileIsolationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.servers = []

    def tearDown(self):
        for server in self.servers:
            server.shutdown()
            server.server_close()
            server._thread.join(timeout=3)
        self.tmp.cleanup()

    def start_server(self, profile):
        server = mod.CatalogHTTPServer(("127.0.0.1", 0), mod.Handler, profile)
        server.daemon_threads = True
        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05})
        thread.daemon = True
        thread.start()
        server._thread = thread
        self.servers.append(server)
        return server

    def get_json(self, server, path: str):
        url = f"http://127.0.0.1:{server.server_address[1]}{path}"
        with urllib.request.urlopen(url, timeout=5) as response:
            return response.status, json.loads(response.read().decode("utf-8"))

    def test_two_http_servers_report_and_serve_their_own_database(self):
        db_a = self.root / "a.sqlite3"
        db_b = self.root / "b.sqlite3"
        prepare_db(db_a, "5ka", "Товар A", s24=True)
        prepare_db(db_b, "auchan", "Товар B")
        profile_a = make_profile(db_a, "s24", "S24", True, "configured")
        profile_b = make_profile(db_b, "grocery_9chains", "Grocery — 9 сетей", True, "database")
        server_a = self.start_server(profile_a)
        server_b = self.start_server(profile_b)

        _, health_a = self.get_json(server_a, "/api/health")
        _, health_b = self.get_json(server_b, "/api/health")
        self.assertEqual(health_a["database"], str(db_a.resolve()))
        self.assertEqual(health_b["database"], str(db_b.resolve()))
        self.assertEqual(health_a["profile"], "S24")
        self.assertEqual(health_b["profile"], "Grocery — 9 сетей")
        self.assertTrue(health_a["supports_s24"])
        self.assertFalse(health_b["supports_s24"])

        _, products_a = self.get_json(server_a, "/api/products?chain=5ka&limit=10")
        _, products_b = self.get_json(server_b, "/api/products?chain=auchan&limit=10")
        self.assertEqual([x["name"] for x in products_a["items"]], ["Товар A"])
        self.assertEqual([x["name"] for x in products_b["items"]], ["Товар B"])

        _, stores_b = self.get_json(server_b, "/api/stores")
        self.assertEqual([x["chain"] for x in stores_b], ["auchan"])

        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self.get_json(server_b, "/api/s24/summary")
        self.assertEqual(ctx.exception.code, 404)

        request = urllib.request.Request(
            f"http://127.0.0.1:{server_b.server_address[1]}/api/favorite",
            data=b'{"chain":"auchan","plu":"100001","favorite":true}',
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(request, timeout=5)
        self.assertEqual(ctx.exception.code, 403)
        conn = sqlite3.connect(db_b)
        try:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM favorites").fetchone()[0], 0)
        finally:
            conn.close()


if __name__ == "__main__":
    unittest.main(verbosity=2)
