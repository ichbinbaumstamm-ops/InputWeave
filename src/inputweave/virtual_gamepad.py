"""Explicit ViGEm virtual-controller lifetime management."""

from __future__ import annotations

import logging
from typing import Any

LOGGER = logging.getLogger("InputWeave")

ARC_DS4_REPORT_RATE_HZ = 60.0
ARC_DS4_KEEPALIVE_SECONDS = 0.5


class VirtualReportGate:
    """Coalesce virtual reports while preserving the most recent controller state."""

    def __init__(
        self,
        rate_hz: float = ARC_DS4_REPORT_RATE_HZ,
        keepalive_seconds: float = ARC_DS4_KEEPALIVE_SECONDS,
    ) -> None:
        self.minimum_interval = 1.0 / rate_hz
        self.keepalive_seconds = keepalive_seconds
        self.last_sent_at: float | None = None
        self.last_sent_signature: bytes | None = None

    def reset(self) -> None:
        self.last_sent_at = None
        self.last_sent_signature = None

    def should_send(self, signature: bytes, now: float) -> bool:
        """Allow an initial report, bounded state changes, and a low-rate heartbeat."""
        if self.last_sent_at is None:
            self.last_sent_at = now
            self.last_sent_signature = signature
            return True

        elapsed = max(0.0, now - self.last_sent_at)
        state_changed = signature != self.last_sent_signature
        if state_changed and elapsed >= self.minimum_interval:
            self.last_sent_at = now
            self.last_sent_signature = signature
            return True
        if elapsed >= self.keepalive_seconds:
            self.last_sent_at = now
            self.last_sent_signature = signature
            return True
        return False


def managed_gamepad_types(vgamepad: Any, vigem_client: Any) -> tuple[type, type]:
    """Return DS4 and Xbox classes that detach their ViGEm targets explicitly.

    ``vgamepad`` normally releases a target only from ``__del__``.  InputWeave
    needs a deterministic release acknowledgement before replacing one virtual
    controller with another, so these subclasses provide an idempotent close.
    """

    class ManagedGamepad:
        _inputweave_closed = False

        def close(self) -> None:
            if getattr(self, "_inputweave_closed", False):
                return
            self._inputweave_closed = True
            target = getattr(self, "_devicep", None)
            bus = getattr(self, "_busp", None)
            if target is None or bus is None:
                return
            try:
                result = vigem_client.vigem_target_remove(bus, target)
                if int(result) != 0x20000000:
                    raise RuntimeError(
                        f"ViGEm target removal failed: 0x{int(result):08X}"
                    )
            finally:
                vigem_client.vigem_target_free(target)
                self._devicep = None

        def __del__(self) -> None:
            try:
                self.close()
            except BaseException:
                # Never raise from a destructor, including at interpreter exit.
                LOGGER.debug(
                    "Virtual controller cleanup from destructor failed", exc_info=True
                )

    class ManagedVDS4Gamepad(ManagedGamepad, vgamepad.VDS4Gamepad):
        pass

    class ManagedVX360Gamepad(ManagedGamepad, vgamepad.VX360Gamepad):
        pass

    return ManagedVDS4Gamepad, ManagedVX360Gamepad
