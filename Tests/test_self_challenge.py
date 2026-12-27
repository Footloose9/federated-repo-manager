"""Tests for the L4 self-challenge loop (self-play over the estate's own pins)."""
import json
import pathlib
import shutil
import tempfile
import unittest

from Core.recomposition import self_challenge as sc

REPO = pathlib.Path(__file__).resolve().parents[1]


def _fixture(tmp: pathlib.Path):
    """Copy the live lexicon and every pinned source into a self-contained temp estate."""
    (tmp / "engine_state").mkdir(parents=True, exist_ok=True)
    shutil.copy2(REPO / "engine_state" / "lexicon.jsonl", tmp / "engine_state" / "lexicon.jsonl")
    for pin in sc.collect_pins(REPO):
        loc = pin["locator"]
        src = pathlib.Path(loc) if pathlib.Path(loc).is_absolute() else REPO / loc
        dst = tmp / loc
        dst.parent.mkdir(parents=True, exist_ok=True)
        if src.is_file():
            try:
                dst.write_bytes(src.read_bytes())
            except OSError:
                pass
    for rel in ("Core/recomposition/self_challenge.py", "Core/recomposition/consume.py",
                "Core/recomposition/trace_gap.py", "Faculties/gadfly.py",
                "Core/gadfly_counterexamples.py", "engine_state/proof.json",
                "engine_state/math_bridge.json", "engine_state/physics_surface.json",
                "engine_state/trace_gap.json"):
        if not (tmp / rel).exists() and (REPO / rel).is_file():
            (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
            (tmp / rel).write_bytes((REPO / rel).read_bytes())


class SelfChallengeTests(unittest.TestCase):
    def test_students_disagree_on_mutated_pin_and_oracle_is_strict(self):
        pin = {"term": "T", "locator": "x", "bytes": 3, "sha256": sc._bytes_sha(b"abc")}
        data = b"abc!"
        self.assertTrue(sc._answer("pin_existence", pin, data)["pin_current"])
        self.assertFalse(sc._answer("pin_size", pin, data)["pin_current"])
        self.assertFalse(sc._answer("pin_digest", pin, data)["pin_current"])
        self.assertFalse(sc._oracle(pin, data)["pin_current"])
        self.assertTrue(sc._oracle(pin, b"abc")["pin_current"])
        self.assertFalse(sc._oracle(pin, None)["pin_current"])

    def test_commitment_hides_oracle_until_reveal(self):
        a, b = {"pin_current": True}, {"pin_current": False}
        self.assertNotEqual(sc._commit(a), sc._commit(b))
        self.assertEqual(sc._commit(a), sc._commit({"pin_current": True}))

    def test_run_in_temp_estate_passes_and_records_all_kinds(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            _fixture(tmp)
            snap = sc.run(tmp)
            self.assertTrue(snap["ok"], snap.get("review"))
            self.assertEqual(snap["review"]["verdict"], "CLEAN")
            self.assertEqual(snap["challenges"][0]["verdict"], "OPPOSED")
            self.assertTrue(snap["challenges"][1]["ok"])
            self.assertEqual(snap["retests"][0]["status"], "PASS")
            rows = [json.loads(l) for l in (tmp / "engine_state" / "self_challenge.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
            kinds = {r["kind"] for r in rows}
            for k in ("assignment", "student_answer", "reveal", "playoff_round",
                      "gadfly_challenge", "correction", "retest", "review", "run"):
                self.assertIn(k, kinds)
            self.assertTrue(all(r["commitment_ok"] for r in rows if r["kind"] == "reveal"))
            # per task: assignment precedes every answer, which precede the reveal
            assign = {r["task_id"]: r["seq"] for r in rows if r["kind"] == "assignment"}
            reveal = {r["task_id"]: r["seq"] for r in rows if r["kind"] == "reveal"}
            for r in rows:
                if r["kind"] == "student_answer":
                    self.assertLess(assign[r["task_id"]], r["seq"])
                    self.assertLess(r["seq"], reveal[r["task_id"]])
            self.assertTrue(assign and reveal)
            self.assertTrue((tmp / "engine_state" / "self_challenge_elo.json").is_file())
            st = sc.status(tmp)
            self.assertTrue(st["fresh"])
            # a second run appends rather than replaces, and elo persists
            n1 = len(rows)
            sc.run(tmp)
            rows2 = [json.loads(l) for l in (tmp / "engine_state" / "self_challenge.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
            self.assertGreater(len(rows2), n1)
            self.assertEqual(len(rows2), sum(1 for _ in rows2))
            # changing a consumed input makes the snapshot stale
            (tmp / "engine_state" / "lexicon.jsonl").write_text((tmp / "engine_state" / "lexicon.jsonl").read_text(encoding="utf-8") + "\n", encoding="utf-8")
            self.assertFalse(sc.status(tmp)["fresh"])

    def test_r013_frozen_response_format_contract_is_strict(self):
        rf = sc.response_format({"pin_current": "boolean"})
        self.assertEqual(rf["required"], ["pin_current"])
        self.assertIs(rf["additionalProperties"], False)
        with self.assertRaises(ValueError):
            sc.response_format({"pin_current": "float"})
        with self.assertRaises(ValueError):
            sc.response_format({})
        self.assertTrue(sc.answer_conforms({"pin_current": True}, sc.ANSWER_FIELD_TYPES))
        self.assertFalse(sc.answer_conforms({"pin_current": 1}, sc.ANSWER_FIELD_TYPES))
        self.assertFalse(sc.answer_conforms({"pin_current": True, "x": 1}, sc.ANSWER_FIELD_TYPES))
        self.assertFalse(sc.answer_conforms({"pin_current": "true"}, sc.ANSWER_FIELD_TYPES))
        self.assertEqual(sc.parse_answer('{"pin_current": false}'), {"pin_current": False})
        self.assertIsNone(sc.parse_answer('{"pin_current": true, "pin_current": false}'))
        self.assertIsNone(sc.parse_answer('{"pin_current": NaN}'))
        self.assertIsNone(sc.parse_answer("[true]"))
        self.assertIsNone(sc.parse_answer("pin_current is true"))
        self.assertIsNone(sc.parse_answer(None))

    def test_local_routes_collapse_aliases_by_digest(self):
        from unittest import mock
        from Core.recomposition import local_bridge
        tags = {"models": [
            {"name": "a:1", "digest": "d1", "size": 10, "details": {"family": "llama"}},
            {"name": "a:1-hermes", "digest": "d1", "size": 10, "details": {"family": "llama"}},
            {"name": "b:1", "digest": "d2", "size": 20, "details": {"family": "qwen"}},
            {"name": "embed:1", "digest": "d3", "size": 5, "details": {"family": "nomic-bert"}},
        ]}
        with mock.patch.object(local_bridge, "_get", return_value=tags):
            rs = sc.local_routes("http://127.0.0.1:11434")
        self.assertEqual([r["name"] for r in rs], ["a:1", "b:1"])
        with mock.patch.object(local_bridge, "_get", side_effect=OSError("down")):
            self.assertEqual(sc.local_routes("http://127.0.0.1:11434"), [])

    def test_llama_cpp_listing_fallback_and_provider_forwarded(self):
        from unittest import mock
        from Core.recomposition import local_bridge
        body = {"data": [
            {"id": "g2-1b", "meta": {"size": 807694464, "ftype": "Q8_0"}},
            {"id": "g2-3b", "meta": {"size": 2019377696, "ftype": "Q4_K_M"}},
        ]}
        seen = []

        def fake_get(url, path, timeout=5):
            seen.append(path)
            if path == "/api/tags":
                raise OSError("404")
            return body

        with mock.patch.object(local_bridge, "_get", side_effect=fake_get):
            self.assertEqual([r["name"] for r in sc.local_routes("http://127.0.0.1:18080")],
                             ["g2-1b", "g2-3b"])
            self.assertEqual(sc.local_routes("http://127.0.0.1:18080", "llama_cpp")[0]["digest"],
                             "meta:807694464:Q8_0")
            calls = []

            def fake_ask(model, prompt, **kw):
                calls.append(dict(kw, model=model))
                return {"response": {"response": "nope"}, "error": None}

            with tempfile.TemporaryDirectory() as td:
                tmp = pathlib.Path(td)
                _fixture(tmp)
                with mock.patch.object(local_bridge, "ask", side_effect=fake_ask):
                    snap = sc.run(tmp, local_models=[], url="http://127.0.0.1:18080")
            self.assertTrue(calls)
            self.assertTrue(all(c["url"] == "http://127.0.0.1:18080" and c["provider"] == "llama_cpp"
                                for c in calls))
            self.assertEqual([r["name"] for r in snap["local_participants"]["routes"]],
                             ["g2-1b", "g2-3b"])

    def test_local_model_participant_route_is_hypothesis_and_honest_when_malformed(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            _fixture(tmp)
            calls = []

            def fake_ask(model, prompt):
                calls.append(model)
                if model == "m-good":
                    body = prompt.split("REQUIRED LINES (emit every one, exact wording):\n", 1)[1]
                    body = body.split("\n\nOPTIONAL LINES", 1)[0].splitlines()
                    return {"response": {"response": "\n".join(body + ['{"pin_current": true}'])},
                            "error": None}
                return {"response": {"response": "pin_current: true"}, "error": None}

            snap = sc.run(tmp, local_models=["m-good", "m-bad"], local_ask=fake_ask)
            self.assertTrue(snap["ok"], snap.get("review"))
            self.assertEqual(snap["review"]["verdict"], "CLEAN")
            lp = snap["local_participants"]
            self.assertEqual(lp["status"], "SELECTED")
            self.assertEqual(lp["epistemic_state"], "HYPOTHESIS")
            self.assertEqual(lp["authority_effect"], "NONE")
            self.assertEqual(lp["models"], ["local:m-good", "local:m-bad"])
            rows = [json.loads(l) for l in (tmp / "engine_state" / "self_challenge.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
            loc = [r for r in rows if r.get("kind") == "student_answer" and r.get("source") == "local_model"]
            self.assertTrue(loc)
            self.assertTrue(all(r["epistemic_state"] == "HYPOTHESIS" and r["authority_effect"] == "NONE" for r in loc))
            self.assertTrue(all(r["conforms"] for r in loc if r["student"] == "local:m-good"))
            self.assertTrue(all(not r["conforms"] and r["assessment"] == "UNSCORABLE_FORMAT"
                                for r in loc if r["student"] == "local:m-bad"))
            self.assertTrue(all(r["answer"] is None for r in loc if r["student"] == "local:m-bad"))
            # frozen oracle store retains verified bytes; freeze precedes assignment precedes answers precedes reveal
            self.assertTrue((tmp / "engine_state" / sc.ORACLE_STORE_NAME).is_file())
            freeze = {r["task_id"]: r["seq"] for r in rows if r.get("kind") == "oracle_freeze"}
            assign = {r["task_id"]: r["seq"] for r in rows if r.get("kind") == "assignment"}
            reveal = {r["task_id"]: r["seq"] for r in rows if r.get("kind") == "reveal"}
            for tid, aseq in assign.items():
                self.assertLess(freeze[tid], aseq)
            for r in loc:
                self.assertLess(assign[r["task_id"]], r["seq"])
                self.assertLess(r["seq"], reveal[r["task_id"]])
            self.assertTrue(all(r.get("oracle_ref_verified") and r.get("oracle_conforms")
                                for r in rows if r.get("kind") == "reveal"))
            self.assertEqual(set(calls), {"m-good", "m-bad"})

    def test_single_local_model_is_insufficient_and_route_failure_is_not_fatal(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            _fixture(tmp)
            snap = sc.run(tmp, local_models=["only-one"], local_ask=lambda m, p: {})
            self.assertTrue(snap["ok"])
            self.assertEqual(snap["local_participants"]["status"], "INSUFFICIENT_DISTINCT_ROUTES")
            self.assertEqual(snap["local_participants"]["models"], [])
            self.assertEqual(snap["local_participants"]["answers"], 0)

    def test_local_transport_error_is_recorded_not_fatal(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            _fixture(tmp)

            def boom(model, prompt):
                raise OSError("connection refused")

            snap = sc.run(tmp, local_models=["a", "b"], local_ask=boom)
            self.assertTrue(snap["ok"])
            self.assertEqual(snap["review"]["verdict"], "CLEAN")
            lp = snap["local_participants"]
            self.assertEqual(lp["assessments"]["UNRESOLVED"], lp["answers"])
            self.assertGreater(lp["answers"], 0)

    def test_local_answer_gate_accepts_only_exact_pinned_rendering(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            _fixture(tmp)

            def required(prompt):
                body = prompt.split("REQUIRED LINES (emit every one, exact wording):\n", 1)[1]
                return body.split("\n\nOPTIONAL LINES", 1)[0].splitlines()

            def ask(model, prompt):
                body = required(prompt)
                if model == "m-exact":
                    text = "\n".join(body + ['{"pin_current": true}'])
                elif model == "m-opposite":
                    text = "\n".join(body + ['{"pin_current": false}'])
                elif model == "m-dropped":
                    text = '{"pin_current": true}'
                elif model == "m-reworded":
                    text = "\n".join(body[:-1] + [body[-1] + " now"] + ['{"pin_current": true}'])
                else:
                    text = "\n".join(body + body + ['{"pin_current": true}'])
                return {"response": {"response": text}, "error": None}

            snap = sc.run(tmp, local_models=["m-exact", "m-opposite", "m-dropped", "m-reworded", "m-dup"], local_ask=ask)
            self.assertTrue(snap["ok"], snap.get("review"))
            rows = [json.loads(l) for l in (tmp / "engine_state" / "self_challenge.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
            by = {r["model"]: r for r in rows if r.get("kind") == "student_answer" and r.get("source") == "local_model"}
            self.assertEqual(len(by), 5)
            for name in ("m-exact", "m-opposite"):
                self.assertEqual(by[name]["gate_outcome"], "ACCEPT")
                self.assertEqual(by[name]["status"], "COMMITTED")
                self.assertTrue(by[name]["conforms"])
            self.assertEqual({by["m-exact"]["assessment"], by["m-opposite"]["assessment"]},
                             {"MATCHED_DECLARED_ORACLE", "DIFFERS_FROM_DECLARED_ORACLE"})
            for name, token in (("m-dropped", "MISSING_REQUIRED"), ("m-reworded", "UNSUPPORTED_LINES"),
                                ("m-dup", "DUPLICATE_LINES")):
                r = by[name]
                self.assertEqual(r["gate_outcome"], "REJECT")
                self.assertEqual(r["status"], "REJECTED_BY_ANSWER_GATE")
                self.assertIsNone(r["answer"])
                self.assertFalse(r["conforms"])
                self.assertIn(token, r["gate_reason"])
            self.assertIn("UNSUPPORTED_LINES", by["m-reworded"]["gate_reason"])
            self.assertIn("MISSING_REQUIRED", by["m-reworded"]["gate_reason"])
            gate = snap["local_participants"]["answer_gate"]
            self.assertEqual(gate["contract"], "FABRICA_ANSWER_CHECK_V1")
            self.assertEqual((gate["accepted"], gate["rejected"], gate["unresolved"]), (8, 12, 0))

    def test_cli_forwards_local_url_to_local_route(self):
        from unittest import mock
        from Core.recomposition import cli
        with mock.patch.object(sc, "run", return_value={"ok": True}) as run, \
                mock.patch.object(cli, "_print"):
            rc = cli.main(["self-challenge", "--action", "run", "--local",
                           "--local-url", "http://127.0.0.1:18080"])
            self.assertEqual(rc, 0)
            run.assert_called_once_with(local_models=[], url="http://127.0.0.1:18080",
                                        local_provider=None)
            run.reset_mock()
            cli.main(["self-challenge", "--action", "run", "--local"])
            run.assert_called_once_with(local_models=[], url=None, local_provider=None)
            run.reset_mock()
            cli.main(["self-challenge", "--action", "run", "--local",
                      "--local-provider", "llama_cpp"])
            run.assert_called_once_with(local_models=[], url=None, local_provider="llama_cpp")
            run.reset_mock()
            cli.main(["self-challenge", "--action", "run"])
            run.assert_called_once_with()

    def test_explicit_model_aliases_sharing_digest_are_rejected(self):
        from unittest import mock
        from Core.recomposition import local_bridge
        tags = {"models": [
            {"name": "a:1", "digest": "dA", "size": 10, "details": {"family": "qwen"}},
            {"name": "a:1-hermes", "digest": "dA", "size": 10, "details": {"family": "qwen"}},
            {"name": "b:1", "digest": "dB", "size": 20, "details": {"family": "qwen"}},
        ]}
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            _fixture(tmp)
            with mock.patch.object(local_bridge, "_get", return_value=tags):
                with self.assertRaises(sc.LocalRouteError) as cm:
                    sc.run(tmp, local_models=["a:1", "a:1-hermes"],
                           url="http://127.0.0.1:11434")
        self.assertIn("duplicate local route digest", str(cm.exception))

    def test_explicit_local_endpoint_failure_is_not_silent(self):
        from unittest import mock
        from Core.recomposition import local_bridge
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            _fixture(tmp)
            with mock.patch.object(local_bridge, "_get", side_effect=OSError("connection refused")):
                with self.assertRaises(sc.LocalRouteError) as cm:
                    sc.run(tmp, local_models=["x"], url="http://127.0.0.1:11434")
            self.assertIn("unreachable local endpoint", str(cm.exception))
            with self.assertRaises(sc.LocalRouteError) as cm:
                sc.run(tmp, local_models=[], local_endpoints=[{"url": "http://192.0.2.1:11434"}])
            self.assertIn("loopback", str(cm.exception))

    def test_local_endpoints_route_each_provider_by_digest(self):
        from unittest import mock
        from Core.recomposition import local_bridge
        tags = {"models": [
            {"name": "a:1", "digest": "dA", "size": 10, "details": {"family": "qwen"}}]}
        llama = {"data": [{"id": "b:1", "meta": {"size": 10, "ftype": "Q4_K_M"}}]}

        def fake_get(url, path, timeout=5):
            if url == "http://127.0.0.1:11434" and path == "/api/tags":
                return tags
            if url == "http://127.0.0.1:18080" and path == "/v1/models":
                return llama
            raise OSError("404")

        calls = []

        def fake_ask(model, prompt, **kw):
            calls.append(dict(kw, model=model))
            return {"response": {"response": "nope"}, "error": None}

        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            _fixture(tmp)
            with mock.patch.object(local_bridge, "_get", side_effect=fake_get), \
                    mock.patch.object(local_bridge, "ask", side_effect=fake_ask):
                snap = sc.run(tmp, local_models=[], local_endpoints=[
                    {"url": "http://127.0.0.1:11434", "provider": None, "model": None},
                    {"url": "http://127.0.0.1:18080", "provider": "llama_cpp", "model": "b:1"},
                ])
        lp = snap["local_participants"]
        self.assertEqual(lp["status"], "SELECTED")
        self.assertEqual(lp["models"], ["local:a:1", "local:b:1"])
        routes = {r["name"]: r for r in lp["routes"]}
        self.assertEqual((routes["a:1"]["provider"], routes["a:1"]["url"]),
                         ("ollama", "http://127.0.0.1:11434"))
        self.assertEqual((routes["b:1"]["provider"], routes["b:1"]["url"]),
                         ("llama_cpp", "http://127.0.0.1:18080"))
        self.assertEqual(routes["a:1"]["digest"], "dA")
        self.assertEqual(routes["b:1"]["digest"], "meta:10:Q4_K_M")
        self.assertEqual({(c["model"], c["provider"], c["url"]) for c in calls},
                         {("a:1", "ollama", "http://127.0.0.1:11434"),
                          ("b:1", "llama_cpp", "http://127.0.0.1:18080")})

    def test_local_endpoints_reject_duplicate_digest_across_endpoints(self):
        from unittest import mock
        from Core.recomposition import local_bridge

        def fake_get(url, path, timeout=5):
            if path != "/api/tags":
                raise OSError("404")
            return {"models": [{"name": "a:1" if "11434" in url else "b:1",
                                "digest": "dSAME", "details": {"family": "x"}}]}

        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            _fixture(tmp)
            with mock.patch.object(local_bridge, "_get", side_effect=fake_get):
                with self.assertRaises(sc.LocalRouteError) as cm:
                    sc.run(tmp, local_models=[], local_endpoints=[
                        {"url": "http://127.0.0.1:11434"},
                        {"url": "http://127.0.0.1:11435"},
                    ])
        self.assertIn("duplicate local route digest", str(cm.exception))

    def test_cli_local_route_validation_and_forwarding(self):
        import contextlib
        import io
        from unittest import mock
        from Core.recomposition import cli
        bad_invocations = [
            ["self-challenge", "--action", "run", "--local-url", "http://127.0.0.1:11434"],
            ["self-challenge", "--action", "status", "--local"],
            ["self-challenge", "--action", "run", "--local-route", "http://127.0.0.1:11434",
             "--local-model", "a:1"],
            ["self-challenge", "--action", "run", "--local-route", "http://127.0.0.1:11434",
             "--local-url", "http://127.0.0.1:11434"],
        ]
        with mock.patch.object(sc, "run", return_value={"ok": True}) as run:
            for argv in bad_invocations:
                err = io.StringIO()
                with contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as cm:
                    cli.main(argv)
                self.assertEqual(cm.exception.code, 2, argv)
                run.assert_not_called()
            with mock.patch.object(cli, "_print"):
                rc = cli.main(["self-challenge", "--action", "run",
                               "--local-route", "http://127.0.0.1:11434,ollama",
                               "--local-route", "http://127.0.0.1:18080,llama_cpp,b:1"])
            self.assertEqual(rc, 0)
            run.assert_called_once_with(local_models=[], local_endpoints=[
                {"url": "http://127.0.0.1:11434", "provider": "ollama", "model": None},
                {"url": "http://127.0.0.1:18080", "provider": "llama_cpp", "model": "b:1"},
            ])
            run.reset_mock()
            printed = []
            run.side_effect = sc.LocalRouteError("unreachable local endpoint")
            with mock.patch.object(cli, "_print", side_effect=printed.append):
                rc = cli.main(["self-challenge", "--action", "run",
                               "--local-route", "http://127.0.0.1:11434"])
            self.assertEqual(rc, 2)
            self.assertEqual(printed[-1]["error"], "LocalRouteError")
            self.assertIn("unreachable", printed[-1]["detail"])

    def test_trace_gap_snapshot_is_not_a_freshness_input(self):
        """trace_gap.json is a verification OUTPUT that itself reads this loop's
        freshness (godmode self_challenge_loop).  Hashing it as an input made
        every trace-gap run invalidate the snapshot it had just verified."""
        self.assertNotIn("engine_state/trace_gap.json", sc.INPUTS)
        with tempfile.TemporaryDirectory() as td:
            tmp = pathlib.Path(td)
            _fixture(tmp)
            snap = sc.run(tmp)
            self.assertTrue(snap["ok"], snap.get("review"))
            self.assertTrue(sc.status(tmp)["fresh"])
            tg = tmp / "engine_state" / "trace_gap.json"
            tg.write_text(tg.read_text(encoding="utf-8") + "\n", encoding="utf-8")
            self.assertTrue(sc.status(tmp)["fresh"],
                            "a changed trace-gap snapshot must not stale the challenge loop")

    def test_lexicon_term_pins_engine_file(self):
        from Core.recomposition import lexicon
        st = lexicon.Store(str(REPO / "engine_state" / "lexicon.jsonl"), create=False)
        self.assertIn("SELF_CHALLENGE_LOOP", st.definitions)
        d = st.definitions["SELF_CHALLENGE_LOOP"]
        self.assertEqual(d["state"], "DERIVED")
        self.assertEqual(d["core"]["file"], "Core/recomposition/self_challenge.py")
        self.assertTrue(any(e.get("subject") == "SELF_CHALLENGE_LOOP" for e in st.edges.values()))


if __name__ == "__main__":
    unittest.main()
