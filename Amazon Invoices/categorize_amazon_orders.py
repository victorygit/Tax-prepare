"""Add preliminary Company, Rental, Personal, or Review labels to Amazon orders."""

from __future__ import annotations

import argparse
import csv
import re
from collections import Counter
from pathlib import Path


TECHNOLOGY_RE = re.compile(
    r"\b(computer|laptop|desktop|pc|phone|smartphone|iphone|pixel|tablet|"
    r"watch|screen protector|charger|charging|usb|hdmi|ethernet|router|"
    r"wi-?fi|wireless|bluetooth|keyboard|mouse|monitor|headset|headphones|"
    r"earbuds|webcam|camera|alexa|echo|doorbell|printer|scanner|projector|"
    r"speaker|microphone|ssd|hard drive|memory card|flash drive|drone|"
    r"fujifilm|instax|adapter|controller|gaming|nintendo|switch|steam deck|"
    r"audio cable|stereo cable|phone holder|phone stand|power bank|"
    r"fitness tracker|smart watch|smartwatch|smart device|electronic)\b",
    re.IGNORECASE,
)
PERSONAL_RE = re.compile(
    r"\b(gift|son|daughter|mom|dad|mother|father|husband|wife|birthday|"
    r"christmas|lego|nerf|blaster|swim trunks|bathing suit|pillow|cushion|"
    r"jewelry|earrings|floss|nasal strips|pill organizer|energy drink|"
    r"red bull|sparkling water|ice cream maker|toy|prime video|crave|"
    r"snack|beverage|clothing|makeup|ornament|wreath|shark|personal care|"
    r"movie|rental family|pirates of the caribbean|license plate|"
    r"vehicle|car|hobby|rc cars)\b",
    re.IGNORECASE,
)
HOUSEHOLD_RE = re.compile(
    r"\b(plant|garden|vase|terrarium|kitchen|cookware|sous vide|"
    r"home|household|bed|bedroom|bath|shower|floor|lamp|furniture|"
    r"shoe cabinet|chair|decor|cleaning|mop|garbage bag|curtain|"
    r"bedding|carpet|window|lighting|light clip|light bulb|vacuum|"
    r"cleaner|oven|ice machine|appliance)\b",
    re.IGNORECASE,
)
RENTAL_MAINTENANCE_RE = re.compile(
    r"\b(drywall anchors?|wall anchors?|window sealing|weather sealing|"
    r"weatherstrip|carbon monoxide detectors?|co alarms?|smoke detectors?|"
    r"drain hair catcher|drain cover|tub repair|bathtub repair|"
    r"porcelain repair|faucet|plumbing|door lock|hinge|light bulbs?|"
    r"light clip|doorbell|cockroach traps?|fruit fly traps?|pest traps?)\b",
    re.IGNORECASE,
)


def suggest_category(items: str) -> tuple[str, str, str]:
    text = items.strip()
    if not text:
        return "Review", "No item description is present.", "Yes"

    technology = bool(TECHNOLOGY_RE.search(text))
    personal = bool(PERSONAL_RE.search(text))
    household = bool(HOUSEHOLD_RE.search(text))
    rental = bool(RENTAL_MAINTENANCE_RE.search(text))

    if (technology and rental) or (personal and (technology or rental)):
        return (
            "Review",
            "The title suggests mixed technology, personal, household, or "
            "rental use; confirm the actual items and where they were used.",
            "Yes",
        )
    if rental:
        return (
            "Rental",
            "Likely residential-property maintenance or safety item; confirm "
            "it was used at a rental property.",
            "Confirm property use",
        )
    if technology and household:
        return (
            "Review",
            "Technology product with a household-use signal; confirm whether "
            "it was for the company, a rental property, or personal use.",
            "Yes",
        )
    if technology:
        return (
            "Company",
            "Technology-related item classified as Company per your rule; "
            "confirm business use before claiming it.",
            "Confirm business use",
        )
    if personal:
        return (
            "Personal",
            "Description indicates a personal, family, gift, entertainment, "
            "food, clothing, or personal-care purchase.",
            "No",
        )
    return (
        "Review",
        "The item description alone does not establish company, rental, or "
        "personal use.",
        "Yes",
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description=(
            "Create a preliminary Amazon-order categorization CSV. "
            "The labels are not a tax determination."
        )
    )
    parser.add_argument("input_csv", type=Path, help="Amazon order-history CSV")
    parser.add_argument(
        "--output",
        type=Path,
        help="Output CSV (default: <input>_categorized.csv)",
    )
    parser.add_argument(
        "--overwrite",
        action="store_true",
        help="Replace the output CSV if it already exists",
    )
    args = parser.parse_args()
    output_path = args.output or args.input_csv.with_name(
        f"{args.input_csv.stem}_categorized.csv"
    )
    if output_path.exists() and not args.overwrite:
        raise FileExistsError(
            f"{output_path} already exists; pass --overwrite to replace it."
        )

    with args.input_csv.open("r", encoding="utf-8-sig", newline="") as source:
        reader = csv.DictReader(source)
        if not reader.fieldnames or "items" not in reader.fieldnames:
            raise ValueError("Input CSV must contain an 'items' column.")
        fieldnames = list(reader.fieldnames)
        for name in ("suggested_category", "category_reason", "review_required"):
            if name not in fieldnames:
                fieldnames.append(name)
        rows = list(reader)

    counts: Counter[str] = Counter()
    for row in rows:
        category, reason, review = suggest_category(row.get("items", ""))
        row["suggested_category"] = category
        row["category_reason"] = reason
        row["review_required"] = review
        counts[category] += 1

    with output_path.open("w", encoding="utf-8-sig", newline="") as destination:
        writer = csv.DictWriter(destination, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    print(f"Categorized {len(rows)} orders: {dict(sorted(counts.items()))}")
    print(f"Saved to {output_path}")
    print(
        "These are preliminary labels from item descriptions and your stated "
        "rules. Review business use and rental-property use before tax filing."
    )


if __name__ == "__main__":
    main()
