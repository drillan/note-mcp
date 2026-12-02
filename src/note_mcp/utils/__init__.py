"""Utility modules for note-mcp."""

# Not re-exporting html_to_markdown and markdown_to_html here: each has the name
# of its submodule, so during a circular import `from note_mcp.utils import
# markdown_to_html` bound the module instead of the function (Issue #451)
