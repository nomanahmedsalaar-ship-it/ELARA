from elara.bootstrap import (
    BootstrapSelfTester,
    SelfTestReport,
    SelfTestResult,
)


def test_self_tester_returns_report():
    report = BootstrapSelfTester().run()

    assert isinstance(report, SelfTestReport)
    assert len(report.results) >= 3

    for result in report.results:
        assert isinstance(result, SelfTestResult)
        assert result.name
        assert isinstance(result.passed, bool)


def test_self_tester_passes_current_environment():
    report = BootstrapSelfTester().run()

    assert report.passed is True
    assert all(
        result.passed
        for result in report.results
    )
