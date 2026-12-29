"""Extract Enbridge Gas amount due and the sum of HST entries from PDF bills."""

from __future__ import annotations

import argparse
import csv
import re
from decimal import Decimal
from pathlib import Path

import pymupdf


INVOICE_DATE_RE = re.compile(r"(\d{4}-\d{2}-\d{2})$")
PERIOD_RE = re.compile(
    r"Billing\s+Period\s+"
    r"([A-Za-z]{3,9}\s+\d{1,2},\s+\d{4})\s*-\s*"
    r"([A-Za-z]{3,9}\s+\d{1,2},\s+\d{4})",
    re.IGNORECASE,
)
TOTAL_DUE_RE = re.compile(
    r"\bTotal\s+Amount\s+Due\s+\$?\s*([\d,]+\.\d{2})\b", re.IGNORECASE
)
HST_RE = re.compile(r"\bHST\s*\*\s*\$?\s*([\d,]+\.\d{2})\b", re.IGNORECASE)


def extract_invoice(path: Path) -> dict[str, str]:
    date_match = INVOICE_DATE_RE.search(path.stem)
    if not date_match:
        raise ValueError(f"Could not find the bill date in filename: {path.name}")

    with pymupdf.open(path) as document:
        text = " ".join(
            " ".join(page.get_text().split()) for page in document
        )

    period_match = PERIOD_RE.search(text)
    total_due_match = TOTAL_DUE_RE.search(text)
    hst_entries = HST_RE.findall(text)
    if not period_match:
        raise ValueError(f"Billing period not found in {path.name}")
    if not total_due_match:
        raise ValueError(f"Total Amount Due not found in {path.name}")
    if not hst_entries:
        raise ValueError(f"No HST entries found in {path.name}")

    total_hst = sum(
        (Decimal(amount.replace(",", "")) for amount in hst_entries),
        Decimal("0"),
    )
    return {
        "bill_date": date_match.group(1),
        "billing_period_start": period_match.group(1),
        "billing_period_end": period_match.group(2),
        "total_amount_due_cad": f"{Decimal(total_due_match.group(1).replace(',', '')):.2f}",
        "total_hst_cad": f"{total_hst:.2f}",
        "hst_line_items": str(len(hst_entries)),
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Export Enbridge Gas amount due and summed HST to CSV."
    )
    parser.add_argument(
        "invoice_folder",
        type=Path,
        help="Folder containing Enbridge Gas PDF invoices",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path(__file__).with_name("enbridge_gas_2026.csv"),
        help="CSV output path",
    )
    args = parser.parse_args()

    invoices = sorted(args.invoice_folder.glob("Enbridge Gas*.pdf"))
    if not invoices:
        raise FileNotFoundError(
            f"No Enbridge Gas PDF invoices found in {args.invoice_folder}"
        )

    records = []
    for invoice in invoices:
        try:
            records.append(extract_invoice(invoice))
        except ValueError as error:
            raise ValueError(f"{invoice.name}: {error}") from error

    bill_dates = [record["bill_date"] for record in records]
    if len(bill_dates) != len(set(bill_dates)):
        raise ValueError("More than one invoice was found for a bill date")

    args.output.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "bill_date",
        "billing_period_start",
        "billing_period_end",
        "total_amount_due_cad",
        "total_hst_cad",
        "hst_line_items",
    ]
    with args.output.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(records)
    print(f"Wrote {len(records)} invoices to {args.output}")


if __name__ == "__main__":
    main()
