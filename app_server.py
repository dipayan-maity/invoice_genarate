"""
Local Invoice PDF Studio Web Server (zero external dependencies beyond stdlib + reportlab/pypdf).
Run with: python app_server.py
"""

from __future__ import annotations

import argparse
import base64
import io
import json
import os
import tempfile
import urllib.parse
import webbrowser
import zipfile
from dataclasses import asdict
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Dict, List, Optional

from pypdf import PdfWriter

from batch_generate import _resolve_brand_logo
from invoice_parser import InvoiceRecord, parse_csv_text, parse_pdf_bytes, parse_plain_text
from pdf_renderer import render_invoice_pdf
from themes import THEMES


APP_DIR = Path(__file__).resolve().parent
STATIC_DIR = APP_DIR / "static"
SAMPLE_DIR = APP_DIR / "sample_data"
DEMO_DIR = APP_DIR / "demo"
OUTPUT_DIR = APP_DIR / "output"
LOGOS_DIR = APP_DIR / "logos"


class StudioHandler(BaseHTTPRequestHandler):
    server_version = "InvoicePDFStudio/1.0"

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def _send_json(self, payload: Any, status: int = HTTPStatus.OK) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, data: bytes, content_type: str, filename: str | None = None) -> None:
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.end_headers()
        self.wfile.write(data)

    def _read_json_body(self) -> Dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length) if length > 0 else b"{}"
        return json.loads(raw.decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path in ("/", "/index.html"):
            html_file = STATIC_DIR / "index.html"
            self._send_bytes(html_file.read_bytes(), "text/html; charset=utf-8")
            return

        if parsed.path == "/api/themes":
            items = [
                {"key": "auto", "name": "Auto-Detect by Brand"},
                {"key": "client_green", "name": "Maximum Fuel Green (Logo Match)"},
                {"key": "client_luxe", "name": "Luxe Coral-Rose (Logo Match)"},
                {"key": "client_teal", "name": "Ocean Teal (Dental / Wellness)"},
                {"key": "client_navy", "name": "Royal Navy (Corporate)"},
                {"key": "minimal", "name": "Enterprise Minimal (White & Gray)"},
            ]
            self._send_json({"themes": items})
            return

        if parsed.path == "/api/sample":
            files_payload: List[Dict[str, str]] = []
            source_dir = SAMPLE_DIR if (SAMPLE_DIR.exists() and any(SAMPLE_DIR.glob("*.csv"))) else DEMO_DIR
            if source_dir.exists():
                for csv_path in sorted(source_dir.glob("*.csv")):
                    files_payload.append({
                        "name": csv_path.name,
                        "content": csv_path.read_text(encoding="utf-8-sig", errors="replace"),
                    })
            self._send_json({"files": files_payload})
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Not found")

    def do_POST(self) -> None:
        parsed = urllib.parse.urlparse(self.path)
        try:
            body = self._read_json_body()
        except Exception as exc:
            self._send_json({"error": f"Invalid JSON payload: {exc}"}, status=HTTPStatus.BAD_REQUEST)
            return

        files = body.get("files") or []
        pdf_files = body.get("pdf_files") or []
        plain_text = str(body.get("plain_text") or "")
        edited_records = body.get("records")
        theme = str(body.get("theme") or "auto")
        font_family = str(body.get("font") or "sans")
        logo_bytes = _decode_logo_data_url(body.get("logo_data_url"))
        raw_brand_logos = body.get("logo_by_brand") or {}
        logo_by_brand: Dict[str, bytes] = {}
        if isinstance(raw_brand_logos, dict):
            for bname, data_url in raw_brand_logos.items():
                decoded = _decode_logo_data_url(data_url)
                if decoded:
                    logo_by_brand[str(bname)] = decoded
        records = _records_from_edited(edited_records) if isinstance(edited_records, list) else _records_from_payload(files, plain_text, pdf_files)

        if parsed.path == "/api/parse":
            brands = sorted({r.dba_name for r in records if r.dba_name})
            default_logos: Dict[str, str] = {}
            for rec in records:
                if rec.dba_name and rec.dba_name not in default_logos:
                    lp = _resolve_brand_logo(rec, LOGOS_DIR, None)
                    if lp and lp.is_file():
                        ext = lp.suffix.lower().lstrip(".") or "png"
                        mime = "jpeg" if ext == "jpg" else ext
                        b64 = base64.b64encode(lp.read_bytes()).decode("ascii")
                        default_logos[rec.dba_name] = f"data:image/{mime};base64,{b64}"
            summary = {
                "count": len(records),
                "total_amount": round(sum(r.amount_paid for r in records), 2),
                "brands": brands,
                "discount_count": sum(1 for r in records if r.discount > 0),
                "default_logos": default_logos,
                "records": [asdict(r) for r in records],
            }
            self._send_json(summary)
            return

        if not records:
            self._send_json({"error": "No valid invoice rows found in uploaded CSV(s)."}, status=HTTPStatus.BAD_REQUEST)
            return

        if parsed.path == "/api/preview-pdf":
            idx = int(body.get("index", 0))
            if idx < 0 or idx >= len(records):
                self._send_json({"error": "Invalid record index."}, status=HTTPStatus.BAD_REQUEST)
                return
            with tempfile.TemporaryDirectory() as tmp:
                pdf_path = Path(tmp) / "preview.pdf"
                rec = records[idx]
                rec_logo = logo_by_brand.get(rec.dba_name) or logo_bytes
                if rec_logo is None:
                    lp = _resolve_brand_logo(rec, LOGOS_DIR, None)
                    if lp and lp.is_file():
                        rec_logo = lp.read_bytes()
                render_invoice_pdf(rec, pdf_path, theme_override=theme, logo_bytes=rec_logo, font_override=font_family)
                self._send_bytes(pdf_path.read_bytes(), "application/pdf")
            return

        if parsed.path == "/api/export-zip":
            save_local = bool(body.get("save_local", True))
            group_by_brand = bool(body.get("group_by_brand", False))
            brand_filter = body.get("brand_filter")
            target_records = [r for r in records if r.dba_name == brand_filter] if brand_filter else records
            if not target_records:
                self._send_json({"error": "No invoices match selected brand."}, status=HTTPStatus.BAD_REQUEST)
                return
            with tempfile.TemporaryDirectory() as tmp:
                tmp_dir = Path(tmp)
                generated = _render_all(
                    target_records,
                    tmp_dir,
                    theme=theme,
                    group_by_brand=False if brand_filter else group_by_brand,
                    logo_bytes=logo_bytes,
                    logo_by_brand=logo_by_brand,
                    font_family=font_family,
                )
                buf = io.BytesIO()
                with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
                    for rel_name, path in generated:
                        zf.write(path, arcname=rel_name)
                if save_local and not brand_filter:
                    _mirror_to_output(generated, target_records)
                if brand_filter:
                    bslug = "".join(ch if ch.isalnum() or ch in (" ", "-", "_") else "_" for ch in str(brand_filter)).strip()
                    dl_name = f"{'_'.join(bslug.split()) or 'Brand'}_Invoices.zip"
                else:
                    dl_name = "Invoices_PDF_Bundle.zip"
                self._send_bytes(buf.getvalue(), "application/zip", filename=dl_name)
            return

        if parsed.path == "/api/export-combined":
            with tempfile.TemporaryDirectory() as tmp:
                tmp_dir = Path(tmp)
                generated = _render_all(
                    records,
                    tmp_dir,
                    theme=theme,
                    group_by_brand=False,
                    logo_bytes=logo_bytes,
                    logo_by_brand=logo_by_brand,
                    font_family=font_family,
                )
                writer = PdfWriter()
                for _, path in generated:
                    writer.append(str(path))
                out_buf = io.BytesIO()
                writer.write(out_buf)
                writer.close()
                self._send_bytes(out_buf.getvalue(), "application/pdf", filename="All_Invoices_Combined.pdf")
            return

        self.send_error(HTTPStatus.NOT_FOUND, "Not found")


def _decode_logo_data_url(data_url: Any) -> Optional[bytes]:
    if not data_url or not isinstance(data_url, str):
        return None
    if "," in data_url and data_url.startswith("data:"):
        _, b64 = data_url.split(",", 1)
    else:
        b64 = data_url
    try:
        return base64.b64decode(b64)
    except Exception:
        return None


def _records_from_edited(items: List[Dict[str, Any]]) -> List[InvoiceRecord]:
    out: List[InvoiceRecord] = []
    for i, d in enumerate(items, start=1):
        qty = max(1, int(d.get("quantity") or 1))
        unit_price = round(float(d.get("unit_price") or 0.0), 2)
        amt = round(float(d.get("amount_paid") or 0.0), 2)
        addr_lines = d.get("customer_address_lines")
        if isinstance(addr_lines, str):
            addr_lines = [ln.strip() for ln in addr_lines.splitlines() if ln.strip()]
        elif not isinstance(addr_lines, list):
            addr_lines = []
        pcode = str(d.get("payment_code") or "").upper()
        pbrand = str(d.get("payment_brand") or {"VI": "Visa", "MC": "Mastercard", "AX": "American Express", "DI": "Discover"}.get(pcode, "Card"))
        masked = str(d.get("masked_account") or "")
        last4 = str(d.get("card_last4") or (masked[-4:] if len(masked) >= 4 else "••••"))
        out.append(InvoiceRecord(
            row_index=i,
            source_file=str(d.get("source_file") or "edited"),
            masked_account=masked,
            card_last4=last4,
            payment_code=pcode,
            payment_brand=pbrand,
            date_raw=str(d.get("date_raw") or ""),
            date_formatted=str(d.get("date_formatted") or d.get("date_raw") or ""),
            time_formatted=str(d.get("time_formatted") or ""),
            transaction_type=str(d.get("transaction_type") or "Card Order"),
            source_code=str(d.get("source_code") or ""),
            auth_number=str(d.get("auth_number") or ""),
            entry_mode=str(d.get("entry_mode") or ""),
            transaction_id=str(d.get("transaction_id") or ""),
            order_id=str(d.get("order_id") or ""),
            merchant_name=str(d.get("merchant_name") or ""),
            dba_name=str(d.get("dba_name") or d.get("merchant_name") or "Merchant"),
            merchant_address=str(d.get("merchant_address") or ""),
            merchant_email=str(d.get("merchant_email") or ""),
            merchant_tel=str(d.get("merchant_tel") or ""),
            merchant_domain=str(d.get("merchant_domain") or ""),
            customer_name=str(d.get("customer_name") or "Customer"),
            customer_email=str(d.get("customer_email") or ""),
            customer_tel=str(d.get("customer_tel") or ""),
            customer_address_lines=[str(x) for x in addr_lines],
            product=str(d.get("product") or "Order Item"),
            quantity=qty,
            unit_price=unit_price,
            subtotal=round(qty * unit_price, 2),
            discount=0.0,
            adjustment=0.0,
            amount_paid=amt,
        ))
    return out


def _records_from_payload(
    files: List[Dict[str, str]],
    plain_text: str = "",
    pdf_files: Optional[List[Dict[str, Any]]] = None,
) -> List[InvoiceRecord]:
    records: List[InvoiceRecord] = []
    for item in files:
        name = str(item.get("name") or "upload.csv")
        content = str(item.get("content") or "")
        if content.strip():
            records.extend(parse_csv_text(content, source_name=name))
    for item in (pdf_files or []):
        name = str(item.get("name") or "upload.pdf")
        pdf_bytes = _decode_logo_data_url(item.get("data_url"))
        if pdf_bytes:
            records.extend(parse_pdf_bytes(pdf_bytes, source_name=name))
    if plain_text.strip():
        records.extend(parse_plain_text(plain_text, source_name="pasted_orders.txt"))
    for i, rec in enumerate(records, start=1):
        rec.row_index = i
    return records


def _render_all(
    records: List[InvoiceRecord],
    root_dir: Path,
    theme: str,
    group_by_brand: bool,
    logo_bytes: Optional[bytes] = None,
    logo_by_brand: Optional[Dict[str, bytes]] = None,
    font_family: str = "sans",
) -> List[tuple[str, Path]]:
    seen: Dict[str, int] = {}
    results: List[tuple[str, Path]] = []
    brand_map = logo_by_brand or {}
    for rec in records:
        prefix = ""
        if group_by_brand:
            slug = "".join(ch if ch.isalnum() or ch in (" ", "-", "_") else "_" for ch in rec.dba_name).strip()
            slug = "_".join(slug.split()) or "Brand"
            prefix = f"{slug}/"
        rel = f"{prefix}{rec.safe_filename}"
        if rel in seen:
            seen[rel] += 1
            p = Path(rel)
            rel = str(p.with_name(f"{p.stem}_{seen[rel]}{p.suffix}")).replace("\\", "/")
        else:
            seen[rel] = 1
        target = root_dir / rel
        rec_logo = brand_map.get(rec.dba_name) or logo_bytes
        if rec_logo is None:
            lp = _resolve_brand_logo(rec, LOGOS_DIR, None)
            if lp and lp.is_file():
                rec_logo = lp.read_bytes()
        render_invoice_pdf(rec, target, theme_override=theme, logo_bytes=rec_logo, font_override=font_family)
        results.append((rel, target))
    return results


def _mirror_to_output(generated: List[tuple[str, Path]], records: List[InvoiceRecord]) -> None:
    indiv = OUTPUT_DIR / "individual"
    indiv.mkdir(parents=True, exist_ok=True)
    writer = PdfWriter()
    for rel, src in generated:
        dst = indiv / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(src.read_bytes())
        writer.append(str(dst))
    with (OUTPUT_DIR / "All_Invoices_Combined.pdf").open("wb") as f:
        writer.write(f)
    writer.close()


def main() -> None:
    default_port = int(os.environ.get("PORT", "8765"))
    default_host = "0.0.0.0" if "PORT" in os.environ else "127.0.0.1"
    parser = argparse.ArgumentParser(description="Start the Invoice PDF Studio web UI.")
    parser.add_argument("--host", default=default_host)
    parser.add_argument("--port", type=int, default=default_port)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()

    server = ThreadingHTTPServer((args.host, args.port), StudioHandler)
    url = f"http://{args.host}:{args.port}"
    print(f"Invoice PDF Studio running at {url}")
    if not args.no_browser and "PORT" not in os.environ:
        webbrowser.open(f"http://127.0.0.1:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down Invoice PDF Studio.")
        server.server_close()


if __name__ == "__main__":
    main()
