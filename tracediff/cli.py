import argparse
import json
import math
import os
import sys

from . import __version__
from .batch import compare_folder, run_files
from .diff import diff_traces
from .load import TraceError, load_trace
from .report import render_folder_html, render_folder_text, render_html, render_text


def tolerance_value(text):
    try:
        value = float(text)
    except ValueError:
        value = -1.0
    if not (value >= 0 and math.isfinite(value)):
        raise argparse.ArgumentTypeError("must be a number, 0 or more")
    return value


def build_parser():
    parser = argparse.ArgumentParser(
        prog="tracediff",
        description="Find where runs of an agent split apart.",
    )
    parser.add_argument("run_a", help="trace file for the first run (JSON or JSONL)")
    parser.add_argument("run_b", help="trace file for the second run, or a folder of runs to compare with the first")
    parser.add_argument("--ignore", action="append", default=[], metavar="FIELD",
                        help="skip this field everywhere, e.g. timestamp or latency_ms (repeatable)")
    parser.add_argument("--tolerance", type=tolerance_value, default=0.0, metavar="N",
                        help="treat numbers that differ by no more than N as equal")
    parser.add_argument("--html", metavar="FILE", help="also write a self-contained HTML report to FILE")
    parser.add_argument("--note", metavar="TEXT", help="a line of text to show under the title in the HTML report")
    parser.add_argument("--json", action="store_true", help="print the result as JSON instead of text")
    parser.add_argument("--version", action="version", version="tracediff " + __version__)
    return parser


def write_html(path, page):
    try:
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(page)
    except OSError as error:
        print("tracediff: cannot write %s: %s" % (path, error.strerror or error), file=sys.stderr)
        return False
    return True


def compare_runs(args, baseline):
    """Folder mode. Exit 0 if every run matches, 1 if any differ, 2 if any file can't be read."""
    paths = run_files(args.run_b, args.run_a)
    summary = compare_folder(baseline, paths, args.ignore, args.tolerance)
    baseline_name = os.path.basename(args.run_a)
    folder_name = os.path.basename(os.path.normpath(args.run_b))
    if args.html:
        page = render_folder_html(summary, baseline_name, folder_name, args.note)
        if not write_html(args.html, page):
            return 2
    if args.json:
        print(json.dumps(summary, indent=2, ensure_ascii=False))
    else:
        print(render_folder_text(summary, baseline_name, folder_name))
        if args.html:
            print("HTML report written to %s" % args.html)
    if summary["unreadable"]:
        return 2
    return 1 if summary["groups"] else 0


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        trace_a = load_trace(args.run_a)
        if os.path.isdir(args.run_b):
            return compare_runs(args, trace_a)
        trace_b = load_trace(args.run_b)
    except TraceError as error:
        print("tracediff: %s" % error, file=sys.stderr)
        return 2

    result = diff_traces(trace_a, trace_b, args.ignore, args.tolerance)
    name_a, name_b = os.path.basename(args.run_a), os.path.basename(args.run_b)

    if args.html and not write_html(args.html, render_html(result, name_a, name_b, args.note)):
        return 2

    if args.json:
        print(json.dumps(result, indent=2, ensure_ascii=False))
    else:
        print(render_text(result, name_a, name_b))
        if args.html:
            print("HTML report written to %s" % args.html)
    return 0 if result["identical"] else 1


if __name__ == "__main__":
    sys.exit(main())
