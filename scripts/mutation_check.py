"""Break the code on purpose, one change at a time, and check that a test fails each time.

    python3 scripts/mutation_check.py

Works on a temporary copy. Exit code 0 when every change is caught.
"""
import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

MUTANTS = [
    ("batch.py", "if row[\"status\"] == ONLY_B:", "if False:"),
    ("batch.py", "return row[\"status\"], row[\"label\"], position, paths", "return row[\"status\"], row[\"label\"], 0, paths"),
    ("batch.py", "return row[\"status\"], row[\"label\"], position, paths", "return row[\"status\"], row[\"label\"], position, ()"),
    ("batch.py", "-len(g[\"files\"])", "len(g[\"files\"])"),
    ("batch.py", "os.path.samefile(path, baseline_path)", "False"),
    ("batch.py", "unreadable.append(", "matched.append("),
    ("batch.py", "max(len(ordered) - keep, 0)", "0"),
    ("diff.py", "abs(a - b) <= tolerance or", "abs(a - b) < 0 or"),
    ("diff.py", "or math.isclose(abs(a - b), tolerance, rel_tol=1e-9)", ""),
    ("diff.py", "and not isinstance(value, bool)", ""),
    ("diff.py", "        return True\n    if not tolerance:", "        return False\n    if not tolerance:"),
    ("diff.py", "if tolerance and (i2 - i1)", "if False and (i2 - i1)"),
    ("diff.py", "<= NEAR_LIMIT", ">= 0"),
    ("diff.py", "done_a, done_b = i1 + k + 1, j1 + l + 1", "done_a, done_b = i1 + k, j1 + l"),
    ("cli.py", "return 1 if summary[\"groups\"] else 0", "return 0"),
    ("cli.py", "if summary[\"unreadable\"]:\n        return 2", "if False:\n        return 2"),
    ("cli.py", "value >= 0 and", ""),
    ("load.py", "encoding=\"utf-8-sig\"", "encoding=\"utf-8\""),
    ("load.py", "except UnicodeDecodeError:", "except KeyError:"),
    ("convert.py", "and \"type\" not in m", ""),
    ("convert.py", "return not all(\"name\" in m for m in data)", "return True"),
    ("convert.py", "step = waiting.pop(call_id, None)", "step = next(iter(waiting.values()), None)"),
    ("convert.py", "step[\"failed\"] = True", "pass"),
    ("convert.py", "return json.loads(value)", "return value"),
    ("report.py", "parts.append(\"<li>%s</li>\" % esc(line))", "parts.append(\"<li>%s</li>\" % line)"),
]


def tests_pass(folder):
    result = subprocess.run([sys.executable, "-B", "-m", "unittest", "discover", "-s", "tests", "-t", "."],
                            cwd=folder, capture_output=True)
    return result.returncode == 0


def main():
    missed = 0
    with tempfile.TemporaryDirectory() as tmp:
        work = os.path.join(tmp, "repo")
        shutil.copytree(ROOT, work, ignore=shutil.ignore_patterns(".git", "__pycache__"))
        if not tests_pass(work):
            print("The tests fail before any change. Fix that first.")
            return 2
        for number, (name, old, new) in enumerate(MUTANTS, start=1):
            path = os.path.join(work, "tracediff", name)
            with open(path, encoding="utf-8") as handle:
                original = handle.read()
            if original.count(old) != 1:
                print("%2d  %s: the text to change was not found exactly once" % (number, name))
                missed += 1
                continue
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(original.replace(old, new))
            caught = not tests_pass(work)
            with open(path, "w", encoding="utf-8") as handle:
                handle.write(original)
            missed += not caught
            print("%2d  %-10s %s" % (number, name, "caught" if caught else "NOT CAUGHT: " + old.strip()[:60]))
    print("%d of %d deliberate breaks caught" % (len(MUTANTS) - missed, len(MUTANTS)))
    return 1 if missed else 0


if __name__ == "__main__":
    sys.exit(main())
