import json
F=json.load(open('/workspace/companyfacts.json'))['facts']
def ann(tag,ns='us-gaap',forms=('10-K',)):
    out={}
    for fact in F.get(ns,{}).get(tag,{}).get('units',{}).get('USD',[]):
        if fact.get('form') in forms and fact.get('fp')=='FY' and 'start' in fact:
            from datetime import date
            s=date.fromisoformat(fact['start']);e=date.fromisoformat(fact['end'])
            if 350<(e-s).days<380: out[fact['end']]=(fact['val'],fact.get('fy'),fact.get('filed'))
    return dict(sorted(out.items()))
if __name__=='__main__':
    import sys
    for t in sys.argv[1:]:
        print(t, ann(t))
