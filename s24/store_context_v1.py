"""Read-only reference mapping for reviewed retailer store snapshots.

This module maps source-declared store codes to independently verified public
store metadata. It never performs network requests and never changes source rows.
"""
from __future__ import annotations

from copy import deepcopy
from typing import Any

MAGNIT_RETAILER_KEY = "magnit"
MAGNIT_SOURCE_SHA256 = "a205c339ced35cbe868873239f4c49e8e4cde7818f6479a7e8da1c46c0b0b498"
MAGNIT_SOURCE_RECORD_COUNT = 21126
MAGNIT_STORE_CODE = "992301"

_MAGNIT_STORE_CONTEXT: dict[str, Any] = {
    "context_status": "matched_reviewed_snapshot",
    "retailer_key": MAGNIT_RETAILER_KEY,
    "source_field": "store_code",
    "source_store_code": MAGNIT_STORE_CODE,
    "source_store_code_type": "string",
    "store_name": "Краснодар 2 Дзержинского",
    "address": "Краснодарский край, Краснодар г, им. Дзержинского ул, дом № 42",
    "regional_center_code": "237000",
    "source_sha256": MAGNIT_SOURCE_SHA256,
    "source_record_count": MAGNIT_SOURCE_RECORD_COUNT,
    "scope": "single_store_snapshot",
    "scope_note": (
        "Этот snapshot описывает одну торговую точку Магнита — Краснодар 2 Дзержинского. "
        "Его нельзя трактовать как ассортимент всей сети Магнит или других магазинов."
    ),
    "reference_checked_on": "2026-12-03",
    "reference_sources": [
        {
            "label": "Справочник торговых точек Магнита (название ТТ и код РЦ)",
            "url": "https://magnit.ru/np/landings/docs/otpusk/shops.pdf",
            "fields": ["store_name", "regional_center_code"],
        },
        {
            "label": "Каталог Магнита для выбранной торговой точки (адрес)",
            "url": "https://magnit.ru/popular/2192114-vse-dorogi-vedut-k-prizam?shopCode=992301",
            "fields": ["address", "shopCode"],
        },
    ],
}


def resolve_store_context(
    retailer_key: str | None,
    source_sha256: str | None,
    source_store_code: Any,
    *,
    source_record_count: int | None = None,
    import_status: str | None = None,
) -> dict[str, Any] | None:
    """Return metadata only for the exact reviewed snapshot and raw string store code."""
    if retailer_key != MAGNIT_RETAILER_KEY:
        return None
    if source_sha256 != MAGNIT_SOURCE_SHA256:
        return None
    if type(source_store_code) is not str or source_store_code != MAGNIT_STORE_CODE:
        return None
    if source_record_count is not None and int(source_record_count) != MAGNIT_SOURCE_RECORD_COUNT:
        return None
    if import_status is not None and import_status != "committed":
        return None
    return deepcopy(_MAGNIT_STORE_CONTEXT)


def resolve_store_context_for_import(
    retailer_key: str | None,
    source_sha256: str | None,
    source_record_count: int | None,
    committed_record_count: int | None,
    import_status: str | None,
) -> dict[str, Any] | None:
    """Resolve context from an import journal row pinned to the reviewed source hash/count."""
    if committed_record_count is None or int(committed_record_count) != MAGNIT_SOURCE_RECORD_COUNT:
        return None
    return resolve_store_context(
        retailer_key, source_sha256, MAGNIT_STORE_CODE,
        source_record_count=source_record_count, import_status=import_status,
    )

