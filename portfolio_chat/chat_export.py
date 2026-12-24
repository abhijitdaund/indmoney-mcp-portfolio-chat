from datetime import datetime
from pathlib import Path

import ipywidgets as widgets


def export_chat(
    chat_widget: widgets.VBox,
    export_dir: str | Path = "chat_exports",
) -> Path:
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
  filename = f"chat-export-{export_time:%Y%m%d-%H%M%S}.md"
  export_path = export_directory / filename
  export_path.write_text("\n\n---\n\n".join(parts), encoding="utf-8")
  print(f"Saved to: {export_path.resolve()}")
  return export_path
