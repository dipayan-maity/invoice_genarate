# Invoice PDF Studio & Batch Automation

Automated, brand-themed vector PDF invoice generator built for merchant transaction CSV exports (supports 15, 36, or 500+ invoices in one click).

## Features
- **Accurate CSV Parsing**: Properly maps duplicate `ADDRESS`, `EMAIL`, and `TEL` columns (merchant vs. customer), multiline addresses, phone formatting, card brand labels, and automatic bundle/promo discount math (`Qty × Unit Price` vs. `Amount Paid`).
- **Brand-Aware Themes**:
  - **The Maximum Fuel Nutrition**: Deep slate + athletic amber (`fuel`)
  - **Luxe Glowing Derm**: Espresso charcoal + rose-gold editorial serif (`luxe`)
  - Additional presets: `executive`, `emerald`, or `auto`
- **Multiple Outputs**:
  - Individual PDFs per invoice (`output/individual/INV-<ORDER_ID>_<CUSTOMER>.pdf`)
  - Combined multi-page PDF (`output/All_Invoices_Combined.pdf`)
  - Ready-to-share ZIP archive (`output/All_Invoices_PDFs.zip`)
  - Summary ledger (`output/manifest.csv`)
- **Interactive Web Studio**: Drag & drop multiple CSVs, preview every invoice PDF live, switch themes, and export ZIP / combined PDF.

## Quick Start

### Option 1: Web Studio (Drag & Drop UI)
Double-click `Start_Invoice_Studio.bat` or run:
```bash
python app_server.py
```
Then open `http://127.0.0.1:8765`, drop your CSV file(s), preview each invoice, and click **Generate All PDFs (.zip)**.

### Option 2: Command Line / Batch Run
```bash
python batch_generate.py "path\to\your_invoices.csv"
```
Or pass multiple CSVs / a folder:
```bash
python batch_generate.py file1.csv file2.csv --group-by-brand
```
Or simply drag-and-drop your `.csv` file onto `Generate_From_CSV.bat`.
