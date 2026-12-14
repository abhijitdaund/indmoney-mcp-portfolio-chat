import asyncio
import json
import os
import tempfile
import time
import webbrowser
from collections.abc import Awaitable, Callable
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

import httpx2
from dotenv import load_dotenv
from google import genai
from google.genai import types
from IPython import get_ipython
from IPython.display import Markdown, display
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


def build_gemini_declarations(mcp_tools) -> list[types.FunctionDeclaration]:
  """Convert MCP tool schemas into Gemini FunctionDeclarations."""
  declarations = []
  for tool in mcp_tools:
    schema = tool.input_schema or {"type": "object", "properties": {}}
    clean_schema = {
        k: v
        for k, v in schema.items()
        if k in {"type", "properties", "required", "description"}
    }
    if "type" not in clean_schema:
      clean_schema["type"] = "object"
    declarations.append(
        types.FunctionDeclaration(
            name=tool.name,
            description=tool.description or f"INDmoney MCP tool: {tool.name}",
            parameters_json_schema=clean_schema,
        )
    )
  return declarations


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


def display_gemini_response(text: str) -> None:
  if get_ipython() is not None:
    display(Markdown(text))
  else:
    print(f"\nGemini: {text}\n", flush=True)


class OAuthFileStorage(TokenStorage):
  """Persist OAuth credentials outside the project with owner-only permissions."""

  def __init__(self) -> None:
    config_dir = Path.home() / ".config" / "indmoney-gemini-chat"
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
          client_name="INDmoney Gemini Chat",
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
  api_key = os.environ.get("GEMINI_API_KEY")
  if not api_key or api_key == "your_gemini_api_key_here":
    raise RuntimeError("Set a valid GEMINI_API_KEY in .env or your environment.")

  gemini_client = genai.Client(api_key=api_key)
  history: list[types.Content] = []

  def emit_response(text: str) -> None:
    if response_handler is None:
      display_gemini_response(text)
    else:
      response_handler(text)

  system_instruction = (
      "You are a portfolio analysis assistant connected to the user's "
      "read-only INDmoney MCP tools. Fetch relevant portfolio data before "
      "making numerical claims, cite exact numbers from tool outputs, and "
      "never invent holdings or prices."
  )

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

    gemini_tools: list[types.ToolUnion] = [
        types.Tool(function_declarations=build_gemini_declarations(mcp_tools))
    ]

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
        history.clear()
        print("Conversation history cleared.\n")
        continue

      print("Processing your message...", flush=True)
      history.append(
          types.Content(
              role="user",
              parts=[types.Part.from_text(text=user_input)],
          )
      )

      gemini_turn = 0
      while True:
        gemini_turn += 1
        print(
            f"[Gemini] Sending request (turn {gemini_turn}); waiting for response...",
            flush=True,
        )
        gemini_started = time.perf_counter()
        response = gemini_client.models.generate_content(
            model="gemini-2.5-flash",
            contents=history,
            config=types.GenerateContentConfig(
                system_instruction=system_instruction,
                tools=gemini_tools,
                temperature=0.2,
            ),
        )
        gemini_elapsed = time.perf_counter() - gemini_started

        candidate = response.candidates[0] if response.candidates else None
        model_content = candidate.content if candidate is not None else None
        if model_content is None:
          emit_response(
              response.text or "(Gemini returned no usable response)"
          )
          break

        history.append(model_content)

        function_calls = [
            call
            for part in (model_content.parts or [])
            if (call := getattr(part, "function_call", None)) is not None
            and call.name is not None
        ]
        print(
          f"[Gemini] Response received in {gemini_elapsed:.1f}s; "
          f"{len(function_calls)} tool call(s).",
          flush=True,
        )

        if not function_calls:
          emit_response(
              response.text or "(Gemini returned no usable response)"
          )
          break

        tool_response_parts = []
        for call in function_calls:
          name = call.name
          if name is None:
            continue
          args = dict(call.args) if call.args else {}
          print(f"[MCP] Calling {name} with {args}...", flush=True)
          tool_started = time.perf_counter()
          try:
            mcp_result = await session.call_tool(name, arguments=args)
            result_text = extract_mcp_text(mcp_result)
            print(
                f"[MCP] {name} completed in "
                f"{time.perf_counter() - tool_started:.1f}s "
                f"({len(result_text)} characters).",
                flush=True,
            )
          except (
              MCPError,
              StreamableHTTPError,
              TimeoutError,
              ConnectionError,
          ) as exc:
            result_text = f"Tool error: {exc}"
            print(f"[MCP] {name} failed: {exc}", flush=True)

          tool_response_parts.append(
              types.Part.from_function_response(
                  name=name,
                  response={"result": result_text},
              )
          )
        history.append(types.Content(role="user", parts=tool_response_parts))
        print("[Gemini] Sending MCP results back to Gemini...\n", flush=True)
