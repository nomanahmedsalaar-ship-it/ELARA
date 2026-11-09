import os
import re
import json

d = 'tests'
# Top-level test files only
files = sorted([
    f for f in os.listdir(d)
    if f.startswith('test_') and f.endswith('.py') and os.path.isfile(os.path.join(d, f))
])

total_test_funcs = 0
total_classes = 0
results = []

for f in files:
    with open(os.path.join(d, f)) as fh:
        content = fh.read()
    funcs = re.findall(r'^    def test_', content, re.M)
    classes = re.findall(r'^class .*\(.*\)', content, re.M)
    # Count test methods (indented def test_)
    test_methods = len(funcs)
    # Count classes that look like test classes
    test_classes = len([c for c in classes if 'Test' in c])
    total_test_funcs += test_methods
    total_classes += test_classes
    results.append({
        'file': f,
        'test_methods': test_methods,
        'test_classes': test_classes,
        'total': test_methods + test_classes
    })

results.sort(key=lambda x: (-x['total'], x['file']))

print(f"Total top-level test files: {len(files)}")
print(f"Total test methods (def test_): {total_test_funcs}")
print(f"Total test classes: {total_classes}")
print("=" * 60)
for r in results:
    print(f"{r['test_methods']:4d} meth  {r['test_classes']:3d} cls  {r['total']:3d}  {r['file']}")
