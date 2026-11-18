"""Cron job management tool for ELARA."""

from __future__ import annotations

import json
import os
import subprocess
import threading
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import requests

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema


@dataclass
class CronJob:
    """A scheduled cron job."""

    id: str
    name: str
    schedule: str  # cron expression
    command: str
    enabled: bool = True
    created_at: str = field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    last_run: str | None = None
    next_run: str | None = None
    run_count: int = 0
    workdir: str = ""
    env: dict = field(default_factory=dict)
    # Push notification fields
    push_channel: str = "log"  # 'log' or 'whatsapp'
    push_chat_id: str = ""
    push_message: str = ""  # Message template with {name}, {schedule}, {command}, {output}, {returncode}, {timestamp}


class CronjobManageTool(Tool):
    name = "cronjob_manage"
    description = (
        "Manage scheduled cron jobs: create, list, enable, disable, remove, view logs, and run now. "
        "Supports push notifications via WhatsApp when jobs complete."
    )

    def __init__(self, workspace: str | Path = ".") -> None:
        self.workspace = Path(workspace).resolve()
        self.storage_path = self.workspace / ".elara_cronjobs.json"
        self.logs_dir = self.workspace / ".elara_cron_logs"
        self._jobs: dict[str, CronJob] = {}
        self._lock = threading.RLock()
        self.logs_dir.mkdir(parents=True, exist_ok=True)
        self._load()

    def _load(self) -> None:
        if self.storage_path.exists():
            try:
                data = json.loads(self.storage_path.read_text(encoding="utf-8"))
                for job_data in data:
                    # Backward compatibility: set defaults for new fields
                    job_data.setdefault("push_channel", "log")
                    job_data.setdefault("push_chat_id", "")
                    job_data.setdefault("push_message", "")
                    job = CronJob(**job_data)
                    self._jobs[job.id] = job
            except Exception:
                pass

    def _save(self) -> None:
        try:
            data = [
                {
                    "id": job.id,
                    "name": job.name,
                    "schedule": job.schedule,
                    "command": job.command,
                    "enabled": job.enabled,
                    "created_at": job.created_at,
                    "last_run": job.last_run,
                    "next_run": job.next_run,
                    "run_count": job.run_count,
                    "workdir": job.workdir,
                    "env": job.env,
                    "push_channel": job.push_channel,
                    "push_chat_id": job.push_chat_id,
                    "push_message": job.push_message,
                }
                for job in self._jobs.values()
            ]
            self.storage_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
        except Exception:
            pass

    def _get_log_path(self, job_id: str) -> Path:
        return self.logs_dir / f"{job_id}.log"

    def _append_log(self, job_id: str, content: str) -> None:
        try:
            log_path = self._get_log_path(job_id)
            with log_path.open("a", encoding="utf-8") as f:
                f.write(f"[{datetime.now(timezone.utc).isoformat()}] {content}\n")
        except Exception:
            pass

    def _send_push_notification(
        self, job: CronJob, output: str, returncode: int
    ) -> bool:
        """Send push notification based on job configuration."""
        if job.push_channel == "whatsapp" and job.push_chat_id:
            return self._send_whatsapp_push(job, output, returncode)
        return False

    def _send_whatsapp_push(
        self, job: CronJob, output: str, returncode: int
    ) -> bool:
        """Send push notification via WhatsApp worker /send endpoint."""
        try:
            # Build message from template or use default
            timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
            if job.push_message:
                message = job.push_message.format(
                    name=job.name,
                    schedule=job.schedule,
                    command=job.command,
                    output=output[:1000] if output else "(no output)",
                    returncode=returncode,
                    timestamp=timestamp,
                )
            else:
                status = "✅ SUCCESS" if returncode == 0 else f"❌ FAILED (exit {returncode})"
                message = (
                    f"{status}\n"
                    f"Job: {job.name}\n"
                    f"Schedule: {job.schedule}\n"
                    f"Command: {job.command}\n"
                    f"Time: {timestamp}\n"
                    f"Output: {output[:500] if output else '(no output)'}"
                )

            # WhatsApp worker endpoint (requires ELARA_API_KEY or access token)
            # The worker runs on 127.0.0.1:8081 with /send endpoint
            # We need the access token - check env or settings
            access_token = os.environ.get("ELARA_WHATSAPP_ACCESS_TOKEN", "")
            if not access_token:
                # Try to get from ELARA settings
                try:
                    from elara.config import ElaraSettings
                    settings = ElaraSettings.from_environment()
                    access_token = settings.whatsapp.access_token
                except Exception:
                    pass

            if not access_token:
                self._append_log(job.id, "WhatsApp push skipped: no access token configured")
                return False

            url = "http://127.0.0.1:8081/send"
            headers = {
                "Authorization": f"Bearer {access_token}",
                "Content-Type": "application/json",
            }
            payload = {"chatId": job.push_chat_id, "message": message}

            response = requests.post(url, json=payload, headers=headers, timeout=10)
            if response.status_code == 200:
                self._append_log(job.id, f"WhatsApp push sent to {job.push_chat_id}")
                return True
            else:
                self._append_log(job.id, f"WhatsApp push failed: {response.status_code} - {response.text}")
                return False
        except Exception as exc:
            self._append_log(job.id, f"WhatsApp push error: {exc}")
            return False

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="action",
                    type="string",
                    description="Action: create, list, enable, disable, remove, logs, run_now",
                    required=True,
                ),
                ToolParameter(
                    name="id",
                    type="string",
                    description="Job ID (for enable, disable, remove, logs, run_now)",
                    required=False,
                ),
                ToolParameter(
                    name="name",
                    type="string",
                    description="Job name (for create action)",
                    required=False,
                ),
                ToolParameter(
                    name="schedule",
                    type="string",
                    description="Cron schedule expression (e.g., '0 * * * *' for hourly, '0 9 * * 1' for Monday 9am)",
                    required=False,
                ),
                ToolParameter(
                    name="command",
                    type="string",
                    description="Command to execute (for create action)",
                    required=False,
                ),
                ToolParameter(
                    name="workdir",
                    type="string",
                    description="Working directory for command (default: ELARA workspace)",
                    required=False,
                ),
                ToolParameter(
                    name="env",
                    type="object",
                    description="Environment variables as key-value object (for create action)",
                    required=False,
                ),
                ToolParameter(
                    name="push_channel",
                    type="string",
                    description="Push notification channel: 'log' (default) or 'whatsapp'",
                    required=False,
                ),
                ToolParameter(
                    name="push_chat_id",
                    type="string",
                    description="WhatsApp chat ID (JID) to send push notifications to (required if push_channel=whatsapp)",
                    required=False,
                ),
                ToolParameter(
                    name="push_message",
                    type="string",
                    description="Custom message template with placeholders: {name}, {schedule}, {command}, {output}, {returncode}, {timestamp}",
                    required=False,
                ),
                ToolParameter(
                    name="lines",
                    type="integer",
                    description="Number of log lines to return (for logs action, default: 50)",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        action: str = "",
        id: str = "",
        name: str = "",
        schedule: str = "",
        command: str = "",
        workdir: str = "",
        env: dict | None = None,
        push_channel: str = "log",
        push_chat_id: str = "",
        push_message: str = "",
        lines: int = 50,
        **arguments: Any,
    ) -> ToolResult:
        action = action.lower().strip()

        if action == "create":
            return self._create(name, schedule, command, workdir, env, push_channel, push_chat_id, push_message)
        elif action == "list":
            return self._list()
        elif action == "enable":
            return self._enable(id)
        elif action == "disable":
            return self._disable(id)
        elif action == "remove":
            return self._remove(id)
        elif action == "logs":
            return self._logs(id, lines)
        elif action == "run_now":
            return self._run_now(id)
        else:
            return ToolResult(
                success=False,
                output="",
                error=f"Unknown action: {action}. Valid: create, list, enable, disable, remove, logs, run_now",
            )

    def _create(
        self,
        name: str,
        schedule: str,
        command: str,
        workdir: str,
        env: dict | None,
        push_channel: str,
        push_chat_id: str,
        push_message: str,
    ) -> ToolResult:
        if not name.strip():
            return ToolResult(success=False, output="", error="Name cannot be empty")
        if not schedule.strip():
            return ToolResult(success=False, output="", error="Schedule cannot be empty")
        if not command.strip():
            return ToolResult(success=False, output="", error="Command cannot be empty")

        # Validate push_channel
        if push_channel not in ("log", "whatsapp"):
            return ToolResult(
                success=False,
                output="",
                error="push_channel must be 'log' or 'whatsapp'",
            )

        # Validate push_chat_id if whatsapp
        if push_channel == "whatsapp" and not push_chat_id.strip():
            return ToolResult(
                success=False,
                output="",
                error="push_chat_id is required when push_channel=whatsapp",
            )

        # Validate cron expression (basic check)
        parts = schedule.strip().split()
        if len(parts) != 5:
            return ToolResult(
                success=False, output="", error="Schedule must be a 5-field cron expression"
            )

        # Resolve workdir
        if workdir:
            try:
                wd = (self.workspace / workdir).resolve()
                wd.relative_to(self.workspace)
            except (OSError, ValueError):
                return ToolResult(
                    success=False, output="", error="Workdir must be within ELARA workspace"
                )
        else:
            wd = self.workspace

        job = CronJob(
            id=str(uuid.uuid4())[:8],
            name=name.strip(),
            schedule=schedule.strip(),
            command=command.strip(),
            workdir=str(wd),
            env=env or {},
            push_channel=push_channel,
            push_chat_id=push_chat_id.strip(),
            push_message=push_message.strip(),
        )

        with self._lock:
            self._jobs[job.id] = job
            self._save()

        return ToolResult(
            success=True,
            output=json.dumps(
                {
                    "action": "created",
                    "id": job.id,
                    "name": job.name,
                    "schedule": job.schedule,
                    "command": job.command,
                    "enabled": job.enabled,
                    "push_channel": job.push_channel,
                    "push_chat_id": job.push_chat_id,
                },
                indent=2,
            ),
        )

    def _list(self) -> ToolResult:
        with self._lock:
            result = [
                {
                    "id": job.id,
                    "name": job.name,
                    "schedule": job.schedule,
                    "command": job.command,
                    "enabled": job.enabled,
                    "created_at": job.created_at,
                    "last_run": job.last_run,
                    "next_run": job.next_run,
                    "run_count": job.run_count,
                    "workdir": job.workdir,
                    "push_channel": job.push_channel,
                    "push_chat_id": job.push_chat_id,
                }
                for job in self._jobs.values()
            ]

        return ToolResult(success=True, output=json.dumps(result, indent=2))

    def _enable(self, id: str) -> ToolResult:
        if not id.strip():
            return ToolResult(success=False, output="", error="ID required for enable")

        with self._lock:
            job = self._jobs.get(id)
            if not job:
                return ToolResult(success=False, output="", error=f"Job not found: {id}")

            if job.enabled:
                return ToolResult(
                    success=True,
                    output=json.dumps(
                        {"action": "already_enabled", "id": id, "name": job.name}, indent=2
                    ),
                )

            job.enabled = True
            self._save()

        return ToolResult(
            success=True,
            output=json.dumps({"action": "enabled", "id": id, "name": job.name}, indent=2),
        )

    def _disable(self, id: str) -> ToolResult:
        if not id.strip():
            return ToolResult(success=False, output="", error="ID required for disable")

        with self._lock:
            job = self._jobs.get(id)
            if not job:
                return ToolResult(success=False, output="", error=f"Job not found: {id}")

            if not job.enabled:
                return ToolResult(
                    success=True,
                    output=json.dumps(
                        {"action": "already_disabled", "id": id, "name": job.name}, indent=2
                    ),
                )

            job.enabled = False
            self._save()

        return ToolResult(
            success=True,
            output=json.dumps({"action": "disabled", "id": id, "name": job.name}, indent=2),
        )

    def _remove(self, id: str) -> ToolResult:
        if not id.strip():
            return ToolResult(success=False, output="", error="ID required for remove")

        with self._lock:
            job = self._jobs.pop(id, None)
            if not job:
                return ToolResult(success=False, output="", error=f"Job not found: {id}")
            self._save()

        # Remove log file
        try:
            log_path = self._get_log_path(id)
            if log_path.exists():
                log_path.unlink()
        except Exception:
            pass

        return ToolResult(
            success=True,
            output=json.dumps({"action": "removed", "id": id, "name": job.name}, indent=2),
        )

    def _logs(self, id: str, lines: int) -> ToolResult:
        if not id.strip():
            return ToolResult(success=False, output="", error="ID required for logs")

        with self._lock:
            job = self._jobs.get(id)
            if not job:
                return ToolResult(success=False, output="", error=f"Job not found: {id}")

        log_path = self._get_log_path(id)
        if not log_path.exists():
            return ToolResult(
                success=True,
                output=json.dumps({"job_id": id, "logs": ""}, indent=2),
            )

        try:
            content = log_path.read_text(encoding="utf-8", errors="replace")
            log_lines = content.strip().split("\n")
            if lines > 0 and len(log_lines) > lines:
                log_lines = log_lines[-lines:]
            return ToolResult(
                success=True,
                output=json.dumps({"job_id": id, "logs": "\n".join(log_lines)}, indent=2),
            )
        except Exception as exc:
            return ToolResult(success=False, output="", error=f"Failed to read logs: {exc}")

    def _run_now(self, id: str) -> ToolResult:
        if not id.strip():
            return ToolResult(success=False, output="", error="ID required for run_now")

        with self._lock:
            job = self._jobs.get(id)
            if not job:
                return ToolResult(success=False, output="", error=f"Job not found: {id}")

        # Run command in background
        env = dict(os.environ)
        env.update(job.env)

        try:
            self._append_log(job.id, f"Manual run started: {job.command}")
            result = subprocess.run(
                job.command,
                shell=True,
                cwd=job.workdir,
                env=env,
                capture_output=True,
                text=True,
                timeout=300,
            )
            job.last_run = datetime.now(timezone.utc).isoformat()
            job.run_count += 1
            self._save()

            self._append_log(job.id, f"Exit code: {result.returncode}")
            if result.stdout:
                self._append_log(job.id, f"STDOUT:\n{result.stdout}")
            if result.stderr:
                self._append_log(job.id, f"STDERR:\n{result.stderr}")

            # Send push notification if configured
            combined_output = ""
            if result.stdout:
                combined_output += result.stdout
            if result.stderr:
                if combined_output:
                    combined_output += "\n"
                combined_output += result.stderr
            self._send_push_notification(job, combined_output, result.returncode)

            return ToolResult(
                success=True,
                output=json.dumps(
                    {
                        "action": "run_now",
                        "id": job.id,
                        "returncode": result.returncode,
                        "stdout": result.stdout,
                        "stderr": result.stderr,
                        "push_sent": job.push_channel == "whatsapp" and bool(job.push_chat_id),
                    },
                    indent=2,
                ),
            )
        except subprocess.TimeoutExpired:
            self._append_log(job.id, "TIMEOUT after 300 seconds")
            return ToolResult(
                success=False,
                output=json.dumps(
                    {"action": "run_now", "id": job.id, "error": "Timeout after 300 seconds"},
                    indent=2,
                ),
            )
        except Exception as exc:
            self._append_log(job.id, f"ERROR: {exc}")
            return ToolResult(success=False, output="", error=f"Execution failed: {exc}")

    def run_scheduled(self, job_id: str) -> ToolResult:
        """Run a job as part of scheduled execution (called by cron daemon).
        Returns ToolResult with execution details and sends push notification if configured.
        """
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return ToolResult(success=False, output="", error=f"Job not found: {job_id}")

            if not job.enabled:
                return ToolResult(success=False, output="", error=f"Job {job_id} is disabled")

        # Run command
        env = dict(os.environ)
        env.update(job.env)

        try:
            self._append_log(job.id, f"Scheduled run started: {job.command}")
            result = subprocess.run(
                job.command,
                shell=True,
                cwd=job.workdir,
                env=env,
                capture_output=True,
                text=True,
                timeout=300,
            )

            with self._lock:
                job = self._jobs.get(job_id)
                if job:
                    job.last_run = datetime.now(timezone.utc).isoformat()
                    job.run_count += 1
                    self._save()

            self._append_log(job_id, f"Exit code: {result.returncode}")
            if result.stdout:
                self._append_log(job_id, f"STDOUT:\n{result.stdout}")
            if result.stderr:
                self._append_log(job_id, f"STDERR:\n{result.stderr}")

            # Send push notification if configured
            combined_output = ""
            if result.stdout:
                combined_output += result.stdout
            if result.stderr:
                if combined_output:
                    combined_output += "\n"
                combined_output += result.stderr
            with self._lock:
                job = self._jobs.get(job_id)
                if job:
                    self._send_push_notification(job, combined_output, result.returncode)

            return ToolResult(
                success=True,
                output=json.dumps(
                    {
                        "action": "scheduled_run",
                        "id": job_id,
                        "returncode": result.returncode,
                        "stdout": result.stdout,
                        "stderr": result.stderr,
                        "push_sent": job is not None and job.push_channel == "whatsapp" and bool(job.push_chat_id),
                    },
                    indent=2,
                ),
            )
        except subprocess.TimeoutExpired:
            self._append_log(job_id, "TIMEOUT after 300 seconds")
            return ToolResult(
                success=False,
                output=json.dumps(
                    {"action": "scheduled_run", "id": job_id, "error": "Timeout after 300 seconds"},
                    indent=2,
                ),
            )
        except Exception as exc:
            self._append_log(job_id, f"ERROR: {exc}")
            return ToolResult(success=False, output="", error=f"Execution failed: {exc}")


# Cron daemon would be a separate background service
# This tool manages the job definitions; a separate scheduler runs them