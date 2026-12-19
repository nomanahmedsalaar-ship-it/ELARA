"""Tests for Phase 7 - Advanced Tool Coverage."""

from __future__ import annotations

import json
import tempfile
import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from elara.tools.base import ToolResult


# ---------------------------------------------------------------------------
# Process Manage Tool Tests
# ---------------------------------------------------------------------------

class TestProcessManageTool:
    @pytest.fixture
    def tool(self, tmp_path):
        from elara.tools.process_manage import ProcessManageTool
        return ProcessManageTool(workspace=tmp_path)

    def test_start_process(self, tool):
        result = tool.execute(
            action="start",
            command="echo hello",
        )
        assert result.success
        data = json.loads(result.output)
        assert "session_id" in data
        assert data["command"] == "echo hello"

    def test_list_processes(self, tool):
        tool.execute(action="start", command="echo hello")
        result = tool.execute(action="list")
        assert result.success
        data = json.loads(result.output)
        assert isinstance(data, list)

    def test_stop_process(self, tool):
        command = (
            f'"{sys.executable}" -c "import time; time.sleep(10)"'
            if sys.platform == "win32" else "sleep 10"
        )
        r1 = tool.execute(action="start", command=command)
        sid = json.loads(r1.output)["session_id"]
        result = tool.execute(action="stop", session_id=sid)
        assert result.success

    def test_read_output(self, tool):
        r1 = tool.execute(action="start", command="echo hello_world")
        sid = json.loads(r1.output)["session_id"]
        result = tool.execute(action="read", session_id=sid)
        assert result.success

    def test_wait_process(self, tool):
        r1 = tool.execute(action="start", command="echo done")
        sid = json.loads(r1.output)["session_id"]
        result = tool.execute(action="wait", session_id=sid, timeout=5)
        assert result.success
        data = json.loads(result.output)
        assert data["timed_out"] is False
        assert data["returncode"] == 0


# ---------------------------------------------------------------------------
# Todo List Tool Tests
# ---------------------------------------------------------------------------

class TestTodoListTool:
    @pytest.fixture
    def tool(self, tmp_path):
        from elara.tools.todo_list import TodoListTool
        return TodoListTool(workspace=tmp_path)

    def test_add_task(self, tool):
        result = tool.execute(action="add", content="Buy groceries")
        assert result.success
        data = json.loads(result.output)
        assert data["action"] == "added"
        assert data["content"] == "Buy groceries"

    def test_list_tasks(self, tool):
        tool.execute(action="add", content="Task 1")
        tool.execute(action="add", content="Task 2")
        result = tool.execute(action="list")
        assert result.success
        data = json.loads(result.output)
        assert len(data) == 2

    def test_complete_task(self, tool):
        r1 = tool.execute(action="add", content="Finish report")
        tid = json.loads(r1.output)["id"]
        result = tool.execute(action="complete", id=tid)
        assert result.success
        data = json.loads(result.output)
        assert data["action"] == "completed"

    def test_update_task(self, tool):
        r1 = tool.execute(action="add", content="Old task")
        tid = json.loads(r1.output)["id"]
        result = tool.execute(action="update", id=tid, content="New task")
        assert result.success
        data = json.loads(result.output)
        assert data["content"] == "New task"

    def test_remove_task(self, tool):
        r1 = tool.execute(action="add", content="Remove me")
        tid = json.loads(r1.output)["id"]
        result = tool.execute(action="remove", id=tid)
        assert result.success
        list_result = tool.execute(action="list")
        data = json.loads(list_result.output)
        assert len(data) == 0

    def test_add_empty_fails(self, tool):
        result = tool.execute(action="add", content="")
        assert not result.success


# ---------------------------------------------------------------------------
# Cronjob Manage Tool Tests
# ---------------------------------------------------------------------------

class TestCronjobManageTool:
    @pytest.fixture
    def tool(self, tmp_path):
        from elara.tools.cronjob_manage import CronjobManageTool
        return CronjobManageTool(workspace=tmp_path)

    def test_create_cronjob(self, tool):
        result = tool.execute(
            action="create",
            name="test_job",
            schedule="* * * * *",
            command="echo cron",
        )
        assert result.success
        data = json.loads(result.output)
        assert data["action"] == "created"
        assert data["schedule"] == "* * * * *"

    def test_list_cronjobs(self, tool):
        tool.execute(action="create", name="job1", schedule="* * * * *", command="echo cron")
        result = tool.execute(action="list")
        assert result.success
        data = json.loads(result.output)
        assert isinstance(data, list)

    def test_disable_cronjob(self, tool):
        r1 = tool.execute(action="create", name="job1", schedule="* * * * *", command="echo cron")
        cid = json.loads(r1.output)["id"]
        result = tool.execute(action="disable", id=cid)
        assert result.success
        data = json.loads(result.output)
        assert data["action"] == "disabled"

    def test_remove_cronjob(self, tool):
        r1 = tool.execute(action="create", name="job1", schedule="* * * * *", command="echo cron")
        cid = json.loads(r1.output)["id"]
        result = tool.execute(action="remove", id=cid)
        assert result.success

    def test_invalid_schedule_fails(self, tool):
        result = tool.execute(action="create", name="job1", schedule="", command="echo cron")
        assert not result.success


# ---------------------------------------------------------------------------
# Computer Use Tool Tests
# ---------------------------------------------------------------------------

class TestComputerUseTool:
    @pytest.fixture
    def tool(self, tmp_path):
        from elara.tools.computer_use import ComputerUseTool
        return ComputerUseTool(workspace=tmp_path)

    def test_session_start(self, tool):
        result = tool.execute(action="start_session")
        # Should fail gracefully if no display tools installed
        assert result.success or "Required tool not found" in str(result.error)

    def test_session_list(self, tool):
        result = tool.execute(action="list_sessions")
        assert result.success

    def test_run_command(self, tool):
        # This requires a session, so test the error message
        result = tool.execute(action="run_command", command="echo hello")
        # Should fail with session not found
        assert not result.success or "Session not found" in str(result.error)

    def test_mouse_click_no_display(self, tool):
        result = tool.execute(action="mouse_click", x=100, y=200)
        # Should fail gracefully without display
        assert not result.success or result.output == ""


# ---------------------------------------------------------------------------
# Manage Connections Tool Tests
# ---------------------------------------------------------------------------

class TestManageConnectionsTool:
    @pytest.fixture
    def tool(self, tmp_path):
        from elara.tools.manage_connections import ManageConnectionsTool
        return ManageConnectionsTool(workspace=tmp_path)

    def test_add_connection(self, tool):
        result = tool.execute(
            action="add",
            provider="custom",
            name="my_conn",
            auth_type="api_key",
            credentials=json.dumps({"api_key": "test_key_123"}),
        )
        assert result.success
        data = json.loads(result.output)
        assert data["action"] == "added"
        assert "connection" in data

    def test_list_connections(self, tool):
        tool.execute(
            action="add", provider="custom", name="conn1",
            auth_type="api_key", credentials=json.dumps({"api_key": "key1"}),
        )
        result = tool.execute(action="list")
        assert result.success
        data = json.loads(result.output)
        assert len(data) >= 1

    def test_remove_connection(self, tool):
        r1 = tool.execute(
            action="add", provider="custom", name="conn2",
            auth_type="api_key", credentials=json.dumps({"api_key": "key2"}),
        )
        data = json.loads(r1.output)
        cid = data["connection"]["id"]
        result = tool.execute(action="remove", id=cid)
        assert result.success

    def test_test_custom_provider(self, tool):
        # Test custom provider - need to add connection first then test it
        r1 = tool.execute(
            action="add",
            provider="custom",
            name="test_conn",
            auth_type="api_key",
            credentials=json.dumps({"api_key": "test_key"}),
        )
        assert r1.success
        cid = json.loads(r1.output)["connection"]["id"]
        result = tool.execute(action="test", id=cid)
        # Custom providers have no built-in test, so we expect a graceful
        # failure message rather than a crash
        assert not result.success
        assert "No test implemented" in json.loads(result.output)["error"]

    def test_test_github_no_key(self, tool):
        result = tool.execute(
            action="test",
            provider="github",
            auth_type="api_key",
        )
        assert not result.success


# ---------------------------------------------------------------------------
# Delegate Task Tool Tests
# ---------------------------------------------------------------------------

class TestDelegateTaskTool:
    @pytest.fixture
    def tool(self, tmp_path):
        from elara.tools.delegate_task import DelegateTaskTool
        return DelegateTaskTool(workspace=tmp_path)

    def test_create_task(self, tool):
        result = tool.execute(
            action="create",
            description="Process data file",
            capabilities=json.dumps(["terminal", "file_read"]),
        )
        assert result.success
        data = json.loads(result.output)
        assert data["action"] == "created"
        assert data["description"] == "Process data file"

    def test_list_tasks(self, tool):
        tool.execute(action="create", description="Task A", capabilities=json.dumps([]))
        tool.execute(action="create", description="Task B", capabilities=json.dumps([]))
        result = tool.execute(action="list")
        assert result.success
        data = json.loads(result.output)
        assert len(data) == 2

    def test_get_task(self, tool):
        r1 = tool.execute(action="create", description="Get me", capabilities=json.dumps([]))
        tid = json.loads(r1.output)["id"]
        result = tool.execute(action="get", id=tid)
        assert result.success
        data = json.loads(result.output)
        assert data["id"] == tid

    def test_wait_task_no_service(self, tool):
        r1 = tool.execute(action="create", description="Wait me", capabilities=json.dumps([]))
        tid = json.loads(r1.output)["id"]
        result = tool.execute(action="wait", id=tid, timeout=1)
        assert not result.success  # times out without execution service

    def test_cancel_task(self, tool):
        r1 = tool.execute(action="create", description="Cancel me", capabilities=json.dumps([]))
        tid = json.loads(r1.output)["id"]
        result = tool.execute(action="cancel", id=tid)
        assert result.success
        data = json.loads(result.output)
        assert data["action"] == "cancelled"

    def test_retry_task(self, tool):
        r1 = tool.execute(action="create", description="Retry me", capabilities=json.dumps([]))
        tid = json.loads(r1.output)["id"]
        tool.execute(action="cancel", id=tid)
        result = tool.execute(action="retry", id=tid)
        assert result.success
        data = json.loads(result.output)
        assert data["status"] == "pending"

    def test_create_empty_fails(self, tool):
        result = tool.execute(action="create", description="", capabilities=json.dumps([]))
        assert not result.success


# ---------------------------------------------------------------------------
# Clarify Tool Tests
# ---------------------------------------------------------------------------

class TestClarifyTool:
    @pytest.fixture
    def tool(self, tmp_path):
        from elara.tools.clarify import ClarifyTool
        return ClarifyTool(workspace=tmp_path)

    def test_ask_open(self, tool):
        result = tool.execute(
            action="ask",
            question="What format do you prefer?",
        )
        assert result.success
        data = json.loads(result.output)
        assert data["action"] == "asked"
        assert data["question"] == "What format do you prefer?"

    def test_ask_choice(self, tool):
        result = tool.execute(
            action="ask",
            question="Pick one",
            options=json.dumps(["a", "b", "c"]),
            type="choice",
        )
        assert result.success
        data = json.loads(result.output)
        assert "a" in data["options"]

    def test_ask_yesno(self, tool):
        result = tool.execute(
            action="ask",
            question="Proceed?",
            type="yesno",
        )
        assert result.success
        data = json.loads(result.output)
        assert "yes" in data["options"]

    def test_answer_question(self, tool):
        r1 = tool.execute(action="ask", question="What color?")
        cid = json.loads(r1.output)["id"]
        result = tool.execute(action="answer", id=cid, answer="blue")
        assert result.success
        data = json.loads(result.output)
        assert data["answer"] == "blue"

    def test_list_questions(self, tool):
        tool.execute(action="ask", question="Q1?")
        tool.execute(action="ask", question="Q2?")
        result = tool.execute(action="list")
        assert result.success
        data = json.loads(result.output)
        assert len(data) == 2

    def test_get_question(self, tool):
        r1 = tool.execute(action="ask", question="Q1?")
        cid = json.loads(r1.output)["id"]
        result = tool.execute(action="get", id=cid)
        assert result.success
        data = json.loads(result.output)
        assert data["question"] == "Q1?"

    def test_cancel_question(self, tool):
        r1 = tool.execute(action="ask", question="Q1?")
        cid = json.loads(r1.output)["id"]
        result = tool.execute(action="cancel", id=cid)
        assert result.success

    def test_ask_empty_fails(self, tool):
        result = tool.execute(action="ask", question="")
        assert not result.success


# ---------------------------------------------------------------------------
# Memory Tool Tests
# ---------------------------------------------------------------------------

class TestMemoryTool:
    @pytest.fixture
    def tool(self, tmp_path):
        from elara.tools.memory import MemoryTool
        return MemoryTool(workspace=tmp_path)

    def test_store(self, tool):
        result = tool.execute(
            action="store",
            content="Python 3.12 adds TOML support",
            tags=json.dumps(["python", "facts"]),
        )
        assert result.success
        data = json.loads(result.output)
        assert data["action"] == "stored"
        assert data["content"] == "Python 3.12 adds TOML support"

    def test_retrieve(self, tool):
        r1 = tool.execute(action="store", content="Remember this", tags=json.dumps(["test"]))
        mid = json.loads(r1.output)["id"]
        result = tool.execute(action="retrieve", id=mid)
        assert result.success
        data = json.loads(result.output)
        assert data["content"] == "Remember this"

    def test_search(self, tool):
        tool.execute(action="store", content="Cats are pets", tags=json.dumps(["animals"]))
        tool.execute(action="store", content="Dogs are pets", tags=json.dumps(["animals"]))
        result = tool.execute(action="search", query="pets")
        assert result.success
        data = json.loads(result.output)
        assert len(data) == 2

    def test_list(self, tool):
        tool.execute(action="store", content="Item 1", tags=json.dumps(["list"]))
        tool.execute(action="store", content="Item 2", tags=json.dumps(["list"]))
        result = tool.execute(action="list", tags=json.dumps(["list"]))
        assert result.success
        data = json.loads(result.output)
        assert len(data) == 2

    def test_update(self, tool):
        r1 = tool.execute(action="store", content="Old content", tags=json.dumps(["updatable"]))
        mid = json.loads(r1.output)["id"]
        result = tool.execute(action="update", id=mid, content="New content")
        assert result.success
        data = json.loads(result.output)
        assert data["content"] == "New content"

    def test_delete(self, tool):
        r1 = tool.execute(action="store", content="Delete me", tags=json.dumps(["temp"]))
        mid = json.loads(r1.output)["id"]
        result = tool.execute(action="delete", id=mid)
        assert result.success
        data = json.loads(result.output)
        assert data["action"] == "deleted"

    def test_tag(self, tool):
        r1 = tool.execute(action="store", content="Tag me", tags=json.dumps(["base"]))
        mid = json.loads(r1.output)["id"]
        # Pass tags as a list, not JSON string - the tool expects a list
        result = tool.execute(action="tag", id=mid, tags=["extra"])
        assert result.success
        data = json.loads(result.output)
        assert "extra" in data["tags"]

    def test_store_empty_fails(self, tool):
        result = tool.execute(action="store", content="")
        assert not result.success
