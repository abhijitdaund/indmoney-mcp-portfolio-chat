import contextlib
import io
import tempfile
import unittest
from pathlib import Path

import ipywidgets as widgets
from IPython.display import Markdown

from portfolio_chat.chat_export import export_chat


class ChatExportTests(unittest.TestCase):
  def test_exports_rendered_chat_to_markdown(self) -> None:
    output = widgets.Output()
    output.append_display_data(Markdown("**You:** Hello"))
    output.append_display_data(Markdown("Hi there"))
    chat_widget = widgets.VBox([output])

    with tempfile.TemporaryDirectory() as temporary_directory:
      export_directory = Path(temporary_directory) / "chat_exports"
      with contextlib.redirect_stdout(io.StringIO()):
        export_path = export_chat(chat_widget, export_directory)

      content = export_path.read_text(encoding="utf-8")

    self.assertEqual(export_path.parent, export_directory)
    self.assertTrue(export_path.name.startswith("chat-export-"))
    self.assertEqual(content, "**You:** Hello\n\n---\n\nHi there")

  def test_rejects_widget_without_output_area(self) -> None:
    with self.assertRaisesRegex(ValueError, "does not contain an output area"):
      export_chat(widgets.VBox([]))
