import asyncio
import json
import os
import tempfile
import time
import webbrowser
from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import parse_qs, urlsplit

import httpx2
from dotenv import load_dotenv
from IPython import get_ipython
from IPython.display import Markdown, display
from langchain.chat_models import init_chat_model
from langchain_core.messages import (
    AIMessage,
    BaseMessage,
    HumanMessage,
    SystemMessage,
    ToolMessage,
)
from langchain_core.tools import StructuredTool
from mcp import ClientSession
from mcp.client.auth import OAuthClientProvider, TokenStorage
from mcp.client.streamable_http import StreamableHTTPError, streamable_http_client
from mcp.shared.auth import (
    AuthorizationCodeResult,
    OAuthClientInformationFull,
    OAuthClientMetadata,
    OAuthToken,
)
from mcp.shared.exceptions import MCPError
from pydantic import AnyUrl

load_dotenv()

INDMONEY_MCP_URL = "https://mcp.indmoney.com/mcp"
OAUTH_REDIRECT_HOST = "127.0.0.1"
OAUTH_REDIRECT_PORT = 8765
OAUTH_REDIRECT_PATH = "/callback"
OAUTH_REDIRECT_URI = (
    f"http://{OAUTH_REDIRECT_HOST}:{OAUTH_REDIRECT_PORT}{OAUTH_REDIRECT_PATH}"
)
OAUTH_SCOPES = "portfolio:read market:read"
EXIT_KEYWORDS = {"exit", "quit", "bye", ":q"}

MODEL_PROVIDER_SETTINGS = {
    "google_genai": {
        "model_env": "GEMINI_MODEL_NAME",
        "api_key_env": "GEMINI_API_KEY",
        "default_model": "gemini-2.5-flash",
    },
    "openai": {
        "model_env": "OPENAI_MODEL_NAME",
        "api_key_env": "OPENAI_API_KEY",
        "default_model": "gpt-6.1-sol",
    },
    "anthropic": {
        "model_env": "ANTHROPIC_MODEL_NAME",
        "api_key_env": "ANTHROPIC_API_KEY",
        "default_model": "claude-sonnet-4-6",
        "temperature": 0.2,
    },
}


class MCPToolSession(Protocol):
  async def call_tool(
      self,
      name: str,
      arguments: dict[str, Any],
  ) -> Any: ...


def create_chat_model():
  provider = os.environ.get("MODEL_PROVIDER", "google_genai").strip().lower()
  if not provider:
    raise RuntimeError("MODEL_PROVIDER must not be empty.")

  provider_settings = MODEL_PROVIDER_SETTINGS.get(provider)
  generic_model_name = os.environ.get("MODEL_NAME", "").strip()
  generic_api_key = os.environ.get("MODEL_API_KEY", "").strip()
  if provider_settings is None:
    model_name = generic_model_name
    api_key = generic_api_key
  else:
    model_env = provider_settings["model_env"]
    api_key_env = provider_settings["api_key_env"]
    model_name = (
        os.environ.get(model_env, "").strip()
        or generic_model_name
        or provider_settings.get("default_model", "")
    )
    api_key = os.environ.get(api_key_env, "").strip() or generic_api_key

  if not model_name:
    if provider_settings is None:
      raise RuntimeError(
          f"Set MODEL_NAME for model provider {provider!r}."
      )
    raise RuntimeError(
        f"Set {provider_settings['model_env']} or MODEL_NAME for provider "
        f"{provider!r}."
    )
  if api_key in {"your_provider_api_key", "your_gemini_api_key_here"}:
    raise RuntimeError("Replace the model API key placeholder with a valid key.")
  model_options: dict[str, Any] = {
      "model": model_name,
      "model_provider": provider,
  }
  if provider_settings is not None and "temperature" in provider_settings:
    model_options["temperature"] = provider_settings["temperature"]
  if api_key:
    model_options["api_key"] = api_key

  try:
    print(f"Initializing chat model {model_name!r} from provider {provider!r}... with temperature {model_options.get('temperature')}", flush=True)
    return init_chat_model(**model_options)
  except ImportError as exc:
    raise RuntimeError(
        f"LangChain integration for model provider {provider!r} is not "
        "installed. Add the provider's LangChain integration package."
    ) from exc


def build_mcp_tools(
    session: MCPToolSession,
    mcp_tools: list[Any],
) -> list[StructuredTool]:
  tools = []
  for mcp_tool in mcp_tools:
    name = mcp_tool.name
    schema = _normalize_tool_schema(
        dict(mcp_tool.input_schema or {"type": "object", "properties": {}})
    )
    schema.setdefault("type", "object")

    def make_executor(tool_name: str) -> Callable[..., Awaitable[str]]:
      async def execute(**arguments: Any) -> str:
        print(f"[MCP] Calling {tool_name} with {arguments}...", flush=True)
        tool_started = time.perf_counter()
        try:
          result = await session.call_tool(tool_name, arguments=arguments)
          result_text = extract_mcp_text(result)
          print(
              f"[MCP] {tool_name} completed in "
              f"{time.perf_counter() - tool_started:.1f}s "
              f"({len(result_text)} characters).",
              flush=True,
          )
          return result_text
        except (
            MCPError,
            StreamableHTTPError,
            TimeoutError,
            ConnectionError,
        ) as exc:
          print(f"[MCP] {tool_name} failed: {exc}", flush=True)
          return f"Tool error: {exc}"

      return execute

    tools.append(
        StructuredTool.from_function(
            coroutine=make_executor(name),
            name=name,
            description=mcp_tool.description or f"INDmoney MCP tool: {name}",
            args_schema=schema,
        )
    )
  return tools


def _normalize_tool_schema(schema: Any) -> Any:
  if isinstance(schema, dict):
    normalized = {
        key: _normalize_tool_schema(value)
        for key, value in schema.items()
    }
    enum_values = normalized.get("enum")
    if isinstance(enum_values, list) and "" in enum_values:
      normalized.pop("enum")
      allowed_values = ", ".join(json.dumps(value) for value in enum_values)
      enum_description = f"Allowed values: {allowed_values}."
      description = normalized.get("description")
      normalized["description"] = (
          f"{description} {enum_description}"
          if isinstance(description, str) and description
          else enum_description
      )
    return normalized
  if isinstance(schema, list):
    return [_normalize_tool_schema(value) for value in schema]
  return schema


def message_to_text(message: BaseMessage) -> str:
  content = message.content
  if isinstance(content, str):
    return content
  if isinstance(content, list):
    text_parts = []
    for block in content:
      if isinstance(block, str):
        text_parts.append(block)
      elif isinstance(block, Mapping) and isinstance(block.get("text"), str):
        text_parts.append(block["text"])
    return "\n".join(text_parts)
  return str(content)


async def run_model_turn(
    model: Any,
    messages: list[BaseMessage],
    tools_by_name: Mapping[str, Any],
) -> str:
  turn = 0
  while True:
    turn += 1
    print(
        f"[Model] Sending request (turn {turn}); waiting for response...",
        flush=True,
    )
    started = time.perf_counter()
    response = await model.ainvoke(messages)
    elapsed = time.perf_counter() - started
    messages.append(response)

    tool_calls = response.tool_calls if isinstance(response, AIMessage) else []
    print(
        f"[Model] Response received in {elapsed:.1f}s; "
        f"{len(tool_calls)} tool call(s).",
        flush=True,
    )
    if not tool_calls:
      return message_to_text(response)

    for call in tool_calls:
      name = call["name"]
      call_id = call.get("id")
      if not call_id:
        raise RuntimeError(f"Model tool call {name!r} did not include an ID.")
      tool = tools_by_name.get(name)
      if tool is None:
        result_text = f"Tool error: unknown MCP tool {name!r}."
        print(f"[MCP] {result_text}", flush=True)
      else:
        arguments = call.get("args", {})
        if not isinstance(arguments, dict):
          raise TypeError(f"Arguments for MCP tool {name!r} must be an object.")
        result_text = str(await tool.ainvoke(arguments))
      messages.append(
          ToolMessage(
              content=result_text,
              tool_call_id=call_id,
              name=name,
          )
      )

    print("[Model] Sending MCP results back to Model...\n", flush=True)


def extract_mcp_text(call_result) -> str:
  parts = []
  for item in call_result.content:
    if hasattr(item, "text") and item.text:
      parts.append(item.text)
    elif hasattr(item, "data"):
      parts.append(json.dumps(item.data))
    else:
      parts.append(str(item))
  return "\n".join(parts) if parts else "(empty response)"


def display_model_response(text: str) -> None:
  if get_ipython() is not None:
    display(Markdown(text))
  else:
    print(f"\nModel: {text}\n", flush=True)


class OAuthFileStorage(TokenStorage):
  """Persist OAuth credentials outside the project with owner-only permissions."""

  def __init__(self) -> None:
    config_dir = Path.home() / ".config" / "indmoney-mcp-portfolio-chat"
    config_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(config_dir, 0o700)
    self.path = config_dir / "oauth.json"

  def _read(self) -> dict[str, object]:
    try:
      content = self.path.read_text(encoding="utf-8")
    except FileNotFoundError:
      return {}

    try:
      data = json.loads(content)
    except json.JSONDecodeError as exc:
      raise RuntimeError("The saved INDmoney OAuth data is invalid.") from exc
    if not isinstance(data, dict):
      raise TypeError("The saved INDmoney OAuth data must be an object.")
    return data

  def _write(self, data: dict[str, object]) -> None:
    file_descriptor, temporary_path = tempfile.mkstemp(
        dir=self.path.parent,
        prefix=".oauth-",
    )
    try:
      os.fchmod(file_descriptor, 0o600)
      with os.fdopen(file_descriptor, "w", encoding="utf-8") as file:
        json.dump(data, file)
        file.flush()
        os.fsync(file.fileno())
      os.replace(temporary_path, self.path)
    finally:
      try:
        os.unlink(temporary_path)
      except FileNotFoundError:
        pass

  async def get_tokens(self) -> OAuthToken | None:
    data = self._read()
    token_data = data.get("tokens")
    return OAuthToken.model_validate(token_data) if token_data else None

  async def set_tokens(self, tokens: OAuthToken) -> None:
    data = self._read()
    data["tokens"] = tokens.model_dump(mode="json")
    self._write(data)

  async def get_client_info(self) -> OAuthClientInformationFull | None:
    data = self._read()
    client_data = data.get("client_info")
    return (
        OAuthClientInformationFull.model_validate(client_data)
        if client_data
        else None
    )

  async def set_client_info(
      self,
      client_info: OAuthClientInformationFull,
  ) -> None:
    data = self._read()
    data["client_info"] = client_info.model_dump(mode="json")
    self._write(data)


def create_oauth_provider() -> OAuthClientProvider:
  callback_result: asyncio.Future[AuthorizationCodeResult] | None = None
  callback_server: asyncio.Server | None = None

  async def send_callback_response(
      writer: asyncio.StreamWriter,
      status: str,
      message: str,
  ) -> None:
    body = (
        "<!doctype html><html><body><p>"
        f"{message}"
        "</p></body></html>"
    ).encode()
    writer.write(
        f"HTTP/1.1 {status}\r\n"
        "Content-Type: text/html; charset=utf-8\r\n"
        f"Content-Length: {len(body)}\r\n"
        "Connection: close\r\n\r\n".encode()
        + body
    )
    await writer.drain()

  async def handle_callback(
      reader: asyncio.StreamReader,
      writer: asyncio.StreamWriter,
  ) -> None:
    nonlocal callback_result
    try:
      request_line = await asyncio.wait_for(reader.readline(), timeout=10)
      await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), timeout=10)
      request_parts = request_line.decode("ascii").split()
      if len(request_parts) < 2:
        await send_callback_response(writer, "400 Bad Request", "Invalid callback.")
        return
      if request_parts[0] != "GET":
        await send_callback_response(
            writer,
            "405 Method Not Allowed",
            "Only GET callbacks are accepted.",
        )
        return

      request_url = urlsplit(request_parts[1])
      if request_url.path != OAUTH_REDIRECT_PATH:
        await send_callback_response(writer, "404 Not Found", "Not found.")
        return

      query = parse_qs(request_url.query)
      error = query.get("error", [None])[0]
      if error:
        if callback_result is not None and not callback_result.done():
          callback_result.set_exception(
              RuntimeError(f"INDmoney authorization failed: {error}")
          )
        await send_callback_response(
            writer,
            "400 Bad Request",
            "INDmoney authorization was not completed. You can close this tab.",
        )
        return

      code = query.get("code", [None])[0]
      if not code:
        if callback_result is not None and not callback_result.done():
          callback_result.set_exception(
              RuntimeError("INDmoney did not return an authorization code.")
          )
        await send_callback_response(
            writer,
            "400 Bad Request",
            "No authorization code was returned. You can close this tab.",
        )
        return

      if callback_result is not None and not callback_result.done():
        callback_result.set_result(
            AuthorizationCodeResult(
                code=code,
                state=query.get("state", [None])[0],
                iss=query.get("iss", [None])[0],
            )
        )
      await send_callback_response(
          writer,
          "200 OK",
          "INDmoney is connected. You can close this tab and return to the app.",
      )
    except (UnicodeDecodeError, asyncio.IncompleteReadError, TimeoutError, ValueError):
      await send_callback_response(writer, "400 Bad Request", "Invalid callback.")
    finally:
      writer.close()
      await writer.wait_closed()

  async def redirect_handler(authorization_url: str) -> None:
    nonlocal callback_result, callback_server
    callback_result = asyncio.get_running_loop().create_future()
    try:
      callback_server = await asyncio.start_server(
          handle_callback,
          OAUTH_REDIRECT_HOST,
          OAUTH_REDIRECT_PORT,
      )
    except OSError as exc:
      raise RuntimeError(
          f"Could not listen on {OAUTH_REDIRECT_HOST}:{OAUTH_REDIRECT_PORT} "
          "for the OAuth callback. Close the app using that port and retry."
      ) from exc

    print("Opening the INDmoney sign-in page in your browser...")
    opened = await asyncio.to_thread(webbrowser.open, authorization_url)
    if not opened:
      print(f"Open this URL to authorize: {authorization_url}")

  async def callback_handler() -> AuthorizationCodeResult:
    nonlocal callback_server
    if callback_result is None:
      raise RuntimeError("The INDmoney OAuth callback was not initialized.")
    try:
      return await asyncio.wait_for(callback_result, timeout=300)
    finally:
      if callback_server is not None:
        callback_server.close()
        await callback_server.wait_closed()
        callback_server = None

  return OAuthClientProvider(
      server_url=INDMONEY_MCP_URL,
      client_metadata=OAuthClientMetadata(
          client_name="INDmoney MCP Portfolio Chat",
          redirect_uris=[AnyUrl(OAUTH_REDIRECT_URI)],
          scope=OAUTH_SCOPES,
      ),
      storage=OAuthFileStorage(),
      redirect_handler=redirect_handler,
      callback_handler=callback_handler,
  )


async def run_chat_loop(
    input_provider: Callable[[], Awaitable[str]] | None = None,
    response_handler: Callable[[str], None] | None = None,
) -> None:
  model = create_chat_model()

  def emit_response(text: str) -> None:
    if response_handler is None:
      display_model_response(text)
    else:
      response_handler(text)

  system_instruction = (
      "You are a portfolio analysis assistant connected to the user's "
      "read-only INDmoney MCP tools. Fetch relevant portfolio data before "
      "making numerical claims, cite exact numbers from tool outputs, and "
      "never invent holdings or prices."
  )

  system_message = SystemMessage(content=system_instruction)
  history: list[BaseMessage] = [system_message]
  print("Connecting to INDmoney MCP server...")
  oauth_provider = create_oauth_provider()
  async with (
      httpx2.AsyncClient(auth=oauth_provider) as http_client,
      streamable_http_client(
          INDMONEY_MCP_URL,
          http_client=http_client,
      ) as (read_stream, write_stream),
      ClientSession(read_stream, write_stream) as session,
  ):
    try:
      await session.initialize()
    except MCPError as exc:
      if getattr(exc, "code", None) in {-32000, -32001}:
        raise RuntimeError(
            "INDmoney MCP rejected the OAuth credentials. Revoke this "
            "connection in INDmoney and restart the app to authorize again."
        ) from exc
      raise RuntimeError(f"INDmoney MCP initialization failed: {exc}") from exc
    tools_resp = await session.list_tools()
    mcp_tools = tools_resp.tools
    print(f"Connected. Loaded {len(mcp_tools)} tools.")
    print(
        "Commands: /tools (list tools), /reset (clear history), exit/quit to"
        " stop.\n"
    )

    tools = build_mcp_tools(session, mcp_tools)
    tools_by_name = {tool.name: tool for tool in tools}
    model_with_tools = model.bind_tools(tools)

    while True:
      if input_provider is not None:
        user_input = (await input_provider()).strip()
      else:
        try:
          user_input = input("You: ").strip()
        except (KeyboardInterrupt, EOFError):
          print("\nExiting chat.")
          break

      if not user_input:
        continue

      lower = user_input.lower()
      if lower in EXIT_KEYWORDS:
        print("Goodbye! Closing MCP session.")
        break

      if lower == "/tools":
        for t in mcp_tools:
          print(f"  - {t.name}: {t.description or 'No description'}")
        print()
        continue

      if lower == "/reset":
        history[:] = [system_message]
        print("Conversation history cleared.\n")
        continue

      print("Processing your message...", flush=True)
      history.append(HumanMessage(content=user_input))
      response_text = await run_model_turn(
          model_with_tools,
          history,
          tools_by_name,
      )
      emit_response(response_text or "(Model returned no usable response)")
