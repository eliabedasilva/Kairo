import json
from pathlib import Path

from agno.models.base import Model
from agno.models.response import ModelResponse

import kairo.agents.agent_find as find_mod
import kairo.agents.agent_panels as panels_mod
import kairo.agents.agent_team as team_mod
import kairo.agents.agent_transcript as transcript_mod
from kairo.agents.chat_store import ChatStore


class _FakeModel(Model):
    def __init__(self) -> None:
        super().__init__(id="fake-model", name="Fake")

    def response(self, messages, **kwargs) -> ModelResponse:
        return ModelResponse(content="fake reply")

    def invoke(self, messages, **kwargs) -> ModelResponse:
        return self.response(messages, **kwargs)

    async def ainvoke(self, messages, **kwargs) -> ModelResponse:
        return self.response(messages, **kwargs)

    def invoke_stream(self, messages, **kwargs):
        yield self.response(messages, **kwargs)

    async def ainvoke_stream(self, messages, **kwargs):
        yield self.response(messages, **kwargs)

    def _parse_provider_response(self, response, **kwargs):
        return response

    def _parse_provider_response_delta(self, response, **kwargs):
        return response


def _fake_model(*args, **kwargs) -> Model:
    return _FakeModel()


def test_real_team_persists_the_conversation_across_instances(
    tmp_path: Path, monkeypatch
):
    for module in (transcript_mod, find_mod, panels_mod, team_mod):
        monkeypatch.setattr(module, "build_model", _fake_model)

    transcripts = tmp_path / "data" / "transcripts"
    transcripts.mkdir(parents=True)
    (transcripts / "transcript.json").write_text(
        json.dumps(
            [
                {"start": 0.0, "end": 2.0, "text": "one"},
                {"start": 2.0, "end": 4.0, "text": "two"},
                {"start": 4.0, "end": 6.0, "text": "three"},
            ]
        ),
        encoding="utf-8",
    )
    chat = ChatStore(tmp_path / "data" / "chat")

    team = team_mod.build_kairo_team(
        transcripts / "transcript.json",
        db=chat.db,
        session_id=chat.session_id,
    )
    team.run("first message")

    history = chat.history()
    assert [message["role"] for message in history] == ["user", "assistant"]
    assert [message["content"] for message in history] == ["first message", "fake reply"]
    assert all(isinstance(message["created_at"], int) for message in history)

    restarted = ChatStore(tmp_path / "data" / "chat")
    team2 = team_mod.build_kairo_team(
        transcripts / "transcript.json",
        db=restarted.db,
        session_id=restarted.session_id,
    )
    team2.run("second message")

    history = restarted.history()
    assert [message["content"] for message in history] == [
        "first message",
        "fake reply",
        "second message",
        "fake reply",
    ]
    assert all(message["role"] in ("user", "assistant") for message in history)
