import contextlib
import io
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

import ipywidgets as widgets
from IPython.display import Markdown

from portfolio_chat.chat_export import create_export_dialog, export_chat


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

  @patch("portfolio_chat.chat_export.datetime")
  def test_filename_suffix_for_optional_label_cases(
      self,
      datetime_mock: MagicMock,
  ) -> None:
    datetime_mock.now.return_value = datetime(2026, 12, 24, 17, 9, 49)
    output = widgets.Output()
    chat_widget = widgets.VBox([output])
    base_filename = "chat-export-20261224-170949"
    cases = (
        (None, f"{base_filename}.md"),
        ("", f"{base_filename}.md"),
        ("   ", f"{base_filename}.md"),
        ("us_stock", f"{base_filename}_us_stock.md"),
        ("us stock", f"{base_filename}_us_stock.md"),
        ("  us   stock  ", f"{base_filename}_us_stock.md"),
        ("_us_stock", f"{base_filename}__us_stock.md"),
    )

    with tempfile.TemporaryDirectory() as temporary_directory:
      with contextlib.redirect_stdout(io.StringIO()):
        for index, (label, expected_filename) in enumerate(cases):
          with self.subTest(label=label):
            export_path = export_chat(
                chat_widget,
                Path(temporary_directory) / str(index),
                label=label,
            )
            self.assertEqual(export_path.name, expected_filename)

  def test_rejects_unsafe_label(self) -> None:
    with self.assertRaisesRegex(ValueError, "only letters, numbers"):
      export_chat(widgets.VBox([widgets.Output()]), label="../us_stock")

  @patch("portfolio_chat.chat_export.datetime")
  def test_export_dialog_supports_export_and_skip(
      self,
      datetime_mock: MagicMock,
  ) -> None:
    datetime_mock.now.return_value = datetime(2026, 12, 24, 17, 9, 49)
    output = widgets.Output()
    output.append_display_data(Markdown("Chat content"))
    chat_widget = widgets.VBox([output])

    with tempfile.TemporaryDirectory() as temporary_directory:
      export_root = Path(temporary_directory)
      labeled_prompt = create_export_dialog(
          chat_widget,
          export_root / "labeled",
      )
      label_input = labeled_prompt.children[2]
      export_button = labeled_prompt.children[3].children[0]
      self.assertIn(
          "chat-export-label-input",
          labeled_prompt.children[0].value,
      )
      label_input.value = "us_stock"
      with contextlib.redirect_stdout(io.StringIO()):
        export_button.click()

      labeled_path = (
          export_root
          / "labeled"
          / "2026-12-24"
          / "chat-export-20261224-170949_us_stock.md"
      )
      self.assertTrue(labeled_path.is_file())
      self.assertIn("Saved to:", labeled_prompt.children[4].value)

      skipped_prompt = create_export_dialog(
          chat_widget,
          export_root / "skipped",
      )
      skipped_prompt.children[2].value = "ignored_label"
      skip_button = skipped_prompt.children[3].children[1]
      with contextlib.redirect_stdout(io.StringIO()):
        skip_button.click()

      skipped_path = (
          export_root
          / "skipped"
          / "2026-12-24"
          / "chat-export-20261224-170949.md"
      )
      self.assertTrue(skipped_path.is_file())
      self.assertIn("Saved to:", skipped_prompt.children[4].value)
