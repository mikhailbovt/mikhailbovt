"""Command-line entry point. Network access is confined to stats.fetch_stats."""

from __future__ import annotations

import argparse
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import sys
from typing import Any
from urllib.parse import urlsplit

from . import __version__


USERNAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?\Z")


class ConfigError(ValueError):
    """A configuration file cannot be rendered safely."""


def _text(value: Any, field: str, maximum: int = 500, *, empty: bool = False) -> str:
    if not isinstance(value, str):
        raise ConfigError(f"{field} must be text.")
    value = value.strip()
    if (not value and not empty) or len(value) > maximum:
        raise ConfigError(f"{field} must contain {'0' if empty else '1'}–{maximum} characters.")
    if any(ord(char) < 32 or 0xD800 <= ord(char) <= 0xDFFF or ord(char) in {0xFFFE, 0xFFFF} for char in value):
        raise ConfigError(f"{field} contains an unsupported control character.")
    return value


def _url(value: Any, field: str, *, mail: bool = False) -> str:
    value = _text(value, field, 2048)
    if any(char.isspace() or char in {'"', '<', '>', '\\'} for char in value) or any(code in value.lower() for code in ("%0a", "%0d")):
        raise ConfigError(f"{field} must not contain whitespace, line breaks or unescaped markup characters.")
    try:
        parsed = urlsplit(value)
        if parsed.scheme in {"https", "http"}:
            if not parsed.hostname or parsed.username or parsed.password:
                raise ValueError
            _ = parsed.port
        elif mail and parsed.scheme == "mailto":
            if not parsed.path or "@" not in parsed.path or parsed.netloc:
                raise ValueError
        else:
            raise ValueError
    except ValueError:
        suffix = ", or mailto:" if mail else ""
        raise ConfigError(f"{field} must be an absolute http:, https:{suffix} URL without embedded credentials.") from None
    return value


def _sequence(value: Any, field: str, maximum: int) -> list[Any]:
    if not isinstance(value, list) or len(value) > maximum:
        raise ConfigError(f"{field} must be an array of at most {maximum} entries.")
    return value


def normalise_config(raw: Any) -> dict[str, Any]:
    """Validate public text and URLs; return an independent canonical config."""
    if not isinstance(raw, dict):
        raise ConfigError("The configuration must be a JSON object.")
    config = deepcopy(raw)
    username = _text(config.get("username"), "username", 39)
    if not USERNAME.fullmatch(username) or "--" in username:
        raise ConfigError("username must be a GitHub login, without an @ prefix.")
    config["username"] = username
    config["name"] = _text(config.get("name", config.get("title", username)), "name", 80)
    config["role"] = _text(config.get("role", config.get("subtitle", "Developer")), "role", 160)
    config["location"] = _text(config.get("location", ""), "location", 120, empty=True)
    if "status" in config:
        config["status"] = _text(config["status"], "status", 120, empty=True)
    bio = config.get("bio", [])
    if isinstance(bio, str):
        bio = [bio]
    config["bio"] = [_text(line, "bio entry", 500) for line in _sequence(bio, "bio", 8)]
    if config.get("theme", "classic") != "classic":
        raise ConfigError("This version supports theme='classic'.")
    config["theme"] = "classic"
    links = []
    for item in _sequence(config.get("links", []), "links", 12):
        if not isinstance(item, dict):
            raise ConfigError("Each link must be an object.")
        link = deepcopy(item)
        link["label"] = _text(link.get("label"), "link label", 80)
        link["url"] = _url(link.get("url"), "link URL", mail=True)
        link["icon"] = _text(link.get("icon", "network"), "link icon", 40)
        links.append(link)
    config["links"] = links
    projects = []
    for item in _sequence(config.get("projects", []), "projects", 12):
        if not isinstance(item, dict):
            raise ConfigError("Each project must be an object.")
        project = deepcopy(item)
        project["name"] = _text(project.get("name"), "project name", 80)
        project["subtitle"] = _text(project.get("subtitle", ""), "project subtitle", 160, empty=True)
        project["description"] = _text(project.get("description", ""), "project description", 700, empty=True)
        project["url"] = _url(project.get("url"), "project URL")
        project["icon"] = _text(project.get("icon", "folder"), "project icon", 40)
        project["tags"] = [_text(tag, "project tag", 40) for tag in _sequence(project.get("tags", []), "project tags", 8)]
        projects.append(project)
    config["projects"] = projects
    groups = []
    for item in _sequence(config.get("stack", []), "stack", 4):
        if not isinstance(item, dict):
            raise ConfigError("Each stack group must be an object.")
        groups.append({
            "name": _text(item.get("name"), "stack group name", 60),
            "items": [_text(value, "stack item", 60) for value in _sequence(item.get("items", []), "stack items", 16)],
        })
    config["stack"] = groups
    return config


def _read_config(path: Path) -> dict[str, Any]:
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except OSError:
        raise ConfigError(f"Could not read configuration: {path}") from None
    except (UnicodeError, json.JSONDecodeError):
        raise ConfigError("The configuration must be valid UTF-8 JSON.") from None
    return normalise_config(raw)


def _unavailable_stats(username: str) -> dict[str, Any]:
    """An honest empty state, deliberately different from a zero-count account."""
    return {
        "schema_version": 1,
        "username": username,
        "fetched_at": None,
        "source": "unavailable",
        "stale": False,
        "profile": {
            "name": None, "bio": None, "url": f"https://github.com/{username}",
            "avatar_url": None, "followers": None, "following": None, "public_repos": None,
        },
        "repositories": [],
        "totals": {"public_repos": None, "stars_received": None, "followers": None, "following": None},
        "languages": [],
        "language_scope": "Public owned repositories, excluding forks and archives; code bytes.",
        "contributions": {
            "available": False, "total": None, "from": None, "to": None,
            "days": [], "current_streak": None, "longest_streak": None, "active_days": None,
        },
        "warnings": ["GitHub statistics are unavailable; no numbers have been estimated."],
    }


def _build(args: argparse.Namespace) -> int:
    from .render import render_profile
    from .stats import StatsError, fetch_stats, load_snapshot, save_snapshot

    config = _read_config(args.config)
    cached = None
    if args.snapshot.exists():
        try:
            cached = load_snapshot(args.snapshot, config["username"])
        except (StatsError, ValueError, OSError, TypeError, KeyError):
            raise ConfigError("The snapshot is invalid or belongs to another username. Choose a matching --snapshot path or remove the old snapshot.") from None
    failed_without_cache = False
    if args.offline:
        stats = deepcopy(cached) if cached is not None else _unavailable_stats(config["username"])
        if cached is not None:
            stats.update(source="cache", offline=True, stale=False)
    else:
        try:
            stats = fetch_stats(config["username"], token=os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN"))
        except Exception:
            # External errors may contain request headers, credentials, or response bodies.
            # Keep diagnostics deliberately fixed and never print the exception itself.
            if cached is not None:
                stats = deepcopy(cached)
                stats.update(source="cache", stale=True)
                stats.setdefault("warnings", []).append("Live GitHub refresh failed; showing the last saved snapshot.")
                print("GitHub refresh failed; using the saved snapshot with a stale-data label.", file=sys.stderr)
            else:
                stats = _unavailable_stats(config["username"])
                failed_without_cache = True
                print("GitHub refresh failed. Rendering an unavailable state; no snapshot was saved.", file=sys.stderr)
        else:
            try:
                save_snapshot(args.snapshot, stats)
            except StatsError:
                raise ConfigError("Could not save a validated GitHub snapshot; the previous snapshot was preserved.") from None
    files = render_profile(config, stats, args.output)
    print(f"ReadmeOS generated {len(files)} files in {args.output}.")
    if args.offline and cached is None:
        print("Offline preview: statistics are unavailable until a live snapshot is collected.")
    return 1 if failed_without_cache else 0


def _init(args: argparse.Namespace) -> int:
    config = normalise_config({
        "username": args.username,
        "name": args.username,
        "role": "Developer",
        "bio": ["I build useful software."],
        "location": "",
        "status": "System ready.",
        "theme": "classic",
        "links": [{"label": "GitHub", "url": f"https://github.com/{args.username}", "icon": "network"}],
        "projects": [],
        "stack": [],
    })
    args.output.parent.mkdir(parents=True, exist_ok=True)
    try:
        with args.output.open("x", encoding="utf-8") as handle:
            json.dump(config, handle, indent=2, ensure_ascii=False)
            handle.write("\n")
    except FileExistsError:
        raise ConfigError(f"{args.output} already exists; init never overwrites a configuration.") from None
    print(f"Created {args.output}. Edit your name, projects and links, then run readmeos build.")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="readmeos", description="Build a Windows 98 inspired GitHub profile from JSON and real GitHub data.")
    parser.add_argument("--version", action="version", version=f"ReadmeOS {__version__}")
    commands = parser.add_subparsers(dest="command", required=True)
    build = commands.add_parser("build", help="Generate Markdown, SVG assets and a local preview.")
    build.add_argument("--config", type=Path, default=Path("profile.json"), help="Public profile configuration (default: profile.json).")
    build.add_argument("--output", type=Path, default=Path("dist/profile"), help="Output directory (default: dist/profile).")
    build.add_argument("--snapshot", type=Path, default=Path("data/github.json"), help="Read/write a verified GitHub snapshot (default: data/github.json).")
    build.add_argument("--offline", action="store_true", help="Use a saved matching snapshot without making network requests.")
    build.set_defaults(handler=_build)
    init = commands.add_parser("init", help="Create a minimal configuration without overwriting existing files.")
    init.add_argument("--username", required=True, help="Your GitHub username, without @.")
    init.add_argument("--output", type=Path, default=Path("profile.json"))
    init.set_defaults(handler=_init)
    args = parser.parse_args(argv)
    try:
        return args.handler(args)
    except (ConfigError, OSError) as error:
        print(f"ReadmeOS: {error}", file=sys.stderr)
        return 2

