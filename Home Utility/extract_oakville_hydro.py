"""Extract Oakville Hydro charges and adjusted meter usage from scanned invoices."""

from __future__ import annotations

import argparse
import csv
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path

import cv2
import numpy as np
import pymupdf
from rapidocr_onnxruntime import RapidOCR


METER_RE = re.compile(r"\bOAK\s*124748\b", re.IGNORECASE)
NUMERIC_DATE_RE = re.compile(r"\b\d{1,2}/\d{1,2}/20\d{2}\b")
DECIMAL_RE = re.compile(r"(?<![\d/])\d{1,5}\.\d{2,6}(?!\d)")
MONEY_RE = re.compile(r"\$?\s*([\d,]+\.\d{2})")
PERIOD_RE = re.compile(
    r"for the period of:\s*"
    r"([A-Za-z]{3,9}\s+\d{1,2},?\s+20\d{2})\s*-\s*"
    r"([A-Za-z]{3,9}\s+\d{1,2},?\s+20\d{2})",
    re.IGNORECASE,
)
TOTAL_CHARGES_RE = re.compile(
    r"total\s*(?:electricity|electric)\s*charges", re.IGNORECASE
)


@dataclass(frozen=True)
class OCRRow:
    y: float
    text: str


def _ocr_rows(page: pymupdf.Page, engine: RapidOCR) -> list[OCRRow]:
    pixmap = page.get_pixmap(matrix=pymupdf.Matrix(1, 1), alpha=False)
    image = np.frombuffer(pixmap.samples, dtype=np.uint8).reshape(
        pixmap.height, pixmap.width, pixmap.n
    )
    result, _ = engine(cv2.cvtColor(image, cv2.COLOR_RGB2BGR))
    tokens = []
    for box, text, _confidence in result or []:
        center_x = sum(point[0] for point in box) / len(box)
        center_y = sum(point[1] for point in box) / len(box)
        tokens.append((center_y, center_x, text))

    tokens.sort(key=lambda token: token[0])
    groups: list[list[tuple[float, float, str]]] = []
    for token in tokens:
        if (
            groups
            and abs(token[0] - sum(item[0] for item in groups[-1]) / len(groups[-1]))
            <= 4
        ):
            groups[-1].append(token)
        else:
            groups.append([token])

    return [
        OCRRow(
            y=sum(token[0] for token in group) / len(group),
            text=" ".join(token[2] for token in sorted(group, key=lambda item: item[1])),
        )
        for group in groups
    ]


def _parse_named_date(value: str) -> date:
    for date_format in ("%b %d, %Y", "%B %d, %Y", "%b %d %Y", "%B %d %Y"):
        try:
            return datetime.strptime(value, date_format).date()
        except ValueError:
            continue
    raise ValueError(f"Unrecognized billing date: {value}")


def _cycle(rows: list[OCRRow]) -> tuple[date, date]:
    full_text = "\n".join(row.text for row in rows)
    named_period = PERIOD_RE.search(full_text)
    if named_period:
        return _parse_named_date(named_period.group(1)), _parse_named_date(
            named_period.group(2)
        )

    periods: Counter[tuple[date, date]] = Counter()
    for row in rows:
        if not METER_RE.search(row.text):
            continue
        dates = [
            datetime.strptime(value, "%m/%d/%Y").date()
            for value in NUMERIC_DATE_RE.findall(row.text)
        ]
        if len(dates) >= 2:
            periods[(dates[0], dates[1])] += 1

    if not periods:
        raise ValueError("Could not find the billing-cycle dates for meter OAK124748")

    return min(start for start, _end in periods), max(end for _start, end in periods)


def _charges(rows: list[OCRRow]) -> Decimal:
    for index, row in enumerate(rows):
        if not TOTAL_CHARGES_RE.search(row.text):
            continue
        candidates = [row]
        if index + 1 < len(rows) and rows[index + 1].y - row.y <= 20:
            candidates.append(rows[index + 1])
        for candidate in candidates:
            amounts = MONEY_RE.findall(candidate.text)
            if amounts:
                return Decimal(amounts[0].replace(",", ""))
    raise ValueError("Could not find Total Electricity Charges")


def _adjusted_usage(rows: list[OCRRow]) -> Decimal:
    meter_rows = [row.text for row in rows if METER_RE.search(row.text)]

    # Older invoices print a total meter-reading row with both usage and adjusted usage.
    adjusted_totals = []
    for text in meter_rows:
        without_meter = METER_RE.sub("", text)
        readings = re.findall(r"(?<!\d)\d{5,7}(?!\d)", without_meter)
        values = [
            Decimal(value)
            for value in DECIMAL_RE.findall(text)
            if Decimal(value) > 10
        ]
        if len(readings) >= 2 and len(values) >= 2:
            adjusted_totals.append(values[-1])
    if adjusted_totals:
        return sum(adjusted_totals, Decimal("0")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

    # Newer invoices list actual usage and an adjustment factor for each read.
    adjusted_segments = []
    for text in meter_rows:
        compact_text = re.sub(r"\s+", "", text.casefold())
        if "actual" not in text.casefold() and "adjfactor" not in compact_text:
            continue
        values = [Decimal(value) for value in DECIMAL_RE.findall(text)]
        usages = [value for value in values if value > 10]
        factors = [value for value in values if Decimal("0.5") < value < 2]
        if usages and factors:
            adjusted_segments.append(usages[0] * factors[-1])
    if adjusted_segments:
        return sum(adjusted_segments, Decimal("0")).quantize(
            Decimal("0.01"), rounding=ROUND_HALF_UP
        )

    raise ValueError("Could not find adjusted usage for meter OAK124748")


def extract_invoice(path: Path, engine: RapidOCR) -> dict[str, str]:
    rows = []
    with pymupdf.open(path) as document:
        for page in document:
            rows.extend(_ocr_rows(page, engine))

    start, end = _cycle(rows)
    bill_date_match = re.search(r"(20\d{2}-\d{2}-\d{2})$", path.stem)
    if not bill_date_match:
        raise ValueError(f"Could not find the bill date in filename: {path.name}")

    return {
        "bill_date": bill_date_match.group(1),
        "billing_cycle_start": start.isoformat(),
        "billing_cycle_end": end.isoformat(),
        "total_electricity_charges_cad": f"{_charges(rows):.2f}",
        "adjusted_usage_kwh": f"{_adjusted_usage(rows):.2f}",
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Extract Oakville Hydro invoice charges and meter usage."
    )
    parser.add_argument(
        "invoice_folder",
        type=Path,
        help="Folder containing Oakville Hydro scanned PDF invoices",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("oakville_hydro.csv"),
        help="CSV output path (default: oakville_hydro.csv)",
    )
    args = parser.parse_args()

    invoices = sorted(args.invoice_folder.glob("Oakville Hydro*.pdf"))
    if not invoices:
        raise FileNotFoundError(
            f"No Oakville Hydro PDF invoices found in {args.invoice_folder}"
        )

    engine = RapidOCR()
    records = []
    for invoice in invoices:
        try:
            records.append(extract_invoice(invoice, engine))
        except ValueError as error:
            raise ValueError(f"{invoice.name}: {error}") from error

    args.output.parent.mkdir(parents=True, exist_ok=True)
    fields = [
        "bill_date",
        "billing_cycle_start",
        "billing_cycle_end",
        "total_electricity_charges_cad",
        "adjusted_usage_kwh",
    ]
    with args.output.open("w", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(records)
    print(f"Wrote {len(records)} invoices to {args.output}")


if __name__ == "__main__":
    main()
