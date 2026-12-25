import re
from datetime import datetime
from html import escape
from pathlib import Path

import ipywidgets as widgets


def _label_suffix(label: str | None) -> str:
  if label is None or not label.strip():
    return ""

  normalized_label = label.strip()
  if re.fullmatch(r"[\w -]+", normalized_label) is None:
    raise ValueError(
        "Export label may contain only letters, numbers, spaces, "
        "underscores, and hyphens."
    )
  filename_label = "_".join(normalized_label.split())
  return f"_{filename_label}"


def export_chat(
    chat_widget: widgets.VBox,
    export_dir: str | Path = "chat_exports",
    label: str | None = None,
) -> Path:
  label_suffix = _label_suffix(label)
  output_widget = next(
      (
          child for child in chat_widget.children
          if isinstance(child, widgets.Output)
      ),
      None,
  )
  if output_widget is None:
    raise ValueError("The chat widget does not contain an output area.")

  parts = []
  for item in output_widget.outputs:
    data = item.get("data", {})
    text = data.get("text/markdown") or data.get("text/plain")
    if text:
      parts.append("".join(text) if isinstance(text, list) else text)
    elif item.get("output_type") == "stream":
      parts.append(item.get("text", ""))

  export_time = datetime.now()
  export_directory = Path(export_dir) / export_time.strftime("%Y-%m-%d")
  export_directory.mkdir(parents=True, exist_ok=True)
  filename = (
      f"chat-export-{export_time:%Y%m%d-%H%M%S}{label_suffix}.md"
  )
  export_path = export_directory / filename
  export_path.write_text("\n\n---\n\n".join(parts), encoding="utf-8")
  print(f"Saved to: {export_path.resolve()}")
  return export_path


def create_export_dialog(
    chat_widget: widgets.VBox,
    export_dir: str | Path = "chat_exports",
) -> widgets.VBox:
  label_input = widgets.Text(
      description="Label:",
      placeholder="Optional, e.g. us_stock",
      continuous_update=True,
      layout=widgets.Layout(width="100%"),
  )
  label_input.add_class("chat-export-label-input")
  selection_styles = widgets.HTML(
      value=(
          "<style>"
          ".chat-export-label-input, .chat-export-label-input * {"
          "user-select: text !important;"
          "-webkit-user-select: text !important;"
          "}"
          "</style>"
      ),
      layout=widgets.Layout(height="0px", overflow="hidden"),
  )
  export_button = widgets.Button(
      description="Export",
      button_style="primary",
  )
  skip_button = widgets.Button(description="Skip label")
  status = widgets.HTML()

  def save_with_label(label: str | None) -> None:
    try:
      export_path = export_chat(chat_widget, export_dir, label)
    except ValueError as error:
      status.value = (
          "<span style='color:#b00020'>"
          f"{escape(str(error))}</span>"
      )
      return

    status.value = f"Saved to: {escape(str(export_path.resolve()))}"
    label_input.disabled = True
    export_button.disabled = True
    skip_button.disabled = True

  export_button.on_click(lambda _: save_with_label(label_input.value))
  skip_button.on_click(lambda _: save_with_label(None))

  return widgets.VBox(
      [
          selection_styles,
          widgets.HTML("<b>Optional label for the export filename</b>"),
          label_input,
          widgets.HBox([export_button, skip_button]),
          status,
      ]
  )
