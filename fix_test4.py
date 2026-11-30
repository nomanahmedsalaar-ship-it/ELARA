#!/usr/bin/env python3
"""Fix the corrupted test function in test_audit_log.py."""
path = '/home/salaar/ELARA/tests/test_audit_log.py'
with open(path, 'r') as f:
    lines = f.readlines()

# Find the corrupted test function
# Look for lines containing 'def test_query_string_secrets_redacted' - if any line
# has it more than once (corrupted), the corrupted section starts at the first
# occurrence and ends at the line with the second definition
start_idx = None
end_idx = None
for i, line in enumerate(lines):
    if 'def test_query_string_secrets_redacted' in line:
        if start_idx is None:
            # Check if this line has the function name more than once (corruption)
            if line.count('def test_query_string_secrets_redacted') > 1:
                start_idx = i
                end_idx = i + 1  # next line is start of proper function
            else:
                start_idx = i
        elif start_idx is not None and i > start_idx:
            end_idx = i
            break

if start_idx is None or end_idx is None:
    print('ERROR: test function not found or end not found')
    exit(1)

# Verify the corruption
print(f'Test function spans lines {start_idx+1} to {end_idx+1}')
# Show the first 5 lines of the corrupted section
for i in range(start_idx, min(start_idx+5, end_idx)):
    print(f'  Line {i+1}: {lines[i].rstrip()}')

# The correct test
new_test = '''    def test_query_string_secrets_redacted(self):
        """Query string secrets in URL/command targets are redacted.

        Verifies that API keys, JWTs, and passwords in query strings
        are redacted before being written to the audit log.
        """
        from elara.security.audit import create_audit_logger

        # Create logger in temp dir
        import tempfile
        from pathlib import Path
        tmpdir = Path(tempfile.mkdtemp())
        try:
            logger = create_audit_logger(log_path=tmpdir / 'audit.log')
            logger._enabled = True

            # API key in query string
            logger.log('api_request', {
                'target': 'GET /api/data?api_key=sk-live-abc123&format=json',
            })
            # JWT in query string
            logger.log('api_request', {
                'target': 'POST /login?token=eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJzdGVpcCIsImV4cCI6MTUxNjIzOTAyMn0.Sig',
            })
            # Password in connection string
            logger.log('terminal', {
                'target': 'psql://user:secretpass@db.host:5432/dbname',
            })

            raw = (tmpdir / 'audit.log').read_text()

            # Verify all secrets are redacted - actual secret values must NOT appear
            assert 'sk-live-abc123' not in raw, 'API key not redacted'
            assert 'secretpass' not in raw, 'Password not redacted'
            assert 'eyJhbGciOiJIUzI1Ni' not in raw, 'JWT not redacted'
            assert '[REDACTED]' in raw, 'No REDACTED marker found in log'
        finally:
            import shutil
            shutil.rmtree(tmpdir, ignore_errors=True)
'''

# Replace the corrupted section
lines[start_idx:end_idx] = [new_test]

with open(path, 'w') as f:
    f.writelines(lines)

print('Test rewritten successfully')
