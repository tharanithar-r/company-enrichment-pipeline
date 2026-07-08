import json
import os
from pathlib import Path

import gspread
import requests
from dotenv import load_dotenv
from gspread import Cell
from tqdm import tqdm


INPUT_COMPANY_NAME = "input-company-name"
INPUT_COMPANY_DOMAIN = "input-company-domain"
OUTPUT_COMPANY_NAME = "company_name"
OUTPUT_LINKEDIN_URL = "linkedin_url"
OUTPUT_CEO_OR_FOUNDER = "ceo_or_founder"
OUTPUT_COLUMNS = [OUTPUT_COMPANY_NAME, OUTPUT_LINKEDIN_URL, OUTPUT_CEO_OR_FOUNDER]


def load_config():
    load_dotenv()

    config = {
        "serper_api_key": os.getenv("SERPER_API_KEY", "").strip(),
        "openrouter_api_key": os.getenv("OPENROUTER_API_KEY", "").strip(),
        "openrouter_model": os.getenv("OPENROUTER_MODEL", "google/gemini-2.5-flash").strip(),
        "google_service_account_file": os.getenv("GOOGLE_SERVICE_ACCOUNT_FILE", "service_account.json").strip(),
        "google_sheet_id": os.getenv("GOOGLE_SHEET_ID", "").strip(),
        "google_worksheet_name": os.getenv("GOOGLE_WORKSHEET_NAME", "").strip(),
    }

    missing = [key for key, value in config.items() if not value]
    if missing:
        raise RuntimeError(f"Missing required environment variables: {', '.join(missing)}")

    if not Path(config["google_service_account_file"]).exists():
        raise RuntimeError(f"Google service account file not found: {config['google_service_account_file']}")

    return config


def open_sheet(config):
    client = gspread.service_account(filename=config["google_service_account_file"])
    spreadsheet = client.open_by_key(config["google_sheet_id"])
    return spreadsheet.worksheet(config["google_worksheet_name"])


def ensure_output_columns(worksheet, headers):
    headers = [header.strip() for header in headers]

    for column_name in OUTPUT_COLUMNS:
        if column_name not in headers:
            headers.append(column_name)
            worksheet.update_cell(1, len(headers), column_name)

    return headers


def search_company(config, company_name, domain):
    if company_name:
        query = f"{company_name} {domain} LinkedIn CEO Founder"
    else:
        query = f"{domain} company LinkedIn CEO Founder"

    response = requests.post(
        "https://google.serper.dev/search",
        headers={
            "X-API-KEY": config["serper_api_key"],
            "Content-Type": "application/json",
        },
        json={"q": query, "num": 8},
        timeout=30,
    )
    response.raise_for_status()

    results = []
    for item in response.json().get("organic", [])[:8]:
        results.append(
            {
                "title": item.get("title", ""),
                "snippet": item.get("snippet", ""),
                "url": item.get("link", ""),
            }
        )

    return query, results


def extract_company_info(config, company_name, domain, search_results):
    system_prompt = """
You extract company enrichment data from provided search results.

Rules:
- Use only the supplied search results.
- Do not use prior knowledge.
- Do not fabricate data.
- Prefer official company websites.
- Prefer official LinkedIn company pages.
- Prefer CEO over Founder.
- If CEO is unavailable, return Founder.
- If a field cannot be determined confidently, return an empty string for that field.
- Return valid JSON only.
- Do not include explanations, markdown, or extra text.

Return exactly this JSON shape:
{
  "company_name": "",
  "linkedin_url": "",
  "ceo_or_founder": ""
}
""".strip()

    user_prompt = json.dumps(
        {
            "input_company_name": company_name,
            "input_company_domain": domain,
            "search_results": search_results,
        },
        indent=2,
    )

    response = requests.post(
        "https://openrouter.ai/api/v1/chat/completions",
        headers={
            "Authorization": f"Bearer {config['openrouter_api_key']}",
            "Content-Type": "application/json",
        },
        json={
            "model": config["openrouter_model"],
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
            "temperature": 0,
            "max_tokens": 500,
            "response_format": {"type": "json_object"},
        },
        timeout=60,
    )
    response.raise_for_status()

    content = response.json()["choices"][0]["message"]["content"].strip()
    if content.startswith("```"):
        content = content.replace("```json", "").replace("```", "").strip()

    data = json.loads(content)
    return {
        OUTPUT_COMPANY_NAME: str(data.get(OUTPUT_COMPANY_NAME, "") or "").strip(),
        OUTPUT_LINKEDIN_URL: str(data.get(OUTPUT_LINKEDIN_URL, "") or "").strip(),
        OUTPUT_CEO_OR_FOUNDER: str(data.get(OUTPUT_CEO_OR_FOUNDER, "") or "").strip(),
    }


def main():
    config = load_config()
    worksheet = open_sheet(config)
    values = worksheet.get_all_values()

    if not values:
        raise RuntimeError("The worksheet is empty.")

    headers = ensure_output_columns(worksheet, values[0])

    if INPUT_COMPANY_NAME not in headers:
        raise RuntimeError(f"Missing required column: {INPUT_COMPANY_NAME}")
    if INPUT_COMPANY_DOMAIN not in headers:
        raise RuntimeError(f"Missing required column: {INPUT_COMPANY_DOMAIN}")

    name_column = headers.index(INPUT_COMPANY_NAME)
    domain_column = headers.index(INPUT_COMPANY_DOMAIN)
    company_output_column = headers.index(OUTPUT_COMPANY_NAME)
    linkedin_output_column = headers.index(OUTPUT_LINKEDIN_URL)
    ceo_output_column = headers.index(OUTPUT_CEO_OR_FOUNDER)

    data_rows = values[1:]

    for row_number, row in tqdm(list(enumerate(data_rows, start=2)), desc="Enriching companies"):
        company_name = row[name_column].strip() if len(row) > name_column else ""
        domain = row[domain_column].strip() if len(row) > domain_column else ""
        existing_company = row[company_output_column].strip() if len(row) > company_output_column else ""
        existing_linkedin = row[linkedin_output_column].strip() if len(row) > linkedin_output_column else ""
        existing_ceo = row[ceo_output_column].strip() if len(row) > ceo_output_column else ""

        if existing_company and existing_linkedin and existing_ceo:
            continue

        if not domain:
            print(f"Row {row_number}: missing domain, skipped")
            continue

        print(f"Row {row_number}: processing {company_name or domain}")

        try:
            query, search_results = search_company(config, company_name, domain)
            if not search_results:
                print(f"Row {row_number}: no Serper results for query: {query}")
                continue

            result = extract_company_info(config, company_name, domain, search_results)
            cells = [
                Cell(row_number, company_output_column + 1, result[OUTPUT_COMPANY_NAME]),
                Cell(row_number, linkedin_output_column + 1, result[OUTPUT_LINKEDIN_URL]),
                Cell(row_number, ceo_output_column + 1, result[OUTPUT_CEO_OR_FOUNDER]),
            ]
            worksheet.update_cells(cells)
            print(f"Row {row_number}: success")
        except requests.HTTPError as error:
            response_text = error.response.text[:300] if error.response is not None else ""
            print(f"Row {row_number}: HTTP error: {error} {response_text}")
        except (KeyError, ValueError, json.JSONDecodeError) as error:
            print(f"Row {row_number}: LLM response error: {error}")
        except Exception as error:
            print(f"Row {row_number}: failed: {error}")


if __name__ == "__main__":
    main()
