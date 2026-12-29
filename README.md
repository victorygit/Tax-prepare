utility to prepare for tax

## Home utility invoices

The extracted Oakville Hydro figures for 2026 are in [Home Utility/oakville_hydro_2026.csv](Home%20Utility/oakville_hydro_2026.csv).

To re-extract the values from scanned invoices, install the dependencies and run the local OCR script:

```powershell
python -m pip install -r "Home Utility\requirements.txt"
python "Home Utility\extract_oakville_hydro.py" "C:\path\to\Oakville Hydro invoices" --output "Home Utility\oakville_hydro_2026.csv"
```

The script reads PDFs locally and writes each bill date, billing cycle, total electricity charges, and adjusted usage for meter OAK124748 to CSV.

Enbridge Gas bill amounts and summed HST are in [Home Utility/enbridge_gas_2026.csv](Home%20Utility/enbridge_gas_2026.csv). To regenerate them from invoice PDFs:

```powershell
python -m pip install PyMuPDF
python "Home Utility\extract_enbridge_gas.py" "E:\path\to\Enbridge invoices"
```

The extractor sums every HST line on each bill.

The Bell monthly cost and HST for Zhiyong Yang's line are in [Cell Phone/bell_2026_zhiyong_yang.csv](Cell%20Phone/bell_2026_zhiyong_yang.csv). December's pre-tax cost includes additional device-related charges on that invoice. To regenerate the CSV from Bell invoices, install the dependencies and run:

```powershell
python -m pip install -r "Cell Phone\requirements.txt"
python "Cell Phone\extract_bell_line.py" "E:\path\to\Bell invoices"
```

## Amazon invoices

The one-command runner reads `Amazon Invoice List.csv`, ignores page-heading rows, downloads each unique invoice through a signed-in Amazon.ca tab, and renames the PDFs with their invoice date and number. It requires Node.js 22+ and Chrome started with remote debugging enabled. To start a separate Chrome profile for invoice downloading, run this once and sign in to Amazon.ca in that window:

```powershell
& "$env:ProgramFiles\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222 --user-data-dir="$env:LOCALAPPDATA\AmazonInvoiceChrome" "https://www.amazon.ca/your-orders/orders"
```

Keep that Chrome window open, then run:

```powershell
python -m pip install -r "Home Utility\requirements.txt"
node "Amazon Invoices\run_amazon_invoices.mjs"
```

By default, the runner reads `E:\Backup Offline\BI-TEK\Tax Return\2026\expence receipt\Online Order\Amazon\Amazon Invoice List.csv` and saves the finished PDFs next to it. Use `--csv`, `--output`, `--port`, or `--python` to override the defaults. Failed orders are reported individually, and the runner exits with a non-zero status if any invoice fails.

To add preliminary Company, Rental, Personal, and Review labels to an Amazon order-history CSV without changing the source file:

```powershell
python "Amazon Invoices\categorize_amazon_orders.py" "E:\path\to\amazon_order_history_2026.csv"
```

The script writes a `_categorized.csv` copy with a category reason and review flag. Use `--overwrite` to replace an existing output. Labels are heuristic, follow the user's stated rules, and do not determine tax deductibility.
