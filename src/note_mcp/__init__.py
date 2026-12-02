"""note-mcp: MCP server for managing note.com articles."""

# Not re-exporting note_mcp.server's mcp here: `python -m note_mcp` imports this
# module before __main__ parses --investigator, and importing the server then
# would decide investigator mode before the flag sets INVESTIGATOR_MODE (Issue #416)

__version__ = "0.1.0"

__all__ = ["__version__"]
