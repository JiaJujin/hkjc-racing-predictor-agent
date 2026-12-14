import json
with open("data/compare_slim_v6.json", encoding="utf-8") as f:
    data = json.load(f)

with_rv = sum(1 for r in data if r.get("has_review"))
without_rv = sum(1 for r in data if not r.get("has_review"))
print(f"has_review=True: {with_rv}, False: {without_rv}")

errors = [r for r in data if "error" in r]
print(f"Errors in results: {len(errors)}")
if errors:
    for e in errors[:5]:
        print(f"  {e}")

ok = [r for r in data if "error" not in r]
if ok:
    r = ok[0]
    print(f"Sample OK: slim_hit={r['slim_hit']} full_hit={r['full_hit']} venue={r.get('venue')} date={r.get('date')}")

# Check draw values
draw_vals = set()
for r in ok[:100]:
    slim_first = r.get("slim_first")
    full_first = r.get("full_first")
    if slim_first is None:
        print(f"None slim_first: {r['date']} R{r['race_no']}")
        break

# Check if slim and full ever differ
diff = sum(1 for r in ok if r["slim_first"] != r["full_first"])
same = sum(1 for r in ok if r["slim_first"] == r["full_first"])
print(f"Different first picks: {diff}, Same: {same}")