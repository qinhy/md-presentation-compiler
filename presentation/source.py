"""Small, explicit Markdown dialect. Reject unhandled structures with line numbers."""

import hashlib
import re
from pathlib import Path

import yaml
from markdown_it import MarkdownIt

from .geometry import UP, is_model
from .models import Block, Document


def digest(data: bytes):
    return hashlib.sha256(data).hexdigest()


def local(root: Path, name: str):
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError(f"Missing file or path outside project: {name}")
    return path


def model_options(title, line):
    option = re.fullmatch(r"(?:up=(\S+))?", title or "")
    if not option or (option[1] and option[1] not in UP):
        raise ValueError(f'Use a 3D title such as "up=y" ({", ".join(UP)}) at line {line}')
    return option[1] or ""


def inline(token):
    parts = []
    for t in token.children or []:
        if t.type in ("text", "code_inline"):
            parts.append(t.content)
        elif t.type in ("softbreak", "hardbreak"):
            parts.append(" " if t.type == "softbreak" else "\n")
        elif t.type == "image":
            raise ValueError("Place each image on a line by itself")
        elif t.type == "link_open":
            continue
        elif t.type not in {
            "link_close",
            "em_open",
            "em_close",
            "strong_open",
            "strong_close",
        }:
            raise ValueError(f"Unsupported inline token {t.type}")
    return "".join(parts).strip()


def parse(data: bytes):
    raw = data.decode("utf-8-sig").replace("\r\n", "\n")
    lines = raw.splitlines(keepends=True)
    meta = {}
    offset = 0
    if lines and lines[0].strip() == "---":
        end = next(
            (i for i, line in enumerate(lines[1:], 1) if line.strip() == "---"), None
        )
        if end is None:
            raise ValueError("Unclosed front matter")
        meta = yaml.safe_load("".join(lines[1:end])) or {}
        if not isinstance(meta, dict) or set(meta) - {
            "title",
            "author",
            "aspect_ratio",
        }:
            raise ValueError(
                "Front matter supports title, author and aspect_ratio only"
            )
        if meta.get("aspect_ratio", "16:9") != "16:9":
            raise ValueError('Use aspect_ratio: "16:9"')
        offset = end + 1
    tokens = (
        MarkdownIt("commonmark", {"html": False})
        .enable("table")
        .parse("".join(lines[offset:]))
    )
    blocks = []
    section = "document"
    ids = set()
    boundary = 0

    def add(kind, line, **kw):
        key = f"{section}.{kind}"
        if kind != "heading":
            payload = str(sorted(kw.items())).encode()
            key += "." + digest(payload)[:12]
        base = key
        n = 1
        while key in ids:
            n += 1
            key = f"{base}.{n}"
        ids.add(key)
        blocks.append(
            Block(
                id=key, kind=kind, section=section, line=line, boundary=boundary, **kw
            )
        )

    for i, t in enumerate(tokens):
        if t.level or t.nesting < 0:
            continue
        line = (t.map or [0])[0] + offset + 1
        if t.type == "hr":
            boundary += 1
            continue
        if t.type == "heading_open":
            title = inline(tokens[i + 1])
            match = re.search(r"\s*\{#([\w.-]+)\}$", title)
            if match:
                title = title[: match.start()].strip()
            slug = (
                match[1]
                if match
                else re.sub(r"[^\w]+", "-", title.lower()).strip("-") or "section"
            )
            section = slug
            if match and f"{slug}.heading" in ids:
                raise ValueError(f"Duplicate anchor {slug} at line {line}")
            nr = 1
            while f"{section}.heading" in ids:
                nr += 1
                section = f"{slug}-{nr}"
            if not title:
                raise ValueError(f"Empty heading at line {line}")
            add("heading", line, text=title, level=int(t.tag[1]))
        elif t.type == "paragraph_open":
            content = tokens[i + 1]
            if len(content.children) == 1 and content.children[0].type == "image":
                pic = content.children[0]
                asset = pic.attrGet("src")
                if is_model(asset):
                    up = model_options(pic.attrGet("title"), line)
                    add("model", line, asset=asset, text=pic.content, up=up)
                else:
                    add("image", line, asset=asset, text=pic.content)
            elif [c.type for c in content.children] == [
                "link_open",
                "image",
                "link_close",
            ] and is_model(content.children[0].attrGet("href")):
                link, pic = content.children[:2]
                preview = pic.attrGet("src")
                if is_model(preview):
                    raise ValueError(f"Link a picture, not a 3D file, at line {line}")
                up = model_options(link.attrGet("title"), line)
                add("model", line, asset=link.attrGet("href"), text=pic.content, up=up)
                # Outside the ID digest, so adding a preview keeps saved plans valid.
                blocks[-1].preview = preview
            else:
                add("text", line, text=inline(content))
        elif t.type in ("bullet_list_open", "ordered_list_open"):
            items = []
            ordered = t.type == "ordered_list_open"
            start = int(t.attrGet("start") or 1)
            for child in tokens[i + 1 :]:
                if child.level == 0:
                    break
                if child.type == "inline":
                    prefix = f"{start + len(items)}. " if ordered else "• "
                    items.append(prefix + inline(child))
                elif child.type not in (
                    "paragraph_open",
                    "paragraph_close",
                    "list_item_open",
                    "list_item_close",
                ):
                    raise ValueError(f"Use simple, flat lists at line {line}")
            if not items:
                raise ValueError(f"Empty list at line {line}")
            # Expose each six-item group as an addressable block for slide planning.
            for start_at in range(0, len(items), 6):
                add("list", line, items=items[start_at : start_at + 6])
        elif t.type == "table_open":
            cells = []
            for child in tokens[i + 1 :]:
                if child.level == 0:
                    break
                if child.type == "tr_open":
                    cells.append([])
                if child.type == "inline":
                    cells[-1].append(inline(child))
            if len(cells) < 2:
                raise ValueError(f"Table needs data at line {line}")
            add("table", line, cells=cells)
        elif t.type == "blockquote_open":
            paragraphs = []
            for child in tokens[i + 1 :]:
                if child.level == 0:
                    break
                if child.type == "inline":
                    paragraphs.append(inline(child))
                elif child.type not in ("paragraph_open", "paragraph_close"):
                    raise ValueError(f"Use plain paragraphs in a quote at line {line}")
            cite = ""
            if len(paragraphs) > 1 and re.match(r"^(—|–|--)\s*", paragraphs[-1]):
                cite = "— " + re.sub(r"^(—|–|--)\s*", "", paragraphs.pop())
            if not paragraphs:
                raise ValueError(f"Empty quote at line {line}")
            add("quote", line, text="\n".join(paragraphs), cite=cite)
        elif t.type == "fence" and t.info.strip() == "notes":
            text = t.content.strip()
            if not text:
                raise ValueError(f"Empty speaker notes at line {line}")
            add("notes", line, text=text)
        elif t.type in ("fence", "code_block"):
            add("code", line, text=t.content.rstrip("\n").expandtabs(4))
        else:
            raise ValueError(f"Unsupported {t.type} at line {line}")
    if not any(b.kind != "notes" for b in blocks):
        raise ValueError("No slide content")
    if blocks[0].kind == "notes":
        raise ValueError(f"Speaker notes at line {blocks[0].line} need slide content first")
    if "title" in meta and not any(
        b.kind == "heading" and b.level == 1 for b in blocks
    ):
        blocks.insert(
            0,
            Block(
                id="metadata.title",
                kind="heading",
                text=str(meta["title"]),
                line=1,
                section="metadata",
                boundary=blocks[0].boundary,
                level=1,
            ),
        )
    return Document(
        title=str(meta.get("title", blocks[0].text or "Presentation")),
        author=str(meta.get("author", "")),
        source_hash=digest(raw.encode("utf-8")),
        blocks=blocks,
    )
