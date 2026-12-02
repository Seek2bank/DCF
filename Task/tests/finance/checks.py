from rewardkit import criteria

criteria.dcf_workbook("period", weight=15)
criteria.dcf_workbook("forecast", weight=20)
criteria.dcf_workbook("valuation", weight=20)
criteria.dcf_workbook("sensitivity", weight=20)
criteria.dcf_python(weight=15)
criteria.dcf_audit(weight=10)
