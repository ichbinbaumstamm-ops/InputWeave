import unittest

from inputweave.controller_diagram import diagram_controls


class ControllerDiagramTests(unittest.TestCase):
    def test_playstation_and_xbox_have_distinct_positions_and_labels(self):
        inputs = ("south", "left_stick", "dpad_up", "touchpad", "left_trigger")
        ps = diagram_controls("PlayStation", None, False, inputs)
        xbox = diagram_controls("Xbox", None, False, inputs)
        self.assertEqual(ps["south"].label, "✕")
        self.assertEqual(xbox["south"].label, "A")
        self.assertEqual(ps["left_trigger"].label, "L2")
        self.assertEqual(xbox["left_trigger"].label, "LT")
        self.assertNotEqual(ps["left_stick"].x, xbox["left_stick"].x)
        self.assertEqual(ps["touchpad"].shape, "pad")

    def test_fallback_buttons_keep_distinct_click_targets(self):
        inputs = ("back", "touchpad", "button_4", "button_15", "paddle_1")
        controls = diagram_controls("PlayStation", None, False, inputs)
        self.assertEqual(list(controls), list(inputs))
        self.assertEqual(
            len({(item.x, item.y) for item in controls.values()}), len(inputs)
        )
        self.assertEqual(controls["button_15"].label, "B15")

    def test_legacy_steam_controller_has_one_stick_and_two_grip_buttons(self):
        inputs = ("left_stick", "right_stick", "touchpad", "paddle_1", "paddle_2")
        controls = diagram_controls("Steam Controller", "2015", False, inputs)
        self.assertEqual(set(controls), {"left_stick", "paddle_1", "paddle_2"})
        self.assertGreater(controls["paddle_1"].x, controls["paddle_2"].x)

    def test_raw_layout_uses_actual_input_ids(self):
        inputs = ("button_0", "button_9", "button_15", "hat_0_up", "hat_1_up")
        controls = diagram_controls("Steam Controller", "2026", True, inputs)
        self.assertEqual(controls["button_0"].label, "B0")
        self.assertEqual(controls["button_9"].label, "B9")
        self.assertEqual(controls["button_15"].label, "B15")
        self.assertEqual(controls["hat_0_up"].label, "↑")
        self.assertNotIn("hat_1_up", controls)
