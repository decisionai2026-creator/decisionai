"""Uploads from any shop system: different file types, encodings, separators, header positions and column names."""
import io
from pathlib import Path

import pandas as pd
import pytest

from app.ml.flexible import MappingNeeded, clean_any, guess_roles, header_signature, norm, num, parse_dates

MESSY = Path(__file__).resolve().parents[2] / "data" / "messy_test_files"
EMPTY = pd.DataFrame(columns=["description"]).rename_axis("product_id")


def xlsx(frames: dict, startrow: int = 0) -> bytes:
    b = io.BytesIO()
    with pd.ExcelWriter(b) as w:
        for name, df in frames.items():
            df.to_excel(w, sheet_name=name, index=False, startrow=startrow)
    return b.getvalue()


def test_text_helpers():
    assert norm("  Lineitem_SKU ") == "lineitem sku"
    assert norm("الإجمالي") == norm("الاجمالى".replace("ى", "ي")) == "الاجمالي"
    assert num("1,250.50 ج.م") == 1250.5 and num("١٢٫٥") == 12.5 and num("(30)") == -30 and num("12,5") == 12.5
    assert num("EGP 2.500,75") == 2500.75 and pd.isna(num("")) and pd.isna(num("abc")) and pd.isna(num("X1"))
    assert num("45 جنيه") == 45 and num("L.E 30") == 30 and num("$12") == 12
    d, note = parse_dates(pd.Series(["11/25/2025", "12/01/2025"]))
    assert note == "month/day/year" and d.iloc[0] == pd.Timestamp("2025-11-25")
    d, _ = parse_dates(pd.Series(["05/11/2025", "2025-11-06", "45974", "7 نوفمبر 2025", "8-Nov-2025 14:30"]))
    assert list(d.dt.strftime("%Y-%m-%d")) == ["2025-11-05", "2025-11-06", "2025-11-13", "2025-11-07", "2025-11-08"]


def test_foodics_style_arabic_csv_semicolon_windows_1256(products):
    rows = [("1001", "05/11/2025 13:20", "HOUSE SHAPE PENCIL SHARPENER", "2", "15,50", "كاش", "مكتمل"),
            ("1002", "13/11/2025 09:05 م", "كوباية زجاج", "1", "45", "فيزا", "ملغاة"),
            ("1003", "14/11/2025", "كوباية زجاج", "3", "45 ج.م", "انستاباي", "مرتجع"),
            ("1004", "14/11/2025", "توصيل", "1", "30", "كاش", "مكتمل"),
            ("", "", "الإجمالي", "", "", "", "")]
    text = "تقرير المبيعات\nالفرع: المعادي\n\nرقم الإيصال;تاريخ البيع;اسم المنتج;الكمية;السعر;طريقة الدفع;الحالة\n"
    text += "\n".join(";".join(r) for r in rows)
    clean, rep, new, _ = clean_any(text.encode("cp1256"), "foodics.csv", products)
    assert list(clean.record_id) == ["1001", "1003", "1004"]
    assert clean.product_id.iloc[0] == "16219"                      # matched to the product list by name
    assert clean.quantity.tolist() == [2, -3, 1] and clean.line_type.tolist() == ["sale", "return", "shipping"]
    assert clean.payment_method.tolist() == ["Cash", "Mobile wallet", "Cash"]
    assert len(new) == 1 and new.description.iloc[0] == "كوباية زجاج" and new.retail_price_egp.iloc[0] == 45
    assert rep.issues["Cancelled, unpaid or void lines excluded"] == 1 and rep.detected_format.startswith("auto")


def test_excel_with_title_rows_several_sheets_and_us_dates(products):
    orders = pd.DataFrame({"Order": ["#5001", "#5002"], "Date": ["11/25/2025", "11/26/2025"], "SKU": ["16219", "NEW-1"],
                           "Product": ["x", "Mug"], "Qty": [1, 2], "Total": ["EGP 15.50", "EGP 100"]})
    content = xlsx({"Cover": pd.DataFrame({"Report": ["Sales"]}), "Orders": orders}, startrow=3)
    clean, rep, new, _ = clean_any(content, "orders.xlsx", products)
    assert "sheet 'Orders'" in rep.detected_format
    assert clean.invoice_datetime.dt.strftime("%Y-%m-%d").tolist() == ["2025-11-25", "2025-11-26"]
    assert clean.unit_price_egp.tolist() == [15.5, 50.0] and clean.line_total_egp.tolist() == [15.5, 100.0]
    assert new.product_id.tolist() == ["NEW-1"]


def test_utf16_tab_separated_and_excel_serial_dates(products):
    df = pd.DataFrame({"Business Date": [45974, 45975], "Item Name": ["Pen", "Pen"], "Quantity": [2, 1], "Price": [5, 5]})
    clean, rep, _, _ = clean_any(df.to_csv(index=False, sep="\t").encode("utf-16"), "loyverse.txt", products)
    assert "tab-separated" in rep.detected_format and len(clean) == 2
    assert clean.invoice_datetime.iloc[0] == pd.Timestamp("2025-11-13")
    assert clean.record_id.nunique() == 2                            # ids created when the file has none


def test_unclear_columns_ask_once_then_remember(products):
    df = pd.DataFrame({"A": ["2025-11-01", "2025-11-02"], "B": ["Pen", "Cup"], "C": [3, 4], "D": [10.0, 20.0]})
    content = df.to_csv(index=False).encode()
    with pytest.raises(MappingNeeded) as e:
        clean_any(content, "weird.csv", products)
    p = e.value.payload
    assert p["columns"] == ["A", "B", "C", "D"] and p["guesses"]["date"] == "A" and "product_name" in p["missing"]
    assert p["signature"] == header_signature(["A", "B", "C", "D"]) and len(p["sample"]) == 2
    mapping = {"date": "A", "product_name": "B", "quantity": "C", "unit_price": "D"}
    clean, rep, _, sig = clean_any(content, "weird.csv", products, mapping=mapping)
    assert rep.detected_format == "your column match" and clean.line_total_egp.sum() == 110
    clean, rep, _, _ = clean_any(content, "weird.csv", products, saved={sig: mapping})
    assert rep.detected_format == "saved layout"


def test_column_names_from_common_systems():
    cols = {"Shopify": ["Name", "Created at", "Lineitem sku", "Lineitem name", "Lineitem quantity", "Lineitem price", "Financial Status"],
            "Odoo": ["Order Reference", "Order Date", "Internal Reference", "Product", "Quantity", "Unit Price", "Subtotal"],
            "Salla": ["رقم الطلب", "تاريخ الطلب", "رمز الصنف", "اسم المنتج", "الكمية", "سعر القطعة", "حالة الطلب"],
            "Manual": ["التاريخ", "الصنف", "العدد", "السعر", "اسم العميل"]}
    for system, c in cols.items():
        roles, how = guess_roles(pd.DataFrame([["1"] * len(c)], columns=c))
        assert {"date", "quantity"} <= set(roles), system
        assert "unit_price" in roles or "line_total" in roles, system
        assert "product_id" in roles or "product_name" in roles, system
        assert all(h == "name" for h in how.values()), system


@pytest.mark.parametrize("name", ["pos_sales_report_sep-nov-2025.xlsx", "online_store_orders_sep-nov-2025.csv"])
def test_known_layouts_still_use_their_cleaners(products, name):
    _, rep, new, fmt = clean_any((MESSY / name).read_bytes(), name, products)
    assert fmt in ("pos_ar", "online") and new.empty


@pytest.mark.parametrize("name", ["pos_sales_report_sep-nov-2025.xlsx", "online_store_orders_sep-nov-2025.csv"])
def test_new_store_without_product_list_can_upload_sales(name):
    clean, rep, new, _ = clean_any((MESSY / name).read_bytes(), name, EMPTY)
    assert len(clean) > 8000 and len(new) > 1000
    assert set(clean.product_id[clean.line_type == "sale"]) <= set(new.product_id)
    assert not {"SHIPPING", "DISCOUNT"} & set(new.product_id)
