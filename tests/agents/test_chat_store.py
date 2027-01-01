from pathlib import Path

from agno.run.agent import RunInput, RunOutput
from agno.run.base import RunStatus
from agno.run.team import TeamRunInput, TeamRunOutput
from agno.session.team import TeamSession

from kairo.agents.chat_store import ChatStore
from kairo.agents.prompts import KAIRO_TEAM_NAME


def _seed(
    store: ChatStore,
    *,
    run_id: str = "r1",
    user: str = "hello",
    assistant: str = "hi there",
    created_at: int = 100,
) -> None:
    run = TeamRunOutput(
        run_id=run_id,
        session_id=store.session_id,
        team_id=KAIRO_TEAM_NAME,
        input=TeamRunInput(input_content=user),
        content=assistant,
        created_at=created_at,
        status=RunStatus.completed,
    )
    session = TeamSession(
        session_id=store.session_id,
        team_id=KAIRO_TEAM_NAME,
        runs=[run],
    )
    store.db.upsert_session(session)
    store.db.upsert_run(run, session_id=store.session_id, run_index=0)


def test_empty_store_has_no_history(tmp_path: Path):
    store = ChatStore(tmp_path / "chat")

    assert store.history() == []
    assert store.exists() is False


def test_history_is_normalized_from_persisted_runs(tmp_path: Path):
    store = ChatStore(tmp_path / "chat")
    _seed(store)

    assert store.history() == [
        {"role": "user", "content": "hello", "created_at": 100},
        {"role": "assistant", "content": "hi there", "created_at": 100},
    ]
    assert store.exists() is True


def test_initial_message_is_shown_before_persisted_runs(tmp_path: Path):
    store = ChatStore(tmp_path / "chat")
    assert store.initial_message() is None
    store.set_initial_message("initial table")
    assert store.initial_message() == "initial table"
    _seed(store)

    history = store.history()

    assert [message["role"] for message in history] == [
        "assistant",
        "user",
        "assistant",
    ]
    assert history[0]["content"] == "initial table"
    assert [message["content"] for message in history[1:]] == ["hello", "hi there"]


def test_clear_removes_initial_message(tmp_path: Path):
    path = tmp_path / "chat"
    store = ChatStore(path)
    store.set_initial_message("initial table")

    assert store.exists() is True
    assert store.clear() is True
    assert ChatStore(path).history() == []
    assert ChatStore(path).initial_message() is None
    assert ChatStore(path).exists() is False


def test_history_survives_a_new_store_instance(tmp_path: Path):
    path = tmp_path / "chat"
    _seed(ChatStore(path))

    restarted = ChatStore(path)

    assert [message["content"] for message in restarted.history()] == [
        "hello",
        "hi there",
    ]


def test_clear_removes_only_the_session(tmp_path: Path):
    path = tmp_path / "chat"
    store = ChatStore(path)
    _seed(store)

    assert store.clear() is True
    assert store.history() == []
    assert store.exists() is False
    assert ChatStore(path).history() == []
    assert store.clear() is False


def test_history_ignores_member_runs_and_keeps_chronological_order(tmp_path: Path):
    store = ChatStore(tmp_path / "chat")

    def team_run(run_id: str, user: str, reply: str, created_at: int) -> TeamRunOutput:
        return TeamRunOutput(
            run_id=run_id,
            session_id=store.session_id,
            team_id=KAIRO_TEAM_NAME,
            input=TeamRunInput(input_content=user),
            content=reply,
            created_at=created_at,
            status=RunStatus.completed,
        )

    def member_run(run_id: str, user: str, reply: str, created_at: int) -> RunOutput:
        return RunOutput(
            run_id=run_id,
            session_id=store.session_id,
            agent_id="transcript-review-agent",
            input=RunInput(input_content=user),
            content=reply,
            created_at=created_at,
            status=RunStatus.completed,
        )

    first = team_run("t1", "first", "reply one", 100)
    second = team_run("t2", "second", "reply two", 200)
    first_member = member_run("m1", "first", "reply one", 105)
    second_member = member_run("m2", "second", "reply two", 205)
    runs = [second_member, second, first_member, first]

    session = TeamSession(
        session_id=store.session_id,
        team_id=KAIRO_TEAM_NAME,
        runs=runs,
    )
    store.db.upsert_session(session)
    for index, run in enumerate(runs):
        store.db.upsert_run(run, session_id=store.session_id, run_index=index)

    history = store.history()

    assert [message["content"] for message in history] == [
        "first",
        "reply one",
        "second",
        "reply two",
    ]
    assert [message["created_at"] for message in history] == [100, 100, 200, 200]


def test_history_includes_the_routed_member_when_unambiguous(tmp_path: Path):
    store = ChatStore(tmp_path / "chat")
    member = RunOutput(
        run_id="m1",
        session_id=store.session_id,
        agent_id="find-agent",
        agent_name="Find Agent",
        input=RunInput(input_content="hello"),
        content="hi there",
        created_at=105,
        status=RunStatus.completed,
    )
    run = TeamRunOutput(
        run_id="r1",
        session_id=store.session_id,
        team_id=KAIRO_TEAM_NAME,
        input=TeamRunInput(input_content="hello"),
        content="hi there",
        created_at=100,
        status=RunStatus.completed,
        member_responses=[member],
    )
    session = TeamSession(
        session_id=store.session_id,
        team_id=KAIRO_TEAM_NAME,
        runs=[run],
    )
    store.db.upsert_session(session)
    store.db.upsert_run(run, session_id=store.session_id, run_index=0)

    assert store.history() == [
        {"role": "user", "content": "hello", "created_at": 100},
        {
            "role": "assistant",
            "content": "hi there",
            "created_at": 100,
            "member": "Find Agent",
        },
    ]


def test_record_turn_duration_persists_and_attaches_to_assistant_message(
    tmp_path: Path,
):
    path = tmp_path / "chat"
    store = ChatStore(path)
    store.set_initial_message("initial table")
    _seed(store, run_id="r1")

    store.record_turn_duration("r1", 12400)

    history = store.history()
    assert "duration_ms" not in history[0]
    assert "duration_ms" not in history[1]
    assert history[2]["duration_ms"] == 12400

    restarted = ChatStore(path)
    assert restarted.history()[2]["duration_ms"] == 12400
    assert (path / "turn_durations.json").is_file()

    restarted.clear()
    assert not (path / "turn_durations.json").exists()
    assert ChatStore(path).history() == []
