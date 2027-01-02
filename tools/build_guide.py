#!/usr/bin/env python3
"""Builds the "User Guide" section of the main page from the app's own in-app guide.

The guide is taken from a checkout of the app's repository, in the Google Play edition and in
English, exactly as the app puts it together (tools/kotlin_subset.py runs the guide's code):

    app/src/main/.../ui/guide/GuideContent.kt      chapters, topics, tips and links
    app/src/play/.../ui/guide/ModuleGuide.kt       the Play edition's own topic
    app/src/{main,play}/res/values/*.xml           the text
    app/build.gradle.kts                           what the Play edition has ON or OFF

It then rewrites the block between "<!-- guide:begin -->" and "<!-- guide:end -->" in index.html.
Never edit that block by hand: change the guide in the app and run this again.

    python3 tools/build_guide.py --app <checkout of the app's repository>
    python3 tools/build_guide.py --app <checkout> --check    only tell whether the page is current

The run stops, and leaves the page alone, when the guide uses something this script does not know,
when a text is missing or has an unfilled placeholder, or when text of another edition got in.
Only Python's standard library is needed.
"""
from __future__ import annotations

import argparse
import html
import re
import sys
import xml.etree.ElementTree as ElementTree
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from kotlin_subset import Evaluator, KotlinError, Native, SourceTree  # noqa: E402

SITE = Path(__file__).resolve().parent.parent
BEGIN, END = "<!-- guide:begin -->", "<!-- guide:end -->"
HOME = "https://hex-one-themer.com/"
GUIDE_PACKAGE = "com.hexnext.themer.ui.guide"


class GuideError(Exception):
    """The guide cannot be built as it is."""


# ------------------------------------------------------------------------------------ app strings

ESCAPE = re.compile(r"\\(u[0-9a-fA-F]{4}|.)", re.S)


def android_text(raw: str) -> str:
    """The text Android shows for the raw content of a string resource."""
    out, quoted, i = [], False, 0
    while i < len(raw):
        c = raw[i]
        if c == "\\" and (match := ESCAPE.match(raw, i)):
            code = match.group(1)
            out.append(chr(int(code[1:], 16)) if len(code) == 5 else {"n": "\n", "t": "\t"}.get(code, code))
            i = match.end()
            continue
        if c == '"':
            quoted = not quoted
        elif c.isspace() and c != "\u00a0" and not quoted:
            if not (out and out[-1] == " " and raw[i - 1].isspace()):
                out.append(" ")
        else:
            out.append(c)
        i += 1
    return "".join(out).strip(" ")


def read_strings(folder: Path) -> tuple[dict[str, str], dict[str, dict[str, str]]]:
    strings, plurals = {}, {}
    for path in sorted(folder.glob("*.xml")):
        for node in ElementTree.parse(path).getroot():
            name = node.get("name", "").replace(".", "_")
            if node.tag == "string":
                strings[name] = android_text("".join(node.itertext()))
            elif node.tag == "plurals":
                plurals[name] = {item.get("quantity"): android_text("".join(item.itertext())) for item in node}
    return strings, plurals


PLACEHOLDER = re.compile(r"%(?:(\d+)\$)?([sd%])")


def java_format(name: str, text: str, args: tuple) -> str:
    following = iter(range(len(args)))

    def fill(match):
        if match.group(2) == "%":
            return "%"
        index = int(match.group(1)) - 1 if match.group(1) else next(following, len(args))
        if index >= len(args):
            raise GuideError(f"{name} needs more than {len(args)} values")
        return str(args[index])

    unknown = PLACEHOLDER.sub("", text)
    if "%" in unknown:
        raise GuideError(f"{name} has a placeholder this script does not know: {text!r}")
    return PLACEHOLDER.sub(fill, text)


class Ids(dict):
    """`R.string` or `R.plurals`: every name of the app's resources, as itself."""

    def __init__(self, known):
        super().__init__({name: name for name in known})


def play_switches(gradle: Path) -> dict[str, bool | str]:
    """`BuildConfig` of a released Play edition: its name and the ON and OFF switches of the build file."""
    text = gradle.read_text(encoding="utf-8")
    start = text.find('create("play") {')
    if start < 0:
        raise GuideError(f"{gradle} has no Play edition")
    block, depth = text[start:], 0
    for match in re.finditer(r"[{}]", block):
        depth += 1 if match.group() == "{" else -1
        if depth == 0:
            block = block[:match.end()]
            break
    found = re.findall(r'^\s*buildConfigField\("boolean", "(\w+)", "(true|false)"\)', block, re.M)
    return {"FLAVOR": "play", "DEBUG": False, **{name: value == "true" for name, value in found}}


def join_names(names: list[str]) -> str:
    """What Android's ListFormatter writes in English."""
    if len(names) < 3:
        return " and ".join(names)
    return ", ".join(names[:-1]) + ", and " + names[-1]


# -------------------------------------------------------------------------------------- the guide

def read_guide(app: Path) -> list:
    """The chapters of the in-app guide of the Play edition, in English."""
    android = app / "android" if (app / "android").is_dir() else app
    source = android / "app/src"
    shared = [p for p in sorted((android / "shared").glob("*/src/main/java")) if p.is_dir()]
    engine = [p for p in (android / "engine/src/main/kotlin", android / "engine/src/main/java") if p.is_dir()]
    for needed in (source / "play/java", source / "main/java", source / "main/res/values"):
        if not needed.is_dir():
            raise GuideError(f"{needed} is missing: --app must be a checkout of the app's repository")
    strings, plurals = read_strings(source / "main/res/values")
    play_strings, play_plurals = read_strings(source / "play/res/values")
    strings.update(play_strings)
    plurals.update(play_plurals)

    def get_string(name, *args):
        return java_format(name, strings[name], args) if args else strings[name]

    def get_quantity(name, count, *args):
        forms = plurals[name]
        return java_format(name, forms["one" if count == 1 and "one" in forms else "other"], args)

    locale = Native("Locale", {"language": "en"})
    resources = Native("Resources", {
        "getString": get_string,
        "getText": get_string,
        "getQuantityString": get_quantity,
        "configuration": Native("Configuration", {"locales": [locale]}),
    })
    natives = {
        "R": Native("R", {"string": Native("R.string", Ids(strings)), "plurals": Native("R.plurals", Ids(plurals))}),
        "BuildConfig": Native("BuildConfig", play_switches(android / "app/build.gradle.kts")),
        "ListFormatter": Native("ListFormatter", {
            "getInstance": lambda *_: Native("ListFormatter", {"format": join_names}),
        }),
        "Locale": Native("Locale", {"US": locale, "ENGLISH": locale, "ROOT": locale, "getDefault": lambda: locale}),
    }
    evaluator = Evaluator(SourceTree([source / "play/java", source / "main/java", *shared, *engine], android), natives)
    chapters = evaluator.call(GUIDE_PACKAGE, "GuideContent", "chapters", resources)
    check_guide(chapters, other_editions(source, strings))
    return chapters


def other_editions(source: Path, strings: dict[str, str]) -> set[str]:
    """Texts of the app's other editions that the Play edition does not have."""
    found = set()
    for folder in source.glob("*/res/values"):
        if folder.parents[1].name not in ("main", "play"):
            found |= {text for text in read_strings(folder)[0].values() if len(text) > 24}
    return found - set(strings.values())


def check_guide(chapters: list, foreign: set[str]) -> None:
    if not chapters:
        raise GuideError("the guide has no chapters")
    for chapter in chapters:
        if not chapter["topics"]:
            raise GuideError(f"the chapter {chapter['title']!r} has no topics")
        texts = [chapter["title"], chapter["intro"]]
        for topic in chapter["topics"]:
            if not topic["blocks"]:
                raise GuideError(f"the topic {topic['title']!r} has no text")
            search_words = topic.fields.get("searchWords") or []
            texts += [
                topic["title"],
                *(b["text"] for b in topic["blocks"]),
                *(link["label"] for link in topic["links"]),
                *search_words,
            ]
        for text in texts:
            if not text.strip():
                raise GuideError(f"an empty text in {chapter['title']!r}")
            if re.search(r"%\d+\$|%s|%d|\\[nu']", text):
                raise GuideError(f"an unfilled placeholder in {chapter['title']!r}: {text!r}")
            if any(part in text for part in foreign):
                raise GuideError(f"text of another edition in {chapter['title']!r}: {text!r}")


# --------------------------------------------------------------------------------------- the page

def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def rich(text: str) -> str:
    return html.escape(text, quote=False).replace("\n", "<br>")


def list_html(items: list[str]) -> str:
    """Bullets, or a numbered list where the app numbers them itself ("1. Connect ...")."""
    steps = [re.match(r"(\d+)\.\s+(.+)", item, re.S) for item in items]
    if len(steps) > 1 and all(steps) and [int(s.group(1)) for s in steps] == list(range(1, len(steps) + 1)):
        return "<ol>" + "".join(f"<li>{rich(step.group(2))}</li>" for step in steps) + "</ol>"
    # A list of options reads "Name: what it does" on every line; the names stand out then.
    named = [re.match(r"([^:.\n]{2,120}): (.+)", item, re.S) for item in items]
    if len(items) > 2 and all(named):
        return "<ul>" + "".join(f"<li><b>{rich(n.group(1))}:</b> {rich(n.group(2))}</li>" for n in named) + "</ul>"
    return "<ul>" + "".join(f"<li>{rich(item)}</li>" for item in items) + "</ul>"


def link_html(link) -> str:
    url = link["url"]
    if not re.match(r"https://", url):
        raise GuideError(f"the link {link['label']!r} goes to {url!r}, which a web page cannot open")
    label = html.escape(re.sub(r"\s*\(hex-one-themer\.com\)$", "", link["label"]), quote=False)
    if url.startswith(HOME):
        return f'<a class="btn btn-tonal" href="{html.escape(url[len(HOME):] or "index.html")}">{label}</a>'
    return f'<a class="btn btn-tonal" href="{html.escape(url)}" rel="noopener">{label}</a>'


def blocks_html(topic, anchor=None) -> list[str]:
    lines, bullets = [], []

    def close_list():
        if bullets:
            lines.append(list_html(bullets))
            bullets.clear()

    for block in topic["blocks"]:
        kind = block["kind"].label
        if kind == "BULLET":
            bullets.append(block["text"])
            continue
        close_list()
        if kind == "TIP":
            lines.append(f'<p class="guide-tip"><b>Tip:</b> {rich(block["text"])}</p>')
        elif kind == "SUBHEADING":
            part_anchor = block.fields.get("anchor")
            id_attr = f' id="{anchor(part_anchor, block["text"])}"' if (anchor and part_anchor) else ""
            lines.append(f'<h3 class="guide-subhead"{id_attr}>{rich(block["text"])}</h3>')
        elif kind == "TEXT":
            lines += [f"<p>{rich(part)}</p>" for part in block["text"].split("\n\n") if part.strip()]
        else:
            raise GuideError(f"a paragraph of the unknown kind {kind}")
    close_list()
    if topic["links"]:
        lines.append('<div class="guide-links">' + "".join(link_html(link) for link in topic["links"]) + "</div>")
    return lines


def guide_html(chapters: list) -> str:
    used = set()

    def anchor(wanted: str, title: str) -> str:
        base = name = "guide-" + (slug(wanted) or slug(title))
        count = 2
        while name in used:
            name, count = f"{base}-{count}", count + 1
        used.add(name)
        return name

    lines = []
    for chapter in chapters:
        count = len(chapter["topics"])
        lines += [
            f'<details class="guide-chapter" id="{anchor(chapter["id"], chapter["title"])}">',
            f'<summary><span><span class="guide-title">{rich(chapter["title"])}</span> '
            f'<span class="guide-count">{count} topic{"" if count == 1 else "s"}</span></span></summary>',
            f'<p class="guide-intro">{rich(chapter["intro"])}</p>',
        ]
        for topic in chapter["topics"]:
            search_words = topic.fields.get("searchWords") or []
            search_attr = f' data-search="{html.escape(" ".join(search_words), quote=True)}"' if search_words else ""
            lines += [
                f'<details class="guide-topic" id="{anchor(topic["id"], topic["title"])}"{search_attr}>',
                f'<summary>{rich(topic["title"])}</summary>',
                *blocks_html(topic, anchor),
                "</details>",
            ]
        lines.append("</details>")
    return "\n".join(lines)


def replace_block(page: str, block: str) -> str:
    if page.count(BEGIN) != 1 or page.count(END) != 1 or page.index(BEGIN) > page.index(END):
        raise GuideError(f"index.html needs exactly one {BEGIN} ... {END} block")
    head, rest = page.split(BEGIN)
    return f"{head}{BEGIN}\n{block}\n{END}{rest.split(END)[1]}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--app", type=Path, required=True, help="a checkout of the app's repository")
    parser.add_argument("--page", type=Path, default=SITE / "index.html", help=argparse.SUPPRESS)
    parser.add_argument("--check", action="store_true", help="change nothing; exit 1 when the page is out of date")
    options = parser.parse_args()
    try:
        chapters = read_guide(options.app.resolve())
        old = options.page.read_text(encoding="utf-8")
        new = replace_block(old, guide_html(chapters))
    except (GuideError, KotlinError) as error:
        print(f"The guide was not built: {error}", file=sys.stderr)
        return 2
    topics = sum(len(chapter["topics"]) for chapter in chapters)
    print(f"{len(chapters)} chapters, {topics} topics")
    if options.check:
        print("The page is current" if new == old else "The page is out of date")
        return int(new != old)
    if new != old:
        options.page.write_text(new, encoding="utf-8")
    print("index.html " + ("updated" if new != old else "was already current"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
