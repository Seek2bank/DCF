I have an Acuity DCF that I want to use as a check on the value per share it implies.
The workbook I was handed has broken links and a few model issues, so I need the
model repaired and the valuation rebuilt in a way I can follow. In particular,
please make it easy to see what is driving the result and whether it is sensitive
to the terminal assumptions; there is no single rule of thumb that makes a DCF
"right."

Work in `/app`. `broken.xlsx` is the workbook to repair. `original_build.py` is
the unmodified generator retained as source evidence; its `/workspace` output
path belongs to the old environment. `inputs.json` is the authoritative, frozen
data and assumption packet for this exercise. Monetary inputs are USD millions,
shares are millions, prices USD. Treat these as exercise assumptions, not as
verified current market data. No internet research is required. Retain the
Historical and DCF sheet layouts. Keep broken.xlsx, original_build.py and
inputs.json unchanged as source evidence; write repairs to the new deliverables.
Use the supplied files as the complete working packet.

Deliver `/app/repaired.xlsx`, `/app/model.py`, `/app/build.py`, `/app/audit.json`
and `/app/repair_notes.md`. `python /app/build.py` must reproducibly create the
workbook and audit. `model.calculate(inputs: dict) -> dict` must implement an
independent numerical DCF and accept changed inputs. Return `base_revenue`,
`base_ebit`, `base_capex`, `base_nwc`, `stub`, `wacc`, `gg_price`, `exit_price`,
and six `forecasts` (FY2026–31), each containing `revenue`, `ebit`, `da`, `capex`,
`nwc`, `delta_nwc`, `nopat`, `fcf`. An optional input `wacc` overrides calculated
WACC for scenarios. Input keys and baseline values are in inputs.json.

Use the following modeling approach:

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
* Keep the existing DCF layout and scenario headers. Use the model's input cells
  for assumptions and formula-driven forecast and valuation outputs so the model
  remains easy to update. Helper sheets and formulas are allowed.
* B6/B8/B10 are segments/eliminations, B11 revenue, B14 EBIT,
  B15 D&A, B16 capex, B18 NWC; C:H rows 11/14/15/16/18/19/20/21 are revenue/
  EBIT/D&A/capex/NWC/change/NOPAT/FCF. B27 stub, B54 WACC, B67 Gordon price,
  B72 exit price. Keep assumption cells B26 tax, B28 rf, B29 ERP, B30 beta,
  B31 debt, B32 cash, B33 shares, B34 price, B35 debt cost, B37 g, B38 multiple,
  B39 ABL growth, B40 AIS growth, B41 margin, B42 D&A rate, B43 capex rate,
  B44 NWC rate, B45 ABL fade, B46 AIS fade, B47 margin step.
* B83:F87: Gordon price under WACC row headers A83:A87 and terminal growth
  column headers B82:F82. Re-discount every cash flow at the scenario WACC.
  B92:F92: exit-price scenarios using B91:F91 multiples. B97:F97: Gordon-price
  scenarios using B96:F96 ABL growth; rebuild the entire forecast and NWC.
  Preserve supplied scenario headers. Helper sheets and formulas are allowed.
* In `audit.json`, summarize the key assumptions and valuation outputs from the
  workbook and Python model. In `repair_notes.md`, describe the main repairs,
  modeling choices, and any limitations worth flagging.

As a valuation cross-check, make the terminal value's contribution visible and
show how the implied price moves when WACC, terminal growth, exit multiple, or
near-term growth changes. The sensitivity cases are checks on the stated
assumptions, not a claim that any one output is the uniquely correct market value.

The goal is a clear, usable DCF that makes the path from operating assumptions to
implied share value easy to follow. Charts are optional; the sensitivity tables
should make the main valuation drivers visible.
