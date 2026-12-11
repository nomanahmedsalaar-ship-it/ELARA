from types import SimpleNamespace

from elara.cli.commands import doctor_cmd, status_cmd


def test_doctor_accepts_supported_python_314(monkeypatch):
    monkeypatch.setattr(
        doctor_cmd.sys,
        "version_info",
        SimpleNamespace(major=3, minor=14, micro=10),
    )

    result = doctor_cmd._check_python_version()

    assert result["status"] == "OK"
    assert ">= 3.14, < 3.15" in result["details"]


def test_doctor_rejects_python_315(monkeypatch):
    monkeypatch.setattr(
        doctor_cmd.sys,
        "version_info",
        SimpleNamespace(major=3, minor=15, micro=0),
    )

    result = doctor_cmd._check_python_version()

    assert result["status"] == "FAIL"
    assert "requires Python >= 3.14 and < 3.15" in result["details"]


def test_doctor_rejects_python_below_314(monkeypatch):
    monkeypatch.setattr(
        doctor_cmd.sys,
        "version_info",
        SimpleNamespace(major=3, minor=13, micro=9),
    )

    result = doctor_cmd._check_python_version()

    assert result["status"] == "FAIL"


def test_status_disk_usage_uses_cross_platform_api(monkeypatch):
    monkeypatch.setattr(
        status_cmd.shutil,
        "disk_usage",
        lambda _path: SimpleNamespace(
            total=100 * 1024**3,
            used=40 * 1024**3,
            free=60 * 1024**3,
        ),
    )

    result = status_cmd._get_disk_status()

    assert result == {"free_gb": 60.0, "total_gb": 100.0}
