from elara.bootstrap import EnvironmentDetector, EnvironmentProfile


def test_environment_detector_returns_profile():
    profile = EnvironmentDetector().detect()

    assert isinstance(profile, EnvironmentProfile)
    assert profile.os_name
    assert profile.architecture
    assert profile.python_version
    assert profile.cpu_count >= 1
    assert profile.memory_gb >= 0
    assert profile.disk_free_gb >= 0
    assert isinstance(profile.network_available, bool)


def test_environment_profile_is_immutable():
    profile = EnvironmentProfile(
        os_name="Windows",
        os_version="test",
        architecture="AMD64",
        python_version="3.14",
        cpu_count=8,
        memory_gb=8.0,
        disk_free_gb=100.0,
        hostname="test-machine",
        network_available=True,
    )

    try:
        profile.cpu_count = 16
        assert False, "EnvironmentProfile should be immutable"
    except AttributeError:
        pass
