import csv
with open("data/tianxi_raw/results_2023-01-01.csv", encoding="utf-8", newline="") as f:
    reader = csv.DictReader(f)
    print("Headers:", reader.fieldnames)
    for i, row in enumerate(reader):
        if i < 2:
            print(f"Row {i}: date={row.get('date')} venue={row.get('venue')} rno={row.get('race_no')}")
            print(f"  Keys: {list(row.keys())}")
        if i >= 2:
            break