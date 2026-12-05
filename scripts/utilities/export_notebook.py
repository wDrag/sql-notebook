#!/usr/bin/env python3
"""Export saved notebook content without executing cells or changing the source."""

from __future__ import annotations

import argparse
from copy import deepcopy
from pathlib import Path
import re
import sys
import tempfile


# Strip only a standalone SQL cell magic. Connection/options/capture arguments
# carry meaning, so keep those headers visible instead of silently losing them.
SQL_MAGIC = re.compile(r"\A%%sql[ \t]*(?:\r?\n|\Z)")


def is_hidden_cell(cell):
    if "hide_cell" in cell.get("metadata", {}).get("tags", []):
        return True
    first, _, body = cell.source.partition("\n")
    if cell.cell_type == "markdown":
        return first.strip() == "<!-- hide_cell -->"
    if cell.cell_type != "code":
        return False
    if first.split(maxsplit=1)[:1] == ["%%sql"]:
        return body.partition("\n")[0].strip() in {"-- hide_cell", "# hide_cell"}
    return first.strip() == "# hide_cell"


def prepare_notebook(notebook):
    """Return a cleaned copy, preserving SQL, outputs, and non-SQL magics."""
    prepared = deepcopy(notebook)
    prepared.cells = [
        cell for cell in prepared.cells
        if not is_hidden_cell(cell)
    ]
    for cell in prepared.cells:
        if cell.cell_type == "code":
            cell.source = SQL_MAGIC.sub("", cell.source, count=1)
    return prepared


def notebook_to_html(notebook, notebook_dir: Path) -> str:
    """Render the saved cells and outputs; never connect to a database."""
    from nbconvert import HTMLExporter

    exporter = HTMLExporter()
    html, _ = exporter.from_notebook_node(
        prepare_notebook(notebook),
        resources={"metadata": {"path": str(notebook_dir)}},
    )
    return html


def render_pdf(
    html: str, notebook_dir: Path, output_path: Path, *, stylesheet: Path | None = None
) -> None:
    """Resolve local images relative to the notebook, regardless of cwd."""
    try:
        from weasyprint import HTML
    except (ImportError, OSError) as exc:
        raise RuntimeError(
            "PDF rendering requires WeasyPrint and its native libraries. "
            "Install requirements-pdf.txt and follow the platform setup in README.md."
        ) from exc

    document = HTML(string=html, base_url=str(notebook_dir))
    if stylesheet is None:
        document.write_pdf(str(output_path))
    else:
        from weasyprint import CSS

        document.write_pdf(str(output_path), stylesheets=[CSS(filename=str(stylesheet))])


def export_notebook(
    input_path: str | Path, output_path: str | Path, *, stylesheet: str | Path | None = None
) -> Path:
    """Atomically replace the PDF only after a successful render."""
    source = Path(input_path).expanduser().resolve()
    destination = Path(output_path).expanduser().resolve()
    if source.suffix.lower() != ".ipynb":
        raise ValueError("Input must be an .ipynb notebook.")
    if not source.is_file():
        raise FileNotFoundError(f"Notebook does not exist: {source}")
    if destination.suffix.lower() != ".pdf":
        raise ValueError("Output must have a .pdf extension.")
    if stylesheet is not None:
        stylesheet = Path(stylesheet).expanduser().resolve()
        if not stylesheet.is_file():
            raise FileNotFoundError(f"Stylesheet does not exist: {stylesheet}")

    import nbformat

    try:
        notebook = nbformat.read(source, as_version=4)
        nbformat.validate(notebook)
    except nbformat.ValidationError as exc:
        raise ValueError(f"Invalid notebook structure: {exc.message}") from exc
    except (AttributeError, KeyError, TypeError) as exc:
        raise ValueError("Invalid notebook structure: expected a notebook JSON object.") from exc
    html = notebook_to_html(notebook, source.parent)
    destination.parent.mkdir(parents=True, exist_ok=True)
    # Use the destination filesystem so replace is atomic. Close before handing
    # the path to WeasyPrint: Windows forbids reopening a NamedTemporaryFile.
    with tempfile.NamedTemporaryFile(
        dir=destination.parent, prefix=f".{destination.stem}-", suffix=".pdf",
        delete=False,
    ) as temporary:
        temporary_path = Path(temporary.name)
    try:
        if stylesheet is None:
            render_pdf(html, source.parent, temporary_path)
        else:
            render_pdf(html, source.parent, temporary_path, stylesheet=stylesheet)
        temporary_path.replace(destination)
    finally:
        temporary_path.unlink(missing_ok=True)
    return destination


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", type=Path, help="saved .ipynb notebook")
    parser.add_argument("output", type=Path, help="destination .pdf file")
    parser.add_argument("--stylesheet", type=Path, help="optional print CSS file")
    args = parser.parse_args(argv)
    try:
        destination = export_notebook(args.input, args.output, stylesheet=args.stylesheet)
    except ImportError as exc:
        print(
            f"Export failed: missing PDF dependency ({exc}). "
            "Install with: python scripts/setup/manage.py install --pdf",
            file=sys.stderr,
        )
        return 1
    except (OSError, ValueError, RuntimeError) as exc:
        print(f"Export failed: {exc}", file=sys.stderr)
        return 1
    print(f"Export complete: {destination}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
