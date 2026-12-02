# Acuity Inc. (AYI) DCF Model

## Deliverable
`AYI_DCF.xlsx` contains a linked DCF model with:
- FY2023–FY2025 reported segment and consolidated history from SEC 10-Ks;
- FY2026E–FY2031E segment forecast (ABL and AIS), with explicit revenue, margin, D&A, capex and working-capital drivers;
- February 28, 2026 valuation date, six-month stub, and standard versus mid-year discount timeline;
- CAPM / Hamada beta re-levering / WACC build-up;
- Gordon Growth and Exit EV/EBITDA terminal values;
- WACC versus terminal growth, exit multiple, and ABL near-term growth sensitivities, all expressed as implied share price.

## Source and evidence files
Downloaded evidence is retained in `/workspace/filings/`, `companyfacts.json`, `sec_submissions.json`, `treasury.xml`, `treasury2026.html`, and Damodaran HTML files. Primary sources are listed on the `Sources & Notes` worksheet.

Historical segment data was taken from the FY2025 10-K Note 9 (which presents FY2023–FY2025). FY2025 reported revenue is $4,345.6mm, including ABL $3,612.2mm, AIS $764.3mm and eliminations of $30.9mm; reported operating income is $563.9mm; D&A is $133.1mm; capex is $68.4mm. These values tie to the SEC filing.

## Key accounting treatment
- **Operating leases / ASC 842:** lease expense remains in operating expense; the model does not add back lease expense or capitalize the lease liability in enterprise value. This avoids double counting operating lease economics in EBIT and FCF.
- **Stock-based compensation:** retained in operating expense; historical CFO includes the non-cash add-back, but the forecast does not add it back separately because it is recurring compensation and dilution is reflected in diluted shares.
- **Acquisition-related intangible amortization:** included in D&A and added back as a non-cash amount in the FCF bridge, consistently with the cash flow statement treatment. No EBIT normalization is made.
- **Non-recurring items:** FY2023 special charges of $26.9mm (impairment $18.3mm, severance $7.7mm, other $0.9mm) and FY2025 special charges of $29.7mm (impairment $16.7mm, severance $7.2mm, other $5.8mm) are disclosed in the historical tab and excluded from forecast EBIT assumptions; historical reported numbers remain unadjusted to preserve filing tie-out.

## Important assumptions and limitations
- All yellow cells are isolated inputs, with comments giving rationale and source. Forecast drivers are deliberately conservative / explicit: ABL stabilization, AIS growth fade after the QSC acquisition, modest margin expansion, D&A and capex near FY2025 ratios, and NWC as a revenue proxy.
- The 10-year Treasury observation for February 28, 2026 is unavailable as a trading date (Saturday) in the retrieved permitted Treasury feed. The model uses a clearly flagged 4.0% assumption and says so in the input comment.
- Damodaran US ERP (4.69%, January 2026) and Electrical Equipment unlevered beta (1.15, January 2026) are entered as clearly flagged reference assumptions.
- A permitted primary-source closing share price for February 28, 2026 was not available. The $330 current share price is a clearly flagged placeholder input and must be replaced before relying on upside/downside. The model does not present it as verified market data.
- Fully diluted shares are an explicit 38.4mm assumption because the filing's weighted-average diluted shares are not the same as a point-in-time fully diluted count.
- Exit multiple is an illustrative 15.0x benchmark assumption; no look-ahead trading or peer dataset was used. Gordon Growth is the primary method because Acuity has recurring product/service revenue and an explicit reinvestment forecast; exit multiple is a cross-check.
- Gordon terminal value is discounted at the FY2031 mid-year period because normalized FCF is generated during the terminal year. Exit terminal value is discounted at the year-end period because the multiple represents a year-end market convention; this is why the exponents differ.

## Formula calculation note
The workbook contains Excel formulas and linked sensitivities. `openpyxl` writes formulas but does not calculate them, and this environment has no spreadsheet calculation engine. Therefore no claim is made that Excel formulas were recalculated in-container. Validate/recalculate in Excel or another compatible spreadsheet engine before use.
