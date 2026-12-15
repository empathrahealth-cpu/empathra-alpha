import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import founding20


class BrandedTemplateTests(unittest.TestCase):
    def test_renders_personalized_copy_and_escapes_html(self):
        subject, plain, html = founding20.render("Jordan", "Your <therapy> practice")
        self.assertEqual(subject, "A question about your practice")
        self.assertIn("Hi Jordan,", html)
        self.assertIn("Hi Jordan,", plain)
        self.assertIn("Your &lt;therapy&gt; practice", html)
        self.assertIn("Your <therapy> practice", plain)
        self.assertIn("cid:empathra-logo", html)
        self.assertIn("cid:empathra-session-hero", html)
        self.assertIn("reply STOP", plain)

    def test_mime_missing_images_fails_closed(self):
        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(FileNotFoundError):
                founding20.build_mime(asset_dir=directory)

    def test_mime_attaches_both_approved_images(self):
        with tempfile.TemporaryDirectory() as directory:
            for name in ("empathra-logo.jpg", "empathra-session-hero.jpg"):
                (Path(directory) / name).write_bytes(b"test-image-fixture")
            msg = founding20.build_mime("Jordan", asset_dir=directory)
            html = msg.get_body(preferencelist=("html",))
            self.assertIsNotNone(html)
            self.assertEqual(len([part for part in msg.walk() if part.get_content_maintype() == "image"]), 2)
            self.assertIn("text/plain", str(msg))
            self.assertIn("multipart/related", str(msg))
            self.assertNotIn("To:", str(msg))


if __name__ == "__main__":
    unittest.main()
