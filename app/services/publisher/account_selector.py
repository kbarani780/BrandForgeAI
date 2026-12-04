"""
BrandForge AI — Deterministic Social Account Selector.

Resolves the exact SocialAccount for automated publishing:
1. Prefers explicit post.social_account_id (or linked automation.social_account_id).
2. Otherwise requires an unambiguous single active, token-bearing, publishing-eligible account
   on the target platform.
3. Never selects disconnected, tokenless, or unsupported/personal accounts.
4. Fails safely on ambiguity instead of picking an arbitrary account.
"""

from dataclasses import dataclass
from typing import Optional
import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.database.models import Automation, ScheduledPost, SocialAccount


@dataclass
class AccountResolution:
    """Result of deterministic social account resolution."""

    account: Optional[SocialAccount]
    error_message: Optional[str] = None
    ambiguous: bool = False
    ineligible_only: bool = False


def _is_unsupported_or_personal(account: SocialAccount) -> bool:
    acc_type = (getattr(account, "account_type", None) or "").strip().lower()
    pub_supported = getattr(account, "publishing_supported", True)
    return acc_type == "personal" or pub_supported is False


def _unsupported_account_guidance(platform_key: str) -> str:
    if platform_key == "instagram":
        return (
            "Meta Graph API automated publishing is not supported for Instagram Personal accounts. "
            "An eligible Professional (Creator or Business) account is required. "
            "Use manual copy & post for personal accounts."
        )
    if platform_key == "facebook":
        return (
            "Meta Graph API does not support automated publishing to personal Facebook profiles. "
            "Only eligible Facebook Pages are supported. "
            "Use manual copy & post for personal profiles."
        )
    return (
        f"Automated publishing is not supported or enabled for the connected {platform_key} account. "
        "Use manual copy & post."
    )


def resolve_publishing_account(post: ScheduledPost, db: Session) -> AccountResolution:
    """
    Deterministically resolves a single eligible SocialAccount for automated publishing.
    """
    platform_key = (post.platform or "").lower().strip()

    explicit_account_id: Optional[uuid.UUID] = getattr(post, "social_account_id", None)
    if explicit_account_id is None and getattr(post, "automation_id", None) is not None:
        automation = db.get(Automation, post.automation_id)
        if automation is not None:
            explicit_account_id = getattr(automation, "social_account_id", None)

    if explicit_account_id is not None:
        account = db.get(SocialAccount, explicit_account_id)
        if account is None:
            return AccountResolution(
                account=None,
                error_message="Selected social account was not found. Please select an active account in Integrations.",
            )
        if (account.platform or "").lower().strip() != platform_key:
            return AccountResolution(
                account=None,
                error_message=(
                    f"Selected social account belongs to '{account.platform}', "
                    f"which does not match post platform '{post.platform}'."
                ),
            )
        if not account.is_active or not account.access_token:
            return AccountResolution(
                account=None,
                error_message=(
                    f"Selected {post.platform} account is disconnected or missing credentials. "
                    "Reconnect your account in Integrations before publishing."
                ),
            )
        if _is_unsupported_or_personal(account):
            return AccountResolution(
                account=None,
                ineligible_only=True,
                error_message=_unsupported_account_guidance(platform_key),
            )
        return AccountResolution(account=account)

    stmt = (
        select(SocialAccount)
        .where(
            func.lower(SocialAccount.platform) == platform_key,
            SocialAccount.is_active == True,
        )
        .order_by(SocialAccount.connected_at.desc(), SocialAccount.id.asc())
    )
    active_accounts = list(db.execute(stmt).scalars().all())

    if not active_accounts:
        return AccountResolution(
            account=None,
            error_message=(
                f"Platform account '{post.platform}' is not connected. "
                "Connect your account in Integrations before publishing."
            ),
        )

    eligible_accounts = [
        acc
        for acc in active_accounts
        if bool(acc.access_token) and not _is_unsupported_or_personal(acc)
    ]

    if len(eligible_accounts) == 1:
        return AccountResolution(account=eligible_accounts[0])

    if len(eligible_accounts) > 1:
        return AccountResolution(
            account=None,
            ambiguous=True,
            error_message=(
                f"Ambiguous publishing target: {len(eligible_accounts)} active eligible "
                f"{post.platform} accounts found. Specify social_account_id on the post "
                "or disconnect unused accounts."
            ),
        )

    # Zero eligible accounts among active records
    if any(_is_unsupported_or_personal(acc) for acc in active_accounts):
        return AccountResolution(
            account=None,
            ineligible_only=True,
            error_message=_unsupported_account_guidance(platform_key),
        )

    return AccountResolution(
        account=None,
        error_message=(
            f"Platform account '{post.platform}' has no usable access token. "
            "Reconnect your account in Integrations before publishing."
        ),
    )
