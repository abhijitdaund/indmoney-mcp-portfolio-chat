# INDmoney MCP Portfolio Chat

A Python chat client that answers portfolio questions using INDmoney MCP tools.
It supports a terminal chat and a Jupyter notebook chat with Markdown-rendered
responses. Both use the same chat engine and keep one MCP connection open for
the conversation.

The model orchestration uses LangChain's chat-model and tool interfaces. Google
Gemini is the default; OpenAI and Anthropic can also be selected. Other
LangChain model providers can be integrated by installing their provider
package and configuring the model.

## Requirements

- Python 3.13
- [uv](https://docs.astral.sh/uv/)
- An INDmoney account with MCP access
- API credentials for your selected model provider

## Setup

From the project directory:

```bash
uv sync --locked
```

Copy `.env.example` to `.env`. The default configuration uses Google Gemini:

```dotenv
MODEL_PROVIDER=google_genai
GEMINI_MODEL_NAME=gemini-2.5-flash
GEMINI_API_KEY=your_gemini_api_key
```

`MODEL_PROVIDER` selects the provider-specific model and key settings:

| `MODEL_PROVIDER` | Model variable | API key variable | Integration |
| --- | --- | --- | --- |
| `google_genai` | `GEMINI_MODEL_NAME` (defaults to `gemini-2.5-flash`) | `GEMINI_API_KEY` | Included |
| `openai` | `OPENAI_MODEL_NAME` (defaults to `gpt-6.1-sol`) | `OPENAI_API_KEY` | `uv sync --extra openai --locked` |
| `anthropic` | `ANTHROPIC_MODEL_NAME` (defaults to `claude-sonnet-4-6`) | `ANTHROPIC_API_KEY` | `uv sync --extra anthropic --locked` |

Set the model and key variables for the provider you choose. Optional
`MODEL_NAME` and `MODEL_API_KEY` values are generic fallbacks; provider-specific
values take precedence. Existing `GEMINI_API_KEY` setups continue to work.
`.env` is ignored by Git; do not commit or share it.

Other LangChain provider IDs include `azure_openai`, `bedrock_converse`,
`ollama`, `groq`, and `mistralai`. They require their corresponding LangChain
integration package and provider credentials; set `MODEL_NAME` and, when
applicable, `MODEL_API_KEY` for these providers.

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

The app sends prompts and portfolio data returned by INDmoney MCP tools to the
selected model provider to generate answers. Run it only if you are comfortable
with that data flow.

## Project layout

- `main.py` — terminal entry point
- `chat_engine.py` — shared model and MCP orchestration
- `chat_ui.py` — notebook chat widget
- `chat.ipynb` — notebook entry point
- `ARCHITECTURE.md` — module and query-flow diagrams
