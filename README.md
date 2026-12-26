# SEC 13F Holdings & Insider Trades Scraper (Form 4)

Turn SEC EDGAR filings into clean, citable JSON rows. Two jobs in one tool:

- **holdings13f**: every position in the latest 13F-HR filing(s) of an institutional investment manager (issuer, CUSIP, value, shares, put/call, voting authority).
- **insiderTrades**: every transaction in the latest Form 4 filing(s) of a company (insider name and role, transaction date, code and meaning, shares, price, total value, holdings after).

Every row carries the accession number and a link to the original filing folder on sec.gov, so each number can be checked at the source.

You can look filings up by **CIK**, or paste raw filing **XML** to parse it offline without any network call.

## Input example

```json
{"mode": "holdings13f", "cik": "1067983", "maxFilings": 1, "maxRows": 1000}
```

| Field | Description |
|---|---|
| mode | `holdings13f` or `insiderTrades` (required) |
| cik | SEC CIK, 1 to 10 digits, optional `CIK` prefix. For 13F use the manager CIK; for Form 4 use the company (issuer) CIK |
| xml | Optional raw 13F information table XML or Form 4 XML (max 20 million characters). If given, nothing is fetched |
| maxFilings | Most recent filings to read, 1 to 10 (default 1) |
| maxRows | Maximum output rows, 1 to 5000 (default 1000) |
| userAgent | Optional User-Agent for SEC, 8 to 200 characters. SEC asks for a contact email in it |

## Output example (13F)

```json
{"status": "ok", "message": null, "cik": "1067983", "accessionNumber": "0000000000-24-000000", "form": "13F-HR", "filingDate": "2024-05-15", "reportDate": "2024-03-31", "filingUrl": "https://www.sec.gov/Archives/edgar/data/1067983/000000000024000000/", "nameOfIssuer": "EXAMPLE CORP", "titleOfClass": "COM", "cusip": "123456109", "figi": null, "valueReported": 1000000, "shares": 5000, "sharesType": "SH", "putCall": null, "investmentDiscretion": "SOLE", "votingSole": 5000, "votingShared": 0, "votingNone": 0}
```

## Output example (Form 4)

```json
{"status": "ok", "issuerName": "Example Corp", "issuerSymbol": "EXMP", "ownerName": "Doe Jane", "ownerIsOfficer": true, "ownerTitle": "Chief Executive Officer", "isDerivative": false, "transactionDate": "2024-05-01", "transactionCode": "S", "transactionCodeMeaning": "Open-market sale", "shares": 1000, "pricePerShare": 150.5, "transactionValueUsd": 150500, "sharesOwnedAfter": 50000}
```

### Status values

`ok`, `not_found` (unknown CIK or no matching filing), `no_transactions` (Form 4 without transaction rows), `fetch_failed` (SEC did not return the document; the tool stops instead of retrying), `parse_failed` (XML could not be read). Invalid input is rejected with a clear error message.

## Pricing

**US$0.03 per lookup** (one run, up to 10 filings and 5000 rows).

## Limits

- Only the most recent filings listed in the SEC submissions feed are searched (roughly the last 1000 filings or about a year of history). Older filings are not reached.
- 13F-HR only (amendments 13F-HR/A are not included) and Form 4 only (not 4/A).
- 13F holdings are reported up to 45 days after quarter end. `valueReported` is the value exactly as filed: US dollars for periods from 2023 onward, thousands of dollars for earlier periods.
- Form 4 rows include non-derivative and derivative transactions (`isDerivative`). Footnotes are not included.
- Requests are paced and never retried after an SEC error, to respect SEC fair-access rules.
- Data is for information only and is not investment advice.

## For AI agents (MCP)

This Actor works as an MCP tool through Apify's MCP server. Every row has a `status` field, so "nothing found" (`not_found`) is distinct from a failure (`fetch_failed`). One call does the complete job and costs US$0.03.

Copy-paste input:

```json
{"mode": "insiderTrades", "cik": "320193", "maxFilings": 3}
```

Cite results with the `accessionNumber` and `filingUrl` fields.

## Credits

Data comes from SEC EDGAR (sec.gov), a US government source in the public domain. There is no single upstream project; this Actor uses `requests` (Apache-2.0) and `defusedxml` (Python Software Foundation License) as libraries. Not affiliated with or endorsed by the U.S. Securities and Exchange Commission.


---
**Hosted version:** [Apify Store](https://apify.com/chun_yung_lo/sec-13f-insider-trades) · **Docs:** [https://chunyunglo.github.io/afw-tools/sec-13f-insider-trades/](https://chunyunglo.github.io/afw-tools/sec-13f-insider-trades/)
