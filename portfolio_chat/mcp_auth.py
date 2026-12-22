import asyncio
import json
import os
import tempfile
import webbrowser
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from mcp.client.auth import OAuthClientProvider, TokenStorage
from mcp.shared.auth import (
    AuthorizationCodeResult,
    OAuthClientInformationFull,
    OAuthClientMetadata,
    OAuthToken,
)
from pydantic import AnyUrl

INDMONEY_MCP_URL = "https://mcp.indmoney.com/mcp"
OAUTH_REDIRECT_HOST = "127.0.0.1"
OAUTH_REDIRECT_PORT = 8765
OAUTH_REDIRECT_PATH = "/callback"
OAUTH_REDIRECT_URI = (
    f"http://{OAUTH_REDIRECT_HOST}:{OAUTH_REDIRECT_PORT}{OAUTH_REDIRECT_PATH}"
)
OAUTH_SCOPES = "portfolio:read market:read"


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
