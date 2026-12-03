"""The CAD app beside an agent's chat: ``cad mcp``, which an agent app starts and which serves it MCP on its standard
input and output, by itself (``serve``).

Its sessions are answered by the protocol core (``cad_server.mcp.core``) over a router of this process's own; the
transport (``protocol``) frames the messages. It opens the person's browser where a text host's ``cad_show`` asks
(``browser``), and tells its sessions which host started it (``host``). ``cad-mcp``, the command of releases before,
is the same entry point (``shim``).
"""
