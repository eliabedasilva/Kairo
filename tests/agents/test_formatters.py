from kairo.agents.formatters import (
    format_cuts_table,
    format_panels_table,
    format_suggestions_table,
    format_transcript_table,
)


def _lines(table: str) -> list[str]:
    return table.splitlines()


def test_format_transcript_table_from_mapping_sorts_ids_and_formats_times():
    segments = {
        2: {"start": 5.1, "end": 8.0, "text": "Ha ha ha!"},
        0: {"start": 0.0, "end": 2.4, "text": "olá tudo bem?"},
        1: {"start": 2.4, "end": 5.1, "text": "Foi quando decidi hackear você."},
    }

    table = format_transcript_table(segments)

    assert _lines(table) == [
        "| segment_id | start | end | text |",
        "| --- | --- | --- | --- |",
        "| 0 | 0.00s | 2.40s | olá tudo bem? |",
        "| 1 | 2.40s | 5.10s | Foi quando decidi hackear você. |",
        "| 2 | 5.10s | 8.00s | Ha ha ha! |",
    ]


def test_format_transcript_table_accepts_persisted_list():
    segments = [
        {"start": 0.0, "end": 1.5, "text": "primeira"},
        {"start": 1.5, "end": 3.0, "text": "segunda"},
    ]

    table = format_transcript_table(segments)

    assert _lines(table) == [
        "| segment_id | start | end | text |",
        "| --- | --- | --- | --- |",
        "| 0 | 0.00s | 1.50s | primeira |",
        "| 1 | 1.50s | 3.00s | segunda |",
    ]


def test_format_transcript_table_escapes_pipes_and_flattens_newlines():
    segments = [
        {
            "start": 0.0,
            "end": 1.0,
            "text": "linha a | linha b\nlinha c\r\nlinha d",
        }
    ]

    table = format_transcript_table(segments)

    rows = _lines(table)
    assert len(rows) == 3
    assert rows[2] == "| 0 | 0.00s | 1.00s | linha a \\| linha b linha c linha d |"
    assert "\nlinha" not in table


def test_format_suggestions_table_headers_rows_and_blank_proposed_text():
    suggestions = [
        {
            "id": "S1",
            "segment_id": 3,
            "type": "delete",
            "proposed_text": None,
            "reason": "isolated laughter",
            "status": "pending",
        },
        {
            "id": "S2",
            "segment_id": 5,
            "type": "edit",
            "proposed_text": "fixed | text",
            "reason": "phonetic fix\nsecond line",
            "status": "applied",
        },
    ]

    table = format_suggestions_table(suggestions)

    assert _lines(table) == [
        "| suggestion_id | segment_id | action | proposed_text | reason | status |",
        "| --- | --- | --- | --- | --- | --- |",
        "| S1 | 3 | delete |  | isolated laughter | pending |",
        "| S2 | 5 | edit | fixed \\| text | phonetic fix second line | applied |",
    ]


def test_format_cuts_table_uses_start_and_end_segment_text():
    candidates = [
        {
            "id": "C1",
            "start_segment": 0,
            "end_segment": 5,
            "start": 0.0,
            "end": 12.0,
            "title": "Abertura",
            "status": "confirmed",
        },
        {
            "id": "C2",
            "start_segment": 2,
            "end_segment": 7,
            "start": 4.0,
            "end": 16.5,
            "title": "Twist | final",
            "status": "proposed",
        },
    ]
    segments = [
        {"start": float(i), "end": float(i) + 1, "text": f"line {i} | extra"}
        for i in range(8)
    ]

    table = format_cuts_table(candidates, segments)

    assert _lines(table) == [
        "| id | segments | start_text | end_text | title | status |",
        "| --- | --- | --- | --- | --- | --- |",
        "| C1 | 0-5 | line 0 \\| extra | line 5 \\| extra | Abertura | confirmed |",
        "| C2 | 2-7 | line 2 \\| extra | line 7 \\| extra | Twist \\| final | proposed |",
    ]


def test_format_cuts_table_accepts_segment_mapping_and_blank_fallbacks():
    segments = {
        0: {"start": 0.0, "end": 1.0, "text": "first line"},
        5: {"start": 5.0, "end": 6.0, "text": "last line"},
    }
    table = format_cuts_table(
        [
            {
                "id": "C1",
                "start_segment": 0,
                "end_segment": 5,
                "title": "",
                "status": "",
            },
            {
                "id": "C2",
                "start_segment": 9,
                "end_segment": 10,
                "start_text": "fallback start",
                "end_text": "fallback end",
                "title": "Fallback",
                "status": "proposed",
            },
        ],
        segments,
    )

    assert _lines(table)[2] == "| C1 | 0-5 | first line | last line |  |  |"
    assert (
        _lines(table)[3]
        == "| C2 | 9-10 | fallback start | fallback end | Fallback | proposed |"
    )


def _panel(panel_index: int, start_segment: int, end_segment: int, text: str) -> dict:
    return {
        "panel_index": panel_index,
        "start_segment": start_segment,
        "end_segment": end_segment,
        "start": float(start_segment) * 2.0,
        "end": float(end_segment) * 2.0 + 2.0,
        "words": len(text.split()),
        "text": text,
    }


def test_format_panels_table_emits_p1_to_p6_rows():
    panels = [
        _panel(1, 0, 0, "line zero"),
        _panel(2, 1, 1, "line one"),
        _panel(3, 2, 2, "line two"),
        _panel(4, 3, 3, "line three"),
        _panel(5, 4, 5, "line four | line five"),
        _panel(6, 6, 6, "line six"),
    ]
    candidates = [
        {
            "cut_id": "C1",
            "status": "confirmed",
            "panels": panels,
        }
    ]

    table = format_panels_table(candidates)

    rows = _lines(table)
    assert rows[0] == "| cut_id | status | panel | segments | start | end | text |"
    assert rows[1] == "| --- | --- | --- | --- | --- | --- | --- |"
    assert len(rows) == 8
    assert rows[2] == "| C1 | confirmed | P1 | 0-0 | 0.00s | 2.00s | line zero |"
    assert rows[3] == "| C1 | confirmed | P2 | 1-1 | 2.00s | 4.00s | line one |"
    assert rows[4] == "| C1 | confirmed | P3 | 2-2 | 4.00s | 6.00s | line two |"
    assert rows[5] == "| C1 | confirmed | P4 | 3-3 | 6.00s | 8.00s | line three |"
    assert (
        rows[6]
        == "| C1 | confirmed | P5 | 4-5 | 8.00s | 12.00s | line four \\| line five |"
    )
    assert rows[7] == "| C1 | confirmed | P6 | 6-6 | 12.00s | 14.00s | line six |"
