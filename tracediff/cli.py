import argparse
import json
import os
import sys

from . import __version__
from .diff import diff_traces
from .load import TraceError, load_trace
from .report import render_html, render_text


def build_parser():
    parser = argparse.ArgumentParser(
        prog="tracediff",
        description="Find where two runs of an agent split apart.",
    )
    parser.add_argument("run_a", help="trace file for the first run (JSON or JSONL)")
    parser.add_argument("run_b", help="trace file for the second run")
    parser.add_argument("--ignore", action="append", default=[], metavar="FIELD",
                        help="skip this field everywhere, e.g. timestamp or latency_ms (repeatable)")
    parser.add_argument("--html", metavar="FILE", help="also write a self-contained HTML report to FILE")
    parser.add_argument("--note", metavar="TEXT", help="a line of text to show under the title in the HTML report")
    parser.add_argument("--json", action="store_true", help="print the result as JSON instead of text")
    parser.add_argument("--version", action="version", version="tracediff " + __version__)
    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    try:
        trace_a = load_trace(args.run_a)
        trace_b = load_trace(args.run_b)
    except TraceError as error:
        print("tracediff: %s" % error, file=sys.stderr)
        return 2

    result = diff_traces(trace_a, trace_b, args.ignore)
    name_a, name_b = os.path.basename(args.run_a), os.path.basename(args.run_b)

    if args.html:
        try:
            with open(args.html, "w", encoding="utf-8") as handle:
                handle.write(render_html(result, name_a, name_b, args.note))
        except OSError as error:
            print("tracediff: cannot write %s: %s" % (args.html, error.strerror or error), file=sys.stderr)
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
