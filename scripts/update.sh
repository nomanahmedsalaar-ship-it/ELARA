#!/usr/bin/env bash
# ELARA legacy updater — intentionally disabled.
#
# The previous implementation used git reset --hard, did not verify its backup,
# and had no transactional rollback or post-update health check. Running it could
# overwrite local application changes without restoring a working installation.
#
# Use "elara update --check" for a read-only release check. Applying updates will
# be enabled only after the staged installer, verified backup, migration handling,
# atomic activation, health checks, and rollback have automated coverage.

set -euo pipefail

cat >&2 <<'EOF'
[ERROR] The legacy shell updater is disabled for safety.
No services were stopped and no files or user data were changed.

Use:
  elara update --check

Automatic installation is not yet available. Do not re-run the installer over
an existing installation as an update; use a separately verified backup first.
EOF
exit 1
