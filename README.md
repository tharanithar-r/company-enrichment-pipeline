# Company Enrichment Script

This script reads company rows from a Google Sheet, searches for company information, extracts structured details with an LLM, and writes the results back to the same sheet.

## Files

```text
main.py
requirements.txt
.env
service_account.json
```

## Google Sheet Columns

The sheet must have these input columns:

```text
input-company-name
input-company-domain
```

The script writes these output columns:

```text
company_name
linkedin_url
ceo_or_founder
```

If the output columns do not exist, the script creates them.

## Setup

Create and activate a virtual environment:

```bash
python3 -m venv .venv
source .venv/bin/activate
```

Install dependencies:

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

## Google Sheets Access

Place your Google service account JSON file in this folder:

```text
service_account.json
```

Share the Google Sheet with the service account email address. The email address is inside `service_account.json` under `client_email`.

## Environment Variables

Fill in `.env`:

```env
SERPER_API_KEY=
OPENROUTER_API_KEY=
OPENROUTER_MODEL=google/gemini-2.5-flash

GOOGLE_SERVICE_ACCOUNT_FILE=service_account.json
GOOGLE_SHEET_ID=
GOOGLE_WORKSHEET_NAME=
```

## Run

```bash
python main.py
```

Rows where all output fields are already filled are skipped.

If a row fails, the error is logged and the script continues with the next row.
