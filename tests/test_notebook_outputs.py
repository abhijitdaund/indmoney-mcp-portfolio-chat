import unittest
from pathlib import Path

import nbformat


class NotebookOutputTests(unittest.TestCase):
  def test_chat_notebook_has_no_saved_code_cell_outputs(self) -> None:
    notebook_path = Path(__file__).resolve().parents[1] / "chat.ipynb"
    notebook = nbformat.read(notebook_path, as_version=4)

    for cell_index, cell in enumerate(notebook.cells):
      if cell.cell_type == "code":
        with self.subTest(cell_index=cell_index):
          self.assertEqual(cell.outputs, [])
          self.assertIsNone(cell.execution_count)
