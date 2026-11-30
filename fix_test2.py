#!/usr/bin/env python3
"""Fix the query string test in test_audit_log.py."""
import os
import re

path = '/home/salaar/ELARA/tests/test_audit_log.py'
with open(path, 'r') as f:
    content = f.read()

# Find the old test function
pattern = r'    def test_query_string_secrets_redacted\(self\):\n.*?(?=\n    def |$)'
match = re.search(pattern, content, re.DOTALL)
if not match:
    print('ERROR: test not found')
    exit(1)

old_test = match.group(0)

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
            assert 'sk-live-abc123' not in raw
            assert 'secretpass' not in raw
            assert 'eyJhbGciOiJIUzI1Ni' not in raw
        finally:
            import shutil
            shutil.rmtree(tmpdir, ignore_errors=True)
'''

content = content.replace(old_test, new_test)

with open(path, 'w') as f:
    f.write(content)
print('Test updated successfully')
