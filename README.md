# Green or GO HOME!

Shared GitHub Actions workflows for all my repos: lint, type-check, test, release. If it isn't green, it isn't going home.

## Credits

This setup was inspired by my genius friend Daniel Nachum ([@danielnachumdev](https://github.com/danielnachumdev)), whose [template](https://github.com/danielnachumdev/template), [skills](https://github.com/danielnachumdev/skills) and [quickpub](https://github.com/danielnachumdev/quickpub) repos showed me how a template, a skills library and shared CI fit together. Thanks, Daniel!

## Info
Every workflow here is a [reusable workflow](https://docs.github.com/en/actions/sharing-automations/reusing-workflows) (`on: workflow_call`). Call one from another repo with:

```yaml
uses: YuvalShaffir/green-or-go-home/.github/workflows/<file>.yml@v1
```

All third-party actions are pinned to full commit SHAs, and every job asks only for the permissions it needs.

| Workflow | What it does |
| --- | --- |
| [`python-ci.yml`](#python-ciyml) | ruff, mypy and pytest + coverage on a Python version matrix, with uv |
| [`skills-validate.yml`](#skills-validateyml) | Validates `*/SKILL.md` and `agents/*.md` frontmatter |
| [`release.yml`](#releaseyml) | Tag check, `uv build`, PyPI Trusted Publishing, GitHub Release |
| [`semver-label.yml`](#semver-labelyml-and-semver-releaseyml) | Requires one release label on each PR |
| [`semver-release.yml`](#semver-labelyml-and-semver-releaseyml) | Tags the next version from PR labels and creates a GitHub Release |
| [`dependabot-auto-merge.yml`](#dependabot-auto-mergeyml) | Turns on auto-merge (squash) for Dependabot PRs |
| [`sonarqube.yml`](#sonarqubeyml) | SonarQube Cloud analysis using coverage from `python-ci.yml` (public repos only) |

---

## `python-ci.yml`

For uv-managed projects. On each Python version it runs:

1. `uv sync --locked --no-build --all-groups`
2. `uv run ruff check .` and `uv run ruff format --check .`
3. `uv run mypy <mypy-args>`
4. `uv run pytest --cov --cov-fail-under=<coverage-min>`

Every `uv` command also gets `--locked --no-build`. That has three effects:

- **`uv.lock` must be committed and up to date.** Run `uv lock` locally after changing dependencies, or CI fails.
- **Only exact versions are installed.** CI installs the versions and hashes pinned in `uv.lock`, nothing newer.
- **Third-party source distributions are never built,** so their setup scripts never run. Your own project is still built. A dependency that publishes only an sdist, with no wheel, makes the install fail.

The tools run through `uv run`, so `ruff`, `mypy`, `pytest` and `pytest-cov` must be in one of your dependency groups (for example `[dependency-groups] dev`).

If `working-directory` has no `pyproject.toml`, the test job is skipped and a notice explains why. The run still passes.

**Coverage artifacts:** only the **last** entry in `python-versions` also writes `coverage.xml`, which is uploaded as the artifact **`coverage-python`**. When `run-node` is `true`, a separate job runs `npm ci --ignore-scripts` and `npm run coverage` and uploads the lcov report as **`coverage-node`**. `sonarqube.yml` uses these artifacts. With `--ignore-scripts`, dependency install hooks such as `postinstall` don't run. Packages that download a binary at install time, such as Puppeteer, won't get it.

| Input | Type | Default | Description |
| --- | --- | --- | --- |
| `python-versions` | string (JSON list) | `'["3.11", "3.12", "3.13"]'` | Python versions for the matrix |
| `coverage-min` | number | `80` | Minimum total coverage, in percent |
| `working-directory` | string | `"."` | Directory that contains `pyproject.toml` |
| `mypy-args` | string | `"."` | Arguments for mypy. Set it to `""` to use only `[tool.mypy]` from `pyproject.toml` |
| `run-node` | boolean | `false` | Also run `npm ci` and `npm run coverage`, then upload `coverage-node` |
| `node-version` | string | `lts/*` | Node.js version used when `run-node` is `true` |
| `node-coverage-path` | string | `coverage/lcov.info` | lcov report path, relative to `working-directory` |

```yaml
# .github/workflows/ci.yml
name: CI
on:
  push:
    branches: [main]
  pull_request:

permissions:
  contents: read

jobs:
  python:
    uses: YuvalShaffir/green-or-go-home/.github/workflows/python-ci.yml@v1
    with:
      python-versions: '["3.12", "3.13"]'
      coverage-min: 90
```

## `skills-validate.yml`

Checks out your repo, then checks out **this** repo into `.green-or-go-home/` at the exact commit your `@ref` resolved to, and runs [`scripts/validate_skills.py`](scripts/validate_skills.py) against your repo. Each of these files is checked:

- `*/SKILL.md` (one level deep)
- `agents/*.md`

Rules:

- The file starts with YAML frontmatter between `---` lines.
- `name` exists, uses only lowercase letters, digits and single hyphens (`my-skill`), and is at most 64 characters.
- For skills, `name` matches the folder name.
- `description` exists, is not empty, and is at most 1024 characters.

Each problem is reported on its own line as `path: message`. The job fails if any file fails.

The workflow reads its own ref from the job's OIDC token, so **the calling job must grant `id-token: write`**. No cloud credentials are involved.

| Input | Type | Default | Description |
| --- | --- | --- | --- |
| `path` | string | `"."` | Directory to validate, relative to your repo root |

```yaml
# .github/workflows/skills.yml
name: Skills
on:
  push:
    branches: [main]
  pull_request:

jobs:
  validate:
    uses: YuvalShaffir/green-or-go-home/.github/workflows/skills-validate.yml@v1
    permissions:
      contents: read
      id-token: write
```

Run it locally with `uv run --no-project --with pyyaml python scripts/validate_skills.py /path/to/repo`.

## `release.yml`

Call it from a workflow that runs on tag pushes matching `v*.*.*`. Jobs:

1. **build** (`contents: read`): fails unless the tag equals `v` + `[project].version` from `pyproject.toml`, then runs `uv build` and uploads `dist/`.
2. **publish** (`id-token: write`, only this job): publishes to PyPI with [Trusted Publishing](https://docs.pypi.org/trusted-publishers/) through `pypa/gh-action-pypi-publish`.
3. **github-release** (`contents: write`): creates a GitHub Release for the tag with auto-generated notes and the built files attached.

One-time setup on PyPI: add a trusted publisher for your repo. Set the workflow name to **your caller workflow's file name** (for example `release.yml`) and the environment to `pypi`, or whatever you pass as `pypi-environment`.

| Input | Type | Default | Description |
| --- | --- | --- | --- |
| `working-directory` | string | `"."` | Directory that contains `pyproject.toml` |
| `python-version` | string | `"3.13"` | Python version used to build |
| `pypi-environment` | string | `pypi` | GitHub environment for the publish job. Must match the trusted publisher |

```yaml
# .github/workflows/release.yml
name: Release
on:
  push:
    tags: ["v*.*.*"]

jobs:
  release:
    uses: YuvalShaffir/green-or-go-home/.github/workflows/release.yml@v1
    permissions:
      contents: write
      id-token: write
```

## `semver-label.yml` and `semver-release.yml`

Automatic versions from PR labels. `semver-label.yml` checks that each PR has exactly one of these labels, and `semver-release.yml` reads them after the merge:

| Label | v1.4.2 becomes |
| --- | --- |
| `bumpPatch` | v1.4.3 |
| `bumpMinor` | v1.5.0 |
| `bumpMajor` | v2.0.0 |
| `noBump` | no release |

- **Release tags are the version.** Nothing is committed, so it works with a protected `main`. With `build: true`, the version is written into `pyproject.toml` only while building. With no release yet, counting starts from v0.0.0.
- **Every PR merged since the last release counts,** and the biggest bump wins. If a run fails or is skipped, the next one picks up its PRs.
- **Commits pushed without a PR** don't cause a release.
- **Dependabot PRs** without a release label count as `noBump`.

| `semver-release.yml` input | Type | Default | Description |
| --- | --- | --- | --- |
| `build` | boolean | `false` | Build the uv project and attach the files to the release |
| `python-version` | string | `"3.13"` | Python version used to build |
| `move-major-tag` | boolean | `false` | Also point the major tag (`v1`) at the new release |

It has one output, `tag`: the new release tag, or empty when nothing was released. `semver-label.yml` has no inputs.

Create the labels once per repo:

```bash
for label in bumpPatch bumpMinor bumpMajor noBump; do gh label create "$label" --force; done
```

```yaml
# .github/workflows/pr-label.yml
name: PR label
on:
  pull_request:
    types: [opened, reopened, synchronize, labeled, unlabeled]

jobs:
  semver:
    uses: YuvalShaffir/green-or-go-home/.github/workflows/semver-label.yml@v1
```

```yaml
# .github/workflows/ci.yml, after the CI jobs
  release:
    needs: [python]
    if: github.event_name == 'push' && github.ref == 'refs/heads/main'
    uses: YuvalShaffir/green-or-go-home/.github/workflows/semver-release.yml@v1
    permissions:
      contents: write
      pull-requests: read
    with:
      build: true
```

If the caller uses `concurrency`, cancel only pull request runs, so that a push can't stop a release halfway: `cancel-in-progress: ${{ github.event_name == 'pull_request' }}`.

This doesn't publish to PyPI, and the tags it creates don't start other workflows, such as one that calls `release.yml`.

## `dependabot-auto-merge.yml`

If the PR was opened by `dependabot[bot]`, and the run was also triggered by Dependabot, this runs `gh pr merge --auto --squash`. The PR then merges once your required checks pass. Only this job gets `contents: write` and `pull-requests: write`.

Requirements: turn on **Settings → General → Allow auto-merge**, and protect the branch with required status checks. Without required checks, the PR merges right away. Trigger the caller with `pull_request`, not `pull_request_target`.

| Input | Type | Default | Description |
| --- | --- | --- | --- |
| `merge-method` | string | `squash` | `squash`, `merge` or `rebase` |

```yaml
# .github/workflows/dependabot-auto-merge.yml
name: Dependabot auto-merge
on: pull_request

jobs:
  auto-merge:
    uses: YuvalShaffir/green-or-go-home/.github/workflows/dependabot-auto-merge.yml@v1
    permissions:
      contents: write
      pull-requests: write
```

## `sonarqube.yml`

Runs a SonarQube Cloud analysis:

1. A small **gate** job decides whether to scan. It skips the scan, with a notice, in any of these cases. The run stays green.
   - **The repository is private.** The SonarQube Cloud free plan only analyzes public repositories. Visibility comes from the event payload, or from the GitHub API for events that don't include it. Making a repo public turns the scan on with no change to the caller.
   - **The PR author is `dependabot[bot]`.** Dependabot PRs don't get repository secrets.
   - **`SONAR_TOKEN` is missing or empty.** This happens on fork PRs, when the repo has no such secret, or when the caller didn't pass it.
2. The **scan** job checks out with `fetch-depth: 0`, downloads the coverage artifacts into the repo root, restores the `~/.sonar/cache` cache and runs `SonarSource/sonarqube-scan-action`.

Because private repos are skipped, you can add this job to every repo's CI, public or private.

**What the caller needs:**

- **`needs:` on the python-ci job.** The coverage artifacts come from `python-ci.yml` in the same workflow run, so the scan has to wait for it.
- **`secrets: inherit`**, or an explicit `secrets: { SONAR_TOKEN: ${{ secrets.SONAR_TOKEN }} }`. Reusable workflows don't see the caller's secrets unless they're passed.
- **A `sonar-project.properties` file** at the repo root. Downloaded artifacts are merged into the repo root, so point the report paths at the files as they arrive:

  ```properties
  sonar.projectKey=YuvalShaffir_my-repo
  sonar.organization=yuvalshaffir
  sonar.sources=src
  sonar.tests=tests
  sonar.python.version=3.13
  sonar.python.coverage.reportPaths=coverage.xml
  # only with run-node: true (artifact coverage-node contains lcov.info)
  sonar.javascript.lcov.reportPaths=lcov.info
  ```

| Input / secret | Type | Default | Description |
| --- | --- | --- | --- |
| `SONAR_TOKEN` (secret) | secret | none | SonarQube Cloud token. Without it, the scan is skipped |
| `coverage-artifacts` | string | `coverage-python` | Comma-separated artifact names to download, e.g. `coverage-python,coverage-node` |
| `quality-gate-wait` | boolean | `false` | Passes `-Dsonar.qualitygate.wait=true`, so a failed quality gate fails the job |

```yaml
# .github/workflows/ci.yml
name: CI
on:
  push:
    branches: [main]
  pull_request:

permissions:
  contents: read

jobs:
  python:
    uses: YuvalShaffir/green-or-go-home/.github/workflows/python-ci.yml@v1
    with:
      run-node: true # omit if the repo has no Node code

  sonarqube:
    needs: python
    uses: YuvalShaffir/green-or-go-home/.github/workflows/sonarqube.yml@v1
    secrets: inherit # or: secrets: { SONAR_TOKEN: ${{ secrets.SONAR_TOKEN }} }
    with:
      coverage-artifacts: coverage-python,coverage-node
      quality-gate-wait: true
```

---

## Versioning

- Each release is tagged **`vX.Y.Z`**, for example `v1.2.0`. These tags never move.
- The **moving major tag `v1`** always points at the latest `v1.x.x` release. Callers should use `@v1` to get fixes and new features without breaking changes.
- A breaking change, such as a renamed or removed input or a changed default, needs a new major version (`v2.0.0` plus a new moving `v2` tag). `v1` stays where it is.
- `skills-validate.yml` checks out this repo at the same commit as the caller's ref, so the script and the workflow always match.

### Cutting a release

Put a release label on the PR. When it is merged and CI passes on `main`, [`self-test.yml`](.github/workflows/self-test.yml) creates the release and moves the major tag.

To pin a caller exactly, use `@v1.2.0`, or the commit SHA with a `# v1.2.0` comment.

## Developing this repo

```bash
uv sync --all-groups
uv run ruff check . && uv run ruff format --check .
uv run mypy
uv run pytest --cov
actionlint
```

[`self-test.yml`](.github/workflows/self-test.yml) runs actionlint on every workflow in `.github/workflows/`, runs the script's tests through `python-ci.yml`, and runs `skills-validate.yml` against `tests/fixtures/valid-repo`.

Dependabot checks GitHub Actions and `uv.lock` every week. [`auto-merge.yml`](.github/workflows/auto-merge.yml) calls this repo's own `dependabot-auto-merge.yml`, so a Dependabot PR is squash-merged once the required checks pass. The required checks are actionlint and the Python 3.11–3.13 tests, set in a ruleset on `main`.

## License

[MIT](LICENSE)
