# ReadmeOS

**Your GitHub profile, booted into 1998.**

ReadmeOS turns a small JSON configuration and real GitHub data into a Windows 98 inspired profile: bevelled windows, project folders, a System Monitor, and a contribution calendar styled as a disk defragmenter.

It generates the files GitHub actually supports: Markdown and self-contained SVG images. Projects and contact cards use real links. Everything is committed to your profile repository, so visitors do not depend on a third-party statistics-card server.

## Quick start

Requires **Python 3.10 or later**. There are no runtime dependencies and no installation step when running from the source directory. The generator is included in [Mikhail's profile repository](https://github.com/mikhailbovt/mikhailbovt).

```bash
git clone https://github.com/mikhailbovt/mikhailbovt.git readmeos-source
cd readmeos-source
python -m readmeos init --username YOUR_USERNAME --output my-profile.json
```

Alternatively, [download the source ZIP](https://github.com/mikhailbovt/mikhailbovt/archive/refs/heads/main.zip), extract it, and run the last command from the extracted directory. The supplied `profile.json` and `data/github.json` belong to Mikhail; the commands below use separate files for your profile.

Edit `my-profile.json`, then build:

```bash
python -m readmeos build --config my-profile.json --output dist/profile --snapshot data/my-github.json
```

Open `dist/profile/preview.html` locally to inspect the result. Copy the generated `README.md` and `assets/` directory to your public `YOUR_USERNAME/YOUR_USERNAME` repository to display it on your profile.

For a preview without network access:

```bash
python -m readmeos build --config my-profile.json --output dist/profile --snapshot data/my-github.json --offline
```

This uses a previously saved snapshot when one exists. Otherwise, statistics are explicitly unavailable. The generator never invents contribution activity.

See the [setup guide](SETUP.md) for automatic updates, configuration, and how the statistics are defined. A complete [example configuration](../examples/profile.example.json) is included.

## What you get

| Component | Purpose |
| --- | --- |
| System Properties | Your name, role, short introduction and status |
| Project windows | Individually linked projects with descriptions and tags |
| System Monitor | Public repository, star and follower statistics |
| Disk Defragmenter | Actual contribution dates and intensity |
| Installed Components | Your selected technology stack |
| Network Neighbourhood | Website and contact links |
| Local preview | Check the generated layout before committing it |

The output includes compact mobile layouts, readable alternative text, and plain text information alongside the visual interface. The classic colour palette is kept inside the images, so it remains consistent against GitHub's light and dark page backgrounds.

## Automatic updates

Copy these into your profile repository:

- `readmeos/`
- Your `my-profile.json`, renamed to `profile.json`
- `.github/workflows/update-profile.yml`
- Your `data/my-github.json`, renamed to `data/github.json`, if you generated a snapshot

The included workflow refreshes daily at **03:23 UTC**, can be run manually from Actions, and also runs when its configuration or generator code changes. It is guarded so that it only updates a profile repository whose name matches its owner. It uses the repository's built-in `GITHUB_TOKEN`; no external hosting or personal access token is required.

The workflow stages only the generated README, assets and public snapshot. It never force-pushes. If branch protection blocks direct updates, use your repository's normal pull request process.

## Honest statistics

- Repository and star totals describe **public repositories owned by the account**. Stars are stars received by those repositories, not repositories the user has starred.
- When language byte totals are available, language shares describe code bytes in public, owned repositories, excluding forks and archives. If byte collection is unavailable, the card explicitly switches to **Projects by main language**, counting eligible repositories by their primary language. Neither display measures skill, time spent, or all programming work.
- Contribution data follows the source and date range displayed in the snapshot. Publicly visible private-contribution aggregates may appear if the account has chosen to show them; private repository names and contents are never published.
- A failed refresh uses a matching saved snapshot and marks it as stale. No matching snapshot means an unavailable state, rather than zeros.

The standard CLI collects the contribution calendar anonymously from the account's public GitHub profile, without sending its token to the profile page. A separately callable GraphQL helper is available to integrators who intentionally select that source; the CLI does not silently replace public calendar data with authenticated contribution totals.

## GitHub limitations

A profile README cannot run a desktop application. Window chrome, taskbars and title-bar controls are visual decoration; project cards and contact links are clickable. There is no JavaScript, embedded browser, iframe, or `foreignObject` in the SVG assets. ReadmeOS does not change GitHub's navigation, pinned repositories or contribution graph outside the README.

## Development

```bash
python -m unittest discover -s tests -v
```

The public data collector, renderer and CLI are separate modules. Generated files can be committed without deploying a server. The tests use mock responses and offline snapshots.

## Licence

[MIT](../LICENSE), © 2026 Mikhail Bovt. ReadmeOS contains original interface artwork inspired by classic desktop software; it is not affiliated with Microsoft or GitHub. Project names, descriptions and user-supplied content remain their respective authors' material.

