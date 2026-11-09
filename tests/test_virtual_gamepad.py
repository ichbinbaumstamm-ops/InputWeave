import unittest

from inputweave.virtual_gamepad import VirtualReportGate, managed_gamepad_types


class FakeViGEmClient:
    def __init__(self, remove_result=0x20000000):
        self.calls = []
        self.remove_result = remove_result

    def vigem_target_remove(self, bus, target):
        self.calls.append(("remove", bus, target))
        return self.remove_result

    def vigem_target_free(self, target):
        self.calls.append(("free", target))


class FakeDS4Gamepad:
    def __init__(self):
        self._busp = "bus"
        self._devicep = "target"


class FakeXboxGamepad(FakeDS4Gamepad):
    pass


class FakeVGamepad:
    VDS4Gamepad = FakeDS4Gamepad
    VX360Gamepad = FakeXboxGamepad


class ManagedGamepadTests(unittest.TestCase):
    def test_close_removes_and_frees_the_target_exactly_once(self):
        client = FakeViGEmClient()
        managed_ds4, _managed_xbox = managed_gamepad_types(FakeVGamepad, client)
        pad = managed_ds4()

        pad.close()
        pad.close()

        self.assertEqual(
            client.calls,
            [("remove", "bus", "target"), ("free", "target")],
        )
        self.assertIsNone(pad._devicep)

    def test_partial_initialization_can_be_closed_safely(self):
        client = FakeViGEmClient()
        managed_ds4, _managed_xbox = managed_gamepad_types(FakeVGamepad, client)
        pad = object.__new__(managed_ds4)
        pad._busp = "bus"
        pad._devicep = None

        pad.close()

        self.assertEqual(client.calls, [])

    def test_remove_failure_still_frees_the_target(self):
        client = FakeViGEmClient(remove_result=0xE0000004)
        managed_ds4, _managed_xbox = managed_gamepad_types(FakeVGamepad, client)
        pad = managed_ds4()

        with self.assertRaisesRegex(RuntimeError, "ViGEm target removal failed"):
            pad.close()

        self.assertEqual(
            client.calls,
            [("remove", "bus", "target"), ("free", "target")],
        )
        self.assertIsNone(pad._devicep)


class VirtualReportGateTests(unittest.TestCase):
    def test_report_guard_limits_changes_and_sends_a_keepalive(self):
        gate = VirtualReportGate(rate_hz=60, keepalive_seconds=0.5)

        self.assertTrue(gate.should_send(b"neutral", 0.0))
        self.assertFalse(gate.should_send(b"pressed", 0.010))
        self.assertTrue(gate.should_send(b"pressed", 1 / 60))
        self.assertFalse(gate.should_send(b"pressed", 0.20))
        self.assertTrue(gate.should_send(b"pressed", 0.60))

    def test_reset_allows_a_new_initial_report(self):
        gate = VirtualReportGate()
        self.assertTrue(gate.should_send(b"one", 10.0))
        gate.reset()
        self.assertTrue(gate.should_send(b"two", 10.001))


if __name__ == "__main__":
    unittest.main()
