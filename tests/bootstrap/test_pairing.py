import pytest

from elara.bootstrap import DevicePairing, DeviceRegistration


def test_device_registration_generates_secure_token():
    pairing = DevicePairing()

    registration, token = pairing.register_device(
        "Noman Phone",
        "phone",
    )

    assert isinstance(registration, DeviceRegistration)
    assert registration.device_id
    assert registration.device_name == "Noman Phone"
    assert registration.device_type == "phone"
    assert token
    assert registration.paired is False

    # Raw token must not be stored in the registration.
    assert token != registration.pairing_token_hash
    assert len(registration.pairing_token_hash) == 64


def test_valid_token_can_pair_device():
    pairing = DevicePairing()

    registration, token = pairing.register_device(
        "Test Phone"
    )

    assert pairing.verify_token(
        registration,
        token,
    )

    paired = pairing.mark_paired(
        registration,
        token,
    )

    assert paired.paired is True
    assert paired.device_id == registration.device_id


def test_invalid_token_cannot_pair_device():
    pairing = DevicePairing()

    registration, _ = pairing.register_device(
        "Test Phone"
    )

    assert pairing.verify_token(
        registration,
        "wrong-token",
    ) is False

    with pytest.raises(ValueError, match="Invalid pairing token"):
        pairing.mark_paired(
            registration,
            "wrong-token",
        )
