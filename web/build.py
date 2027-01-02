"""Assembles the site: the folder `site`, with the menu and a page for each converter, plus the library's code.

    python web/build.py            leaves it in _site, ready to be published (GitHub does this by itself)
    python web/build.py --serve    opens it on this computer, to try it before publishing
"""
import argparse
import http.server
import pathlib
import shutil
import subprocess
import tempfile
import webbrowser
import zipfile

WEB = pathlib.Path(__file__).resolve().parent
REPOSITORY = WEB.parent
LIBRARY = REPOSITORY / "src" / "sm_blueprint_lib"
SONG = REPOSITORY / "demo_MIDIs" / "C. A. Debussy - Clair De Lune (1903).mid"
# What install.html says in the page of each converter: what it makes, and how to play it
WORDS = {"midi": {"thing": "song", "play": "press its button"},
         "video": {"thing": "video", "play": "turn on its Switch"}}


def version():
    """The commit that the site is made from. It is shown at the bottom of the pages, and it goes in the address of
    every file so that a browser never mixes files of two versions."""
    try:
        return subprocess.run(["git", "rev-parse", "--short=7", "HEAD"], cwd=REPOSITORY, check=True,
                              capture_output=True, text=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def build(site):
    """Leaves the site in a folder, replacing what it has."""
    shutil.rmtree(site, ignore_errors=True)
    shutil.copytree(WEB / "site", site)
    # In the pages and their code, {install} and {footer} are those files, and {version}, {thing} and {play}, a text
    pieces = {name: (WEB / f"{name}.html").read_text(encoding="utf-8").strip() for name in ("install", "footer")}
    for path in [*site.rglob("*.html"), *site.rglob("*.js")]:
        text = path.read_text(encoding="utf-8")
        for name, value in {**pieces, **WORDS.get(path.parent.name, {}), "version": version()}.items():
            text = text.replace(f"{{{name}}}", value)
        path.write_text(text, encoding="utf-8")
    shutil.copy(SONG, site / "midi" / "clair-de-lune.mid")
    with zipfile.ZipFile(site / "python.zip", "w", zipfile.ZIP_DEFLATED) as file:
        for path in sorted((WEB / "python").glob("*.py")):
            file.write(path, path.name)
        for path in sorted(LIBRARY.rglob("*.py")):
            file.write(path, path.relative_to(LIBRARY.parent))


class Handler(http.server.SimpleHTTPRequestHandler):
    # Windows can have .js registered as plain text, and then browsers refuse to run it
    extensions_map = {**http.server.SimpleHTTPRequestHandler.extensions_map,
                      ".html": "text/html", ".css": "text/css", ".js": "text/javascript"}

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def serve(port):
    with tempfile.TemporaryDirectory() as folder:
        site = pathlib.Path(folder) / "site"
        build(site)
        server = http.server.ThreadingHTTPServer(("localhost", port), lambda *args: Handler(*args, directory=site))
        print(f"The site is at http://localhost:{port} until you press Ctrl+C here")
        webbrowser.open(f"http://localhost:{port}")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("site", nargs="?", default="_site", type=pathlib.Path,
                        help="where to leave it (default: _site)")
    parser.add_argument("--serve", action="store_true", help="try it on this computer")
    parser.add_argument("--port", type=int, default=8000, help="with --serve (default: 8000)")
    args = parser.parse_args()
    if args.serve:
        serve(args.port)
    else:
        build(args.site)
        print(f"The site is in {args.site}")
