utility to prepare for tax

## Home utility invoices

The extracted Oakville Hydro figures for 2026 are in [Home Utility/oakville_hydro_2026.csv](Home%20Utility/oakville_hydro_2026.csv).

To re-extract the values from scanned invoices, install the dependencies and run the local OCR script:

```powershell
python -m pip install -r "Home Utility\requirements.txt"
python "Home Utility\extract_oakville_hydro.py" "C:\path\to\Oakville Hydro invoices" --output "Home Utility\oakville_hydro_2026.csv"
```

The script reads PDFs locally and writes each bill date, billing cycle, total electricity charges, and adjusted usage for meter OAK124748 to CSV.
