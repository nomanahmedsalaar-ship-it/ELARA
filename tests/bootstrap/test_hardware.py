from elara.bootstrap import HardwareDetector, HardwareProfile


def test_hardware_detector_returns_profile():
    profile = HardwareDetector().detect()

    assert isinstance(profile, HardwareProfile)
    assert profile.cpu_model
    assert profile.cpu_cores >= 1
    assert profile.ram_gb >= 0
    assert profile.gpu_vendor
    assert profile.gpu_model
    assert profile.gpu_vram_gb >= 0
    assert profile.architecture
    assert profile.disk_free_gb >= 0


def test_hardware_profile_is_immutable():
    profile = HardwareProfile(
        cpu_model="Test CPU",
        cpu_cores=8,
        ram_gb=8.0,
        gpu_vendor="Test",
        gpu_model="Test GPU",
        gpu_vram_gb=8.0,
        architecture="AMD64",
        disk_free_gb=100.0,
    )

    try:
        profile.cpu_cores = 16
        assert False, "HardwareProfile should be immutable"
    except AttributeError:
        pass
