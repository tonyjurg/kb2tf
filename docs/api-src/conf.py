from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "src"))

import kb2tf

project = "kb2tf"
author = "Tony Jurg"
release = kb2tf.__version__
version = release
extensions = ["sphinx.ext.autodoc", "sphinx.ext.autosummary", "sphinx.ext.viewcode"]
autosummary_generate = True
autodoc_typehints = "description"
templates_path = []
exclude_patterns = []
html_theme = "alabaster"
html_title = f"kb2tf API Reference {release}"
