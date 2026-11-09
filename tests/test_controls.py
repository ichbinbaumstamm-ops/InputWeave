import unittest

from inputweave.controls import (
    DEFAULT_BUTTON_MAPPING,
    DS4_DIGITAL_TRIGGER_THRESHOLD,
    apply_radial_deadzone,
    apply_trigger_deadzone,
    clamp_signed_unit,
    clamp_unit,
    default_output_mode,
    ds4_trigger_button_states,
    is_arc_raiders_profile,
    normalized_mapping,
    normalized_settings,
    normalized_trigger_mapping,
    route_triggers,
    target_label,
    trigger_target_label,
)


class ControlTests(unittest.TestCase):
    def test_standard_face_buttons_keep_physical_position(self):
        self.assertEqual(DEFAULT_BUTTON_MAPPING["south"], "a")
        self.assertEqual(DEFAULT_BUTTON_MAPPING["east"], "b")
        self.assertEqual(DEFAULT_BUTTON_MAPPING["west"], "x")
        self.assertEqual(DEFAULT_BUTTON_MAPPING["north"], "y")

    def test_rocket_league_uses_playstation_output_by_default(self):
        self.assertEqual(default_output_mode("Rocket League"), "virtual_ds4")
        self.assertEqual(default_output_mode("Forza Horizon 6"), "xbox")

    def test_mapping_discards_invalid_targets_and_keeps_defaults(self):
        mapping = normalized_mapping({"south": "b", "east": "not-a-button"})
        self.assertEqual(mapping["south"], "b")
        self.assertEqual(mapping["east"], DEFAULT_BUTTON_MAPPING["east"])

    def test_profile_settings_are_clamped_and_validated(self):
        settings = normalized_settings(
            {
                "left_deadzone": -5,
                "sensitivity": 9,
                "polling_rate": 200,
                "drift_compensation": False,
                "ds4_compatibility_mode": False,
                "output_mode": "unknown",
            }
        )
        self.assertEqual(settings["left_deadzone"], 0.0)
        self.assertEqual(settings["sensitivity"], 2.0)
        self.assertEqual(settings["polling_rate"], 250)
        self.assertFalse(settings["drift_compensation"])
        self.assertFalse(settings["ds4_compatibility_mode"])
        self.assertEqual(settings["output_mode"], "xbox")

    def test_arc_raiders_enables_its_ds4_report_guard_by_default(self):
        self.assertTrue(is_arc_raiders_profile("Arc Raiders"))
        self.assertTrue(
            normalized_settings({}, "Arc Raiders")["ds4_compatibility_mode"]
        )
        self.assertFalse(
            normalized_settings({}, "Fallout 76")["ds4_compatibility_mode"]
        )

    def test_deadzone_helpers_keep_values_in_range(self):
        self.assertEqual(apply_radial_deadzone(0.05, 0.05, 0.1), (0.0, 0.0))
        x, y = apply_radial_deadzone(0.0, 1.0, 0.1)
        self.assertAlmostEqual(x, 0.0)
        self.assertAlmostEqual(y, 1.0)
        self.assertEqual(apply_trigger_deadzone(-1.0, 0.1), 0.0)
        self.assertEqual(apply_trigger_deadzone(1.0, 0.1), 1.0)

    def test_analog_helpers_reject_non_finite_and_out_of_range_values(self):
        self.assertEqual(clamp_signed_unit(float("nan")), 0.0)
        self.assertEqual(clamp_signed_unit(float("inf")), 0.0)
        self.assertEqual(clamp_signed_unit(1.4), 1.0)
        self.assertEqual(clamp_signed_unit(-1.4), -1.0)
        self.assertEqual(clamp_unit(float("nan")), 0.0)
        self.assertEqual(clamp_unit(-0.5), 0.0)
        self.assertEqual(clamp_unit(1.5), 1.0)
        self.assertEqual(apply_radial_deadzone(float("nan"), 2.0, 0.1), (0.0, 1.0))

    def test_xbox_face_button_targets_show_playstation_glyphs(self):
        expected = {"a": "✕", "b": "○", "x": "□", "y": "△"}
        for target, glyph in expected.items():
            with self.subTest(target=target):
                self.assertIn(glyph, target_label(target, "xbox", "en"))
                self.assertIn(glyph, target_label(target, "xbox", "ar"))

    def test_trigger_mapping_defaults_to_a_direct_analog_route(self):
        mapping = normalized_trigger_mapping(
            {"left_trigger": "right_trigger", "right_trigger": "invalid"}
        )
        self.assertEqual(mapping["left_trigger"], "right_trigger")
        self.assertEqual(mapping["right_trigger"], "right_trigger")
        self.assertEqual(route_triggers(0.6, 0.2, mapping), (0.0, 0.6))

    def test_trigger_mapping_can_disable_or_merge_a_trigger(self):
        mapping = {
            "left_trigger": "left_trigger",
            "right_trigger": "left_trigger",
        }
        self.assertEqual(route_triggers(0.4, 0.8, mapping), (0.8, 0.0))
        self.assertEqual(
            trigger_target_label("left_trigger", "virtual_ds4", "de"), "PS L2"
        )
        self.assertEqual(trigger_target_label("right_trigger", "xbox", "ar"), "Xbox RT")

    def test_ds4_trigger_flags_follow_a_deliberate_analog_pull(self):
        threshold = DS4_DIGITAL_TRIGGER_THRESHOLD
        self.assertEqual(
            ds4_trigger_button_states(threshold - 0.01, 0.0), (False, False)
        )
        self.assertEqual(ds4_trigger_button_states(threshold, 1.0), (True, True))


if __name__ == "__main__":
    unittest.main()
