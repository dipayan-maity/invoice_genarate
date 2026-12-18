"""
CSV parser for merchant transaction exports used to generate invoices.
Handles duplicate column names (ADDRESS, EMAIL, TEL appear for both merchant
and customer), multi-line quoted addresses, currency formatting, and pricing math.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Iterable, List, Optional


CARD_BRANDS = {
    "MC": "Mastercard",
    "VI": "Visa",
    "AX": "American Express",
    "AMEX": "American Express",
    "DI": "Discover",
    "DS": "Discover",
    "JCB": "JCB",
}


@dataclass
class InvoiceRecord:
    row_index: int
    source_file: str
    # Payment & Transaction
    masked_account: str
    card_last4: str
    payment_code: str
    payment_brand: str
    date_raw: str
    date_formatted: str
    time_formatted: str
    transaction_type: str
    source_code: str
    auth_number: str
    entry_mode: str
    transaction_id: str
    order_id: str
    # Merchant
    merchant_name: str
    dba_name: str
    merchant_address: str
    merchant_email: str
    merchant_tel: str
    merchant_domain: str
    # Customer
    customer_name: str
    customer_email: str
    customer_tel: str
    customer_address_lines: List[str] = field(default_factory=list)
    # Line item & Financials
    product: str = ""
    quantity: int = 1
    unit_price: float = 0.0
    subtotal: float = 0.0
    discount: float = 0.0
    adjustment: float = 0.0
    amount_paid: float = 0.0

    @property
    def invoice_number(self) -> str:
        if self.order_id:
            return f"INV-{self.order_id}"
        if self.transaction_id:
            return f"INV-{self.transaction_id[-7:]}"
        return f"INV-{self.row_index:04d}"

    @property
    def safe_filename(self) -> str:
        order = re.sub(r"[^A-Za-z0-9_-]+", "", self.order_id or str(self.row_index))
        return f"invoice_{order}.pdf"


def _parse_money(value: str) -> float:
    if not value:
        return 0.0
    cleaned = re.sub(r"[^0-9.\-]", "", str(value).strip())
    if not cleaned:
        return 0.0
    try:
        return round(float(cleaned), 2)
    except ValueError:
        return 0.0


def _parse_int(value: str, default: int = 1) -> int:
    if not value:
        return default
    cleaned = re.sub(r"[^0-9\-]", "", str(value).strip())
    if not cleaned:
        return default
    try:
        val = int(cleaned)
        return val if val > 0 else default
    except ValueError:
        return default


def _format_phone(raw: str) -> str:
    digits = re.sub(r"\D", "", raw or "")
    if len(digits) == 10:
        return f"({digits[:3]}) {digits[3:6]}-{digits[6:]}"
    if len(digits) == 11 and digits.startswith("1"):
        return f"+1 ({digits[1:4]}) {digits[4:7]}-{digits[7:]}"
    return (raw or "").strip()


def _format_datetime(raw: str) -> tuple[str, str]:
    raw = (raw or "").strip()
    if not raw:
        return ("—", "")
    for fmt in ("%m/%d/%Y %H:%M:%S", "%m/%d/%Y %H:%M", "%Y-%m-%d %H:%M:%S", "%m/%d/%Y"):
        try:
            dt = datetime.strptime(raw, fmt)
            date_str = dt.strftime("%b %d, %Y")
            time_str = dt.strftime("%I:%M %p").lstrip("0") if "%H" in fmt else ""
            return (date_str, time_str)
        except ValueError:
            continue
    return (raw, "")


def _clean_address_lines(raw: str) -> List[str]:
    if not raw:
        return []
    lines: List[str] = []
    for part in str(raw).splitlines():
        cleaned = " ".join(part.split()).strip()
        # Handle rows like ", 80806" where city is blank before comma
        cleaned = re.sub(r"^,\s*", "", cleaned)
        if cleaned:
            lines.append(cleaned)
    return lines


def _extract_last4(masked: str) -> str:
    digits = re.findall(r"\d+", masked or "")
    if digits:
        return digits[-1][-4:]
    return "••••"


def _row_to_record(row: List[str], idx: int, source_name: str, col_map: dict[str, int]) -> Optional[InvoiceRecord]:
    if not any(cell.strip() for cell in row):
        return None

    def get(key: str, default: str = "") -> str:
        pos = col_map.get(key)
        if pos is None or pos >= len(row):
            return default
        return row[pos].strip()

    masked_account = get("consumer_account")
    payment_code = get("payment_type").upper()
    payment_brand = CARD_BRANDS.get(payment_code, payment_code or "Card")
    date_raw = get("date_time")
    date_fmt, time_fmt = _format_datetime(date_raw)

    amount_val = _parse_money(get("amount"))
    value_val = _parse_money(get("value"))
    amount_paid = value_val if value_val > 0 else amount_val

    qty = _parse_int(get("quantity"), 1)
    unit_price = _parse_money(get("unit_price"))
    if unit_price <= 0 and amount_paid > 0:
        unit_price = round(amount_paid / qty, 2)

    subtotal = round(qty * unit_price, 2)
    diff = round(subtotal - amount_paid, 2)
    discount = diff if diff >= 0.01 else 0.0
    adjustment = abs(diff) if diff <= -0.01 else 0.0

    return InvoiceRecord(
        row_index=idx,
        source_file=source_name,
        masked_account=masked_account,
        card_last4=_extract_last4(masked_account),
        payment_code=payment_code,
        payment_brand=payment_brand,
        date_raw=date_raw,
        date_formatted=date_fmt,
        time_formatted=time_fmt,
        transaction_type=get("transaction_type") or "Card Order",
        source_code=get("source_code"),
        auth_number=get("auth_number"),
        entry_mode=get("entry_mode"),
        transaction_id=get("transaction_id"),
        order_id=get("order_id"),
        merchant_name=get("merchant"),
        dba_name=get("dba") or get("merchant") or "Merchant",
        merchant_address=get("merchant_address"),
        merchant_email=get("merchant_email"),
        merchant_tel=_format_phone(get("merchant_tel")),
        merchant_domain=get("merchant_domain"),
        customer_name=get("customer_name") or "Valued Customer",
        customer_email=get("customer_email"),
        customer_tel=_format_phone(get("customer_tel")),
        customer_address_lines=_clean_address_lines(get("customer_address")),
        product=get("product") or "Order Item",
        quantity=qty,
        unit_price=unit_price,
        subtotal=subtotal,
        discount=discount,
        adjustment=adjustment,
        amount_paid=amount_paid,
    )


def _build_column_map(headers: List[str]) -> dict[str, int]:
    """
    Build positional column map handling duplicate ADDRESS/EMAIL/TEL headers.
    Expected standard order:
    0: Consumer Account Number
    1: Date/Time
    2: Payment Type
    3: Transaction Type
    4: Source Code
    5: Auth Number
    6: Entry Mode
    7: Amount
    8: MERCHANT
    9: DBA
    10: ADDRESS (merchant)
    11: EMAIL (merchant)
    12: TEL (merchant)
    13: DOMAIN
    14: Transaction ID
    15: ORDER ID
    16: CUSTOMER NAME
    17: EMAIL (customer)
    18: TEL (customer)
    19: ADDRESS (customer)
    20: VALUE
    21: PRODUCT
    22: QUANTITY
    23: UNIT PRICE
    """
    norm = [h.strip().upper() for h in headers]
    col_map: dict[str, int] = {}

    def find_first(candidates: Iterable[str], after: int = -1) -> Optional[int]:
        for i, h in enumerate(norm):
            if i <= after:
                continue
            if h in candidates:
                return i
        return None

    col_map["consumer_account"] = find_first({"CONSUMER ACCOUNT NUMBER", "CARD NUMBER", "ACCOUNT NUMBER"}) or 0
    col_map["date_time"] = find_first({"DATE/TIME", "DATE", "TRANSACTION DATE"}) or 1
    col_map["payment_type"] = find_first({"PAYMENT TYPE", "CARD TYPE"}) or 2
    col_map["transaction_type"] = find_first({"TRANSACTION TYPE"}) or 3
    col_map["source_code"] = find_first({"SOURCE CODE"}) or 4
    col_map["auth_number"] = find_first({"AUTH NUMBER", "AUTH CODE"}) or 5
    col_map["entry_mode"] = find_first({"ENTRY MODE"}) or 6
    col_map["amount"] = find_first({"AMOUNT", "TOTAL"}) or 7
    col_map["merchant"] = find_first({"MERCHANT"}) or 8
    col_map["dba"] = find_first({"DBA", "BRAND"}) or 9

    dba_pos = col_map["dba"]
    cust_pos = find_first({"CUSTOMER NAME", "CUSTOMER", "BILL TO"})
    if cust_pos is None:
        cust_pos = 16
    col_map["customer_name"] = cust_pos

    # Merchant contact fields appear before customer_name
    for i in range(dba_pos + 1, cust_pos):
        if i >= len(norm):
            break
        if norm[i] == "ADDRESS" and "merchant_address" not in col_map:
            col_map["merchant_address"] = i
        elif norm[i] == "EMAIL" and "merchant_email" not in col_map:
            col_map["merchant_email"] = i
        elif norm[i] == "TEL" and "merchant_tel" not in col_map:
            col_map["merchant_tel"] = i
        elif norm[i] == "DOMAIN" and "merchant_domain" not in col_map:
            col_map["merchant_domain"] = i

    col_map["transaction_id"] = find_first({"TRANSACTION ID", "TXN ID"}) or 14
    col_map["order_id"] = find_first({"ORDER ID", "INVOICE ID"}) or 15

    # Customer contact fields appear after customer_name
    for i in range(cust_pos + 1, len(norm)):
        if norm[i] == "EMAIL" and "customer_email" not in col_map:
            col_map["customer_email"] = i
        elif norm[i] == "TEL" and "customer_tel" not in col_map:
            col_map["customer_tel"] = i
        elif norm[i] == "ADDRESS" and "customer_address" not in col_map:
            col_map["customer_address"] = i

    col_map["value"] = find_first({"VALUE"}, after=cust_pos) or 20
    col_map["product"] = find_first({"PRODUCT", "ITEM", "DESCRIPTION"}, after=cust_pos) or 21
    col_map["quantity"] = find_first({"QUANTITY", "QTY"}, after=cust_pos) or 22
    col_map["unit_price"] = find_first({"UNIT PRICE", "PRICE"}, after=cust_pos) or 23
    return col_map


def _is_header_row(row: List[str]) -> bool:
    norm = {c.strip().upper() for c in row}
    header_tokens = {
        "CONSUMER ACCOUNT NUMBER", "CARD NUMBER", "PAYMENT TYPE",
        "TRANSACTION TYPE", "TRANSACTION ID", "ORDER ID",
        "CUSTOMER NAME", "MERCHANT", "DBA", "UNIT PRICE",
    }
    return len(norm & header_tokens) >= 2


_DEFAULT_COL_MAP: dict[str, int] = {
    "consumer_account": 0,
    "date_time": 1,
    "payment_type": 2,
    "transaction_type": 3,
    "source_code": 4,
    "auth_number": 5,
    "entry_mode": 6,
    "amount": 7,
    "merchant": 8,
    "dba": 9,
    "merchant_address": 10,
    "merchant_email": 11,
    "merchant_tel": 12,
    "merchant_domain": 13,
    "transaction_id": 14,
    "order_id": 15,
    "customer_name": 16,
    "customer_email": 17,
    "customer_tel": 18,
    "customer_address": 19,
    "value": 20,
    "product": 21,
    "quantity": 22,
    "unit_price": 23,
}


def parse_csv_text(text: str, source_name: str = "input.csv", delimiter: str = ",") -> List[InvoiceRecord]:
    reader = csv.reader(io.StringIO(text.lstrip("\ufeff")), delimiter=delimiter)
    rows = [r for r in reader if any(c.strip() for c in r)]
    if not rows:
        return []
    if _is_header_row(rows[0]):
        col_map = _build_column_map(rows[0])
        data_rows = rows[1:]
    else:
        col_map = dict(_DEFAULT_COL_MAP)
        data_rows = rows
    records: List[InvoiceRecord] = []
    for idx, row in enumerate(data_rows, start=1):
        rec = _row_to_record(row, idx, source_name, col_map)
        if rec is not None:
            records.append(rec)
    return records


def parse_csv_file(path: str | Path) -> List[InvoiceRecord]:
    p = Path(path)
    text = p.read_text(encoding="utf-8-sig", errors="replace")
    return parse_csv_text(text, source_name=p.name)


def parse_inputs(paths: Iterable[str | Path]) -> List[InvoiceRecord]:
    all_records: List[InvoiceRecord] = []
    for raw in paths:
        p = Path(raw)
        if p.is_dir():
            for csv_file in sorted(p.glob("*.csv")):
                all_records.extend(parse_csv_file(csv_file))
        elif p.is_file() and p.suffix.lower() == ".csv":
            all_records.extend(parse_csv_file(p))
    # Re-number row_index sequentially across combined batch
    for i, rec in enumerate(all_records, start=1):
        rec.row_index = i
    return all_records


def _strip_md_link(text: str) -> str:
    return re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text).strip()


def _looks_like_phone(line: str) -> bool:
    digits = re.sub(r"\D", "", line)
    return len(digits) in (10, 11) and not re.search(r"[A-Za-z]", line)


def _clean_domain(line: str) -> str:
    s = _strip_md_link(line).strip()
    s = re.sub(r"^https?://", "", s, flags=re.I)
    return s.rstrip("/")


def parse_plain_text(text: str, source_name: str = "pasted_text.txt") -> List[InvoiceRecord]:
    """
    Parse pasted plain-text order blocks ('Order ID ...') OR pasted CSV / TSV rows
    (both with headers and headerless 24-column exports) into InvoiceRecord objects.
    """
    cleaned = text.replace("\r\n", "\n").lstrip("\ufeff").strip()
    if not cleaned:
        return []

    # Detect pasted CSV or Excel/Sheets TSV rows (when not a structured "Order ID ..." plain-text block)
    if not re.search(r"(?im)^\s*Customer\s*Details\b", cleaned) and not re.search(r"(?im)^\s*Seller\s*Info\b", cleaned):
        for delim in ("\t", ","):
            if delim in cleaned:
                try:
                    probe_rows = [r for r in csv.reader(io.StringIO(cleaned), delimiter=delim) if any(c.strip() for c in r)]
                    if probe_rows and len(probe_rows[0]) >= 14:
                        recs = parse_csv_text(cleaned, source_name=source_name, delimiter=delim)
                        if recs:
                            return recs
                except Exception:
                    pass

    # Split into separate order blocks wherever a line begins with "Order ID"
    blocks = re.split(r"(?im)(?=^\s*Order\s*ID\b)", cleaned)
    records: List[InvoiceRecord] = []

    for blk in blocks:
        lines = [_strip_md_link(ln) for ln in blk.splitlines()]
        lines = [ln for ln in lines if ln]
        if not lines:
            continue

        order_id = ""
        txn_id = ""
        date_raw = ""
        amount_paid = 0.0
        payment_code = ""
        payment_brand = "Card"
        card_last4 = "••••"
        masked_acct = ""

        # Collect sections
        section = "header"
        cust_lines: List[str] = []
        seller_lines: List[str] = []
        order_lines: List[str] = []

        for ln in lines:
            low = ln.lower()
            if re.match(r"^customer\s*details", low):
                section = "customer"
                rest = re.sub(r"^customer\s*details\s*:?\s*", "", ln, flags=re.I).strip()
                if rest:
                    cust_lines.append(rest)
                continue
            if re.match(r"^seller\s*info", low):
                section = "seller"
                rest = re.sub(r"^seller\s*info\s*:?\s*", "", ln, flags=re.I).strip()
                if rest:
                    seller_lines.append(rest)
                continue
            if re.match(r"^order\s*details", low):
                section = "order"
                rest = re.sub(r"^order\s*details\s*:?\s*", "", ln, flags=re.I).strip()
                if rest:
                    order_lines.append(rest)
                continue

            if section == "header":
                m_ord = re.match(r"^order\s*id\s*:?\s*(.+)$", ln, flags=re.I)
                if m_ord:
                    order_id = m_ord.group(1).strip()
                    continue
                m_txn = re.match(r"^transaction\s*id\s*:?\s*(.+)$", ln, flags=re.I)
                if m_txn:
                    txn_id = m_txn.group(1).strip()
                    continue
                if re.match(r"^\$?\s*\d[\d,]*\.\d{2}$", ln) and amount_paid == 0.0:
                    amount_paid = _parse_money(ln)
                    continue
                if re.match(r"^card\b", low):
                    card_rest = re.sub(r"^card\s*:?\s*", "", ln, flags=re.I).strip()
                    digits = re.findall(r"\d+", card_rest)
                    if digits:
                        card_last4 = digits[-1][-4:]
                        masked_acct = f"•••• {card_last4}"
                    upper_card = card_rest.upper()
                    if "VISA" in upper_card or re.search(r"\bVI\b", upper_card):
                        payment_code, payment_brand = "VI", "Visa"
                    elif "MASTERCARD" in upper_card or re.search(r"\bMC\b", upper_card):
                        payment_code, payment_brand = "MC", "Mastercard"
                    elif "AMEX" in upper_card or "AMERICAN EXPRESS" in upper_card:
                        payment_code, payment_brand = "AX", "American Express"
                    elif "DISCOVER" in upper_card:
                        payment_code, payment_brand = "DI", "Discover"
                    continue
                if re.search(r"\d{1,2}/\d{1,2}/\d{2,4}", ln) and not date_raw:
                    date_raw = ln
                    continue
            elif section == "customer":
                cust_lines.append(ln)
            elif section == "seller":
                seller_lines.append(ln)
            elif section == "order":
                order_lines.append(ln)

        if not order_id and not txn_id and not cust_lines and not seller_lines:
            continue

        # Parse Customer Details
        cust_name = cust_lines[0] if cust_lines else "Customer"
        cust_email = ""
        cust_tel = ""
        cust_addr: List[str] = []
        for ln in cust_lines[1:]:
            if "@" in ln and not cust_email:
                cust_email = ln
            elif _looks_like_phone(ln) and not cust_tel:
                cust_tel = _format_phone(ln)
            else:
                cust_addr.append(ln)

        # Parse Seller Info
        merchant_name = seller_lines[0] if seller_lines else "Merchant"
        merchant_email = ""
        merchant_tel = ""
        merchant_domain = ""
        seller_addr_parts: List[str] = []
        for ln in seller_lines[1:]:
            if "@" in ln and not merchant_email:
                merchant_email = ln
            elif _looks_like_phone(ln) and not merchant_tel:
                merchant_tel = _format_phone(ln)
            elif (ln.lower().startswith(("http://", "https://", "www.")) or re.search(r"\.[a-z]{2,}(/|$)", ln.lower())) and " " not in ln.strip():
                merchant_domain = _clean_domain(ln)
            else:
                seller_addr_parts.append(ln)
        merchant_addr = ", ".join(seller_addr_parts)

        # Parse Order Details
        qty = 1
        unit_price = amount_paid
        prod_parts: List[str] = []
        for ln in order_lines:
            m_qty_line = re.match(r"^(\d+)\s*[xX×]\s*(.+?)(?:\s+\$?(\d[\d,]*\.\d{2}))?$", ln)
            if m_qty_line:
                qty = max(1, int(m_qty_line.group(1)))
                desc = m_qty_line.group(2).strip()
                if desc:
                    prod_parts.append(desc)
                if m_qty_line.group(3):
                    line_val = _parse_money(m_qty_line.group(3))
                    if amount_paid <= 0:
                        amount_paid = line_val
                    unit_price = round(line_val / qty, 2) if qty > 0 else line_val
            else:
                m_price_tail = re.match(r"^(.+?)\s+\$?(\d[\d,]*\.\d{2})$", ln)
                if m_price_tail and amount_paid <= 0:
                    prod_parts.append(m_price_tail.group(1).strip())
                    amount_paid = _parse_money(m_price_tail.group(2))
                    unit_price = round(amount_paid / qty, 2)
                else:
                    prod_parts.append(ln)

        if len(prod_parts) >= 2:
            product = f"{prod_parts[0]} ({' - '.join(prod_parts[1:])})"
        elif prod_parts:
            product = prod_parts[0]
        else:
            product = "Order Item"

        if unit_price <= 0 and amount_paid > 0:
            unit_price = round(amount_paid / qty, 2)

        date_fmt, time_fmt = _format_datetime(re.sub(r"\s+[A-Z]{2,4}$", "", date_raw).replace(",", ""))
        records.append(
            InvoiceRecord(
                row_index=len(records) + 1,
                source_file=source_name,
                masked_account=masked_acct,
                card_last4=card_last4,
                payment_code=payment_code,
                payment_brand=payment_brand,
                date_raw=date_raw,
                date_formatted=date_fmt,
                time_formatted=time_fmt,
                transaction_type="Card Order",
                source_code="",
                auth_number="",
                entry_mode="",
                transaction_id=txn_id,
                order_id=order_id,
                merchant_name=merchant_name,
                dba_name=merchant_name,
                merchant_address=merchant_addr,
                merchant_email=merchant_email,
                merchant_tel=merchant_tel,
                merchant_domain=merchant_domain,
                customer_name=cust_name,
                customer_email=cust_email,
                customer_tel=cust_tel,
                customer_address_lines=cust_addr,
                product=product,
                quantity=qty,
                unit_price=unit_price,
                subtotal=round(qty * unit_price, 2),
                discount=0.0,
                adjustment=0.0,
                amount_paid=amount_paid,
            )
        )

    return records


def _clean_dash(val: str) -> str:
    s = (val or "").strip()
    return "" if s in ("—", "-", "--") else s


def parse_invoice_page_text(text: str, idx: int = 1, source_name: str = "uploaded.pdf") -> Optional[InvoiceRecord]:
    """Parse extracted text from a single Studio-generated invoice PDF page into an InvoiceRecord."""
    lines = [" ".join(ln.split()).strip() for ln in (text or "").replace("\r\n", "\n").splitlines()]
    lines = [ln for ln in lines if ln]
    if not lines:
        return None

    txn_id = ""
    order_id = ""
    date_raw = ""
    pay_code = ""
    pay_brand = "Card"
    masked_acct = ""
    auth_number = ""
    entry_mode = ""
    source_code = ""
    transaction_type = "Card Order"

    cust_name = ""
    cust_email = ""
    cust_tel = ""
    cust_addr_raw = ""

    merch_name = ""
    dba_name = ""
    merch_addr = ""
    merch_email = ""
    merch_tel = ""
    merch_dom = ""

    product = ""
    qty = 1
    unit_price = 0.0
    amount_paid = 0.0

    # Top strip labels: Transaction ID / Order ID / Date & Time / Payment Type
    for i, ln in enumerate(lines):
        nxt = lines[i + 1] if i + 1 < len(lines) else ""
        if ln == "Transaction ID" and not txn_id and nxt:
            txn_id = nxt
        elif ln == "Order ID" and not order_id and nxt:
            order_id = nxt
        elif ln == "Date & Time" and not date_raw and nxt:
            date_raw = nxt
        elif ln == "Payment Type" and nxt:
            m_pt = re.match(r"^(.+?)\s*\(([A-Z]{2,4})\)$", nxt)
            if m_pt:
                pay_brand, pay_code = m_pt.group(1).strip(), m_pt.group(2).strip().upper()
            else:
                pay_brand = nxt

    # Section slicing
    def slice_between(start_hdr: str, end_hdrs: tuple[str, ...]) -> List[str]:
        s_idx = next((i + 1 for i, l in enumerate(lines) if l == start_hdr), -1)
        if s_idx < 0:
            return []
        e_idx = next((i for i in range(s_idx, len(lines)) if lines[i] in end_hdrs), len(lines))
        return lines[s_idx:e_idx]

    cust_sec = slice_between("Customer Information", ("Merchant Information", "Transaction Details"))
    cur_k = ""
    for ln in cust_sec:
        if ln.startswith("Name:"):
            cur_k = "name"; cust_name = _clean_dash(ln[5:])
        elif ln.startswith("Email:"):
            cur_k = "email"; cust_email = _clean_dash(ln[6:])
        elif ln.startswith("Phone:"):
            cur_k = "phone"; cust_tel = _clean_dash(ln[6:])
        elif ln.startswith("Address:"):
            cur_k = "addr"; cust_addr_raw = _clean_dash(ln[8:])
        elif cur_k == "addr":
            cust_addr_raw = (cust_addr_raw + " " + ln).strip() if cust_addr_raw else _clean_dash(ln)

    merch_sec = slice_between("Merchant Information", ("Transaction Details", "Transaction Approved"))
    cur_k = ""
    for ln in merch_sec:
        if ln.startswith("Merchant:"):
            cur_k = "merch"; merch_name = _clean_dash(ln[9:])
        elif ln.startswith("DBA:"):
            cur_k = "dba"; dba_name = _clean_dash(ln[4:])
        elif ln.startswith("Address:"):
            cur_k = "addr"; merch_addr = _clean_dash(ln[8:])
        elif ln.startswith("Email:"):
            cur_k = "email"; merch_email = _clean_dash(ln[6:])
        elif ln.startswith("Phone:"):
            cur_k = "phone"; merch_tel = _clean_dash(ln[6:])
        elif ln.startswith("Website:"):
            cur_k = "web"; merch_dom = _clean_dash(ln[8:])
        elif cur_k == "addr":
            merch_addr = (merch_addr + " " + ln).strip() if merch_addr else _clean_dash(ln)

    td_sec = slice_between("Transaction Details", ("Transaction Approved", "Payment Method"))
    item_lines: List[str] = []
    in_items = False
    for ln in td_sec:
        if ln.startswith("Product") and "Quantity" in ln and "Unit Price" in ln:
            in_items = True
            continue
        if ln.startswith("Subtotal ") or ln.startswith("Total "):
            in_items = False
            m_tot = re.search(r"\$([0-9,]+\.\d{2})", ln)
            if m_tot and ln.startswith("Total "):
                amount_paid = _parse_money(m_tot.group(1))
            elif m_tot and amount_paid <= 0:
                amount_paid = _parse_money(m_tot.group(1))
            continue
        if in_items:
            item_lines.append(ln)

    if item_lines:
        joined_item = " ".join(item_lines)
        m_row = re.match(r"^(.*?)\s+(\d+)\s+\$([0-9,]+\.\d{2})\s+\$([0-9,]+\.\d{2})$", joined_item)
        if m_row:
            product = m_row.group(1).strip()
            qty = max(1, int(m_row.group(2)))
            unit_price = _parse_money(m_row.group(3))
            if amount_paid <= 0:
                amount_paid = _parse_money(m_row.group(4))
        else:
            product = joined_item

    if amount_paid <= 0:
        tv_idx = next((i + 1 for i, l in enumerate(lines) if l == "Transaction Value"), -1)
        if 0 <= tv_idx < len(lines):
            amount_paid = _parse_money(lines[tv_idx])

    pm_sec = slice_between("Payment Method", ("Secure Payment", "Thank You"))
    for ln in pm_sec:
        if ln in ("VISA", "AMERICAN", "EXPRESS", "DISCOVER"):
            continue
        if "•" in ln and not ln.startswith("Auth:"):
            parts = [p.strip() for p in ln.split("•")]
            if parts:
                m_pt = re.match(r"^(.+?)\s*\(([A-Z]{2,4})\)$", parts[0])
                if m_pt:
                    pay_brand = m_pt.group(1).strip()
                    pay_code = m_pt.group(2).strip().upper()
            if len(parts) >= 2:
                masked_acct = parts[-1]
        elif ln.startswith("Auth:"):
            m_a = re.search(r"Auth:\s*([^•]+)", ln)
            m_e = re.search(r"Entry:\s*([^•]+)", ln)
            m_s = re.search(r"Source:\s*(.+)$", ln)
            if m_a:
                auth_number = _clean_dash(m_a.group(1))
            if m_e:
                entry_mode = _clean_dash(m_e.group(1))
            if m_s:
                source_code = _clean_dash(m_s.group(1))
        elif ln.startswith("Type:"):
            transaction_type = _clean_dash(ln[5:]) or "Card Order"

    if not order_id and not txn_id and not cust_name and not product:
        return None

    date_fmt, time_fmt = _format_datetime(date_raw)
    if unit_price <= 0 and amount_paid > 0:
        unit_price = round(amount_paid / qty, 2)
    cust_addr_lines = [cust_addr_raw] if cust_addr_raw else []
    subtotal = round(qty * unit_price, 2)
    diff = round(subtotal - amount_paid, 2)

    return InvoiceRecord(
        row_index=idx,
        source_file=source_name,
        masked_account=masked_acct,
        card_last4=_extract_last4(masked_acct),
        payment_code=pay_code,
        payment_brand=CARD_BRANDS.get(pay_code, pay_brand or "Card"),
        date_raw=date_raw,
        date_formatted=date_fmt,
        time_formatted=time_fmt,
        transaction_type=transaction_type,
        source_code=source_code,
        auth_number=auth_number,
        entry_mode=entry_mode,
        transaction_id=txn_id,
        order_id=order_id,
        merchant_name=merch_name,
        dba_name=dba_name or merch_name or "Merchant",
        merchant_address=merch_addr,
        merchant_email=merch_email,
        merchant_tel=merch_tel,
        merchant_domain=merch_dom,
        customer_name=cust_name or "Customer",
        customer_email=cust_email,
        customer_tel=cust_tel,
        customer_address_lines=cust_addr_lines,
        product=product or "Order Item",
        quantity=qty,
        unit_price=unit_price,
        subtotal=subtotal,
        discount=diff if diff >= 0.01 else 0.0,
        adjustment=abs(diff) if diff <= -0.01 else 0.0,
        amount_paid=amount_paid,
    )


def parse_pdf_bytes(data: bytes, source_name: str = "uploaded.pdf") -> List[InvoiceRecord]:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    records: List[InvoiceRecord] = []
    for page in reader.pages:
        rec = parse_invoice_page_text(page.extract_text() or "", idx=len(records) + 1, source_name=source_name)
        if rec is not None:
            records.append(rec)
    return records


