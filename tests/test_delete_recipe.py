"""Offline tests for moving recipes to Paprika's trash."""
from unittest.mock import ANY, AsyncMock, call, patch

import pytest

from src import server
# Use the same module as server so its error decorator sees the same exceptions.
from paprika_client import (
    InvalidArgumentError,
    PaprikaAPIError,
    PaprikaClient,
    RecipeNotFoundError,
)

pytestmark = pytest.mark.asyncio


@pytest.fixture
def client():
    client = PaprikaClient("test", "pass")
    client._make_authenticated_request = AsyncMock()
    return client


@pytest.fixture
def recipe():
    return {
        "uid": "R1", "name": "Test soup", "hash": "old", "in_trash": False,
        "created": "2020-01-02 03:04:05", "categories": ["C1", "C2"],
        "photo": "small.jpg", "photo_large": "large.jpg", "photo_hash": "abc",
        "photo_url": "/photos/small.jpg", "ingredients": "Water", "rating": 4,
    }


async def test_delete_preserves_recipe_and_hides_it_from_list(client, recipe):
    original = recipe.copy()
    request = client._make_authenticated_request
    request.side_effect = [{"result": recipe}, {"result": True}]
    with patch.object(client, "_gzip_json", wraps=client._gzip_json) as gzip_json:
        result = await client.delete_recipe(" R1 ")

    assert request.await_args_list == [
        call("GET", "/sync/recipe/R1/"),
        call("POST", "/sync/recipe/R1/", data=ANY),
    ]
    assert request.await_args.kwargs["data"].is_multipart
    gzip_json.assert_called_once()
    posted = gzip_json.call_args.args[0]
    expected = {**original, "in_trash": True}
    expected["hash"] = client._calculate_hash(expected)
    assert posted == result == expected
    assert recipe == original
    assert client._recipe_index_fingerprint == ""

    request.side_effect = [{"result": [{"uid": "R1", "hash": posted["hash"]}]}]
    assert await client.list_recipes() == []
    assert client._recipe_cache["R1"] == expected


async def test_unknown_uid_does_not_post(client):
    client._make_authenticated_request.return_value = {"result": {}}
    with pytest.raises(RecipeNotFoundError):
        await client.delete_recipe("missing")
    client._make_authenticated_request.assert_awaited_once_with("GET", "/sync/recipe/missing/")


async def test_already_in_trash_does_not_post(client, recipe):
    recipe["in_trash"] = True
    client._make_authenticated_request.return_value = {"result": recipe}
    assert await client.delete_recipe("R1") == recipe
    client._make_authenticated_request.assert_awaited_once_with("GET", "/sync/recipe/R1/")


async def test_blank_uid_does_not_request(client):
    with pytest.raises(InvalidArgumentError):
        await client.delete_recipe("  ")
    client._make_authenticated_request.assert_not_called()


@pytest.mark.parametrize("response", [{"error": "rejected"}, {"result": False}])
async def test_unconfirmed_post_preserves_cache(client, recipe, response):
    original = recipe.copy()
    client._recipe_cache["R1"] = recipe
    client._recipe_index_fingerprint = "before"
    client._make_authenticated_request.side_effect = [{"result": recipe}, response]

    with pytest.raises(PaprikaAPIError) as exc:
        await client.delete_recipe("R1")
    assert str(exc.value) == "Paprika returned an unexpected error. I've logged the details."
    assert client._recipe_cache == {"R1": original}
    assert client._recipe_index_fingerprint == "before"


async def test_tool_confirms_recipe_and_restore_option(client, recipe):
    client._make_authenticated_request.side_effect = [{"result": recipe}, {"result": True}]
    with patch.object(server, "_client", client), patch.object(server.audit, "record"):
        result = await server.delete_recipe(uid="R1")
    assert result == (
        "Recipe 'Test soup' (UID: R1) is in Paprika's trash. "
        "You can restore it in the Paprika app."
    )


async def test_tool_unknown_uid_returns_structured_error(client):
    client._make_authenticated_request.return_value = {"result": {}}
    with patch.object(server, "_client", client), patch.object(server.audit, "record"):
        result = await server.delete_recipe(uid="missing")
    assert result.is_error
    assert result.structured_content["code"] == "recipe_not_found"
