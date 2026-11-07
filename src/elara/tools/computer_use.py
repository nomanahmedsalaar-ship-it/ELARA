"""Computer use tool for ELARA - desktop control via X11/Xvfb."""

from __future__ import annotations

import base64
import json
import os
import subprocess
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from elara.tools.base import Tool, ToolResult
from elara.tools.schema import ToolParameter, ToolSchema


@dataclass
class ScreenRegion:
    x: int
    y: int
    width: int
    height: int


@dataclass
class ComputerSession:
    """A computer use session."""

    id: str
    display: str
    width: int
    height: int
    started_at: float
    _xvfb_proc: subprocess.Popen | None = field(default=None, repr=False)
    _vnc_proc: subprocess.Popen | None = field(default=None, repr=False)

    def is_running(self) -> bool:
        if self._xvfb_proc:
            return self._xvfb_proc.poll() is None
        return False


class ComputerUseTool(Tool):
    name = "computer_use"
    description = (
        "Control a virtual desktop: start session, take screenshots, "
        "move/click mouse, type keys, scroll, and run commands. "
        "Uses Xvfb + xdotool + scrot for headless operation."
    )

    def __init__(self, workspace: str | Path = ".") -> None:
        self.workspace = Path(workspace).resolve()
        self.sessions_dir = self.workspace / ".elara_computer_sessions"
        self.sessions_dir.mkdir(parents=True, exist_ok=True)
        self._sessions: dict[str, ComputerSession] = {}
        self._lock = threading.RLock()

    @property
    def schema(self) -> ToolSchema:
        return ToolSchema(
            name=self.name,
            description=self.description,
            parameters=(
                ToolParameter(
                    name="action",
                    type="string",
                    description=(
                        "Action: start_session, end_session, screenshot, "
                        "mouse_move, mouse_click, mouse_drag, key_press, "
                        "type_text, scroll, run_command, list_sessions"
                    ),
                    required=True,
                ),
                ToolParameter(
                    name="session_id",
                    type="string",
                    description="Session ID (required for all except start_session and list_sessions)",
                    required=False,
                ),
                ToolParameter(
                    name="width",
                    type="integer",
                    description="Screen width (for start_session, default: 1920)",
                    required=False,
                ),
                ToolParameter(
                    name="height",
                    type="integer",
                    description="Screen height (for start_session, default: 1080)",
                    required=False,
                ),
                ToolParameter(
                    name="x",
                    type="integer",
                    description="X coordinate (for mouse_move, mouse_click, mouse_drag)",
                    required=False,
                ),
                ToolParameter(
                    name="y",
                    type="integer",
                    description="Y coordinate (for mouse_move, mouse_click, mouse_drag)",
                    required=False,
                ),
                ToolParameter(
                    name="button",
                    type="string",
                    description="Mouse button (left, right, middle, default: left)",
                    required=False,
                ),
                ToolParameter(
                    name="clicks",
                    type="integer",
                    description="Number of clicks (default: 1)",
                    required=False,
                ),
                ToolParameter(
                    name="keys",
                    type="string",
                    description="Keys to press (e.g., 'Return', 'ctrl+c', 'a')",
                    required=False,
                ),
                ToolParameter(
                    name="text",
                    type="string",
                    description="Text to type",
                    required=False,
                ),
                ToolParameter(
                    name="direction",
                    type="string",
                    description="Scroll direction (up, down, left, right)",
                    required=False,
                ),
                ToolParameter(
                    name="amount",
                    type="integer",
                    description="Scroll amount (default: 3)",
                    required=False,
                ),
                ToolParameter(
                    name="command",
                    type="string",
                    description="Command to run in session",
                    required=False,
                ),
                ToolParameter(
                    name="format",
                    type="string",
                    description="Screenshot format (png, jpg, base64, default: base64)",
                    required=False,
                ),
            ),
        )

    def execute(
        self,
        action: str = "",
        session_id: str = "",
        width: int = 1920,
        height: int = 1080,
        x: int = 0,
        y: int = 0,
        button: str = "left",
        clicks: int = 1,
        keys: str = "",
        text: str = "",
        direction: str = "down",
        amount: int = 3,
        command: str = "",
        format: str = "base64",
        **arguments: Any,
    ) -> ToolResult:
        action = action.lower().strip()

        if action == "start_session":
            return self._start_session(width, height)
        elif action == "end_session":
            return self._end_session(session_id)
        elif action == "list_sessions":
            return self._list_sessions()
        elif action == "screenshot":
            return self._screenshot(session_id, format)
        elif action == "mouse_move":
            return self._mouse_move(session_id, x, y)
        elif action == "mouse_click":
            return self._mouse_click(session_id, x, y, button, clicks)
        elif action == "mouse_drag":
            return self._mouse_drag(session_id, x, y)
        elif action == "key_press":
            return self._key_press(session_id, keys)
        elif action == "type_text":
            return self._type_text(session_id, text)
        elif action == "scroll":
            return self._scroll(session_id, direction, amount)
        elif action == "run_command":
            return self._run_command(session_id, command)
        else:
            return ToolResult(
                success=False,
                output="",
                error=(
                    f"Unknown action: {action}. Valid: start_session, end_session, "
                    "list_sessions, screenshot, mouse_move, mouse_click, mouse_drag, "
                    "key_press, type_text, scroll, run_command"
                ),
            )

    def _check_session(self, session_id: str) -> ComputerSession | None:
        with self._lock:
            session = self._sessions.get(session_id)
        if not session:
            return None
        if not session.is_running():
            return None
        return session

    def _start_session(self, width: int, height: int) -> ToolResult:
        # Check for required tools
        for tool in ["Xvfb", "xdotool", "scrot", "x11vnc"]:
            if not self._which(tool):
                return ToolResult(
                    success=False,
                    output="",
                    error=f"Required tool not found: {tool}. Install: xvfb xdotool scrot x11vnc",
                )

        # Find free display
        display_num = 99
        while display_num < 200:
            if not Path(f"/tmp/.X{display_num}-lock").exists():
                break
            display_num += 1
        else:
            return ToolResult(success=False, output="", error="No free X display found")

        display = f":{display_num}"
        session_id = str(uuid.uuid4())[:8]

        try:
            # Start Xvfb
            xvfb = subprocess.Popen(
                ["Xvfb", display, "-screen", "0", f"{width}x{height}x24", "-ac"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

            # Wait for Xvfb to be ready
            time.sleep(0.5)

            # Set DISPLAY
            env = dict(os.environ)
            env["DISPLAY"] = display

            # Start window manager (optional, for better compatibility)
            subprocess.run(
                ["openbox", "--replace"],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )

            session = ComputerSession(
                id=session_id,
                display=display,
                width=width,
                height=height,
                started_at=time.time(),
                _xvfb_proc=xvfb,
            )

            with self._lock:
                self._sessions[session_id] = session

            return ToolResult(
                success=True,
                output=json.dumps(
                    {
                        "session_id": session_id,
                        "display": display,
                        "width": width,
                        "height": height,
                        "status": "started",
                    },
                    indent=2,
                ),
            )
        except Exception as exc:
            return ToolResult(success=False, output="", error=f"Failed to start session: {exc}")

    def _end_session(self, session_id: str) -> ToolResult:
        if not session_id.strip():
            return ToolResult(success=False, output="", error="session_id required")

        with self._lock:
            session = self._sessions.pop(session_id, None)

        if not session:
            return ToolResult(success=False, output="", error=f"Session not found: {session_id}")

        # Terminate Xvfb
        if session._xvfb_proc:
            session._xvfb_proc.terminate()
            try:
                session._xvfb_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                session._xvfb_proc.kill()

        if session._vnc_proc:
            session._vnc_proc.terminate()
            try:
                session._vnc_proc.wait(timeout=5)
            except subprocess.TimeoutExpired:
                session._vnc_proc.kill()

        return ToolResult(
            success=True,
            output=json.dumps({"session_id": session_id, "status": "ended"}, indent=2),
        )

    def _list_sessions(self) -> ToolResult:
        with self._lock:
            result = [
                {
                    "session_id": s.id,
                    "display": s.display,
                    "width": s.width,
                    "height": s.height,
                    "started_at": s.started_at,
                    "running": s.is_running(),
                }
                for s in self._sessions.values()
            ]

        return ToolResult(success=True, output=json.dumps(result, indent=2))

    def _screenshot(self, session_id: str, format: str) -> ToolResult:
        session = self._check_session(session_id)
        if not session:
            return ToolResult(
                success=False, output="", error=f"Session not found or not running: {session_id}"
            )

        env = dict(os.environ)
        env["DISPLAY"] = session.display

        timestamp = int(time.time() * 1000)
        screenshot_path = self.sessions_dir / f"{session_id}_{timestamp}.png"

        try:
            subprocess.run(
                ["scrot", "-z", str(screenshot_path)],
                env=env,
                check=True,
                timeout=10,
            )

            if format == "base64":
                with open(screenshot_path, "rb") as f:
                    b64 = base64.b64encode(f.read()).decode("ascii")
                return ToolResult(
                    success=True,
                    output=json.dumps(
                        {
                            "session_id": session_id,
                            "format": "base64",
                            "data": b64,
                            "width": session.width,
                            "height": session.height,
                        },
                        indent=2,
                    ),
                )
            elif format == "path":
                return ToolResult(
                    success=True,
                    output=json.dumps(
                        {
                            "session_id": session_id,
                            "format": "path",
                            "path": str(screenshot_path),
                            "width": session.width,
                            "height": session.height,
                        },
                        indent=2,
                    ),
                )
            else:
                return ToolResult(
                    success=True,
                    output=json.dumps(
                        {
                            "session_id": session_id,
                            "format": "file",
                            "path": str(screenshot_path),
                            "width": session.width,
                            "height": session.height,
                        },
                        indent=2,
                    ),
                )
        except Exception as exc:
            return ToolResult(success=False, output="", error=f"Screenshot failed: {exc}")

    def _mouse_move(self, session_id: str, x: int, y: int) -> ToolResult:
        session = self._check_session(session_id)
        if not session:
            return ToolResult(
                success=False, output="", error=f"Session not found or not running: {session_id}"
            )

        env = dict(os.environ)
        env["DISPLAY"] = session.display

        try:
            subprocess.run(
                ["xdotool", "mousemove", str(x), str(y)],
                env=env,
                check=True,
                timeout=5,
            )
            return ToolResult(
                success=True,
                output=json.dumps(
                    {"session_id": session_id, "action": "mouse_move", "x": x, "y": y}, indent=2
                ),
            )
        except Exception as exc:
            return ToolResult(success=False, output="", error=f"Mouse move failed: {exc}")

    def _mouse_click(
        self, session_id: str, x: int, y: int, button: str, clicks: int
    ) -> ToolResult:
        session = self._check_session(session_id)
        if not session:
            return ToolResult(
                success=False, output="", error=f"Session not found or not running: {session_id}"
            )

        env = dict(os.environ)
        env["DISPLAY"] = session.display

        button_map = {"left": "1", "right": "3", "middle": "2"}
        btn = button_map.get(button.lower(), "1")

        try:
            # Move then click
            subprocess.run(
                ["xdotool", "mousemove", str(x), str(y), "click", "--repeat", str(clicks), btn],
                env=env,
                check=True,
                timeout=5,
            )
            return ToolResult(
                success=True,
                output=json.dumps(
                    {
                        "session_id": session_id,
                        "action": "mouse_click",
                        "x": x,
                        "y": y,
                        "button": button,
                        "clicks": clicks,
                    },
                    indent=2,
                ),
            )
        except Exception as exc:
            return ToolResult(success=False, output="", error=f"Mouse click failed: {exc}")

    def _mouse_drag(self, session_id: str, x: int, y: int) -> ToolResult:
        session = self._check_session(session_id)
        if not session:
            return ToolResult(
                success=False, output="", error=f"Session not found or not running: {session_id}"
            )

        env = dict(os.environ)
        env["DISPLAY"] = session.display

        try:
            # xdotool mousedown, mousemove, mouseup
            subprocess.run(
                ["xdotool", "mousedown", "1", "mousemove", str(x), str(y), "mouseup", "1"],
                env=env,
                check=True,
                timeout=5,
            )
            return ToolResult(
                success=True,
                output=json.dumps(
                    {
                        "session_id": session_id,
                        "action": "mouse_drag",
                        "x": x,
                        "y": y,
                    },
                    indent=2,
                ),
            )
        except Exception as exc:
            return ToolResult(success=False, output="", error=f"Mouse drag failed: {exc}")

    def _key_press(self, session_id: str, keys: str) -> ToolResult:
        session = self._check_session(session_id)
        if not session:
            return ToolResult(
                success=False, output="", error=f"Session not found or not running: {session_id}"
            )

        if not keys.strip():
            return ToolResult(success=False, output="", error="Keys cannot be empty")

        env = dict(os.environ)
        env["DISPLAY"] = session.display

        try:
            subprocess.run(
                ["xdotool", "key", keys],
                env=env,
                check=True,
                timeout=5,
            )
            return ToolResult(
                success=True,
                output=json.dumps(
                    {"session_id": session_id, "action": "key_press", "keys": keys}, indent=2
                ),
            )
        except Exception as exc:
            return ToolResult(success=False, output="", error=f"Key press failed: {exc}")

    def _type_text(self, session_id: str, text: str) -> ToolResult:
        session = self._check_session(session_id)
        if not session:
            return ToolResult(
                success=False, output="", error=f"Session not found or not running: {session_id}"
            )

        if not text.strip():
            return ToolResult(success=False, output="", error="Text cannot be empty")

        env = dict(os.environ)
        env["DISPLAY"] = session.display

        try:
            # Use xdotool type with delay
            subprocess.run(
                ["xdotool", "type", "--delay", "10", text],
                env=env,
                check=True,
                timeout=30,
            )
            return ToolResult(
                success=True,
                output=json.dumps(
                    {"session_id": session_id, "action": "type_text", "length": len(text)}, indent=2
                ),
            )
        except Exception as exc:
            return ToolResult(success=False, output="", error=f"Type text failed: {exc}")

    def _scroll(self, session_id: str, direction: str, amount: int) -> ToolResult:
        session = self._check_session(session_id)
        if not session:
            return ToolResult(
                success=False, output="", error=f"Session not found or not running: {session_id}"
            )

        env = dict(os.environ)
        env["DISPLAY"] = session.display

        # xdotool uses button 4 (up), 5 (down), 6 (left), 7 (right)
        button_map = {"up": "4", "down": "5", "left": "6", "right": "7"}
        btn = button_map.get(direction.lower(), "5")

        try:
            for _ in range(amount):
                subprocess.run(
                    ["xdotool", "click", btn],
                    env=env,
                    check=True,
                    timeout=5,
                )
            return ToolResult(
                success=True,
                output=json.dumps(
                    {
                        "session_id": session_id,
                        "action": "scroll",
                        "direction": direction,
                        "amount": amount,
                    },
                    indent=2,
                ),
            )
        except Exception as exc:
            return ToolResult(success=False, output="", error=f"Scroll failed: {exc}")

    def _run_command(self, session_id: str, command: str) -> ToolResult:
        session = self._check_session(session_id)
        if not session:
            return ToolResult(
                success=False, output="", error=f"Session not found or not running: {session_id}"
            )

        if not command.strip():
            return ToolResult(success=False, output="", error="Command cannot be empty")

        env = dict(os.environ)
        env["DISPLAY"] = session.display

        try:
            result = subprocess.run(
                command,
                shell=True,
                env=env,
                capture_output=True,
                text=True,
                timeout=60,
            )
            return ToolResult(
                success=True,
                output=json.dumps(
                    {
                        "session_id": session_id,
                        "command": command,
                        "returncode": result.returncode,
                        "stdout": result.stdout,
                        "stderr": result.stderr,
                    },
                    indent=2,
                ),
            )
        except subprocess.TimeoutExpired:
            return ToolResult(
                success=False, output="", error="Command timed out after 60 seconds"
            )
        except Exception as exc:
            return ToolResult(success=False, output="", error=f"Command failed: {exc}")

    def _which(self, tool: str) -> bool:
        """Check if a command exists."""
        try:
            subprocess.run(
                ["which", tool], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True
            )
            return True
        except subprocess.CalledProcessError:
            return False