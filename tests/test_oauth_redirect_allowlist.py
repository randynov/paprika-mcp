import httpx
import pytest

from src import oauth_app

CLAUDE = "https://claude.ai/api/mcp/auth_callback"
EVIL = "https://evil.example/callback"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "registered, requested, expected",
    [
        (CLAUDE, [CLAUDE], 302),
        (EVIL, [EVIL], 400),
        (EVIL, [CLAUDE], 400),
        (CLAUDE, [EVIL], 400),
        (CLAUDE, [], 400),
        (CLAUDE, [CLAUDE, CLAUDE], 400),
        (CLAUDE, [EVIL, CLAUDE], 400),
    ],
)
async def test_authorize_redirect_uri(tmp_path, monkeypatch, registered, requested, expected):
    monkeypatch.setattr(oauth_app, "GOOGLE_CLIENT_ID", "test")
    monkeypatch.setattr(oauth_app, "GOOGLE_CLIENT_SECRET", "test")
    monkeypatch.setattr(oauth_app, "ALLOWED_EMAILS", {"owner@example.com"})
    monkeypatch.setattr(oauth_app, "ALLOWED_REDIRECT_URIS", {CLAUDE})
    provider = oauth_app.PersistentOAuthProvider(tmp_path / "state.json")
    await provider.register_client(
        oauth_app.OAuthClientInformationFull(client_id="test", redirect_uris=[registered])
    )
    transport = httpx.ASGITransport(app=oauth_app.build_oauth_app(provider))
    async with httpx.AsyncClient(transport=transport, base_url="https://test") as client:
        response = await client.get("/authorize", params={"client_id": "test", "redirect_uri": requested})

    assert response.status_code == expected
    if expected == 302:
        assert httpx.URL(response.headers["location"]).host == "accounts.google.com"
    else:
        assert "location" not in response.headers
        assert response.json()["error"] == "invalid_request"
        assert response.json()["error_description"]
