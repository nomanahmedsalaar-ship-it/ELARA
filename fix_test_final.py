#!/usr/bin/env python3
"""Fix the test_query_string_secrets_redacted test in test_audit_log.py."""
import sys
sys.path.insert(0, 'src')

# Read the clean file from git
import subprocess
subprocess.run(['git', 'checkout', '--', 'tests/test_audit_log.py'], check=True)

# Append the test function
test_func = '''

    def test_query_string_secrets_redacted(self):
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

with open('tests/test_audit_log.py', 'a') as f:
    f.write(test_func)

print('Test appended successfully')
