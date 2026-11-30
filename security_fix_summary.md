Security fix summary for guardian.py

Changes:
1. _handle_get_decision now validates session_id and user_id against stored approval bindings before returning the decision. Returns DENIED (approved: False with reason) on mismatch.

2. Challenge-response auth now properly peer-bound:
   - _generate_key accepts peer parameter and derives HMAC key from token + peer_address + salt
   - _make_challenge forwards peer to _generate_key
   - _verify_challenge uses peer parameter (was previously ignored)
   - _handle_client passes str(client_addr) to both _make_challenge and _verify_challenge
   - call method passes str(self.socket_file) as peer identifier

Files modified:
- /home/salaar/ELARA/src/elara/security/guardian.py

Verification:
- Python syntax check: passed
- Import test: passed