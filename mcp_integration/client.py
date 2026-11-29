"""Stdio MCP client for the garden-plans server.

Discovery and tool calls go through the official MCP SDK. They are not local
function calls. The session starts one server process and stops it on close.
"""
from __future__ import annotations

import asyncio
import os
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any

from permissions.policy import MCP_READ_REASONS, check_tool
from tracing import utc_now

PROJECT_ROOT = Path(__file__).resolve().parent.parent
MCP_TOOL_NAMES = frozenset(MCP_READ_REASONS)
_BLOCKED_ENV = {"OPENAI_API_KEY", "OPENAI_BASE_URL", "OPENAI_MODEL"}


def list_mcp_tools(
    plans_dir: str | Path | None = None,
    timeout: float | None = None,
) -> list[dict[str, Any]]:
    """Connect to the local garden-plans server and return the tools it lists."""
    session = GardenPlansSession(plans_dir=plans_dir, timeout=timeout)
    try:
        discovered = session.start()
    finally:
        session.close()
    if discovered.get("status") != "ok":
        error = discovered.get("error") or {}
        message = error.get("message") if isinstance(error, dict) else None
        raise RuntimeError(message or "MCP discovery failed")
    tools = discovered.get("tools")
    if not isinstance(tools, list):
        raise RuntimeError("MCP discovery returned no tool list")
    return tools


class GardenPlansSession:
    """One local stdio session. start() discovers tools; close() stops the process."""

    def __init__(
        self,
        plans_dir: str | Path | None = None,
        timeout: float | None = None,
        command: list[str] | None = None,
        extra_env: dict[str, str] | None = None,
        startup_timeout: float | None = None,
    ) -> None:
        self.call_timeout = _positive(timeout, _positive(os.getenv("MCP_TIMEOUT_SECONDS"), 10.0))
        self.startup_timeout = _positive(startup_timeout, max(self.call_timeout, 15.0))
        self._plans_dir = None if plans_dir is None else Path(plans_dir)
        self._extra_env = extra_env or {}
        if command:
            self._command = command[0]
            self._args = command[1:]
        else:
            self._command = sys.executable
            self._args = ["-m", "mcp_integration.server"]
        self.server_label = _server_label(self._command, self._args)
        self.offered_schemas: list[dict[str, Any]] = []
        self.discovery: dict[str, Any] | None = None
        self._plans_label = "garden_plans"
        self._params: Any = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._thread: threading.Thread | None = None
        self._ready: asyncio.Future | None = None
        self._stop: asyncio.Event | None = None
        self._session: Any = None
        self._stdio_client: Any = None
        self._ClientSession: Any = None
        self._closed = False
        self._closing = False
        self._broken = False
        self._open_done = True
        self._pids_before: set[int] = set()

    def start(self) -> dict[str, Any]:
        """Discover tools. MCP failures become an error event and do not raise."""
        timestamp = utc_now()
        started = time.perf_counter()
        try:
            event = self._connect()
        except Exception as exc:
            event = _failure_event(self.server_label, self._plans_label, exc)
            self.close()
        event["timestamp"] = timestamp
        event["duration_ms"] = round((time.perf_counter() - started) * 1000, 1)
        self.discovery = event
        return event

    def call_tool(self, name: str, arguments: dict | None) -> dict[str, Any]:
        """Call one allow-listed tool. Failures return an error object, not invented plan data."""
        started = time.perf_counter()
        if name not in MCP_TOOL_NAMES:
            result = {
                "ok": False,
                "error": "mcp_tool_rejected",
                "message": "That MCP tool is not on the read-only allow list.",
            }
        elif (
            self._closed
            or self._broken
            or self._session is None
            or self._loop is None
            or not self._loop.is_running()
        ):
            result = {
                "ok": False,
                "error": "mcp_unavailable",
                "message": "The garden-plan MCP server is not available.",
            }
        else:
            future = asyncio.run_coroutine_threadsafe(
                self._invoke(name, arguments if isinstance(arguments, dict) else {}),
                self._loop,
            )
            try:
                result = future.result(timeout=self.call_timeout + 1)
            except TimeoutError:
                self._broken = True
                future.cancel()
                result = {"ok": False, "error": "mcp_timeout", "message": "The MCP tool call timed out."}
            except Exception as exc:
                self._broken = True
                result = {
                    "ok": False,
                    "error": "mcp_unavailable",
                    "message": _clip(str(exc)) or "The MCP tool call failed.",
                }
        if not isinstance(result, dict):
            result = {
                "ok": False,
                "error": "malformed_mcp_response",
                "message": "MCP tool returned a response that is not an object.",
            }
        status = "ok" if result.get("ok") is True else "error"
        return {
            "result": result,
            "duration_ms": round((time.perf_counter() - started) * 1000, 1),
            "status": status,
        }

    def close(self) -> None:
        """Stop the server process. A second close does nothing."""
        if self._closed:
            return
        self._closed = True
        self._closing = True
        self._broken = True
        loop = self._loop
        thread = self._thread
        if loop is not None and loop.is_running():
            try:
                loop.call_soon_threadsafe(self._signal_stop)
            except RuntimeError:
                pass
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline and not self._open_done:
                time.sleep(0.02)
            if loop.is_running():
                try:
                    loop.call_soon_threadsafe(self._force_stop)
                except RuntimeError:
                    pass
        if thread is not None:
            thread.join(timeout=3)
        for pid in self._leftover_pids():
            _terminate_pid(pid)
        if loop is not None and not loop.is_running() and not loop.is_closed():
            loop.close()

    def _connect(self) -> dict[str, Any]:
        try:
            from mcp import ClientSession
            from mcp.client.stdio import StdioServerParameters, stdio_client
        except ImportError as exc:
            raise RuntimeError("The MCP SDK is not installed.") from exc
        plans = self._resolve_plans_dir()
        self._plans_label = _plans_label(plans)
        env = {"PYTHONUNBUFFERED": "1", "GARDEN_PLANS_DIR": str(plans)}
        for key, value in self._extra_env.items():
            if key in _BLOCKED_ENV:
                continue
            env[str(key)] = str(value)
        self._ClientSession = ClientSession
        self._stdio_client = stdio_client
        self._params = StdioServerParameters(
            command=self._command,
            args=self._args,
            env=env,
            cwd=str(PROJECT_ROOT),
        )
        self._pids_before = set(_matching_pids(self.server_label))
        self._loop = asyncio.new_event_loop()
        self._ready = self._loop.create_future()
        self._open_done = False
        self._thread = threading.Thread(target=self._thread_main, name="garden-plans-mcp", daemon=True)
        self._thread.start()
        self._wait_until_running()
        asyncio.run_coroutine_threadsafe(self._open(), self._loop)
        return self._wait_future(self._ready, self.startup_timeout)

    def _resolve_plans_dir(self) -> Path:
        if self._plans_dir is not None:
            return self._plans_dir.expanduser().resolve()
        configured = os.environ.get("GARDEN_PLANS_DIR", "").strip()
        if configured:
            return Path(configured).expanduser().resolve()
        return (PROJECT_ROOT / "data" / "garden_plans").resolve()

    def _thread_main(self) -> None:
        assert self._loop is not None
        asyncio.set_event_loop(self._loop)
        try:
            self._loop.run_forever()
        finally:
            self._open_done = True

    def _wait_until_running(self) -> None:
        assert self._loop is not None
        for _ in range(100):
            if self._loop.is_running():
                return
            time.sleep(0.01)
        raise TimeoutError("MCP client loop did not start.")

    def _wait_future(self, fut: asyncio.Future, timeout: float) -> dict[str, Any]:
        done = threading.Event()
        outcome: dict[str, Any] = {}

        def _finish(finished: asyncio.Future) -> None:
            try:
                outcome["value"] = finished.result()
            except Exception as exc:
                outcome["error"] = exc
            done.set()

        def _arm() -> None:
            if fut.done():
                _finish(fut)
            else:
                fut.add_done_callback(_finish)

        assert self._loop is not None
        self._loop.call_soon_threadsafe(_arm)
        if not done.wait(timeout):
            raise TimeoutError("MCP server startup timed out.")
        if "error" in outcome:
            raise outcome["error"]
        value = outcome.get("value")
        if not isinstance(value, dict):
            raise RuntimeError("MCP discovery returned a response that is not an object.")
        return value

    async def _open(self) -> None:
        self._stop = asyncio.Event()
        self._open_done = False
        if self._closing:
            if self._ready is not None and not self._ready.done():
                self._ready.set_exception(RuntimeError("MCP session closed during startup."))
            return
        try:
            async with self._stdio_client(self._params) as (read, write):
                async with self._ClientSession(read, write) as session:
                    if self._closing:
                        return
                    await asyncio.wait_for(session.initialize(), timeout=self.startup_timeout)
                    listed = await asyncio.wait_for(self._list_all(session), timeout=self.startup_timeout)
                    records, offered = _classify(listed)
                    self.offered_schemas = offered
                    self._session = session
                    if self._ready is not None and not self._ready.done():
                        self._ready.set_result(_success_event(self.server_label, self._plans_label, records))
                    await self._stop.wait()
        except asyncio.CancelledError:
            if self._ready is not None and not self._ready.done():
                self._ready.cancel()
            raise
        except Exception as exc:
            if self._ready is not None and not self._ready.done():
                self._ready.set_exception(exc)
        finally:
            self._session = None
            self._open_done = True

    async def _list_all(self, session: Any) -> list[Any]:
        tools: list[Any] = []
        cursor = None
        for _ in range(5):
            page = await session.list_tools(cursor=cursor)
            tools.extend(page.tools or [])
            cursor = getattr(page, "nextCursor", None)
            if not cursor:
                break
        return tools

    async def _invoke(self, name: str, arguments: dict) -> dict[str, Any]:
        if self._broken or self._session is None:
            return {
                "ok": False,
                "error": "mcp_unavailable",
                "message": "The garden-plan MCP server is not available.",
            }
        try:
            from datetime import timedelta

            from mcp.shared.exceptions import McpError

            result = await asyncio.wait_for(
                self._session.call_tool(
                    name,
                    arguments,
                    read_timeout_seconds=timedelta(seconds=self.call_timeout),
                ),
                timeout=self.call_timeout + 0.25,
            )
        except TimeoutError:
            self._broken = True
            return {"ok": False, "error": "mcp_timeout", "message": "The MCP tool call timed out."}
        except McpError as exc:
            if _is_timeout(exc):
                self._broken = True
                return {"ok": False, "error": "mcp_timeout", "message": "The MCP tool call timed out."}
            return {"ok": False, "error": "mcp_tool_error", "message": _clip(str(exc)) or "MCP tool returned an error."}
        except Exception as exc:
            self._broken = True
            return {
                "ok": False,
                "error": "mcp_unavailable",
                "message": _clip(str(exc)) or "The MCP tool call failed.",
            }
        return _normalize(name, result)

    def _signal_stop(self) -> None:
        if self._stop is not None and not self._stop.is_set():
            self._stop.set()

    def _force_stop(self) -> None:
        loop = self._loop
        if loop is None:
            return
        for task in asyncio.all_tasks(loop):
            task.cancel()
        loop.stop()

    def _leftover_pids(self) -> list[int]:
        return [pid for pid in _matching_pids(self.server_label) if pid not in self._pids_before]


def _classify(tools: list[Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    records: list[dict[str, Any]] = []
    offered: list[dict[str, Any]] = []
    seen: set[str] = set()
    for tool in tools:
        name = str(getattr(tool, "name", "") or "")
        if not name or name in seen:
            continue
        seen.add(name)
        if name not in MCP_TOOL_NAMES:
            decision = check_tool(name)
            reason = (
                "MCP tool is not on the read-only allow list"
                if decision.status == "allowed"
                else decision.reason
            )
            records.append({
                "name": name,
                "permission": "denied",
                "permission_reason": reason,
                "offered_to_model": False,
            })
            continue
        decision = check_tool(name)
        description = str(getattr(tool, "description", "") or "").strip()
        if len(description) > 240:
            description = description[:240] + "..."
        allowed = decision.status == "allowed"
        records.append({
            "name": name,
            "description": description,
            "permission": decision.status,
            "permission_reason": decision.reason,
            "offered_to_model": allowed,
        })
        if allowed:
            offered.append(_openai_schema(tool))
    return records, offered


def _openai_schema(tool: Any) -> dict[str, Any]:
    schema = getattr(tool, "inputSchema", None)
    if not isinstance(schema, dict) or schema.get("type") != "object":
        schema = {"type": "object", "properties": {}}
    return {
        "type": "function",
        "function": {
            "name": tool.name,
            "description": str(getattr(tool, "description", "") or "").strip(),
            "parameters": schema,
        },
    }


def _normalize(name: str, result: Any) -> dict[str, Any]:
    if getattr(result, "isError", False):
        message = _content_text(result) or "MCP tool returned an error."
        return {"ok": False, "error": "mcp_tool_error", "message": _clip(message)}
    structured = getattr(result, "structuredContent", None)
    payload = _as_object(structured)
    if payload is None:
        payload = _as_object(_content_text(result))
    if payload is None:
        return {
            "ok": False,
            "error": "malformed_mcp_response",
            "message": "MCP tool returned content that is not a JSON object.",
        }
    return _validate_shape(name, payload)


def _as_object(value: Any) -> dict[str, Any] | None:
    if isinstance(value, str):
        try:
            import json
            value = json.loads(value)
        except json.JSONDecodeError:
            return None
    if not isinstance(value, dict):
        return None
    if any(key in value for key in ("ok", "error", "plan", "plans")):
        return value
    if set(value.keys()) == {"result"}:
        return _as_object(value["result"])
    return None


def _validate_shape(name: str, payload: dict[str, Any]) -> dict[str, Any]:
    if payload.get("ok") is True and name == "read_saved_garden_plan" and not isinstance(payload.get("plan"), dict):
        return {
            "ok": False,
            "error": "malformed_mcp_response",
            "message": "MCP read result did not include a plan object.",
        }
    if payload.get("ok") is True and name == "list_saved_garden_plans" and not isinstance(payload.get("plans"), list):
        return {
            "ok": False,
            "error": "malformed_mcp_response",
            "message": "MCP list result did not include a plans list.",
        }
    if "ok" not in payload and "error" not in payload:
        return {
            "ok": False,
            "error": "malformed_mcp_response",
            "message": "MCP tool returned a JSON object without a status.",
        }
    return payload


def _content_text(result: Any) -> str | None:
    parts: list[str] = []
    for block in getattr(result, "content", None) or []:
        text = getattr(block, "text", None)
        if isinstance(text, str) and text:
            parts.append(text)
    if not parts:
        return None
    return "\n".join(parts)


def _success_event(server: str, plans_dir: str, tools: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "event": "mcp_discovery",
        "transport": "stdio",
        "server": server,
        "plans_dir": plans_dir,
        "status": "ok",
        "tools": tools,
        "error": None,
    }


def _failure_event(server: str, plans_dir: str, exc: BaseException) -> dict[str, Any]:
    if isinstance(exc, FileNotFoundError):
        body = {"error": "mcp_unavailable", "message": "MCP server command was not found."}
    elif isinstance(exc, TimeoutError) or "timed out" in str(exc).lower():
        body = {"error": "mcp_timeout", "message": "MCP server startup timed out."}
    else:
        message = _clip(str(exc)) or "The garden-plan MCP server is not available."
        code = "mcp_unavailable"
        if "not installed" in message.lower():
            message = "The MCP SDK is not installed."
        body = {"error": code, "message": message}
    return {
        "event": "mcp_discovery",
        "transport": "stdio",
        "server": server,
        "plans_dir": plans_dir,
        "status": "error",
        "tools": [],
        "error": body,
    }


def _server_label(command: str, args: list[str]) -> str:
    if "-m" in args:
        index = args.index("-m")
        if index + 1 < len(args):
            return args[index + 1]
    return Path(args[-1] if args else command).name


def _plans_label(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(PROJECT_ROOT))
    except (OSError, ValueError):
        return path.name


def _terminate_pid(pid: int) -> None:
    """SIGKILL is Unix-only. Windows process termination uses SIGTERM."""
    kill = getattr(signal, "SIGKILL", None)
    if kill is None:
        kill = signal.SIGTERM
    try:
        os.kill(pid, kill)
    except OSError:
        pass


def _matching_pids(marker: str) -> list[int]:
    if not marker:
        return []
    try:
        output = subprocess.check_output(["ps", "-eo", "pid,cmd"], text=True)
    except (OSError, subprocess.CalledProcessError):
        return []
    found: list[int] = []
    for line in output.splitlines():
        if marker not in line:
            continue
        piece = line.split(None, 1)[0]
        try:
            pid = int(piece)
        except ValueError:
            continue
        if pid != os.getpid():
            found.append(pid)
    return found


def _positive(value: float | str | None, default: float) -> float:
    if value is None or value == "":
        return default
    try:
        number = float(value)
    except (TypeError, ValueError):
        return default
    if number <= 0:
        return default
    return number


def _is_timeout(exc: BaseException) -> bool:
    text = str(exc).lower()
    if "timed out" in text or "timeout" in text:
        return True
    error = getattr(exc, "error", None)
    code = getattr(error, "code", None)
    return code == 408


def _clip(text: str) -> str:
    line = " ".join(text.split())
    if len(line) > 300:
        return line[:300] + "..."
    return line


__all__ = ["GardenPlansSession", "MCP_TOOL_NAMES", "list_mcp_tools"]
