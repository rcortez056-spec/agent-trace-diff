import contextlib
import io
import json
import math
import os
import shutil
import tempfile
import unittest

from tracediff import diff as diff_module
from tracediff.batch import compare_folder, run_files
from tracediff.cli import main
from tracediff.diff import CHANGED, ONLY_A, ONLY_B, SAME, diff_traces, diff_values
from tracediff.load import TraceError, load_trace, parse_trace
from tracediff.report import group_title, render_folder_html, render_folder_text

HERE = os.path.dirname(__file__)
EXAMPLES = os.path.join(HERE, "..", "examples")


def step(name, **fields):
    return dict({"type": "tool", "name": name}, **fields)


GOOD = [step("fetch", out=1), step("classify", label="hot", score=0.9), step("send")]


class Folder(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.runs = os.path.join(self.tmp, "runs")
        os.mkdir(self.runs)
        self.good = self.write("good.json", GOOD, self.tmp)

    def write(self, name, data, folder=None):
        path = os.path.join(folder or self.runs, name)
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(data if isinstance(data, str) else json.dumps(data))
        return path

    def changed(self, label, score=0.9):
        return [GOOD[0], step("classify", label=label, score=score), GOOD[2]]

    def compare(self, **kw):
        return compare_folder(GOOD, run_files(self.runs, self.good), **kw)

    def run_cli(self, args):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(args)
        return code, out.getvalue(), err.getvalue()

    def test_same_place_and_fields_group_together_whatever_the_values(self):
        self.write("a.json", self.changed("warm"))
        self.write("b.json", self.changed("cold"))
        self.write("c.json", self.changed("warm"))
        summary = self.compare()
        self.assertEqual(len(summary["groups"]), 1)
        field = summary["groups"][0]["fields"][0]
        self.assertEqual((field["path"], field["baseline"]), ("label", "hot"))
        self.assertEqual(field["values"], [{"value": "warm", "runs": 2}, {"value": "cold", "runs": 1}])

    def test_different_fields_are_different_groups(self):
        self.write("a.json", self.changed("warm"))
        self.write("b.json", self.changed("hot", 0.1))
        self.assertEqual(len(self.compare()["groups"]), 2)

    def test_same_step_name_at_another_place_is_another_group(self):
        baseline = [step("search", q=1), step("search", q=2), step("search", q=3)]
        self.write("a.json", [step("search", q=9), baseline[1], baseline[2]])
        self.write("b.json", [baseline[0], baseline[1], step("search", q=9)])
        summary = compare_folder(baseline, run_files(self.runs, self.good))
        self.assertEqual([g["position"] for g in summary["groups"]], [1, 3])

    def test_largest_group_first(self):
        self.write("a.json", GOOD[1:])
        self.write("b.json", self.changed("warm"))
        self.write("c.json", self.changed("cold"))
        self.assertEqual([len(g["files"]) for g in self.compare()["groups"]], [2, 1])

    def test_extra_step_group(self):
        extra = [GOOD[0], step("lookup", out=2), GOOD[1], GOOD[2]]
        self.write("a.json", extra)
        self.write("b.json", [step("boot")] + GOOD)
        groups = self.compare()["groups"]
        self.assertEqual([(g["status"], g["position"]) for g in groups], [(ONLY_B, 0), (ONLY_B, 1)])
        self.assertEqual(group_title(groups[0]), "extra step tool:boot at the start")
        self.assertEqual(group_title(groups[1]), "extra step tool:lookup after baseline step 1")

    def test_missing_step_title(self):
        self.write("a.json", GOOD[:2])
        group = self.compare()["groups"][0]
        self.assertEqual(group["status"], ONLY_A)
        self.assertEqual(group_title(group), "baseline step 3 (tool:send) is missing")

    def test_only_the_first_difference_decides_the_group(self):
        self.write("a.json", self.changed("warm"))
        self.write("b.json", self.changed("warm")[:2])
        self.assertEqual(len(self.compare()["groups"]), 1)

    def test_matching_runs_and_bad_files(self):
        self.write("ok.json", GOOD)
        self.write("bad.json", "not json")
        self.write("notes.txt", "ignored")
        summary = self.compare()
        self.assertEqual(summary["matched"], ["ok.json"])
        self.assertEqual([b["file"] for b in summary["unreadable"]], ["bad.json"])
        self.assertEqual(summary["runs"], 2)

    def test_binary_file_is_reported_not_a_crash(self):
        with open(os.path.join(self.runs, "x.json"), "wb") as handle:
            handle.write(b"\xff\xfe\x00")
        self.assertIn("not UTF-8", self.compare()["unreadable"][0]["error"])

    def test_windows_byte_order_mark_is_accepted(self):
        with open(os.path.join(self.runs, "x.json"), "w", encoding="utf-8-sig") as handle:
            json.dump(GOOD, handle)
        self.assertEqual(self.compare()["matched"], ["x.json"])

    def test_baseline_inside_the_folder_is_skipped(self):
        inside = self.write("good.json", GOOD)
        self.write("a.json", GOOD)
        self.assertEqual([os.path.basename(p) for p in run_files(self.runs, inside)], ["a.json"])

    def test_empty_folder_is_an_error(self):
        with self.assertRaisesRegex(TraceError, "no .json"):
            run_files(self.runs, self.good)

    def test_long_value_lists_are_cut(self):
        for i in range(8):
            self.write("%d.json" % i, self.changed("v%d" % i))
        field = self.compare()["groups"][0]["fields"][0]
        self.assertEqual((len(field["values"]), field["more"]), (5, 3))

    def test_exit_codes(self):
        self.write("a.json", GOOD)
        self.assertEqual(self.run_cli([self.good, self.runs])[0], 0)
        self.write("b.json", self.changed("warm"))
        self.assertEqual(self.run_cli([self.good, self.runs])[0], 1)
        self.write("c.json", "{")
        code, out, _ = self.run_cli([self.good, self.runs])
        self.assertEqual(code, 2)
        self.assertIn("could not read c.json", out)

    def test_json_and_html_output(self):
        self.write("a.json", self.changed("warm"))
        page_path = os.path.join(self.tmp, "r.html")
        code, out, _ = self.run_cli([self.good, self.runs, "--json", "--html", page_path, "--note", "<n>"])
        self.assertEqual(code, 1)
        self.assertEqual(json.loads(out)["differing"], 1)
        with open(page_path, encoding="utf-8") as handle:
            page = handle.read()
        self.assertIn("Full comparison with a.json", page)
        self.assertIn("&lt;n&gt;", page)

    def test_reports_escape_trace_content(self):
        self.write("<b>.json" if os.name != "nt" else "b.json", self.changed("<script>x</script>"))
        page = render_folder_html(self.compare(), "good.json", "<runs>")
        self.assertNotIn("<script>x", page)
        self.assertNotIn("<runs>", page)
        self.assertNotIn("<b>.json", page)

    def test_text_report(self):
        self.write("a.json", self.changed("warm"))
        text = render_folder_text(self.compare(), "good.json", "runs")
        self.assertIn("1 run compared: 1 differ, in 1 group; 0 match", text)
        self.assertIn("baseline step 2 (tool:classify) changed: label", text)
        self.assertIn('"warm" in 1 run', text)

    def test_shipped_examples(self):
        baseline = load_trace(os.path.join(EXAMPLES, "run_a.json"))
        paths = run_files(os.path.join(EXAMPLES, "runs"), os.path.join(EXAMPLES, "run_a.json"))
        summary = compare_folder(baseline, paths, ["latency_ms"], 0.01)
        self.assertEqual([len(g["files"]) for g in summary["groups"]], [3, 2, 1])
        self.assertEqual(summary["matched"], ["run_07.json", "run_08.json"])


class Tolerance(unittest.TestCase):
    def test_nested_and_listed_numbers(self):
        a = {"x": {"y": [0.91, 5]}}
        b = {"x": {"y": [0.9100001, 5]}}
        self.assertEqual(len(diff_values(a, b)), 1)
        self.assertEqual(diff_values(a, b, tolerance=0.01), [])

    def test_the_limit_itself_counts_as_equal(self):
        self.assertEqual(diff_values(0.91, 0.90, tolerance=0.01), [])
        self.assertEqual(len(diff_values(0.91, 0.89, tolerance=0.01)), 1)

    def test_only_numbers_are_loosened(self):
        self.assertEqual(len(diff_values(True, 1, tolerance=5)), 1)
        self.assertEqual(len(diff_values(False, 0.001, tolerance=5)), 1)
        self.assertEqual(len(diff_values("1", "2", tolerance=5)), 1)
        self.assertEqual(len(diff_values(None, 0, tolerance=5)), 1)

    def test_nan_in_both_is_not_a_difference(self):
        self.assertEqual(diff_values(math.nan, math.nan), [])
        self.assertEqual(len(diff_values(math.nan, 1.0)), 1)

    def test_tolerance_keeps_loops_lined_up(self):
        a = [step("s", v=10.0), step("s", v=20.0), step("s", v=30.0)]
        b = [step("s", v=20.001), step("s", v=30.001)]
        result = diff_traces(a, b, tolerance=0.01)
        self.assertEqual([r["status"] for r in result["rows"]], [ONLY_A, SAME, SAME])

    def test_steps_around_an_anchor_are_still_paired(self):
        a = [step("s", v=1.0), step("s", v=20.0), step("s", v=3.0)]
        b = [step("s", v=7.0), step("s", v=20.001), step("s", v=9.0)]
        result = diff_traces(a, b, tolerance=0.01)
        self.assertEqual([r["status"] for r in result["rows"]], [CHANGED, SAME, CHANGED])

    def test_very_large_stretches_skip_the_near_search(self):
        old = diff_module.NEAR_LIMIT
        self.addCleanup(setattr, diff_module, "NEAR_LIMIT", old)
        diff_module.NEAR_LIMIT = 0
        a = [step("s", v=10.0), step("s", v=20.0)]
        result = diff_traces(a, [step("s", v=20.001)], tolerance=0.01)
        self.assertEqual([r["status"] for r in result["rows"]], [CHANGED, ONLY_A])

    def test_bad_tolerance_is_refused(self):
        for bad in ("-1", "abc", "nan", "inf"):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as ctx:
                main(["a", "b", "--tolerance", bad])
            self.assertEqual(ctx.exception.code, 2)


OPENAI = [
    {"role": "user", "content": "find lead 7"},
    {"role": "assistant", "content": None, "tool_calls": [
        {"id": "call_1", "type": "function", "function": {"name": "fetch", "arguments": '{"id": 7}'}}]},
    {"role": "tool", "tool_call_id": "call_1", "content": '{"company": "Acme"}'},
    {"role": "assistant", "content": "Found Acme."},
]

ANTHROPIC = [
    {"role": "user", "content": "find lead 7"},
    {"role": "assistant", "content": [{"type": "tool_use", "id": "toolu_9", "name": "fetch", "input": {"id": 7}}]},
    {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "toolu_9",
                                  "content": [{"type": "text", "text": '{"company": "Acme"}'}]}]},
    {"role": "assistant", "content": [{"type": "text", "text": "Found Acme."}]},
]


class Messages(unittest.TestCase):
    def test_both_shapes_give_the_same_steps(self):
        expected = [
            {"type": "message", "name": "user", "content": "find lead 7"},
            {"type": "tool", "name": "fetch", "input": {"id": 7}, "output": {"company": "Acme"}},
            {"type": "model", "name": "assistant", "content": "Found Acme."},
        ]
        self.assertEqual(parse_trace(json.dumps(OPENAI)), expected)
        self.assertEqual(parse_trace(json.dumps({"model": "m", "messages": ANTHROPIC})), expected)
        self.assertEqual(parse_trace("\n".join(json.dumps(m) for m in OPENAI)), expected)

    def test_call_ids_do_not_count_as_differences(self):
        other = json.loads(json.dumps(OPENAI).replace("call_1", "call_2"))
        self.assertTrue(diff_traces(parse_trace(json.dumps(OPENAI)), parse_trace(json.dumps(other)))["identical"])

    def test_failed_result_is_marked(self):
        log = json.loads(json.dumps(ANTHROPIC))
        log[2]["content"][0]["is_error"] = True
        self.assertTrue(parse_trace(json.dumps(log))[1]["failed"])

    def test_parallel_calls_are_matched_by_id(self):
        log = [{"role": "assistant", "tool_calls": [
            {"id": "1", "function": {"name": "a", "arguments": "{}"}},
            {"id": "2", "function": {"name": "b", "arguments": "not json"}}]},
            {"role": "tool", "tool_call_id": "2", "content": "second"},
            {"role": "tool", "tool_call_id": "1", "content": "first"}]
        steps = parse_trace(json.dumps(log))
        self.assertEqual([(s["name"], s["output"]) for s in steps], [("a", "first"), ("b", "second")])
        self.assertEqual(steps[1]["input"], "not json")

    def test_broken_logs_name_the_message(self):
        cases = [
            ([{"role": "tool", "tool_call_id": "x", "content": "1"}], "message 1: a tool result"),
            ([{"role": "assistant", "tool_calls": [{"id": "1"}]}], 'no "function"'),
            ([{"role": "assistant", "tool_calls": [{"function": {}}]}], "no name"),
            ([{"role": "robot", "content": "x"}], 'known "role"'),
        ]
        for log, words in cases:
            with self.assertRaisesRegex(TraceError, words):
                parse_trace(json.dumps({"messages": log}))

    def test_native_steps_that_carry_a_role_stay_native(self):
        steps = [{"name": "a", "role": "user"}, {"name": "b", "role": "assistant"}]
        self.assertEqual(parse_trace(json.dumps(steps)), steps)
        with self.assertRaisesRegex(TraceError, 'needs a "name"'):
            parse_trace(json.dumps([{"type": "tool", "role": "user"}]))
        typed = [{"type": "tool", "name": "a", "role": "tool"}]
        self.assertEqual(parse_trace(json.dumps(typed)), typed)


if __name__ == "__main__":
    unittest.main()
