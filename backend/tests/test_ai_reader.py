"""AI file reading: photo/PDF detection, text-PDF tables, AI column matching and file insights (Claude is faked)."""
import io
import json

import pandas as pd
import pytest

from app.ml.flexible import clean_any
from app.services import ai_reader as ai


def test_document_type():
    assert ai.document_type(b"%PDF-1.7") == "pdf"
    assert ai.document_type(b"\x89PNG\r\n\x1a\n...") == "image/png"
    assert ai.document_type(b"\xff\xd8\xff\xe0...") == "image/jpeg"
    assert ai.document_type(b"RIFF\x00\x00\x00\x00WEBPVP8 ") == "image/webp"
    assert ai.document_type(b"PK\x03\x04") is None and ai.document_type(b"date,qty\n") is None


@pytest.mark.parametrize("ruled", [True, False])
def test_text_pdf_tables_are_read_without_ai(ruled):
    pytest.importorskip("reportlab")
    pytest.importorskip("pdfplumber")
    from reportlab.lib.pagesizes import A4
    from reportlab.platypus import SimpleDocTemplate, Table, TableStyle
    b = io.BytesIO()
    table = Table([["Date", "Item", "Qty", "Price"], ["2025-11-01", "Pen", "2", "5"], ["2025-11-02", "Cup", "1", "20"]])
    if ruled:
        table.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.5, "black")]))
    SimpleDocTemplate(b, pagesize=A4).build([table])
    grid = ai.pdf_tables(b.getvalue())
    assert grid is not None
    clean, rep, _, _ = clean_any(grid.to_csv(index=False, header=False).encode(), "report.pdf.csv",
                                 pd.DataFrame(columns=["description"]).rename_axis("product_id"))
    assert len(clean) == 2 and clean.line_total_egp.sum() == 30


def test_extracted_sales_rows_without_a_date_use_today():
    df, roles, undated = ai.extracted_sales_frame([
        {"date": "", "product_name": "Pen", "quantity": 2, "unit_price": 5},
        {"date": "2025-11-02", "product_name": "Cup", "quantity": 1, "line_total": 20}])
    assert undated == 1 and {"date", "product_name", "quantity", "unit_price", "line_total"} <= set(roles)
    with pytest.raises(ai.CleaningError):
        ai.extracted_sales_frame([{"date": "2025-11-01", "product_name": "Pen", "quantity": 1}])


def test_ai_column_matching_is_checked(monkeypatch):
    reply = {"kind": "sales", "confidence": 0.9, "note": "Daily sales sheet",
             "mapping": {"date": "A", "product_name": "B", "quantity": "C", "unit_price": "D", "line_total": "D", "channel": "Z"}}
    monkeypatch.setattr(ai, "call_claude", lambda *a, **k: "Sure:\n" + json.dumps(reply))
    out = ai.ai_map_columns(["A", "B", "C", "D"], [["2025-11-01", "Pen", "2", "5"]])
    assert out["mapping"] == {"date": "A", "product_name": "B", "quantity": "C", "unit_price": "D"}   # no reuse, no unknown column
    assert out["kind"] == "sales" and out["confidence"] == 0.9


def test_file_insights(products):
    csv = "Date,Item,Qty,Price,Payment\n2025-11-01,Pen,2,5,cash\n2025-11-01,Cup,1,20,visa\n2025-11-03,Pen,-1,5,cash\n"
    clean, _, _, _ = clean_any(csv.encode(), "s.csv", products)
    f = ai.file_insights(clean)
    assert f["first_day"] == "2025-11-01" and f["last_day"] == "2025-11-03" and f["days_with_sales"] == 2
    assert f["net_sales_egp"] == 25 and f["returns_egp"] == 5 and f["best_day"]["sales_egp"] == 30
    assert f["top_products"][0]["name"] == "Cup" and f["main_payment"] == "Card"


def test_no_ai_key_gives_a_clear_message(monkeypatch):
    monkeypatch.setattr(ai, "ai_enabled", lambda: False)
    with pytest.raises(ai.CleaningError, match="ANTHROPIC_API_KEY"):
        ai.ai_extract(b"\x89PNG....", "image/png", "receipt.png")
