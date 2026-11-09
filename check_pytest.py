import subprocess
import sys

result = subprocess.run(
    [sys.executable, '-m', 'pytest', '--collect-only', '-q', 'tests', '--collect-only'],
    cwd='/home/salaar/ELARA',
    capture_output=True,
    text=True
)
print("STDOUT:")
print(result.stdout[:5000])
print("STDERR:")
print(result.stderr[:5000])
print("RETURN CODE:", result.returncode)
