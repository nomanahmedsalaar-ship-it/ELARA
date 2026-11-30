# ELARA Reliability Final Report

**Generated:** 2026-11-20T23:21:47+0500
**Server:** http://127.0.0.1:8000

## Load/Concurrency

| Metric | Value |
|---|---|
| concurrent | 20 |
| total | 500 |
| wall_time_sec | 0.914 |
| errors | 0 |
| error_rate_pct | 0.0 |

Verdict: PASS

## Memory/Long-run

| Metric | Value |
|---|---|
| RSS first | 154704 kB |
| RSS last | 154704 kB |
| RSS growth | 0 kB |
| 200 x check_ready errors | 0 |

Verdict: PASS

## WebSocket Long-connection

| Test | Result |
|---|---|
| connection | FAILED |

Verdict: FAIL

## Regression Test Suite

| returncode | 0 |
| summary | ['17 passed, 1 warning in 1.98s'] |
| elapsed_sec | 2.84 |

Verdict: PASS

## Overall Verdict

**FAIL**
