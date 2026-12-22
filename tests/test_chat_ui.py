import asyncio
import unittest
from unittest.mock import patch

from portfolio_chat.chat_ui import ChatUIController


class ChatUIControllerTests(unittest.IsolatedAsyncioTestCase):
  def test_requires_an_ipython_session(self) -> None:
    from portfolio_chat.chat_ui import create_chat_ui

    with patch("portfolio_chat.chat_ui.get_ipython", return_value=None):
      with self.assertRaisesRegex(RuntimeError, "from a Jupyter notebook"):
        create_chat_ui()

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
