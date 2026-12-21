"""Render both targets side by side. Requires the visual extra, Chromium and soffice."""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw
from playwright.sync_api import sync_playwright


def main():
    root = Path.cwd()
    qa = root / "build/visual"
    qa.mkdir(parents=True, exist_ok=True)
    ir = json.loads((root / "build/presentation-ir.json").read_bytes())
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(
            [
                shutil.which("soffice") or "libreoffice",
                f"-env:UserInstallation={Path(tmp).as_uri()}",
                "--headless",
                "--convert-to",
                "pdf",
                "--outdir",
                str(qa),
                str(root / "dist/presentation.pptx"),
            ],
            check=True,
            timeout=90,
        )
    pdf = pymupdf.open(qa / "presentation.pdf")
    problems = []
    if len(pdf) != len(ir["slides"]):
        raise ValueError("Slide count differs")
    contact = Image.new("RGB", (1290, 40 + len(pdf) * 370), "#aaaaaa")
    draw = ImageDraw.Draw(contact)
    draw.text((8, 10), "CHROMIUM", fill="black")
    draw.text((660, 10), "LIBREOFFICE", fill="black")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        page = browser.new_page(viewport={"width": 1920, "height": 1080}, offline=True)
        page.on("pageerror", lambda exc: problems.append(str(exc)))
        page.goto((root / "dist/web/index.html").as_uri())
        page.wait_for_function("window.Reveal && Reveal.isReady()")
        page.evaluate("Reveal.configure({controls:false,progress:false})")
        for i, s in enumerate(ir["slides"]):
            page.evaluate("(i)=>Reveal.slide(i)", i)
            page.wait_for_function("(i)=>Reveal.getIndices().h===i", arg=i)
            page.evaluate(
                "async()=>{await document.fonts.ready; await Promise.all([...document.images].map(im=>im.decode()))}"
            )
            problems += page.evaluate("""()=>[...Reveal.getCurrentSlide().querySelectorAll('.el, td, th')].filter(
                el=>el.scrollWidth>el.clientWidth+2||el.scrollHeight>el.clientHeight+2
                ).map(el=>'Browser overflow '+(el.id||el.innerText))""")
            path = qa / f"web-{i + 1}.png"
            page.screenshot(path=path)
            contact.paste(Image.open(path).resize((640, 360)), (0, 40 + i * 370))
            p = pdf[i]
            pix = p.get_pixmap(matrix=pymupdf.Matrix(2, 2))
            img = Image.frombytes("RGB", (pix.width, pix.height), pix.samples)
            img.save(qa / f"pptx-{i + 1}.png")
            contact.paste(img.resize((640, 360)), (650, 40 + i * 370))

            def norm(txt):
                return "".join(txt.split())

            content = norm(p.get_text())
            for e in s["elements"]:
                texts = e["lines"] + [
                    line for row in e["cells"] for cell in row for line in cell
                ]
                for line in texts:
                    if norm(line) not in content:
                        problems.append(f"Check PDF text on {s['id']}: {line}")
        browser.close()
    contact.save(qa / "comparison.png")
    print(qa / "comparison.png")
    if problems:
        raise SystemExit("\n".join(problems))
    print(
        f"{len(pdf)} slides passed text and browser overflow checks. Inspect the comparison for visual differences."
    )


if __name__ == "__main__":
    main()
