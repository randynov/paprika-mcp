from types import SimpleNamespace

import pytest

from src import oauth_app

EMAIL = "owner@example.com"
CLIENT = SimpleNamespace(client_id="test")
pytestmark = pytest.mark.asyncio


async def issue(provider, email):
    code = SimpleNamespace(code="test-code", scopes=[])
    if email:
        provider.attach_email_to_code(code.code, email)
    return await provider.exchange_authorization_code(CLIENT, code)


@pytest.mark.parametrize("reload_state", [False, True])
async def test_email_removal(tmp_path, monkeypatch, reload_state):
    monkeypatch.setattr(oauth_app, "ALLOWED_EMAILS", {EMAIL})
    path = tmp_path / "state.json"
    provider = oauth_app.PersistentOAuthProvider(path)
    tokens = await issue(provider, EMAIL)

    monkeypatch.setattr(oauth_app, "ALLOWED_EMAILS", {"other@example.com"})
    if reload_state:
        provider = oauth_app.PersistentOAuthProvider(path)
    assert await provider.load_access_token(tokens.access_token) is None
    assert await provider.load_refresh_token(CLIENT, tokens.refresh_token) is None

    monkeypatch.setattr(oauth_app, "ALLOWED_EMAILS", {EMAIL})
    assert await provider.load_access_token(tokens.access_token)
    assert await provider.load_refresh_token(CLIENT, tokens.refresh_token)


async def test_missing_email(tmp_path, monkeypatch):
    monkeypatch.setattr(oauth_app, "ALLOWED_EMAILS", {EMAIL})
    provider = oauth_app.PersistentOAuthProvider(tmp_path / "state.json")
    tokens = await issue(provider, None)
    assert await provider.load_access_token(tokens.access_token) is None
    assert await provider.load_refresh_token(CLIENT, tokens.refresh_token) is None


async def test_refresh_preserves_email(tmp_path, monkeypatch):
    monkeypatch.setattr(oauth_app, "ALLOWED_EMAILS", {EMAIL})
    provider = oauth_app.PersistentOAuthProvider(tmp_path / "state.json")
    tokens = await issue(provider, EMAIL)
    refresh = await provider.load_refresh_token(CLIENT, tokens.refresh_token)
    renewed = await provider.exchange_refresh_token(CLIENT, refresh, [])
    assert provider.email_for_token(renewed.access_token) == EMAIL
    assert provider.email_for_token(renewed.refresh_token) == EMAIL
    assert await provider.load_access_token(renewed.access_token)
    assert await provider.load_refresh_token(CLIENT, renewed.refresh_token)
