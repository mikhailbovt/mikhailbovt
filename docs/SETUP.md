# ReadmeOS setup

## 1. Configure your profile

The generator lives in [Mikhail's profile repository](https://github.com/mikhailbovt/mikhailbovt). Clone it, or [download and extract its source ZIP](https://github.com/mikhailbovt/mikhailbovt/archive/refs/heads/main.zip):

```bash
git clone https://github.com/mikhailbovt/mikhailbovt.git readmeos-source
cd readmeos-source
python -m readmeos init --username YOUR_USERNAME --output my-profile.json
```

`init` refuses to overwrite an existing file. The supplied `profile.json` belongs to Mikhail, so these getting-started commands create your configuration under a different name. You can also copy `examples/profile.example.json` to `my-profile.json` and replace its example content.

The configuration uses these fields:

| Field | Type | Meaning |
| --- | --- | --- |
| `username` | String | GitHub login, without `@` |
| `name` | String | Display name |
| `role` | String | Short professional description |
| `bio` | Array of strings | Short introduction paragraphs |
| `location` | String | Optional metadata; not displayed by the current classic template |
| `status` | String | Optional short status line, up to 120 characters |
| `theme` | String | `classic` in this release |
| `projects` | Array | Project name, subtitle, description, URL, icon and tags |
| `links` | Array | Link label, URL and icon |
| `stack` | Array | Up to four technology groups, each with a name and an array of items |

Use short, concrete descriptions. Text fields are single-line strings; use separate entries in `bio` for paragraphs. Each project gets a real link around its own image. Link destinations must use `https:` or `http:`; contact links can also use `mailto:`. Credentials inside URLs, script URLs and control characters are rejected. The renderer escapes displayed text.

The starter example points to GitHub's public Octocat example repository. Replace it with your own work before publishing.

## 2. Generate and preview

```bash
python -m readmeos build --config my-profile.json --output dist/profile --snapshot data/my-github.json
```

The output directory contains a profile `README.md`, an `assets/` directory of SVG files and a local `preview.html`. Open the preview in a browser and check both a desktop-sized window and a narrow mobile-sized window. The preview approximates GitHub's content area; always check the real profile after committing.

The command explicitly uses `data/my-github.json`, separate from Mikhail's bundled snapshot. Without `--snapshot`, the default path is `data/github.json` relative to your current working directory. Snapshots contain public profile fields, public repository summaries and contribution counts. They do not contain tokens or source code.

All network requests happen while generating the files. Visitors only load the committed images. GitHub may cache an earlier image briefly after an update.

### Offline builds

```bash
python -m readmeos build --config my-profile.json --output dist/profile --snapshot data/my-github.json --offline
```

This command makes no network requests. If a matching snapshot exists, it uses that snapshot and its actual collection time. If no snapshot exists, the result clearly says that statistics are unavailable. A snapshot for a different username is rejected, even in offline mode.

### API failure behaviour

A live refresh that fails will use a valid, matching cache if available, marked as stale. The original snapshot timestamp is preserved. Without a cache, the generator can render the rest of the profile with statistics unavailable, but exits with status `1` so an automatic workflow does not publish a failed refresh. Invalid configuration exits with status `2`.

## 3. Install on your profile

GitHub displays a profile README from a public repository whose name exactly matches the account username, with a nonempty `README.md` in its root. See [GitHub's profile README documentation](https://docs.github.com/en/account-and-profile/how-tos/profile-customization/managing-your-profile-readme).

For a one-time installation, copy the generated `README.md` and `assets/` directory to that repository's root and commit them. Keep the files together so the relative image paths continue to work. The local preview is optional and is not needed for the profile.

For recurring updates, also copy the generator package and workflow. Copy **your** `my-profile.json` as `profile.json` in your profile repository; if you collected a snapshot, copy **your** `data/my-github.json` as `data/github.json`. The installed layout is:

```text
readmeos/
profile.json
README.md
assets/
data/github.json
.github/workflows/update-profile.yml
```

The generator can then render directly into that repository:

```bash
python -m readmeos build --config profile.json --output . --snapshot data/github.json
```

This command replaces the root README and generated image files. Run it in your **profile repository**, not in the generator's source repository unless that replacement is intentional.

## 4. Enable automatic refreshes

The included workflow runs daily at **03:23 UTC**, on a manual **Actions → Update ReadmeOS profile → Run workflow** request, and after changes to `profile.json`, the generator or its update workflow. It only runs on the default branch of a repository whose name matches its owner. This repository uses that workflow for Mikhail's profile; other repositories only generate automatically after installation under `USERNAME/USERNAME`.

The workflow uses the default `GITHUB_TOKEN` with `contents: write` to commit the generated output. No personal access token or third-party statistics service is necessary. On a new fork, GitHub may require you to enable Actions before scheduled workflows run. If organisation policy or branch protection requires pull requests, follow that policy; the workflow does not bypass it.

Installing or modifying a file under `.github/workflows/` also requires the publishing GitHub integration to have permission to manage workflows. That is separate from a running workflow's `contents: write` permission. If an integration cannot publish workflow files, the already generated profile can still be installed; add the workflow using an account or integration authorised to manage it before claiming that automatic refreshes are enabled.

It stages only `README.md`, `assets/` and `data/github.json`. Generated commits do not trigger an endless update loop because these paths are absent from its push trigger. If another commit reaches the branch during the run, its regular push can fail safely; rerun the workflow to regenerate from the new branch head. There is no force push.

The workflow pins the official `actions/checkout` v7.0.1 and `actions/setup-python` v7.1.0 commits verified on 28 December 2026. It runs Python 3.13 on GitHub-hosted Ubuntu. The test workflow additionally checks Python 3.10 compatibility.

## What the numbers mean

| Statistic | Definition |
| --- | --- |
| Public repositories | All public repositories owned by the account, including public forks and archives |
| Stars received | Sum of stars received by those public repositories |
| Followers | GitHub profile follower count |
| Code by language | Share of language bytes across public owned repositories, excluding forks and archives |
| Projects by main language | Fallback when byte totals are unavailable: count of eligible repositories grouped by primary language, with missing-language repos excluded |
| Contributions | Counts and date range reported by the selected GitHub contribution source |
| Current streak | Consecutive contribution days ending today, or yesterday while today is still in progress |
| Longest streak | Longest consecutive contribution run inside the fetched range |

The language display is about repository composition. It is not a proficiency score. A byte measurement and a repository count use different titles and labels so they cannot be confused. Contribution counts are not a measurement of effort or code quality.

Only public repository metadata is published. GitHub can show aggregate counts for private contributions when an account opts in; these counts do not reveal private repository names or source. The snapshot identifies the contribution source so this behaviour is inspectable.

### Contribution sources

The CLI uses the anonymous public GitHub profile calendar. Its requests to the profile page never include the API token. The token is used for public REST API rate limits only. If GitHub changes the calendar page markup, a failed parse produces an unavailable calendar rather than inferred daily activity.

The Python module also exports `fetch_graphql_contributions(username, token, now=None)` for integrations that explicitly want GitHub's GraphQL contribution calendar. This helper is not an automatic fallback in `fetch_stats` or the CLI: an authenticated calendar can have a different visibility scope. If you call it yourself, preserve the returned `source` and `scope` labels and review the scope before publishing its aggregate counts. It does not fetch private repository names or source code.

## Optional package installation

Running from source requires no installation. Create and activate a virtual environment using the commands appropriate to your operating system, then install the command:

```bash
python -m pip install .
readmeos --help
```

Packaging uses setuptools; the installed application itself has no third-party runtime dependencies. No PyPI publication is implied.

## Troubleshooting

**Images are broken:** commit the entire generated `assets/` directory next to the README, preserving filenames and case.

**Statistics are unavailable:** run a live build with network access, or run the included GitHub Action. Do not manually add estimated numbers to a snapshot.

**A snapshot belongs to another user:** choose a new `--snapshot` path or remove that old snapshot before collecting your own data.

**The profile workflow is skipped:** confirm the repository is named `USERNAME/USERNAME` and run it on the default branch.

**The push is rejected:** check the repository's branch protection and Actions write permissions. The generated files can be committed through a pull request instead.

**Buttons inside a window do nothing:** title-bar controls are part of the artwork. GitHub README interactivity is provided by the surrounding Markdown links and disclosure sections, not JavaScript inside images.

## References

- [GitHub profile READMEs](https://docs.github.com/en/account-and-profile/how-tos/profile-customization/managing-your-profile-readme)
- [GitHub Markdown images and the picture element](https://docs.github.com/en/get-started/writing-on-github/getting-started-with-writing-and-formatting-on-github/quickstart-for-writing-on-github)
- [GitHub REST repository endpoints](https://docs.github.com/en/rest/repos/repos)
- [GitHub GraphQL user and contribution fields](https://docs.github.com/en/graphql/reference/users)
- [Official checkout release](https://github.com/actions/checkout/releases/tag/v7.0.1)
- [Official setup-python release](https://github.com/actions/setup-python/releases/tag/v7.1.0)
