"""Execute project notebooks against the local, versioned data."""
from argparse import ArgumentParser

import nbformat
from nbclient import NotebookClient

from .data import ROOT


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("prefix", nargs="*", help="Notebook prefixes, e.g. 01 03")
    args = parser.parse_args()
    paths = sorted((ROOT / "notebooks").glob("*.ipynb"))
    chosen = [path for path in paths if not args.prefix or any(path.name.startswith(p) for p in args.prefix)]
    if not chosen:
        parser.error("No notebooks match those prefixes")
    for path in chosen:
        print(f"Running {path.name}", flush=True)
        doc = nbformat.read(path, as_version=4)
        NotebookClient(
            doc, timeout=240, kernel_name="python3", resources={"metadata": {"path": str(ROOT)}}
        ).execute()
        nbformat.validate(doc)
        nbformat.write(doc, str(path))


if __name__ == "__main__":
    main()

