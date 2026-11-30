"""Integration tests run isolated from the network, keyring and session file (tests/isolation.py)."""

from tests.isolation import _isolate_external_access

__all__ = ["_isolate_external_access"]
