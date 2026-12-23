"""File-backed, per-stage checkpoints. Each committed stage verifies its own artifacts."""

import json
import os
import platform
import tempfile
from importlib.metadata import version
from pathlib import Path, PurePosixPath

import yaml
from PIL import features

from . import geometry, layout, planner, powerpoint, web
from .models import IR, Document, Plan, Rules, Style
from .source import digest, local, parse
from .typography import VENDOR, font

HERE = Path(__file__).parent
SCHEMAS = {
    "document": Document,
    "presentation-plan": Plan,
    "presentation-ir": IR,
    "style": Style,
    "view-rules": Rules,
}


def dump(data):
    if hasattr(data, "model_dump"):
        data = data.model_dump()
    return (
        json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True) + "\n"
    ).encode()


def save(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        tmp.write(data)
    try:
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def schemas(root):
    for name, model in SCHEMAS.items():
        save(root / "schemas" / f"{name}.schema.json", dump(model.model_json_schema()))


def fingerprint(*parts):
    return digest(
        dump([digest(x.read_bytes()) if isinstance(x, Path) else x for x in parts])
    )


def config(root, file, cls):
    path = root / file
    return cls.model_validate(
        (yaml.safe_load(path.read_text(encoding="utf-8")) or {})
        if path.exists()
        else {}
    )


PREVIEW = (1280, 800)


class Project:
    def __init__(self, path, force=False):
        self.path = Path(path).resolve()
        self.root = self.path.parent
        self.force = force
        self.record = self.root / "build/state.json"
        self.planfile = self.root / "presentation-plan.json"
        self.log = []
        try:
            self.state = json.loads(self.record.read_bytes())
        except (FileNotFoundError, ValueError):
            self.state = {}
        self.shared = fingerprint(
            HERE / "compiler.py",
            HERE / "models.py",
            HERE / "geometry.py",
            version("numpy"),
            HERE / "source.py",
            version("pydantic"),
            version("PyYAML"),
            platform.python_version(),
        )

    def stage(self, name, key, action):
        entry = self.state.get(name, {})
        if (
            not self.force
            and entry.get("status") == "completed"
            and entry.get("key") == key
            and entry.get("outputs")
        ) and all(
            (self.root / p).is_file() and digest((self.root / p).read_bytes()) == v
            for p, v in entry["outputs"].items()
        ):
            self.log.append(f"{name}: cached")
            return
        self.state[name] = {"key": key, "status": "running"}
        save(self.record, dump(self.state))
        try:
            files = action()
            for p, data in files.items():
                save(self.root / p, data)
            self.state[name].update(
                status="completed",
                outputs={p: digest(data) for p, data in files.items()},
            )
            self.log.append(f"{name}: built")
        except Exception as ex:
            self.state[name].update(status="failed", error=str(ex))
            raise
        finally:
            save(self.record, dump(self.state))

    def inspect(self):
        raw = self.path.read_bytes()
        key = fingerprint(self.shared, digest(raw), version("markdown-it-py"))
        self.stage("parse", key, lambda: {"build/document.json": dump(parse(raw))})
        return Document.model_validate_json(
            (self.root / "build/document.json").read_bytes()
        )

    def write_plan(self):
        doc = self.inspect()
        if self.planfile.exists() and not self.force:
            raise ValueError("Existing plan preserved. Use plan --force to replace it")
        save(self.planfile, dump(planner.plan(doc)))
        self.log.append("Wrote presentation-plan.json")

    def preview_stamp(self, block, style, rules):
        """Identify every input that changes the look of a preview."""
        source = local(self.root, block.asset)
        colors = [style.background, style.foreground, style.accent, style.muted]
        return fingerprint(source, block.up, colors, rules.max_vertices, PREVIEW)

    def write_previews(self):
        """Draw the still images that linked 3D files show in Markdown editors."""
        doc = self.inspect()
        style = config(self.root, "style.yaml", Style)
        rules = config(self.root, "view-rules.yaml", Rules)
        jobs = {}
        # Check every target first, so a problem leaves all files untouched.
        for b in (b for b in doc.blocks if b.kind == "model"):
            if not b.preview:
                name = PurePosixPath(b.asset).with_suffix(".preview.png")
                title = f' "up={b.up}"' if b.up else ""
                self.log.append(
                    f"line {b.line}: no preview. To add one, write [![{b.text}]({name})]({b.asset}{title}) and run previews again"
                )
                continue
            path = (self.root / b.preview).resolve()
            if not path.is_relative_to(self.root) or path.suffix.lower() != ".png":
                raise ValueError(
                    f"Preview at line {b.line} must be a .png inside the project: {b.preview}"
                )
            stamp = self.preview_stamp(b, style, rules)
            if jobs.get(path, (stamp,))[0] != stamp:
                raise ValueError(f"Two different 3D views share the preview {b.preview}")
            if path.exists() and not self.force and not geometry.read_stamp(path):
                raise ValueError(
                    f"{b.preview} was not made by this command. Rename the preview or use previews --force to replace it"
                )
            jobs[path] = (stamp, b)
        for path, (stamp, b) in jobs.items():
            if path.exists() and not self.force and geometry.read_stamp(path) == stamp:
                self.log.append(f"{b.preview}: current")
                continue
            ink = style.foreground
            mesh, _ = geometry.prepare(
                local(self.root, b.asset), b.up, rules.max_vertices, ink, style.accent, style.muted
            )
            w, h = PREVIEW
            paper = geometry.window(style.background, ink)
            save(path, geometry.poster(mesh, w, h, paper, *geometry.camera(mesh, w / h), stamp))
            self.log.append(f"{b.preview}: written")
        if not jobs and not self.log[1:]:
            self.log.append("No 3D files in this deck")

    def check_previews(self, doc, style, rules):
        for b in doc.blocks:
            if not b.preview:
                continue
            path = self.root / b.preview
            stamp = geometry.read_stamp(path)
            if not path.is_file():
                state = "is missing"
            elif stamp and stamp != self.preview_stamp(b, style, rules):
                state = "is out of date"
            else:  # Pictures from other tools carry no stamp and are left alone.
                continue
            self.log.append(f"warning: {b.preview} {state}. Run mdpres previews")

    def compile(self):
        doc = self.inspect()
        style = config(self.root, "style.yaml", Style)
        rules = config(self.root, "view-rules.yaml", Rules)
        self.check_previews(doc, style, rules)
        if self.planfile.exists():
            p = Plan.model_validate_json(self.planfile.read_bytes())
        else:
            p = planner.plan(doc)

        def validate():
            planner.validate(doc, p, rules)
            return {"build/validated-plan.json": dump(p)}

        self.stage(
            "plan",
            fingerprint(
                self.shared,
                HERE / "planner.py",
                doc.model_dump(),
                p.model_dump(),
                rules.model_dump(),
            ),
            validate,
        )
        inputs = [local(self.root, b.asset) for b in doc.blocks if b.kind in ("image", "model")]
        for logo in (style.branding.logo, style.branding.logo_on_foreground):
            if logo:
                inputs.append(local(self.root, logo))
        inputs += [
            VENDOR / "NotoSans-Regular.ttf",
            VENDOR / "NotoSans-Bold.ttf",
            local(self.root, style.cjk_font)
            if style.cjk_font
            else VENDOR / "NotoSansCJK-Regular.ttc",
        ]
        key = fingerprint(
            self.shared,
            HERE / "typography.py",
            HERE / "layout.py",
            p.model_dump(),
            doc.model_dump(),
            style.model_dump(),
            rules.model_dump(),
            version("Pillow"),
            features.version("freetype2"),
            version("fonttools"),
            *inputs,
        )

        def compile_ir():
            font.cache_clear()
            ir, resources = layout.Layout(self.root, doc, style, rules).build(p)
            return {
                "build/presentation-ir.json": dump(ir),
                **{"build/resources/" + k: v for k, v in resources.items()},
            }

        self.stage("compile", key, compile_ir)
        ir = IR.model_validate_json(
            (self.root / "build/presentation-ir.json").read_bytes()
        )
        layout.check(ir, rules)
        return ir

    def build(self, target="all", verify_only=False):
        ir = self.compile()
        assets = {
            k: (self.root / "build/resources" / k).read_bytes()
            for k in [*ir.images, *ir.models, *ir.fonts.values()]
        }
        key = fingerprint(self.shared, ir.model_dump())
        for name in ["web", "pptx"] if target == "all" else [target]:
            if name == "web":
                out = "dist/web/index.html"
                module = web
                task_key = fingerprint(
                    key,
                    HERE / "web.py",
                    HERE / "viewer.js",
                    *sorted(VENDOR.glob("reveal.*")),
                    *sorted(VENDOR.glob("*-LICENSE")),
                )
            else:
                out = "dist/presentation.pptx"
                module = powerpoint
                task_key = fingerprint(
                    key, HERE / "powerpoint.py", version("python-pptx")
                )

            def verify(data, name=name):
                if name == "pptx":
                    powerpoint.verify(ir, data)
                elif any(
                    f'data-slide-id="{page.id}"'.encode() not in data
                    for page in ir.slides
                ):
                    raise ValueError("HTML slide ID mismatch")

            def render(module=module, out=out, verify=verify):
                data = module.render(ir, assets)
                verify(data)
                return {out: data}

            if verify_only:
                data = (self.root / out).read_bytes()
                entry = self.state.get(name, {})
                if entry.get("key") != task_key or entry.get("outputs", {}).get(
                    out
                ) != digest(data):
                    raise ValueError(f"Stale or altered {out}. Rebuild first")
                verify(data)
                self.log.append(f"{name}: verified")
            else:
                self.stage(name, task_key, render)
        return ir
