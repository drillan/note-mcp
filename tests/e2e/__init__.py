"""E2E tests for note-mcp Markdown conversion verification.

This package contains end-to-end tests that verify Markdown-to-HTML
conversion on note.com's actual preview pages using Playwright.

Tests in this package require:
- Valid note.com authentication (session)
- Network connectivity to note.com
- Browser automation via Playwright

Usage:
    NOTE_MCP_E2E_DEV_USER=<dev user> scripts/run_e2e_dev.sh <dev data dir> -v --tb=short

    Narrow the run with -k (and -m), not with paths: the script always passes tests/e2e.

Note:
    Without --run-e2e, which scripts/run_e2e_dev.sh passes, tests/conftest.py deselects
    every test in this package, even when its path is given on the command line.
"""
