import asyncio
import unittest
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any
from unittest.mock import patch

import ipywidgets as widgets

from portfolio_chat.chat_ui import (
  ChatUIController,
  build_prompt_with_transcripts,
)


def make_uploaded_file(name: str, text: str) -> dict[str, Any]:
  content = memoryview(text.encode("utf-8"))
  return {
      "name": name,
      "type": "text/markdown",
      "size": len(content),
      "last_modified": datetime(2026, 1, 1, tzinfo=UTC),
      "content": content,
  }


class ChatUIControllerTests(unittest.IsolatedAsyncioTestCase):
  def test_prompt_without_transcripts_is_unchanged(self) -> None:
    prompt, filenames = build_prompt_with_transcripts("Hello.", ())

    self.assertEqual(prompt, "Hello.")
    self.assertEqual(filenames, ())

  def test_builds_context_from_multiple_transcripts(self) -> None:
    prompt, filenames = build_prompt_with_transcripts(
        "Continue from where we left off.",
        (
            {"name": "first.md", "content": memoryview(b"First discussion")},
            {"name": "second.MD", "content": b"Second discussion"},
        ),
    )

    self.assertEqual(filenames, ("first.md", "second.MD"))
    self.assertIn("Continue from where we left off.", prompt)
    self.assertIn("First discussion", prompt)
    self.assertIn("Second discussion", prompt)
    self.assertIn("historical context", prompt)

  def test_rejects_non_markdown_transcripts(self) -> None:
    with self.assertRaisesRegex(ValueError, r"Only \.md"):
      build_prompt_with_transcripts(
          "Continue.",
          ({"name": "transcript.txt", "content": b"History"},),
      )

  def test_rejects_non_utf8_transcripts(self) -> None:
    with self.assertRaisesRegex(ValueError, "UTF-8"):
      build_prompt_with_transcripts(
          "Continue.",
          ({"name": "transcript.md", "content": b"\xff"},),
      )

  def test_requires_an_ipython_session(self) -> None:
    from portfolio_chat.chat_ui import create_chat_ui

    with (
        patch("portfolio_chat.chat_ui.get_ipython", return_value=None),
        self.assertRaisesRegex(RuntimeError, "from a Jupyter notebook"),
    ):
      create_chat_ui()

  async def test_submit_queues_transcripts_and_clears_upload(self) -> None:
    received_prompts: list[str] = []
    prompt_received = asyncio.Event()
    release_chat = asyncio.Event()

    async def capture_prompt(
        input_provider: Callable[[], Awaitable[str]],
        **_: object,
    ) -> None:
      received_prompts.append(await input_provider())
      prompt_received.set()
      await release_chat.wait()

    with patch(
        "portfolio_chat.chat_ui.chat_engine.run_chat_loop",
        new=capture_prompt,
    ):
      controller = ChatUIController()
      await asyncio.sleep(0)
      self.assertIsInstance(controller.query, widgets.Textarea)
      self.assertEqual(controller.query.rows, 4)
      self.assertEqual(controller.query.layout.height, "100px")
      self.assertEqual(controller.query.layout.width, "100%")
      self.assertIn("user-select: text", controller.selection_styles.value)
      input_section = controller.widget.children[-1]
      self.assertIsInstance(input_section, widgets.VBox)
      self.assertIs(input_section.children[0], controller.query)
      self.assertEqual(
          input_section.children[1].children,
          (controller.send_button, controller.stop_button),
      )
      controller.transcript_upload.value = (
          make_uploaded_file("prior-chat.md", "Previous topic"),
      )
      controller.query.value = "Continue the earlier discussion."
      await asyncio.sleep(0)
      self.assertFalse(prompt_received.is_set())
      controller.send_button.click()
      await asyncio.wait_for(prompt_received.wait(), timeout=1)

    self.assertIn("Previous topic", received_prompts[0])
    self.assertIn("Continue the earlier discussion.", received_prompts[0])
    self.assertEqual(controller.transcript_upload.value, ())
    self.assertEqual(controller.pending_transcripts, [])
    self.assertEqual(controller.transcript_list.children, ())

    controller.task.cancel()
    await asyncio.gather(controller.task, return_exceptions=True)

  async def test_uploaded_transcripts_are_listed_and_removable(self) -> None:
    async def wait_for_cancellation(**_: object) -> None:
      await asyncio.Event().wait()

    with patch(
        "portfolio_chat.chat_ui.chat_engine.run_chat_loop",
        new=wait_for_cancellation,
    ):
      controller = ChatUIController()
      await asyncio.sleep(0)
      controller.transcript_upload.value = (
          make_uploaded_file("first.md", "First"),
          make_uploaded_file("second.md", "Second"),
      )

    self.assertIn(controller.transcript_list, controller.widget.children)
    self.assertEqual(
        tuple(
            row.children[0].value
            for row in controller.transcript_list.children
        ),
        ("first.md", "second.md"),
    )
    self.assertEqual(controller.transcript_upload.value, ())
    controller.transcript_list.children[0].children[1].click()
    self.assertEqual(
        tuple(file["name"] for file in controller.pending_transcripts),
        ("second.md",),
    )
    self.assertEqual(len(controller.transcript_list.children), 1)

    controller.task.cancel()
    await asyncio.gather(controller.task, return_exceptions=True)

  async def test_transcript_upload_batches_accumulate(self) -> None:
    async def wait_for_cancellation(**_: object) -> None:
      await asyncio.Event().wait()

    with patch(
        "portfolio_chat.chat_ui.chat_engine.run_chat_loop",
        new=wait_for_cancellation,
    ):
      controller = ChatUIController()
      await asyncio.sleep(0)
      controller.transcript_upload.value = (
          make_uploaded_file("first.md", "First"),
      )
      controller.transcript_upload.value = (
          make_uploaded_file("second.md", "Second"),
      )

    self.assertEqual(
        tuple(file["name"] for file in controller.pending_transcripts),
        ("first.md", "second.md"),
    )
    self.assertEqual(
        tuple(
            row.children[0].value
            for row in controller.transcript_list.children
        ),
        ("first.md", "second.md"),
    )

    controller.task.cancel()
    await asyncio.gather(controller.task, return_exceptions=True)

  async def test_each_controller_owns_its_widgets_queue_and_task(self) -> None:
    async def wait_for_cancellation(**_: object) -> None:
      await asyncio.Event().wait()

    with patch(
        "portfolio_chat.chat_ui.chat_engine.run_chat_loop",
        new=wait_for_cancellation,
    ):
      first = ChatUIController()
      second = ChatUIController()

    self.assertIsNot(first.widget, second.widget)
    self.assertIsNot(first.prompt_queue, second.prompt_queue)
    self.assertIsNot(first.task, second.task)

    first.task.cancel()
    second.task.cancel()
    await asyncio.gather(first.task, second.task, return_exceptions=True)
