# Chat application flow

## How the files fit together

There are two ways to start the chat. Both use the same chat engine.

```mermaid
flowchart LR
    terminalUser[Terminal user] -->|uv run main.py| main[main.py]
    main -->|asyncio.run run_chat_loop| engine[chat_engine.py]

    notebookUser[Notebook user] -->|Run the notebook cell| notebook[chat.ipynb]
    notebook -->|create_chat_ui| ui[chat_ui.py]
    ui -->|run_chat_loop with input and response callbacks| engine

    engine -->|OAuth and MCP tool calls| indmoney[INDmoney MCP server]
    engine -->|prompt and available tool schemas| gemini[Gemini API]
```

| File | Responsibility |
| --- | --- |
| [`main.py`](./main.py) | Terminal entry point. Starts the engine with terminal input and output. |
| [`chat_engine.py`](./chat_engine.py) | Shared Gemini/MCP orchestration, conversation history, tool execution, and connection lifecycle. |
| [`chat_ui.py`](./chat_ui.py) | Creates the notebook widgets, queues user messages, and renders responses as Markdown. |
| [`chat.ipynb`](./chat.ipynb) | User-facing notebook entry point. Creates and displays the widget. |

## Example: “Fetch my portfolio”

```mermaid
sequenceDiagram
    actor User
    participant NB as chat.ipynb
    participant UI as chat_ui.py
    participant Engine as chat_engine.py
    participant Gemini
    participant MCP as INDmoney MCP

    NB->>UI: create_chat_ui()
    UI->>Engine: run_chat_loop(next_prompt, show_response)
    User->>UI: "Fetch my portfolio"
    UI->>UI: submit_message() puts query in queue
    Engine->>UI: next_prompt() returns queued query
    Engine->>Gemini: generate_content(query + tool descriptions)
    Gemini-->>Engine: Tool call (e.g. networth_snapshot)
    Engine->>MCP: session.call_tool(tool_name, arguments)
    MCP-->>Engine: Portfolio data
    Engine->>Gemini: generate_content(tool result)
    Gemini-->>Engine: Final portfolio summary
    Engine->>UI: show_response(summary)
    UI-->>User: Render summary as Markdown
```

The notebook creates one background chat task. The engine opens the MCP session
once and keeps it open while it waits for questions, so tool calls and follow-up
questions reuse that session. The cycle ends when the user presses **Stop**;
the UI queues `exit`, and the engine closes the session.

`main.py` is not part of this notebook flow; it starts the same engine for
terminal input and output.
