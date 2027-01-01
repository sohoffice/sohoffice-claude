#!/usr/bin/env python3
"""Tests for the slides and md-preview servers: what they answer, to which Host, and the URLs they print.

Run: python3 slides/test-slides.py

Each server runs from the repository with a temporary home folder and a free port; the installed ones are not touched.
"""

import http.client
import json
import os
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
SLIDES = REPO / "slides" / "slides"
MD_PREVIEW = REPO / "md-preview" / "md-preview"
NAME = "mac.example.ts.net"


class ServerTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name).resolve()
        (self.home / "slides/demo/gate 1").mkdir(parents=True)
        (self.home / "slides/demo/gate 1/index.html").write_text("deck")
        (self.home / "workspaces").mkdir()
        (self.home / "workspaces/a.md").write_text("# a")
        self.env = {k: v for k, v in os.environ.items() if k != "MD_PREVIEW_URL"}
        self.env["HOME"] = str(self.home)

    def name_machine(self, name=NAME):
        config = self.home / ".config/sohoffice-claude"
        config.mkdir(parents=True)
        (config / "tailnet-host").write_text(name + "\n")

    def run_cli(self, script, *args, **env):
        return subprocess.run([sys.executable, str(script), *args], env={**self.env, **env}, capture_output=True,
                              text=True)

    def serve(self, script, **env):
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            self.port = s.getsockname()[1]
        ports = {"SLIDES_PORT": str(self.port), "MD_PREVIEW_PORT": str(self.port)}
        server = subprocess.Popen([sys.executable, str(script), "serve"], env={**self.env, **ports, **env})
        self.addCleanup(server.wait)
        self.addCleanup(server.kill)
        for _ in range(100):
            try:
                return self.get("/_health")
            except ConnectionRefusedError:
                time.sleep(0.05)
        self.fail("the server did not start")

    def get(self, path, host="127.0.0.1", method="GET"):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=5)
        conn.request(method, path, headers={"Host": host})
        reply = conn.getresponse()
        body = reply.read()
        conn.close()
        self.headers = reply.headers
        return reply.status, body

    def test_slides_serves_decks_uncached(self):
        self.assertEqual(self.serve(SLIDES), (200, b"slides"))
        self.assertEqual(self.get("/demo/gate%201/"), (200, b"deck"))
        self.assertEqual(self.headers["Cache-Control"], "no-cache")
        self.assertEqual(self.get("/../workspaces/a.md")[0], 404)

    def test_slide_urls_open_their_deck(self):
        self.serve(SLIDES)
        for path in ("/demo/gate%201/2", "/demo/gate%201/2?clicks=1", "/demo/gate%201/presenter/2"):
            self.assertEqual(self.get(path), (200, b"deck"), path)
        for path in ("/demo/gate%201/assets/x.js", "/demo/none/", "/demo/none/2", "/none", "/none/2"):
            self.assertEqual(self.get(path)[0], 404, path)
        self.assertEqual(self.get("/demo/gate%201/2", "evil.example")[0], 403)

    def test_hosts_without_a_name(self):
        for script, path in ((SLIDES, "/demo/gate%201/"), (MD_PREVIEW, "/_raw/workspaces/a.md")):
            with self.subTest(script=script.name):
                self.serve(script)
                for host in ("127.0.0.1", "localhost", "127.0.0.1:18721"):
                    self.assertEqual(self.get(path, host)[0], 200, host)
                for host in (NAME, "evil.example", ""):
                    self.assertEqual(self.get(path, host)[0], 403, host)
                if script == SLIDES:
                    self.assertEqual(self.get(path, "evil.example", "HEAD")[0], 403)

    def test_hosts_with_a_name(self):
        self.name_machine()
        for script, path, port in ((SLIDES, "/demo/gate%201/", 8450), (MD_PREVIEW, "/_raw/workspaces/a.md", 8451)):
            with self.subTest(script=script.name):
                self.serve(script, MD_PREVIEW_URL="http://127.0.0.1:18721")
                for host in ("127.0.0.1", NAME, NAME.upper(), f"{NAME}:{port}"):
                    self.assertEqual(self.get(path, host)[0], 200, host)
                for host in ("evil.example", "other.example.ts.net", f"{NAME}.evil.example"):
                    self.assertEqual(self.get(path, host)[0], 403, host)

    def test_slides_url(self):
        deck = str(self.home / "slides/demo/gate 1")
        self.assertEqual(self.run_cli(SLIDES, "url", deck).stdout, "http://127.0.0.1:3041/demo/gate%201/\n")
        self.name_machine()
        self.assertEqual(self.run_cli(SLIDES, "url", deck).stdout, f"https://{NAME}:8450/demo/gate%201/\n")
        self.assertEqual(self.run_cli(SLIDES, "url", str(self.home / "slides")).stdout, f"https://{NAME}:8450/\n")
        for path in (self.home / "workspaces/a.md", self.home / "slides/none"):
            self.assertEqual(self.run_cli(SLIDES, "url", str(path)).returncode, 1)

    def test_md_preview_html(self):
        site = self.home / "workspaces/site"
        site.mkdir()
        for name in ("index.html", "old.HTM", "style.css", "app.js", "data.json", "pic.svg", ".env"):
            (site / name).write_text("x")
        self.serve(MD_PREVIEW)
        entry = json.loads(self.get("/_api/entry?p=/workspaces/site/index.html")[1])
        self.assertEqual(entry["kind"], "html")
        self.assertEqual(entry["sandbox"], "allow-scripts allow-popups allow-popups-to-escape-sandbox")
        self.assertFalse(entry["large"])
        with open(site / "large.html", "wb") as f:
            f.truncate(5 * 1024 * 1024 + 1)
        self.assertTrue(json.loads(self.get("/_api/entry?p=/workspaces/site/large.html")[1])["large"])
        pages = entry["pages"]

        def types(prefix):
            found = {}
            for name in ("index.html", "old.HTM", "style.css", "app.js", "data.json", "pic.svg"):
                self.assertEqual(self.get(f"{prefix}/workspaces/site/{name}"), (200, b"x"), name)
                self.assertEqual(self.headers["X-Content-Type-Options"], "nosniff")
                csp = self.headers["Content-Security-Policy"].split()
                self.assertEqual(csp[0], "sandbox")
                self.assertNotIn("allow-same-origin", csp)
                self.assertNotIn("allow-top-navigation", csp)
                found[name] = self.headers["Content-Type"].split(";")[0], "allow-scripts" in csp
            return found

        plain = ("text/plain", False)
        self.assertEqual(types(pages), {
            "index.html": ("text/html", True), "old.HTM": ("text/html", True), "style.css": ("text/css", False),
            "app.js": ("text/javascript", False), "data.json": plain, "pic.svg": ("image/svg+xml", False)})
        # Where another site can load a file, a script or stylesheet stays text/plain, which the browser refuses.
        self.assertEqual(types("/_raw"), {
            "index.html": plain, "old.HTM": plain, "style.css": plain, "app.js": plain, "data.json": plain,
            "pic.svg": ("image/svg+xml", False)})
        for path in ("/_page/workspaces/site/app.js", "/_page/guess/workspaces/site/app.js",
                     pages + "x/workspaces/site/app.js", pages + "/workspaces/site/.env", pages + "/workspaces/site/",
                     pages + "/../workspaces/site/app.js"):
            self.assertEqual(self.get(path)[0], 404, path)
        self.assertEqual(self.get(pages + "/workspaces/site/index.html", "evil.example")[0], 403)
        self.assertEqual(self.get("/workspaces/site/index.html")[0], 200)
        self.assertEqual(self.headers["Cross-Origin-Opener-Policy"], "same-origin")

    def test_md_preview_url(self):
        file = str(self.home / "workspaces/a.md")
        self.assertEqual(self.run_cli(MD_PREVIEW, "url", file).stdout, "http://127.0.0.1:8721/workspaces/a.md\n")
        self.name_machine()
        self.assertEqual(self.run_cli(MD_PREVIEW, "url", file).stdout, f"https://{NAME}:8451/workspaces/a.md\n")
        self.assertEqual(self.run_cli(MD_PREVIEW, "url", file, MD_PREVIEW_URL="http://127.0.0.1:18721").stdout,
                         "http://127.0.0.1:18721/workspaces/a.md\n")


if __name__ == "__main__":
    unittest.main()
