"""Rename downloaded Amazon invoices using their invoice date and invoice number."""

from __future__ import annotations

import argparse
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np
import pymupdf
from rapidocr_onnxruntime import RapidOCR


MONTH_NAMES = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
MONTH_NUMBERS = {
    month.casefold(): number
    for number, name in enumerate(MONTH_NAMES, start=1)
    for month in (name, name[:3])
}
MONTH_PATTERN = "|".join(
    re.escape(name) for name in sorted(MONTH_NUMBERS, key=len, reverse=True)
)
DATE_TEXT = (
    rf"\d{{1,2}}\s*(?:{MONTH_PATTERN})\s*20\d{{2}}"
)
INVOICE_DATE_RE = re.compile(
    rf"Invoice\s+date.*?({DATE_TEXT})",
    re.IGNORECASE | re.DOTALL,
)
INVOICE_NUMBER_RE = re.compile(
    r"\bInvoice\s*(?:#|number|no\.?)\s*(?:/[^\r\n:]*?)?"
    r"\s*:?\s*([A-Z0-9-]{10,})\b",
    re.IGNORECASE,
)
FALLBACK_NUMBER_RE = re.compile(r"\bCA[A-Z0-9]{8,}\b", re.IGNORECASE)
ORDER_ID_RE = re.compile(r"Amazon Invoice - (.+)\.pdf$", re.IGNORECASE)


def invoice_metadata(path: Path, engine: RapidOCR) -> tuple[str, str | None]:
    with pymupdf.open(path) as document:
        if not document:
            raise ValueError("PDF has no pages")
        page = document[0]
        text = page.get_text()
        date_match = INVOICE_DATE_RE.search(text)
        number_match = INVOICE_NUMBER_RE.search(text) or FALLBACK_NUMBER_RE.search(text)
        if not date_match or not number_match:
            clip = pymupdf.Rect(
                0,
                0,
                page.rect.width,
                page.rect.height * 0.48,
            )
            pixmap = page.get_pixmap(
                matrix=pymupdf.Matrix(1.5, 1.5),
                clip=clip,
                alpha=False,
            )
            image = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(
                pixmap.height, pixmap.width, pixmap.n
            )
            result, _ = engine(cv2.cvtColor(image, cv2.COLOR_RGB2BGR))
            text += " " + " ".join(token[1] for token in result or [])
            date_match = INVOICE_DATE_RE.search(text)
            number_match = (
                INVOICE_NUMBER_RE.search(text) or FALLBACK_NUMBER_RE.search(text)
            )

    date_match = INVOICE_DATE_RE.search(text)
    if not date_match:
        raise ValueError("Could not read the invoice date from the first page")

    date_parts = re.fullmatch(
        rf"(\d{{1,2}})\s*({MONTH_PATTERN})\s*(20\d{{2}})",
        date_match.group(1),
        re.IGNORECASE,
    )
    if not date_parts:
        raise ValueError("Could not parse the invoice date from the first page")
    day, month_name, year = date_parts.groups()
    invoice_date = datetime(
        int(year),
        MONTH_NUMBERS[month_name.casefold()],
        int(day),
    ).date()
    number_match = INVOICE_NUMBER_RE.search(text) or FALLBACK_NUMBER_RE.search(text)
    return invoice_date.isoformat(), number_match.group(1) if number_match else None


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Rename Amazon Invoice - <order ID>.pdf files by invoice date."
    )
    parser.add_argument(
        "folder",
        nargs="?",
        type=Path,
        default=Path.home() / "Downloads",
        help="Folder containing downloaded invoices (default: Downloads)",
    )
    args = parser.parse_args()

    files = sorted(args.folder.glob("Amazon Invoice - *.pdf"))
    if not files:
        raise FileNotFoundError(
            f"No 'Amazon Invoice - *.pdf' files found in {args.folder}"
        )

    engine = RapidOCR()
    records = []
    for path in files:
        try:
            invoice_date, invoice_number = invoice_metadata(path, engine)
        except ValueError as error:
            raise ValueError(f"{path.name}: {error}") from error
        order_id_match = ORDER_ID_RE.fullmatch(path.name)
        fallback = order_id_match.group(1) if order_id_match else None
        records.append((path, invoice_date, invoice_number or fallback))

    name_counts = Counter(
        f"Amazon Invoice {invoice_date} {number or ''}".strip()
        for _path, invoice_date, number in records
    )
    destinations = []
    for path, invoice_date, number in records:
        base = f"Amazon Invoice {invoice_date}"
        if number:
            base += f" {number}"
        elif name_counts[base] > 1:
            base += f" {sum(1 for item in records if item[1] == invoice_date and item[0] < path):02d}"
        destination = path.with_name(f"{base}.pdf")
        if destination.exists() and destination != path:
            raise FileExistsError(f"Refusing to overwrite existing file: {destination}")
        destinations.append((path, destination))

    destination_paths = [destination for _source, destination in destinations]
    if len(destination_paths) != len(set(destination_paths)):
        raise ValueError("Generated invoice filenames are not unique")

    for source, destination in destinations:
        if source != destination:
            source.rename(destination)
        print(f"{source.name} -> {destination.name}")


if __name__ == "__main__":
    main()
