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
    amount_paid = amount_val if amount_val > 0 else value_val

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


def parse_csv_text(text: str, source_name: str = "input.csv") -> List[InvoiceRecord]:
    reader = csv.reader(io.StringIO(text.lstrip("\ufeff")))
    rows = list(reader)
    if not rows:
        return []
    headers = rows[0]
    col_map = _build_column_map(headers)
    records: List[InvoiceRecord] = []
    for idx, row in enumerate(rows[1:], start=1):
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
