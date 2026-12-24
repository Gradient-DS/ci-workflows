# ci-workflows

Shared CI for the Gradient-DS repositories: reusable workflows for security
scans, the runtime gate and pre-commit, and the composite actions around them.

Public, because GitHub does not let a public repository call a workflow or
action from a private one. Keep it that way: no names of private repositories
or clients, no internal hosts or network ranges, in files, commits or pull
requests. Org governance and the attack-test packages live in the private
`Gradient-DS/security-ci`.

## What is in here

| Path | What it is |
| --- | --- |
| `.github/workflows/security-source.yml` | Reusable: gitleaks, Bandit, Semgrep (opt-in), pip-audit, npm audit and trivy config, plus the exception-file gate, as steps of one `Source scans` job |
| `.github/workflows/security-image.yml` | Reusable: Trivy image scan, of an image it builds or of a pushed digest (`image-ref`) |
| `.github/workflows/pre-commit.yml` | Reusable: runs the caller's `.pre-commit-config.yaml` on all files and checks its ruff config against the org baseline; check name `pre-commit / pre-commit` |
| `.github/workflows/commit-messages.yml` | Reusable: checks that every commit of a pull request is a conventional commit; skips bot PRs and promotions; check name `commit-messages / commit-messages` |
| `.github/workflows/runtime-security.yml` | Reusable: brings up a caller's stack under Falco, drives its traffic, gates on egress and sensitive reads |
| `actions/linear-link` | Composite: fails a PR whose description links no Linear ticket ([README](actions/linear-link/README.md)) |
| `actions/tested-tree/{record,check}` | Composite: reuse a passing run's result on a push of the exact same git tree ([README](actions/tested-tree/README.md)) |
| `scripts/` | The logic behind the workflows and actions, tested in `tests/` |
| `pre-commit/` | Org `.pre-commit-config.yaml` templates and the ruff baseline ([README](pre-commit/README.md)) |
| `falco/rules/ci-egress.yaml` | Egress and sensitive-read rules, plus the sensor self-test |
| `docs/security-gates.md` | What a green run means, and what it does not |

Each repository keeps its own exceptions in `.github/security-exceptions.yml`;
this repository only validates their format and expiry.

## Calling it

```yaml
  security:
    uses: Gradient-DS/ci-workflows/.github/workflows/security-source.yml@<sha> # vN
```

Pin a commit SHA and put the tag in a trailing comment. Tags are annotated, so
take the commit with `git rev-parse 'vN^{commit}'`; the tag object's own SHA
does not work. Never move a tag: a moved tag silently changes what every
repository runs.

The workflows check their own scripts out at the commit they were loaded from,
with no credentials. Two cases need secrets:

- `runtime-security.yml`, when the caller's stack installs packages from the
  private `security-ci` while building its image. Pass `SECURITY_CI_APP_ID` and
  `SECURITY_CI_APP_PRIVATE_KEY`, or `secrets: inherit`. The App's token is
  exported as `GH_TOKEN` to the image build. The guarded containers have no
  route off-host, so the build is the last moment a network exists.
- A caller with other private dependencies, through `git-token`,
  `build-secrets` or `BUILD_TOKEN`.

The other workflows accept the two `SECURITY_CI_APP_*` secrets and ignore them.

Moving from `Gradient-DS/security-ci`: change the repository name and the SHA.
Inputs, secrets and check names are those of security-ci v19; version numbers
continue from there, so the first tag here is v20. Notes like "v11" below say
when an input was added.

## Image scan inputs (v6, v7)

| Input | Default | Use |
| --- | --- | --- |
| `maximize-build-space` | `false` | Frees ~30 GB of runner disk first (~90 s). Only for images that do not fit otherwise. |
| `cache-scope` | `image-name` | GHA cache scope the build reads (then the default scope) and writes. |
| `cache-write` | `true` | Write the build's layers back (`mode=max`). Off for a repo over its GHA cache limit. |
| `cache-from` | `''` | Replaces the gha cache sources, e.g. a `type=registry` ref. ghcr.io is read with `GITHUB_TOKEN`. |
| `image-ref` | `''` | Scan this pushed `name@sha256:...` instead of building. Same Trivy settings and exceptions. An image on a private registry other than ghcr.io is pulled with the secrets `REGISTRY_ROBOT_USER` and `REGISTRY_ROBOT_TOKEN`; pass both, or `secrets: inherit`. |
| `no-cache-filters` | `''` | v7. Stages rebuilt without cache (build-push-action `no-cache-filters`). Name the stage that runs `apt-get upgrade` / `apk upgrade`; replaces the date-valued `*_UPGRADE_EPOCH` build arg. |
| `notify-on-schedule-failure` | `false` | Deprecated, no-op. It used to open a GitHub issue on a failed `schedule` run; Gradient does not use GitHub Issues. Kept so callers that pass it keep working. |
| `timeout-minutes` | `40` | Job timeout (Trivy alone may take 20). |
| `runs-on` | `ubuntu-latest` | v9. Runner label for every job. A self-hosted label must belong to a runner group limited to private repos. With `maximize-build-space`, the cleanup runs only on GitHub-hosted runners. |

The image job asks for `packages: read` (for `image-ref` and a ghcr.io
`cache-from`). It is part of the restricted default token, so a caller only
has to grant it if it narrows the calling job's `permissions:`.

Neither scan workflow opens GitHub issues. A failed scheduled scan is a red
run: the source scan's job summary has a table of scanners and results, the
image scan's names the image digest and the failed scanners. Both workflows
still accept `notify-on-schedule-failure` (source and image) as a no-op, so a
caller can drop that input, and any `issues: write` it granted for it, at its
own pace.

Both reusable scan workflows take `runs-on` (default `ubuntu-latest`),
`timeout-minutes` (source: 20) and a
`tooling-ref` that is empty by default, meaning the commit the reusable
workflow was itself loaded from (`job.workflow_sha`), so the helpers always
match the pinned workflow.

## Source scan Semgrep (v11)

Opt-in SAST beside Bandit. Both inputs are new; with `semgrep-configs` empty
(the default) the step does not run and the verdict reports it `disabled`.

| Input | Default | Use |
| --- | --- | --- |
| `semgrep-configs` | `''` | Space-separated configs, each a `--config`: registry rulesets (`p/python p/owasp-top-ten p/secrets`) or rule files in the caller's repo. Empty disables the scanner. |
| `semgrep-paths` | `.` | Space-separated dirs to scan, relative to the repo root. |

Semgrep is pinned (`semgrep==1.181.0`, from PyPI into a throwaway venv) and
runs with `--metrics=off`. It blocks on findings of severity `WARNING` and
`ERROR`; `INFO` is advisory. `WARNING` blocks because the registry files much
of its OWASP coverage there (weak hashes, unverified TLS). Registry rules are
fetched at run time, so a ruleset update can fail a run with no change on
either side. `tests`, `.venv`, `node_modules`, `dist`, `.worktrees` and `.wt-*`
are excluded, as for Bandit.

Waivers go through the exception file only. `# nosemgrep` comments and
`.semgrepignore` files are ignored (`--disable-nosem`,
`--x-ignore-semgrepignore-files`). A `scanner: semgrep` entry's `id` is the
rule id from the finding. Without `paths` the rule is excluded from the whole
scan (`--exclude-rule`), which also waives every future instance of that bug
class. With `paths` (repository-relative files, no globs) only that rule in
those files is waived:

```yaml
exceptions:
  - id: python.lang.security.audit.subprocess-shell-true.subprocess-shell-true
    package: ops scripts
    scanner: semgrep
    paths: [scripts/rotate.py]
    reason: The command is a fixed literal; no input reaches it.
    replacement_considered: An argv list loses the pipeline the script needs.
    usage_analysis: Called once at startup with a constant string.
    approved_by: "@reviewer"
    recheck: 2027-01-15
```

## Runtime security build cache (v7)

`runtime-security.yml` brings the stack up with `docker compose up --build` on
the runner's docker driver, which has no layer cache on a fresh runner. Set
either input below and the compose file's built services are pre-built with
`docker buildx bake` on a docker-container builder, loaded into docker under the
tag compose expects (`image:`, else `<project>-<service>`), and the stack comes
up with `--no-build`. Build args, secrets, targets and contexts still come from
the compose file, so an epoch or upgrade build arg forces exactly what it did.
Both empty (the default) is the v6 job, unchanged.

| Input | Default | Use |
| --- | --- | --- |
| `cache-scope` | `''` | GHA cache, read and written per service under `<cache-scope>-<service>`. |
| `cache-write` | `true` | With `cache-scope`: write the layers back (`mode=max`). |
| `cache-from` | `''` | Extra read-only sources for every built service, e.g. a `type=registry` ref. ghcr.io needs `packages: read`. |
| `runs-on` | `ubuntu-latest` | v10. Runner label for the job. A self-hosted runner must allow a privileged container: Falco loads `modern_ebpf` into the host kernel. |

The job checks the caller and this repository out (as `.security-tooling/`)
and writes `.falco/` inside the build context, with `persist-credentials: false`
since v7. A Dockerfile that does `COPY . .` should `.dockerignore` `.git`,
`.security-tooling` and `.falco`: their content differs on every run, so the
layer and everything after it can never be a cache hit.

A pull request run's GHA cache is readable only by runs of that pull request;
the default branch's is readable by every pull request, **fork pull requests on
a public repository included**. Do not write a cache there for a stage that
holds private content (such as a layer that installed packages from
`security-ci`); use a read-only `cache-from` instead.

## Runtime security build token (v11)

`GH_TOKEN` is the security-ci reader App's token and reads that repository
only. A stack whose image installs the caller's *own* private dependencies
(`git+https://github.com/Gradient-DS/<private-repo>`) passes a read token for
them as the optional secret `BUILD_TOKEN` (default empty: nothing changes). It is
exported as env `BUILD_TOKEN` to the image build only, the bake step or the
uncached `docker compose up --build`, never to the traffic driver or Falco.

```yaml
  runtime:
    uses: Gradient-DS/ci-workflows/.github/workflows/runtime-security.yml@<sha> # vN
    secrets:
      SECURITY_CI_APP_ID: ${{ secrets.SECURITY_CI_APP_ID }}
      SECURITY_CI_APP_PRIVATE_KEY: ${{ secrets.SECURITY_CI_APP_PRIVATE_KEY }}
      BUILD_TOKEN: ${{ secrets.SOME_READ_TOKEN }}
```

The compose file reads it as a BuildKit secret, never a build arg (an arg is
recorded in the image history):

```yaml
services:
  app:
    build:
      context: .
      secrets: [github_token]
secrets:
  github_token:
    environment: BUILD_TOKEN
```

and the Dockerfile mounts it for the one `RUN` that needs it
(`RUN --mount=type=secret,id=github_token ...`). The secret itself never enters
a layer or the cache, but the layer that used it holds the private code it
fetched. On a **public** repository the default branch's GHA cache is readable
by fork pull requests, so do not combine `BUILD_TOKEN` with `cache-scope` there.
With `secrets: inherit`, a caller that already has a secret named `BUILD_TOKEN`
now has it exported to the build; it is inert unless the compose file reads it.

## Tests

```bash
uv run pytest
```
