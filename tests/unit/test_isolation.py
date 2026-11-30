"""Unit tests cannot reach the network through the HTTP client that src uses."""

import httpx2
import pytest

# If the block is missing, the request fails with ConnectError instead of reaching a real host
UNREACHABLE_URL = "http://127.0.0.1:9/"


async def test_httpx2_async_client_send_is_blocked() -> None:
    async with httpx2.AsyncClient() as client:
        with pytest.raises(RuntimeError, match="must not use the real network"):
            await client.get(UNREACHABLE_URL)


def test_httpx2_client_send_is_blocked() -> None:
    with httpx2.Client() as client, pytest.raises(RuntimeError, match="must not use the real network"):
        client.get(UNREACHABLE_URL)
