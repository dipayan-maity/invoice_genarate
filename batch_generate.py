"""
Batch invoice PDF generator CLI and reusable automation runner.
Generates individual PDFs, a combined PDF bundle, a ZIP archive, and a manifest CSV.
"""

from __future__ import annotations

import argparse
import csv
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional

from pypdf import PdfWriter

from invoice_parser import InvoiceRecord, parse_inputs
from pdf_renderer import render_invoice_pdf


@dataclass
class BatchResult:
    total_records: int
    total_amount: float
    individual_files: List[Path]
    combined_pdf: Optional[Path]
    zip_file: Optional[Path]
    manifest_csv: Path


def _resolve_brand_logo(rec: InvoiceRecord, logos_dir: Optional[Path], fallback_logo: Optional[str | Path]) -> Optional[Path]:
    if logos_dir and logos_dir.is_dir():
        dba_norm = "".join(ch.lower() for ch in rec.dba_name if ch.isalnum())
        dom_norm = "".join(ch.lower() for ch in rec.merchant_domain.split(".")[0] if ch.isalnum())
        for img_path in sorted(logos_dir.iterdir()):
            if img_path.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
                continue
            stem_norm = "".join(ch.lower() for ch in img_path.stem if ch.isalnum())
            if stem_norm and (stem_norm in dba_norm or dba_norm in stem_norm or (dom_norm and stem_norm in dom_norm)):
                return img_path
    return Path(fallback_logo) if fallback_logo else None


def generate_batch(
    records: List[InvoiceRecord],
    output_dir: str | Path,
    theme: str = "auto",
    make_combined: bool = True,
    make_zip: bool = True,
    group_by_dba: bool = False,
    logo_path: Optional[str | Path] = None,
    logos_dir: Optional[str | Path] = "logos",
) -> BatchResult:
    out_root = Path(output_dir)
    indiv_root = out_root / "individual"
    indiv_root.mkdir(parents=True, exist_ok=True)
    logos_folder = Path(logos_dir) if logos_dir else None

    seen_names: dict[Path, int] = {}
    generated_files: List[Path] = []
    manifest_rows: List[List[str]] = []

    for rec in records:
        target_dir = indiv_root
        if group_by_dba:
            dba_slug = "".join(ch if ch.isalnum() or ch in (" ", "-", "_") else "_" for ch in rec.dba_name).strip()
            dba_slug = "_".join(dba_slug.split()) or "Brand"
            target_dir = indiv_root / dba_slug
            target_dir.mkdir(parents=True, exist_ok=True)

        candidate = target_dir / rec.safe_filename
        if candidate in seen_names:
            seen_names[candidate] += 1
            stem = candidate.stem
            candidate = target_dir / f"{stem}_{seen_names[candidate]}.pdf"
        else:
            seen_names[candidate] = 1

        chosen_logo = _resolve_brand_logo(rec, logos_folder, logo_path)
        render_invoice_pdf(rec, candidate, theme_override=theme, logo_path=chosen_logo)
        generated_files.append(candidate)

        manifest_rows.append([
            str(rec.row_index),
            rec.invoice_number,
            rec.order_id,
            rec.transaction_id,
            rec.dba_name,
            rec.customer_name,
            rec.customer_email,
            rec.date_formatted,
            rec.product,
            str(rec.quantity),
            f"{rec.unit_price:.2f}",
            f"{rec.discount:.2f}",
            f"{rec.amount_paid:.2f}",
            str(candidate.relative_to(out_root)),
        ])

    combined_path: Optional[Path] = None
    if make_combined and generated_files:
        combined_path = out_root / "All_Invoices_Combined.pdf"
        writer = PdfWriter()
        for pdf_path in generated_files:
            writer.append(str(pdf_path))
        with combined_path.open("wb") as f:
            writer.write(f)
        writer.close()

    zip_path: Optional[Path] = None
    brand_zips: dict[str, Path] = {}
    if make_zip and generated_files:
        zip_path = out_root / "All_Invoices_PDFs.zip"
        with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            for pdf_path in generated_files:
                zf.write(pdf_path, arcname=str(pdf_path.relative_to(indiv_root)))

        # Create separate ZIP per brand when records span multiple brands
        by_brand: dict[str, List[Path]] = {}
        for rec, pdf_path in zip(records, generated_files):
            by_brand.setdefault(rec.dba_name, []).append(pdf_path)
        if len(by_brand) > 1:
            for bname, bfiles in by_brand.items():
                bslug = "".join(ch if ch.isalnum() or ch in (" ", "-", "_") else "_" for ch in bname).strip()
                bslug = "_".join(bslug.split()) or "Brand"
                bzip = out_root / f"{bslug}_Invoices.zip"
                with zipfile.ZipFile(bzip, "w", compression=zipfile.ZIP_DEFLATED) as bzf:
                    for p in bfiles:
                        bzf.write(p, arcname=p.name)
                brand_zips[bname] = bzip

    manifest_path = out_root / "manifest.csv"
    with manifest_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow([
            "No",
            "Invoice Number",
            "Order ID",
            "Transaction ID",
            "Brand (DBA)",
            "Customer Name",
            "Customer Email",
            "Date",
            "Product",
            "Qty",
            "Unit Price",
            "Discount",
            "Amount Paid",
            "PDF File",
        ])
        w.writerows(manifest_rows)

    total_amount = round(sum(r.amount_paid for r in records), 2)
    return BatchResult(
        total_records=len(records),
        total_amount=total_amount,
        individual_files=generated_files,
        combined_pdf=combined_path,
        zip_file=zip_path,
        manifest_csv=manifest_path,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate styled invoice PDFs from merchant transaction CSVs.")
    parser.add_argument(
        "inputs",
        nargs="*",
        default=["sample_data"],
        help="One or more CSV files or folders containing CSV files (default: sample_data).",
    )
    parser.add_argument(
        "-o",
        "--output",
        default="output",
        help="Output directory for generated PDFs (default: output).",
    )
    parser.add_argument(
        "-t",
        "--theme",
        default="auto",
        choices=["auto", "client_green", "client_luxe", "minimal"],
        help="Visual theme preset (default: auto-detect by brand).",
    )
    parser.add_argument(
        "--group-by-brand",
        action="store_true",
        help="Organize individual PDFs into subfolders by DBA brand name.",
    )
    parser.add_argument(
        "--no-combined",
        action="store_true",
        help="Skip creating All_Invoices_Combined.pdf.",
    )
    parser.add_argument(
        "-l",
        "--logo",
        default=None,
        help="Optional path to a custom PNG/JPG/WebP logo image.",
    )
    args = parser.parse_args()

    records = parse_inputs(args.inputs)
    if not records:
        raise SystemExit("No invoice rows found in the provided input path(s).")

    result = generate_batch(
        records=records,
        output_dir=args.output,
        theme=args.theme,
        make_combined=not args.no_combined,
        make_zip=True,
        group_by_dba=args.group_by_brand,
        logo_path=args.logo,
    )

    print(f"Generated {result.total_records} invoice PDF(s) totaling ${result.total_amount:,.2f}")
    print(f"Individual PDFs : {Path(args.output).resolve() / 'individual'}")
    if result.combined_pdf:
        print(f"Combined PDF    : {result.combined_pdf.resolve()}")
    if result.zip_file:
        print(f"ZIP Archive     : {result.zip_file.resolve()}")
    print(f"Manifest CSV    : {result.manifest_csv.resolve()}")


if __name__ == "__main__":
    main()
