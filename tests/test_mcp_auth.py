import os
import stat
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mcp.shared.auth import OAuthClientInformationFull, OAuthToken

from portfolio_chat.mcp_auth import OAuthFileStorage


class OAuthFileStorageTests(unittest.IsolatedAsyncioTestCase):
  def setUp(self) -> None:
    self.temporary_directory = tempfile.TemporaryDirectory()
    home = Path(self.temporary_directory.name)
    with patch.object(Path, "home", return_value=home):
      self.storage = OAuthFileStorage()

  def tearDown(self) -> None:
    self.temporary_directory.cleanup()

  async def test_round_trips_tokens_and_client_info(self) -> None:
    tokens = OAuthToken(access_token="test-access-token", token_type="Bearer")
    client_info = OAuthClientInformationFull(client_id="test-client-id")

    await self.storage.set_tokens(tokens)
    await self.storage.set_client_info(client_info)

    self.assertEqual(await self.storage.get_tokens(), tokens)
    self.assertEqual(await self.storage.get_client_info(), client_info)

  @unittest.skipUnless(os.name == "posix", "POSIX file modes are required")
  async def test_persists_credentials_with_owner_only_permissions(self) -> None:
    await self.storage.set_tokens(
        OAuthToken(access_token="test-access-token", token_type="Bearer")
    )

    self.assertEqual(stat.S_IMODE(self.storage.path.stat().st_mode), 0o600)
    self.assertEqual(stat.S_IMODE(self.storage.path.parent.stat().st_mode), 0o700)

  async def test_rejects_malformed_saved_credentials(self) -> None:
    self.storage.path.write_text("{invalid json", encoding="utf-8")

    with self.assertRaisesRegex(RuntimeError, "saved INDmoney OAuth data is invalid"):
      await self.storage.get_tokens()

  async def test_missing_credentials_return_none(self) -> None:
    self.assertIsNone(await self.storage.get_tokens())
    self.assertIsNone(await self.storage.get_client_info())

  async def test_rejects_non_object_saved_credentials(self) -> None:
    self.storage.path.write_text("[]", encoding="utf-8")

    with self.assertRaisesRegex(TypeError, "must be an object"):
      await self.storage.get_tokens()
