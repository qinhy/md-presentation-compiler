"""Measure with the exact face used to lay out each paragraph."""

import re
from functools import lru_cache
from io import BytesIO
from pathlib import Path

from fontTools import subset
from fontTools.ttLib import TTFont
from PIL import ImageFont

from .source import local

VENDOR = Path(__file__).parent / "vendor"


@lru_cache(maxsize=4)
def font(path, size):
    return ImageFont.truetype(str(path), size, layout_engine=ImageFont.Layout.BASIC)


def face_info(path):
    with TTFont(path, fontNumber=0) as tt:
        return tt["name"].getDebugName(1), set(map(chr, tt.getBestCmap()))


def subset_face(path, chars):
    with TTFont(path, fontNumber=0) as tt:
        s = subset.Subsetter()
        s.populate(text="".join(sorted(chars)) + " ")
        s.subset(tt)
        buf = BytesIO()
        tt.recalcTimestamp = False
        tt.save(buf)
        return buf.getvalue()


class Faces:
    def __init__(self, root, style):
        self.reg = VENDOR / "NotoSans-Regular.ttf"
        self.bold = VENDOR / "NotoSans-Bold.ttf"
        self.cjk = (
            local(root, style.cjk_font)
            if style.cjk_font
            else VENDOR / "NotoSansCJK-Regular.ttc"
        )
        self.info = {self.reg: face_info(self.reg), self.bold: face_info(self.bold)}
        self.used = {}

    def choose(self, text, bold):
        path = self.bold if bold else self.reg
        glyphs = set(text) - {"\n"}
        if glyphs - self.info[path][1]:
            path = self.cjk
            if path not in self.info:
                self.info[path] = face_info(path)
            missing = glyphs - self.info[path][1]
            if missing:
                raise ValueError(
                    f"Missing glyphs: {sorted(missing)!r}. Configure cjk_font"
                )
        family = self.info[path][0]
        if not re.fullmatch(r"[\w .-]+", family):
            raise ValueError("Unsupported font family name")
        self.used.setdefault(path, set()).update(glyphs)
        return path, family, path == self.bold

    def export(self):
        for p, chars in self.used.items():
            yield (
                self.info[p][0] + "|" + ("700" if p == self.bold else "400"),
                subset_face(p, chars),
            )


CJK = "\u2e80-\u9fff\uf900-\ufaff\uff00-\uffef"
# Japanese line-breaking rules: these never start a line, so they join the previous character.
CLOSE = re.escape("、。，．・：；？！」』）】〕〉》］｝ーゝゞヽヾぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ")
# Opening brackets never end a line, so they join the next character.
OPEN = re.escape("「『（【〔〈《［｛")
TOKENS = re.compile(rf"\s+|[{OPEN}]*[{CJK}][{CLOSE}]*|[^\s{CJK}]+[{CLOSE}]*")


def wrap(text, face, width):
    """Keep explicit line breaks and break long words at character boundaries."""
    out = []
    for part in text.split("\n"):
        line = ""
        for word in TOKENS.findall(part):
            if face.getlength(line + word) <= width:
                line += word
                continue
            if line.strip():
                out.append(line.rstrip())
            line = word.lstrip()
            if face.getlength(line) > width:
                line = ""
                for char in word:
                    if face.getlength(char) > width:
                        raise ValueError("Column too narrow for a single character")
                    if face.getlength(line + char) > width:
                        out.append(line)
                        line = ""
                    line += char
        out.append(line.rstrip())
    return out
