"""Trusted numerical reference; all amounts are USD millions except per-share values."""
from datetime import date


def calculate(p):
    tax = p['tax']
    stub = (date.fromisoformat(p['fiscal_end']) - date.fromisoformat(p['valuation_date'])).days / 365
    de = p['debt'] / (p['shares'] * p['price'])
    beta = p['beta'] * (1 + (1 - tax) * de)
    wacc = p.get('wacc', (p['rf'] + beta * p['erp'] + de * p['kd'] * (1 - tax)) / (1 + de))
    abl, ais = p['abl'], p['ais']
    nwc = (abl + ais + p['eliminations']) * p['nwc_rate']
    forecasts = []
    for n in range(6):
        abl *= 1 + p['abl_growth'] + n * p['abl_fade']
        ais *= 1 + p['ais_growth'] + n * p['ais_fade']
        revenue = abl + ais  # Forecast eliminations are zero by exercise convention.
        ebit = revenue * (p['margin'] + n * p['margin_step'])
        da, capex = revenue * p['da_rate'], revenue * p['capex_rate']
        next_nwc = revenue * p['nwc_rate']
        nopat = ebit * (1 - tax)
        fcf = nopat + da - capex - (next_nwc - nwc)
        forecasts.append(dict(revenue=revenue, ebit=ebit, da=da, capex=capex,
                              nwc=next_nwc, delta_nwc=next_nwc-nwc, nopat=nopat, fcf=fcf))
        nwc = next_nwc
    pv = forecasts[0]['fcf'] * stub / (1 + wacc) ** (stub / 2)
    pv += sum(forecasts[n]['fcf'] / (1 + wacc) ** (stub + n - .5) for n in range(1, 6))
    terminal = forecasts[-1]['fcf'] * (1 + p['g']) / (wacc - p['g'])
    gg = (pv + terminal / (1 + wacc) ** (stub + 4.5) - p['debt'] + p['cash']) / p['shares']
    exit_tv = (forecasts[-1]['ebit'] + forecasts[-1]['da']) * p['multiple']
    exit_price = (pv + exit_tv / (1 + wacc) ** (stub + 5) - p['debt'] + p['cash']) / p['shares']
    return dict(base_revenue=p['abl']+p['ais']+p['eliminations'],
                base_ebit=p['ebit'], base_capex=p['capex'],
                base_nwc=(p['abl']+p['ais']+p['eliminations'])*p['nwc_rate'],
                stub=stub, wacc=wacc, gg_price=gg, exit_price=exit_price, forecasts=forecasts)
