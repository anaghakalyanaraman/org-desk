"""Clean handbook markdown and split it into chunks.

GitLab's handbook is Hugo markdown: YAML front matter at the top, and shortcodes like
{{% alert %}} ... {{% /alert %}}. We keep the words and drop the markup.
"""
import re
from dataclasses import dataclass

import yaml

FRONT_MATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*\n", re.DOTALL)
SHORTCODE = re.compile(r"\{\{[<%].*?[%>]\}\}", re.DOTALL)
LINK = re.compile(r"!?\[([^\]]*)\]\([^)]*\)")
# A real tag starts with a letter after "<". The older pattern, <[^>]+>, also ate text
# between a "<$25k" and the next ">", which once deleted half the procurement page.
HTML_TAG = re.compile(r"<!--.*?-->|</?[A-Za-z][A-Za-z0-9-]*(?:\s[^<>]*)?/?>", re.DOTALL)
MD_COMMENT = re.compile(r"^\[//\]: #.*$", re.MULTILINE)  # markdown comments never show on the page
HEADING_ANCHOR = re.compile(r"\s*\{#[^}]*\}")
BLOCKQUOTE = re.compile(r"^>\s?", re.MULTILINE)
HEADING = re.compile(r"^(#{1,4})\s+(.*?)\s*#*\s*$")


@dataclass
class Chunk:
    index: int
    heading: str
    content: str


def parse_page(raw: str, fallback_title: str) -> tuple[str, str]:
    """Return (title, cleaned body)."""
    title = fallback_title
    m = FRONT_MATTER.match(raw)
    if m:
        try:
            meta = yaml.safe_load(m.group(1)) or {}
            title = str(meta.get("title") or title)
        except yaml.YAMLError:
            pass
        raw = raw[m.end():]
    body = SHORTCODE.sub("", raw)
    body = LINK.sub(r"\1", body)
    body = HTML_TAG.sub("", body)
    body = MD_COMMENT.sub("", body)
    body = HEADING_ANCHOR.sub("", body)
    body = BLOCKQUOTE.sub("", body)
    body = re.sub(r"\n{3,}", "\n\n", body)
    return title.strip(), body.strip()


def chunk_page(title: str, body: str, max_chars: int = 800, min_chars: int = 200) -> list[Chunk]:
    """Split by headings, then pack paragraphs into chunks of at most max_chars.

    Each chunk starts with "Title > Heading" so the embedding knows where it came from.
    A section shorter than min_chars joins the chunk before it, so a stray one-line section
    doesn't become its own chunk and outrank the real answer. 800 characters (down from
    1200) keeps one rule from being buried in a long list of other rules.
    """
    sections: list[tuple[str, list[str]]] = []
    current_heading, current_lines = "", []
    for line in body.splitlines():
        m = HEADING.match(line)
        if m:
            if current_lines:
                sections.append((current_heading, current_lines))
            current_heading, current_lines = m.group(2).strip(), []
        else:
            current_lines.append(line)
    if current_lines:
        sections.append((current_heading, current_lines))

    chunks: list[Chunk] = []
    for heading, lines in sections:
        paragraphs = [p.strip() for p in "\n".join(lines).split("\n\n") if p.strip()]
        prefix = f"{title} > {heading}" if heading else title
        text = "\n\n".join(paragraphs)
        if chunks and len(text) < min_chars and len(chunks[-1].content) + len(text) < max_chars + min_chars:
            last = chunks[-1]
            chunks[-1] = Chunk(last.index, last.heading, f"{last.content}\n\n{heading}\n\n{text}" if heading else f"{last.content}\n\n{text}")
            continue
        buf = ""
        for para in _split_long(paragraphs, max_chars):
            if buf and len(buf) + len(para) + 2 > max_chars:
                chunks.append(Chunk(len(chunks), heading, f"{prefix}\n\n{buf}"))
                buf = ""
            buf = f"{buf}\n\n{para}" if buf else para
        if buf:
            chunks.append(Chunk(len(chunks), heading, f"{prefix}\n\n{buf}"))
    return chunks


def _split_long(paragraphs: list[str], max_chars: int) -> list[str]:
    """Cut any paragraph longer than max_chars at sentence or line breaks."""
    out = []
    for para in paragraphs:
        while len(para) > max_chars:
            cut = max(para.rfind(". ", 0, max_chars), para.rfind("\n", 0, max_chars))
            cut = cut + 1 if cut > max_chars // 3 else max_chars
            out.append(para[:cut].strip())
            para = para[cut:].strip()
        if para:
            out.append(para)
    return out
