"""Auditable local chat retrieval MCP server.

Single source of truth for the package version: every module (CLI, trust
gate, egress user-agent, report footer) imports ``__version__`` from here,
and ``pyproject.toml`` reads it dynamically via hatch. Bump the version in
exactly this file.
"""

__version__ = "0.4.1"
