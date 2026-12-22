import asyncio
from html import escape
import traceback
from typing import Any

import ipywidgets as widgets
from IPython import get_ipython
from IPython.display import Markdown

from . import chat_engine


class ChatUIController:
  def __init__(self) -> None:
    self.prompt_queue: asyncio.Queue[str] = asyncio.Queue()
    self.status = widgets.HTML(value="Connecting to INDmoney MCP...")
    self.output = widgets.Output(
        layout=widgets.Layout(
            border="1px solid #ccc",
            max_height="400px",
            overflow="auto",
        )
    )
    self.query = widgets.Text(
        description="You:",
        placeholder="Type a message and press Enter",
        layout=widgets.Layout(flex="1 1 auto"),
        continuous_update=False,
    )
    self.send_button = widgets.Button(
        description="Send",
        button_style="primary",
        disabled=True,
    )
    self.stop_button = widgets.Button(description="Stop")
    self.widget = widgets.VBox(
        [
            self.status,
            self.output,
            widgets.HBox([self.query, self.send_button, self.stop_button]),
        ]
    )

    self.send_button.on_click(self.submit_message)
    self.query.observe(self.submit_from_text, names="value")
    self.stop_button.on_click(self.stop_chat)

    self.task = asyncio.create_task(
        chat_engine.run_chat_loop(
            input_provider=self.next_prompt,
            response_handler=self.show_response,
        )
    )
    self.task.add_done_callback(self.chat_finished)

  async def next_prompt(self) -> str:
    self.status.value = "Connected to INDmoney MCP. Enter a message."
    self.send_button.disabled = False
    message = await self.prompt_queue.get()
    self.status.value = "Model is processing your message..."
    return message

  def show_response(self, text: str) -> None:
    self.output.append_display_data(Markdown(text))
    self.status.value = "Connected to INDmoney MCP. Enter a message."
    self.send_button.disabled = False

  def submit_message(self, _: widgets.Button) -> None:
    message = self.query.value.strip()
    if not message or self.send_button.disabled:
      return
    self.output.append_display_data(Markdown(f"**You:** {message}"))
    self.query.value = ""
    self.send_button.disabled = True
    self.status.value = "Model is processing your message..."
    self.prompt_queue.put_nowait(message)

  def submit_from_text(self, _: dict[str, Any]) -> None:
    self.submit_message(self.send_button)

  def stop_chat(self, _: widgets.Button) -> None:
    self.send_button.disabled = True
    self.stop_button.disabled = True
    self.status.value = "Closing the MCP connection..."
    self.prompt_queue.put_nowait("exit")

  def chat_finished(self, task: asyncio.Task[None]) -> None:
    self.send_button.disabled = True
    self.stop_button.disabled = True
    if task.cancelled():
      self.status.value = "Chat stopped."
      return

    error = task.exception()
    if error is not None:
      error_traceback = "".join(traceback.format_exception(error))
      self.output.append_stderr(error_traceback)
      print(error_traceback, flush=True)
      self.status.value = (
          "<span style='color:#b00020'>Chat stopped: "
          f"{escape(str(error))}. Full traceback is in the cell output.</span>"
      )
    else:
      self.status.value = "MCP connection closed."


def create_chat_ui() -> widgets.VBox:
  if get_ipython() is None:
    raise RuntimeError("Run create_chat_ui() from a Jupyter notebook.")
  return ChatUIController().widget
