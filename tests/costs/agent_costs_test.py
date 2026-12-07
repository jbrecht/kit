"""Offline checks for tools/agent-costs.py against the sample sessions in samples.py."""
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import samples  # noqa: E402
from samples import COST, COST_1H, SENTINEL  # noqa: E402

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(HERE)), "tools", "agent-costs.py")
RANGE = ["--since", "2026-12-01", "--until", "2026-12-05"]
IMPORTS = {"argparse", "collections", "datetime", "errno", "json", "os", "re", "stat", "statistics", "sys"}

# Runs the script with an audit hook that ends the run on anything but reading: opening a file to write or
# create it, starting a process, a socket, loading a C library, or changing the file system.
AUDITED = r"""
import os, runpy, sys
WRITE = os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC | os.O_APPEND
DENY = ("subprocess.", "os.system", "os.exec", "os.posix_spawn", "os.spawn", "os.fork", "os.kill", "pty.", "socket.",
        "ctypes.", "os.remove", "os.rename", "os.rmdir", "os.mkdir", "os.symlink", "os.link", "os.chmod",
        "os.chown", "os.chflags", "os.truncate", "os.utime", "os.putenv", "os.unsetenv", "shutil.", "urllib.",
        "http.", "webbrowser.", "sqlite3.", "glob.")
def hook(event, args):
    bad = event.startswith(DENY)
    if event == "open":
        mode, flags = args[1], args[2]
        bad = (isinstance(mode, str) and any(c in mode for c in "wax+")) or \
            (isinstance(flags, int) and flags & WRITE)
    if bad:
        os.write(2, ("audit: refused %s\n" % event).encode())
        os._exit(97)
script = sys.argv[1]
sys.argv = sys.argv[1:]
sys.addaudithook(hook)
runpy.run_path(script, run_name="__main__")
"""


def git(*args):
    subprocess.run(["git"] + list(args), check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                   env=dict(os.environ, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1"))


def money(n):
    return round(n, 6)


class AgentCosts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        root = os.path.realpath(cls.tmp.name)
        cls.main, cls.wt, cls.projects = (os.path.join(root, "repo"), os.path.join(root, "repo-wt"),
                                          os.path.join(root, "projects"))
        git("init", "-q", "-b", "main", cls.main)
        git("-C", cls.main, "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-q",
            "--allow-empty", "-m", "init")
        git("-C", cls.main, "worktree", "add", "-q", "-b", "wt", cls.wt)
        samples.build(cls.projects, cls.main, cls.wt)
        cls.human = cls.run_script("--repo", cls.main)
        cls.raw = cls.run_script("--repo", cls.main, "--json")
        cls.data = json.loads(cls.raw.stdout)
        cls.agents = {a["agent"]: a for a in cls.data["agents"]}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    @classmethod
    def run_script(cls, *args):
        p = subprocess.run([sys.executable, "-I", "-B", "-c", AUDITED, SCRIPT, "--projects-dir", cls.projects]
                           + RANGE + list(args),
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True, cwd=cls.tmp.name)
        assert p.returncode == 0, p.stderr
        return p

    # ---- what it prints ----

    def test_no_transcript_text(self):
        for p in (self.human, self.raw):
            self.assertNotIn(SENTINEL, p.stdout + p.stderr)
            self.assertEqual([c for c in p.stdout + p.stderr if not c.isprintable() and c != "\n"], [])

    def test_git_paths_escaped(self):
        # A .git file whose commondir names a path with terminal escapes in it.
        evil = os.path.join(self.tmp.name, "evil")
        gd = os.path.join(self.tmp.name, "gd")
        os.makedirs(evil)
        os.makedirs(gd)
        with open(os.path.join(evil, ".git"), "w") as f:
            f.write("gitdir: ../gd\n")
        with open(os.path.join(gd, "commondir"), "w") as f:
            f.write("x\x1b]0;TITLE\x07\x9b/.git\n")
        out = self.run_script("--repo", evil).stdout
        self.assertEqual([c for c in out if not c.isprintable() and c != "\n"], [])
        self.assertIn("x\\x1b]0;TITLE\\x07\\x9b", out)

    def test_sessions_found(self):
        self.assertEqual(self.data["sessions"], 4)  # S1, S2 (worktree), S3 (subdirectory), S6
        self.assertEqual(self.data["left_out"], {"cwd_elsewhere": 1, "out_of_range": 1})
        self.assertEqual(self.data["duplicate_messages_skipped"], 3)
        self.assertEqual(self.data["repo_paths"][:2], [self.main, self.wt])

    def test_from_the_worktree(self):
        data = json.loads(self.run_script("--repo", self.wt, "--json").stdout)
        self.assertEqual(data["sessions"], 4)
        self.assertEqual(data["agents"], self.data["agents"])

    def test_agent_order_and_names(self):
        self.assertEqual([a["agent"] for a in self.data["agents"]],
                         ["kit:code-reviewer", "kit:product-manager", "kit:release-engineer",
                          "kit:security-reviewer", "Explore", "(no meta)", "(unreadable name)"])
        self.assertTrue(self.agents["Explore"]["built_in"])
        self.assertFalse(self.agents["kit:code-reviewer"]["built_in"])
        self.assertEqual(self.agents["(unreadable name)"]["tool_bytes_by_tool"]["other"]["total"], 100)

    def test_code_reviewer(self):
        a = self.agents["kit:code-reviewer"]
        self.assertEqual(a["runs"], 4)  # cr1, cr2, the workflow's wf1, S2's foreground run
        self.assertEqual(a["cost_usd"]["total"], money(3 * COST + 3 * 2 * COST))
        self.assertEqual(a["cost_usd"]["median"], money(2 * COST))
        self.assertFalse(a["cost_usd"]["total_is_lower_bound"])
        self.assertEqual(a["turns"], {"median": 2, "total": 9, "known": 4})
        self.assertEqual(a["tokens"]["cache_read"], {"median": 2000000, "total": 9000000, "known": 4})
        self.assertEqual(a["tokens"]["input"]["total"], 90000)
        self.assertEqual(a["tokens"]["cache_write"]["total"], 900000)
        self.assertEqual(a["tokens"]["output"]["total"], 450000)
        self.assertEqual(a["tool_bytes_by_tool"]["Read"]["total"], 1200)
        self.assertEqual(a["models"], {samples.OPUS: 9})

    def test_report_sizes(self):
        n = len(SENTINEL)
        # cr1 from the main session's handback, cr2 and wf1 from their own handback, fg from the tool result
        self.assertEqual(self.agents["kit:code-reviewer"]["report_bytes"],
                         {"median": (n + 1000 + n + 2000) / 2, "total": 4 * n + 1000 + 2000 + 3000 + 700,
                          "known": 4})
        self.assertEqual(self.agents["kit:product-manager"]["report_bytes"]["total"], n + 500)

    def test_main_session(self):
        m = self.data["main_session"]
        self.assertEqual(m["runs"], 4)
        c = m["cost_usd"]
        self.assertTrue(c["total_is_lower_bound"])
        self.assertEqual(c["fully_priced_runs"], 2)  # S1 and S6
        s1, s6 = 11 * COST + COST_1H, COST
        self.assertEqual(c["median"], money((s1 + s6) / 2))
        s3 = 2 * COST + 1.24  # o2 has no cache-write split, so its cache writes aren't priced
        self.assertEqual(c["total"], money(s1 + COST + s3 + s6))
        # S3's three bad lines and its inline subagent line may have held messages
        self.assertEqual(m["tool_calls"]["total"], 16)  # S6's copied Skill and Edit calls aren't counted again
        self.assertEqual(c["unpriced_reasons"], {"cache_ttl_unknown": 1, "lines_not_read": 4,
                                                 "model_not_in_table": 1, "speed": 1})
        self.assertIn("claude-zzzz-9-9", m["models"])

    def test_do_issue_stages(self):
        runs = self.data["do_issue_runs"]
        self.assertEqual(len(runs), 2)
        s1 = runs[0]
        self.assertEqual(s1["issue"], 42)
        costs = {k: v["cost_usd"] for k, v in s1["stages"].items()}
        self.assertEqual(costs, {
            "plan": money(3 * COST + 3 * COST + 2 * COST),  # m1-m3, product-manager, plan review
            "implement": money(3 * COST + 2 * COST),  # m4 (Edit), m5 (commit), m5b and the Explore it started
            # m6 (1h cache write), m7, m8; cr1 and the Explore it started; sr1; cr2
            "review": money(COST_1H + 2 * COST + 3 * COST + 2 * COST + 2 * COST + 2 * COST),
            "gate": money(3 * COST + 2 * COST + 2 * COST + 2 * COST),  # m9-m11, re1, re2, Explore
        })
        self.assertEqual(s1["agent_runs"], {
            "plan": {"kit:security-reviewer": {"runs": 1, "reruns": 0}},
            "review": {"kit:code-reviewer": {"runs": 1, "reruns": 1},
                       "kit:security-reviewer": {"runs": 1, "reruns": 0}},
            "gate": {"kit:release-engineer": {"runs": 1, "reruns": 1}},
        })
        self.assertEqual(s1["flags"], ["1 agent run in this session not placed in a stage"])  # the workflow's
        self.assertFalse(s1["total_is_lower_bound"])

    def test_do_issue_typed_command(self):
        s2 = self.data["do_issue_runs"][1]
        self.assertIsNone(s2["issue"])
        self.assertEqual(s2["flags"], ["no gate seen"])
        self.assertTrue(s2["stages"]["plan"]["lower_bound"])
        self.assertTrue(s2["stages"]["implement"]["lower_bound"])
        self.assertEqual(s2["stages"]["review"], {"cost_usd": money(3 * COST), "lower_bound": False})
        self.assertEqual(s2["agent_runs"], {"review": {"kit:code-reviewer": {"runs": 1, "reruns": 0}}})

    def test_not_counted(self):
        got = {(p["session"], p["file"]): p["reasons"] for p in self.data["not_counted"]}
        s3 = samples.S3[:8]
        self.assertEqual(got, {
            (s3, "main"): ["bad_lines:3", "inline_sidechain_lines:1"],
            (s3, "agent-nometa"): ["no_meta"],
            (s3, "agent-sym"): ["not_regular_file"],
        })

    def test_human_report(self):
        out = self.human.stdout
        self.assertIn("Per agent", out)
        self.assertIn("kit:do-issue runs (cost by stage)", out)
        self.assertRegex(out, r"main session\s+4\s+\$11\.46 / ≥\$")
        self.assertIn("1 transcript in matching project directories ran outside these paths", out)
        self.assertIn("3 messages already counted in another session", out)

    def test_bad_dates_refused(self):
        for bad in (["--since", "12/01/2026"], ["--until", "9999-12-31"]):
            p = subprocess.run([sys.executable, "-I", "-B", "-c", AUDITED, SCRIPT] + bad,
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
            self.assertEqual(p.returncode, 2, bad)
            self.assertIn("YYYY-MM-DD", p.stderr)

    # ---- what it can do ----

    def test_reads_only(self):
        with open(SCRIPT, encoding="utf-8") as f:
            src = f.read()
        # Every run above went through the audit hook (AUDITED); this pins what the script can reach at all.
        imports = set()
        for names, module in re.findall(r"^[ \t]*import[ \t]+([^\n#]+)|^[ \t]*from[ \t]+(\S+)", src, re.M):
            imports.update(n.split(" as ")[0].strip() for n in names.split(",") if n.strip())
            if module:
                imports.add(module)
        self.assertEqual(imports, IMPORTS)
        # The hook sees only the code the samples reach; these catch the rest.
        for call in (r"(?<![.\w])(?:eval|exec|compile|__import__|open)\(", r"\bimportlib\b",
                     r"O_(?:WRONLY|RDWR|CREAT|TRUNC|APPEND)",
                     r"\bos\.(?:system|popen|exec\w*|spawn\w*|posix_spawn\w*|fork\w*|kill\w*|remove\w*|unlink|"
                     r"rename\w*|replace|mkdir|makedirs|mkfifo|mknod|rmdir|symlink|link|chmod|chown|chflags|utime|"
                     r"truncate|ftruncate|write\w*|putenv|unsetenv|pipe\w*|dup\w*)\b"):
            self.assertEqual([m.group(0) for m in re.finditer(call, src)], [], call)

    def test_audit_hook_refuses(self):
        probe = os.path.join(self.tmp.name, "probe.py")
        for code in ("open(%r, 'w')" % os.path.join(self.tmp.name, "w"), "import subprocess; subprocess.run(['true'])",
                     "import socket; socket.socket()", "import os; os.mkdir(%r)" % os.path.join(self.tmp.name, "d")):
            with open(probe, "w") as f:
                f.write(code + "\n")
            p = subprocess.run([sys.executable, "-I", "-B", "-c", AUDITED, probe],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
            self.assertEqual(p.returncode, 97, code)
        with open(probe, "w") as f:
            f.write("print(len(open(%r).read()) > 0)\n" % SCRIPT)
        p = subprocess.run([sys.executable, "-I", "-B", "-c", AUDITED, probe],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
        self.assertEqual((p.returncode, p.stdout), (0, "True\n"))


class StageRules(unittest.TestCase):
    """The stage boundaries on a run that edits through Bash and launches the planner and gate early."""

    def test_commit_first(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp = os.path.realpath(tmp)
            main, projects = os.path.join(tmp, "repo"), os.path.join(tmp, "projects")
            git("init", "-q", "-b", "main", main)
            samples.build_commit_first(projects, main)
            p = subprocess.run([sys.executable, "-I", "-B", "-c", AUDITED, SCRIPT, "--projects-dir", projects,
                                "--repo", main, "--since", "2026-12-01", "--until", "2026-12-05", "--json"],
                               stdout=subprocess.PIPE, stderr=subprocess.PIPE, universal_newlines=True)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertNotIn(SENTINEL, p.stdout + p.stderr)
            run, = json.loads(p.stdout)["do_issue_runs"]
        self.assertEqual(run["issue"], 7)
        self.assertEqual(run["flags"], ["implement from first commit"])
        self.assertEqual({k: v["cost_usd"] for k, v in run["stages"].items()}, {
            "plan": money(2 * COST + 2 * COST),  # x1, x2 (a Write to a scratch file), the product-manager
            "implement": money(2 * COST),  # x3 (the commit, split over two lines), x4
            "gate": money(COST + 2 * COST),  # x5, the release-engineer
            "review": money(2 * COST + 2 * COST),  # x6, x7, the code-reviewer
        })
        self.assertEqual(run["agent_runs"], {"review": {"kit:code-reviewer": {"runs": 1, "reruns": 0}},
                                             "gate": {"kit:release-engineer": {"runs": 1, "reruns": 0}}})


if __name__ == "__main__":
    unittest.main(verbosity=2)
