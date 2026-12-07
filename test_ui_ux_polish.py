"""UX-polish regression tests for the independent database profiles.

The real S24 and Grocery databases are never opened here. Server tests use
temporary databases; JavaScript tests run the browser bundle in a stubbed VM.
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import sqlite3
import subprocess
import tempfile
import threading
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
UI = ROOT / "ui_v14"
APP = (UI / "app.js").read_text(encoding="utf-8")
HTML = (UI / "index.html").read_text(encoding="utf-8")
CSS = (UI / "style.css").read_text(encoding="utf-8")
SERVER_SOURCE = (ROOT / "catalog_ui_server_v14.py").read_text(encoding="utf-8")

spec = importlib.util.spec_from_file_location(
    "catalog_ui_server_ux_polish", ROOT / "catalog_ui_server_v14.py"
)
mod = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(mod)


def create_products_db(path: Path) -> None:
    """Create a temporary legacy DB with two Dixy products and raw categories."""
    conn = sqlite3.connect(path)
    conn.executescript(
        """
        CREATE TABLE exports(
            chain TEXT, source_hash TEXT PRIMARY KEY, file_name TEXT, category TEXT,
            source_url TEXT, sap_code TEXT, captured_at TEXT, imported_at TEXT,
            product_rows INTEGER, unique_products INTEGER, page_number TEXT,
            max_page_linked INTEGER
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
        CREATE TABLE favorites(chain TEXT, sap_code TEXT, plu TEXT, created_at TEXT);
        CREATE TABLE product_details(chain TEXT, sap_code TEXT, plu TEXT, details_text TEXT);
        """
    )
    sap = mod.get_store("dixy")["default_sap"]
    rows = [
        ("100001", "Готовая еда", "gotovaya-eda"),
        ("100002", "Сладости", "Сладости"),
    ]
    for plu, name, category in rows:
        conn.execute(
            """INSERT INTO products(
                chain,sap_code,plu,name,current_price,categories,product_url,
                first_seen_at,last_seen_at,first_imported_at,last_imported_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (
                "dixy", sap, plu, name, 100.0, category,
                f"https://example.test/dixy/{plu}",
                "2026-12-04", "2026-12-04", "2026-12-04", "2026-12-04",
            ),
        )
        conn.execute(
            "INSERT INTO product_categories(chain,sap_code,plu,category,first_seen_at,last_seen_at) "
            "VALUES(?,?,?,?,?,?)",
            ("dixy", sap, plu, category, "2026-12-04", "2026-12-04"),
        )
    conn.commit()
    conn.close()


def make_profile(path: Path):
    return mod.build_database_profile(
        path,
        key="grocery_9chains",
        title="Grocery — 9 сетей",
        read_only=True,
        chain_scope="database",
    )


class UiStaticPolishTests(unittest.TestCase):
    def test_favicon_is_declared_and_shipped(self):
        self.assertIn('rel="icon"', HTML)
        self.assertIn('/static/favicon.svg', HTML)
        self.assertTrue((UI / "favicon.svg").is_file())
        self.assertIn('path == "/favicon.ico"', SERVER_SOURCE)

    def test_category_labels_are_display_only_and_keep_raw_values(self):
        self.assertIn("const CATEGORY_DISPLAY", APP)
        self.assertIn("'gotovaya-eda':'Готовая еда'", APP)
        self.assertIn('value="${esc(c)}" title="${esc(categoryTitle(c))}"', APP)
        self.assertNotIn("categoryLabel(c):c", APP)

    def test_stale_responses_are_guarded(self):
        for field in (
            "productsSeq",
            "dashboardSeq",
            "favoritesSeq",
            "analyticsSeq",
            "changesSeq",
            "searchSeq",
            "collectionSeq",
            "productSeq",
            "enrichmentSeq",
            "massSeq",
            "automationSeq",
            "batchSeq",
        ):
            self.assertIn(field, APP)
        self.assertIn("if(seq!==state.productsSeq)return;", APP)
        self.assertIn("if(seq!==state.dashboardSeq)return;", APP)
        for token in (
            "productSeq",
            "enrichmentSeq",
            "massSeq",
            "automationSeq",
            "batchSeq",
        ):
            self.assertIn(f"seq!==state.{token}||chain!==state.chain", APP)
        self.assertIn("function invalidateChainScopedRequests()", APP)
        self.assertIn("invalidateChainScopedRequests();", APP)
        self.assertIn("function closeProductModal()", APP)
        self.assertGreaterEqual(APP.count("if(stale())return;"), 6)

    def test_chain_switch_resets_page_and_category(self):
        self.assertIn("state.page=1;", APP)
        self.assertIn("cat.value='';delete cat.dataset.signature;", APP)
        self.assertIn("select.dataset.signature!==signature", APP)

    def test_readonly_profile_hides_write_oriented_actions(self):
        self.assertIn("body.profile-readonly .panel-quick", CSS)
        self.assertIn("body.profile-readonly [data-detail-refresh]", CSS)
        self.assertIn('id="dashboard-note"', HTML)
        self.assertIn("профиль только для чтения", APP)

    def test_price_history_has_single_point_and_empty_states(self):
        self.assertIn("history-single-point", APP)
        self.assertIn("Второй снимок покажет динамику", APP)
        self.assertIn("Недостаточно данных для графика", APP)
        self.assertIn("unit:'%'", APP)


class ProductsPayloadTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "grocery.sqlite3"
        create_products_db(self.db)

    def tearDown(self):
        self.tmp.cleanup()

    def test_raw_category_filters_and_catalog_total(self):
        profile = make_profile(self.db)
        token = mod.activate_profile(profile)
        try:
            data = mod.products_data(
                {"chain": ["dixy"], "category": ["gotovaya-eda"], "limit": ["10"]}
            )
        finally:
            mod.deactivate_profile(token)
        self.assertEqual(data["total"], 1)
        self.assertEqual(data["catalog_total"], 2)
        self.assertIn("gotovaya-eda", data["categories"])
        self.assertEqual(data["items"][0]["categories"], "gotovaya-eda")
        self.assertEqual(data["items"][0]["name"], "Готовая еда")


class DisconnectHandlingTests(unittest.TestCase):
    def test_send_swallows_connection_aborted(self):
        class Writer:
            def write(self, body):
                raise ConnectionAbortedError(10053, "client aborted")

        class Handler(mod.Handler):
            def __init__(self):
                self.wfile = Writer()
                self.close_connection = False

            def send_response(self, status):
                pass

            def send_header(self, key, value):
                pass

            def end_headers(self):
                pass

        handler = Handler()
        self.assertFalse(handler._send(200, b'{"ok":true}'))
        self.assertTrue(handler.close_connection)


class HttpPolishTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "grocery.sqlite3"
        create_products_db(self.db)
        self.server = mod.CatalogHTTPServer(
            ("127.0.0.1", 0), mod.Handler, make_profile(self.db)
        )
        self.server.daemon_threads = True
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.05}
        )
        self.thread.daemon = True
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=3)
        self.tmp.cleanup()

    def url(self, path: str) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}{path}"

    def test_favicon_and_products_endpoint(self):
        with urllib.request.urlopen(self.url("/favicon.ico"), timeout=5) as response:
            self.assertEqual(response.status, 204)
        with urllib.request.urlopen(self.url("/static/favicon.svg"), timeout=5) as response:
            self.assertEqual(response.status, 200)
            self.assertIn("image/svg+xml", response.headers.get("Content-Type", ""))
        with urllib.request.urlopen(
            self.url("/api/products?chain=dixy&limit=10"), timeout=5
        ) as response:
            payload = json.loads(response.read().decode("utf-8"))
        self.assertEqual(payload["catalog_total"], 2)
        self.assertEqual(payload["total"], 2)


@unittest.skipUnless(shutil.which("node"), "node не установлен")
class JavaScriptAsyncRaceTests(unittest.TestCase):
    def test_delayed_first_response_does_not_overwrite_current_dom(self):
        result = subprocess.run(
            [
                "node",
                str(ROOT / "tests" / "ui_async_race_harness.js"),
                str(UI / "app.js"),
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        data = json.loads(result.stdout)
        self.assertEqual(data["initialChain"], "dixy")

        enrichment = data["enrichmentRace"]
        self.assertTrue(enrichment["hasB"], "второй ответ loadEnrichment не отрисован")
        self.assertTrue(enrichment["keptB"], "устаревший ответ перезаписал очередь")
        self.assertTrue(enrichment["statsKeptB"], "устаревший ответ перезаписал статистику")
        self.assertTrue(
            enrichment["noStaleSecondRequest"],
            "устаревший loadEnrichment сделал второй запрос",
        )

        mass = data["massRace"]
        self.assertTrue(mass["hasB"], "второй ответ loadMassEnrichment не отрисован")
        self.assertTrue(mass["keptB"], "устаревший ответ перезаписал массовую очередь")
        self.assertTrue(mass["noStaleToast"], "устаревшая ошибка показана пользователю")

        switched = data["chainSwitchMass"]
        self.assertEqual(switched["chain"], "globus")
        self.assertTrue(switched["unchanged"], "ответ старой сети перерисовал массовую очередь")

        product = data["productRace"]
        self.assertTrue(product["hasB"], "вторая карточка не отрисована")
        self.assertTrue(product["keptB"], "первый ответ openProduct перезаписал вторую карточку")
        self.assertTrue(product["notA"], "устаревшая карточка попала в DOM")

        closed = data["modalClose"]
        self.assertTrue(closed["hidden"], "модальное окно не закрылось")
        self.assertTrue(closed["unchanged"], "ответ изменял DOM после закрытия окна")
        self.assertTrue(closed["notC"], "карточка отрисовалась после закрытия окна")

        automation = data["automationRace"]
        self.assertTrue(automation["hasB"], "второй ответ loadAutomation не отрисован")
        self.assertTrue(automation["keptB"], "устаревший ответ перезаписал автоматизацию")
        self.assertTrue(automation["notA"], "данные старой автоматизации попали в DOM")

        batch = data["batchRace"]
        self.assertTrue(batch["hasB"], "второй ответ refreshBatchStatus не отрисован")
        self.assertTrue(batch["keptB"], "устаревший ответ перезаписал статус пакета")

        nested = data["collectionNested"]
        self.assertEqual(nested["chain"], "globus")
        self.assertTrue(
            nested["enrichmentUnchanged"],
            "поздний loadEnrichment перерисовал данные другой сети",
        )
        self.assertTrue(
            nested["noAutomationCall"],
            "loadCollection продолжил цепочку после смены сети",
        )


@unittest.skipUnless(shutil.which("node"), "node не установлен")
class JavaScriptPolishTests(unittest.TestCase):
    def test_display_labels_and_history_states_in_node(self):
        script = r"""
const fs = require('fs');
const vm = require('vm');
const source = fs.readFileSync(process.argv[1], 'utf8');
function makeEl(){
  return {
    dataset:{}, style:{}, options:[], value:'', textContent:'', innerHTML:'',
    hidden:false, disabled:false, checked:false, files:[], title:'',
    classList:{add(){},remove(){},toggle(){}},
    addEventListener(){}, setAttribute(){}, removeAttribute(){},
    querySelector(){return makeEl();}, querySelectorAll(){return [];},
    closest(){return null;}
  };
}
const document = {
  querySelector(){return makeEl();},
  querySelectorAll(){return [];},
  addEventListener(){},
  body:{classList:{add(){},remove(){},toggle(){}}}
};
const sandbox = {
  document,
  localStorage:{getItem(){return null;},setItem(){}},
  location:{origin:'http://127.0.0.1:8767'},
  fetch(){return new Promise(()=>{});},
  setInterval(){return 0;}, clearTimeout(){return 0;}, setTimeout(){return 0;},
  console, URL, URLSearchParams, Intl, JSON, Object, String, Number,
  Array, Math, Date, RegExp, Promise, Error
};
vm.createContext(sandbox);
vm.runInContext(source + `
;state.stores=[{chain:'dixy',title:'Дикси',sap_codes:['77XY']}];
globalThis.__result={
  food:categoryLabel('gotovaya-eda'),
  unknown:categoryLabel('Whiskas'),
  title:categoryTitle('gotovaya-eda'),
  mark:chainMark('dixy'),
  thumb:productThumb('', 'Д', 'Тест'),
  discount:drawLine([{day:'2026-12-04',avg_discount:12.5}],'avg_discount','#d78a42',
    {format:v=>String(v)+'%',axis:v=>Math.round(v),unit:'%'}),
  history:drawHistoryChart([{current_price:100,captured_at:'2026-12-04'}])
};
`, sandbox);
process.stdout.write(JSON.stringify(sandbox.__result));
"""
        result = subprocess.run(
            ["node", "-e", script, str(UI / "app.js")],
            capture_output=True,
            text=True,
            encoding="utf-8",
            check=True,
        )
        data = json.loads(result.stdout)
        self.assertEqual(data["food"], "Готовая еда")
        self.assertEqual(data["unknown"], "Whiskas")
        self.assertIn("исходное значение: gotovaya-eda", data["title"])
        self.assertEqual(data["mark"], "Д")
        self.assertIn("Д", data["thumb"])
        self.assertNotIn("<img", data["thumb"])
        self.assertIn("12.5%", data["discount"])
        self.assertNotIn("₽", data["discount"])
        self.assertIn("один снимок", data["history"])
        self.assertIn("второй снимок", data["history"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
