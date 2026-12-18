"""
End-to-end QA verifier for generated invoice PDFs, ZIP archive, combined PDF, and manifest.
"""

from __future__ import annotations

import csv
import zipfile
from pathlib import Path

from pypdf import PdfReader

from invoice_parser import parse_inputs


def run_qa(input_dir: str = "sample_data", output_dir: str = "output") -> None:
    out = Path(output_dir)
    recs = parse_inputs([input_dir])
    assert recs, "No records parsed from input directory"

    pdfs = sorted((out / "individual").rglob("*.pdf"))
    assert len(pdfs) == len(recs), f"Expected {len(recs)} PDFs, found {len(pdfs)}"

    zip_path = out / "All_Invoices_PDFs.zip"
    with zipfile.ZipFile(zip_path, "r") as zf:
        bad = zf.testzip()
        assert bad is None, f"Corrupt ZIP entry: {bad}"
        znames = [n for n in zf.namelist() if n.endswith(".pdf")]
        assert len(znames) == len(recs), f"Expected {len(recs)} PDFs in ZIP, found {len(znames)}"

    comb = PdfReader(str(out / "All_Invoices_Combined.pdf"))
    assert len(comb.pages) == len(recs), f"Expected {len(recs)} combined pages, found {len(comb.pages)}"

    with (out / "manifest.csv").open(encoding="utf-8") as f:
        mrows = list(csv.DictReader(f))
    assert len(mrows) == len(recs), f"Expected {len(recs)} manifest rows, found {len(mrows)}"

    failures = []
    totals_by_brand: dict[str, float] = {}
    counts_by_brand: dict[str, int] = {}

    for rec, mrow in zip(recs, mrows):
        pdf_path = out / mrow["PDF File"]
        if not pdf_path.is_file():
            failures.append(f"Missing PDF: {pdf_path}")
            continue
        if not pdf_path.name.startswith("invoice_") or rec.order_id not in pdf_path.name:
            failures.append(f"Unexpected filename: {pdf_path.name}")

        reader = PdfReader(str(pdf_path))
        if len(reader.pages) != 1:
            failures.append(f"{pdf_path.name}: expected 1 page, got {len(reader.pages)}")

        txt = reader.pages[0].extract_text()
        required = [
            rec.transaction_id,
            rec.order_id,
            rec.date_raw,
            rec.masked_account,
            rec.auth_number,
            rec.entry_mode,
            rec.transaction_type,
            rec.merchant_name,
            rec.dba_name,
            rec.merchant_email,
            rec.merchant_tel,
            rec.merchant_domain,
            rec.customer_name,
            rec.product,
            f"${rec.amount_paid:,.2f}",
            f"${rec.unit_price:,.2f}",
        ]
        if rec.customer_email:
            required.append(rec.customer_email)
        if rec.source_code:
            required.append(rec.source_code)

        for val in required:
            if val and val not in txt:
                failures.append(f"{pdf_path.name} missing {val!r}")

        totals_by_brand[rec.dba_name] = round(totals_by_brand.get(rec.dba_name, 0.0) + rec.amount_paid, 2)
        counts_by_brand[rec.dba_name] = counts_by_brand.get(rec.dba_name, 0) + 1

    assert not failures, "QA Failures:\n" + "\n".join(failures[:15])

    grand_total = round(sum(totals_by_brand.values()), 2)
    print(f"QA PASSED: {len(recs)}/{len(recs)} individual PDFs (1 page each), 0 missing fields")
    print(f"Combined PDF: {len(comb.pages)} pages | ZIP archive: {len(znames)} PDFs (integrity OK)")
    for brand in sorted(totals_by_brand):
        print(f"  - {brand}: {counts_by_brand[brand]} invoices, ${totals_by_brand[brand]:,.2f}")
    print(f"Grand Total: ${grand_total:,.2f}")


if __name__ == "__main__":
    run_qa()
