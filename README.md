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

Enable the local pre-push test hook once per clone:

```bash
git config core.hooksPath .githooks
```

The hook runs the test suite before each push and blocks the push if tests fail
or `uv` is unavailable. Git hooks can be bypassed with `git push --no-verify`;
use GitHub branch protection with required checks to prevent failing changes
from being merged into protected branches.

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
chat cell once. You can attach one or more `.md` conversation transcripts at
once or add them in separate selections; each selection is added to the pending
list. Filenames appear below the upload control, where you can remove files
before sending. Type or paste a message, then click **Send**; changing focus
does not submit it. The multiline message box spans the chat width, with
**Send** and **Stop** below it. Responses are selectable and copyable.
Transcript contents are retained in the conversation history as context for
follow-up questions.
Use **Stop** to close the MCP session. Run the separate export cell when you
want to save the visible conversation as a Markdown file under
`chat_exports/YYYY-MM-DD/`. The cell asks for an optional filename label:
click **Export** to include it, or **Skip label** to export without one. An
empty label also adds no suffix.

On first use, the app may open an INDmoney authorization page. It requests
`portfolio:read` and `market:read` scopes and stores OAuth credentials in
`~/.config/indmoney-mcp-portfolio-chat/`.

## Data and privacy

The app sends prompts and portfolio data returned by INDmoney MCP tools to the
selected model provider to generate answers. Run it only if you are comfortable
with that data flow.

## Project layout

- `main.py` — terminal entry point
- `portfolio_chat/config.py` — model provider configuration
- `portfolio_chat/model_factory.py` — LangChain model construction
- `portfolio_chat/mcp_auth.py` — INDmoney OAuth and credential storage
- `portfolio_chat/mcp_client.py` — initialized MCP connection lifecycle
- `portfolio_chat/mcp_tools.py` — MCP-to-LangChain tool adaptation
- `portfolio_chat/chat_commands.py` — shared chat command handling
- `portfolio_chat/chat_engine.py` — shared conversation and MCP orchestration
- `portfolio_chat/chat_ui.py` — notebook chat widget
- `portfolio_chat/chat_export.py` — notebook transcript export
- `chat.ipynb` — notebook entry point
- `ARCHITECTURE.md` — module and query-flow diagrams
