"""Profile-route guards for multi-person gateway deployments.

The router is intentionally conservative: it never switches ``HERMES_HOME`` in
process.  It only decides whether the current gateway profile may handle an
incoming message before session or agent state is touched.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Optional

from gateway.session import SessionSource


@dataclass(frozen=True)
class ProfileRouteDecision:
    """Result of evaluating an incoming message against profile routes."""

    enabled: bool
    allowed: bool
    profile: Optional[str] = None
    reason: str = "disabled"
    message: str = ""


def _as_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, (list, tuple, set)):
        return [str(v) for v in value if str(v).strip()]
    if isinstance(value, str):
        stripped = value.strip()
        if not stripped:
            return []
        if "," in stripped:
            return [part.strip() for part in stripped.split(",") if part.strip()]
        return [stripped]
    return [str(value)]


def _platform_value(source: SessionSource) -> str:
    return str(getattr(source.platform, "value", source.platform) or "").lower()


def _mapping(data: Any) -> Mapping[str, Any]:
    return data if isinstance(data, Mapping) else {}


def _route_config(routes: Any) -> Mapping[str, Any]:
    routes = _mapping(routes)
    if not routes:
        return {}
    if routes.get("enabled") is False:
        return {}
    return routes


def _id_values_for_platform(
    block: Mapping[str, Any],
    platform: str,
    *,
    kind: str,
) -> list[str]:
    if kind == "user":
        keys = (f"{platform}_user_ids", "user_ids")
    else:
        keys = (
            f"{platform}_channel_ids",
            f"{platform}_chat_ids",
            "channel_ids",
            "chat_ids",
        )
    values: list[str] = []
    for key in keys:
        values.extend(_as_list(block.get(key)))
    return values


def _sender_profile(
    routes: Mapping[str, Any],
    source: SessionSource,
) -> tuple[Optional[str], Mapping[str, Any]]:
    platform = _platform_value(source)
    people = _mapping(routes.get("people"))
    sender_ids = [source.user_id, source.user_id_alt]
    for _name, raw_person in people.items():
        person = _mapping(raw_person)
        profile = str(person.get("profile") or "").strip()
        if not profile:
            continue
        configured_ids = set(_id_values_for_platform(person, platform, kind="user"))
        if configured_ids and any(
            str(sender) in configured_ids for sender in sender_ids if sender
        ):
            return profile, person
    return None, {}


def _channel_profile(routes: Mapping[str, Any], source: SessionSource) -> Optional[str]:
    platform = _platform_value(source)
    shared_channels = _mapping(routes.get("shared_channels"))
    for _name, raw_channel in shared_channels.items():
        channel = _mapping(raw_channel)
        profile = str(channel.get("profile") or "").strip()
        if not profile:
            continue
        channel_ids = set(_id_values_for_platform(channel, platform, kind="channel"))
        if source.chat_id and str(source.chat_id) in channel_ids:
            return profile
        if source.parent_chat_id and str(source.parent_chat_id) in channel_ids:
            return profile
    return None


def _override_profile(routes: Mapping[str, Any], source: SessionSource) -> Optional[str]:
    platform = _platform_value(source)
    overrides = routes.get("channel_overrides") or []
    if not isinstance(overrides, list):
        return None

    for raw_rule in overrides:
        rule = _mapping(raw_rule)
        profile = str(rule.get("profile") or "").strip()
        if not profile:
            continue

        rule_platform = str(rule.get("platform") or "").strip().lower()
        if rule_platform and rule_platform != platform:
            continue

        has_specific_matcher = False
        for attr, key in (
            ("chat_id", "chat_id"),
            ("thread_id", "thread_id"),
            ("user_id", "user_id"),
            ("parent_chat_id", "parent_chat_id"),
        ):
            expected = str(rule.get(key) or "").strip()
            if not expected:
                continue
            has_specific_matcher = True
            actual = getattr(source, attr, None)
            if str(actual or "") != expected:
                break
        else:
            if has_specific_matcher:
                return profile
    return None


def _channel_is_preferred(person: Mapping[str, Any], source: SessionSource) -> bool:
    preferred = set(_as_list(person.get("preferred_channels")))
    if not preferred:
        return False
    return any(
        str(value) in preferred
        for value in (source.chat_id, source.parent_chat_id, source.thread_id)
        if value
    )


def _unknown_policy(routes: Mapping[str, Any], key: str) -> str:
    defaults = _mapping(routes.get("defaults"))
    return str(defaults.get(key) or "deny_or_pair").strip().lower()


def _allows_unknown_shared_sender(routes: Mapping[str, Any]) -> bool:
    defaults = _mapping(routes.get("defaults"))
    return bool(defaults.get("allow_unknown_senders_in_shared_channels", False))


def _deny(
    reason: str,
    message: str,
    *,
    profile: Optional[str] = None,
) -> ProfileRouteDecision:
    return ProfileRouteDecision(
        enabled=True,
        allowed=False,
        profile=profile,
        reason=reason,
        message=message,
    )


def _allow(profile: str, reason: str) -> ProfileRouteDecision:
    return ProfileRouteDecision(
        enabled=True,
        allowed=True,
        profile=profile,
        reason=reason,
    )


def resolve_profile_route(routes: Any, source: SessionSource) -> ProfileRouteDecision:
    """Resolve the profile that should handle *source*.

    Empty or disabled routes return an allowed, disabled decision so existing
    gateways remain unchanged unless users opt in with ``family_agent_routes``.
    """
    routes = _route_config(routes)
    if not routes:
        return ProfileRouteDecision(enabled=False, allowed=True)

    override_profile = _override_profile(routes, source)
    if override_profile:
        return _allow(override_profile, "channel_override")

    sender_profile, person = _sender_profile(routes, source)
    channel_profile = _channel_profile(routes, source)

    if channel_profile:
        if sender_profile or _allows_unknown_shared_sender(routes):
            return _allow(channel_profile, "shared_channel")
        return _deny(
            "unknown_sender_shared_channel",
            (
                "This shared Hermes channel only accepts explicitly paired senders. "
                "Ask the owner to pair this sender before continuing."
            ),
            profile=channel_profile,
        )

    if sender_profile:
        if (
            source.chat_type != "dm"
            and source.chat_id
            and not _channel_is_preferred(person, source)
        ):
            if _unknown_policy(routes, "unknown_channel") in {
                "deny",
                "deny_or_pair",
                "pair",
            }:
                return _deny(
                    "unknown_channel",
                    (
                        "This Hermes profile does not handle this channel yet. "
                        "Ask the owner to pair this channel before continuing."
                    ),
                    profile=sender_profile,
                )
        return _allow(sender_profile, "sender")

    if _unknown_policy(routes, "unknown_sender") in {"allow"}:
        fallback = str(
            _mapping(routes.get("defaults")).get("fallback_profile") or ""
        ).strip()
        if fallback:
            return _allow(fallback, "fallback_profile")

    return _deny(
        "unknown_sender",
        (
            "This Hermes gateway only accepts explicitly paired senders. "
            "Ask the owner to pair this sender before continuing."
        ),
    )


def enforce_current_profile(
    decision: ProfileRouteDecision,
    *,
    current_profile: str,
) -> ProfileRouteDecision:
    """Deny an otherwise valid route when this process is the wrong profile."""
    if not decision.enabled or not decision.allowed or not decision.profile:
        return decision

    expected = str(decision.profile).strip()
    current = str(current_profile or "default").strip() or "default"
    if expected == current:
        return decision

    return _deny(
        "wrong_profile",
        (
            f"This conversation is routed to Hermes profile `{expected}`, "
            f"but this gateway is running profile `{current}`. "
            "Start the matching profile gateway for this bot/channel before continuing."
        ),
        profile=expected,
    )
