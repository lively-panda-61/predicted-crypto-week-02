import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from src.bind import bind_nonce, placeholder_is_pending


class BindTests(unittest.TestCase):
    def test_nonce_shape_and_determinism(self):
        n = bind_nonce("predicted-crypto-week-02", "acct-1", "agt_example")
        self.assertRegex(n, r"^mf1:[a-z2-7]{40}$")
        self.assertEqual(n, bind_nonce("predicted-crypto-week-02", "acct-1", "agt_example"))
        self.assertNotEqual(n, bind_nonce("predicted-crypto-week-02", "acct-2", "agt_example"))

    def test_shipped_predicted_json_is_explicit_pending(self):
        doc = json.loads((ROOT / "PREDICTED.json").read_text())
        self.assertTrue(placeholder_is_pending(doc))


class EntrypointTests(unittest.TestCase):
    def test_copies_predicted_json_byte_identical_twice(self):
        with tempfile.TemporaryDirectory() as td:
            bot, out = Path(td) / "bot", Path(td) / "output"
            bot.mkdir(); out.mkdir()
            payload = (ROOT / "PREDICTED.json").read_bytes()
            (bot / "PREDICTED.json").write_bytes(payload)
            env = {**os.environ, "MAKEFUN_BOT_DIR": str(bot), "MAKEFUN_OUTPUT_DIR": str(out)}
            for _ in range(2):
                subprocess.run([sys.executable, str(ROOT / "main.py")], check=True, env=env)
                self.assertEqual((out / "PREDICTED.json").read_bytes(), payload)

    def test_missing_file_fails_loudly(self):
        with tempfile.TemporaryDirectory() as td:
            env = {**os.environ, "MAKEFUN_BOT_DIR": td, "MAKEFUN_OUTPUT_DIR": td}
            r = subprocess.run([sys.executable, str(ROOT / "main.py")],
                               env=env, capture_output=True, text=True)
            self.assertNotEqual(r.returncode, 0)
            self.assertIn("PREDICTED.json", r.stderr)


if __name__ == "__main__":
    unittest.main()
