"""MCP server exposing FinanLLM insights and classification to external agents."""

from finanllm.mcp.server import build_mcp_server, run_stdio

__all__ = ["build_mcp_server", "run_stdio"]
