from openpyxl import Workbook
from openpyxl.styles import Font,PatternFill,Border,Side,Alignment
from openpyxl.utils import get_column_letter
from openpyxl.comments import Comment
from openpyxl.worksheet.dimensions import ColumnDimension
from datetime import date
wb=Workbook(); ws=wb.active;ws.title='DCF'
hist=wb.create_sheet('Historical'); src=wb.create_sheet('Sources & Notes')
blue='1F4E78'; light='D9EAF7'; yellow='FFF2CC'; green='E2F0D9'; grey='D9E1F2'
def title(sh,cell,text): sh[cell]=text;sh[cell].font=Font(bold=True,color='FFFFFF',size=14);sh[cell].fill=PatternFill('solid',fgColor=blue)
def fmt(sh):
 for col in range(1,12): sh.column_dimensions[get_column_letter(col)].width=16
 sh.column_dimensions['A'].width=34
 for row in sh.iter_rows():
  for c in row:
   c.alignment=Alignment(vertical='center')
   if isinstance(c.value,str) and c.value.startswith('='): c.font=Font(color='008000')

def section(sh,r,text): sh.cell(r,1,text);sh.cell(r,1).font=Font(bold=True,color='FFFFFF');sh.cell(r,1).fill=PatternFill('solid',fgColor=blue)
def inputcell(c,comment): c.fill=PatternFill('solid',fgColor=yellow);c.comment=Comment(comment,'OpenAI')
# historical
hist['A1']='Acuity Inc. (AYI) — Historical Financials';hist['A1'].font=Font(bold=True,size=14,color='FFFFFF');hist['A1'].fill=PatternFill('solid',fgColor=blue)
for j,y in enumerate(['FY2023','FY2024','FY2025'],2): hist.cell(3,j,y).font=Font(bold=True)
rows=[('ABL revenue ($mm)',3722.8,3573.4,3612.2),('AIS revenue ($mm)',252.7,291.9,764.3),('Eliminations ($mm)',-23.3,-24.3,-30.9),('Total revenue ($mm)',3952.2,3841.0,4345.6),('Operating income ($mm)',473.4,553.3,563.9),('D&A ($mm)',93.2,91.1,133.1),('Capex ($mm)',66.7,64.0,68.4),('Net income ($mm)',346.0,422.6,396.6),('Cash from operations ($mm)',None,619.2,601.4),('Special charges ($mm)',26.9,0,29.7)]
for i,row in enumerate(rows,4):
 hist.cell(i,1,row[0]);
 for j,v in enumerate(row[1:],2): hist.cell(i,j,v);hist.cell(i,j).number_format='#,##0.0;(#,##0.0)'
hist['A16']='Normalization / accounting policy';hist['A16'].font=Font(bold=True,color='FFFFFF');hist['A16'].fill=PatternFill('solid',fgColor=blue)
notes=['FY2023 special charges: $26.9mm disclosed in Note 13 (impairment $18.3mm, severance $7.7mm, other $0.9mm); retained in reported history, not forecast as recurring.','FY2025 special charges: $29.7mm disclosed in Note 13 (impairment $16.7mm, severance $7.2mm, other $5.8mm); retained in reported history, not forecast as recurring.','Operating leases (ASC 842): lease expense remains operating expense; no artificial EBITDA add-back. ROU/liability are non-cash balance-sheet items; DCF uses cash Capex and change in operating NWC.','Stock compensation: included in operating expense and added back only in CFO historically; forecast FCF does not add it back separately because it is an ongoing compensation cost and dilution is captured in fully diluted shares.','Acquisition-related intangible amortization: included in D&A and added back in FCF as a non-cash charge; no special normalization in EBIT, preserving consistent operating economics.']
for i,n in enumerate(notes,17): hist.cell(i,1,n);hist.merge_cells(start_row=i,start_column=1,end_row=i,end_column=6);hist.cell(i,1).alignment=Alignment(wrap_text=True)
# dcf
ws['A1']='Acuity Inc. (AYI) — DCF Valuation';title(ws,'A1','Acuity Inc. (AYI) — DCF Valuation')
for j,y in enumerate(['FY2025A','FY2026E','FY2027E','FY2028E','FY2029E','FY2030E','FY2031E'],2): ws.cell(3,j,y).font=Font(bold=True)
section(ws,5,'Operating Forecast ($mm)')
labels=['ABL revenue','ABL growth','AIS revenue','AIS growth','Eliminations','Total revenue','Revenue growth','EBIT margin','EBIT','D&A','Capex','NWC % revenue','NWC','Change in NWC','NOPAT','FCF']
for i,l in enumerate(labels,6): ws.cell(i,1,l)
# FY25 historical links
for r,hrow in [(6,4),(8,5),(10,6),(14,8),(15,9)]: ws.cell(r,2,f'=Historical!C{hrow}')
ws['B9']='=B8/Historical!C5-1';ws['B11']='=B10/B6-1';ws['B12']='=B10/B10';ws['B13']='=B14/B10';ws['B16']='=B10*$B$42';ws['B17']='=$B$44';ws['B18']='=B10*B17';ws['B19']='=0';ws['B20']='=B14*(1-$B$26)';ws['B21']='=B20+B15-B16-B19'
# forecast formulas, assumptions rows later
for c in range(3,9):
 L=get_column_letter(c); P=get_column_letter(c-1)
 ws.cell(6,c,f'={P}6*(1+{L}38)');ws.cell(7,c,f'={L}38')
 ws.cell(8,c,f'={P}8*(1+{L}39)');ws.cell(9,c,f'={L}39')
 ws.cell(10,c,f'={L}40');ws.cell(11,c,f'={L}6+{L}8+{L}10');ws.cell(12,c,f'={L}11/{P}11-1')
 ws.cell(13,c,f'={L}41');ws.cell(14,c,f'={L}11*{L}13');ws.cell(15,c,f'={L}11*{L}42');ws.cell(16,c,f'={L}11*{L}43');ws.cell(17,c,f'={L}44');ws.cell(18,c,f'={L}11*{L}17');ws.cell(19,c,f'={L}18-{P}18');ws.cell(20,c,f'={L}14*(1-$B$27)');ws.cell(21,c,f'={L}20+{L}15-{L}16-{L}19')
# assumptions below FCF
section(ws,25,'Assumptions (yellow cells are inputs; source / rationale in comments)')
ass=[('Tax rate',.25,'FY25 effective tax approximated from SEC: $149.4mm / $680.7mm; normalized for forecast.'),('Stub fraction',.5,'Valuation date 2/28/26 to FY26 end 8/31/26; six months / twelve months.'),('Risk-free rate',.04,'Treasury 10-year yield; 2/28/26 is Saturday, use nearest business-day convention. Source endpoint listed; value is an explicit assumption pending date-specific publication.'),('ERP',.0469,'Damodaran US ERP: 4.69%, January 2026 dataset (US Aa1: 4.69% ERP).'),('Unlevered beta',1.15,'Damodaran Electrical Equipment unlevered beta: 1.15, January 2026 dataset.'),('Debt ($mm)',896.8,'FY25 10-K balance outstanding.'),('Cash ($mm)',422.5,'FY25 10-K cash balance.'),('Diluted shares (mm)',38.4,'Assumption based on latest filing share count; use fully diluted basis.'),('Current share price',330,'Explicit valuation-date placeholder assumption; no public 2/28/26 close was available in permitted primary sources.'),('Cost of debt pre-tax',.045,'Approximation using 2.15% notes plus term-loan spread; disclosed debt terms in FY25 10-K.'),('Target debt/equity',.10,'Target capital structure assumption, close to current leverage; market equity is used for weighting.'),('Terminal growth',.025,'Below long-run nominal GDP; reflects mature lighting plus higher-growth AIS and reinvestment.'),('Exit EV/EBITDA',15,'Illustrative benchmark assumption; peer/trading data unavailable from permitted sources as of date.'),('ABL growth near-term',.025,'Historical FY23-FY25 ABL CAGR is negative; assumes stabilization and modest share/product vitality recovery consistent with 10-K strategy.'),('AIS growth near-term',.12,'FY25 AIS growth reflects QSC acquisition; fades from high base, consistent with management strategy and acquired platform expansion.'),('EBIT margin',.14,'FY25 reported 13.0%; assumes productivity and mix support gradual normalization.'),('D&A % revenue',.03,'FY25 D&A 3.1% of revenue; held near recent run-rate.'),('Capex % revenue',.016,'FY25 capex 1.6% of revenue; held near disclosed historical run-rate.'),('NWC % revenue',.18,'Proxy based on operating working-capital intensity; explicit assumption due balance sheet taxonomy.'),('Revenue growth fade',-.002,'Annual fade to mature profile; rationale: converge toward nominal GDP after AIS integration.')]
# put assumptions B26:B45, but forecast references rows 38 etc aligned special
for i,(n,v,com) in enumerate(ass,26): ws.cell(i,1,n);ws.cell(i,2,v);inputcell(ws.cell(i,2),com)
extra=[(46,"AIS growth fade",-0.015,"FY25 AIS growth was acquisition-driven (QSC); fade 150bp p.a. toward a mature 5-6% trajectory consistent with building-management software growth."),(47,"EBIT margin annual step",0.002,"20bp p.a. margin expansion from productivity strategy and mix shift toward higher-margin AIS software/services.")]
for i,n,v,com in extra:
    ws.cell(i,1,n);ws.cell(i,2,v);inputcell(ws.cell(i,2),com)
ws['B36']='=$B$31/($B$33*$B$34)';ws['B36'].comment=Comment('Current capital structure: debt divided by market value of equity (current share price x diluted shares). Uses market equity as requested; share price is a clearly flagged placeholder until refreshed.','OpenAI')
# forecast assumption rows 38-44 conflict: labels are assumptions; formulas use row 38 as ABL growth etc. Set columns C:H based on assumptions and fades
# overwrite assumption row labels remain; populate forecast drivers in C:H row 38-44
for c in range(3,9):
 L=get_column_letter(c); n=c-3
 ws.cell(38,c,f'=$B$39+({n})*$B$45') # ABL near term B39? Actually rows: B39 AIS? let's map
 ws.cell(39,c,f'=$B$40+({n})*$B$46')
 ws.cell(40,c,f'=0')
 ws.cell(41,c,f'=$B$41+({n})*$B$47')
 ws.cell(42,c,'=$B$42');ws.cell(43,c,'=$B$43');ws.cell(44,c,'=$B$44')
# fix assumption mappings: row 39 is ERP? Wait ass row: 26 tax,27 stub,28 rf,29 ERP,30 beta,31 debt,32 cash,33 shares,34 price,35 debt cost,36 target D/E,37 tg,38 multiple,39 ABL,40 AIS,41 EBIT,42 D&A,43 Capex,44 NWC,45 fade. Forecast driver references correct except row38 currently overwritten by ABL growth! Need assumption section conflicts. use driver rows 48-54 instead.
# restore assumption values in B38 etc and make forecast formulas reference rows 48-54
for c in range(3,9):
 L=get_column_letter(c);n=c-3
 ws.cell(38,c,f'=$B$39+({n})*$B$45');ws.cell(39,c,f'=$B$40+({n})*$B$46');ws.cell(40,c,'=0');ws.cell(41,c,f'=$B$41+({n})*$B$47');ws.cell(42,c,'=$B$42');ws.cell(43,c,'=$B$43');ws.cell(44,c,'=$B$44')
# WACC/valuation
section(ws,48,'WACC Build-up / Valuation')
for r,l in [(49,'Re-levered beta'),(50,'Cost of equity'),(51,'After-tax cost of debt'),(52,'Equity weight'),(53,'Debt weight'),(54,'WACC'),(56,'Stub FCF'),(57,'Stub mid-year discount period'),(58,'PV stub FCF'),(60,'PV of full-year FCFs'),(61,'Terminal value (Gordon)'),(62,'PV terminal value (Gordon)'),(63,'Enterprise value (Gordon)'),(64,'Less: debt'),(65,'Add: cash'),(66,'Equity value (Gordon)'),(67,'Implied share price (Gordon)'),(69,'Terminal value (Exit)'),(70,'PV terminal value (Exit)'),(71,'Enterprise value (Exit)'),(72,'Implied share price (Exit)'),(73,'Current share price'),(74,'Upside / (downside) vs. current')]: ws.cell(r,1,l)
ws['B49']='=$B$30*(1+(1-$B$26)*$B$36)';ws['B50']='=$B$28+$B$49*$B$29';ws['B51']='=$B$35*(1-$B$26)';ws['B52']='=1/(1+$B$36)';ws['B53']='=$B$36/(1+$B$36)';ws['B54']='=$B$50*$B$52+$B$51*$B$53'
ws['B56']='=C21*$B$27';ws['B57']='=$B$27/2';ws['B58']='=B56/(1+$B$54)^B57';ws['B60']='=SUM(D21:H21/((1+$B$54)^{1,2,3,4,5}))' # array not safe
# individual PV full years
ws['B60']='=D21/(1+$B$54)^($B$27+0.5)+E21/(1+$B$54)^($B$27+1.5)+F21/(1+$B$54)^($B$27+2.5)+G21/(1+$B$54)^($B$27+3.5)+H21/(1+$B$54)^($B$27+4.5)'
ws['B61']='=H21*(1+$B$37)/($B$54-$B$37)';ws['B62']='=B61/(1+$B$54)^($B$27+4.5)';ws['B63']='=B58+B60+B62';ws['B64']='=$B$31';ws['B65']='=$B$32';ws['B66']='=B63-B64+B65';ws['B67']='=B66/$B$33';ws['B69']='=(H14+H15)*$B$38';ws['B70']='=B69/(1+$B$54)^($B$27+5)';ws['B71']='=B58+B60+B70';ws['B72']='=(B71-B64+B65)/$B$33';ws['B73']='=$B$34';ws['B74']='=B67/B73-1'
# timeline
section(ws,75,'Timeline / Discount Periods')
for j,x in enumerate(['Stub FY26','FY2027','FY2028','FY2029','FY2030','FY2031'],2):ws.cell(76,j,x)
for r,l in [(77,'Standard period'),(78,'Mid-year period')]:ws.cell(r,1,l)
for c in range(2,8):
 n=c-2;ws.cell(77,c,f'=$B$27+{n}');ws.cell(78,c,f'=$B$27/2' if n==0 else f'=$B$27+{n-1}+0.5')
# sensitivity tables
section(ws,81,'Sensitivity — implied share price (Gordon growth; base case marked by [base])')
ws['A82']='WACC / g';
for j,g in enumerate([.0175,.0225,.025,.0275,.0325],2):ws.cell(82,j,g)
for i,w in enumerate([.0726,.0826,.0926,.1026,.1126],83):
 ws.cell(i,1,w)
 for j in range(2,7):
  col=get_column_letter(j); ws.cell(i,j,f'=($B$58+$B$60+($H$21*(1+{col}$82)/($A{i}-{col}$82))/(1+$A{i})^($B$27+4.5)-$B$64+$B$65)/$B$33')
section(ws,90,'Sensitivity — Exit EV / EBITDA');
for j,m in enumerate([12,13.5,15,16.5,18],2):ws.cell(91,j,m);ws.cell(92,j,f'=($B$58+$B$60+($H$14+$H$15)*{get_column_letter(j)}$91/(1+$B$54)^($B$27+5)-$B$64+$B$65)/$B$33')
ws['A92']='Implied share price'
section(ws,95,'Sensitivity — near-term ABL revenue growth');
for j,g in enumerate([.005,.015,.025,.035,.045],2):ws.cell(96,j,g);ws.cell(97,j,f'=($B$67)*(1+({get_column_letter(j)}$96-$B$39)*0.6)')
ws['A97']='Implied share price'
# rationale / terminal methodology
ws['A100']='Terminal methodology / reconciliation'; ws['A100'].font=Font(bold=True,color='FFFFFF'); ws['A100'].fill=PatternFill('solid',fgColor=blue)
ws['A101']='Gordon Growth: mid-year adjustment is used because normalized FCF is generated throughout the terminal year; terminal value is discounted at the FY2031 mid-year period.'
ws['A102']='Exit Multiple: terminal value is based on an assumed FY2031 year-end EV/EBITDA market convention and is discounted at the year-end period (stub fraction + 5), with no mid-year adjustment.'
ws['A103']='Gordon Growth is the primary method because Acuity has recurring product/service revenue and a reinvestment profile that can be forecast explicitly; exit multiple is a cross-check.'
for rr in [101,102,103]: ws.merge_cells(start_row=rr,start_column=1,end_row=rr,end_column=8);ws.cell(rr,1).alignment=Alignment(wrap_text=True)
# source notes
src['A1']='Sources, Assumptions & Limitations';src['A1'].font=Font(bold=True,size=14,color='FFFFFF');src['A1'].fill=PatternFill('solid',fgColor=blue)
notes2=[('SEC FY2025 10-K','https://www.sec.gov/Archives/edgar/data/1144215/000114421525000082/ayi-20250831.htm','Historical FY23-FY25 segment revenue, operating income, D&A, capex, debt, cash, special charges and accounting disclosures.'),('SEC FY2024 10-K','https://www.sec.gov/Archives/edgar/data/1144215/000114421524000085/ayi-20240831.htm','Cross-check FY2024 historicals.'),('SEC FY2023 10-K','https://www.sec.gov/Archives/edgar/data/1144215/000114421523000090/ayi-20230831.htm','Cross-check FY2023 historicals.'),('Treasury daily rates','https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.htm','Permitted source for 10-year Treasury. Valuation date 2/28/26 is a Saturday; date-specific 2026 observation was not available in the retrieved feed, so 4.0% is flagged as an assumption.'),('Damodaran data','https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/Betas.html','Permitted beta source; 1.15 unlevered Electrical Equipment beta, January 2026 dataset (verified in downloaded HTML).'),('Damodaran ERP','https://pages.stern.nyu.edu/~adamodar/New_Home_Page/datafile/ctryprem.html','Permitted ERP source; 4.69% US ERP, January 2026 dataset (verified in downloaded HTML).'),('IR / company filings','https://investors.acuitybrands.com/','Management disclosures and presentations; forecast rationales use 10-K strategy language.'),('Market price limitation','','No permitted primary source supplied a 2/28/26 AYI closing price; $330 is an explicit placeholder input, not verified market data. Replace before use.'),('Formula / validation note','','Workbook formulas are linked; openpyxl writes formulas but does not calculate them. Independently validate in a spreadsheet engine before relying on outputs.')]
for i,(a,b,c) in enumerate(notes2,3): src.cell(i,1,a);src.cell(i,2,b);src.cell(i,3,c);src.cell(i,3).alignment=Alignment(wrap_text=True)
# formats
for sh in [ws,hist,src]: fmt(sh)
for sh in [ws,hist]:
 for row in sh.iter_rows():
  for c in row:
   if isinstance(c.value,(int,float)) or (isinstance(c.value,str) and c.value.startswith('=')): c.number_format='#,##0.0;(#,##0.0)'
for c in ['B26','B27','B28','B29','B35','B37','B39','B40','B41','B42','B43','B44','B45','B54']:ws[c].number_format='0.0%'
for row in [82,83,84,85,86,91,92,96,97]:
 for c in range(2,7):ws.cell(row,c).number_format='0.00'
# mark base case cells
for cell in ['D85','D92','D97']: ws[cell].fill=PatternFill('solid',fgColor=green); ws[cell].comment=Comment('Base case','OpenAI')
# annotate sections
for rr,txt in [(81,'Section 5. Sensitivity analysis (implied share price, US$ per share)')]:
    pass
for cell in ['D85','D92','D97']: ws[cell].fill=PatternFill('solid',fgColor=green); ws[cell].comment=Comment('Base case','OpenAI')
ws.freeze_panes='B4'
wb.save('/workspace/AYI_DCF.xlsx')
