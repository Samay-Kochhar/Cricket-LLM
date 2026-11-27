from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

import streamlit_app
from backend.app.multiformat.transcript import TranscriptCatalog


@pytest.mark.parametrize(
    ("transcript", "draft", "captions", "edited"),
    [
        (
            "show Jaspreet Bumaraz ODI Bowling Economy by Face",
            "show Jasprit Bumrah ODI Bowling Economy by phase",
            [
                "Voice draft changed “Jaspreet Bumaraz” to “Jasprit Bumrah”. You can edit it below.",
                "Voice draft changed “Face” to “phase”. You can edit it below.",
            ],
            "show Jasprit Bumrah ODI Bowling Economy by phase since 2019",
        ),
        (
            "Show Rowan Raen ODI stats",
            "Show Rowan Raen ODI stats",
            ["Check “Rowan Raen” in your draft. Possible spelling: Rowan Rael or Rowan Roen."],
            "Show Rowan Roen ODI stats",
        ),
    ],
)
@pytest.mark.parametrize(
    "voice_settings",
    [
        {},
        {"CRICATLAS_LOCAL_VOICE": "1"},
        {"CRICATLAS_HOSTED_VOICE": "1"},
        {"CRICATLAS_LOCAL_VOICE": "0", "CRICATLAS_HOSTED_VOICE": "0"},
    ],
    ids=["default", "local", "hosted", "old-off-settings"],
)
def test_recording_creates_an_editable_draft_before_submitting(
    monkeypatch, transcript, draft, captions, edited, voice_settings
):
    monkeypatch.delenv("CRICATLAS_LOCAL_VOICE", raising=False)
    monkeypatch.delenv("CRICATLAS_HOSTED_VOICE", raising=False)
    for name, value in voice_settings.items():
        monkeypatch.setenv(name, value)
    catalog = TranscriptCatalog(["Jasprit Bumrah", "Rowan Rael", "Rowan Roen"], [])
    monkeypatch.setattr(streamlit_app, "load_transcript_catalog", lambda _: catalog)
    monkeypatch.setattr(streamlit_app, "transcribe_question", lambda _: transcript)

    chat_input = streamlit_app.st.chat_input
    submitted_audio = iter([SimpleNamespace(audio=object())])

    def chat_input_with_recording(*args, **kwargs):
        prompt = chat_input(*args, **kwargs)
        if kwargs.get("accept_audio"):
            return next(submitted_audio, prompt)
        return prompt

    monkeypatch.setattr(streamlit_app.st, "chat_input", chat_input_with_recording)

    app = AppTest.from_string("""
import streamlit as st
from streamlit_app import read_chat_question

question = read_chat_question()
if question:
    st.write(question)
""").run()

    assert not app.exception
    assert not app.markdown
    assert app.chat_input[0].proto.accept_audio
    assert app.chat_input[0].proto.set_value
    assert app.chat_input[0].proto.value == draft
    assert [item.value for item in app.caption] == captions

    app.chat_input[0].set_value(edited).run()
    assert not app.exception
    assert [item.value for item in app.markdown] == [edited]


def test_voice_review_uses_the_local_player_catalog():
    database = Path(streamlit_app.ROOT) / "data" / "cricket_all.duckdb"
    if not database.is_file():
        pytest.skip("The local all-format cricket database is unavailable")
    catalog = streamlit_app.load_transcript_catalog(streamlit_app._database_signature(database))

    supplied = catalog.review("show Jaspreet Bumaraz ODI Bowling Economy by Face")
    assert supplied.text == "show Jasprit Bumrah ODI Bowling Economy by phase"
    assert [edit.original for edit in supplied.changes] == ["Jaspreet Bumaraz", "Face"]
    assert not supplied.choices

    batting = catalog.review("Show Viraat Kolhi ODI batting strike rate by face with at least 25 balls.")
    assert batting.text == "Show Virat Kohli ODI batting strike rate by phase with at least 25 balls."
    assert not batting.choices

    exact = "Show JJ Bumrah's ODI Bowling Economy by phase since 2019."
    assert catalog.suggestions(exact) == []

    ambiguous = "Compare Virat Kohli and Rohet Sharmma batting average in ODIs."
    draft = catalog.review(ambiguous)
    assert draft.text == ambiguous
    assert draft.choices[0].options[:2] == ("Rohit Sharma", "Mohit Sharma")

    for spoken, expected in (
        ("Show Rose Sharma's ODI batting average.", "Show Rohit Sharma's ODI batting average."),
        ("What is Boomra's ODI bowling economy by phase?", "What is Bumrah's ODI bowling economy by phase?"),
        ("What is Boomras ODI bowling economy by phase?", "What is Bumrah's ODI bowling economy by phase?"),
        ("Show Jasprit Boomra’s ODI bowling economy.", "Show Jasprit Bumrah’s ODI bowling economy."),
        ("Show Jasprit Boomras ODI bowling economy.", "Show Jasprit Bumrah ODI bowling economy."),
        ("What is Ravichandran Ashwin's ODI economy rate?", "What is Ravichandran Ashwin's ODI economy rate?"),
    ):
        assert catalog.review(spoken).text == expected


@pytest.mark.parametrize(
    "spoken, clean, dimension",
    [
        (
            "Show Rasheed Khaan’s bowling economy by Face in the BBL.",
            "Show Rashid Khan’s bowling economy by phase in the BBL.",
            "phase",
        ),
        (
            "Show Joe Rood’s Test runs year by year.",
            "Show Joe Root’s Test runs year by year.",
            "year",
        ),
    ],
)
def test_corrected_drafts_reach_the_same_local_breakdown_as_typed_questions(spoken, clean, dimension):
    from backend.app.multiformat.chat import MultiFormatChat
    from backend.app.multiformat.service import MultiFormatService
    from backend.app.services.chat_service import ChatService
    from backend.app.services.gemini_client import GeminiClient

    database = Path(streamlit_app.ROOT) / "data" / "cricket_all.duckdb"
    if not database.is_file():
        pytest.skip("The local all-format cricket database is unavailable")
    catalog = streamlit_app.load_transcript_catalog(streamlit_app._database_signature(database))

    def unexpected_odi_query(*_):
        pytest.fail("This question should use the all-format records")

    chat = ChatService(
        repository=None,
        query_handler=unexpected_odi_query,
        gemini_client=GeminiClient(None, "unused", "unused"),
        multiformat=MultiFormatChat(MultiFormatService(database)),
        ask_for_format=True,
    )
    draft = catalog.review(spoken)
    assert draft.text == clean
    result = chat.reply(draft.text, []).query_response
    expected = chat.reply(clean, []).query_response
    assert result.status.value == "supported"
    assert result.tables == expected.tables
    assert any(dimension in column.casefold() for column in result.tables[0].columns)
