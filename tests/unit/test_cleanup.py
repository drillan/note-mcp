"""Running every close step and keeping the first failure (Issue #364, #366)."""

from __future__ import annotations

import asyncio

import pytest

from note_mcp.utils.cleanup import close_all, close_noting_failure


class _Step:
    """Close step that records its call and raises the given error."""

    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.called = False

    async def __call__(self) -> None:
        self.called = True
        if self.error is not None:
            raise self.error


class TestCloseAll:
    @pytest.mark.asyncio
    async def test_runs_every_step(self) -> None:
        first, second = _Step(), _Step()

        await close_all([("Closing the first", first), ("Closing the second", second)])

        assert first.called
        assert second.called

    @pytest.mark.asyncio
    async def test_failed_step_does_not_stop_later_steps(self) -> None:
        error = RuntimeError("first failed")
        first, second = _Step(error), _Step()

        with pytest.raises(RuntimeError) as exc_info:
            await close_all([("Closing the first", first), ("Closing the second", second)])

        assert exc_info.value is error
        assert second.called

    @pytest.mark.asyncio
    async def test_first_failure_is_raised_and_later_failures_noted(self) -> None:
        error = RuntimeError("first failed")
        steps = [
            ("Closing the first", _Step(error)),
            ("Closing the second", _Step()),
            ("Stopping the third", _Step(OSError("third failed"))),
        ]

        with pytest.raises(RuntimeError) as exc_info:
            await close_all(steps)

        assert exc_info.value is error
        assert exc_info.value.__notes__ == ["Stopping the third also failed: OSError: third failed"]

    @pytest.mark.asyncio
    async def test_failures_are_noted_on_the_given_error_instead_of_raised(self) -> None:
        server_error = OSError("stdin broken")
        first, second = _Step(RuntimeError("first failed")), _Step(ValueError("second failed"))

        await close_all([("Closing the first", first), ("Closing the second", second)], error=server_error)

        assert first.called
        assert second.called
        assert server_error.__notes__ == [
            "Closing the first also failed: RuntimeError: first failed",
            "Closing the second also failed: ValueError: second failed",
        ]

    @pytest.mark.asyncio
    async def test_given_error_without_failures_gets_no_note(self) -> None:
        server_error = OSError("stdin broken")

        await close_all([("Closing the first", _Step())], error=server_error)

        assert not hasattr(server_error, "__notes__")

    @pytest.mark.asyncio
    async def test_noted_failures_are_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        server_error = OSError("stdin broken")

        await close_all([("Closing the first", _Step(RuntimeError("first failed")))], error=server_error)

        assert "Closing the first failed" in caplog.text
        assert "RuntimeError: first failed" in caplog.text

    @pytest.mark.asyncio
    async def test_cancellation_is_raised_after_the_later_steps(self) -> None:
        """Stopping at the cancellation left the later resources open (Issue #476)."""
        second = _Step()

        async def cancelled() -> None:
            raise asyncio.CancelledError

        with pytest.raises(asyncio.CancelledError):
            await close_all([("Closing the first", cancelled), ("Closing the second", second)])

        assert second.called


class TestCloseNotingFailure:
    """同期の片付けの失敗は送出せず、元の例外に添えてログに残す（Issue #366）."""

    def test_failure_is_noted_on_the_given_error_instead_of_raised(self) -> None:
        start_error = RuntimeError("start failed")

        def stop() -> None:
            raise OSError("terminate failed")

        close_noting_failure("Stopping the proxy", stop, start_error)

        assert start_error.__notes__ == ["Stopping the proxy also failed: OSError: terminate failed"]

    def test_failure_is_logged(self, caplog: pytest.LogCaptureFixture) -> None:
        def stop() -> None:
            raise OSError("terminate failed")

        close_noting_failure("Stopping the proxy", stop, RuntimeError("start failed"))

        assert "Stopping the proxy failed" in caplog.text
        assert "OSError: terminate failed" in caplog.text

    def test_successful_close_adds_no_note(self) -> None:
        start_error = RuntimeError("start failed")
        called: list[bool] = []

        close_noting_failure("Stopping the proxy", lambda: called.append(True), start_error)

        assert called == [True]
        assert not hasattr(start_error, "__notes__")

    def test_non_exception_is_not_caught(self) -> None:
        def stop() -> None:
            raise KeyboardInterrupt

        with pytest.raises(KeyboardInterrupt):
            close_noting_failure("Stopping the proxy", stop, RuntimeError("start failed"))
