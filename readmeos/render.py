"""ReadmeOS: dependency-free, GitHub-safe Windows 98 inspired SVG rendering.

Every clickable target is an HTML anchor around an image in the README. The SVG
files contain no scripts, external resources, foreignObject or embedded links.
"""
from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta, timezone
from html import escape
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

DESKTOP = "#008080"
FACE = "#c0c0c0"
WHITE = "#ffffff"
BLACK = "#111111"
GREY = "#808080"
NAVY = "#000080"
LIGHT = "#dfdfdf"
FONT = "Tahoma, Verdana, Arial, sans-serif"
MONO = "'Courier New', monospace"


def esc(value: object) -> str:
    return escape(str(value), quote=True)


def safe_url(value: object) -> str:
    """Only browser navigation URLs; SVG never receives URLs at all."""
    value = str(value).strip()
    if any(ord(ch) < 32 for ch in value) or any(ch in value for ch in ('"', "<", ">", "\\")):
        raise ValueError("Links must be ordinary HTTPS, HTTP or mailto URLs.")
    parts = urlsplit(value)
    if parts.scheme in ("https", "http") and parts.netloc and not parts.username and not parts.password:
        return value
    if parts.scheme == "mailto" and parts.path and "@" in parts.path:
        return value
    raise ValueError("Links must use HTTPS, HTTP or mailto.")


def number(value: object) -> str:
    return f"{value:,}" if isinstance(value, int) and not isinstance(value, bool) else "--"


def text_width(value: str, size: int | float = 16) -> float:
    """Conservative fallback metrics for a portable system-font SVG."""
    widths = {" ": .31, "i": .25, "l": .25, "I": .29, "t": .34, "f": .33,
              "m": .85, "w": .79, "M": .87, "W": .95, ".": .3, ",": .3}
    return sum(widths.get(c, .60 if c.isupper() else .54) for c in value) * size


def fit(value: object, width: float, size: int = 16) -> str:
    value = str(value)
    if text_width(value, size) <= width:
        return value
    while value and text_width(value + "...", size) > width:
        value = value[:-1]
    return value.rstrip() + "..."


def wrap(value: object, width: float, size: int = 16, max_lines: int | None = None) -> list[str]:
    words = str(value).split()
    lines: list[str] = []
    line = ""
    for word in words:
        trial = f"{line} {word}".strip()
        if line and text_width(trial, size) > width:
            lines.append(line)
            line = word
        else:
            line = trial
    if line:
        lines.append(line)
    if max_lines and len(lines) > max_lines:
        lines = lines[:max_lines - 1] + [fit(" ".join(lines[max_lines - 1:]), width, size)]
    return [fit(line, width, size) for line in lines]


class SVG:
    def __init__(self, width: int, height: int, title: str, description: str = ""):
        self.width, self.height = width, height
        self.parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-labelledby="title desc">',
            f'<title id="title">{esc(title)}</title><desc id="desc">{esc(description or title)}</desc>',
            '<defs><linearGradient id="titlebar"><stop stop-color="#000080"/><stop offset="1" stop-color="#1084d0"/></linearGradient></defs>',
        ]

    def rect(self, x, y, w, h, fill, stroke=None, sw=1, extra=""):
        self.parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}"' +
                          (f' stroke="{stroke}" stroke-width="{sw}"' if stroke else "") +
                          f' shape-rendering="crispEdges" {extra}/>')

    def path(self, d, fill="none", stroke=None, sw=1, extra=""):
        self.parts.append(f'<path d="{d}" fill="{fill}"' + (f' stroke="{stroke}" stroke-width="{sw}"' if stroke else "") + f' {extra}/>')

    def line(self, x1, y1, x2, y2, color=GREY, width=1):
        self.path(f"M{x1} {y1}H{x2}" if y1 == y2 else f"M{x1} {y1}L{x2} {y2}", stroke=color, sw=width, extra='shape-rendering="crispEdges"')

    def text(self, x, y, value, size=16, fill=BLACK, bold=False, anchor="start", mono=False, extra=""):
        self.parts.append(f'<text x="{x}" y="{y}" fill="{fill}" font-family="{esc(MONO if mono else FONT)}" font-size="{size}" font-weight="{700 if bold else 400}" text-anchor="{anchor}" xml:space="preserve" {extra}>{esc(value)}</text>')

    def lines(self, x, y, values, size=16, fill=BLACK, leading=24, bold=False):
        for i, value in enumerate(values):
            self.text(x, y + i * leading, value, size, fill, bold)

    def bevel(self, x, y, w, h, fill=FACE, inset=False):
        self.rect(x, y, w, h, fill)
        a, b, c, d = (GREY, WHITE, BLACK, LIGHT) if inset else (WHITE, BLACK, LIGHT, GREY)
        self.path(f"M{x} {y+h-1}V{y}H{x+w-1}", stroke=a, extra='shape-rendering="crispEdges"')
        self.path(f"M{x} {y+h-1}H{x+w-1}V{y}", stroke=b, extra='shape-rendering="crispEdges"')
        self.path(f"M{x+1} {y+h-2}V{y+1}H{x+w-2}", stroke=c, extra='shape-rendering="crispEdges"')
        self.path(f"M{x+1} {y+h-2}H{x+w-2}V{y+1}", stroke=d, extra='shape-rendering="crispEdges"')

    def button(self, x, y, w, label, icon=None, selected=False, h=30):
        self.bevel(x, y, w, h, LIGHT if selected else FACE, selected)
        if icon:
            self.icon(icon, x+8, y+(h-20)//2, 20)
        self.text(x+(34 if icon else w/2), y+h/2+6, fit(label, w-(43 if icon else 18), 16), 16,
                  bold=selected, anchor="start" if icon else "middle")

    def window(self, x, y, w, h, title, icon="computer", menu=None, status=None):
        self.bevel(x, y, w, h)
        self.rect(x+3, y+3, w-6, 27, "url(#titlebar)")
        self.icon(icon, x+8, y+7, 18)
        self.text(x+33, y+23, fit(title, w-126, 16), 16, WHITE, True)
        for offset, kind in enumerate(("min", "max", "close")):
            xx = x+w-72+offset*22
            self.bevel(xx, y+7, 20, 18)
            if kind == "min":
                self.rect(xx+5, y+19, 9, 2, BLACK)
            elif kind == "max":
                self.rect(xx+5, y+11, 10, 9, "none", BLACK)
                self.rect(xx+5, y+11, 10, 2, BLACK)
            else:
                self.path(f"M{xx+6} {y+11}l8 8m0 -8l-8 8", stroke=BLACK, sw=2, extra='shape-rendering="crispEdges"')
        if menu:
            self.text(x+15, y+51, menu, 15)
            self.line(x+5, y+59, x+w-6, y+59, GREY)
            self.line(x+5, y+60, x+w-6, y+60, WHITE)
        if status:
            self.bevel(x+5, y+h-27, w-10, 22, inset=True)
            self.text(x+13, y+h-11, fit(status, w-30, 13), 13)

    def icon(self, name: str, x, y, size=32):
        # Original vector pixel art; coordinates deliberately snap to an 32px grid.
        self.parts.append(f'<g transform="translate({x} {y}) scale({size/32})" shape-rendering="crispEdges">')
        if name in ("computer", "monitor", "statistics"):
            self.rect(2, 1, 27, 23, BLACK)
            self.bevel(3, 2, 25, 21, LIGHT)
            self.rect(6, 5, 19, 14, "#082a41", BLACK)
            self.path("M8 16L12 12L15 15L19 8L23 10", stroke="#5affc4", sw=2)
            self.rect(13, 24, 7, 3, GREY)
            self.bevel(7, 27, 19, 4, FACE)
        elif name in ("folder", "projects", "research"):
            self.path("M1 7H13L17 11H29V29H1Z", "#b28700", BLACK)
            self.path("M2 8H12L16 12H28V27H2Z", "#fff3a3")
            self.path("M2 14H31L27 29H1Z", "#ffdf75", "#836618")
            self.path("M3 15H29", stroke="#fffbd4")
        elif name in ("memory", "code", "ipom"):
            for n in (5, 11, 17, 23):
                self.rect(n, 0, 2, 4, GREY); self.rect(n, 28, 2, 4, GREY)
                self.rect(0, n, 4, 2, GREY); self.rect(28, n, 4, 2, GREY)
            self.bevel(3, 3, 26, 26, "#007d69")
            self.rect(7, 7, 18, 18, "#073e42", BLACK)
            self.rect(10, 10, 5, 5, "#76ffd0"); self.rect(17, 17, 5, 5, "#76ffd0")
            self.path("M15 12H20V17M12 15V20H17", stroke="#76ffd0", sw=2)
        elif name in ("dna", "evogenesis"):
            self.path("M7 1C7 10 25 10 25 17S7 24 7 31M25 1C25 10 7 10 7 17S25 24 25 31", stroke="#112e8c", sw=3)
            for yy, xx, ww in [(3,9,14),(8,12,8),(13,10,12),(18,8,16),(23,11,10),(28,10,12)]:
                self.rect(xx, yy, ww//2, 2, "#38c7b5"); self.rect(xx+ww//2, yy, ww//2, 2, "#e4aa2b")
        elif name in ("eye", "stillwatch", "camera"):
            self.bevel(2, 7, 28, 20, "#78839a")
            self.rect(7, 4, 9, 3, "#383c4f")
            self.rect(5, 11, 5, 4, "#b7fff1")
            self.rect(13, 10, 13, 13, BLACK)
            self.rect(15, 12, 9, 9, "#007f9a"); self.rect(17, 14, 5, 5, "#b1f6ff")
            self.rect(27, 10, 2, 2, "#85ff58")
        elif name in ("sound", "vyach", "chat"):
            self.rect(1, 3, 27, 22, BLACK)
            self.bevel(2, 4, 25, 20, "#ffffcf")
            self.path("M6 24V30L13 24", "#ffffcf", BLACK)
            for xx, yy, hh in [(6,12,4),(10,9,10),(14,7,14),(18,10,8),(22,12,4)]:
                self.rect(xx, yy, 2, hh, "#1d4d98")
        elif name in ("disk", "defrag"):
            self.bevel(2, 2, 28, 28, "#e5decb")
            self.rect(6, 3, 18, 10, "#7692a7", BLACK)
            self.rect(18, 5, 4, 6, "#dce6e8")
            self.rect(6, 17, 20, 12, WHITE, GREY)
            for yy in (20,23,26):
                self.line(9, yy, 23, yy, "#99a0a4")
        elif name in ("mail", "email"):
            self.rect(1, 6, 30, 21, "#fffbdc", BLACK)
            self.path("M2 7L16 19L30 7M2 26L11 17M30 26L21 17", stroke="#9a8c60")
            self.line(2, 7, 30, 7, WHITE)
        elif name in ("network", "globe", "website", "linkedin", "orcid", "github"):
            self.rect(9, 1, 14, 13, BLACK); self.rect(11, 3, 10, 8, "#68d3da")
            self.rect(14, 14, 4, 4, GREY)
            self.path("M4 22V18H28V22M16 18V25", stroke=BLACK, sw=2)
            for xx in (0,12,24):
                self.bevel(xx, 23, 8, 8, "#cad9ef"); self.rect(xx+2, 25, 4, 3, "#000080")
        elif name in ("bin", "recycle"):
            self.path("M5 7H27L24 30H8Z", "#c3d0c9", BLACK)
            self.bevel(4, 4, 24, 4, LIGHT)
            for xx in (10,16,22):
                self.line(xx, 11, xx, 25, GREY)
            self.rect(12, 1, 8, 3, GREY)
        elif name == "star":
            self.path("M16 1L20 11H31L22 18L26 30L16 23L6 30L10 18L1 11H12Z", "#ffe76b", "#8b7000")
        elif name in ("logo", "start"):
            for xx, yy, col in [(1,2,"#143a91"),(17,5,"#006f67"),(1,18,"#00a9a1"),(17,21,"#f0ca5a")]:
                self.rect(xx, yy, 13, 10, BLACK)
                self.rect(xx+1, yy+1, 11, 8, col)
                self.rect(xx+2, yy+2, 8, 1, "#ffffff", extra='opacity=".55"')
        elif name in ("tools", "stack", "settings"):
            self.bevel(2, 2, 28, 28, LIGHT)
            for yy in (8,16,24):
                self.line(6, yy, 26, yy, GREY, 2)
            for xx, yy in [(11,5),(20,13),(8,21)]:
                self.bevel(xx, yy, 5, 7, FACE)
        else:
            self.bevel(4, 1, 24, 30, WHITE)
            self.text(16, 23, "i", 25, NAVY, True, "middle")
        self.parts.append("</g>")

    def finish(self) -> str:
        return "\n".join(self.parts) + "\n</svg>\n"


def timestamp(stats: dict) -> str:
    value = stats.get("fetched_at")
    if not value:
        return "Waiting for the first sync"
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return dt.strftime("%d %b %Y")
    except (TypeError, ValueError):
        return "Saved snapshot"


def sync_label(stats: dict) -> str:
    if stats.get("stale"):
        return "Snapshot: " + timestamp(stats) + " - refresh unavailable"
    if not stats.get("fetched_at"):
        return "Statistics not available yet"
    return "Snapshot: " + timestamp(stats)


def hero(config: dict, mobile=False) -> str:
    w, h = (440, 444) if mobile else (960, 398)
    c = SVG(w, h, f"ReadmeOS 98 - {config['name']}", config.get("role", ""))
    c.rect(0, 0, w, h, DESKTOP)
    if not mobile:
        for yy, ico, label in [(28,"computer","My Computer"),(124,"folder","Research"),(221,"bin","Recycle Bin")]:
            c.icon(ico, 45, yy, 42)
            c.text(67, yy+62, label, 13, "#004c4c", anchor="middle", bold=True)
            c.text(66, yy+61, label, 13, WHITE, anchor="middle")
        x,y,ww,hh = 144,24,788,315
    else:
        x,y,ww,hh = 12,16,416,372
    c.window(x,y,ww,hh,"System Properties","computer")
    c.button(x+15, y+43, 92, "General", selected=True, h=30)
    c.button(x+107, y+45, 98, "Research", h=28)
    c.button(x+205, y+45, 78, "About", h=28)
    c.line(x+14, y+74, x+ww-16, y+74, WHITE)
    if mobile:
        c.icon("computer", x+24,y+95,66)
        c.text(x+108,y+122,"ReadmeOS",34,NAVY,True)
        c.text(x+109,y+145,"98 / RESEARCH EDITION",13,"#444444")
        c.text(x+24,y+186,fit(config["name"],ww-48,28),28,BLACK,True)
        role_lines=wrap(config.get("role",""),ww-48,16,2)
        c.lines(x+25,y+213,role_lines,16,leading=23)
        bio=" ".join(config.get("bio",[])) if isinstance(config.get("bio"),list) else config.get("bio","")
        c.lines(x+25,y+270,wrap(bio,ww-50,15,3),15,"#393939",22)
        c.bevel(x+17,y+326,ww-34,28,WHITE,True)
        c.rect(x+29,y+337,8,8,"#00843d")
        c.text(x+45,y+345,fit(config.get("status","Available for research & engineering"),ww-77,13),13)
    else:
        c.icon("computer", x+31,y+104,95)
        c.text(x+155,y+117,"ReadmeOS",40,NAVY,True)
        c.text(x+382,y+117,"98",40,"#55757c",True)
        c.text(x+156,y+141,"RESEARCH EDITION",13,"#444444",extra='letter-spacing="2"')
        c.line(x+156,y+154,x+ww-27,y+154,GREY)
        c.text(x+155,y+189,fit(config["name"],ww-184,29),29,BLACK,True)
        c.text(x+156,y+216,fit(config.get("role",""),ww-184,18),18)
        bio=" ".join(config.get("bio",[])) if isinstance(config.get("bio"),list) else config.get("bio","")
        c.lines(x+156,y+244,wrap(bio,ww-185,15,2),15,"#393939",21)
        c.bevel(x+17,y+280,ww-34,24,WHITE,True)
        c.rect(x+29,y+288,8,8,"#00843d")
        c.text(x+45,y+297,fit(config.get("status","Available for research & engineering"),ww-230,13),13)
        c.text(x+ww-29,y+297,"USER: "+config["username"],12,"#555555",anchor="end",mono=True)
    # A faithful desktop taskbar, without pretending the image has working menus.
    c.bevel(0,h-39,w,39)
    c.button(5,h-34,91,"Start","logo",h=29)
    c.line(103,h-32,103,h-8,GREY)
    c.button(111,h-34,208 if mobile else 260,"ReadmeOS 98","computer",True,h=29)
    c.bevel(w-104,h-33,98,27,inset=True)
    c.icon("network",w-98,h-29,19)
    c.text(w-35,h-14,"v1.0",14,anchor="middle")
    return c.finish()


def nav_button(label: str, icon: str, width=174) -> str:
    c=SVG(width,42,label)
    c.button(1,1,width-2,label,icon,h=39)
    return c.finish()


def section_banner(title: str, icon: str, description: str, mobile=False) -> str:
    w,h=(440,106) if mobile else (960,100)
    c=SVG(w,h,title,description);c.rect(0,0,w,h,DESKTOP)
    c.window(12,10,w-24,h-20,title,icon)
    c.text(28,74,fit(description,w-56,15),15)
    return c.finish()


def project_card(project: dict, index: int, mobile=False) -> str:
    w,h=(440,234) if mobile else (960,160)
    c=SVG(w,h,project["name"],project.get("description",""));c.rect(0,0,w,h,DESKTOP)
    x,y,ww,hh=12,8,w-24,h-16
    c.window(x,y,ww,hh,f'{project["name"]} - Project Properties',project.get("icon","folder"))
    c.bevel(x+12,y+42,ww-24,hh-54,WHITE,True)
    if mobile:
        c.icon(project.get("icon","folder"),x+28,y+61,40)
        c.text(x+84,y+78,fit(project["name"],ww-111,23),23,NAVY,True)
        c.text(x+84,y+101,fit(project.get("subtitle",""),ww-111,13),13,"#555555")
        c.lines(x+28,y+134,wrap(project.get("description",""),ww-56,16,2),16,leading=22)
        c.text(x+28,y+195,fit(" / ".join(project.get("tags",[])),ww-122,12),12,"#4d5258",mono=True)
        c.text(x+ww-27,y+195,"Open >",14,NAVY,True,anchor="end")
    else:
        c.icon(project.get("icon","folder"),x+29,y+61,48)
        c.text(x+98,y+76,fit(project["name"],230,24),24,NAVY,True)
        c.lines(x+99,y+100,wrap(project.get("subtitle",""),240,13,2),13,"#555555",17)
        c.line(x+354,y+56,x+354,y+hh-26,"#d4d4d4")
        c.lines(x+377,y+75,wrap(project.get("description",""),ww-489,16,2),16,leading=23)
        c.text(x+377,y+121,fit(" / ".join(project.get("tags",[])),ww-500,12),12,"#4d5258",mono=True)
        c.button(x+ww-91,y+68,65,"Open",h=29)
    return c.finish()


def draw_graph(c: SVG, x, y, w, h, days: list[dict], available: bool):
    c.bevel(x,y,w,h,"#07130d",True)
    for xx in range(int(x+2),int(x+w-2),24):
        c.line(xx,y+2,xx,y+h-3,"#15482a")
    for yy in range(int(y+2),int(y+h-2),24):
        c.line(x+2,yy,x+w-3,yy,"#15482a")
    if not available or not days:
        c.text(x+w/2,y+h/2-4,"No activity snapshot",17,"#9dc9ad",anchor="middle",mono=True)
        c.text(x+w/2,y+h/2+21,"Run the profile update",13,"#7caa8b",anchor="middle",mono=True)
        return
    items=days[-90:]
    counts=[max(0,int(d.get("count",0))) for d in items]
    high=max(counts) or 1
    points=[(x+7+i*(w-14)/max(1,len(items)-1),y+h-9-n*(h-23)/high) for i,n in enumerate(counts)]
    d="M"+" L".join(f"{xx:.2f} {yy:.2f}" for xx,yy in points)
    c.path(d+f"L{x+w-7} {y+h-8}L{x+7} {y+h-8}Z","#11a64a",extra='opacity=".16"')
    c.path(d,stroke="#3cff73",sw=2)
    c.text(x+10,y+18,"PEAK "+str(max(counts)),11,"#83c994",mono=True)


def monitor(stats: dict, mobile=False) -> str:
    w,h=(440,594) if mobile else (960,408)
    c=SVG(w,h,"System Monitor", "Real GitHub activity. "+sync_label(stats));c.rect(0,0,w,h,DESKTOP)
    c.window(12,10,w-24,h-20,"System Monitor","monitor",menu="File    Options    View    Help",status=sync_label(stats)+"   |   github.com/"+stats["username"])
    con=stats.get("contributions",{});tot=stats.get("totals",{})
    metrics=[("Contributions",con.get("total")),("Public repositories",tot.get("public_repos")),("Stars received",tot.get("stars_received")),("Followers",tot.get("followers"))]
    c.button(28,81,117,"Performance",selected=True,h=29)
    c.button(145,83,100,"Activity",h=27)
    if mobile:
        for i,(label,value) in enumerate(metrics):
            xx=28+(i%2)*194; yy=128+(i//2)*83
            c.bevel(xx,yy,190,74,"#07130d",True)
            c.text(xx+12,yy+34,number(value),29,"#49ff7a",mono=True,bold=True)
            c.text(xx+12,yy+59,label,13,"#c6d2c8")
        c.text(28,316,"Daily contributions / last 90 days",14)
        draw_graph(c,28,328,384,139,con.get("days",[]),con.get("available",False))
        c.text(28,495,"Current streak",14)
        c.text(411,495,number(con.get("current_streak"))+" days",14,NAVY,True,anchor="end")
        c.text(28,520,"Longest in this period",14)
        c.text(411,520,number(con.get("longest_streak"))+" days",14,NAVY,True,anchor="end")
        c.text(28,544,"Activity includes GitHub contribution types.",12,"#555555")
    else:
        c.text(29,136,"Daily contributions / last 90 days",15)
        draw_graph(c,28,148,510,167,con.get("days",[]),con.get("available",False))
        for i,(label,value) in enumerate(metrics):
            xx=557+(i%2)*188; yy=124+(i//2)*96
            c.bevel(xx,yy,175,86,"#07130d",True)
            c.text(xx+13,yy+39,number(value),32,"#49ff7a",mono=True,bold=True)
            c.text(xx+13,yy+66,label,13,"#c6d2c8")
        c.text(29,342,"CURRENT STREAK",12,"#494949",mono=True)
        c.text(170,343,number(con.get("current_streak"))+" days",16,NAVY,True)
        c.text(303,342,"PERIOD BEST",12,"#494949",mono=True)
        c.text(412,343,number(con.get("longest_streak"))+" days",16,NAVY,True)
        c.text(557,342,"GitHub contributions, not only commits.",12,"#555555")
    return c.finish()


def calendar(stats: dict, mobile=False) -> str:
    w,h=(440,484) if mobile else (960,356)
    con=stats.get("contributions",{})
    c=SVG(w,h,"Disk Defragmenter - contribution calendar", "Each block is one actual day of GitHub activity.")
    c.rect(0,0,w,h,DESKTOP)
    c.window(12,10,w-24,h-20,"Disk Defragmenter","disk",menu="File    View    Help",status=f'{number(con.get("active_days"))} active days   |   '+sync_label(stats))
    c.text(29,98,"Optimising drive C:\\Contributions",15)
    colours=["#e4e5e1","#b8dce6","#67b6ce","#2186aa","#064b81"]
    raw=con.get("days",[])
    days={date.fromisoformat(d["date"]):d for d in raw} if con.get("available") else {}
    if not days:
        c.bevel(28,114,w-56,h-190,WHITE,True)
        c.text(w/2,h/2,"Calendar not available yet",18,NAVY,anchor="middle")
        c.text(w/2,h/2+28,"Your first sync will fill these blocks.",14,"#555555",anchor="middle")
    else:
        first,last=min(days),max(days)
        start=first-timedelta(days=(first.weekday()+1)%7)
        cols=((last-start).days//7)+1
        if mobile:
            # Two six-month strips preserve legible day squares on narrow phones.
            per=(cols+1)//2
            chunks=[(0,min(per,cols)),(per,cols)]
            cell,gap,left=10,2,66
            for chunk,(ca,cb) in enumerate(chunks):
                yy=152+chunk*142
                c.bevel(28,yy-30,384,126,WHITE,True)
                _calendar_cells(c,days,start,ca,cb,left,yy,cell,gap,colours)
        else:
            cell,gap,left=(12,3,80) if cols>53 else (13,3,80)
            c.bevel(28,113,904,186,WHITE,True)
            _calendar_cells(c,days,start,0,cols,left,145,cell,gap,colours)
        by=418 if mobile else 281
        c.text(29 if mobile else 42,by,"Less",12,"#444444")
        sx=66 if mobile else 80
        for i,col in enumerate(colours):
            c.rect(sx+i*17,by-11,12,12,col,"#b5b6b0")
        c.text(sx+94,by,"More",12,"#444444")
        c.text(w-30,by,(f'{first:%d %b %Y} - {last:%d %b %Y}' if not mobile else "1 block = 1 day"),12,"#444444",anchor="end")
        if mobile:
            c.text(29,439,f'{first:%d %b %Y} - {last:%d %b %Y}',12,"#555555")
    return c.finish()


def _calendar_cells(c, days, start, col_start, col_end, left, top, cell, gap, colours):
    last_month=None
    for ci in range(col_start,col_end):
        monday=start+timedelta(days=ci*7+1)
        if monday.month != last_month:
            # A partial first/last month may span just one column. Omit its
            # label rather than collide with the next month or frame edge.
            end=ci+1
            while end<col_end and (start+timedelta(days=end*7+1)).month==monday.month:
                end+=1
            if (end-ci)*(cell+gap)>=text_width(monday.strftime("%b"),11)+5:
                c.text(left+(ci-col_start)*(cell+gap),top-10,monday.strftime("%b"),11,"#555555")
            last_month=monday.month
        for ri in range(7):
            day=start+timedelta(days=ci*7+ri)
            if day not in days:
                continue
            d=days[day]
            level=min(4,max(0,int(d.get("level",0))))
            xx=left+(ci-col_start)*(cell+gap); yy=top+ri*(cell+gap)
            c.parts.append(f'<g><title>{day.isoformat()}: {int(d.get("count",0))} contributions</title>')
            c.rect(xx,yy,cell,cell,colours[level],"#b5b6b0" if not level else "#376e83",sw=.5)
            c.line(xx+1,yy+1,xx+cell-2,yy+1,"#ffffff",.5)
            c.parts.append("</g>")
    for row,label in ((1,"Mon"),(3,"Wed"),(5,"Fri")):
        c.text(left-10,top+row*(cell+gap)+cell-1,label,11,"#555555",anchor="end")


def language_data(stats: dict) -> tuple[str,list[tuple[str,float,str]],str]:
    languages=stats.get("languages",[])
    if languages:
        rows=[(x["name"],float(x["percent"]),f'{float(x["percent"]):.1f}%') for x in languages]
        coverage=stats.get("language_coverage",{})
        suffix="Measured code bytes / owned, non-fork repos"
        if coverage and not coverage.get("complete",True):
            suffix="Partial language coverage / measured code bytes"
        return "Code by language",rows[:5],suffix
    counts=Counter(r.get("language") for r in stats.get("repositories",[]) if r.get("language") and not r.get("fork") and not r.get("archived"))
    total=sum(counts.values())
    rows=[(name,n/total*100,f'{n} repo'+("s" if n!=1 else "")) for name,n in counts.most_common(5)] if total else []
    return "Projects by main language",rows,"Owned, non-fork repos with a detected language"


def components(config: dict, stats: dict, mobile=False) -> str:
    groups=config.get("stack",[])
    w,h=(440,660) if mobile else (960,386)
    title,rows,note=language_data(stats)
    c=SVG(w,h,"Installed Components", "Development tools and GitHub language statistics.");c.rect(0,0,w,h,DESKTOP)
    c.window(12,10,w-24,h-20,"Installed Components","tools",menu="File    View    Help",status="No reboot required. Usually.")
    c.bevel(28,82,384 if mobile else 425,252,WHITE,True)
    c.text(42,107,"Development tools",17,NAVY,True)
    yy=138
    for group in groups[:4]:
        c.icon("folder",42,yy-15,19)
        c.text(70,yy,fit(group["name"],330,14),14,BLACK,True)
        items=group.get("items",[])
        c.text(70,yy+22,fit(" / ".join(items),317 if mobile else 355,13),13,"#555555")
        yy+=51
    xx,yy,ww=(28,352,384) if mobile else (474,82,458)
    c.bevel(xx,yy,ww,246,WHITE,True)
    c.text(xx+14,yy+25,fit(title,ww-28,17),17,NAVY,True)
    if rows:
        palette=["#000080","#008080","#3070a8","#7c679b","#9b791c"]
        for i,(name,pct,label) in enumerate(rows):
            sy=yy+51+i*33
            c.text(xx+14,sy,fit(name,108,13),13)
            c.bevel(xx+122,sy-12,ww-215,14,"#e7e7e7",True)
            c.rect(xx+124,sy-10,max(1,round((ww-219)*pct/100)),10,palette[i])
            c.text(xx+ww-14,sy,label,12,"#444444",anchor="end",mono=True)
        c.lines(xx+14,yy+223,wrap(note,ww-28,11,2),11,"#555555",14)
    else:
        c.lines(xx+14,yy+70,["Language data will appear", "after the first successful sync."],15,"#555555",24)
    return c.finish()


def footer(config: dict, mobile=False) -> str:
    w,h=(440,94) if mobile else (960,78)
    c=SVG(w,h,"ReadmeOS - Ready", "Made with ReadmeOS. Windows 98 style; modern projects.")
    c.rect(0,0,w,h,DESKTOP)
    c.bevel(12,12,w-24,h-24)
    c.icon("logo",28,26,27)
    c.text(67,44,"ReadmeOS 98",17,NAVY,True)
    if mobile:
        c.text(29,67,"It is now safe to star this profile.",12,"#444444")
        c.text(w-28,43,"READY",12,"#087044",True,anchor="end",mono=True)
    else:
        c.text(247,44,"It is now safe to star this profile.",14,"#444444")
        c.text(w-29,44,"ALL SYSTEMS NOMINAL",12,"#087044",True,anchor="end",mono=True)
    return c.finish()


def picture(name: str, alt: str, href: str | None = None) -> str:
    body=(f'<picture>\n  <source media="(max-width: 600px)" srcset="assets/{name}-mobile.svg">\n'
          f'  <img src="assets/{name}.svg" width="100%" alt="{esc(alt)}">\n</picture>')
    if href:
        body=f'<a href="{esc(safe_url(href))}">\n{body}\n</a>'
    return body


def accessible_details(config: dict, stats: dict) -> str:
    lines=['<details>', '<summary>Text version, links &amp; statistics</summary>', '',
           f'### {esc(config["name"])}', '', esc(config.get('role','')), '']
    bio=config.get("bio",[])
    lines.append(esc(" ".join(bio) if isinstance(bio,list) else str(bio)))
    lines += ['', '#### Projects', '']
    for p in config.get("projects",[]):
        lines.append(f'- <a href="{esc(safe_url(p["url"]))}">{esc(p["name"])}</a> — {esc(p.get("description",""))}')
    lines += ['', '#### Contact', '']
    for link in config.get("links",[]):
        lines.append(f'- <a href="{esc(safe_url(link["url"]))}">{esc(link["label"])}</a>')
    lines += ['', '#### Statistics', '', '| Metric | Value |', '| --- | ---: |']
    con=stats.get("contributions",{});tot=stats.get("totals",{})
    for label,value in [('Public repositories',tot.get('public_repos')),('Stars received',tot.get('stars_received')),('Followers',tot.get('followers')),('GitHub contributions',con.get('total')),('Active days',con.get('active_days')),('Current streak',con.get('current_streak')),('Longest streak in the displayed period',con.get('longest_streak'))]:
        lines.append(f'| {label} | {number(value)} |')
    lines += ['', sync_label(stats)+'.', '']
    if con.get('available'):
        lines.append(f'Contribution window: {con.get("from")} to {con.get("to")}. These are the contribution counts visible on the public GitHub profile; they are not a count of commits alone. Counts can include private activity the account owner has chosen to show in aggregate.')
    lines += ['', 'Repository and star totals cover public owned repositories. Language statistics exclude forks and archived repositories. A language share measures code volume, not proficiency. If byte totals are unavailable, the card explicitly counts repositories by their main language instead.', '', '</details>']
    return '\n'.join(lines)


def readme(config: dict, stats: dict) -> str:
    chunks=['<!-- Generated by ReadmeOS. Edit profile.json, then run python -m readmeos build. -->',
            picture('desktop',f'{config["name"]} — {config.get("role","")}. ReadmeOS 98 Research Edition.'),
            '<p align="center">\n'+ '\n'.join(
                f'<a href="#user-content-{anchor}"><img src="assets/nav-{anchor}.svg" width="160" alt="{label}"></a>'
                for anchor,label in [('projects','Projects'),('statistics','Statistics'),('connect','Connect')])+'\n</p>',
            '## Projects',
            picture('explorer','Research Explorer — click any project card to open it.')]
    for i,p in enumerate(config.get('projects',[])):
        chunks.append(picture(f'project-{i+1:02}',p['name']+' — '+p.get('description',''),p['url']))
    chunks += ['## Statistics',picture('monitor','System Monitor — real GitHub activity; '+sync_label(stats)),
               picture('defrag','Disk Defragmenter — actual daily contribution history; each block is one day.'),
               picture('components','Installed development tools and scoped GitHub language statistics.'),
               '## Connect',picture('network','Network Neighbourhood — links to my work and contact details.')]
    chunks.append('<p align="center">\n'+'\n'.join(f'<a href="{esc(safe_url(link["url"]))}"><img src="assets/contact-{i+1:02}.svg" width="160" alt="{esc(link["label"])}"></a>' for i,link in enumerate(config.get('links',[])))+'\n</p>')
    chunks += [accessible_details(config,stats),picture('footer','ReadmeOS 98. It is now safe to star this profile.'),
               '<p align="center"><sub>Built with <a href="https://github.com/mikhailbovt/mikhailbovt/blob/main/docs/READMEOS.md">ReadmeOS</a> · Windows 98 nostalgia, actual GitHub data.</sub></p>']
    return '\n\n'.join(chunks)+'\n'


def preview_html(config: dict, stats: dict, readme_text: str) -> str:
    # This preview uses the very same <picture>/<a> assets as README, not an
    # unrelated interactive website that cannot be embedded in a GitHub profile.
    body=readme_text
    body=re.sub(r'^## (.+)$',lambda m:f'<h2 id="user-content-{m[1].lower()}">{esc(m[1])}</h2>',body,flags=re.M)
    # Keep the preview accessible without relying on a Markdown JS dependency.
    begin=body.index('<details>');end=body.index('</details>')+len('</details>')
    details='<details><summary>Text version, links &amp; statistics</summary><pre>'+esc(body[begin:end])+'</pre></details>'
    body=body[:begin]+details+body[end:]
    return f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>ReadmeOS — {esc(config['name'])}</title>
<style>
:root{{color-scheme:light dark;--page:#f6f8fa;--panel:#fff;--ink:#1f2328;--line:#d1d9e0;--muted:#59636e}}
@media(prefers-color-scheme:dark){{:root{{--page:#0d1117;--panel:#0d1117;--ink:#f0f6fc;--line:#30363d;--muted:#9198a1}}}}
*{{box-sizing:border-box}}body{{margin:0;padding:32px 16px;background:var(--page);color:var(--ink);font:16px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Arial,sans-serif}}
.frame{{max-width:960px;margin:auto;border:1px solid var(--line);border-radius:6px;background:var(--panel);padding:28px}}
.file{{font:12px/1.5 monospace;color:var(--muted);margin:0 0 20px}}img{{max-width:100%;height:auto;vertical-align:middle}}picture{{display:block;margin:0 0 12px}}
h2{{font-size:23px;line-height:1.3;padding-bottom:8px;border-bottom:1px solid var(--line);margin:30px 0 16px}}a{{color:#0969da;text-decoration:none}}a:focus-visible{{outline:3px solid #0969da;outline-offset:3px}}
p[align]{{margin:16px 0;line-height:3.25}}p[align] img{{margin:3px}}sub{{font-size:12px}}details{{margin:22px 0;color:var(--muted)}}summary{{cursor:pointer}}pre{{white-space:pre-wrap;overflow-wrap:anywhere;font-size:13px}}
@media(max-width:600px){{body{{padding:8px}}.frame{{padding:14px 8px}}p[align] img{{width:142px}}}}
</style></head><body><main class="frame"><p class="file">{esc(config['username'])} / README.md</p>{body}</main></body></html>'''


def render_profile(config: dict, stats: dict, output: Path) -> list[Path]:
    """Write deterministic SVG assets, GitHub README and faithful local preview."""
    output=Path(output);assets=output/'assets';assets.mkdir(parents=True,exist_ok=True)
    made: list[Path]=[]
    def save(name,content):
        p=output/name
        # Replace atomically so readers never see half an SVG.
        tmp=p.with_suffix(p.suffix+'.tmp');tmp.write_text(content,encoding='utf-8');tmp.replace(p)
        made.append(p)
    for mobile in (False,True):
        suffix='-mobile' if mobile else ''
        images={
            'desktop':hero(config,mobile),
            'explorer':section_banner('Research Explorer','folder',f'C:\\Users\\{config["username"]}\\Projects    /    '+str(len(config.get('projects',[])))+' objects',mobile),
            'monitor':monitor(stats,mobile),
            'defrag':calendar(stats,mobile),
            'components':components(config,stats,mobile),
            'network':section_banner('Network Neighbourhood','network','Find me on the network. Select a destination below.',mobile),
            'footer':footer(config,mobile),
        }
        for i,p in enumerate(config.get('projects',[])):
            safe_url(p['url'])
            images[f'project-{i+1:02}']=project_card(p,i,mobile)
        for name,content in images.items():
            save(f'assets/{name}{suffix}.svg',content)
    for anchor,label,icon in [('projects','Projects','folder'),('statistics','Statistics','monitor'),('connect','Connect','network')]:
        save(f'assets/nav-{anchor}.svg',nav_button(label,icon))
    for i,link in enumerate(config.get('links',[])):
        safe_url(link['url'])
        save(f'assets/contact-{i+1:02}.svg',nav_button(link['label'],link.get('icon','network')))
    text=readme(config,stats)
    save('README.md',text)
    save('preview.html',preview_html(config,stats,text))
    # Remove only old assets owned by ReadmeOS; never touch unrelated files.
    names={p.name for p in made if p.parent==assets}
    for old in assets.glob('*.svg'):
        if old.name not in names and re.fullmatch(r'(project|contact)-\d{2}(-mobile)?\.svg',old.name):
            old.unlink()
    return made
