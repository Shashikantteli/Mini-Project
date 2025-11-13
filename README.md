# Bank Statement Parser & Spending Analyzer

A simple Flask web app to upload bank statements (CSV/PDF/XLSX), parse transactions, categorize spending, store in SQLite, and visualize insights with Plotly.

## Quick Start

1. Create and activate a virtual environment (Windows PowerShell):

```powershell
python -m venv .venv
. .venv\\Scripts\\Activate.ps1
```

2. Install dependencies:

```powershell
pip install -r requirements.txt
```

3. (Optional for PDF parsing)
   - Camelot requires Ghostscript and Tkinter. On Windows, install Ghostscript and ensure it is on PATH. If Camelot fails, the app will fallback to `pdfplumber`.
   - Tabula requires Java installed and on PATH for some PDFs.

4. Run the app:

```powershell
python app.py
```

Open `http://localhost:5000` in your browser.

## Features
- Upload statements: CSV, PDF, XLSX
- Parse date, description, amount, type (credit/debit)
- Clean and deduplicate transactions
- Categorize with simple keyword rules
- Analytics: income vs expenses, category totals, monthly trends, recurring payments
- Plotly charts and recent transactions table

## Notes
- SQLite database file is `data.db` in project root.
- Uploads are saved to `uploads/`.
- Keyword-based categorization is heuristic; adjust mappings in `analysis.py`.

## Project Structure
- `app.py` – Flask app and API routes
- `db.py` – SQLAlchemy engine and metadata
- `models.py` – `Transaction` model
- `parser.py` – CSV/PDF/XLSX parsing and normalization
- `analysis.py` – Categorization and analytics helpers
- `templates/index.html` – UI
- `static/` – CSS and JS

## Security & Privacy
- This demo stores uploads and parsed data locally. Do not upload sensitive statements to shared environments.


