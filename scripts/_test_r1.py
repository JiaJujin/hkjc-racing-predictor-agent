"""Test file extraction for R1 and R9"""
import re, json

for fn in ['data/cache/results/2026-12-02_HV_R1.html', 'data/cache/results/2026-12-02_HV_R9.html']:
    html = open(fn, encoding='utf-8', errors='replace').read()
    
    rc = re.search(r'RACE\s+(\d+)\s*\((\d+)\)', html)
    rno = rc.group(1) if rc else "NOT FOUND"
    
    ps = re.search(r'<div class="performance">(.*?)</div>\s*<table class="hourse_breed_tab', html, re.S)
    
    if ps:
        rows = re.findall(
            r'<tr>\s*<td[^>]*>\s*(?:\d+|(?:<a[^>]*>.*?</a>.*?)?\d+)\s*</td>\s*<td>\s*(\d+)\s*</td>'
            r'\s*<td[^>]*>.*?<a[^>]*>([^<]+)</a>.*?\(([A-Z]\d+)\).*?</td>'
            r'\s*<td[^>]*>.*?<a[^>]*>([^<]+)</a>.*?</td>'
            r'\s*<td[^>]*>.*?<a[^>]*>([^<]+)</a>.*?</td>'
            r'\s*<td[^>]*>\s*(\d+)\s*</td>'
            r'\s*<td[^>]*>\s*(\d+)\s*</td>'
            r'\s*<td[^>]*>\s*(\d+)\s*</td>'
            r'.*?<td[^>]*>\s*([\d.]+)\s*</td>',
            ps.group(1), re.S
        )
        print(f'{fn[-6:-5]} -> Race {rno}: {len(rows)} horses')
        for r in rows[:3]:
            print(f'  #{r[0]} {r[1]} ({r[2]})')
    else:
        print(f'{fn[-6:-5]} -> Race {rno}: NO perf section')