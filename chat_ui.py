import asyncio
from html import escape
import traceback

import ipywidgets as widgets
from IPython import get_ipython
from IPython.display import Markdown

import chat_engine

_chat_task: asyncio.Task[None] | None = None
_chat_ui: widgets.VBox | None = None


def create_chat_ui() -> widgets.VBox:
  global _chat_task, _chat_ui

  if get_ipython() is None:
    raise RuntimeError("Run create_chat_ui() from a Jupyter notebook.")
  if _chat_task is not None and not _chat_task.done():
    if _chat_ui is None:
      raise RuntimeError("The chat session is already running.")
    return _chat_ui

  prompt_queue: asyncio.Queue[str] = asyncio.Queue()
  status = widgets.HTML(value="Connecting to INDmoney MCP...")
  output = widgets.Output(
      layout=widgets.Layout(
          border="1px solid #ccc",
          max_height="400px",
          overflow="auto",
      )
  )
  query = widgets.Text(
      description="You:",
      placeholder="Type a message and press Enter",
      layout=widgets.Layout(flex="1 1 auto"),
  )
  send_button = widgets.Button(
      description="Send",
      button_style="primary",
      disabled=True,
  )
  stop_button = widgets.Button(description="Stop")

  async def next_prompt() -> str:
    status.value = "Connected to INDmoney MCP. Enter a message."
    send_button.disabled = False
    message = await prompt_queue.get()
    status.value = "Model is processing your message..."
    return message

  def show_response(text: str) -> None:
    output.append_display_data(Markdown(text))
    status.value = "Connected to INDmoney MCP. Enter a message."
    send_button.disabled = False

  def submit_message(_: widgets.Button) -> None:
    message = query.value.strip()
    if not message or send_button.disabled:
      return
    output.append_display_data(Markdown(f"**You:** {message}"))
    query.value = ""
    send_button.disabled = True
    status.value = "Model is processing your message..."
    prompt_queue.put_nowait(message)

  def submit_from_text(_: widgets.Text) -> None:
    submit_message(send_button)

  def stop_chat(_: widgets.Button) -> None:
    send_button.disabled = True
    stop_button.disabled = True
    status.value = "Closing the MCP connection..."
    prompt_queue.put_nowait("exit")

  def chat_finished(task: asyncio.Task[None]) -> None:
    send_button.disabled = True
    stop_button.disabled = True
    if task.cancelled():
      status.value = "Chat stopped."
      return

    error = task.exception()
    if error is not None:
      error_traceback = "".join(traceback.format_exception(error))
      output.append_stderr(error_traceback)
      print(error_traceback, flush=True)
      status.value = (
          "<span style='color:#b00020'>Chat stopped: "
          f"{escape(str(error))}. Full traceback is in the cell output.</span>"
      )
    else:
      status.value = "MCP connection closed."

  send_button.on_click(submit_message)
  query.on_submit(submit_from_text)
  stop_button.on_click(stop_chat)

  _chat_ui = widgets.VBox(
      [
          status,
          output,
          widgets.HBox([query, send_button, stop_button]),
      ]
  )
  _chat_task = asyncio.create_task(
      chat_engine.run_chat_loop(
          input_provider=next_prompt,
          response_handler=show_response,
      )
  )
  _chat_task.add_done_callback(chat_finished)
  return _chat_ui
