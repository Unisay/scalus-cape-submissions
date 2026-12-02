#!/usr/bin/env python3
"""Build Scalus submissions and validate fresh UPLC with Scalus and CAPE."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

TOOLS = Path(__file__).resolve().parent


class CheckError(Exception):
    pass


def require(condition, message):
    if not condition:
        raise CheckError(message)


def git(source, *args):
    return subprocess.check_output(["git", "-C", str(source), *args], text=True).strip()


def run(arguments, cwd, log):
    with log.open("w") as output:
        output.write(json.dumps(arguments) + "\n")
        output.flush()
        result = subprocess.run(arguments, cwd=cwd, stdout=output, stderr=subprocess.STDOUT)
    require(result.returncode == 0, f"Command failed ({result.returncode}); see {log}")


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def configuration(branch):
    config = json.loads((TOOLS / "profiles.json").read_text())
    require(branch in config["branches"], f"No Scalus CI profile for base {branch!r}")
    version = config["branches"][branch]
    return version, config["profiles"][version], config["cape"]


def toolchain(log, version, profile):
    lines = log.read_text().splitlines()
    scala = {line.removeprefix("CI-SCALA ") for line in lines if line.startswith("CI-SCALA ")}
    artifacts = {line.removeprefix("CI-ARTIFACT ") for line in lines
                 if line.startswith("CI-ARTIFACT ")}
    require(scala == {profile["scala"]}, f"Unexpected Scala versions: {sorted(scala)}")
    for role, package, expected in (
        ("compiler", "org.scala-lang scala3-compiler_3", profile["scala"]),
        ("classpath", "org.scalus scalus_3", version),
        ("plugin", f"org.scalus {profile['plugin']}", version),
    ):
        prefix = f"{role} {package} "
        # Include unexpected Scalus plugin coordinates in the comparison.
        match = "plugin org.scalus " if role == "plugin" else prefix
        actual = {artifact for artifact in artifacts if artifact.startswith(match)}
        require(actual == {prefix + expected}, f"Unexpected {role} artifacts: {sorted(actual)}")
    return sorted(artifacts)


def scenario_for(relative):
    require(re.fullmatch(r"[a-zA-Z0-9_./-]+", relative.as_posix()),
            f"Unexpected characters in UPLC path: {relative}")
    parts = relative.parts
    if len(parts) == 3 and parts[0] == "src":
        name = parts[1]
        return "fibonacci" if name == "fibonacci_prepacked" else name
    if (len(parts) == 4 and parts[0] == "submissions"
            and parts[1] in {"factorial", "fibonacci"} and parts[2] in {"base", "open"}):
        return parts[1] + ("_naive_recursion" if parts[2] == "base" else "")
    raise CheckError(f"Unexpected generated UPLC path: {relative}")


def inventory(stage, tracked, suites):
    outputs = {}
    for path in sorted(stage.rglob("*.uplc")):
        relative = path.relative_to(stage)
        require(path.is_file() and not path.is_symlink() and path.stat().st_size,
                f"Invalid generated UPLC file: {relative}")
        outputs[relative] = scenario_for(relative)
    missing = tracked - outputs.keys()
    require(not missing, f"Tracked programs were not regenerated: {sorted(map(str, missing))}")
    missing = set(suites).difference(outputs.values())
    require(not missing, f"No generated programs for suites: {sorted(missing)}")
    uncovered = set(outputs.values()) - set(suites)
    require(not uncovered, f"No CAPE suite for scenarios: {sorted(uncovered)}")
    return outputs


def pinned_suites(cape, config, suites):
    require(git(cape, "rev-parse", "HEAD") == config["revision"], "CAPE revision mismatch")
    require(not git(cape, "status", "--porcelain", "--untracked-files=all"),
            "CAPE checkout must be clean")
    paths = {suite: cape / "scenarios" / suite / "cape-tests.json" for suite in suites}
    for suite, path in paths.items():
        require(digest(path) == config["suites"][suite], f"CAPE fixture hash mismatch: {suite}")
    return paths


def validate(source, flake, results, cape, branch):
    version, profile, config = configuration(branch)
    revision = git(source, "rev-parse", "HEAD")
    flake_revision = git(flake, "rev-parse", "HEAD")
    suites = pinned_suites(cape, config, profile["suites"])
    with tempfile.TemporaryDirectory(prefix="scalus-ci-") as stage_name:
        stage = Path(stage_name)
        with tempfile.TemporaryFile() as archive:
            subprocess.run(["git", "-C", str(source), "archive", revision], stdout=archive, check=True)
            archive.seek(0)
            subprocess.run(["tar", "-xf", "-", "-C", str(stage)], stdin=archive, check=True)
        tracked = set()
        for path in stage.rglob("*.uplc"):
            tracked.add(path.relative_to(stage))
            path.unlink()

        build = ["nix", "develop", "--accept-flake-config", f"path:{flake}", "--command"]
        run(build + ["build-scalus"], stage, results / "build.log")
        outputs = inventory(stage, tracked, suites)
        shutil.copyfile(TOOLS / "toolchain.sbt", stage / "ci-toolchain.sbt")
        shutil.copyfile(TOOLS / "Validate.scala", stage / "src/ScalusCiValidate.scala")
        paths = " ".join(map(str, outputs))
        log = results / "validate.log"
        run(build + ["sbt", "ciToolchain", f"runMain ci.Validate {paths}"], stage, log)
        artifacts = toolchain(log, version, profile)

        with (results / "build-measure.log").open("w") as log:
            evaluator = subprocess.check_output([
                "nix", "build", "--accept-flake-config", "--no-link", "--print-out-paths", ".#measure",
            ], cwd=cape, text=True, stderr=log).strip()
        require(Path(evaluator).is_absolute() and "\n" not in evaluator,
                "Unexpected CAPE measure build output")
        measure = Path(evaluator) / "bin/measure"
        for relative, scenario in outputs.items():
            destination = results / "evaluations" / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            run([str(measure), "-i", str(stage / relative), "-t", str(suites[scenario]),
                 "-o", str(destination.with_suffix(".json"))], stage, destination.with_suffix(".log"))

        summary = {"base": branch, "source_revision": revision, "flake_revision": flake_revision,
                   "scalus": version,
                   "scala": profile["scala"], "artifacts": artifacts, "cape_revision": config["revision"],
                   "evaluated_outputs": {str(path): {"suite": scenario, "sha256": digest(stage / path)}
                                         for path, scenario in outputs.items()}}
        (results / "summary.json").write_text(json.dumps(summary, indent=2) + "\n")
        print(f"{branch}: validated and evaluated {len(outputs)} programs")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--branch", required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--flake", type=Path, required=True, help="Checkout providing the locked Nix flake")
    parser.add_argument("--cape", type=Path, required=True)
    parser.add_argument("--results", type=Path, required=True)
    args = parser.parse_args()
    try:
        args.results.mkdir(parents=True, exist_ok=False)
        validate(args.source.resolve(), args.flake.resolve(), args.results.resolve(),
                 args.cape.resolve(), args.branch)
    except (CheckError, OSError, ValueError, subprocess.CalledProcessError) as error:
        sys.exit(f"CI failed: {error}")


if __name__ == "__main__":
    main()
