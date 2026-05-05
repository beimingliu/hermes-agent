import pytest

from gateway.config import Platform, PlatformConfig, load_gateway_config
from gateway.platforms.base import BasePlatformAdapter, MessageEvent, SendResult
from gateway.profile_routes import enforce_current_profile, resolve_profile_route
from gateway.session import SessionSource


def _source(
    *,
    platform=Platform.SLACK,
    chat_id="C123",
    chat_type="dm",
    user_id="U_BEN",
    thread_id=None,
):
    return SessionSource(
        platform=platform,
        chat_id=chat_id,
        chat_type=chat_type,
        user_id=user_id,
        thread_id=thread_id,
    )


def _routes():
    return {
        "defaults": {
            "unknown_sender": "deny_or_pair",
            "unknown_channel": "deny_or_pair",
            "allow_unknown_senders_in_shared_channels": False,
        },
        "people": {
            "beiming": {
                "profile": "beiming",
                "slack_user_ids": ["U_BEN"],
                "preferred_channels": ["C_PERSONAL"],
            },
            "sunny": {
                "profile": "sunny",
                "slack_user_ids": ["U_SUNNY"],
            },
        },
        "shared_channels": {
            "family": {
                "profile": "family",
                "slack_channel_ids": ["C_FAMILY"],
            },
        },
        "channel_overrides": [
            {
                "platform": "slack",
                "chat_id": "C_OVERRIDE",
                "thread_id": "T1",
                "profile": "family",
            }
        ],
    }


def test_empty_routes_are_disabled():
    decision = resolve_profile_route({}, _source())
    assert decision.enabled is False
    assert decision.allowed is True


def test_sender_dm_routes_to_person_profile():
    decision = resolve_profile_route(_routes(), _source(chat_id="D_BEN", chat_type="dm"))
    assert decision.allowed is True
    assert decision.profile == "beiming"
    assert decision.reason == "sender"


def test_unknown_sender_is_denied():
    decision = resolve_profile_route(
        _routes(),
        _source(chat_id="D_OTHER", chat_type="dm", user_id="U_OTHER"),
    )
    assert decision.allowed is False
    assert decision.reason == "unknown_sender"


def test_shared_channel_requires_known_sender_by_default():
    decision = resolve_profile_route(
        _routes(),
        _source(chat_id="C_FAMILY", chat_type="channel", user_id="U_OTHER"),
    )
    assert decision.allowed is False
    assert decision.reason == "unknown_sender_shared_channel"


def test_shared_channel_routes_known_sender_to_family_profile():
    decision = resolve_profile_route(
        _routes(),
        _source(chat_id="C_FAMILY", chat_type="channel", user_id="U_BEN"),
    )
    assert decision.allowed is True
    assert decision.profile == "family"
    assert decision.reason == "shared_channel"


def test_known_sender_in_unknown_channel_is_denied():
    decision = resolve_profile_route(
        _routes(),
        _source(chat_id="C_RANDOM", chat_type="channel", user_id="U_BEN"),
    )
    assert decision.allowed is False
    assert decision.reason == "unknown_channel"
    assert decision.profile == "beiming"


def test_known_sender_in_preferred_channel_routes_to_person():
    decision = resolve_profile_route(
        _routes(),
        _source(chat_id="C_PERSONAL", chat_type="channel", user_id="U_BEN"),
    )
    assert decision.allowed is True
    assert decision.profile == "beiming"


def test_channel_override_wins_before_sender_and_shared_rules():
    decision = resolve_profile_route(
        _routes(),
        _source(
            chat_id="C_OVERRIDE",
            chat_type="channel",
            user_id="U_OTHER",
            thread_id="T1",
        ),
    )
    assert decision.allowed is True
    assert decision.profile == "family"
    assert decision.reason == "channel_override"


def test_wrong_current_profile_is_denied_without_switching_home():
    decision = resolve_profile_route(
        _routes(),
        _source(chat_id="D_SUNNY", chat_type="dm", user_id="U_SUNNY"),
    )
    enforced = enforce_current_profile(decision, current_profile="beiming")
    assert enforced.allowed is False
    assert enforced.reason == "wrong_profile"
    assert enforced.profile == "sunny"
    assert "running profile `beiming`" in enforced.message


def test_family_agent_routes_load_from_config_yaml(tmp_path, monkeypatch):
    home = tmp_path / ".hermes"
    home.mkdir()
    (home / "config.yaml").write_text(
        """
family_agent_routes:
  people:
    beiming:
      profile: beiming
      slack_user_ids: [U_BEN]
""",
        encoding="utf-8",
    )
    monkeypatch.setenv("HERMES_HOME", str(home))

    config = load_gateway_config()

    assert config.profile_routes["people"]["beiming"]["profile"] == "beiming"
    assert config.profile_routes["people"]["beiming"]["slack_user_ids"] == ["U_BEN"]


class _StubAdapter(BasePlatformAdapter):
    def __init__(self):
        super().__init__(PlatformConfig(enabled=True, token="token"), Platform.SLACK)
        self.sent = []

    async def connect(self):
        return True

    async def disconnect(self):
        return None

    async def get_chat_info(self, chat_id):
        return {"id": chat_id}

    async def send(self, chat_id, content, reply_to=None, metadata=None):
        self.sent.append(
            {
                "chat_id": chat_id,
                "content": content,
                "reply_to": reply_to,
                "metadata": metadata,
            }
        )
        return SendResult(success=True, message_id="m-sent")


@pytest.mark.asyncio
async def test_adapter_denies_wrong_profile_before_session_start():
    adapter = _StubAdapter()
    adapter.set_profile_routes(_routes(), current_profile="beiming")
    called = False

    async def handler(_event):
        nonlocal called
        called = True
        return "should not run"

    adapter.set_message_handler(handler)

    await adapter.handle_message(
        MessageEvent(
            text="hi",
            source=_source(chat_id="D_SUNNY", chat_type="dm", user_id="U_SUNNY"),
            message_id="m1",
        )
    )

    assert called is False
    assert adapter.sent
    assert "routed to Hermes profile `sunny`" in adapter.sent[0]["content"]
    assert adapter._active_sessions == {}
