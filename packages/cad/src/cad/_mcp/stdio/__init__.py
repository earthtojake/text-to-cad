"""The CAD app beside an agent's chat: ``cad mcp``, which an agent app starts and which serves it MCP on its standard
input and output, by itself (``transport``).

Its sessions are answered by the protocol core (``cad._mcp.core``) over a router of this process's own; its
framing (``protocol``) frames the messages. It opens the person's browser where a text host's ``cad_show`` asks
(``browser``), and tells its sessions which host started it (``host``). ``cad-mcp``, the command of releases before,
runs the same entry point (``transport.main``).
"""
