#!/usr/bin/env python3
"""Clean rewrite of test_query_string_secrets_redacted in test_audit_log.py."""
import os

path = '/home/salaar/ELARA/tests/test_audit_log.py'
with open(path, 'r') as f:
    lines = f.readlines()

# Find the start and end of the test function
start_idx = None
end_idx = None
for i, line in enumerate(lines):
    if 'def test_query_string_secrets_redacted(self):' in line:
        start_idx = i
    elif start_idx is not None and i > start_idx and line.strip() and not line.startswith('        ') and not line.startswith('    """'):
        # Found next top-level function
        end_idx = i
        break

if start_idx is None:
    print('ERROR: test function not found')
    exit(1)
if end_idx is None:
    end_idx = len(lines)

# New clean test function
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

            # Verify all secrets are redacted
            assert 'sk-live-abc123' not in raw, 'API key not redacted'
            assert 'secretpass' not in raw, 'Password not redacted'
            assert 'eyJhbGciOiJIUzI1Ni' not in raw, 'JWT not redacted'
            assert '[REDACTED]' in raw, 'No REDACTED marker found in log'
        finally:
            import shutil
            shutil.rmtree(tmpdir, ignore_errors=True)
'''

# Replace lines
lines[start_idx:end_idx] = [new_test]

with open(path, 'w') as f:
    f.writelines(lines)

print('Test rewritten successfully')
