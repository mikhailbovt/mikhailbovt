"""Public GitHub statistics for ReadmeOS, using only the Python standard library.

Repository totals always cover public repositories owned by the requested user.
Language percentages measure bytes in public, owned, non-fork, non-archived
repositories; they are not estimates of time, skill, or the user's entire work.
The contribution calendar is read anonymously from the public GitHub profile.
GitHub may include private contribution *counts* which the user chose to publish;
no private repository names or metadata are requested or saved.
"""

from __future__ import annotations

import json
import math
import os
import re
import tempfile
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

SCHEMA_VERSION = 1
API_VERSION = "2022-11-28"
TIMEOUT_SECONDS = 20
MAX_RESPONSE_BYTES = 16 * 1024 * 1024
USERNAME_RE = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?\Z")
LEVELS = {"NONE": 0, "FIRST_QUARTILE": 1, "SECOND_QUARTILE": 2,
          "THIRD_QUARTILE": 3, "FOURTH_QUARTILE": 4}
LANGUAGE_SCOPE = "Bytes in public owned repositories, excluding forks and archived repositories"


class StatsError(RuntimeError):
    """A deliberately concise error that does not expose headers or API bodies."""


class _SafeRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Never let a redirect carry an API bearer token to another host.
        original, target = urlsplit(req.full_url), urlsplit(newurl)
        if target.scheme != "https" or target.netloc != original.netloc:
            raise StatsError("GitHub redirected outside its original HTTPS host")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def validate_username(username: str) -> str:
    if not isinstance(username, str) or not USERNAME_RE.fullmatch(username):
        raise StatsError("Invalid GitHub username")
    return username


def _utc(now: datetime | None) -> datetime:
    value = now or datetime.now(timezone.utc)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def _request(url: str, token: str | None = None, payload: dict | None = None,
             accept: str = "application/vnd.github+json") -> tuple[bytes, dict]:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or parsed.netloc not in {"api.github.com", "github.com"}:
        raise StatsError("Unsupported GitHub endpoint")
    headers = {"Accept": accept, "User-Agent": "ReadmeOS/1.0",
               "X-GitHub-Api-Version": API_VERSION}
    if token:
        if parsed.netloc != "api.github.com":
            raise StatsError("Refusing to send an API token outside api.github.com")
        headers["Authorization"] = "Bearer " + token
    body = None if payload is None else json.dumps(payload).encode("utf-8")
    if body is not None:
        headers["Content-Type"] = "application/json"
    request = Request(url, data=body, headers=headers)
    try:
        with build_opener(_SafeRedirect()).open(request, timeout=TIMEOUT_SECONDS) as response:
            data = response.read(MAX_RESPONSE_BYTES + 1)
            if len(data) > MAX_RESPONSE_BYTES:
                raise StatsError("GitHub response exceeded the size limit")
            return data, dict(response.headers.items())
    except HTTPError as exc:
        raise StatsError(f"GitHub request failed (HTTP {exc.code})") from None
    except (URLError, TimeoutError, OSError):
        raise StatsError("GitHub request failed (network unavailable or timed out)") from None


def _json(url: str, token: str | None = None, payload: dict | None = None) -> Any:
    raw, _ = _request(url, token=token, payload=payload)
    try:
        return json.loads(raw)
    except (UnicodeError, ValueError):
        raise StatsError("GitHub returned invalid JSON") from None


def _count(value: Any, label: str = "count") -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise StatsError(f"Invalid {label} in GitHub data")
    return value


def _text(value: Any, default: str = "") -> str:
    return value if isinstance(value, str) else default


def _public_repositories(username: str, token: str | None) -> list[dict]:
    repositories: dict[str, dict] = {}
    for page in range(1, 1001):
        params = urlencode({"type": "owner", "sort": "full_name", "per_page": 100, "page": page})
        rows = _json(f"https://api.github.com/users/{username}/repos?{params}", token)
        if not isinstance(rows, list):
            raise StatsError("GitHub returned an invalid repository list")
        for row in rows:
            if not isinstance(row, dict):
                raise StatsError("GitHub returned an invalid repository")
            if row.get("private") is not False or row.get("visibility", "public") != "public":
                continue
            if _text(row.get("owner", {}).get("login")).casefold() != username.casefold():
                continue
            name = _text(row.get("name"))
            if not name or "/" in name:
                raise StatsError("GitHub returned an invalid repository name")
            repositories[name.casefold()] = {
                "name": name,
                "url": f"https://github.com/{username}/{quote(name, safe='')}",
                "description": _text(row.get("description")),
                "language": row.get("language") if isinstance(row.get("language"), str) else None,
                "stars": _count(row.get("stargazers_count"), "star count"),
                "forks": _count(row.get("forks_count"), "fork count"),
                "archived": bool(row.get("archived")),
                "fork": bool(row.get("fork")),
                "updated_at": _text(row.get("updated_at")),
            }
        if len(rows) < 100:
            return sorted(repositories.values(), key=lambda row: row["name"].casefold())
    raise StatsError("GitHub repository pagination exceeded the safety limit")


def _languages(username: str, repositories: list[dict], token: str | None) -> tuple[list, dict]:
    eligible = [r for r in repositories if not r["fork"] and not r["archived"]]
    counts: Counter = Counter()
    measured = 0
    complete = True
    for repo in eligible:
        try:
            rows = _json(f"https://api.github.com/repos/{username}/{quote(repo['name'], safe='')}/languages", token)
            if not isinstance(rows, dict):
                raise StatsError("GitHub returned invalid language statistics")
            for name, size in rows.items():
                counts[_text(name)] += _count(size, "language byte count")
            measured += 1
        except StatsError:
            complete = False
            break
    coverage = {"eligible_repositories": len(eligible), "measured_repositories": measured,
                "complete": complete}
    # Do not misrepresent a partial subset as the user's full language distribution.
    if not complete:
        return [], coverage
    total = sum(counts.values())
    languages = [{"name": name, "bytes": size, "percent": round(size * 100 / total, 2)}
                 for name, size in sorted(counts.items(), key=lambda item: (-item[1], item[0]))
                 if size > 0]
    return languages, coverage


def empty_contributions() -> dict:
    return {"available": False, "total": None, "from": None, "to": None,
            "days": [], "current_streak": None, "longest_streak": None,
            "active_days": None, "source": "unavailable", "scope": "public_profile"}


def summarise_contributions(days: list[dict], today: date, source: str,
                            scope: str = "public_profile") -> dict:
    """Count streaks in the supplied window; today may still be in progress."""
    if not days:
        raise StatsError("GitHub returned an empty contribution calendar")
    entries: dict[date, dict] = {}
    for item in days:
        try:
            day = date.fromisoformat(item["date"])
        except (KeyError, ValueError, TypeError):
            raise StatsError("Invalid contribution date") from None
        if day > today:
            continue
        if day in entries:
            raise StatsError("Duplicate contribution date")
        count = _count(item.get("count"), "contribution count")
        level = _count(item.get("level"), "contribution level")
        if level > 4 or (count == 0 and level != 0) or (count > 0 and level == 0):
            raise StatsError("Invalid contribution level")
        entries[day] = {"date": day.isoformat(), "count": count, "level": level}
    if not entries:
        raise StatsError("GitHub returned no past contribution dates")
    ordered = sorted(entries)
    if (ordered[-1] - ordered[0]).days + 1 != len(ordered):
        raise StatsError("GitHub returned an incomplete contribution calendar")
    streak = longest = active = 0
    for day in ordered:
        if entries[day]["count"]:
            streak += 1
            active += 1
            longest = max(longest, streak)
        else:
            streak = 0
    cursor = today
    # A day that has not finished does not break yesterday's ongoing streak.
    if entries.get(cursor, {}).get("count", 0) == 0:
        cursor -= timedelta(days=1)
    current = 0
    while entries.get(cursor, {}).get("count", 0) > 0:
        current += 1
        cursor -= timedelta(days=1)
    return {"available": True, "total": sum(row["count"] for row in entries.values()),
            "from": ordered[0].isoformat(), "to": ordered[-1].isoformat(),
            "days": [entries[day] for day in ordered], "current_streak": current,
            "longest_streak": longest, "active_days": active,
            "source": source, "scope": scope}


class _CalendarParser(HTMLParser):
    """Read either legacy SVG cells or the current accessible table calendar."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.cells: list[dict] = []
        self.tips: dict[str, str] = {}
        self._tip_id: str | None = None
        self._tip_parts: list[str] = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if "data-date" in a and tag in {"rect", "td"}:
            self.cells.append(a)
        if tag == "tool-tip" and a.get("for"):
            self._tip_id = a["for"]
            self._tip_parts = []

    def handle_data(self, data):
        if self._tip_id is not None:
            self._tip_parts.append(data)

    def handle_endtag(self, tag):
        if tag == "tool-tip" and self._tip_id is not None:
            self.tips[self._tip_id] = " ".join(self._tip_parts)
            self._tip_id = None
            self._tip_parts = []


def parse_public_calendar(html: str, start: date, end: date) -> list[dict]:
    parser = _CalendarParser()
    parser.feed(html)
    days = []
    for attrs in parser.cells:
        try:
            day = date.fromisoformat(attrs["data-date"])
        except (ValueError, TypeError):
            raise StatsError("Invalid date in the public GitHub calendar") from None
        if not start <= day <= end:
            continue
        count_text = attrs.get("data-count")
        if count_text is not None and re.fullmatch(r"\d+", count_text):
            count = int(count_text)
        else:
            label = attrs.get("aria-label", "") + " " + parser.tips.get(attrs.get("id"), "")
            match = re.search(r"\b(No|[\d,]+) contributions?\b", label, re.IGNORECASE)
            if not match:
                raise StatsError("Public GitHub calendar count format changed")
            count = 0 if match.group(1).lower() == "no" else int(match.group(1).replace(",", ""))
        level_text = attrs.get("data-level", "")
        if not re.fullmatch(r"[0-4]", level_text):
            raise StatsError("Public GitHub calendar colour format changed")
        days.append({"date": day.isoformat(), "count": count, "level": int(level_text)})
    if len(days) != (end - start).days + 1:
        raise StatsError("Public GitHub calendar did not contain the complete requested period")
    return days


def _public_contributions(username: str, now: datetime) -> dict:
    end = now.date()
    # This is GitHub's public profile fragment, not a REST API. Its from/to
    # query parameters can select a calendar year instead of the requested
    # rolling dates, so use the default fragment and preserve its actual range.
    raw, _ = _request(f"https://github.com/users/{username}/contributions", accept="text/html")
    try:
        html = raw.decode("utf-8")
    except UnicodeError:
        raise StatsError("Public GitHub calendar was not UTF-8") from None
    parser = _CalendarParser()
    parser.feed(html)
    try:
        observed = [date.fromisoformat(cell["data-date"]) for cell in parser.cells]
        start = min(observed)
        if max(observed) < end or not 364 <= (end - start).days <= 371:
            raise ValueError
    except (KeyError, ValueError, TypeError):
        raise StatsError("Public GitHub calendar did not contain a current annual window") from None
    return summarise_contributions(parse_public_calendar(html, start, end), end,
                                    source="github_public_profile")


def fetch_graphql_contributions(username: str, token: str, now: datetime | None = None) -> dict:
    """Explicit API-visible aggregate calendar for callers choosing that scope.

    This helper is intentionally not an automatic fallback in fetch_stats: a
    broad personal access token may see contribution counts absent from the
    public profile. Use it only when that visibility is intended. It never asks
    for repository identities. The default generator uses the anonymous public
    profile instead and has no need for a personal access token.
    """
    validate_username(username)
    moment = _utc(now)
    start = datetime.combine(moment.date() - timedelta(days=364), datetime.min.time(), timezone.utc)
    query = """query ReadmeOSCalendar($login: String!, $from: DateTime!, $to: DateTime!) {
      user(login: $login) {
        contributionsCollection(from: $from, to: $to) {
          contributionCalendar {
            totalContributions
            weeks { contributionDays { date contributionCount contributionLevel } }
          }
        }
      }
    }"""
    result = _json("https://api.github.com/graphql", token, {
        "query": query, "variables": {"login": username, "from": start.isoformat(),
                                       "to": moment.isoformat()}})
    if not isinstance(result, dict) or result.get("errors"):
        raise StatsError("GitHub GraphQL calendar request failed")
    try:
        calendar = result["data"]["user"]["contributionsCollection"]["contributionCalendar"]
        rows = [{"date": item["date"], "count": item["contributionCount"],
                 "level": LEVELS[item["contributionLevel"]]}
                for week in calendar["weeks"] for item in week["contributionDays"]
                if start.date().isoformat() <= item["date"] <= moment.date().isoformat()]
        result = summarise_contributions(rows, moment.date(), "github_graphql", "api_visible_aggregate")
        if len(result["days"]) != 365 or result["total"] != _count(calendar["totalContributions"]):
            raise StatsError("GitHub GraphQL calendar totals were inconsistent")
        return result
    except (KeyError, TypeError, ValueError):
        raise StatsError("GitHub returned an invalid GraphQL calendar") from None


def fetch_stats(username: str, token: str | None = None, now: datetime | None = None) -> dict:
    """Fetch public profile/repository stats and an anonymous public calendar.

    token may be the workflow's GITHUB_TOKEN and is used only for REST rate
    limits. It is never sent to github.com or written to a snapshot.
    """
    username = validate_username(username)
    moment = _utc(now)
    profile = _json(f"https://api.github.com/users/{username}", token)
    if not isinstance(profile, dict) or _text(profile.get("login")).casefold() != username.casefold():
        raise StatsError("GitHub returned a different or invalid user profile")
    followers = _count(profile.get("followers"), "follower count")
    following = _count(profile.get("following"), "following count")
    repositories = _public_repositories(username, token)
    warnings = []
    languages, coverage = _languages(username, repositories, token)
    if not coverage["complete"]:
        warnings.append("languages_unavailable:incomplete_fetch")
    try:
        contributions = _public_contributions(username, moment)
    except StatsError:
        contributions = empty_contributions()
        warnings.append("contributions_unavailable:public_calendar")
    # The complete paginated list, not a profile headline sampled earlier, is
    # the source of the repository total and star total.
    count = len(repositories)
    return {
        "schema_version": SCHEMA_VERSION, "username": username,
        "fetched_at": moment.isoformat().replace("+00:00", "Z"), "source": "github",
        "profile": {"name": _text(profile.get("name"), username), "bio": _text(profile.get("bio")),
                    "url": f"https://github.com/{username}", "avatar_url": _text(profile.get("avatar_url")),
                    "followers": followers, "following": following, "public_repos": count},
        "repositories": repositories,
        "totals": {"public_repos": count, "stars_received": sum(r["stars"] for r in repositories),
                   "followers": followers, "following": following},
        "totals_scope": "All public repositories owned by the user, including forks and archives",
        "languages": languages, "language_scope": LANGUAGE_SCOPE, "language_coverage": coverage,
        "contributions": contributions, "warnings": warnings,
    }


def _validate_snapshot(data: Any, username: str) -> dict:
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
        raise StatsError("Unsupported or invalid statistics snapshot")
    if _text(data.get("username")).casefold() != validate_username(username).casefold():
        raise StatsError("Statistics snapshot belongs to a different GitHub user")
    try:
        stamp = datetime.fromisoformat(data["fetched_at"].replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            raise ValueError
        for section in ("profile", "totals", "contributions"):
            if not isinstance(data[section], dict):
                raise TypeError
        for key in ("public_repos", "stars_received", "followers", "following"):
            _count(data["totals"][key], key)
        if not isinstance(data["repositories"], list) or not isinstance(data["languages"], list):
            raise TypeError
        for repo in data["repositories"]:
            if repo.get("private") or repo.get("visibility", "public") != "public":
                raise StatsError("A public statistics snapshot cannot contain private repositories")
            _count(repo["stars"])
            _count(repo["forks"])
            if not isinstance(repo["name"], str):
                raise TypeError
        for language in data["languages"]:
            _count(language["bytes"])
            percent = language["percent"]
            if isinstance(percent, bool) or not isinstance(percent, (int, float)) or not math.isfinite(percent) or not 0 <= percent <= 100:
                raise ValueError
        calendar = data["contributions"]
        if calendar.get("available") is True:
            summary = summarise_contributions(calendar["days"], stamp.date(), calendar.get("source", "snapshot"), calendar.get("scope", "public_profile"))
            for key in ("total", "from", "to", "current_streak", "longest_streak", "active_days"):
                if calendar[key] != summary[key]:
                    raise StatsError("Statistics snapshot contains inconsistent calendar totals")
        elif calendar.get("available") is False:
            if calendar.get("days") or any(calendar.get(key) is not None for key in ("total", "current_streak", "longest_streak", "active_days")):
                raise StatsError("Unavailable contribution data must use null counts")
        else:
            raise TypeError
        if not isinstance(data.get("warnings", []), list):
            raise TypeError
    except (KeyError, TypeError, ValueError, AttributeError):
        raise StatsError("Invalid statistics snapshot fields") from None
    # A save helper must never silently persist credentials supplied by a caller.
    def reject_secrets(value):
        if isinstance(value, dict):
            for key, child in value.items():
                if str(key).casefold() in {"token", "access_token", "github_token", "gh_token", "authorization"}:
                    raise StatsError("Credentials are not allowed in statistics snapshots")
                reject_secrets(child)
        elif isinstance(value, list):
            for child in value:
                reject_secrets(child)
    reject_secrets(data)
    return data


def load_snapshot(path: str | Path, username: str) -> dict:
    """Read and validate a last-known-good snapshot without changing its date."""
    try:
        source = Path(path)
        if source.stat().st_size > MAX_RESPONSE_BYTES:
            raise StatsError("Statistics snapshot exceeded the size limit")
        data = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        raise StatsError("Could not read the statistics snapshot") from None
    data = _validate_snapshot(data, username)
    data["source"] = "cache"
    return data


def save_snapshot(path: str | Path, stats: dict) -> None:
    """Atomically replace a validated snapshot; failure preserves the old file."""
    data = _validate_snapshot(stats, stats.get("username", ""))
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary: str | None = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=target.parent,
                                         prefix=f".{target.name}.", suffix=".tmp", delete=False) as stream:
            temporary = stream.name
            json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, target)
        temporary = None
    except (OSError, ValueError, TypeError):
        raise StatsError("Could not save the statistics snapshot") from None
    finally:
        if temporary is not None:
            try:
                os.unlink(temporary)
            except OSError:
                pass
