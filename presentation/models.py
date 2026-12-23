"""Versioned, strict contracts shared by the compiler, agents and output backends."""

from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    PositiveFloat,
    PositiveInt,
    model_validator,
)

Color = Annotated[str, Field(pattern=r"^#[a-fA-F0-9]{6}$")]
Key = Annotated[str, Field(pattern=r"^[\w.-]+$")]
Version = Literal["1.0"]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Block(Model):
    id: Key
    kind: Literal[
        "heading", "text", "list", "image", "model", "table", "code", "quote", "notes"
    ]
    text: str = ""
    cite: str = ""
    items: list[str] = []
    cells: list[list[str]] = []
    asset: str = ""
    preview: str = ""
    up: Literal["", "x", "y", "z", "-x", "-y", "-z"] = ""
    line: PositiveInt
    section: Key
    boundary: int
    level: int = 0


class Document(Model):
    schema_version: Version = "1.0"
    title: str
    author: str = ""
    source_hash: str
    blocks: list[Block]


class Node(Model):
    type: Literal[
        "row",
        "column",
        "title",
        "heading",
        "text",
        "list",
        "image",
        "model",
        "table",
        "metrics",
        "code",
        "quote",
        "chart",
    ]
    source: Key | None = None
    children: list["Node"] = []
    ratios: list[PositiveFloat] = []
    gap: Literal["small", "medium", "large"] = "medium"
    align: Literal["start", "center", "end"] | None = None

    @model_validator(mode="after")
    def structure(self):
        if self.type in ("row", "column"):
            if not self.children or self.source is not None or self.align:
                raise ValueError("Containers require children and no source or align")
            if self.ratios and len(self.ratios) != len(self.children):
                raise ValueError("Specify one ratio per child")
        elif self.source is None or self.children or self.ratios:
            raise ValueError(
                "A leaf needs exactly one source and no children or ratios"
            )
        return self


class Slide(Model):
    id: Key
    component: Literal[
        "cover",
        "bullet_points",
        "two_columns",
        "image_feature",
        "metric_grid",
        "data_table",
        "section",
        "quote",
        "chart",
        "custom",
    ]
    intent: str = ""
    layout: Node
    notes: list[Key] = []


class Plan(Model):
    schema_version: Version = "1.0"
    source_hash: str
    slides: list[Slide] = Field(min_length=1)


class Branding(Model):
    company: str = ""
    logo: str = ""
    logo_on_foreground: str = ""
    classification: str = ""
    classification_color: Color | None = None
    classification_color_on_foreground: Color | None = None
    footer: str = ""


class Style(Model):
    schema_version: Version = "1.0"
    background: Color = "#F5F3EE"
    foreground: Color = "#171717"
    accent: Color = "#A84B28"
    muted: Color = "#696969"
    margin: int = Field(default=104, ge=40, le=180)
    gap: int = Field(default=36, ge=12, le=90)
    title: int = Field(default=112, le=400, ge=1)
    heading: int = Field(default=74, le=400, ge=1)
    body: int = Field(default=44, le=400, ge=1)
    caption: int = Field(default=30, le=400, ge=1)
    line_height: float = Field(default=1.32, ge=1.15, le=1.8)
    cjk_font: str = ""
    slide_numbers: bool = True
    branding: Branding = Field(default_factory=Branding)


class Rules(Model):
    schema_version: Version = "1.0"
    min_font: int = Field(default=26, ge=16, le=48)
    min_contrast: float = Field(default=4.5, ge=1, le=21)
    max_rows: int = Field(default=8, ge=2, le=20)
    max_depth: int = Field(default=5, ge=2, le=12)
    max_vertices: int = Field(default=300_000, ge=1000, le=2_000_000)


class Bounds(Model):
    x: int
    y: int
    w: PositiveInt
    h: PositiveInt


class View(Model):
    """Geometry layout and opening camera for one interactive 3D element."""

    asset: str
    points: PositiveInt
    triangles: int = 0
    yaw: float
    pitch: float
    fov: PositiveFloat
    distance: PositiveFloat
    point: PositiveFloat
    label: str


class Element(Model):
    id: Key
    type: Literal["text", "rectangle", "image", "model", "table"]
    source: Key | None = None
    bounds: Bounds
    color: Color
    lines: list[str] = []
    size: int = 0
    leading: int = 0
    bold: bool = False
    family: str = "Noto Sans"
    alt: str = ""
    asset: str = ""
    cells: list[list[list[str]]] = []
    widths: list[int] = []
    heights: list[int] = []
    header: Color = "#171717"
    paper: Color = "#FFFFFF"
    padding: int = 0
    view: View | None = None


class Page(Model):
    id: Key
    background: Color
    elements: list[Element]
    notes: str = ""


class IR(Model):
    schema_version: Version = "1.0"
    width: Literal[1920] = 1920
    height: Literal[1080] = 1080
    title: str
    author: str
    slides: list[Page]
    images: dict[str, str] = {}
    models: dict[str, str] = {}
    fonts: dict[str, str] = {}
