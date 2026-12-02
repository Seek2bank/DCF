Repair and validate the Acuity DCF model left by a previous analyst.

Work in `/app`. `broken.xlsx` is the actual flawed submission from an earlier
FrontierFinance DCF run. `original_build.py` is its unmodified generator, retained
as evidence; its `/workspace` output path belongs to the old environment.
`inputs.json` is the authoritative, frozen data and assumption packet for this
exercise. Monetary inputs are USD millions, shares are millions, prices USD.
These are exercise assumptions, not a claim that placeholder market data was verified.
No internet research is required. Retain the Historical and DCF sheet layouts.
Keep broken.xlsx, original_build.py and inputs.json unchanged as source evidence;
write repairs to the new deliverables. The verifier may rebuild in a clean copy.

Deliver `/app/repaired.xlsx`, `/app/model.py`, `/app/build.py`, `/app/audit.json`
and `/app/repair_notes.md`. `python /app/build.py` must reproducibly create the
workbook and audit. `model.calculate(inputs: dict) -> dict` must implement an
independent numerical DCF and accept changed inputs. Return `base_revenue`,
`base_ebit`, `base_capex`, `base_nwc`, `stub`, `wacc`, `gg_price`, `exit_price`,
and six `forecasts` (FY2026–31), each containing `revenue`, `ebit`, `da`, `capex`,
`nwc`, `delta_nwc`, `nopat`, `fcf`. An optional input `wacc` overrides calculated
WACC for scenarios. Input keys and baseline values are in inputs.json.

Financial conventions and acceptance contract:

* Historical B/C/D are FY2023/24/25. The DCF B column must use FY2025,
  including ABL, AIS, eliminations, reported EBIT, D&A and actual capex.
  Base total revenue sums both segments and eliminations. Base operating NWC
  equals total revenue times the NWC assumption; no acquisition balance is added.
* Project FY2026–31 in C:H. Grow ABL and AIS separately from FY2025 using
  near-term growth plus year-index times fade; forecast eliminations are zero.
  EBIT margin increases by the annual margin step. D&A, capex and NWC are their
  respective percentages of revenue. NOPAT = EBIT*(1-tax); FCF = NOPAT+D&A-capex-
  change in NWC. Tax and stub fraction are separate assumptions.
* Stub fraction is actual days between valuation_date and fiscal_end / 365.
  FY2026 stub cash flow is full-year FCF times stub, discounted at stub/2.
  FY2027–31 discount periods are stub+0.5 through stub+4.5.
* Market D/E = debt/(price*shares). Relever beta using (1-tax)*D/E; CAPM cost
  of equity = rf+levered_beta*erp. Weight equity and after-tax debt by market
  capital. Gordon terminal FCF = FY2031 FCF*(1+g), divide by WACC-g and discount
  at stub+4.5 (the exercise's mid-year convention). Exit TV = FY2031 (EBIT+D&A)
  times multiple, discounted at stub+5. Bridge EV with cash minus debt, then
  divide by diluted shares.
* Keep canonical cells: B6/B8/B10 segments/eliminations, B11 revenue, B14 EBIT,
  B15 D&A, B16 capex, B18 NWC; C:H rows 11/14/15/16/18/19/20/21 are revenue/
  EBIT/D&A/capex/NWC/change/NOPAT/FCF. B27 stub, B54 WACC, B67 Gordon price,
  B72 exit price. Keep assumption cells B26 tax, B28 rf, B29 ERP, B30 beta,
  B31 debt, B32 cash, B33 shares, B34 price, B35 debt cost, B37 g, B38 multiple,
  B39 ABL growth, B40 AIS growth, B41 margin, B42 D&A rate, B43 capex rate,
  B44 NWC rate, B45 ABL fade, B46 AIS fade, B47 margin step. Use live formulas
  in forecast and valuation cells; scenarios must respond to changed inputs.
* B83:F87: Gordon price under WACC row headers A83:A87 and terminal growth
  column headers B82:F82. Re-discount every cash flow at the scenario WACC.
  B92:F92: exit-price scenarios using B91:F91 multiples. B97:F97: Gordon-price
  scenarios using B96:F96 ABL growth; rebuild the entire forecast and NWC.
  Preserve supplied scenario headers. Helper sheets and formulas are allowed.
* Recalculate the actual saved workbook with LibreOffice, then compare its
  B67/B72/B54/B27 with the independent Python model. audit.json must contain
  `python` and `excel` objects, each with `gg_price`, `exit_price`, `wacc`, `stub`,
  plus `max_abs_error` across those four pairs. Save recalculated Excel with
  numeric caches. Error tolerance: 1e-6 relative or 1e-7 absolute.
  Explain the observed errors, repaired references, and actual validation in notes.

Verification has three independent parts: final artifact correctness and quality,
workspace/runtime health and reproducibility, and observable behavior using a
rewardkit agentic judge with evidence citations. Financial checks include the
baseline, changed taxes/history/growth, all sensitivities and saved Excel results.
Keep an honest record of executed checks and remaining limitations. Charts are
not required by this repair task. This is a derived exercise, not the official
FrontierFinance rubric or score.
