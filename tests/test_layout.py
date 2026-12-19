"""Local geometry fallback checks. Run from the repo with python tests/test_layout.py."""
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pymupdf
from integration_backend import check_layout, make_layout_sample

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


class LayoutFallback(unittest.TestCase):
    def test_without_model(self):
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, FASTREAD_DATA_DIR=folder):
            import server

            path = Path(folder) / "columns.pdf"
            make_layout_sample(path)
            with patch.object(server, "cached_layout_model", return_value=None):
                rows = server.extract_paragraphs(path, "en")
            for row in rows:
                row["translation"] = row["source"]
            check_layout(rows, path)
            self.assertEqual(sum(r.get("kind") == "figure" for r in rows), 2)

            # An extra cell makes the grid ambiguous. Keep the source crop.
            with pymupdf.open(path) as doc:
                page = doc[0]
                page.insert_text((52, 333), "extra", fontsize=8)
                self.assertIsNone(server.table_cells(page, pymupdf.Rect(44, 264, 284, 344)))


if __name__ == "__main__":
    unittest.main()
