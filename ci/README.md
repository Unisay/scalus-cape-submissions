# UPLC checks

CI runs the base branch's `build-scalus` in its locked Nix shell. It removes
tracked UPLC files from a disposable build directory before invoking the
generators. sbt reports the resolved Scala compiler, Scalus library and loaded
Scalus compiler plugin. The branch's own Scalus parser checks every fresh UPLC
program for syntax and free variables.

[profiles.json](profiles.json) lists the versions and suites for each PR base.
CI verifies the CAPE checkout and suite SHA-256 digests before running CAPE's
`measure` evaluator against each matching generated artifact, including legacy
preview variants. The run uploads logs and measurement results. On success it
also records the source revision, toolchain and generated artifact digests.

To run the same checks locally, use a checkout of the source revision under
test and a clean checkout of the CAPE revision in `profiles.json`:

```sh
python3 /path/to/tools/ci/check.py --branch main --source "$PWD" \
  --cape /path/to/cape --results /tmp/uplc-ci-results
```

## Workflow rollout

The caller on `main` uses the workflow from the PR merge revision. The workflow
checks out the runner and profiles by commit. To update the tools, commit them
first and point the workflow to that commit in a follow-up commit in the same
PR.

After central CI merges, add a copy of `pr-ci.yml` to each of `scalus-0.12.1`,
`scalus-0.16.0`, `scalus-0.17.0`, `scalus-0.18.2` and `scalus-1.3.0`. Set
its job's `uses` to
`Unisay/scalus-cape-submissions/.github/workflows/uplc-check.yml@main`. Each
branch continues building with its own flake and sbt project. PR jobs use
read-only permissions and public downloads.
