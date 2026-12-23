# Decisionai: From Data to Decisions

AI decision support for retail and e-commerce SMEs in Egypt. Upload a POS or online-store sales file, and Decisionai
cleans it, forecasts the next 13 weeks (Ramadan, Eid and school seasons included), tells you what to restock, promote,
discount or clear, groups your customers and tells you who to contact.

BUC Business AI graduation project 2026/2027 · Mohamed Elgebaly, Youssef Sherif, Wesal Mostafa, Ahmed Emad.

## What is in this repository

| Folder | What it is |
|---|---|
| `backend/` | FastAPI + PostgreSQL API. `app/ml/` holds the four AI steps from the notebooks |
| `frontend/` | React website built from the Figma design (light/dark, English/Arabic) |
| `figma/` | Design tokens exported from Figma and the Figma ↔ code map (`code-connect.md`) |
| `notebooks/` | The four Colab notebooks (cleaning, forecasting, segmentation, recommendations) |
| `data/` | Decisionai v2 dataset and messy test files (Arabic POS Excel, online-store CSV) |

## The AI pipeline (`backend/app/ml`)

1. **Cleaning** (`cleaning.py`): reads Arabic POS Excel exports and online-store CSVs, finds the header row, fixes
   Arabic-Indic digits, wrong years, payment/channel/governorate spellings, duplicate lines and returns. Checked against
   the clean reference file: identical lines and the same EGP total.
2. **Forecasting** (`forecasting.py`, `calendar_eg.py`): weekly demand for 13 weeks. Prophet for categories, XGBoost
   for the store total and top products, with Egyptian calendar features. Back-tested on the last 13 weeks against an
   8-week moving average.
3. **Customer segmentation** (`segmentation.py`): RFM + K-Means (5 groups) with a playbook action per group and an alert
   for high-value customers who stopped ordering.
4. **Recommendations** (`recommendations.py`): safety stock, reorder point and order quantity (rounded to cases) per
   product, an action for every product, and a purchase plan by supplier and order day.

The pipeline runs automatically in the background after each upload; results are saved so screens load instantly.

## Run it

### With Docker (everything)

```bash
cp .env.example .env        # change SECRET_KEY
docker compose up --build
```

Open http://localhost:8080 and log in as `owner@decisionai.app` with the `DEMO_PASSWORD` from `.env`.
Other demo users: `manager@`, `staff@`, `admin@decisionai.app`. API docs: http://localhost:8000/docs

### Without Docker (development)

```bash
# API (needs PostgreSQL, or set DATABASE_URL=sqlite:///decisionai.db to try it quickly)
cd backend
python -m venv .venv && source .venv/bin/activate
pip install -r requirements-dev.txt
python scripts/seed.py
uvicorn app.main:app --reload

# Website, in a second terminal
cd frontend
npm install
npm run dev                 # http://localhost:5173, forwards /api to :8000
```

### Demo website only (no server)

```bash
cd backend && python scripts/export_demo.py     # runs the models, saves results as JSON
cd ../frontend && npm run build:demo             # static site in frontend/dist-demo
```

Every push to `main` publishes this demo to GitHub Pages (`.github/workflows/pages.yml`; turn on Pages with
Settings → Pages → Source: GitHub Actions).

## Screens

Overview · Sales · Forecasts · Inventory actions · Sizes and colours · Supplier orders · Deliveries · Real profit · Connections · Customers · AI assistant · Upload data · Settings · Admin, plus
Log in and Sign up. Roles: owner and admin see everything; manager and staff do not see Admin.

The AI assistant answers in Arabic or English from the store's own results. Set `ANTHROPIC_API_KEY` to let a Claude
model write the answers; without it, built-in answers cover the common questions.

## Upload formats

- POS export (`.xlsx`, Arabic headers, e.g. `pos_sales_report_sep-nov-2025.xlsx`)
- Online-store export (`.csv`, e.g. `online_store_orders_sep-nov-2025.csv`)
- Decisionai templates (`products`, `suppliers`, `stock`, `sales`), downloadable from the Upload screen

Upload the product list first, then stock and sales.

## Connect Shopify or Odoo

The owner connects their own store on the **Connections** screen; keys are stored encrypted with `SECRET_KEY`.

- **Shopify** (reads only): create an app in the store owner's Dev Dashboard with `read_products`, `read_inventory`,
  `read_orders` and `read_customers`, install it, then enter the Client ID and secret. Shopify shows an app the last 60
  days of orders unless it approved `read_all_orders`, so upload the full orders export once for the history.
- **Odoo**: address, database, login and API key. Odoo's cloud allows this on the Custom plan only. Version 19 and later
  use the JSON-2 API, older ones XML-RPC. The only thing ever written is a draft purchase order, when someone asks.
- **Daftra and others**: export CSV or Excel and use Upload data.

An order that comes from a connection and from a file is counted once. Stores that do not sell in EGP are refused.

## Tests

```bash
cd backend && pytest -q          # cleaning, the four models end to end, and the API
cd frontend && npm run typecheck && npm run build
```

GitHub Actions runs these on every push, including the API tests on a real PostgreSQL database.

## Design

Figma file *Decisionai – Dashboard UI*: 10 screens in light and dark mode, built from shared colour variables and
components. See `figma/code-connect.md` for how each Figma component maps to the React code and how to update colours.
