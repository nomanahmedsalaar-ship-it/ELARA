import os, sys
os.environ["ELARA_JWT_SECRET"]="x"
sys.path.insert(0, "src")
sys.path.insert(0, "tests/cli")
from elara.cli.commands import admin_cmd
from elara.api.auth_routes import _users, _users_lock
from test_admin_cmd import _bootstrap_env, _reset_store

_reset_store()
print("after reset:", [(u["email"]) for u in _users.values()])
with _bootstrap_env():
    code = admin_cmd.main(["--password","Str0ng!Passw0rd","--email","admin@elara.local"])
print("A4 code:", code)
print("store after A4:", [(u["email"], u.get("password_change_required")) for u in _users.values()])

with _bootstrap_env():
    code2 = admin_cmd.main(["--password","Another!Str0ngP4ss","--email","admin@elara.local"])
print("A5 code:", code2)
print("store after A5:", [(u["email"], u.get("password_change_required")) for u in _users.values()])