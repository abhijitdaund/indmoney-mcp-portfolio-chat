import contextlib
import io
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

import ipywidgets as widgets
from IPython.display import Markdown

from portfolio_chat.chat_export import export_chat


class ChatExportTests(unittest.TestCase):
  @patch("portfolio_chat.chat_export.datetime")
  def test_exports_rendered_chat_to_markdown(
      self,
      datetime_mock: MagicMock,
  ) -> None:
    fixed_time = datetime(2026, 12, 23, 1, 2, 3)
    datetime_mock.now.return_value = fixed_time
    output = widgets.Output()
    output.append_display_data(Markdown("**You:** Hello"))
    output.append_display_data(Markdown("Hi there"))
    chat_widget = widgets.VBox([output])

    with tempfile.TemporaryDirectory() as temporary_directory:
      export_root = Path(temporary_directory) / "chat_exports"
      with contextlib.redirect_stdout(io.StringIO()):
        export_path = export_chat(chat_widget, export_root)

      content = export_path.read_text(encoding="utf-8")

    self.assertEqual(export_path.parent, export_root / "2026-12-23")
    self.assertEqual(export_path.name, "chat-export-20261223-010203.md")
    self.assertEqual(content, "**You:** Hello\n\n---\n\nHi there")

  def test_rejects_widget_without_output_area(self) -> None:
    with self.assertRaisesRegex(ValueError, "does not contain an output area"):
      export_chat(widgets.VBox([]))
