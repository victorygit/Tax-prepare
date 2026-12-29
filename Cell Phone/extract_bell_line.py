"""Extract one mobile line's monthly pre-tax charges and HST from Bell PDF bills."""

from __future__ import annotations

import argparse
import csv
import re
from decimal import Decimal
from pathlib import Path

import pymupdf


INVOICE_DATE_RE = re.compile(r"BellPDF-(\d{4})(\d{2})\d{2}\.pdf$", re.IGNORECASE)
AMOUNT_RE = r"\$?([\d,]+\.\d{2})"


def extract_invoice(path: Path, mobile_number: str) -> dict[str, str]:
    date_match = INVOICE_DATE_RE.fullmatch(path.name)
    if not date_match:
        raise ValueError(f"Invoice filename does not contain a YYYYMMDD date: {path.name}")

    subscriber_text = []
    with pymupdf.open(path) as document:
        for page in document:
            text = page.get_text()
            if re.search(
                rf"\bCURRENT\s+CHARGES\s+for\s+{re.escape(mobile_number)}\b",
                text,
                re.IGNORECASE,
            ):
                subscriber_text.append(" ".join(text.split()))

    if not subscriber_text:
        raise ValueError(f"Mobile number {mobile_number} not found in {path.name}")

    text = " ".join(subscriber_text)
    total_match = re.search(
        rf"\bTotal\s+current\s+charges\s+{AMOUNT_RE}\b", text, re.IGNORECASE
    )
    tax_match = re.search(rf"\bHST\s+{AMOUNT_RE}\b", text, re.IGNORECASE)
    if not total_match:
        raise ValueError(f"Total current charges not found for {mobile_number}")
    if not tax_match:
        raise ValueError(f"HST not found for {mobile_number}")

    total = Decimal(total_match.group(1).replace(",", ""))
    tax = Decimal(tax_match.group(1).replace(",", ""))
    return {
        "bill_month": f"{date_match.group(1)}-{date_match.group(2)}",
        "mobile_number": mobile_number,
        "cost_before_tax_cad": f"{total - tax:.2f}",
        "hst_cad": f"{tax:.2f}",
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export monthly cost and HST for one mobile line."
    )
    parser.add_argument(
        "invoice_folder",
        type=Path,
        help="Folder containing BellPDF-YYYYMMDD.pdf invoices",
    )
    parser.add_argument(
        "--mobile-number",
        default="647-886-0251",
        help="Mobile number to extract (default: 647-886-0251)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).with_name("bell_2026_zhiyong_yang.csv"),
        help="CSV output path",
    )
    args = parser.parse_args()

    invoices = sorted(args.invoice_folder.glob("BellPDF-*.pdf"))
    if not invoices:
        raise FileNotFoundError(
            f"No BellPDF-*.pdf invoices found in {args.invoice_folder}"
        )

    records = []
    for invoice in invoices:
        try:
            records.append(extract_invoice(invoice, args.mobile_number))
        except ValueError as error:
            raise ValueError(f"{invoice.name}: {error}") from error

    months = [record["bill_month"] for record in records]
    if len(months) != len(set(months)):
        raise ValueError("More than one invoice was found for a billing month")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    fields = ["bill_month", "mobile_number", "cost_before_tax_cad", "hst_cad"]
    with args.output.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(records)
    print(f"Wrote {len(records)} monthly records to {args.output}")


if __name__ == "__main__":
    main()
