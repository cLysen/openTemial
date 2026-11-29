"""openTemial: lokale Cloud für die Teemaschine Vorwerk Temial."""

import os
from importlib import metadata

# Einzige Quelle ist die Version in pyproject.toml (über die Paket-Metadaten).
try:
    __version__ = metadata.version("opentemial")
except metadata.PackageNotFoundError:          # z. B. direkt aus src/ ohne Installation
    __version__ = "0+unbekannt"

# Git-Commit des Images (Dockerfile: ARG REVISION), leer bei einer Installation ohne Docker
REVISION = os.environ.get("OPENTEMIAL_REVISION", "")[:12]


def version_text() -> str:
    """Version für Log und Anzeige, z. B. „0.2.0 (abc1234)“."""
    return f"{__version__} ({REVISION[:7]})" if REVISION else __version__
