"""Реестр магазинов Catalog Desk.

Единственный источник доменов, префиксов URL, хостов фото, разрешённых SAP,
маркеров.source и путей данных. Модуль не зависит от сервера и импортёра,
поэтому его можно использовать в тестах и в сборщиках.

См. CD-ADR-003 (конфиг вместо копирования проекта).
"""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlparse

BASE_DIR = Path(__file__).resolve().parent

STORES: dict[str, dict] = {
    "5ka": {
        "title": "Пятёрочка",
        "domain": "5ka.ru",
        "www_domain": "www.5ka.ru",
        "match_domains": ["5ka.ru", "www.5ka.ru"],
        "product_url_prefix": "https://5ka.ru/product/",
        "catalog_url_prefix": "https://5ka.ru/catalog/",
        "category_id_regex": r"--([A-Za-z0-9]{6,})(?:/|$)",
        "image_hosts": ["catalog-images.x5static.net"],
        "referer": "https://5ka.ru/",
        "source_markers": {
            "5ka.ru-visible-category-links",
            "5ka.ru-visible-page-export",
            "5ka.ru-visible-product-details-export",
            "5ka.ru-visible-product-detail-export",
            "5ka.ru-api-snapshot",
        },
        "filename_prefix": "5ka",
        "sap_codes": ["35XY"],
        "default_sap": "35XY",
        "paths": {
            "exports": "5ka_exports",
            "categories": "5ka_category_lists",
            "details": "5ka_product_details",
            "photos": "photos5ka",
        },
    },
    "perekrestok": {
        "title": "Перекрёсток",
        "domain": "www.perekrestok.ru",
        "www_domain": "www.perekrestok.ru",
        "match_domains": ["perekrestok.ru", "www.perekrestok.ru"],
        "product_url_prefix": "https://www.perekrestok.ru/product/",
        "catalog_url_prefix": "https://www.perekrestok.ru/catalog/",
        "category_id_regex": r"--([A-Za-z0-9]{6,})(?:/|$)",
        "image_hosts": ["catalog-images.x5static.net"],
        "referer": "https://www.perekrestok.ru/",
        "source_markers": {
            "5ka.ru-visible-category-links",
            "5ka.ru-visible-page-export",
            "5ka.ru-visible-product-details-export",
            "5ka.ru-visible-product-detail-export",
            "perekrestok.ru-visible-category-links",
            "perekrestok.ru-visible-page-export",
            "perekrestok.ru-visible-product-details-export",
            "perekrestok.ru-api-snapshot",
            "visible-category-links",
            "visible-page-export",
            "visible-product-details-export",
        },
        "filename_prefix": "pr",
        "sap_codes": ["XSEO", "47XS"],
        "default_sap": "XSEO",
        "paths": {
            "exports": "pr_exports",
            "categories": "pr_category_lists",
            "details": "pr_product_details",
            "photos": "photospr",
        },
    },
    # --- Снимки из проекта grocery (см. grocery/docs/INTEGRATION_CATALOG_DESK.md) ---
    "auchan": {
        "title": "Ашан",
        "domain": "www.auchan.ru",
        "www_domain": "www.auchan.ru",
        "match_domains": ["auchan.ru", "www.auchan.ru"],
        "product_url_prefix": "https://www.auchan.ru/product/",
        "catalog_url_prefix": "https://www.auchan.ru/catalog/",
        "category_id_regex": r"/(\d+)/?$",
        "image_hosts": ["www.auchan.ru"],
        "referer": "https://www.auchan.ru/",
        "source_markers": {"auchan.ru-api-snapshot"},
        "filename_prefix": "auchan",
        "sap_codes": ["ONLINE"],
        "default_sap": "ONLINE",
        "paths": {
            "exports": "auchan_exports",
            "categories": "auchan_category_lists",
            "details": "auchan_product_details",
            "photos": "photos_auchan",
        },
    },
    "globus": {
        "title": "Глобус",
        "domain": "online.globus.ru",
        "www_domain": "online.globus.ru",
        "match_domains": ["globus.ru", "online.globus.ru"],
        "product_url_prefix": "https://online.globus.ru/product/",
        "catalog_url_prefix": "https://online.globus.ru/catalog/",
        "category_id_regex": r"/(\d+)/?$",
        "image_hosts": ["image.globus.ru"],
        "referer": "https://online.globus.ru/",
        "source_markers": {"globus.ru-api-snapshot"},
        "filename_prefix": "globus",
        "sap_codes": ["ONLINE"],
        "default_sap": "ONLINE",
        "paths": {
            "exports": "globus_exports",
            "categories": "globus_category_lists",
            "details": "globus_product_details",
            "photos": "photos_globus",
        },
    },
    "dixy": {
        "title": "Дикси",
        "domain": "dixy.ru",
        "www_domain": "www.dixy.ru",
        "match_domains": ["dixy.ru", "www.dixy.ru"],
        "product_url_prefix": "https://dixy.ru/catalog/",
        "catalog_url_prefix": "https://dixy.ru/catalog/",
        "category_id_regex": r"/(\d+)/?$",
        "image_hosts": ["dixy.ru"],
        "referer": "https://dixy.ru/",
        "source_markers": {"dixy.ru-dom-snapshot"},
        "filename_prefix": "dixy",
        "sap_codes": ["ONLINE"],
        "default_sap": "ONLINE",
        "paths": {
            "exports": "dixy_exports",
            "categories": "dixy_category_lists",
            "details": "dixy_product_details",
            "photos": "photos_dixy",
        },
    },
    "chizhik": {
        "title": "Чижик",
        "domain": "chizhik.club",
        "www_domain": "chizhik.club",
        "match_domains": ["chizhik.club"],
        "product_url_prefix": "https://chizhik.club/product/",
        "catalog_url_prefix": "https://chizhik.club/catalog/",
        "category_id_regex": r"/(\d+)/?$",
        "image_hosts": ["catalog-images.x5static.net"],
        "referer": "https://chizhik.club/",
        "source_markers": {"chizhik.club-api-snapshot"},
        "filename_prefix": "chizhik",
        "sap_codes": ["HBBN"],
        "default_sap": "HBBN",
        "paths": {
            "exports": "chizhik_exports",
            "categories": "chizhik_category_lists",
            "details": "chizhik_product_details",
            "photos": "photos_chizhik",
        },
    },
    "verny": {
        "title": "Верный",
        "domain": "verno-dostavka.ru",
        "www_domain": "verno-dostavka.ru",
        "match_domains": ["verno-dostavka.ru"],
        "product_url_prefix": "https://app.verno-dostavka.ru/",
        "catalog_url_prefix": "https://app.verno-dostavka.ru/",
        "category_id_regex": r"/(\d+)/?$",
        "image_hosts": ["app.verno-dostavka.ru"],
        "referer": "https://app.verno-dostavka.ru/",
        "source_markers": {"verno-dostavka.ru-api-snapshot"},
        "filename_prefix": "verny",
        "sap_codes": ["ONLINE"],
        "default_sap": "ONLINE",
        "paths": {
            "exports": "verny_exports",
            "categories": "verny_category_lists",
            "details": "verny_product_details",
            "photos": "photos_verny",
        },
    },
    "magnit": {
        "title": "Магнит",
        "domain": "magnit.ru",
        "www_domain": "www.magnit.ru",
        "match_domains": ["magnit.ru", "www.magnit.ru"],
        "product_url_prefix": "https://magnit.ru/product/",
        "catalog_url_prefix": "https://magnit.ru/catalog/",
        "category_id_regex": r"/(\d+)/?$",
        "image_hosts": ["images-foodtech.magnit.ru", "storage.yandexcloud.net"],
        "referer": "https://magnit.ru/",
        "source_markers": {"magnit.ru-api-snapshot"},
        "filename_prefix": "magnit",
        "sap_codes": ["992301"],
        "default_sap": "992301",
        "paths": {
            "exports": "magnit_exports",
            "categories": "magnit_category_lists",
            "details": "magnit_product_details",
            "photos": "photos_magnit",
        },
    },
    "tvoydom": {
        "title": "Твой дом",
        "domain": "tvoydom.ru",
        "www_domain": "tvoydom.ru",
        "match_domains": ["tvoydom.ru"],
        "product_url_prefix": "https://tvoydom.ru/",
        "catalog_url_prefix": "https://tvoydom.ru/catalog/",
        "category_id_regex": r"/(\d+)/?$",
        "image_hosts": ["tvoydom.ru"],
        "referer": "https://tvoydom.ru/",
        "source_markers": {"tvoydom.ru-api-snapshot"},
        "filename_prefix": "tvoydom",
        "sap_codes": ["ONLINE"],
        "default_sap": "ONLINE",
        "paths": {
            "exports": "tvoydom_exports",
            "categories": "tvoydom_category_lists",
            "details": "tvoydom_product_details",
            "photos": "photos_tvoydom",
        },
    },
}

DEFAULT_CHAIN = "5ka"


def get_store(chain: str) -> dict:
    """Вернуть конфиг сети; неизвестная сеть → ValueError."""
    try:
        return STORES[chain]
    except KeyError as exc:
        raise ValueError(f"Неизвестная сеть: {chain!r}") from exc


def normalize_chain(value: str | None) -> str:
    """Привести параметр chain к известному значению; None → сеть по умолчанию."""
    if not value:
        return DEFAULT_CHAIN
    chain = str(value).strip().lower()
    if chain not in STORES:
        raise ValueError(f"Неизвестная сеть: {chain!r}")
    return chain


def chain_from_url(url: str | None) -> str:
    """Определить сеть по hostname URL; неизвестный домен → сеть по умолчанию."""
    host = (urlparse(str(url or "")).hostname or "").lower()
    for chain, cfg in STORES.items():
        if any(host == domain or host.endswith("." + domain) for domain in cfg["match_domains"]):
            return chain
    return DEFAULT_CHAIN


def validate_chain_url(chain: str, url: str | None) -> None:
    """Отклонить URL, если он относится к другой/неизвестной торговой сети."""
    if not url:
        return
    expected = normalize_chain(chain)
    parsed = urlparse(str(url).strip())
    host = (parsed.hostname or "").lower()
    if parsed.scheme not in {"http", "https"} or not host:
        raise ValueError(f"Некорректный URL источника для сети {expected}: {url}")
    actual = None
    for candidate, cfg in STORES.items():
        if any(host == domain or host.endswith("." + domain) for domain in cfg["match_domains"]):
            actual = candidate
            break
    if actual is None:
        raise ValueError(f"Домен {host} не зарегистрирован в Catalog Desk")
    if actual != expected:
        raise ValueError(f"URL относится к сети {actual}, но импорт помечен как {expected}")


# Доменные префиксы source, которые не совпадают с идентификатором сети.
_SOURCE_ALIASES = {
    "verno": "verny",
    "pyaterochka": "5ka",
}


def chain_from_source(source: str | None) -> str | None:
    """Вывести сеть из маркера source; для нейтральных маркеров — None.

    Нейтральные маркеры без доменного префикса (`visible-page-export`)
    остаются неопределёнными: они общие для нескольких сетей.
    """
    text = str(source or "").strip().lower()
    if not text:
        return None
    for chain in STORES:
        if text.startswith(chain.lower() + "."):
            return chain
    for alias, chain in _SOURCE_ALIASES.items():
        if text.startswith(alias):
            return chain
    return None


def allowed_sap(chain: str) -> list[str]:
    """Список разрешённых SAP-кодов сети."""
    return list(get_store(chain)["sap_codes"])


def chain_from_sap(sap: str | None) -> str | None:
    """Определить сеть по SAP-коду; неизвестный код → None."""
    text = str(sap or "").strip()
    for chain, cfg in STORES.items():
        if text in cfg["sap_codes"]:
            return chain
    return None


def chain_from_payload(payload: dict | None) -> str:
    """Сеть экспорта: явное поле → домен URL → маркер source → SAP."""
    if not isinstance(payload, dict):
        return DEFAULT_CHAIN
    if payload.get("chain"):
        return normalize_chain(payload["chain"])
    url = str(payload.get("source_url") or payload.get("product_url") or "").lower()
    for chain, cfg in STORES.items():
        if any(domain in url for domain in cfg["match_domains"]):
            return chain
    inferred = chain_from_source(payload.get("source"))
    if inferred:
        return inferred
    store = payload.get("store") if isinstance(payload.get("store"), dict) else {}
    inferred = chain_from_sap(store.get("sap_code") or payload.get("sap_code"))
    return inferred or DEFAULT_CHAIN


def path_for(chain: str, kind: str) -> Path:
    """Путь к папке данных сети: exports/categories/details/photos."""
    cfg = get_store(chain)
    try:
        return BASE_DIR / cfg["paths"][kind]
    except KeyError as exc:
        raise ValueError(f"Неизвестный тип папки: {kind!r}") from exc


def all_sources() -> set[str]:
    """Объединение маркеров source всех сетей (для валидации загрузки)."""
    result: set[str] = set()
    for cfg in STORES.values():
        result.update(cfg["source_markers"])
    return result


def product_url_prefix(chain: str) -> str:
    """Префикс URL карточки товара сети."""
    return str(get_store(chain)["product_url_prefix"])
