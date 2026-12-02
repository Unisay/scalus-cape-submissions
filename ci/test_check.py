from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from check import CheckError, configuration, digest, inventory, pinned_suites, run, toolchain, validate



class RunnerTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.root = Path(workspace.name)

    def test_unknown_base(self):
        with self.assertRaisesRegex(CheckError, "No Scalus CI profile"):
            configuration("unknown")

    def test_toolchain_legacy_and_current(self):
        for branch in ("scalus-0.12.1", "main"):
            with self.subTest(branch=branch):
                version, profile, _ = configuration(branch)
                scala, plugin = profile["scala"], profile["plugin"]
                lines = [
                    f"CI-SCALA {scala}",
                    f"CI-ARTIFACT compiler org.scala-lang scala3-compiler_3 {scala}",
                    f"CI-ARTIFACT classpath org.scalus scalus_3 {version}",
                    f"CI-ARTIFACT plugin org.scalus {plugin} {version}",
                ]
                log = self.root / "toolchain.log"
                log.write_text("\n".join(lines))
                self.assertEqual(len(toolchain(log, version, profile)), 3)
                for index in range(len(lines)):
                    invalid = lines.copy()
                    invalid[index] += "-unexpected"
                    log.write_text("\n".join(invalid))
                    with self.assertRaises(CheckError):
                        toolchain(log, version, profile)

    def test_fresh_legacy_outputs(self):
        old = Path("submissions/fibonacci/base/fibonacci.uplc")
        actual = self.root / old
        actual.parent.mkdir(parents=True)
        with self.assertRaisesRegex(CheckError, "were not regenerated"):
            inventory(self.root, {old}, ["fibonacci_naive_recursion"])
        actual.write_text("test")
        self.assertEqual(inventory(self.root, {old}, ["fibonacci_naive_recursion"]),
                         {old: "fibonacci_naive_recursion"})
        with self.assertRaisesRegex(CheckError, "No generated programs"):
            inventory(self.root, set(), ["fibonacci"])
        with self.assertRaisesRegex(CheckError, "No CAPE suite"):
            inventory(self.root, set(), [])
        actual.write_text("")
        with self.assertRaisesRegex(CheckError, "Invalid generated"):
            inventory(self.root, set(), ["fibonacci_naive_recursion"])

    def test_generated_symlink_rejected(self):
        path = self.root / "src/htlc/htlc.uplc"
        path.parent.mkdir(parents=True)
        path.symlink_to(self.root / "missing")
        with self.assertRaisesRegex(CheckError, "Invalid generated"):
            inventory(self.root, set(), ["htlc"])

    def test_frozen_suite_revision_and_digest(self):
        path = self.root / "scenarios/htlc/cape-tests.json"
        path.parent.mkdir(parents=True)
        path.write_text("{}")
        config = {"revision": "a" * 40, "suites": {"htlc": digest(path)}}
        with patch("check.git", return_value="b" * 40):
            with self.assertRaisesRegex(CheckError, "revision mismatch"):
                pinned_suites(self.root, config, ["htlc"])
        with patch("check.git", side_effect=[config["revision"], "modified"]):
            with self.assertRaisesRegex(CheckError, "must be clean"):
                pinned_suites(self.root, config, ["htlc"])
        with patch("check.git", side_effect=[config["revision"], ""]):
            self.assertEqual(pinned_suites(self.root, config, ["htlc"]), {"htlc": path})
        path.write_text("changed")
        with patch("check.git", side_effect=[config["revision"], ""]):
            with self.assertRaisesRegex(CheckError, "fixture hash mismatch"):
                pinned_suites(self.root, config, ["htlc"])

    def test_both_nix_commands_use_the_base_flake_from_staged_sources(self):
        source, base, results = (self.root / name for name in ("source", "base", "results"))
        source.mkdir()
        results.mkdir()
        (source / "src").mkdir()
        (source / "src/test.scala").write_text("PR source")
        (source / "flake.nix").write_text("PR flake")
        subprocess.run(["git", "init", "--quiet", str(source)], check=True)
        subprocess.run(["git", "-C", str(source), "add", "."], check=True)
        subprocess.run([
            "git", "-C", str(source), "-c", "user.name=CI", "-c", "user.email=ci@example.invalid",
            "-c", "commit.gpgsign=false", "commit", "--quiet", "-m", "Stage test inputs",
        ], check=True)
        subprocess.run(["git", "clone", "--quiet", str(source), str(base)], check=True)

        def assert_base_command(arguments, cwd, log):
            self.assertEqual(arguments[:5], [
                "nix", "develop", "--accept-flake-config", f"path:{base}", "--command",
            ])
            self.assertNotIn(cwd, (source, base))
            self.assertEqual((cwd / "src/test.scala").read_text(), "PR source")

        with (patch("check.pinned_suites", return_value={}),
              patch("check.run", side_effect=assert_base_command) as runner,
              patch("check.toolchain", side_effect=CheckError("Stop after both Nix commands"))):
            with self.assertRaisesRegex(CheckError, "Stop after both Nix commands"):
                validate(source, base, results, self.root, "main")
        self.assertEqual([call.args[0][5] for call in runner.call_args_list], ["build-scalus", "sbt"])

    def test_build_and_evaluator_failures_retain_log(self):
        for job in ("build", "measure"):
            with self.subTest(job=job):
                log = self.root / f"{job}.log"
                with self.assertRaisesRegex(CheckError, "Command failed \\(7\\)"):
                    run([sys.executable, "-c", "print('diagnostic'); raise SystemExit(7)"],
                        self.root, log)
                self.assertIn("diagnostic\n", log.read_text())


if __name__ == "__main__":
    unittest.main()
