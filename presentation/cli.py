"""Command line interface for local projects and automated builds."""

import argparse
import sys
import threading
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from fontTools.ttLib import TTLibError
from yaml import YAMLError

from .compiler import Project, dump, schemas


def serve(project, port, watch):
    project.build("web")
    root = project.root
    handler = partial(SimpleHTTPRequestHandler, directory=str(root / "dist/web"))
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)

    def snapshot():
        return {
            p: p.stat().st_mtime_ns
            for p in root.rglob("*")
            if p.is_file()
            and not set(p.relative_to(root).parts)
            & {"build", "dist", ".git", ".venv", "__pycache__"}
        }

    def loop():
        previous = snapshot()
        while True:
            time.sleep(0.7)
            try:
                current = snapshot()
                if previous != current:
                    previous = current
                    job = Project(project.path)
                    job.build("web")
                    print("Rebuilt. Refresh the browser.", flush=True)
            except (OSError, ValueError, YAMLError, TTLibError) as exc:
                print(exc, file=sys.stderr)

    if watch:
        threading.Thread(target=loop, daemon=True).start()
    print(f"Serving http://127.0.0.1:{server.server_port}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def main(argv=None):
    parser = argparse.ArgumentParser(prog="mdpres", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("inspect", "plan", "previews", "compile", "build", "validate", "serve", "schemas"):
        cmd = sub.add_parser(name)
        if name == "schemas":
            continue
        cmd.add_argument("source", nargs="?", default="content.md")
        if name in {"plan", "previews", "compile", "build"}:
            cmd.add_argument("--force", action="store_true")
        if name in {"build", "validate"}:
            cmd.add_argument("--target", choices=["web", "pptx", "all"], default="all")
        if name == "serve":
            cmd.add_argument("--watch", action="store_true")
            cmd.add_argument("--port", type=int, default=8000)
    args = parser.parse_args(argv)
    try:
        if args.command == "schemas":
            schemas(Path.cwd())
            return 0
        project = Project(args.source, getattr(args, "force", False))
        if args.command == "inspect":
            print(dump(project.inspect()).decode(), end="")
            return 0
        if args.command == "plan":
            project.write_plan()
        elif args.command == "previews":
            project.write_previews()
        elif args.command == "serve":
            serve(project, args.port, args.watch)
        elif args.command == "compile":
            project.compile()
        else:
            project.build(args.target, args.command == "validate")
        print("\n".join(project.log))
        return 0
    except (OSError, ValueError, YAMLError, TTLibError) as exc:
        print(f"mdpres: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
