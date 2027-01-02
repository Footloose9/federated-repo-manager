"""Standing detector for the arbitrary-bounds monster class (G6.5 doctrine, 2026-12-20).

Doctrine: `Knowledge/ARBITRARY_BOUNDS_RECONCILIATION_G6_5_20261220.md` — every timeout,
ceiling, fence, retry cap and sleep must have a causal justification. The 2026-12-20 pass
reconciled a fixed list of sites and pinned them with tests, but nothing checked NEW code:
three modules written afterwards (github_intake, suite, github_estate mirror) reintroduced
literal total wall-clock timeouts on long operations and nothing noticed until they fired.

This test is the automatic block that was missing: it scans first-party source for literal
`timeout=<number>` on subprocess/thread/ipc waits. Every occurrence must match an entry in
`ARBITRARY_BOUNDS_REGISTRY.json` (file + call + timeout + class + reason). A new unregistered
bound fails the suite, so the monster cannot re-enter silently.
"""
import ast
import json
import os
import sys
import unittest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO)

SKIP_DIRS = {"Tests", "federated-repo-manager", "Brains", "_retired_mirrors", "__pycache__",
             "ExpressionCraft", "engine_state", "Knowledge", ".git", "EstateLibrary",
             "EstateLibrary_C", "EstateLibrary_F", "EstateLibrary_R", "scratch", "patches",
             "ui", "harness", "nul", "sources", "fixtures", "node_modules"}
CALLS = ("subprocess.run", "subprocess.call", "subprocess.check_output", "subprocess.check_call",
         "subprocess.Popen", ".join", ".wait", ".communicate")
REGISTRY = "ARBITRARY_BOUNDS_REGISTRY.json"


def scan_literal_timeouts():
    """Return [(file, call, timeout, line)] for literal timeouts on wait/subprocess calls."""
    out = []
    for dirpath, dirnames, filenames in os.walk(REPO):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS)
        for fn in sorted(filenames):
            if not fn.endswith(".py"):
                continue
            path = os.path.join(dirpath, fn)
            rel = os.path.relpath(path, REPO).replace("\\", "/")
            if rel.startswith("EstateLibrary"):
                continue
            try:
                tree = ast.parse(open(path, encoding="utf-8", errors="replace").read())
            except SyntaxError:
                continue
            for node in ast.walk(tree):
                if not isinstance(node, ast.Call):
                    continue
                fn_node = node.func
                if isinstance(fn_node, ast.Attribute):
                    raw = ast.unparse(fn_node.value) + "." + fn_node.attr
                elif isinstance(fn_node, ast.Name):
                    raw = fn_node.id
                else:
                    continue
                if "subprocess" in raw:
                    short = "subprocess." + raw.split(".")[-1]
                elif raw.endswith((".join", ".wait", ".communicate")):
                    short = "." + raw.split(".")[-1]
                else:
                    continue
                if short not in CALLS:
                    continue
                for kw in node.keywords:
                    if (kw.arg == "timeout" and isinstance(kw.value, ast.Constant)
                            and isinstance(kw.value.value, (int, float))
                            and not isinstance(kw.value.value, bool)):
                        out.append((rel, short, kw.value.value, node.lineno))
    return out


class ArbitraryBoundsGuard(unittest.TestCase):
    def setUp(self):
        with open(os.path.join(REPO, REGISTRY), encoding="utf-8") as fh:
            self.registry = json.load(fh)
        self.keys = {(s["file"], s["call"], s["timeout"]) for s in self.registry["sites"]}

    def test_every_literal_timeout_is_registered_with_a_reason(self):
        registered = {(s["file"], s["call"], s["timeout"]): s for s in self.registry["sites"]}
        for s in self.registry["sites"]:
            self.assertTrue(s.get("reason"), f"registry entry without reason: {s}")
            self.assertIn(s.get("class"), ("transport", "probe", "metadata", "cleanup",
                                           "grandfathered", "bounded_work"))
        misses = []
        for rel, call, tmo, line in scan_literal_timeouts():
            if (rel, call, tmo) not in registered:
                misses.append(f"{rel}:{line} {call} timeout={tmo}")
        self.assertEqual(misses, [], "unregistered literal timeout(s) — slay (idle/progress mechanism) "
                                     "or register in ARBITRARY_BOUNDS_REGISTRY.json with a reason:\n"
                         + "\n".join(misses))

    def test_registry_has_no_stale_entries(self):
        found = {(f, c, t) for f, c, t, _ in scan_literal_timeouts()}
        stale = sorted(k for k in self.keys if k not in found)
        self.assertEqual(stale, [], f"registry entries no longer present in source: {stale}")

    def test_long_running_git_intake_and_suite_use_progress_not_wall_clock(self):
        intake = open(os.path.join(REPO, "Core", "recomposition", "github_intake.py"),
                      encoding="utf-8").read()
        self.assertIn("def _git_stream", intake)
        self.assertIn("idle_timeout", intake)
        self.assertNotIn("ls-tree\", \"-r\", \"-l\", \"--full-tree\", \"HEAD\", timeout=", intake)
        self.assertNotIn("timeout=1800", intake)
        suite = open(os.path.join(REPO, "Core", "recomposition", "suite.py"),
                     encoding="utf-8").read()
        self.assertIn("def _invoke_pytest", suite)
        self.assertIn("idle_timeout", suite)
        self.assertNotIn("errors=\"replace\", env=env, timeout=timeout,", suite)


if __name__ == "__main__":
    unittest.main()
