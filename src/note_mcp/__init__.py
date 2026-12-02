"""note-mcp: MCP server for managing note.com articles."""

from importlib.metadata import version

# Not re-exporting note_mcp.server's mcp here: `python -m note_mcp` imports this
# module before __main__ parses --investigator, and importing the server then
# would decide investigator mode before the flag sets INVESTIGATOR_MODE (Issue #416)

# No default for a missing package: a made-up version would mislead a bug report
__version__ = version("note-mcp")

__all__ = ["__version__"]
