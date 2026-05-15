import json

with open("students.json") as f:
    students = json.load(f)

total = len(students)
named = sum(1 for v in students.values() if v["name"])

print(f"Total students : {total}")
print(f"With names     : {named}")
print(f"\nFull student list:")
print(f"{'#':<4} {'Reg No':<18} {'Name'}")
print("-" * 55)
for i, (reg, s) in enumerate(sorted(students.items()), 1):
    print(f"{i:<4} {reg:<18} {s['name']}")
