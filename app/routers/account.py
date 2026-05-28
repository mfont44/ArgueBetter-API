from fastapi import APIRouter, Depends

from app.auth import delete_supabase_user, get_bearer_token, get_supabase_user
from app.models import DeleteAccountResponse

router = APIRouter(prefix="/account", tags=["account"])


@router.delete("", response_model=DeleteAccountResponse)
async def delete_account(
    token: str = Depends(get_bearer_token),
):
    user = await get_supabase_user(token)
    await delete_supabase_user(str(user["id"]))
    return DeleteAccountResponse()
