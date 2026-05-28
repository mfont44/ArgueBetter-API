from unittest.mock import AsyncMock, patch


@patch("app.routers.account.delete_supabase_user", new_callable=AsyncMock)
@patch("app.routers.account.get_supabase_user", new_callable=AsyncMock)
def test_delete_account_deletes_authenticated_user(
    mock_get_user,
    mock_delete_user,
    client,
    auth_headers,
):
    mock_get_user.return_value = {"id": "user-123", "email": "test@example.com"}

    resp = client.delete("/account", headers=auth_headers)

    assert resp.status_code == 200
    assert resp.json() == {
        "success": True,
        "message": "Account deleted successfully",
    }
    mock_get_user.assert_awaited_once_with("fake-token")
    mock_delete_user.assert_awaited_once_with("user-123")


def test_delete_account_requires_authentication(client):
    resp = client.delete("/account")

    assert resp.status_code == 401
    assert resp.json() == {"detail": "Missing authentication token"}
