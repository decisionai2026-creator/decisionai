# Decisionai – Messy Export Test Files

Two realistic "dirty" sales exports to test Decisionai's **upload, column matching and cleaning** step,
plus the correct answer. They cover 1 Sep – 30 Nov 2025 of the Decisionai v2 dataset.

| File | What it imitates |
| --- | --- |
| `pos_sales_report_sep-nov-2025.xlsx` | A shop point-of-sale (POS) report in Arabic: showroom and WhatsApp sales |
| `online_store_orders_sep-nov-2025.csv` | An online-store order export in English: website orders |
| `clean_reference.csv` | What a correct cleaning of **both** files must produce (22,270 lines) |
| `issues_log.csv` | Every problem placed in the files: file, row, column, issue, messy value, correct value, action |
| `reference_cleaner.py` | One correct cleaning; checks its result against the reference |
| `make_messy_exports.py` | The script that made these files (fixed random seed) |

**Note:** cancellations, refunds, discounts and shipping fees exist only in these test files, so their totals
do not equal the v2 dataset for the same months.

## 1. POS report (Excel, Arabic)

Layout: rows 1–2 are a report title, row 3 is empty, **row 4 holds the headers**, data starts on row 5, and the last
row is a report total (الإجمالي). The sheet is right-to-left.

| Arabic header | Meaning |
| --- | --- |
| رقم الفاتورة | Invoice number (returns start with "R-") |
| التاريخ / الوقت | Date / time |
| كود الصنف / اسم الصنف | Product code / product name |
| الكمية / سعر الوحدة / الإجمالي | Quantity / unit price / line total |
| كود العميل | Customer code |
| طريقة الدفع / قناة البيع | Payment method / sales channel |
| الحالة | Status: مكتملة completed, ملغاة cancelled, مرتجع return |
| فاتورة أصلية | Original invoice (for returns) |

Problems in this file:

| Problem | Rows | Correct handling |
| --- | --- | --- |
| Title rows, header on row 4, total row at the end | – | Skip them; use the total to check your result |
| Blank rows | 12 | Remove |
| Duplicate rows (export glitch) | 149 | Remove |
| Test entries ("تجربة", "TEST ITEM") | 6 | Remove |
| Cancelled invoices (ملغاة) | 121 | Exclude from sales |
| Returns (مرتجع, negative quantity) | 20 | **Keep** as negative lines; they are real |
| Dates in 5 formats: dd/mm/yyyy text, real Excel dates (3,290), yyyy-mm-dd (1,025), 3-Nov-2025 (904), Arabic-Indic digits like ٠٣/١١/٢٠٢٥ (510) | – | Parse all to one date; dd/mm is **day first** |
| Wrong year typed as 2052 | 217 | Correct to 2025 (report period) |
| Times in Arabic AM/PM, e.g. "9:15 م" | 1,210 | Convert to 24-hour time (م = PM, ص = AM) |
| Product names: lower case (385), double spaces (418), trailing spaces (264), typos (135) | – | Use the name from the product master |
| Missing product code (name present) | 64 | Look up the code from the name |
| Quantity as text (282) or in Arabic-Indic digits (109) | – | Convert to number |
| Quantity with an extra zero, e.g. 120 instead of 12 | 19 | Detect with total ÷ price; fix quantity |
| Missing quantity / missing unit price | 30 / 34 | Derive from total ÷ price / total ÷ quantity |
| Price as text: "250.00 ج.م" (210) or "1,250.00" (341) | – | Convert to number |
| Wrong line total (qty and price correct) | 36 | Recalculate quantity × price |
| Customer code as "C-13726" or with spaces | 2,667 | Normalise to the number |
| Walk-in customer written "نقدي" (cash customer) | 1,985 | Treat as no customer |
| Payment and channel labels in Arabic/English variants (كاش, نقدي, Cash, cash, فيزا, Visa, InstaPay, انستاباي, معرض, واتساب …) | all rows | Map to: Cash, Card, Mobile wallet, Cash on delivery, Bank transfer / Showroom, WhatsApp |

Labels, date format and customer-code format are consistent inside each invoice, as on a real receipt.
At most one number problem appears per row, so every row can be fixed from its own values.

## 2. Online store export (CSV, English)

Columns: Order ID, Created At, Financial Status, Lineitem SKU, Lineitem Name, Lineitem Quantity, Lineitem Price,
Line Total, Customer ID, Shipping Governorate, Payment Gateway, Discount Code.

| Problem | Rows | Correct handling |
| --- | --- | --- |
| **Times are in UTC** ("…Z") | all | Convert to Africa/Cairo: UTC+3 until the clocks went back at midnight on 30 Oct 2025, UTC+2 after |
| Money as text: "EGP 1,250.00", negatives "-EGP 123.45" | all | Convert to number |
| Prefixes "#W105832" and "C-14108" | all | Strip "#" and "C-" |
| Order status refunded (124), voided (84), pending (45) | 253 | Exclude; only **paid** orders are sales |
| Duplicate rows (order sent twice by the store's webhook) | 22 | Remove |
| Shipping fee rows (SKU "SHIPPING", orders under EGP 5,000) | 32 | Keep as shipping revenue, not product sales |
| Discount rows (SKU "DISCOUNT", codes BACK2SCHOOL 10%, WHITEFRIDAY 15%) | 42 | Keep as order discount, not product sales |
| SKU in lower case | 180 | Convert to upper case |
| Quantity as "2.0" | 455 | Convert to whole number |
| Governorate in Arabic (1,343) or variant spelling: Alex, cairo, giza, Portsaid … (844) | – | Map to the standard English name |
| Guest checkout (no Customer ID) | ~3% of orders | Keep; treat as no customer |

## 3. Correct result

`clean_reference.csv` has one standard table for both sources:
source, record_id, original_invoice_id, line_type (sale / return / shipping / discount), invoice_datetime (Cairo time),
product_id, description, quantity, unit_price_egp, line_total_egp, customer_id, payment_method, channel, governorate
(online orders only).

| Source | Line type | Lines | EGP |
| --- | --- | --- | --- |
| POS | sale | 13,335 | 22,553,379.50 |
| POS | return | 20 | −15,030.00 |
| POS | **net (equals the report total row)** | | **22,538,349.50** |
| Online store | sale | 8,842 | 14,551,828.00 |
| Online store | discount | 42 | −123,199.59 |
| Online store | shipping | 31 | 1,800.00 |
| **Both** | **net** | **22,270** | **36,968,777.91** |

## 4. How to use

1. Upload both files into Decisionai. Show the column-matching screen mapping Arabic and English headers to your standard
   columns. These two files deliberately use different names for the same things.
2. Run your cleaning and compare with `clean_reference.csv` (same lines, same values), and with the totals above.
3. Or run the reference cleaner (needs `products.csv` from the v2 dataset):
   ```
   python reference_cleaner.py . path/to/products.csv
   ```
   It prints "MATCHES clean_reference.csv exactly" and "POS total matches the report footer".
4. In your report, `issues_log.csv` lets you state precisely how many problems of each type your pipeline found and fixed.

Source for the time change: Egypt returned to winter time at midnight on Thursday 30 October 2025
(Egyptian Streets, 30 Oct 2025).
