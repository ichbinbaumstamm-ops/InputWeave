import queue
import threading
import unittest

from inputweave.main import InputWeaveApp


class FakeRoot:
    def __init__(self):
        self.quit_calls = 0
        self.destroy_calls = 0
        self.after_calls = []

    def quit(self):
        self.quit_calls += 1

    def destroy(self):
        self.destroy_calls += 1

    def after(self, delay, callback):
        self.after_calls.append((delay, callback))

    def winfo_exists(self):
        return True


class FakeWorker:
    def __init__(self, alive=False):
        self.alive = alive
        self.join_calls = []

    def is_alive(self):
        return self.alive

    def join(self, timeout):
        self.join_calls.append(timeout)
        self.alive = False


class ShutdownTests(unittest.TestCase):
    def test_close_stops_input_before_destroying_the_window(self):
        app = object.__new__(InputWeaveApp)
        app._closing = False
        app.shutdown = threading.Event()
        app.commands = queue.Queue()
        app.button_capture_handler = object()
        app.button_state_handler = object()
        app.settings_dialog_save = object()
        app.mapping_dialog_save = object()
        app.mapping_dialog = object()
        app.worker = FakeWorker(alive=True)
        app.root = FakeRoot()

        app.close()

        self.assertTrue(app.shutdown.is_set())
        self.assertIsNone(app.button_capture_handler)
        self.assertIsNone(app.button_state_handler)
        self.assertIsNone(app.settings_dialog_save)
        self.assertIsNone(app.mapping_dialog_save)
        self.assertIsNone(app.mapping_dialog)
        self.assertEqual(
            [app.commands.get_nowait() for _ in range(3)],
            [
                ("cancel_button_capture", None),
                ("stop_button_monitor", None),
                ("stop", None),
            ],
        )
        self.assertEqual(app.root.quit_calls, 1)
        self.assertEqual(app.root.destroy_calls, 1)
        self.assertEqual(app.worker.join_calls, [1.0])

    def test_close_is_idempotent(self):
        app = object.__new__(InputWeaveApp)
        app._closing = True
        app.shutdown = threading.Event()
        app.commands = queue.Queue()
        app.root = FakeRoot()

        app.close()

        self.assertFalse(app.shutdown.is_set())
        self.assertTrue(app.commands.empty())
        self.assertEqual(app.root.quit_calls, 0)
        self.assertEqual(app.root.destroy_calls, 0)


class BridgeRestartTests(unittest.TestCase):
    def make_app(self):
        app = object.__new__(InputWeaveApp)
        app.commands = queue.Queue()
        app.events = queue.Queue()
        app.running = True
        app.running_output_mode = "xbox"
        app.stop_pending = False
        app.restart_after_stop = False
        app.devices = [{"name": "PS4 Controller"}]
        app._closing = False
        app.root = FakeRoot()
        app.status = object()
        app.refresh_calls = 0
        app.refresh_output_controls = lambda: setattr(
            app, "refresh_calls", app.refresh_calls + 1
        )
        app.set_textvar = lambda *_args, **_kwargs: None
        app.current_settings = lambda: {"output_mode": "virtual_ds4"}
        app.toggle = lambda: None
        return app

    def test_mode_switch_waits_for_stop_confirmation_before_starting_again(self):
        app = self.make_app()

        app.request_bridge_stop(restart=True)

        self.assertEqual(app.commands.get_nowait(), ("stop", None))
        self.assertFalse(app.running)
        self.assertTrue(app.stop_pending)
        self.assertTrue(app.restart_after_stop)
        self.assertNotIn(250, [delay for delay, _callback in app.root.after_calls])

        app.events.put(("status", "Gestoppt."))
        app.process_events()

        self.assertFalse(app.stop_pending)
        self.assertFalse(app.restart_after_stop)
        self.assertIn(250, [delay for delay, _callback in app.root.after_calls])

    def test_failed_start_cancels_a_pending_restart(self):
        app = self.make_app()
        app.stop_pending = True
        app.restart_after_stop = True

        app.events.put(("error", "Virtual controller failed"))
        app.process_events()

        self.assertFalse(app.stop_pending)
        self.assertFalse(app.restart_after_stop)


if __name__ == "__main__":
    unittest.main()
