# INDmoney MCP Portfolio Chat

A Python chat client that answers portfolio questions using INDmoney MCP tools.
It supports a terminal chat and a Jupyter notebook chat with Markdown-rendered
responses. Both use the same chat engine and keep one MCP connection open for
the conversation.

> **Current model backend:** Google Gemini (`gemini-2.5-flash`). A
> provider-neutral LangChain integration is not implemented yet.

## Requirements

- Python 3.13
- [uv](https://docs.astral.sh/uv/)
- An INDmoney account with MCP access
- A Google Gemini API key

## Setup

From the project directory:

```bash
uv sync --locked
```

Create a `.env` file in the project directory and add your key:

```dotenv
GEMINI_API_KEY=your_gemini_api_key_here
```

Replace the placeholder with your key. `.env` is ignored by Git; do not commit
or share it.

## Run

**Terminal**

```bash
uv run main.py
```

**Notebook UI**

Open `chat.ipynb`, select the project’s Python 3.13 environment, and run its
code cell once. Enter questions in the chat widget; use **Stop** to close the
MCP session.

On first use, the app may open an INDmoney authorization page. It requests
`portfolio:read` and `market:read` scopes and stores OAuth credentials in
`~/.config/indmoney-mcp-portfolio-chat/`.

## Data and privacy

The app sends prompts and portfolio data returned by INDmoney MCP tools to
Google Gemini to generate answers. Run it only if you are comfortable with
that data flow.

## Project layout

- `main.py` — terminal entry point
- `chat_engine.py` — shared model and MCP orchestration
- `chat_ui.py` — notebook chat widget
- `chat.ipynb` — notebook entry point
- `ARCHITECTURE.md` — module and query-flow diagrams
