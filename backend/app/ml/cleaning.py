"""Upload cleaning: turns messy shop exports into one standard sales table.

Supported inputs (detected from the column headers, not the file name):
  * "pos_ar"   - Arabic point-of-sale Excel report (title rows, header row, total row at the end)
  * "online"   - online-store order export (Shopify-style CSV, times in UTC)
  * "standard" - the Decisionai template (same columns as sales_transactions.csv in the dataset)

Every fix is counted, so the Upload screen can show a cleaning report ("41,436 issues fixed").
The logic reproduces data/messy_test_files/clean_reference.csv exactly (see tests/test_cleaning.py).
"""
from __future__ import annotations

import io
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime

import numpy as np
import pandas as pd

STANDARD_COLUMNS = ["source", "record_id", "original_invoice_id", "line_type", "invoice_datetime", "product_id",
                    "description", "quantity", "unit_price_egp", "line_total_egp", "customer_id", "payment_method",
                    "channel", "governorate"]

AR_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩", "0123456789")
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
PAYMENT = {"كاش": "Cash", "نقدي": "Cash", "cash": "Cash", "فيزا": "Card", "visa": "Card", "بطاقة": "Card",
           "انستاباي": "Mobile wallet", "instapay": "Mobile wallet", "محفظة": "Mobile wallet", "فودافون كاش": "Mobile wallet",
           "الدفع عند الاستلام": "Cash on delivery", "cod": "Cash on delivery", "تحويل بنكي": "Bank transfer",
           "bank transfer": "Bank transfer", "credit/debit card": "Card", "card": "Card", "cash on delivery": "Cash on delivery",
           "mobile wallet": "Mobile wallet"}
CHANNEL = {"معرض": "Showroom", "showroom": "Showroom", "واتساب": "WhatsApp", "whatsapp": "WhatsApp", "website": "Website",
           "online": "Website", "موقع": "Website"}
GOVERNORATE = {"القاهرة": "Cairo", "الجيزة": "Giza", "الإسكندرية": "Alexandria", "القليوبية": "Qalyubia", "الدقهلية": "Dakahlia",
               "الشرقية": "Sharqia", "الغربية": "Gharbia", "المنوفية": "Monufia", "البحيرة": "Beheira", "بورسعيد": "Port Said",
               "الإسماعيلية": "Ismailia", "السويس": "Suez", "دمياط": "Damietta", "كفر الشيخ": "Kafr El Sheikh", "الفيوم": "Faiyum",
               "بني سويف": "Beni Suef", "المنيا": "Minya", "أسيوط": "Asyut", "سوهاج": "Sohag", "قنا": "Qena", "الأقصر": "Luxor",
               "أسوان": "Aswan", "البحر الأحمر": "Red Sea", "جنوب سيناء": "South Sinai", "مطروح": "Matrouh",
               "alex": "Alexandria", "cairo": "Cairo", "giza": "Giza", "portsaid": "Port Said", "kafr elsheikh": "Kafr El Sheikh"}

POS_HEADERS = {"رقم الفاتورة": "inv", "التاريخ": "date", "الوقت": "time", "كود الصنف": "code", "اسم الصنف": "name",
               "الكمية": "qty", "سعر الوحدة": "price", "الإجمالي": "total", "كود العميل": "cid", "طريقة الدفع": "pay",
               "قناة البيع": "ch", "الحالة": "status", "فاتورة أصلية": "orig"}
ONLINE_REQUIRED = {"Order ID", "Created At", "Financial Status", "Lineitem SKU", "Lineitem Quantity", "Lineitem Price"}
STANDARD_REQUIRED = {"invoice_id", "invoice_datetime", "product_id", "quantity", "unit_price_egp"}


class CleaningError(ValueError):
    """Raised when a file cannot be understood; the message is shown to the user."""


@dataclass
class FileReport:
    file_name: str
    detected_format: str
    rows_read: int = 0
    lines_out: int = 0
    net_sales_egp: float = 0.0
    issues: Counter = field(default_factory=Counter)
    checks: dict = field(default_factory=dict)

    def as_dict(self) -> dict:
        return {"file_name": self.file_name, "detected_format": self.detected_format, "rows_read": self.rows_read,
                "lines_out": self.lines_out, "net_sales_egp": round(self.net_sales_egp, 2),
                "issues_fixed": int(sum(self.issues.values())),
                "issues": {k: int(v) for k, v in self.issues.most_common()}, "checks": self.checks}


def _norm_name(t) -> str:
    return re.sub(r"\s+", " ", str(t)).strip().upper()


def to_number(v) -> float:
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return np.nan
    if isinstance(v, (int, float, np.integer, np.floating)):
        return float(v)
    t = str(v).translate(AR_DIGITS).replace("ج.م", "").replace("EGP", "").replace(",", "").strip()
    if t == "":
        return np.nan
    neg = t.startswith("-")
    t = t.lstrip("-").strip()
    return -float(t) if neg else float(t)


def _date_kind(v) -> str:
    if isinstance(v, datetime):
        return "excel_date"
    t = str(v).strip()
    if re.search("[٠-٩]", t):
        return "arabic_digits"
    t = t.translate(AR_DIGITS)
    if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", t):
        return "dd/mm/yyyy"
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", t):
        return "yyyy-mm-dd"
    if re.fullmatch(r"\d{1,2}-[A-Za-z]{3}-\d{4}", t):
        return "d-Mon-yyyy"
    return "unknown"


def to_date(v) -> pd.Timestamp:
    if isinstance(v, datetime):
        return pd.Timestamp(v).normalize()
    t = str(v).translate(AR_DIGITS).strip()
    if re.fullmatch(r"\d{1,2}/\d{1,2}/\d{4}", t):
        dd, mm, yy = map(int, t.split("/"))                  # Egyptian format: day first
    elif re.fullmatch(r"\d{4}-\d{2}-\d{2}", t):
        yy, mm, dd = map(int, t.split("-"))
    elif re.fullmatch(r"\d{1,2}-[A-Za-z]{3}-\d{4}", t):
        a, b, c = t.split("-")
        dd, mm, yy = int(a), MONTHS[b.lower()], int(c)
    else:
        raise CleaningError(f"Unknown date format: {v!r}")
    return pd.Timestamp(datetime(yy, mm, dd))


def to_time(v) -> pd.Timedelta:
    if isinstance(v, datetime):
        return pd.Timedelta(hours=v.hour, minutes=v.minute)
    t = str(v).translate(AR_DIGITS).strip()
    m = re.fullmatch(r"(\d{1,2}):(\d{2})(?::\d{2})?\s*([صم]|AM|PM|am|pm)?", t)
    if not m:
        raise CleaningError(f"Unknown time format: {v!r}")
    h, mi, ap = int(m.group(1)), int(m.group(2)), (m.group(3) or "").lower()
    if ap in ("م", "pm") and h != 12:
        h += 12
    if ap in ("ص", "am") and h == 12:
        h = 0
    return pd.Timedelta(hours=h, minutes=mi)


def _fix_years(dates: pd.Series, rep: FileReport) -> pd.Series:
    """A year far from the file's usual year is a typing error (e.g. 2052 for 2025): use the usual year."""
    usual = int(dates.dt.year.mode().iloc[0])
    bad = (dates.dt.year - usual).abs() > 1
    rep.issues["Wrong year corrected"] += int(bad.sum())
    return dates.where(~bad, dates[bad].map(lambda d: d.replace(year=usual)))


def _map_label(value, table: dict, rep: FileReport, issue: str):
    raw = str(value).strip()
    out = table.get(raw.lower(), table.get(raw, raw))
    if out != raw:
        rep.issues[issue] += 1
    return out


# ---------------------------------------------------------------------------------------------- readers
def read_table(content: bytes, file_name: str) -> tuple[pd.DataFrame, str]:
    """Read CSV or Excel bytes; for Excel, find the header row among the first rows."""
    name = file_name.lower()
    if name.endswith((".xlsx", ".xlsm", ".xls")):
        raw = pd.read_excel(io.BytesIO(content), header=None, dtype=object)
        for i in range(min(len(raw), 20)):
            cells = {str(c).strip() for c in raw.iloc[i].tolist()}
            if len(cells & set(POS_HEADERS)) >= 5 or len(cells & STANDARD_REQUIRED) >= 4:
                df = raw.iloc[i + 1:].copy()
                df.columns = [str(c).strip() for c in raw.iloc[i]]
                return df.reset_index(drop=True), detect_format(df.columns)
        raise CleaningError("Could not find the header row in the Excel file.")
    if name.endswith((".csv", ".txt")):
        text = content.decode("utf-8-sig", errors="replace")
        df = pd.read_csv(io.StringIO(text), dtype=str, keep_default_na=False)
        return df, detect_format(df.columns)
    raise CleaningError("Please upload a .xlsx or .csv file.")


def detect_format(columns) -> str:
    cols = {str(c).strip() for c in columns}
    if len(cols & set(POS_HEADERS)) >= 5:
        return "pos_ar"
    if ONLINE_REQUIRED <= cols:
        return "online"
    if STANDARD_REQUIRED <= cols:
        return "standard"
    raise CleaningError("Unknown file layout. Use a POS report, an online-store export, or the Decisionai template.")


# ---------------------------------------------------------------------------------------------- cleaners
def clean_pos(df: pd.DataFrame, products: pd.DataFrame, file_name: str) -> tuple[pd.DataFrame, FileReport]:
    rep = FileReport(file_name, "pos_ar", rows_read=len(df))
    x = df.rename(columns=POS_HEADERS)[list(POS_HEADERS.values())].copy()
    blank = x.isna().all(axis=1) | x.astype(str).apply(lambda c: c.str.strip().isin(["", "nan", "None"])).all(axis=1)
    rep.issues["Blank rows removed"] += int(blank.sum())
    x = x[~blank]
    footer = x[x.inv.isna() & (x.name.astype(str).str.strip() == "الإجمالي")]
    report_total = float(to_number(footer.total.iloc[0])) if len(footer) else None
    x = x[x.inv.notna()]
    test = x.code.astype(str).str.upper().str.startswith("TEST") | x.name.isin(["تجربة", "TEST ITEM"])
    rep.issues["Test entries removed"] += int(test.sum())
    x = x[~test]
    before = len(x)
    x = x.drop_duplicates()
    rep.issues["Duplicate rows removed"] += before - len(x)
    cancelled = x.status.astype(str).str.strip() == "ملغاة"
    rep.issues["Cancelled invoices excluded"] += int(cancelled.sum())
    x = x[~cancelled]

    by_name = {_norm_name(d): pid for pid, d in products.description.items()}
    desc_norm = x.name.map(_norm_name)
    clean_names = x.code.map(lambda c: products.description.get(c) if isinstance(c, str) else None)
    rep.issues["Product names standardised"] += int(((x.name.astype(str) != clean_names) & clean_names.notna()).sum())
    missing_code = ~x.code.map(lambda c: isinstance(c, str))
    rep.issues["Missing product code looked up from name"] += int(missing_code.sum())
    unknown = missing_code & ~desc_norm.isin(by_name)
    if unknown.any():
        raise CleaningError(f"{int(unknown.sum())} rows have no product code and an unknown product name.")
    x["code"] = [c if isinstance(c, str) else by_name[n] for c, n in zip(x.code, desc_norm)]

    for col, issue in (("qty", "Quantity written as text"), ("price", "Price written as text")):
        rep.issues[issue] += int(x[col].map(lambda v: isinstance(v, str)).sum())
    for col in ("qty", "price", "total"):
        x[col] = x[col].map(to_number)
    rep.issues["Missing quantity derived from total"] += int(x.qty.isna().sum())
    rep.issues["Missing price derived from total"] += int(x.price.isna().sum())
    x.loc[x.qty.isna(), "qty"] = x.total / x.price
    x.loc[x.price.isna(), "price"] = x.total / x.qty
    bad = (x.qty * x.price).round(2) != x.total.round(2)
    alt = x.total / x.price
    typo = bad & np.isclose(alt, alt.round()) & np.isclose(x.qty, alt.round() * 10)
    x.loc[typo, "qty"] = alt[typo].round()
    rep.issues["Quantity with an extra zero fixed"] += int(typo.sum())
    rep.issues["Wrong line total recalculated"] += int((bad & ~typo).sum())

    for kind, n in x.date.map(_date_kind).value_counts().items():
        if kind != "dd/mm/yyyy":
            rep.issues[f"Dates converted ({kind})"] += int(n)
    dates = _fix_years(x.date.map(to_date), rep)
    rep.issues["Arabic AM/PM times converted"] += int(x.time.astype(str).str.contains("[صم]").sum())
    times = x.time.map(to_time)

    cid = x.cid.fillna("").astype(str)
    walk_in = cid.str.strip() == "نقدي"
    rep.issues["Walk-in customers marked"] += int(walk_in.sum())
    rep.issues["Customer codes normalised"] += int(((cid != cid.str.strip()) | cid.str.contains("C-")).sum())
    out = pd.DataFrame({
        "source": "POS", "record_id": x.inv.astype(str).values, "original_invoice_id": x.orig.fillna("").astype(str).values,
        "line_type": np.where(x.qty < 0, "return", "sale"), "invoice_datetime": (dates.values + times.values),
        "product_id": x.code.values, "description": x.code.map(products.description).values,
        "quantity": x.qty.round().astype(int).values, "unit_price_egp": x.price.round(2).values,
        "customer_id": cid.str.strip().str.replace("C-", "", regex=False).replace("نقدي", "").values,
        "payment_method": [_map_label(p, PAYMENT, rep, "Payment labels standardised") for p in x.pay],
        "channel": [_map_label(c, CHANNEL, rep, "Channel labels standardised") for c in x.ch], "governorate": ""})
    out["line_total_egp"] = (out.quantity * out.unit_price_egp).round(2)
    rep.issues["Returns kept as negative lines"] += int((out.line_type == "return").sum())
    rep.lines_out, rep.net_sales_egp = len(out), float(out.line_total_egp.sum())
    if report_total is not None:
        rep.checks["report_total_egp"] = report_total
        rep.checks["matches_report_total"] = bool(abs(rep.net_sales_egp - report_total) < 0.01)
    return out[STANDARD_COLUMNS], rep


def clean_online(df: pd.DataFrame, products: pd.DataFrame, file_name: str, tz: str = "Africa/Cairo") -> tuple[pd.DataFrame, FileReport]:
    rep = FileReport(file_name, "online", rows_read=len(df))
    before = len(df)
    w = df.drop_duplicates()
    rep.issues["Duplicate rows removed"] += before - len(w)
    status = w["Financial Status"].str.strip().str.lower()
    rep.issues["Unpaid, refunded or voided orders excluded"] += int((status != "paid").sum())
    w = w[status == "paid"]
    sku_raw = w["Lineitem SKU"].astype(str)
    sku = sku_raw.str.upper().str.strip()
    rep.issues["SKU case standardised"] += int((sku_raw != sku).sum())
    lt = np.where(sku == "SHIPPING", "shipping", np.where(sku == "DISCOUNT", "discount", "sale"))
    rep.issues["Shipping fee lines separated"] += int((lt == "shipping").sum())
    rep.issues["Discount lines separated"] += int((lt == "discount").sum())
    utc = pd.to_datetime(w["Created At"], utc=True)
    rep.issues["UTC times converted to Cairo time"] += len(w)
    local = utc.dt.tz_convert(tz).dt.tz_localize(None)
    q = w["Lineitem Quantity"].astype(str)
    rep.issues["Quantity written as decimal"] += int(q.str.contains(r"\.").sum())
    gov = w.get("Shipping Governorate", pd.Series("", index=w.index)).fillna("")
    cust = w.get("Customer ID", pd.Series("", index=w.index)).fillna("")
    rep.issues["Guest checkouts (no customer)"] += int((cust.str.strip() == "").sum())
    unknown = (lt == "sale") & ~sku.isin(products.index)
    if unknown.any():
        raise CleaningError(f"{int(unknown.sum())} order lines use SKUs that are not in the product list.")
    out = pd.DataFrame({
        "source": "Online store", "record_id": w["Order ID"].str.lstrip("#").values, "original_invoice_id": "",
        "line_type": lt, "invoice_datetime": local.values,
        "product_id": np.where(lt == "sale", sku, ""),
        "description": np.where(lt == "sale", sku.map(products.description), w.get("Lineitem Name", "")),
        "quantity": q.astype(float).round().astype(int).values,
        "unit_price_egp": w["Lineitem Price"].map(to_number).values,
        "customer_id": cust.str.replace("C-", "", regex=False).str.strip().values,
        "payment_method": [_map_label(p, PAYMENT, rep, "Payment labels standardised") for p in w.get("Payment Gateway", "")],
        "channel": "Website",
        "governorate": [_map_label(g, GOVERNORATE, rep, "Governorate names standardised") for g in gov]})
    out["line_total_egp"] = (out.quantity * out.unit_price_egp).round(2)
    rep.lines_out, rep.net_sales_egp = len(out), float(out.line_total_egp.sum())
    return out[STANDARD_COLUMNS], rep


def clean_standard(df: pd.DataFrame, products: pd.DataFrame, file_name: str) -> tuple[pd.DataFrame, FileReport]:
    rep = FileReport(file_name, "standard", rows_read=len(df))
    before = len(df)
    d = df.drop_duplicates()
    rep.issues["Duplicate rows removed"] += before - len(d)
    qty = d.quantity.map(to_number)
    price = d.unit_price_egp.map(to_number)
    pid = d.product_id.astype(str).str.strip().str.upper()
    unknown = ~pid.isin(products.index)
    if unknown.any():
        raise CleaningError(f"{int(unknown.sum())} lines use product codes that are not in the product list.")
    get = lambda c: d[c].fillna("").astype(str) if c in d else pd.Series("", index=d.index)
    out = pd.DataFrame({
        "source": "Upload", "record_id": d.invoice_id.astype(str).values, "original_invoice_id": "",
        "line_type": np.where(qty < 0, "return", "sale"), "invoice_datetime": pd.to_datetime(d.invoice_datetime).values,
        "product_id": pid.values, "description": pid.map(products.description).values,
        "quantity": qty.round().astype(int).values, "unit_price_egp": price.round(2).values,
        "customer_id": get("customer_id").str.replace(".0", "", regex=False).values,
        "payment_method": [_map_label(p, PAYMENT, rep, "Payment labels standardised") for p in get("payment_method")],
        "channel": [_map_label(c, CHANNEL, rep, "Channel labels standardised") for c in get("channel")],
        "governorate": [_map_label(g, GOVERNORATE, rep, "Governorate names standardised") for g in get("governorate")]})
    out["line_total_egp"] = (out.quantity * out.unit_price_egp).round(2)
    rep.lines_out, rep.net_sales_egp = len(out), float(out.line_total_egp.sum())
    return out[STANDARD_COLUMNS], rep


CLEANERS = {"pos_ar": clean_pos, "online": clean_online, "standard": clean_standard}


def clean_upload(content: bytes, file_name: str, products: pd.DataFrame) -> tuple[pd.DataFrame, FileReport]:
    """products: DataFrame indexed by product_id with a `description` column."""
    raw, fmt = read_table(content, file_name)
    clean, rep = CLEANERS[fmt](raw, products, file_name)
    rep.issues = Counter({k: v for k, v in rep.issues.items() if v})
    return clean, rep
