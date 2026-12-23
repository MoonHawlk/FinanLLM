"""Minimal MCP server used by tests: python tests/fixtures/mcp_fixture_server.py (stdio)."""

from typing import Any

from mcp.server.mcpserver import MCPServer

app = MCPServer("finanllm-fixture")

_TRANSACTIONS: list[dict[str, Any]] = [
    {
        "id": "fx-1",
        "date": "2024-05-01",
        "amount": -12.5,
        "description": "Café",
        "category": "Alimentação",
    },
    {
        "id": "fx-2",
        "date": "2024-05-02",
        "amount": -40.0,
        "description": "Uber",
        "category": "Transporte",
    },
    {
        "id": "fx-3",
        "date": "2024-05-03",
        "amount": 3000.0,
        "description": "Salário",
        "category": "Renda",
    },
]


@app.tool()
def list_transactions(limit: int = 3) -> list[dict[str, Any]]:
    """Return up to ``limit`` fixed transactions."""
    return _TRANSACTIONS[:limit]


if __name__ == "__main__":
    app.run("stdio")
