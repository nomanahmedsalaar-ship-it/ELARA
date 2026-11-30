#!/usr/bin/env python3
"""Fix the mangled test_audit_log.py query string test section."""
import os

path = '/home/salaar/ELARA/tests/test_audit_log.py'
with open(path, 'r') as f:
    content = f.read()

start_marker = '    def test_query_string_secrets_redacted(self):'
start = content.find(start_marker)
if start == -1:
    print('ERROR: test function not found')
    exit(1)

# Find the end of damaged section - look for the last assert line
end_marker = 'assert'
# Find the end of the file content that belongs to this test
# The file ends with this test function, find the next empty line at top-level
end_file = len(content)

# Find where the next top-level (4-space-less) code starts after the damage
# Look for lines that are NOT indented after the damage
damage_start = start
idx = content.find('\n', damage_start)
while idx != -1:
    # Check if this line has less than 4 spaces of indentation (top-level code)
    next_line_start = idx + 1
    next_line_end = content.find('\n', next_line_start)
    if next_line_end == -1:
        next_line_end = len(content)
    line = content[next_line_start:next_line_end]
    stripped = line.lstrip(' ')
    if stripped and len(line) - len(stripped) < 4:
        # Found a top-level line - this is the intended end of our test
        end_file = next_line_start
        break
    idx = content.find('\n', idx + 1)

new_test = '''    def test_query_string_secrets_redacted(self):
        \"\"\"Query string secrets in URL/command targets are redacted.

        Verifies that API keys, JWTs, and passwords in query strings
        are redacted before being written to the audit log.
        \"\"\"
        from elara.security.audit import AuditLogWriter
        import json

        w = AuditLogWriter(directory=str(self.audit_dir), dev_mode=True)
        # API key in query string
        w.record(
            event_type='api_request',
            actor={'type': 'user', 'id': 'bob', 'session': 's1', 'role': 'editor'},
            action='GET /api/data',
            target='GET /api/data?api_key=sk-live-abc123&format=json',
            outcome={'status_code': 200},
        )
        # JWT in query string
        w.record(
            event_type='api_request',
            actor={'type': 'user', 'id': 'bob', 'session': 's1', 'role': 'editor'},
            action='POST /login',
            target='POST /login?token=eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiJzdGVpcCIsImV4cCI6MTUxNjIzOTAyMn0.Sig',
            outcome={'status_code': 200},
        )
        # Password in connection string
        w.record(
            event_type='terminal',
            actor={'type': 'user', 'id': 'bob', 'session': 's1', 'role': 'user'},
            action='run',
            target='psql://user:secretpass@db.host:5432/dbname',
            outcome={'status_code': 0},
        )
        w.close()

        with (self.audit_dir / 'audit.log').open('r') as f:
            raw = f.read()
        records = [json.loads(line) for line in raw.split(chr(10)) if line.strip()]
        assert len(records) == 3

        # Verify all secrets are redacted
        for i, r in enumerate(records):
            target = r.get('target', '')
            if i == 0:
                assert 'sk-live-abc123' not in target
                assert 'api_key=[REDACTED]' in target or 'api_key=[REDACTED]' in raw
            elif i == 1:
                assert 'eyJhbGciOiJIUzI1Ni' not in target
            elif i == 2:
                assert 'secretpass' not in target
                assert '[REDACTED]' in target

        # Verify no plaintext secrets in the raw log
        assert 'sk-live-abc123' not in raw
        assert 'secretpass' not in raw
        assert 'eyJhbGciOiJIUzI1Ni' not in raw

'''

content = content[:start] + new_test + content[end_file:]

with open(path, 'w') as f:
    f.write(content)
print('Fixed successfully')
