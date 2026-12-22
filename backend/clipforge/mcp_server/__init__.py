"""CLIPFORGE as an MCP server: Claude (Claude Desktop, Claude Code, any MCP client) drives CLIPFORGE.

Claude talks to the same Brain as Brain Chat, so everything keeps CLIPFORGE's own rules: honest
source access, approval before publishing, spending limits, roles and the audit log.

Two ways to connect (docs/MCP.md):

* **stdio** — ``clipforge mcp`` (Windows app: ``clipforge desktop mcp --root <folder>``). Claude
  starts it on the same computer; it uses this installation's settings directly.
* **HTTP** — ``POST /api/mcp`` (MCP Streamable HTTP, JSON answers) with an access token made in
  Settings → Claude (MCP) or with ``clipforge mcp-token``.

The protocol (JSON-RPC 2.0: initialize, ping, tools/list, tools/call) is small and is implemented
in ``protocol.py`` without extra packages, so the Windows installer's pinned packages stay as they are.
"""
