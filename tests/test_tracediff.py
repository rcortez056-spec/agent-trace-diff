import contextlib
import io
import json
import os
import tempfile
import unittest

from tracediff.cli import main
from tracediff.diff import CHANGED, ONLY_A, ONLY_B, SAME, diff_traces, diff_values
from tracediff.load import TraceError, load_trace, parse_trace
from tracediff.report import render_html, render_text, show


def step(name, type="tool", **fields):
    out = {"type": type, "name": name}
    out.update(fields)
    return out


class LoadTests(unittest.TestCase):
    def test_json_list(self):
        self.assertEqual(len(parse_trace('[{"name": "a"}, {"name": "b"}]')), 2)

    def test_object_with_steps(self):
        self.assertEqual(len(parse_trace('{"run": 1, "steps": [{"name": "a"}]}')), 1)

    def test_jsonl(self):
        self.assertEqual(len(parse_trace('{"name": "a"}\n\n{"name": "b"}\n')), 2)

    def test_bad_line_names_the_line(self):
        with self.assertRaisesRegex(TraceError, "line 2"):
            parse_trace('{"name": "a"}\nnot json\n')

    def test_step_needs_a_name(self):
        with self.assertRaisesRegex(TraceError, "step 2"):
            parse_trace('[{"name": "a"}, {"output": 1}]')

    def test_step_must_be_object(self):
        with self.assertRaisesRegex(TraceError, "step 1"):
            parse_trace("[1, 2]")

    def test_wrong_top_level(self):
        with self.assertRaises(TraceError):
            parse_trace('{"no": "steps"}')

    def test_empty_file(self):
        with self.assertRaises(TraceError):
            parse_trace("")

    def test_missing_file(self):
        with self.assertRaisesRegex(TraceError, "cannot read"):
            load_trace("/definitely/not/here.json")


class DiffValuesTests(unittest.TestCase):
    def test_equal(self):
        self.assertEqual(diff_values({"a": [1, {"b": 2}]}, {"a": [1, {"b": 2}]}), [])

    def test_nested_change_path(self):
        changes = diff_values({"out": {"label": "hot"}}, {"out": {"label": "warm"}})
        self.assertEqual(changes, [{"path": "out.label", "kind": "changed", "a": "hot", "b": "warm"}])

    def test_added_and_removed_keys(self):
        changes = diff_values({"gone": 1}, {"new": 2})
        self.assertEqual([(c["path"], c["kind"]) for c in changes], [("gone", "removed"), ("new", "added")])

    def test_list_items(self):
        changes = diff_values({"x": [1, 2, 3]}, {"x": [1, 9]})
        self.assertEqual([(c["path"], c["kind"]) for c in changes], [("x[1]", "changed"), ("x[2]", "removed")])

    def test_true_is_not_one(self):
        self.assertEqual(len(diff_values({"x": True}, {"x": 1})), 1)

    def test_int_and_float_equal(self):
        self.assertEqual(diff_values({"x": 1}, {"x": 1.0}), [])

    def test_ignore_field_at_any_depth(self):
        a = {"latency_ms": 1, "out": {"latency_ms": 5, "v": 1}}
        b = {"latency_ms": 9, "out": {"latency_ms": 7, "v": 1}}
        self.assertEqual(diff_values(a, b, ignore=frozenset(["latency_ms"])), [])

    def test_type_change(self):
        changes = diff_values({"x": {"a": 1}}, {"x": [1]})
        self.assertEqual(changes[0]["kind"], "changed")


class AlignmentTests(unittest.TestCase):
    def test_identical(self):
        trace = [step("a"), step("b")]
        result = diff_traces(trace, trace)
        self.assertTrue(result["identical"])
        self.assertIsNone(result["first_difference"])
        self.assertEqual(result["counts"][SAME], 2)

    def test_changed_step(self):
        result = diff_traces([step("a", output=1)], [step("a", output=2)])
        self.assertEqual(result["rows"][0]["status"], CHANGED)
        self.assertEqual(result["first_difference"], 0)

    def test_step_only_in_a_and_only_in_b(self):
        result = diff_traces([step("a"), step("gone"), step("z")], [step("a"), step("new"), step("z")])
        statuses = [r["status"] for r in result["rows"]]
        self.assertEqual(statuses, [SAME, ONLY_A, ONLY_B, SAME])
        self.assertEqual(result["first_difference"], 1)

    def test_extra_step_does_not_shift_the_rest(self):
        a = [step("a"), step("b"), step("c")]
        b = [step("a"), step("extra"), step("b"), step("c")]
        result = diff_traces(a, b)
        self.assertEqual([r["status"] for r in result["rows"]], [SAME, ONLY_B, SAME, SAME])

    def test_extra_retry_shows_as_only_in_b_with_its_content(self):
        a = [step("call", output="ok")]
        b = [step("call", output="timeout"), step("call", output="ok")]
        result = diff_traces(a, b)
        self.assertEqual([r["status"] for r in result["rows"]], [ONLY_B, SAME])
        self.assertEqual(result["rows"][0]["detail"], {"output": "timeout"})
        self.assertEqual(result["rows"][0]["b_index"], 1)

    def test_one_skipped_call_in_a_loop_is_one_difference(self):
        a = [step("search", output=i) for i in range(10)]
        b = [step("search", output=i) for i in range(10) if i != 4]
        result = diff_traces(a, b)
        self.assertEqual(result["counts"][ONLY_A], 1)
        self.assertEqual(result["counts"][CHANGED], 0)
        self.assertEqual(result["counts"][SAME], 9)

    def test_changed_step_and_extra_step_in_the_same_stretch(self):
        a = [step("a"), step("work", output=1), step("z")]
        b = [step("a"), step("work", output=2), step("extra"), step("z")]
        result = diff_traces(a, b)
        self.assertEqual([(r["status"], r["label"]) for r in result["rows"]],
                         [(SAME, "tool:a"), (CHANGED, "tool:work"), (ONLY_B, "tool:extra"), (SAME, "tool:z")])

    def test_ignored_fields_do_not_break_the_anchors(self):
        a = [step("x", output=i, latency_ms=i) for i in range(6)]
        b = [step("x", output=i, latency_ms=99) for i in range(6) if i != 2]
        result = diff_traces(a, b, ignore=["latency_ms"])
        self.assertEqual((result["counts"][SAME], result["counts"][ONLY_A], result["counts"][CHANGED]), (5, 1, 0))

    def test_model_and_tool_with_same_name_do_not_match(self):
        result = diff_traces([step("x", type="tool")], [step("x", type="model")])
        self.assertEqual([r["status"] for r in result["rows"]], [ONLY_A, ONLY_B])

    def test_ignored_nested_field_is_not_reported_in_a_paired_step(self):
        # Regression: the ignore set was not passed to the per-step diff, so a
        # nested ignored field that changed still showed the step as CHANGED.
        a = [{"name": "a", "out": {"x": 1, "latency_ms": 5}}]
        b = [{"name": "a", "out": {"x": 1, "latency_ms": 99}}]
        result = diff_traces(a, b, ignore=["latency_ms"])
        self.assertTrue(result["identical"])
        self.assertEqual(result["rows"][0]["changes"], [])
        c = [{"name": "a", "out": {"x": 2, "latency_ms": 99}}]
        changed = diff_traces(a, c, ignore=["latency_ms"])
        self.assertEqual([x["path"] for x in changed["rows"][0]["changes"]], ["out.x"])

    def test_ignore_whole_field(self):
        a = [step("a", latency_ms=1, output=1)]
        b = [step("a", latency_ms=500, output=1)]
        self.assertEqual(diff_traces(a, b)["counts"][CHANGED], 1)
        self.assertTrue(diff_traces(a, b, ignore=["latency_ms"])["identical"])

    def test_untyped_steps(self):
        result = diff_traces([{"name": "a"}], [{"name": "a"}])
        self.assertTrue(result["identical"])
        self.assertEqual(result["rows"][0]["label"], "a")

    def test_both_empty(self):
        self.assertTrue(diff_traces([], [])["identical"])


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.result = diff_traces(
            [step("a", output={"v": "x"}), step("gone")],
            [step("a", output={"v": "y"})],
        )

    def test_text_names_first_difference(self):
        text = render_text(self.result, "one.json", "two.json")
        self.assertIn("one.json (2 steps) vs two.json (1 steps)", text)
        self.assertIn('output.v: "x" -> "y"', text)
        self.assertIn("First difference: CHANGED, step A1/B1 (tool:a)", text)
        self.assertIn("0 same, 1 changed, 1 only in A, 0 only in B", text)

    def test_text_shows_content_of_one_sided_steps(self):
        result = diff_traces([step("a")], [step("a"), step("extra", output={"error": "timeout"})])
        text = render_text(result)
        self.assertIn("--/B2", text)
        self.assertIn('output: {"error": "timeout"}', text)

    def test_text_identical(self):
        trace = [step("a")]
        self.assertIn("Identical", render_text(diff_traces(trace, trace)))

    def test_html_escapes_trace_content(self):
        evil = [step("<script>alert(1)</script>", output="<img src=x onerror=alert(2)>")]
        other = [step("<script>alert(1)</script>", output="<b>")]
        page = render_html(diff_traces(evil, other), "<a>.json", "b.json")
        self.assertNotIn("<script>alert", page)
        self.assertNotIn("<img src=x", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertIn("&lt;a&gt;.json", page)

    def test_html_is_one_page(self):
        page = render_html(self.result)
        self.assertTrue(page.startswith("<!doctype html>"))
        self.assertNotIn("http://", page)
        self.assertNotIn("<script", page)

    def test_show_truncates_long_values(self):
        self.assertTrue(len(show("x" * 500)) <= 70)
        self.assertTrue(show("x" * 500).endswith("…"))


class CliTests(unittest.TestCase):
    def run_cli(self, argv):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def write_trace(self, folder, name, steps):
        path = os.path.join(folder, name)
        with open(path, "w", encoding="utf-8") as handle:
            json.dump(steps, handle)
        return path

    def test_identical_exit_0(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = self.write_trace(tmp, "a.json", [step("x")])
            code, out, _ = self.run_cli([a, a])
            self.assertEqual(code, 0)
            self.assertIn("Identical", out)

    def test_different_exit_1(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = self.write_trace(tmp, "a.json", [step("x", output=1)])
            b = self.write_trace(tmp, "b.json", [step("x", output=2)])
            code, out, _ = self.run_cli([a, b])
            self.assertEqual(code, 1)
            self.assertIn("CHANGED", out)

    def test_bad_file_exit_2(self):
        code, _, err = self.run_cli(["/no/such/a.json", "/no/such/b.json"])
        self.assertEqual(code, 2)
        self.assertIn("cannot read", err)

    def test_ignore_flag(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = self.write_trace(tmp, "a.json", [step("x", latency_ms=1)])
            b = self.write_trace(tmp, "b.json", [step("x", latency_ms=2)])
            self.assertEqual(self.run_cli([a, b])[0], 1)
            self.assertEqual(self.run_cli([a, b, "--ignore", "latency_ms"])[0], 0)

    def test_json_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = self.write_trace(tmp, "a.json", [step("x", output=1)])
            b = self.write_trace(tmp, "b.json", [step("x", output=2)])
            code, out, _ = self.run_cli([a, b, "--json"])
            data = json.loads(out)
            self.assertEqual(code, 1)
            self.assertEqual(data["rows"][0]["changes"][0]["path"], "output")

    def test_html_report_written(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = self.write_trace(tmp, "a.json", [step("x", output=1)])
            b = self.write_trace(tmp, "b.json", [step("x", output=2)])
            report = os.path.join(tmp, "report.html")
            code, out, _ = self.run_cli([a, b, "--html", report])
            self.assertEqual(code, 1)
            self.assertIn("HTML report written", out)
            with open(report, encoding="utf-8") as handle:
                self.assertIn("agent-trace-diff", handle.read())

    def test_html_note_is_shown_and_escaped(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = self.write_trace(tmp, "a.json", [step("x")])
            report = os.path.join(tmp, "r.html")
            self.run_cli([a, a, "--html", report, "--note", "Made-up <demo> data"])
            with open(report, encoding="utf-8") as handle:
                page = handle.read()
            self.assertIn("Made-up &lt;demo&gt; data", page)

    def test_html_unwritable_exit_2(self):
        with tempfile.TemporaryDirectory() as tmp:
            a = self.write_trace(tmp, "a.json", [step("x")])
            code, _, err = self.run_cli([a, a, "--html", os.path.join(tmp, "no", "such", "dir.html")])
            self.assertEqual(code, 2)
            self.assertIn("cannot write", err)


if __name__ == "__main__":
    unittest.main()
