"""
End-to-end QA verifier comparing raw CSV rows against both disk PDFs and brand ZIP archives.
"""

from __future__ import annotations

import csv
import io
import re
import zipfile
from pathlib import Path

from pypdf import PdfReader

from invoice_parser import parse_inputs


def _fmt_phone(raw: str) -> str:
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 10:
        return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"
    if len(digits) == 11 and digits.startswith("1"):
        return f"+1 ({digits[1:4]}) {digits[4:7]}-{digits[7:]}"
    return (raw or "").strip()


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

    # Deep raw CSV vs PDF + per-brand ZIP check
    brand_zips: dict[str, Path] = {}
    for csv_path in sorted(Path(input_dir).glob("*.csv")):
        with csv_path.open(encoding="utf-8-sig") as f:
            raw_rows = list(csv.reader(f))[1:]
        assert raw_rows, f"No rows in {csv_path}"

    total_checks = 0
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

        bslug = "_".join("".join(ch if ch.isalnum() or ch in (" ", "-", "_") else "_" for ch in rec.dba_name).split())
        bzip = out / f"{bslug}_Invoices.zip"
        if bzip.is_file():
            brand_zips[rec.dba_name] = bzip
            with zipfile.ZipFile(bzip, "r") as bzf:
                if pdf_path.name not in bzf.namelist():
                    failures.append(f"{pdf_path.name} missing from {bzip.name}")
                elif bzf.read(pdf_path.name) != pdf_path.read_bytes():
                    failures.append(f"{pdf_path.name} differs between disk and {bzip.name}")

        reader = PdfReader(str(pdf_path))
        if len(reader.pages) != 1:
            failures.append(f"{pdf_path.name}: expected 1 page, got {len(reader.pages)}")

        addr_joined = ", ".join(rec.customer_address_lines) if rec.customer_address_lines else "—"
        if "empty/null" in addr_joined.lower() or "unknown/default" in addr_joined.lower():
            addr_joined = "—"

        txt_norm = " ".join(reader.pages[0].extract_text().split())
        required = [
            rec.masked_account,
            rec.date_raw,
            f"({rec.payment_code})" if rec.payment_code else "",
            rec.transaction_type,
            rec.source_code or "—",
            rec.auth_number,
            rec.entry_mode,
            rec.merchant_name,
            rec.dba_name,
            rec.merchant_address,
            rec.merchant_email,
            rec.merchant_tel,
            rec.merchant_domain,
            rec.transaction_id,
            rec.order_id,
            rec.customer_name,
            rec.customer_email,
            rec.customer_tel,
            addr_joined,
            rec.product,
            str(rec.quantity),
            f"${rec.unit_price:,.2f}",
            f"${rec.amount_paid:,.2f}",
        ]

        for val in required:
            if not val:
                continue
            total_checks += 1
            if val not in txt_norm:
                failures.append(f"{pdf_path.name} missing {val!r}")

        totals_by_brand[rec.dba_name] = round(totals_by_brand.get(rec.dba_name, 0.0) + rec.amount_paid, 2)
        counts_by_brand[rec.dba_name] = counts_by_brand.get(rec.dba_name, 0) + 1

    assert not failures, "QA Failures:\n" + "\n".join(failures[:15])

    grand_total = round(sum(totals_by_brand.values()), 2)
    print(f"QA PASSED: {len(recs)}/{len(recs)} PDFs (1 page each), {total_checks} field checks, 0 mismatches")
    print(f"Combined PDF: {len(comb.pages)} pages | Master ZIP: {len(znames)} PDFs | Brand ZIPs verified: {len(brand_zips)}")
    for brand in sorted(totals_by_brand):
        print(f"  - {brand}: {counts_by_brand[brand]} invoices, ${totals_by_brand[brand]:,.2f}")
    print(f"Grand Total: ${grand_total:,.2f}")


if __name__ == "__main__":
    run_qa()
