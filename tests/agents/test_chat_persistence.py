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


class _CaptureModel(_FakeModel):
    def __init__(self, captured: list[str]) -> None:
        super().__init__()
        self.captured = captured

    def response(self, messages, **kwargs) -> ModelResponse:
        self.captured.extend(str(getattr(message, "content", message)) for message in messages)
        return super().response(messages, **kwargs)


def test_chat_turn_sends_the_persisted_opening_message_to_the_model(
    tmp_path: Path, monkeypatch
):
    from kairo.api.routes.chat import run_chat_turn
    from kairo.run.paths import RunPaths

    captured: list[str] = []
    for module in (transcript_mod, find_mod, panels_mod, team_mod):
        monkeypatch.setattr(module, "build_model", lambda *a, **k: _CaptureModel(captured))

    paths = RunPaths(root=tmp_path)
    paths.transcripts_dir.mkdir(parents=True)
    (paths.transcript).write_text(
        json.dumps(
            [
                {"start": 0.0, "end": 2.0, "text": "one"},
                {"start": 2.0, "end": 4.0, "text": "two"},
                {"start": 4.0, "end": 6.0, "text": "three"},
            ]
        ),
        encoding="utf-8",
    )
    chat = ChatStore(paths.chat)
    opening = (
        "Esta é a transcrição atual:\n\n"
        "| segment_id | start | end | text |\n"
        "| --- | --- | --- | --- |\n"
        "| 0 | 0.00s | 2.00s | one |\n\n"
        "Deseja que eu procure erros de transcrição (ASR)?"
    )
    chat.set_initial_message(opening)

    result = run_chat_turn("Pode procurar", paths, chat)

    assert result["reply"] == "fake reply"
    joined = "\n".join(captured)
    assert opening in joined
    assert "OPENING ASSISTANT MESSAGE SHOWN IN THE CHAT" in joined
    assert "PIPELINE STATE" in joined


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


def test_chat_turn_persists_duration_for_each_assistant_reply(
    tmp_path: Path, monkeypatch
):
    from kairo.api.routes.chat import run_chat_turn
    from kairo.run.paths import RunPaths

    for module in (transcript_mod, find_mod, panels_mod, team_mod):
        monkeypatch.setattr(module, "build_model", _fake_model)

    paths = RunPaths(root=tmp_path)
    paths.transcripts_dir.mkdir(parents=True)
    paths.transcript.write_text(
        json.dumps(
            [
                {"start": 0.0, "end": 2.0, "text": "one"},
                {"start": 2.0, "end": 4.0, "text": "two"},
            ]
        ),
        encoding="utf-8",
    )
    chat = ChatStore(paths.chat)

    result = run_chat_turn("first message", paths, chat)

    history = chat.history()
    assert [message["role"] for message in history] == ["user", "assistant"]
    assert "duration_ms" not in history[0]
    assert history[1]["content"] == "fake reply"
    assert history[1]["duration_ms"] == result["duration_ms"]

    restarted = ChatStore(paths.chat)
    assert restarted.history()[1]["duration_ms"] == result["duration_ms"]


def test_streaming_chat_turn_persists_duration_and_emits_done(
    tmp_path: Path, monkeypatch
):
    from kairo.api.routes.chat import run_chat_turn_stream
    from kairo.run.paths import RunPaths

    for module in (transcript_mod, find_mod, panels_mod, team_mod):
        monkeypatch.setattr(module, "build_model", _fake_model)

    paths = RunPaths(root=tmp_path)
    paths.transcripts_dir.mkdir(parents=True)
    paths.transcript.write_text(
        json.dumps(
            [
                {"start": 0.0, "end": 2.0, "text": "one"},
                {"start": 2.0, "end": 4.0, "text": "two"},
            ]
        ),
        encoding="utf-8",
    )
    chat = ChatStore(paths.chat)

    events = list(run_chat_turn_stream("first message", paths, chat))

    assert events[0] == {"type": "agent_start", "member": "Kairo Team"}
    done = events[-1]
    assert done["type"] == "done"
    assert done["reply"] == "fake reply"
    assert isinstance(done["duration_ms"], int)
    assert "_run_id" not in done

    history = chat.history()
    assert [message["role"] for message in history] == ["user", "assistant"]
    assert history[1]["content"] == "fake reply"
    assert history[1]["duration_ms"] == done["duration_ms"]
