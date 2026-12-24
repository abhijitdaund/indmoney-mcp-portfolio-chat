# Chat application flow

## How the files fit together

There are two ways to start the chat. Both use the same chat engine.

```mermaid
flowchart LR
    terminalUser[Terminal user] -->|uv run main.py| main[main.py]
    main -->|asyncio.run run_chat_loop| engine[portfolio_chat/chat_engine.py]

    notebookUser[Notebook user] -->|Run the notebook cell| notebook[chat.ipynb]
    notebook -->|create_chat_ui| ui[portfolio_chat/chat_ui.py]
    notebook -->|export_chat| export[portfolio_chat/chat_export.py]
    ui -->|run_chat_loop with input and response callbacks| engine
    notebookUser -->|Prompt and optional .md transcripts| ui

    engine -->|connected_mcp_session| client[portfolio_chat/mcp_client.py]
    engine -->|command dispatch| commands[portfolio_chat/chat_commands.py]
    engine -->|MCP tools| tools[portfolio_chat/mcp_tools.py]
    client --> auth
    client --> indmoney[INDmoney MCP server]
    tools --> indmoney
    engine -->|prompt and available tool schemas| model[Model API]
    engine -->|create_chat_model| modelFactory[portfolio_chat/model_factory.py]
    modelFactory -->|provider configuration| config[portfolio_chat/config.py]
```

| File | Responsibility |
| --- | --- |
| [`main.py`](./main.py) | Terminal entry point. Starts the engine with terminal input and output. |
| [`portfolio_chat/config.py`](./portfolio_chat/config.py) | Resolves provider-specific and generic model settings from the environment. |
| [`portfolio_chat/model_factory.py`](./portfolio_chat/model_factory.py) | Creates the configured LangChain chat model. |
| [`portfolio_chat/mcp_auth.py`](./portfolio_chat/mcp_auth.py) | Handles INDmoney OAuth and securely persists OAuth credentials. |
| [`portfolio_chat/mcp_client.py`](./portfolio_chat/mcp_client.py) | Owns the initialized MCP connection lifecycle. |
| [`portfolio_chat/mcp_tools.py`](./portfolio_chat/mcp_tools.py) | Adapts MCP tools and input schemas to LangChain tools. |
| [`portfolio_chat/chat_commands.py`](./portfolio_chat/chat_commands.py) | Parses and handles `/tools`, `/reset`, and exit commands. |
| [`portfolio_chat/chat_engine.py`](./portfolio_chat/chat_engine.py) | Coordinates conversation history, model/tool calls, and the MCP session. |
| [`portfolio_chat/chat_ui.py`](./portfolio_chat/chat_ui.py) | Creates notebook widgets, accumulates transcript uploads across selections, lists and removes selected files, validates and attaches Markdown transcripts to user prompts, queues messages, and renders responses as Markdown. |
| [`portfolio_chat/chat_export.py`](./portfolio_chat/chat_export.py) | Exports the notebook chat widget transcript to Markdown and provides the optional label/skip prompt. |
| [`chat.ipynb`](./chat.ipynb) | User-facing notebook entry point. Creates and displays the widget. |

## Example: “Fetch my portfolio”

```mermaid
sequenceDiagram
    actor User
    participant NB as chat.ipynb
    participant UI as portfolio_chat/chat_ui.py
    participant Engine as portfolio_chat/chat_engine.py
    participant Model
    participant MCP as INDmoney MCP

    NB->>UI: create_chat_ui()
    UI->>Engine: run_chat_loop(next_prompt, show_response)
    User->>UI: Select optional .md transcripts
    UI->>User: Show filenames with per-file remove controls
    User->>UI: "Fetch my portfolio"
    UI->>UI: Validate and decode transcripts
    UI->>UI: Queue prompt with transcript context
    Engine->>UI: next_prompt() returns queued message
    Engine->>Model: ainvoke(messages + bound MCP tools)
    Model-->>Engine: Tool call (e.g. networth_snapshot)
    Engine->>MCP: session.call_tool(tool_name, arguments)
    MCP-->>Engine: Portfolio data
    Engine->>Model: ainvoke(messages + tool result)
    Model-->>Engine: Final portfolio summary
    Engine->>UI: show_response(summary)
    UI-->>User: Render summary as Markdown
```

Uploaded transcript contents are included with that user message and remain in
the in-memory conversation history for follow-up turns. They are not written to
disk by the chat UI.

Each notebook widget owns its own background chat task and prompt queue. The
engine obtains an initialized MCP session from `mcp_client.py` and keeps it open
while it waits for questions, so tool calls and follow-up questions reuse that
session. The cycle ends when the user presses **Stop**; the UI queues `exit`,
and the connection context closes the session and its underlying transports.

`main.py` is not part of this notebook flow; it starts the same engine for
terminal input and output.

The notebook export cell displays a prompt for an optional filename label.
**Export** appends the label to the timestamped filename; **Skip label** or an
empty label exports without a suffix.
