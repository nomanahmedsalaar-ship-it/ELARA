#!/usr/bin/env python3
"""
Delegation system test harness.
Steps 1-8 per the delegation capability-parity task.
"""
import json
import time
import threading
import subprocess
import tempfile
import sys
import math
from pathlib import Path

# Ensure repo src is on path
sys.path.insert(0, str(Path(__file__).parent / "src"))

from elara.tools.delegate_task import DelegateTaskTool
from elara.tools.base import ToolResult as BaseToolResult
from elara.execution.state import ExecutionState, ExecutionStatus
from elara.execution.context import ExecutionContext
from elara.execution.outcome import ExecutionOutcome
from elara.execution.service import ExecutionResult
from elara.execution.goal import ExecutionGoal

# ---------------------------------------------------------------------------
# Fake execution service used to simulate sub-agent work
# ---------------------------------------------------------------------------
class SimpleEchoService:
    """Runs a task that returns a simple echo result."""
    def execute(self, goal):
        # Simulate work
        time.sleep(0.05)
        state = ExecutionState(
            status=ExecutionStatus.COMPLETED,
            completed_steps=(),
            current_step_id=None,
            error=None,
        )
        step = BaseToolResult(success=True, output="echo done")
        return ExecutionResult(
            state=state,
            results=(step,),
            context=ExecutionContext(),
            attempts=(),
        )

class FailingService:
    """Always raises, to exercise parent exception handling."""
    def execute(self, goal):
        raise RuntimeError("Simulated sub-agent crash")

class SchemaRetryService:
    """
    Stateful service:
    call 1..3 -> invalid JSON output (triggers retry)
    call 4+  -> valid JSON output
    """
    def __init__(self):
        self.call_count = 0

    def execute(self, goal):
        self.call_count += 1
        if self.call_count <= 3:
            output = '{"role": "dev"}'   # missing required 'name'
        else:
            output = '{"name": "alice", "role": "dev"}'
        step = BaseToolResult(success=True, output=output)
        state = ExecutionState(
            status=ExecutionStatus.COMPLETED,
            completed_steps=(),
            current_step_id=None,
            error=None,
        )
        return ExecutionResult(
            state=state,
            results=(step,),
            context=ExecutionContext(),
            attempts=(),
        )

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def create_task(tool, desc, caps=None, meta=None, schema=None, max_retries=0):
    params = {
        "action": "create",
        "description": desc,
        "capabilities": caps or [],
        "max_retries": max_retries,
    }
    if meta is not None:
        params["metadata"] = meta
    if schema is not None:
        params["output_schema"] = schema
    res = tool.execute(**params)
    if not res.success:
        raise RuntimeError(f"create failed: {res}")
    data = json.loads(res.output)
    return data["id"]

def wait_task(tool, tid, timeout=60):
    return tool.execute(action="wait", id=tid, timeout=timeout)

def get_task_status(tool, tid):
    res = tool.execute(action="get", id=tid)
    if not res.success:
        return None
    return json.loads(res.output)

def spawn_parallel(tool, n, desc="echo hi", caps=None, timeout=60):
    """
    Spawn n sub-agents concurrently using threads.
    Returns list of (task_id, elapsed_seconds, result) for each task.
    """
    results = [None] * n
    lock = threading.Lock()

    def worker(i):
        start = time.perf_counter()
        try:
            tid = create_task(tool, desc, caps)
            res = wait_task(tool, tid, timeout=timeout)
        finally:
            elapsed = time.perf_counter() - start
            with lock:
                results[i] = (tid, elapsed, res)

    threads = [threading.Thread(target=worker, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=timeout + 5)
    return results

def ps_elara_lines():
    out = subprocess.run(
        ["ps", "aux"], capture_output=True, text=True, timeout=5
    ).stdout.splitlines()
    return out[1:]

# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    metrics = {}
    leaks = []
    observations = []

    # Use a temp workspace for clean state
    workspace = Path(tempfile.mkdtemp(prefix="elara_del_test_"))
    tool = DelegateTaskTool(workspace=workspace)
    tool.set_execution_service(SimpleEchoService())

    print("=" * 70)
    print("1. SPAWN 10 PARALLEL SUB-AGENTS (simple echo) — spawn-time p50/p95")
    print("=" * 70)
    spawn_results = spawn_parallel(tool, 10, desc="echo hi", caps=[])
    spawn_times = sorted([r[1] for r in spawn_results if r[1] is not None])
    p50 = spawn_times[len(spawn_times)//2]
    p95 = spawn_times[int(math.ceil(0.95*len(spawn_times)))-1]
    metrics["spawn_times_p50"] = p50
    metrics["spawn_times_p95"] = p95
    metrics["spawn_times_all"] = spawn_times
    metrics["spawn_count"] = len(spawn_times)
    for i, (tid, el, res) in enumerate(spawn_results, 1):
        print(f"  [{i}] id={tid} elapsed={el:.4f}s status={res.success}")
    print(f"  p50={p50:.4f}s  p95={p95:.4f}s  (all spawn times: {[round(x,3) for x in spawn_times]})")

    print()
    print("=" * 70)
    print("2. STEER 3 sub-agents mid-execution")
    print("=" * 70)
    steer_tool = DelegateTaskTool(workspace=workspace)
    steer_tool.set_execution_service(SimpleEchoService())
    steer_tids = []
    for _ in range(3):
        tid = create_task(steer_tool, "echo while running", caps=[])
        steer_tids.append(tid)

    for tid in steer_tids:
        res = steer_tool.execute(action="steer", id=tid, correction="Switch to file output")
        assert res.success, f"steer failed: {res}"
        # Verify steering_history recorded (get_task_status does not include steering_history)
        task = steer_tool._tasks.get(tid)
        hist = task.steering_history if task else []
        observations.append(f"task {tid} steering_history_len={len(hist)}")
        print(f"  steered {tid}; steering_history entries: {len(hist)}")

    for tid in steer_tids:
        res = wait_task(steer_tool, tid, timeout=10)
        print(f"  waited {tid}: {res.success}")

    print()
    print("=" * 70)
    print("3. BATCH-CANCEL 5 sub-agents")
    print("=" * 70)
    batch_tool = DelegateTaskTool(workspace=workspace)
    batch_tool.set_execution_service(SimpleEchoService())
    batch_ids = [create_task(batch_tool, f"batch {i}", caps=[]) for i in range(5)]
    cancel_res = batch_tool.execute(action="batch_cancel", ids=batch_ids)
    assert cancel_res.success, f"batch_cancel failed: {cancel_res}"
    cancel_data = json.loads(cancel_res.output)
    print(f"  cancelled: {cancel_data['cancelled']}  already_final: {cancel_data['already_final']}")

    for tid in batch_ids:
        data = get_task_status(batch_tool, tid)
        assert data["status"] == "cancelled", f"expected cancelled, got {data['status']}"
    print("  all 5 tasks have status 'cancelled' ✓")

    lines = ps_elara_lines()
    elara_procs = [ln for ln in lines if "python" in ln and ("elara" in ln.lower() or "ELARA" in ln)]
    orphan = [ln for ln in elara_procs if "batch" in ln or "spawn" in ln]
    print(f"  ps aux elara lines: {len(elara_procs)}  (no spawn/cancel workers: {orphan})")
    if orphan:
        leaks.append(f"orphan processes after batch_cancel: {orphan}")
    else:
        observations.append("no orphan processes after batch cancel")

    print()
    print("=" * 70)
    print("4. SIMULATE FAILURE — sub-agent raises exception")
    print("=" * 70)
    fail_tool = DelegateTaskTool(workspace=workspace)
    fail_tool.set_execution_service(FailingService())
    tid = create_task(fail_tool, "this will fail", caps=[])
    res = wait_task(fail_tool, tid, timeout=10)
    print(f"  wait result: success={res.success}  error={res.error}")
    inner = json.loads(res.output)
    print(f"  wait inner: status={inner.get('status')} error={inner.get('error')}")
    data = get_task_status(fail_tool, tid)
    print(f"  task status: {data['status']}  error={data.get('error')}")
    assert not res.success, "expected parent to surface failure"
    assert data["status"] == "failed", f"expected failed, got {data['status']}"
    observations.append("failure recovery: parent caught exception, returned error result, no crash")

    print()
    print("=" * 70)
    print("5. OUTPUT_SCHEMA VALIDATION — bad output, retry max_retries=3, then success")
    print("=" * 70)
    schema = {
        "type": "object",
        "required": ["name"],
        "properties": {
            "name": {"type": "string"},
            "role": {"type": "string"},
        },
        "additionalProperties": False,
    }
    schema_tool = DelegateTaskTool(workspace=workspace)
    schema_tool.set_execution_service(SchemaRetryService())
    tid = create_task(schema_tool, "schema echo", caps=[], schema=schema, max_retries=3)
    res = wait_task(schema_tool, tid, timeout=30)
    inner = json.loads(res.output)
    data = get_task_status(schema_tool, tid)
    task = schema_tool._tasks.get(tid)
    print(f"  wait success={res.success}  status={data['status']}  retry_count={inner.get('retry_count')}")
    assert res.success
    assert data["status"] == "completed"
    assert task.retry_count >= 1, f"expected at least one retry, got {task.retry_count}"
    print("  retry succeeded after validation failures ✓")

    print()
    print("=" * 70)
    print("6. CONSOLIDATE — spawn 10, wait all, consolidate; verify counts")
    print("=" * 70)
    cons_tool = DelegateTaskTool(workspace=workspace)
    cons_tool.set_execution_service(SimpleEchoService())
    cons_ids = [create_task(cons_tool, f"cons {i}", caps=[]) for i in range(10)]
    # Cancel first 5 immediately (before they complete)
    cons_tool.execute(action="batch_cancel", ids=cons_ids[:5])
    # Wait for remaining 5 to complete
    for tid in cons_ids[5:]:
        res = wait_task(cons_tool, tid, timeout=10)
        assert res.success
    # Consolidate all 10 tasks
    all_ids = cons_ids
    cons_res = cons_tool.execute(action="consolidate", ids=all_ids)
    cons_data = json.loads(cons_res.output)
    summary = cons_data["summary"]
    print(f"  summary: {summary}")
    expected = {
        "total": len(all_ids),
        "completed": 5,
        "failed": 0,
        "cancelled": 5,
        "pending": 0,
        "not_found": 0,
    }
    for k, v in expected.items():
        assert summary[k] == v, f"consolidate summary {k}: expected {v}, got {summary[k]}"
    print("  consolidate summary counts matched ✓")

    print()
    print("=" * 70)
    print("7. RESOURCE LEAK TEST — spawn 20 sub-agents sequentially")
    print("=" * 70)
    leak_tool = DelegateTaskTool(workspace=workspace)
    leak_tool.set_execution_service(SimpleEchoService())
    leak_ids = []
    for i in range(20):
        tid = create_task(leak_tool, f"leak {i}", caps=[])
        leak_ids.append(tid)
        res = wait_task(leak_tool, tid, timeout=10)
        assert res.success
    lines = ps_elara_lines()
    elara_procs = [ln for ln in lines if "python" in ln and ("elara" in ln.lower() or "ELARA" in ln)]
    leak_elara = [ln for ln in elara_procs if "batch" in ln or "leak" in ln or "spawn" in ln or "test_delegation_system" in ln]
    print(f"  elara processes after 20 sequential spawns: {len(elara_procs)}  (no extra: {leak_elara})")
    if leak_elara:
        leaks.append(f"leaked processes after resource test: {leak_elara}")
    else:
        observations.append("no zombie processes after 20 sequential spawns")

    print()
    print("=" * 70)
    print("8. SUMMARY REPORT")
    print("=" * 70)
    print(json.dumps(metrics, indent=2))
    print("\nObservations:")
    for o in observations:
        print(f"  - {o}")
    if leaks:
        print("\nLeaks found:")
        for l in leaks:
            print(f"  - {l}")

    # Cleanup
    import shutil
    shutil.rmtree(workspace, ignore_errors=True)

if __name__ == "__main__":
    main()
