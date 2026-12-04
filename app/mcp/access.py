"""MCP tool access layer.

One external MCP server may be attached to a run. The server is a real
subprocess speaking MCP over stdio. Tool discovery happens at run setup; only
names on the configured allowlist are exposed, and every call consumes the run's
``mcp_calls`` budget.

The adapter is deliberately thin. It does not re-implement MCP and it does not
pretend an in-process function is an MCP tool: ``list_tools`` and ``call`` both
open a stdio session with ``mcp.client``.
"""

from __future__ import annotations

import asyncio
import json
import os
import time
from collections.abc import Callable, Mapping
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from mcp import types
from mcp.client.session import ClientSession
from mcp.client.stdio import StdioServerParameters, stdio_client
from pydantic import BaseModel, create_model

from app.graph.context import BudgetTracker


class MCPToolError(RuntimeError):
    """The MCP server failed, returned an error, or advertised no allowed tools."""


@dataclass(frozen=True)
class MCPTool:
    name: str
    description: str
    input_schema: dict[str, Any]


_TYPE_MAP: dict[str, type] = {
    "string": str,
    "number": float,
    "integer": int,
    "boolean": bool,
}


def _args_model(tool: MCPTool) -> type[BaseModel]:
    required = set(tool.input_schema.get("required", []))
    fields: dict[str, Any] = {}
    for name, spec in tool.input_schema.get("properties", {}).items():
        annotation = _TYPE_MAP.get(str(spec.get("type", "string")), str)
        fields[name] = (annotation, ... if name in required else None)
    return create_model(f"mcp_{tool.name}_args", **fields)


def _server_env() -> dict[str, str]:
    keep = {"SYSTEMROOT", "WINDIR", "PATH", "PATHEXT", "COMSPEC"}
    env = {key: value for key, value in os.environ.items() if key.upper() in keep}
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _run_sync(factory: Callable[[], Any]) -> Any:
    """Run an async MCP session from synchronous node code."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(factory())

    # A node running inside an event loop still needs a blocking MCP call. A
    # private thread with its own loop keeps the caller's loop untouched.
    with ThreadPoolExecutor(max_workers=1) as executor:
        return executor.submit(lambda: asyncio.run(factory())).result()


def _payload(result: types.CallToolResult) -> dict[str, Any]:
    structured = getattr(result, "structured_content", None)
    if structured is None:
        structured = getattr(result, "structuredContent", None)
    if isinstance(structured, Mapping):
        return dict(structured)

    texts = [block.text for block in result.content if isinstance(block, types.TextContent)]
    if len(texts) == 1:
        try:
            decoded = json.loads(texts[0])
        except json.JSONDecodeError:
            return {"status": "ok", "text": texts[0]}
        return decoded if isinstance(decoded, dict) else {"status": "ok", "value": decoded}
    return {"status": "ok", "content": texts}


class MCPToolAccess:
    def __init__(
        self,
        *,
        command: list[str],
        cwd: Path,
        agents: tuple[str, ...],
        allowlist: frozenset[str],
        timeout_s: float,
        budgets: BudgetTracker,
        emit: Callable[..., None],
        metric: Callable[..., None],
        observe: Callable[..., None],
    ) -> None:
        self.server_label = " ".join(command)
        self._command = command
        self._cwd = cwd
        self._agents = agents
        self._allowlist = allowlist
        self._timeout_s = timeout_s
        self._budgets = budgets
        self._emit = emit
        self._metric = metric
        self._observe = observe
        self._tools: dict[str, MCPTool] = {}

    @property
    def agents(self) -> tuple[str, ...]:
        return self._agents

    def list_tools(self) -> list[MCPTool]:
        try:
            discovered = _run_sync(self._list_async)
        except Exception as exc:  # noqa: BLE001 - startup failure is configuration
            raise MCPToolError(f"could not start MCP server {self.server_label!r}: {exc}") from exc
        allowed = [tool for tool in discovered if tool.name in self._allowlist]
        if not allowed:
            raise MCPToolError(f"MCP server advertised no allowed tools; allowlist={sorted(self._allowlist)}")
        self._tools = {tool.name: tool for tool in allowed}
        self._emit(
            "mcp",
            f"discovered {len(allowed)} MCP tool(s) from {self.server_label}",
            server=self.server_label,
            tools=[tool.name for tool in allowed],
        )
        return allowed

    def call(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        if name not in self._tools:
            raise MCPToolError(f"MCP tool {name!r} was not discovered or is not allowlisted")
        try:
            self._budgets.consume("mcp_calls")
        except Exception as exc:  # BudgetExhausted is a RuntimeError subclass
            raise MCPToolError(str(exc)) from exc

        started = time.monotonic()
        try:
            payload = _run_sync(lambda: self._call_async(name, arguments))
        except Exception as exc:
            self._metric("mcp_calls", tool=name, status="error")
            self._emit("mcp", f"mcp:{name} failed: {exc}", tool=name, status="error")
            raise MCPToolError(f"MCP tool {name!r} failed: {exc}") from exc

        elapsed_ms = (time.monotonic() - started) * 1000.0
        if payload.get("status") == "error":
            reason = str(payload.get("reason") or "MCP tool reported an error")
            self._metric("mcp_calls", tool=name, status="error")
            self._observe("mcp_latency_ms", elapsed_ms, tool=name)
            self._emit(
                "mcp",
                f"mcp:{name} refused: {reason}",
                tool=name,
                status="error",
                latency_ms=round(elapsed_ms, 1),
            )
            raise MCPToolError(reason)

        self._metric("mcp_calls", tool=name, status="ok")
        self._observe("mcp_latency_ms", elapsed_ms, tool=name)
        self._emit(
            "mcp",
            f"mcp:{name} -> {payload.get('status', 'ok')}",
            tool=name,
            status=str(payload.get("status", "ok")),
            latency_ms=round(elapsed_ms, 1),
        )
        return payload

    def args_schema(self, name: str) -> type[BaseModel]:
        if name not in self._tools:
            raise MCPToolError(f"MCP tool {name!r} was not discovered or is not allowlisted")
        return _args_model(self._tools[name])

    def close(self) -> None:
        """Release discovered tool state; sessions themselves are per call."""
        self._tools.clear()

    async def _list_async(self) -> list[MCPTool]:
        params = StdioServerParameters(
            command=self._command[0],
            args=self._command[1:],
            env=_server_env(),
            cwd=str(self._cwd),
            encoding="utf-8",
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write, read_timeout_seconds=self._timeout_s) as session:
                await session.initialize()
                result = await asyncio.wait_for(session.list_tools(), timeout=self._timeout_s)
        return [
            MCPTool(
                name=tool.name,
                description=tool.description or "",
                input_schema=dict(tool.input_schema or {}),
            )
            for tool in result.tools
        ]

    async def _call_async(self, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        params = StdioServerParameters(
            command=self._command[0],
            args=self._command[1:],
            env=_server_env(),
            cwd=str(self._cwd),
            encoding="utf-8",
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write, read_timeout_seconds=self._timeout_s) as session:
                await session.initialize()
                result = await asyncio.wait_for(
                    session.call_tool(name, arguments),
                    timeout=self._timeout_s,
                )
        payload = _payload(result)
        if getattr(result, "is_error", False) or getattr(result, "isError", False):
            raise MCPToolError(f"MCP server returned an error: {payload}")
        return payload


__all__ = ["MCPTool", "MCPToolAccess", "MCPToolError"]
