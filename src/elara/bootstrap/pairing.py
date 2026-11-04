from dataclasses import dataclass
import hashlib
import secrets


@dataclass(frozen=True)
class DeviceRegistration:
    device_id: str
    device_name: str
    device_type: str
    pairing_token_hash: str
    paired: bool = False


class DevicePairing:
    def register_device(
        self,
        device_name: str,
        device_type: str = "phone",
    ) -> tuple[DeviceRegistration, str]:
        device_id = secrets.token_hex(16)
        pairing_token = secrets.token_urlsafe(32)

        registration = DeviceRegistration(
            device_id=device_id,
            device_name=device_name,
            device_type=device_type,
            pairing_token_hash=self._hash_token(pairing_token),
            paired=False,
        )

        return registration, pairing_token

    def verify_token(
        self,
        registration: DeviceRegistration,
        pairing_token: str,
    ) -> bool:
        return secrets.compare_digest(
            registration.pairing_token_hash,
            self._hash_token(pairing_token),
        )

    def mark_paired(
        self,
        registration: DeviceRegistration,
        pairing_token: str,
    ) -> DeviceRegistration:
        if not self.verify_token(registration, pairing_token):
            raise ValueError("Invalid pairing token")

        return DeviceRegistration(
            device_id=registration.device_id,
            device_name=registration.device_name,
            device_type=registration.device_type,
            pairing_token_hash=registration.pairing_token_hash,
            paired=True,
        )

    @staticmethod
    def _hash_token(token: str) -> str:
        return hashlib.sha256(
            token.encode("utf-8")
        ).hexdigest()
