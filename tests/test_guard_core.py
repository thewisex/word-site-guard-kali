import json
import tempfile
import unittest
import urllib.request
from datetime import date
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from guard_core import (
    FIRST_WAIT_DAYS,
    GuardState,
    LocalApiServer,
    advance_missed_removals,
    install_extension,
    normalize_words,
)
import guard_core


class WordNormalizationTests(unittest.TestCase):
    def test_strips_empty_and_case_insensitive_duplicates(self):
        self.assertEqual(normalize_words([" cat ", "CAT", "", "dog"]), ["cat", "dog"])

    def test_rejects_long_words(self):
        with self.assertRaises(ValueError):
            normalize_words(["x" * 101])


class RemovalDelayTests(unittest.TestCase):
    def test_removal_requires_confirmation_on_due_date(self):
        with tempfile.TemporaryDirectory() as directory:
            state = GuardState(Path(directory) / "state.json")
            state.add_word("example")
            due = state.schedule_removal("example", date(2026, 1, 1))
            self.assertEqual((due - date(2026, 1, 1)).days, FIRST_WAIT_DAYS)
            with self.assertRaises(ValueError):
                state.confirm_removal("example", date(2026, 1, 7))
            state.confirm_removal("example", due)
            self.assertEqual(state.snapshot()["words"], [])

    def test_missing_deadline_increases_wait_by_seven_days(self):
        state = {
            "words": ["example"],
            "pending_removals": {
                "example": {"wait_days": 7, "due_date": "2026-01-08"}
            },
        }
        self.assertTrue(advance_missed_removals(state, date(2026, 1, 9)))
        self.assertEqual(
            state["pending_removals"]["example"],
            {"wait_days": 14, "due_date": "2026-01-22"},
        )
        self.assertTrue(advance_missed_removals(state, date(2026, 1, 24)))
        self.assertEqual(
            state["pending_removals"]["example"],
            {"wait_days": 21, "due_date": "2026-02-12"},
        )

    def test_multiple_missed_windows_keep_increasing(self):
        state = {
            "words": ["example"],
            "pending_removals": {
                "example": {"wait_days": 7, "due_date": "2026-01-08"}
            },
        }
        advance_missed_removals(state, date(2026, 2, 20))
        self.assertEqual(state["pending_removals"]["example"]["wait_days"], 28)
        self.assertGreater(
            date.fromisoformat(state["pending_removals"]["example"]["due_date"]),
            date(2026, 2, 20),
        )

    def test_state_instances_reload_each_others_updates(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "state.json"
            first = GuardState(path)
            second = GuardState(path)
            first.add_word("first")
            second.add_word("second")
            self.assertEqual(set(first.snapshot()["words"]), {"first", "second"})

    def test_invalid_pending_entry_is_discarded(self):
        state = {
            "words": ["example"],
            "pending_removals": {"example": ["bad", "entry"]},
        }
        self.assertTrue(advance_missed_removals(state, date(2026, 1, 1)))
        self.assertEqual(state["pending_removals"], {})


class ExtensionGenerationTests(unittest.TestCase):
    def test_generates_button_free_extension_and_local_endpoint(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / "extension"
            install_extension(12345, target)
            manifest = json.loads((target / "manifest.json").read_text(encoding="utf-8"))
            self.assertNotIn("action", manifest)
            self.assertEqual(manifest["version"], "1.6.0")
            self.assertEqual(manifest["background"]["service_worker"], "background.js")
            self.assertIn("127.0.0.1:12345/terms", (target / "background.js").read_text())
            gate = (target / "page-gate.css").read_text()
            self.assertIn("visibility: hidden", gate)
            content = (target / "content.js").read_text()
            self.assertIn("await Promise.all([wordsPromise, loadPromise])", content)
            self.assertIn('document.addEventListener("submit"', content)
            self.assertIn('document.addEventListener("input"', content)
            self.assertIn("lastAllowedValues", content)
            self.assertIn("|password|", content)
            self.assertIn("observer.observe(document.documentElement", content)
            blocked_page = (target / "blocked.html").read_text(encoding="utf-8")
            self.assertTrue(blocked_page)
            self.assertIn("एक पल अपने लिए 🤍", blocked_page)
            self.assertIn("ठहरो, सोचो और स्वयं को याद करो।", blocked_page)
            self.assertIn("हर इच्छा पूरी करना ज़रूरी नहीं", blocked_page)
            self.assertIn("क्षणिक आनंद के लिए अपना समय", blocked_page)
            self.assertIn("दूसरों की दुनिया में उलझने के बजाय", blocked_page)
            self.assertIn("तुम अपने विचारों से नहीं", blocked_page)
            self.assertIn("जो तुम्हें तुम्हारे लक्ष्य से दूर करे", blocked_page)
            self.assertIn("भविष्य तुम्हारे आज के निर्णयों से बनेगा", blocked_page)
            self.assertIn("मन पर नियंत्रण रखो। लक्ष्य पर ध्यान दो।", blocked_page)
            self.assertIn('regexFilter: "^https?://.*" + encoded + ".*"', (target / "background.js").read_text())

    def test_local_api_returns_words_without_cross_origin_access(self):
        with tempfile.TemporaryDirectory() as directory:
            state = GuardState(Path(directory) / "state.json")
            state.add_word("example")
            previous_port = guard_core.API_PORT
            guard_core.API_PORT = 0
            server = LocalApiServer(state)
            try:
                server.start()
                with urllib.request.urlopen(
                    f"http://127.0.0.1:{server.port}/terms", timeout=2
                ) as response:
                    payload = json.loads(response.read())
                    self.assertEqual(payload["words"], ["example"])
                    self.assertNotIn("Access-Control-Allow-Origin", response.headers)
            finally:
                server.stop()
                guard_core.API_PORT = previous_port


if __name__ == "__main__":
    unittest.main()
