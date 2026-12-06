"""Flexible upload reader: understands sales files from any shop system, not only the three known layouts.

Every SME exports sales differently (Foodics, Odoo, Loyverse, Shopify, WooCommerce, Salla, Zid, a hand-made
Excel sheet...). This module turns any of them into the standard sales table in three steps:

1. Read the file whatever its type, encoding or separator: .xlsx / .xls / .ods (the sheet with the most data
   is used), .csv / .txt / .tsv in UTF-8, UTF-16 or Windows-1256 (Arabic Excel), separated by , ; tab or |.
2. Find the header row wherever it sits, then match each column to a role (date, product, quantity, price...)
   by its name in Arabic or English. Names it does not know are recognised from their content instead.
3. If something required is still unclear, ask the user once ("match your columns"). The answer is saved
   for the store under the file's header signature, so the same layout is automatic next time.

Products that are not in the product list yet are matched by name, otherwise added as new products, so a
shop can start with its sales file alone.
"""
from __future__ import annotations

import csv
import hashlib
import io
import re
from datetime import datetime

import numpy as np
import pandas as pd

from .cleaning import CHANNEL, GOVERNORATE, PAYMENT, STANDARD_COLUMNS, CleaningError, FileReport, _map_label

# ------------------------------------------------------------------------------------------ roles and names
ROLES = ["date", "time", "invoice_id", "product_id", "product_name", "quantity", "unit_price", "line_total",
         "discount", "customer_id", "payment_method", "channel", "governorate", "status", "category", "unit_cost"]
ROLE_LABELS = {
    "date": ("Date", "التاريخ"), "time": ("Time", "الوقت"), "invoice_id": ("Invoice / order number", "رقم الفاتورة"),
    "product_id": ("Product code / SKU", "كود الصنف"), "product_name": ("Product name", "اسم الصنف"),
    "quantity": ("Quantity", "الكمية"), "unit_price": ("Unit price", "سعر الوحدة"), "line_total": ("Line total", "الإجمالي"),
    "discount": ("Discount", "الخصم"), "customer_id": ("Customer", "العميل"), "payment_method": ("Payment method", "طريقة الدفع"),
    "channel": ("Sales channel", "قناة البيع"), "governorate": ("Governorate / city", "المحافظة"),
    "status": ("Status", "الحالة"), "category": ("Category", "الفئة"), "unit_cost": ("Unit cost", "التكلفة"),
}

# Column names seen in Egyptian shop exports. Matching is done on normalised text (see norm()).
SYNONYMS: dict[str, list[str]] = {
    "date": ["date", "invoice date", "order date", "sale date", "sales date", "transaction date", "created at", "created",
             "order created at", "date created", "datetime", "invoice datetime", "invoice_datetime", "time stamp",
             "timestamp", "business date", "receipt date", "paid at", "closed at", "order_date", "date_order", "day",
             "التاريخ", "تاريخ", "تاريخ الفاتوره", "تاريخ البيع", "تاريخ الطلب", "تاريخ العمليه", "تاريخ الاوردر", "اليوم",
             "تاريخ ووقت", "التاريخ والوقت"],
    "time": ["time", "invoice time", "order time", "sale time", "hour", "الوقت", "وقت", "الساعه", "وقت البيع", "وقت الفاتوره"],
    "invoice_id": ["invoice", "invoice id", "invoice no", "invoice number", "invoice_id", "order", "order id", "order no",
                   "order number", "order_id", "receipt", "receipt no", "receipt number", "receipt id", "bill no",
                   "bill number", "transaction id", "transaction no", "reference", "ref", "name", "number", "check number",
                   "رقم الفاتوره", "الفاتوره", "فاتوره", "رقم الطلب", "الطلب", "رقم الاوردر", "رقم الايصال", "الايصال",
                   "رقم العمليه", "مسلسل الفاتوره", "رقم البون"],
    "product_id": ["sku", "product id", "product code", "item code", "item id", "item sku", "code", "barcode", "item number",
                   "product sku", "lineitem sku", "variant sku", "product_id", "item_code", "article", "article code",
                   "internal reference", "default code", "plu",
                   "كود الصنف", "كود", "الكود", "كود المنتج", "رمز الصنف", "الباركود", "باركود", "رقم الصنف", "كود الماده"],
    "product_name": ["product", "product name", "item", "item name", "description", "lineitem name", "product title",
                     "title", "name of product", "item description", "product description", "article name", "variant",
                     "اسم الصنف", "الصنف", "صنف", "اسم المنتج", "المنتج", "منتج", "البيان", "الوصف", "اسم الماده", "الماده"],
    "quantity": ["quantity", "qty", "qty sold", "quantity sold", "units", "units sold", "count", "pcs", "pieces",
                 "lineitem quantity", "item quantity", "sold quantity", "product qty", "product_uom_qty", "no of items",
                 "الكميه", "كميه", "العدد", "عدد", "الكميه المباعه", "عدد القطع", "الوحدات"],
    "unit_price": ["price", "unit price", "unit_price", "selling price", "sale price", "item price", "lineitem price",
                   "price unit", "price_unit", "rate", "unit price egp", "unit_price_egp", "retail price", "price per unit",
                   "السعر", "سعر", "سعر الوحده", "سعر البيع", "سعر القطعه", "سعر الصنف", "الفئه السعريه"],
    "line_total": ["total", "line total", "amount", "net amount", "net sales", "sales", "subtotal", "sub total",
                   "total price", "gross sales", "value", "line amount", "price total", "price_subtotal", "net total",
                   "total amount", "line_total_egp", "total egp", "revenue",
                   "الاجمالي", "اجمالي", "الاجمالي بعد الخصم", "القيمه", "المبلغ", "الصافي", "صافي", "المجموع",
                   "اجمالي السعر", "اجمالي البيع", "قيمه البيع", "المبيعات"],
    "discount": ["discount", "discount amount", "lineitem discount", "discounts", "الخصم", "خصم", "قيمه الخصم"],
    "customer_id": ["customer", "customer id", "customer code", "customer name", "client", "client id", "customer phone",
                    "phone", "mobile", "customer_id", "partner", "email", "customer email", "buyer",
                    "العميل", "كود العميل", "اسم العميل", "رقم العميل", "عميل", "الزبون", "موبايل العميل", "تليفون العميل",
                    "رقم الموبايل", "الموبايل"],
    "payment_method": ["payment", "payment method", "payment type", "payment gateway", "paid by", "tender", "method",
                       "payment_method", "طريقه الدفع", "الدفع", "وسيله الدفع", "نوع الدفع"],
    "channel": ["channel", "sales channel", "source", "order source", "branch", "store", "location", "outlet", "pos",
                "قناه البيع", "القناه", "الفرع", "فرع", "المصدر", "المحل"],
    "governorate": ["governorate", "city", "shipping city", "shipping governorate", "province", "region", "area", "state",
                    "shipping province", "billing city", "المحافظه", "محافظه", "المدينه", "مدينه", "المنطقه"],
    "status": ["status", "order status", "financial status", "payment status", "state", "transaction type", "type",
               "invoice type", "الحاله", "حاله", "حاله الطلب", "نوع الفاتوره", "نوع العمليه"],
    "category": ["category", "product category", "product type", "group", "item group", "department", "family",
                 "الفئه", "التصنيف", "القسم", "المجموعه", "النوع"],
    "unit_cost": ["cost", "unit cost", "cost price", "purchase price", "buying price", "التكلفه", "سعر التكلفه", "سعر الشراء"],
}
NEEDED = "date, product (code or name), quantity and price (unit price or line total)"

CANCELLED = {"cancelled", "canceled", "void", "voided", "refunded", "deleted", "pending", "unpaid", "draft", "failed",
             "ملغاه", "ملغي", "ملغيه", "محذوف", "معلق", "مسوده"}
RETURNS = {"return", "returned", "refund", "credit note", "مرتجع", "مرتجعات", "ارتجاع", "استرجاع"}
SHIPPING = {"shipping", "delivery", "shipping fee", "delivery fee", "shipping cost", "شحن", "الشحن", "توصيل", "التوصيل",
            "مصاريف الشحن", "مصاريف التوصيل", "خدمه التوصيل", "رسوم التوصيل"}
DISCOUNTS = {"discount", "coupon", "promo", "voucher", "خصم", "الخصم", "كوبون", "قسيمه"}
SUMMARY_WORDS = ("total", "grand total", "subtotal", "sum", "الاجمالي", "الإجمالي", "اجمالي", "المجموع", "الإجمالى")

AR_MONTHS = {"يناير": 1, "فبراير": 2, "مارس": 3, "ابريل": 4, "أبريل": 4, "مايو": 5, "يونيو": 6, "يونيه": 6, "يوليو": 7,
             "يوليه": 7, "اغسطس": 8, "أغسطس": 8, "سبتمبر": 9, "اكتوبر": 10, "أكتوبر": 10, "نوفمبر": 11, "ديسمبر": 12}
EN_MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٬", "01234567890123456789.,")


class MappingNeeded(CleaningError):
    """The file was read but some columns are unclear; the payload drives the "match your columns" screen."""

    def __init__(self, payload: dict):
        super().__init__("Please match your columns so Decisionai can read this file.")
        self.payload = payload


# ------------------------------------------------------------------------------------------ text helpers
def norm(text) -> str:
    """Lower-case, unify Arabic letter forms, drop diacritics and punctuation: 'Lineitem_SKU' -> 'lineitem sku'."""
    t = str(text).translate(DIGITS).lower().strip()
    t = re.sub("[ً-ٰٟـ]", "", t)          # tashkeel and tatweel
    t = t.translate(str.maketrans("أإآٱىةؤئ", "اااايهوي"))
    t = re.sub(r"[_\-./\\:#()\[\]{}|*]+", " ", t)
    t = re.sub(r"\b(egp|le|l e|ج م|جنيه)\b", " ", t)
    return re.sub(r"\s+", " ", t).strip()


_SYN = {role: {norm(s) for s in names} for role, names in SYNONYMS.items()}


def header_signature(columns) -> str:
    cols = sorted(norm(c) for c in columns if norm(c) and not norm(c).startswith("unnamed"))
    return hashlib.sha1("|".join(cols).encode()).hexdigest()[:16]


def num(v) -> float:
    """'1,250.50 ج.م' -> 1250.5, '(30)' -> -30, '١٢٫٥' -> 12.5, '' -> nan."""
    if v is None:
        return np.nan
    if isinstance(v, (bool, np.bool_)):
        return np.nan
    if isinstance(v, (int, float, np.integer, np.floating)):
        return float(v)
    t = str(v).translate(DIGITS).strip()
    if t == "" or t.lower() in ("nan", "none", "null", "-", "—"):
        return np.nan
    neg = t.startswith("-") or t.endswith("-") or (t.startswith("(") and t.endswith(")"))
    t = re.sub(r"(?i)ج\.?\s?م\.?|جنيه(ا|ات)?|egp|l\.?e\.?|usd|[£$]", "", t)
    if re.search(r"[A-Za-z\u0621-\u064a]", t):          # still has letters: not a number ("X1", "Size 2")
        return np.nan
    t = re.sub(r"[^\d.,]", "", t).strip(".,")
    if "," in t and "." in t:
        t = t.replace(",", "") if t.rfind(".") > t.rfind(",") else t.replace(".", "").replace(",", ".")
    elif "," in t:
        parts = t.split(",")
        t = t.replace(",", "") if all(len(p) == 3 for p in parts[1:]) else t.replace(",", ".")
    try:
        x = float(t)
    except ValueError:
        return np.nan
    return -x if neg else x


# ------------------------------------------------------------------------------------------ reading
def _decode(content: bytes) -> str:
    if content[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return content.decode("utf-16")
    if content[:3] == b"\xef\xbb\xbf":
        return content[3:].decode("utf-8", errors="replace")
    try:
        return content.decode("utf-8")
    except UnicodeDecodeError:
        pass
    if content[1:2] == b"\x00" or content[0:1] == b"\x00":
        try:
            return content.decode("utf-16-le" if content[1:2] == b"\x00" else "utf-16-be")
        except UnicodeDecodeError:
            pass
    return content.decode("cp1256", errors="replace")        # Arabic Windows / old Excel "CSV"


def _sniff_sep(text: str) -> str:
    sample = "\n".join(text.splitlines()[:50])
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t|").delimiter
    except csv.Error:
        counts = {s: sample.count(s) for s in (",", ";", "\t", "|")}
        return max(counts, key=counts.get)


def read_any(content: bytes, file_name: str) -> tuple[pd.DataFrame, str]:
    """Return the raw grid (no header yet) and a note on what was read (sheet, encoding...)."""
    name = file_name.lower()
    if not content:
        raise CleaningError("The file is empty.")
    if content[:4] == b"%PDF" or content[:4] in (b"\x89PNG", b"\xff\xd8\xff\xe0", b"\xff\xd8\xff\xe1"):
        raise CleaningError("PDF files and pictures can't be read. Export the report from your system as Excel or CSV.")
    is_zip, is_ole = content[:2] == b"PK", content[:4] == b"\xd0\xcf\x11\xe0"
    if name.endswith((".xlsx", ".xlsm", ".xls", ".ods")) or is_zip or is_ole:
        engine = "odf" if name.endswith(".ods") else ("xlrd" if is_ole else None)
        try:
            sheets = pd.read_excel(io.BytesIO(content), sheet_name=None, header=None, dtype=object, engine=engine)
        except ImportError as e:
            raise CleaningError("Old .xls files need the xlrd package on the server. Save the file as .xlsx and upload again.") from e
        except Exception as e:  # noqa: BLE001
            if not is_ole:
                raise CleaningError("Could not open this spreadsheet. Save it again as .xlsx or .csv and upload it.") from e
            sheets = None
        if sheets is not None:
            filled = {k: int(v.notna().sum().sum()) for k, v in sheets.items()}
            best = max(filled, key=filled.get)
            if filled[best] == 0:
                raise CleaningError("The spreadsheet has no data.")
            return sheets[best], f"sheet '{best}'" if len(sheets) > 1 else ""
    text = _decode(content)
    if text.lstrip().lower().startswith(("<html", "<!doctype", "<table")):     # "Excel" exports that are really HTML
        try:
            tables = pd.read_html(io.StringIO(text), header=None)
            best = max(tables, key=lambda t: t.size)
            return best.astype(object), "html table"
        except Exception as e:  # noqa: BLE001
            raise CleaningError("Could not read the table in this file. Save it as .xlsx or .csv and upload it.") from e
    sep = _sniff_sep(text)
    rows = list(csv.reader(io.StringIO(text), delimiter=sep))
    if not rows:
        raise CleaningError("The file is empty.")
    width = max(len(r) for r in rows)
    grid = pd.DataFrame([r + [""] * (width - len(r)) for r in rows], dtype=object)
    grid = grid.map(lambda v: None if v is None or str(v).strip() == "" else v)
    sep_name = {"\t": "tab", ";": "semicolon", "|": "pipe"}.get(sep)
    return grid, f"{sep_name}-separated" if sep_name else ""


def _row_score(cells) -> int:
    score = 0
    for c in cells:
        n = norm(c) if c is not None and str(c).strip() else ""
        if n and any(n in names for names in _SYN.values()):
            score += 2
        elif n and any(n.startswith(s) or s in n.split(" ") for names in _SYN.values() for s in names if len(s) > 3):
            score += 1
    return score


def find_header(raw: pd.DataFrame) -> int:
    """The header is the row (among the first 40) whose cells look most like column names."""
    best, best_score = None, 0
    for i in range(min(len(raw), 40)):
        cells = [c for c in raw.iloc[i].tolist() if c is not None and not (isinstance(c, float) and np.isnan(c))]
        if len(cells) < 2:
            continue
        s = _row_score(cells)
        if s > best_score:
            best, best_score = i, s
    if best is not None and best_score >= 3:
        return best
    for i in range(min(len(raw), 40)):                          # fallback: first row of mostly text cells
        cells = [c for c in raw.iloc[i].tolist() if c is not None and str(c).strip() and str(c) != "nan"]
        if len(cells) >= 2 and sum(np.isnan(num(c)) and not isinstance(c, datetime) for c in cells) >= 0.7 * len(cells):
            return i
    raise CleaningError("Could not find the row with the column names. Make sure the file has a header row.")


def frame_from(raw: pd.DataFrame, header_row: int) -> pd.DataFrame:
    head = []
    for j, c in enumerate(raw.iloc[header_row].tolist()):
        h = str(c).strip() if c is not None and str(c).strip() not in ("", "nan", "None") else f"Column {j + 1}"
        while h in head:
            h += " (2)"
        head.append(h)
    df = raw.iloc[header_row + 1:].copy()
    df.columns = head
    df = df.loc[:, [c for c in df.columns if not (c.startswith("Column ") and df[c].isna().all())]]
    return df.reset_index(drop=True)


# ------------------------------------------------------------------------------------------ dates
def _excel_serial(x: float):
    return pd.Timestamp("1899-12-30") + pd.Timedelta(days=float(x))


def parse_dates(col: pd.Series) -> tuple[pd.Series, str]:
    """Parse a column of dates written in any common way. Day-first unless the data shows month-first."""
    s = col.copy()
    out = pd.Series(pd.NaT, index=s.index, dtype="datetime64[ns]")
    is_dt = s.map(lambda v: isinstance(v, (datetime, pd.Timestamp)))
    if is_dt.any():
        out[is_dt] = pd.to_datetime(s[is_dt].map(lambda v: pd.Timestamp(v).tz_localize(None) if getattr(v, "tzinfo", None) else pd.Timestamp(v)))
    rest = ~is_dt & s.notna()
    txt = s[rest].map(lambda v: str(v).translate(DIGITS).strip())
    nums = txt.map(num)
    serial = nums.between(20000, 80000) & txt.str.fullmatch(r"\d+(\.\d+)?")
    if serial.any():
        out[serial[serial].index] = nums[serial].map(_excel_serial).values
    txt = txt[~serial]
    note = ""
    if len(txt):
        for ar, m in AR_MONTHS.items():
            txt = txt.str.replace(ar, f" {m} ", regex=False)
        txt = txt.str.replace(r"\s*([صم])\b", lambda m: " AM" if m.group(1) == "ص" else " PM", regex=True)
        slash = txt.str.extract(r"^(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{2,4})")
        dayfirst = True
        if slash[0].notna().any():
            a, b = slash[0].dropna().astype(int), slash[1].dropna().astype(int)
            if (b > 12).any() and not (a > 12).any():
                dayfirst, note = False, "month/day/year"
        iso = txt.str.match(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}")
        parsed = pd.Series(pd.NaT, index=txt.index, dtype="datetime64[ns]")
        if iso.any():
            parsed[iso] = _to_dt(txt[iso], dayfirst=False)
        if (~iso).any():
            parsed[~iso] = _to_dt(txt[~iso], dayfirst=dayfirst)
        out[parsed.index] = parsed
    return out, note


def _to_dt(t: pd.Series, dayfirst: bool) -> pd.Series:
    def one(v):
        try:
            ts = pd.to_datetime(v, dayfirst=dayfirst, utc=True)
            return ts.tz_convert("Africa/Cairo").tz_localize(None) if re.search(r"(Z|[+-]\d{2}:?\d{2})$", v) else ts.tz_localize(None)
        except (ValueError, TypeError, OverflowError):
            return pd.NaT
    uniq = {v: one(v) for v in t.unique()}
    return pd.to_datetime(t.map(uniq))


def parse_times(col: pd.Series) -> pd.Series:
    def one(v):
        if isinstance(v, datetime):
            return pd.Timedelta(hours=v.hour, minutes=v.minute)
        if hasattr(v, "hour") and hasattr(v, "minute"):
            return pd.Timedelta(hours=v.hour, minutes=v.minute)
        if isinstance(v, (float, int)) and not np.isnan(v) and 0 <= v < 1:      # Excel time fraction
            return pd.Timedelta(days=float(v)).round("min")
        t = str(v).translate(DIGITS).strip()
        m = re.search(r"(\d{1,2}):(\d{2})(?::\d{2})?\s*([صم]|am|pm|AM|PM)?", t)
        if not m:
            return pd.Timedelta(0)
        h, mi, ap = int(m.group(1)), int(m.group(2)), (m.group(3) or "").lower()
        h = h + 12 if ap in ("م", "pm") and h != 12 else (0 if ap in ("ص", "am") and h == 12 else h)
        return pd.Timedelta(hours=h % 24, minutes=mi)
    return col.map(one)


# ------------------------------------------------------------------------------------------ column roles
def _share(mask: pd.Series) -> float:
    return float(mask.mean()) if len(mask) else 0.0


def guess_roles(df: pd.DataFrame) -> tuple[dict, dict]:
    """Return ({role: column}, {role: 'name' | 'content'}) for the columns it can recognise."""
    roles, how, used = {}, {}, set()
    normed = {c: norm(c) for c in df.columns}
    for exact in (True, False):                             # exact names first, then partial matches
        for role in ROLES:
            if role in roles:
                continue
            for c, n in normed.items():
                if c in used or not n:
                    continue
                hit = n in _SYN[role] if exact else any(
                    len(s) > 3 and (n.startswith(s + " ") or n.endswith(" " + s)) for s in _SYN[role])
                if hit:
                    roles[role], how[role] = c, "name"
                    used.add(c)
                    break
    if "date" in roles and roles["date"] == roles.get("time"):
        roles.pop("time")
    sample = df.head(300)
    free = [c for c in df.columns if c not in used and sample[c].notna().any()]
    if "date" not in roles:
        for c in free:
            v = sample[c].dropna()
            parsed, _ = parse_dates(v)
            looks = v.map(lambda x: isinstance(x, datetime) or bool(re.search(r"\d{1,4}[/\-.]\d{1,2}[/\-.]\d{1,4}", str(x).translate(DIGITS))))
            if _share(parsed.notna() & looks) >= 0.8:
                roles["date"], how["date"] = c, "content"
                free.remove(c)
                break
    numeric = {c: sample[c].dropna().map(num) for c in free}
    numeric = {c: v for c, v in numeric.items() if len(v) and _share(v.notna()) >= 0.9}
    if "quantity" not in roles:
        for c, v in numeric.items():
            v = v.dropna()
            if _share((v == v.round()) & (v.abs() < 1000)) >= 0.95 and v.abs().median() <= 50 and v.nunique() > 1:
                roles["quantity"], how["quantity"] = c, "content"
                break
    money = [c for c, v in numeric.items() if c != roles.get("quantity") and v.dropna().abs().median() > 0]
    if "unit_price" not in roles and "line_total" not in roles and money:
        roles["unit_price"], how["unit_price"] = money[0], "content"
    return roles, how


def needs_mapping(roles: dict, how: dict) -> list[str]:
    missing = []
    if "date" not in roles:
        missing.append("date")
    if "product_id" not in roles and "product_name" not in roles:
        missing.append("product_name")
    if "unit_price" not in roles and "line_total" not in roles:
        missing.append("unit_price")
    if "quantity" not in roles and not ("unit_price" in roles and "line_total" in roles):
        missing.append("quantity")
    unsure = [r for r, h in how.items() if h == "content" and r in ("quantity", "unit_price", "line_total")]
    return missing + unsure


def mapping_payload(df: pd.DataFrame, roles: dict, problems: list[str], signature: str, note: str) -> dict:
    sample = df.head(5).astype(object).where(df.head(5).notna(), "")
    return {"needs_mapping": True, "signature": signature, "columns": list(df.columns), "guesses": roles,
            "missing": problems, "read_as": note, "rows_read": len(df),
            "sample": [[str(v)[:40] for v in r] for r in sample.values.tolist()],
            "roles": [{"role": r, "en": ROLE_LABELS[r][0], "ar": ROLE_LABELS[r][1],
                       "required": r in ("date", "quantity", "unit_price", "product_name")} for r in ROLES]}


# ------------------------------------------------------------------------------------------ the cleaner
def _text(df, roles, role) -> pd.Series:
    c = roles.get(role)
    if c is None or c not in df:
        return pd.Series("", index=df.index)
    return df[c].map(lambda v: "" if v is None or (isinstance(v, float) and np.isnan(v)) else str(v).strip())


def _code(v: str) -> str:
    t = str(v).translate(DIGITS).strip().upper()
    return t[:-2] if re.fullmatch(r"\d+\.0", t) else t


def clean_generic(df: pd.DataFrame, products: pd.DataFrame, file_name: str, roles: dict, note: str = "",
                  label: str = "auto") -> tuple[pd.DataFrame, FileReport, pd.DataFrame]:
    """Clean a sales table whose columns are described by `roles`. Returns (clean lines, report, new products)."""
    rep = FileReport(file_name, label if not note else f"{label} ({note})", rows_read=len(df))
    roles = {r: c for r, c in roles.items() if c in df.columns}
    d = df.copy()
    blank = d.map(lambda v: v is None or str(v).strip() in ("", "nan", "None", "NaT")).all(axis=1)
    rep.issues["Blank rows removed"] += int(blank.sum())
    d = d[~blank]
    before = len(d)
    d = d.drop_duplicates()
    rep.issues["Duplicate rows removed"] += before - len(d)

    pid_raw, name = _text(d, roles, "product_id"), _text(d, roles, "product_name")
    first = d.apply(lambda r: " ".join("" if v is None else str(v) for v in r.values[:3]).lower(), axis=1)
    summary = (pid_raw == "") & (name == "") | ((pid_raw == "") & name.map(norm).isin({norm(w) for w in SUMMARY_WORDS}))
    summary |= first.map(lambda t: any(t.strip().startswith(w) for w in SUMMARY_WORDS)) & (pid_raw == "")
    rep.issues["Total and empty-product rows skipped"] += int(summary.sum())
    d, pid_raw, name = d[~summary], pid_raw[~summary], name[~summary]
    test = pid_raw.str.upper().str.startswith("TEST") | name.str.upper().isin(["TEST", "TEST ITEM", "تجربه", "تجربة"])
    rep.issues["Test entries removed"] += int(test.sum())
    d, pid_raw, name = d[~test], pid_raw[~test], name[~test]

    special = pd.Series("sale", index=d.index)
    for words, kind in ((SHIPPING, "shipping"), (DISCOUNTS, "discount")):
        w = {norm(x) for x in words}
        special[pid_raw.map(norm).isin(w) | name.map(norm).isin(w)] = kind
    rep.issues["Shipping fee lines separated"] += int((special == "shipping").sum())
    rep.issues["Discount lines separated"] += int((special == "discount").sum())
    status = _text(d, roles, "status").map(norm)
    cancelled = status.isin({norm(w) for w in CANCELLED})
    rep.issues["Cancelled, unpaid or void lines excluded"] += int(cancelled.sum())
    keep = ~cancelled
    d, pid_raw, name, status, special = d[keep], pid_raw[keep], name[keep], status[keep], special[keep]
    is_return = status.isin({norm(w) for w in RETURNS})

    # numbers
    qty = d[roles["quantity"]].map(num) if "quantity" in roles else pd.Series(np.nan, index=d.index)
    price = d[roles["unit_price"]].map(num) if "unit_price" in roles else pd.Series(np.nan, index=d.index)
    total = d[roles["line_total"]].map(num) if "line_total" in roles else pd.Series(np.nan, index=d.index)
    for role, s in (("quantity", qty), ("unit_price", price), ("line_total", total)):
        if role in roles:
            txt = d[roles[role]].map(lambda v: isinstance(v, str) and bool(re.search(r"[^\d.\-]", v.strip())))
            rep.issues["Numbers written as text converted"] += int(txt.sum())
    if "quantity" not in roles:
        qty = pd.Series(1.0, index=d.index)
        rep.issues["No quantity column: each line counted as 1"] += len(d)
    miss_q = qty.isna() & total.notna() & price.notna() & (price != 0)
    qty[miss_q] = (total / price)[miss_q]
    miss_p = price.isna() & total.notna() & qty.notna() & (qty != 0)
    price[miss_p] = (total / qty)[miss_p].abs()
    rep.issues["Missing quantity derived from total"] += int(miss_q.sum())
    rep.issues["Missing price derived from total"] += int(miss_p.sum())
    qty = qty.fillna(1)
    rep.issues["Returns kept as negative lines"] += int((is_return & (qty > 0)).sum())
    qty = qty.where(~(is_return & (qty > 0)), -qty)
    bad = price.isna() | qty.isna()
    rep.issues["Lines without a price skipped"] += int(bad.sum())
    d, pid_raw, name, qty, price, total, is_return, special = (x[~bad] for x in (d, pid_raw, name, qty, price, total, is_return, special))
    if d.empty:
        raise CleaningError("No sales lines were left after cleaning. Check that the right columns were chosen.")

    # dates
    dates, dnote = parse_dates(d[roles["date"]])
    if dnote:
        rep.issues[f"Dates read as {dnote}"] += len(d)
    nodate = dates.isna()
    if _share(nodate) > 0.2:
        raise CleaningError(f"{int(nodate.sum())} of {len(d)} dates could not be read in the column '{roles['date']}'.")
    rep.issues["Lines with an unreadable date skipped"] += int(nodate.sum())
    keep = ~nodate
    d, pid_raw, name, qty, price, total, dates, special = (x[keep] for x in (d, pid_raw, name, qty, price, total, dates, special))
    if "time" in roles:
        has_time = (dates.dt.hour + dates.dt.minute) > 0
        dates = dates.where(has_time, dates + parse_times(d[roles["time"]]))
    usual = int(dates.dt.year.mode().iloc[0])
    wrong = (dates.dt.year - usual).abs() > 1
    rep.issues["Wrong year corrected"] += int(wrong.sum())
    dates = dates.where(~wrong, dates[wrong].map(lambda x: x.replace(year=usual)))

    # products
    known = {str(k).upper(): k for k in products.index}
    by_name = {norm(v): k for k, v in products.description.items()} if len(products) else {}
    codes = pid_raw.map(_code)
    pid, new = [], {}
    cat = _text(d, roles, "category")
    cost = d[roles["unit_cost"]].map(num) if "unit_cost" in roles else pd.Series(np.nan, index=d.index)
    from_name = 0
    for code, nm, c, pr, co, kind in zip(codes, name, cat, price, cost, special):
        if kind != "sale":
            pid.append("")
            continue
        if code and code in known:
            pid.append(known[code])
            continue
        if nm and norm(nm) in by_name:
            pid.append(by_name[norm(nm)])
            from_name += 1
            continue
        key = code or ("N-" + hashlib.sha1(norm(nm).encode()).hexdigest()[:8].upper())
        if key not in new:
            new[key] = {"product_id": key, "description": (nm or code)[:200], "category": (c or "Uncategorised")[:80],
                        "unit_cost_egp": float(co) if co == co else 0.0, "prices": []}
        new[key]["prices"].append(pr)
        pid.append(key)
    rep.issues["Products matched by name"] += from_name if "product_id" in roles else 0
    rep.issues["New products added to your list"] += len(new)
    new_products = pd.DataFrame([{**{k: v for k, v in p.items() if k != "prices"},
                                  "retail_price_egp": float(np.nanmedian(np.abs(p["prices"]))) if p["prices"] else 0.0}
                                 for p in new.values()],
                                columns=["product_id", "description", "category", "unit_cost_egp", "retail_price_egp"])
    desc = {**products.description.to_dict(), **{k: p["description"] for k, p in new.items()}}

    inv = _text(d, roles, "invoice_id").str.lstrip("#")
    if (inv == "").all():
        # no invoice number: a stable id from the date and row content, so re-uploading the same file replaces it
        inv = pd.Series([hashlib.sha1(f"{t}|{p}|{q}|{r}".encode()).hexdigest()[:12]
                         for t, p, q, r in zip(dates, pid, qty, price)], index=d.index)
        rep.issues["Invoice numbers created (none in file)"] += len(d)
    qty_i = qty.round().astype(int)
    rep.issues["Quantities rounded to whole units"] += int((qty != qty.round()).sum())
    unit = price.abs().round(2).where(special == "sale", price.round(2))
    line_total = (qty_i * unit).round(2)
    if "discount" in roles:
        disc = d[roles["discount"]].map(num).fillna(0).abs()
        has = disc > 0
        rep.issues["Line discounts applied"] += int(has.sum())
        line_total = line_total - np.sign(qty_i) * disc
    elif "line_total" in roles and "unit_price" in roles:
        given = total.round(2)
        diff = given.notna() & ((given - line_total).abs() > 0.01) & (given.abs() < line_total.abs())
        rep.issues["Line totals with a discount kept"] += int(diff.sum())
        line_total = line_total.where(~diff, np.sign(qty_i) * given.abs())
    out = pd.DataFrame({
        "source": "Upload", "record_id": inv.values, "original_invoice_id": "",
        "line_type": np.where(special != "sale", special, np.where(qty_i < 0, "return", "sale")), "invoice_datetime": dates.values,
        "product_id": pid, "description": [desc.get(p, "") if p else n for p, n in zip(pid, name)],
        "quantity": qty_i.values, "unit_price_egp": unit.values, "line_total_egp": line_total.round(2).values,
        "customer_id": _text(d, roles, "customer_id").str.replace(r"\.0$", "", regex=True).str[:40].values,
        "payment_method": [_map_label(p, PAYMENT, rep, "Payment labels standardised") for p in _text(d, roles, "payment_method")],
        "channel": [_map_label(c, CHANNEL, rep, "Channel labels standardised") for c in _text(d, roles, "channel")],
        "governorate": [_map_label(g, GOVERNORATE, rep, "Governorate names standardised") for g in _text(d, roles, "governorate")]})
    out = out[out.quantity != 0]
    rep.lines_out, rep.net_sales_egp = len(out), float(out.line_total_egp.sum())
    rep.checks["columns_used"] = {r: c for r, c in roles.items()}
    if "line_total" in roles:
        rep.checks["file_total_egp"] = round(float(total.sum()), 2)
    return out[STANDARD_COLUMNS], rep, new_products


def prepare(content: bytes, file_name: str) -> tuple[pd.DataFrame, str, str]:
    """Read any file and return (table with headers, header signature, note on how it was read)."""
    raw, note = read_any(content, file_name)
    raw = raw.dropna(how="all").dropna(axis=1, how="all").reset_index(drop=True)
    if raw.empty:
        raise CleaningError("The file has no data.")
    df = frame_from(raw, find_header(raw))
    return df, header_signature(df.columns), note


def clean_any(content: bytes, file_name: str, products: pd.DataFrame, mapping: dict | None = None,
              saved: dict | None = None, mapping_label: str = "your column match") -> tuple[pd.DataFrame, FileReport, pd.DataFrame, str]:
    """Clean a sales file of any layout. Returns (lines, report, new products, header signature).

    Order: the user's column match (if given) > the three known layouts > a layout saved for this store >
    automatic recognition. Raises MappingNeeded when it is not sure, so the user can match the columns once.
    products: DataFrame indexed by product_id with a `description` column (may be empty).
    """
    from collections import Counter

    from .cleaning import CLEANERS, read_table

    def tidy(rep):
        rep.issues = Counter({k: v for k, v in rep.issues.items() if v})
        return rep

    if not mapping:
        try:
            raw, fmt = read_table(content, file_name)
            clean, rep = CLEANERS[fmt](raw, products, file_name)
            return clean, tidy(rep), pd.DataFrame(columns=["product_id"]), fmt
        except CleaningError:
            pass                                     # not one of the known layouts, or new products: read it generically
        except (KeyError, ValueError, TypeError, IndexError):
            pass
    df, sig, note = prepare(content, file_name)
    if mapping:
        bad = [c for c in mapping.values() if c not in df.columns]
        if bad:
            raise CleaningError(f"These columns are not in the file: {', '.join(map(str, bad))}.")
        roles, label = {r: c for r, c in mapping.items() if r in ROLES and c}, mapping_label
    elif saved and sig in saved:
        roles, label = {r: c for r, c in saved[sig].items() if c in df.columns}, "saved layout"
    else:
        roles, how = guess_roles(df)
        problems = needs_mapping(roles, how)
        if problems:
            raise MappingNeeded(mapping_payload(df, roles, problems, sig, note))
        label = "auto-detected"
    if not ("date" in roles and ("product_id" in roles or "product_name" in roles)
            and ("unit_price" in roles or "line_total" in roles)):
        raise MappingNeeded(mapping_payload(df, roles, needs_mapping(roles, {}), sig, note))
    clean, rep, new = clean_generic(df, products, file_name, roles, note, label)
    return clean, tidy(rep), new, sig
