"""AI file reading: lets the upload accept anything a shop owner has.

* Photos and scanned PDFs (receipts, invoices, a sales notebook, a stock count): Claude reads the document
  and returns its lines as a table (OCR + understanding in one step).
* PDFs with real text tables: read without AI (pdfplumber), then cleaned like any spreadsheet.
* Spreadsheets whose columns the rules could not place: Claude matches the columns and says what kind of
  file it is (sales, products, stock, suppliers, customers), so the user is not asked.
* After a sales upload: plain facts about the file ("1 to 30 Nov, 2,999 lines, EGP 1.2 M, best day...")
  and, with the AI on, a two-sentence note in English and Arabic.

All AI calls need ANTHROPIC_API_KEY. Without it, spreadsheets still work (rules + "check the columns"),
text PDFs still work, and photos get a clear message.
"""
from __future__ import annotations

import base64
import io
import json
import logging
import re
from datetime import date

import httpx
import numpy as np
import pandas as pd

from ..config import settings
from ..ml.cleaning import CleaningError
from ..ml.flexible import ROLE_LABELS, ROLES

log = logging.getLogger(__name__)

IMAGE_TYPES = {b"\x89PNG": "image/png", b"\xff\xd8\xff": "image/jpeg", b"GIF8": "image/gif"}
MASTER_FIELDS = {
    "products": ["product_id", "description", "category", "supplier_id", "case_size", "unit_cost_egp", "retail_price_egp"],
    "stock": ["product_id", "stock_on_hand", "on_order_qty"],
    "suppliers": ["supplier_id", "supplier_name", "lead_time_days", "order_day"],
    "customers": ["customer_id", "customer_type", "governorate"],
}


def ai_enabled() -> bool:
    return bool(settings.anthropic_api_key)


def document_type(content: bytes) -> str | None:
    """'pdf', an image media type, or None for spreadsheets and text."""
    if content[:4] == b"%PDF":
        return "pdf"
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp"
    for magic, media in IMAGE_TYPES.items():
        if content.startswith(magic):
            return media
    return None


# ------------------------------------------------------------------------------------------ Claude
def call_claude(content: list, system: str, max_tokens: int = 4000, timeout: float = 120) -> str:
    """One Messages API call; returns the text. Raises CleaningError with a friendly message on failure."""
    if not ai_enabled():
        raise CleaningError("AI reading is off. Add ANTHROPIC_API_KEY to the server settings to read photos and scanned PDFs.")
    try:
        r = httpx.post("https://api.anthropic.com/v1/messages", timeout=timeout,
                       headers={"x-api-key": settings.anthropic_api_key, "anthropic-version": "2023-06-01",
                                "content-type": "application/json"},
                       json={"model": settings.anthropic_model, "max_tokens": max_tokens, "system": system,
                             "messages": [{"role": "user", "content": content}]})
        r.raise_for_status()
        return "".join(b.get("text", "") for b in r.json().get("content", []))
    except httpx.HTTPError as e:
        log.exception("Claude call failed")
        raise CleaningError("The AI reader could not be reached. Try again in a minute, or upload an Excel/CSV file.") from e


def parse_json(text: str) -> dict:
    m = re.search(r"\{.*\}", text, re.S)
    if not m:
        raise CleaningError("The AI reader did not return a table. Try a clearer photo or an Excel/CSV file.")
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError as e:
        raise CleaningError("The AI reader returned an incomplete table. Try a clearer photo or fewer pages.") from e


def _shrink_image(content: bytes, media: str) -> tuple[bytes, str]:
    """Claude accepts images up to 5 MB; phone photos are often bigger. Resize to 2000 px JPEG."""
    if len(content) <= 4_500_000:
        return content, media
    from PIL import Image
    im = Image.open(io.BytesIO(content)).convert("RGB")
    im.thumbnail((2000, 2000))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=85)
    return out.getvalue(), "image/jpeg"


# ------------------------------------------------------------------------------------------ PDFs with text tables
TEXT_TABLES = {"vertical_strategy": "text", "horizontal_strategy": "text"}


def pdf_tables(content: bytes) -> pd.DataFrame | None:
    """Tables from a PDF that has real text (exported from a system). None for scans or PDFs without tables."""
    try:
        import pdfplumber
    except ImportError:
        return None
    rows: list[list] = []
    try:
        with pdfplumber.open(io.BytesIO(content)) as pdf:
            for page in pdf.pages[:200]:
                tables = page.extract_tables() or page.extract_tables(TEXT_TABLES)   # ruled tables, else aligned text
                for table in tables:
                    for r in table:
                        if r and any(c not in (None, "") for c in r):
                            rows.append([None if c is None else str(c).replace("\n", " ").strip() for c in r])
    except Exception:  # noqa: BLE001 - damaged or encrypted PDF: let the AI try
        return None
    if len(rows) < 3:
        return None
    width = max(len(r) for r in rows)
    return pd.DataFrame([r + [None] * (width - len(r)) for r in rows], dtype=object)


# ------------------------------------------------------------------------------------------ OCR + understanding
EXTRACT_SYSTEM = """You read photos and PDFs of documents from small Egyptian shops: sales invoices, receipts, a hand-written
sales notebook, POS reports, product price lists and stock counts. Text may be Arabic, English or both, printed or hand-written.

Return ONLY one JSON object, no other text:
{"kind": "sales" | "products" | "stock" | "other",
 "rows": [ ... one object per line item ... ],
 "note": "one short sentence about what the document is and anything you were unsure of"}

Row fields by kind:
- sales: date (YYYY-MM-DD, or "" if the document has no date), time (HH:MM or ""), invoice_id, product_id, product_name,
  quantity, unit_price, line_total, customer_id, payment_method
- products: product_id, description, category, unit_cost_egp, retail_price_egp
- stock: product_id, description, stock_on_hand

Rules: numbers are plain numbers with Western digits (no currency, no thousands separators). Use "" for anything not on
the document. If one date or invoice number applies to all lines (a single receipt), repeat it on every line. Dates are
day/month/year in Egypt unless clearly otherwise. Returns or refunds get a negative quantity. Leave out subtotal, total,
tax and change lines; a delivery or shipping fee is a line with product_name "Delivery". Copy product names exactly as
written. Never invent lines or numbers; if the document is not one of these kinds, use kind "other" with no rows."""


def ai_extract(content: bytes, media: str, file_name: str) -> dict:
    """OCR and understand a photo or PDF. Returns {"kind", "rows", "note"}."""
    if media == "pdf":
        if len(content) > 30_000_000:
            raise CleaningError("This PDF is too large for the AI reader (30 MB). Split it, or export the report as Excel.")
        block = {"type": "document", "source": {"type": "base64", "media_type": "application/pdf",
                                                "data": base64.b64encode(content).decode()}}
    else:
        content, media = _shrink_image(content, media)
        block = {"type": "image", "source": {"type": "base64", "media_type": media, "data": base64.b64encode(content).decode()}}
    text = call_claude([block, {"type": "text", "text": f"File name: {file_name}. Read every line item."}],
                       EXTRACT_SYSTEM, max_tokens=16000, timeout=240)
    out = parse_json(text)
    if out.get("kind") not in ("sales", "products", "stock") or not out.get("rows"):
        raise CleaningError("The AI reader could not find sales, products or stock in this file. "
                            + (out.get("note") or "Try a clearer photo."))
    return out


def extracted_sales_frame(rows: list[dict]) -> tuple[pd.DataFrame, dict, int]:
    """Rows from the AI reader as a table the sales cleaner understands. Returns (table, roles, lines dated today)."""
    df = pd.DataFrame(rows)
    roles = {}
    for role in ("date", "time", "invoice_id", "product_id", "product_name", "quantity", "unit_price", "line_total",
                 "customer_id", "payment_method"):
        if role in df and df[role].astype(str).str.strip().replace({"None": "", "nan": ""}).ne("").any():
            roles[role] = role
    undated = 0
    if "date" not in roles:
        df["date"], roles["date"] = date.today().isoformat(), "date"
        undated = len(df)
    else:
        empty = df["date"].astype(str).str.strip().isin(["", "None", "nan"])
        undated = int(empty.sum())
        df.loc[empty, "date"] = date.today().isoformat()
    if "unit_price" not in roles and "line_total" not in roles:
        raise CleaningError("The AI reader found no prices on this document.")
    return df.replace({None: np.nan}), roles, undated


# ------------------------------------------------------------------------------------------ column understanding
MAP_SYSTEM = """You match the columns of a spreadsheet exported by a small Egyptian shop to Decisionai fields.
Headers may be Arabic, English, abbreviations or meaningless (A, B, Column 3); use the sample values too.

Return ONLY one JSON object:
{"kind": "sales" | "products" | "stock" | "suppliers" | "customers" | "other",
 "mapping": {"<field>": "<exact column name from the file>", ...},
 "confidence": 0.0-1.0,
 "note": "one short sentence"}

Fields for kind "sales": %s.
Fields for the other kinds: %s.
Only map columns you are confident about; leave a field out if no column fits. Never map one column to two fields.
"sales" needs at least a date, a product (code or name) and a price (unit price or line total)."""


def ai_map_columns(columns: list[str], sample: list[list[str]]) -> dict:
    sales_fields = ", ".join(f"{r} ({ROLE_LABELS[r][0]})" for r in ROLES)
    others = "; ".join(f"{k}: {', '.join(v)}" for k, v in MASTER_FIELDS.items())
    table = json.dumps({"columns": columns, "sample_rows": sample[:8]}, ensure_ascii=False)
    out = parse_json(call_claude([{"type": "text", "text": table}], MAP_SYSTEM % (sales_fields, others), max_tokens=800, timeout=60))
    mapping = {str(k): str(v) for k, v in (out.get("mapping") or {}).items() if v in columns}
    if len(set(mapping.values())) < len(mapping):                 # one column used twice: keep the first
        seen, clean = set(), {}
        for k, v in mapping.items():
            if v not in seen:
                clean[k], _ = v, seen.add(v)
        mapping = clean
    return {"kind": out.get("kind", "other"), "mapping": mapping, "confidence": float(out.get("confidence") or 0),
            "note": str(out.get("note") or "")[:300]}


# ------------------------------------------------------------------------------------------ what is in the file
def file_insights(clean: pd.DataFrame) -> dict:
    """Plain facts about an uploaded sales file, shown on the Upload screen."""
    s = clean[clean.line_type.isin(["sale", "return"])]
    if s.empty:
        return {}
    days = pd.to_datetime(s.invoice_datetime).dt.normalize()
    by_day = s.groupby(days).line_total_egp.sum()
    top = (s.groupby("description").agg(units=("quantity", "sum"), sales=("line_total_egp", "sum"))
           .sort_values("sales", ascending=False).head(3))
    returns = s[s.line_type == "return"].line_total_egp.sum()
    pay = s[s.payment_method.astype(str) != ""].groupby("payment_method").line_total_egp.sum()
    return {
        "first_day": days.min().date().isoformat(), "last_day": days.max().date().isoformat(),
        "days_with_sales": int(days.nunique()), "invoices": int(s.record_id.nunique()), "lines": int(len(s)),
        "units": int(s.quantity.clip(lower=0).sum()), "net_sales_egp": round(float(s.line_total_egp.sum()), 2),
        "returns_egp": round(float(-returns), 2),
        "best_day": {"date": by_day.idxmax().date().isoformat(), "sales_egp": round(float(by_day.max()), 2)},
        "top_products": [{"name": str(n), "units": int(r.units), "sales_egp": round(float(r.sales), 2)} for n, r in top.iterrows()],
        "main_payment": str(pay.idxmax()) if len(pay) else "",
    }


NOTE_SYSTEM = """You explain an uploaded sales file to the owner of a small Egyptian shop. Use ONLY the JSON facts given;
never invent numbers. Write two or three short, practical sentences: what period the file covers and how much was sold,
what stands out (best day, top product, returns, anything the cleaning fixed that the owner should know). Return ONLY
JSON: {"en": "...", "ar": "..."} where "ar" is simple Egyptian-friendly Arabic."""


def ai_note(facts: dict) -> dict | None:
    if not ai_enabled() or not facts:
        return None
    try:
        out = parse_json(call_claude([{"type": "text", "text": json.dumps(facts, ensure_ascii=False, default=str)}],
                                     NOTE_SYSTEM, max_tokens=600, timeout=30))
        return {"en": str(out.get("en", ""))[:800], "ar": str(out.get("ar", ""))[:800]}
    except CleaningError:
        return None
