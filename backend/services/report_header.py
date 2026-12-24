"""The free-form design of a print view's header.

The design is kept in the header block of the print view. It is made of boxes placed
anywhere in the header. A header block without a design prints its three texts instead.
"""

import base64
import binascii
import re
from typing import Any, Dict, List, Optional

from pydantic import BaseModel

LINES = {"none", "below", "box"}
LINE_STYLES = {"thin", "thick", "double"}
BOX_KINDS = {"text", "image", "block", "ticks"}
BOX_LINES = {"none", "around", "above", "below", "left", "right"}
ALIGNMENTS = {"left", "center", "right"}
TICK_SIDES = {"left", "right"}
# Fields with a set of choices to tick.
TICK_FIELD_TYPES = {"select", "selection", "checkbox_group", "boolean"}

# Written in a text as {report_name}. The print page fills them in, so the same names
# are listed in frontend/src/lib/headerFields.ts. A field of the record itself is
# written as {field:location}.
FIELDS = {
    "report_name", "record_number", "record_title", "record_status",
    "print_date", "printed_by", "page", "pages",
}

MAX_TEXT = 500
MIN_FONT_PT, MAX_FONT_PT = 6, 28
MAX_IMAGE_BYTES = 1024 * 1024
MAX_ITEMS = 20
MAX_TICK_COLUMNS = 6
MIN_HEIGHT_MM, MAX_HEIGHT_MM = 8, 100
# The smallest box, in percent of the width and in millimetres.
MIN_ITEM_W, MIN_ITEM_H = 2, 3

_FIELD = re.compile(r"\{([a-z_]+)\}")
_RECORD_FIELD = re.compile(r"\{field:([a-z][a-z0-9_]*)\}")
_COLOR = re.compile(r"^#[0-9a-f]{6}$")
_DATA_URL = re.compile(r"^data:image/(png|jpeg|webp);base64,(.+)$", re.DOTALL)

# The type of each field of the entity, by field name.
RecordFields = Dict[str, str]


class HeaderDesignError(ValueError):
    """The header cannot be saved as sent."""


class HeaderBoxIn(BaseModel):
    """A box. Left and width are percents, so one design fits every paper; top and height are mm."""

    id: str
    kind: str
    x: float
    y: float
    w: float
    h: float
    align: str = "left"
    text: Optional[str] = None
    font_pt: Optional[int] = None
    bold: Optional[bool] = None
    image: Optional[str] = None
    image_name: Optional[str] = None
    field_name: Optional[str] = None
    columns: int = 1
    tick_side: str = "left"
    color: Optional[str] = None
    fill: Optional[str] = None
    line: str = "none"
    line_style: str = "thin"
    line_color: Optional[str] = None


class HeaderDesignIn(BaseModel):
    lines: str = "below"
    line_style: str = "thin"
    line_color: Optional[str] = None
    height_mm: int = 25
    items: List[HeaderBoxIn]


def _is_image(kind: str, content: bytes) -> bool:
    if kind == "png":
        return content.startswith(b"\x89PNG\r\n\x1a\n")
    if kind == "jpeg":
        return content.startswith(b"\xff\xd8\xff")
    return content.startswith(b"RIFF") and content[8:12] == b"WEBP"


def _clean_image(value: Optional[str]) -> str:
    match = _DATA_URL.match((value or "").strip())
    if not match:
        raise HeaderDesignError("An image box needs a PNG, JPG, or WebP image.")
    try:
        content = base64.b64decode(match.group(2), validate=True)
    except (binascii.Error, ValueError):
        raise HeaderDesignError("The image could not be read. Upload it again.")
    if len(content) > MAX_IMAGE_BYTES:
        raise HeaderDesignError("An image can be up to 1 MB.")
    if not _is_image(match.group(1), content):
        raise HeaderDesignError("An image box needs a PNG, JPG, or WebP image.")
    return match.group(0)


def _clean_color(value: Optional[str]) -> Optional[str]:
    color = (value or "").strip().lower()
    if color and not _COLOR.match(color):
        raise HeaderDesignError("Write a color as #rrggbb.")
    return color or None


def _clean_line(style: str, color: Optional[str]) -> Dict[str, Any]:
    if style not in LINE_STYLES:
        raise HeaderDesignError("A line is thin, thick, or double.")
    line: Dict[str, Any] = {"line_style": style}
    clean = _clean_color(color)
    if clean:
        line["line_color"] = clean
    return line


def _clean_font(box: HeaderBoxIn) -> Dict[str, Any]:
    font_pt = 10 if box.font_pt is None else box.font_pt
    if not MIN_FONT_PT <= font_pt <= MAX_FONT_PT:
        raise HeaderDesignError(f"Text size is between {MIN_FONT_PT} and {MAX_FONT_PT}.")
    return {"font_pt": font_pt, "bold": bool(box.bold)}


def _clean_text(box: HeaderBoxIn, record_fields: RecordFields) -> str:
    text = (box.text or "").strip()
    if not text:
        raise HeaderDesignError("A text box needs words.")
    if len(text) > MAX_TEXT:
        raise HeaderDesignError(f"The text in a box can be up to {MAX_TEXT} characters.")
    unknown = [name for name in _FIELD.findall(text) if name not in FIELDS]
    if unknown:
        raise HeaderDesignError(f"There is no field called {{{unknown[0]}}}. Pick one from the list.")
    missing = [name for name in _RECORD_FIELD.findall(text) if name not in record_fields]
    if missing:
        raise HeaderDesignError(f"Field '{missing[0]}' is not on this entity.")
    return text


def _clean_ticks(box: HeaderBoxIn, record_fields: RecordFields) -> Dict[str, Any]:
    name = (box.field_name or "").strip().lower()
    if record_fields.get(name) not in TICK_FIELD_TYPES:
        raise HeaderDesignError("Tick boxes need a field with choices.")
    if not 1 <= box.columns <= MAX_TICK_COLUMNS:
        raise HeaderDesignError(f"Tick boxes use 1 to {MAX_TICK_COLUMNS} columns.")
    if box.tick_side not in TICK_SIDES:
        raise HeaderDesignError("Tick boxes go before or after the words.")
    return {"field_name": name, "columns": box.columns, "tick_side": box.tick_side, **_clean_font(box)}


def _clean_box(box: HeaderBoxIn, record_fields: RecordFields) -> Dict[str, Any]:
    """What a box holds and how it looks. Its place is checked by the caller."""
    if box.kind not in BOX_KINDS:
        raise HeaderDesignError("A box holds text, an image, a color, or tick boxes.")
    if box.align not in ALIGNMENTS:
        raise HeaderDesignError("A box is aligned left, center, or right.")
    if box.line not in BOX_LINES:
        raise HeaderDesignError("A line goes around a box or on one side of it.")

    item: Dict[str, Any] = {"kind": box.kind, "align": box.align, "line": box.line, **_clean_line(box.line_style, box.line_color)}
    color, fill = _clean_color(box.color), _clean_color(box.fill)
    if fill:
        item["fill"] = fill
    if color and box.kind in ("text", "ticks"):
        item["color"] = color

    if box.kind == "text":
        item.update(text=_clean_text(box, record_fields), **_clean_font(box))
    elif box.kind == "image":
        item.update(image=_clean_image(box.image), image_name=(box.image_name or "").strip()[:255])
    elif box.kind == "ticks":
        item.update(_clean_ticks(box, record_fields))
    elif not fill and box.line == "none":
        raise HeaderDesignError("A color box needs a fill or a line.")
    return item


def clean_design(layout: HeaderDesignIn, record_fields: RecordFields) -> Dict[str, Any]:
    if layout.lines not in LINES:
        raise HeaderDesignError("The header has a line around it, below it, or none.")
    if not MIN_HEIGHT_MM <= layout.height_mm <= MAX_HEIGHT_MM:
        raise HeaderDesignError(f"The header is between {MIN_HEIGHT_MM} and {MAX_HEIGHT_MM} mm tall.")
    if not 1 <= len(layout.items) <= MAX_ITEMS:
        raise HeaderDesignError(f"The header needs 1 to {MAX_ITEMS} boxes.")

    items = []
    seen = set()
    for box in layout.items:
        box_id = box.id.strip()
        if not box_id or box_id in seen:
            raise HeaderDesignError("Each box needs its own id.")
        seen.add(box_id)
        x, y, w, h = (round(value, 1) for value in (box.x, box.y, box.w, box.h))
        inside = x >= 0 and y >= 0 and round(x + w, 1) <= 100 and round(y + h, 1) <= layout.height_mm
        if not (inside and w >= MIN_ITEM_W and h >= MIN_ITEM_H):
            raise HeaderDesignError("Every box must stay inside the header.")
        items.append({**_clean_box(box, record_fields), "id": box_id, "x": x, "y": y, "w": w, "h": h})
    return {
        "lines": layout.lines,
        **_clean_line(layout.line_style, layout.line_color),
        "height_mm": layout.height_mm,
        "items": items,
    }


def without_images(blocks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """The blocks for a list or an answer. An image can be 1 MB, so a box only says that it has one."""
    def light(box: Dict[str, Any]) -> Dict[str, Any]:
        if "image" not in box:
            return box
        return {**{key: value for key, value in box.items() if key != "image"}, "has_image": True}

    return [
        {**block, "design": {**block["design"], "items": [light(box) for box in block["design"]["items"]]}}
        if block.get("design") else block
        for block in blocks
    ]
