"""Unit tests for store.py's own logic (batching, read-back polling) — no live Pinecone needed.

A real Pinecone index was separately smoke-tested by hand (create → upsert → read-back → search) against
the project's actual account; these tests cover the wrapper's internal behavior with a fake index so the
suite runs without credentials.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from folio.document import Record
from folio.store import (
    BOOST_MARGIN,
    MAX_FETCH_BATCH,
    MAX_UPSERT_BATCH,
    MAX_UPSERT_BYTES,
    IncompleteRecordError,
    PineconeStore,
    VectorRecord,
    validate_records_complete,
)


def _store_with_fake_index(fake_index) -> PineconeStore:
    store = PineconeStore(api_key="fake", index_name="fake-index")
    store._index = fake_index
    return store


def test_upsert_splits_into_batches_at_the_documented_limit():
    fake_index = MagicMock()
    store = _store_with_fake_index(fake_index)

    records = [
        VectorRecord(id=f"r{i}", values=[0.0], metadata={}) for i in range(MAX_UPSERT_BATCH + 10)
    ]
    store.upsert(records, namespace="ns")

    assert fake_index.upsert.call_count == 2
    first_call_vectors = fake_index.upsert.call_args_list[0].kwargs["vectors"]
    second_call_vectors = fake_index.upsert.call_args_list[1].kwargs["vectors"]
    assert len(first_call_vectors) == MAX_UPSERT_BATCH
    assert len(second_call_vectors) == 10


def test_upsert_also_splits_a_count_sized_batch_that_is_too_many_bytes():
    """Real-world regression: a us_sec_10k_filing filing's large table chunks made a single
    well-under-MAX_UPSERT_BATCH batch exceed Pinecone's real 2MB/request limit — the count-based
    split alone isn't enough when individual records are large.
    """
    fake_index = MagicMock()
    store = _store_with_fake_index(fake_index)

    # Each record's encoded size is comfortably over MAX_UPSERT_BYTES / 3, so 3 of them must split
    # into at least 2 requests even though 3 is far under MAX_UPSERT_BATCH.
    big_text = "x" * (MAX_UPSERT_BYTES // 2)
    records = [
        VectorRecord(id=f"r{i}", values=[0.0] * 1024, metadata={"original_text": big_text})
        for i in range(3)
    ]

    store.upsert(records, namespace="ns")

    assert fake_index.upsert.call_count > 1
    seen_ids = {
        v["id"] for call in fake_index.upsert.call_args_list for v in call.kwargs["vectors"]
    }
    assert seen_ids == {"r0", "r1", "r2"}
    for call in fake_index.upsert.call_args_list:
        encoded = sum(
            len(json.dumps(v)) for v in call.kwargs["vectors"]
        )
        assert encoded <= MAX_UPSERT_BYTES


def test_read_back_returns_only_what_fetch_actually_reports(monkeypatch):
    fake_index = MagicMock()
    fake_index.fetch.return_value = SimpleNamespace(vectors={"a": object(), "b": object()})
    store = _store_with_fake_index(fake_index)

    found = store.read_back(["a", "b", "c"], namespace="ns", max_wait_seconds=0)

    assert found == {"a", "b"}
    assert "c" not in found


def test_read_back_splits_many_ids_into_batches_to_avoid_a_url_length_limit():
    """Real-world regression: index.fetch() puts ids in the URL, and a single call with ~250+ ids
    hit a real 414 Request-URI Too Large against the live Pinecone API (see
    experiments/04_evaluate/EVALUATION_FINDINGS.md). A single giant fetch() call must never happen.
    """
    fake_index = MagicMock()
    fake_index.fetch.return_value = SimpleNamespace(vectors={})
    store = _store_with_fake_index(fake_index)
    ids = [f"id{i}" for i in range(MAX_FETCH_BATCH + 10)]

    store.read_back(ids, namespace="ns", max_wait_seconds=0)

    assert fake_index.fetch.call_count == 2
    first_call_ids = fake_index.fetch.call_args_list[0].kwargs["ids"]
    second_call_ids = fake_index.fetch.call_args_list[1].kwargs["ids"]
    assert len(first_call_ids) == MAX_FETCH_BATCH
    assert len(second_call_ids) == 10


def test_fetch_one_returns_metadata_for_an_existing_record():
    fake_index = MagicMock()
    fake_index.fetch.return_value = SimpleNamespace(
        vectors={"r1": SimpleNamespace(metadata={"filename": "a.pdf", "page_start": 3})}
    )
    store = _store_with_fake_index(fake_index)

    result = store.fetch_one("r1", namespace="ns")

    assert result == {"id": "r1", "metadata": {"filename": "a.pdf", "page_start": 3}}
    fake_index.fetch.assert_called_once_with(ids=["r1"], namespace="ns")


def test_fetch_one_returns_none_for_a_missing_record():
    fake_index = MagicMock()
    fake_index.fetch.return_value = SimpleNamespace(vectors={})
    store = _store_with_fake_index(fake_index)

    assert store.fetch_one("missing", namespace="ns") is None


def test_search_passes_through_no_filters_top_k(monkeypatch):
    fake_index = MagicMock()
    fake_index.query.return_value = SimpleNamespace(
        matches=[SimpleNamespace(id="x", score=0.9, metadata={"page": 1})]
    )
    store = _store_with_fake_index(fake_index)

    results = store.search([0.1, 0.2], namespace="ns", top_k=3)

    fake_index.query.assert_called_once_with(
        vector=[0.1, 0.2], top_k=3, namespace="ns", include_metadata=True
    )
    assert results == [{"id": "x", "score": 0.9, "metadata": {"page": 1}}]


def test_search_mode_fixed_is_identical_to_the_default_and_to_today(monkeypatch):
    """002-metadata-based-retrieval FR-004: mode="fixed" (and the default, mode omitted) must
    produce the exact same call and the exact same result."""
    fake_index = MagicMock()
    fake_index.query.return_value = SimpleNamespace(
        matches=[SimpleNamespace(id="x", score=0.9, metadata={"page": 1})]
    )
    store = _store_with_fake_index(fake_index)

    default_results = store.search([0.1, 0.2], namespace="ns", top_k=3)
    explicit_results = store.search([0.1, 0.2], namespace="ns", top_k=3, mode="fixed")

    assert fake_index.query.call_count == 2
    assert fake_index.query.call_args_list[0].kwargs == {
        "vector": [0.1, 0.2], "top_k": 3, "namespace": "ns", "include_metadata": True
    }
    assert fake_index.query.call_args_list[1].kwargs == fake_index.query.call_args_list[0].kwargs
    assert default_results == explicit_results == [{"id": "x", "score": 0.9, "metadata": {"page": 1}}]


def _match(id_, score, chunk_type, filename="shared.pdf"):
    # 003-narrative-boost-constrained: every pre-existing call site below omits `filename`, so all
    # of a test's candidates implicitly share the same default filename -- the same-filing
    # comparator treats that exactly like today's single-filing boost behavior, unchanged.
    return SimpleNamespace(id=id_, score=score, metadata={"chunk_type": chunk_type, "filename": filename})


def test_narrative_boosted_promotes_a_close_scoring_narrative_candidate():
    fake_index = MagicMock()
    fake_index.query.return_value = SimpleNamespace(
        matches=[
            _match("table-a", 0.60, "table"),
            _match("narrative-b", 0.60 - BOOST_MARGIN + 0.01, "narrative"),  # well within the margin
            _match("table-c", 0.40, "table"),
        ]
    )
    store = _store_with_fake_index(fake_index)

    results = store.search([0.1], namespace="ns", top_k=2, mode="narrative_boosted")

    assert [r["id"] for r in results] == ["narrative-b", "table-a"]
    # the real, un-adjusted score is still what's returned -- never the boosted ranking value
    assert results[0]["score"] == 0.60 - BOOST_MARGIN + 0.01


def test_narrative_boosted_does_not_displace_a_clearly_winning_table_candidate():
    fake_index = MagicMock()
    fake_index.query.return_value = SimpleNamespace(
        matches=[
            _match("table-a", 0.60, "table"),
            _match("narrative-b", 0.60 - BOOST_MARGIN - 0.01, "narrative"),  # just past the margin
        ]
    )
    store = _store_with_fake_index(fake_index)

    results = store.search([0.1], namespace="ns", top_k=2, mode="narrative_boosted")

    assert [r["id"] for r in results] == ["table-a", "narrative-b"]


def test_narrative_boosted_fetches_a_wider_pool_and_returns_exactly_top_k():
    fake_index = MagicMock()
    fake_index.query.return_value = SimpleNamespace(
        matches=[_match(f"m{i}", 1.0 - i * 0.01, "narrative") for i in range(12)]
    )
    store = _store_with_fake_index(fake_index)

    results = store.search([0.1], namespace="ns", top_k=3, mode="narrative_boosted")

    fake_index.query.assert_called_once_with(
        vector=[0.1], top_k=12, namespace="ns", include_metadata=True
    )
    assert len(results) == 3


def test_narrative_boosted_promotes_a_close_scoring_narrative_candidate_from_the_same_filing():
    """003-narrative-boost-constrained, HELDOUT-004-shaped: today's boost still applies when the
    narrative candidate really is from the same filing as the table candidate it would displace."""
    fake_index = MagicMock()
    fake_index.query.return_value = SimpleNamespace(
        matches=[
            _match("table-a", 0.60, "table", filename="bcb-bancorp.pdf"),
            _match(
                "narrative-b", 0.60 - BOOST_MARGIN + 0.01, "narrative", filename="bcb-bancorp.pdf"
            ),
        ]
    )
    store = _store_with_fake_index(fake_index)

    results = store.search([0.1], namespace="ns", top_k=2, mode="narrative_boosted")

    assert [r["id"] for r in results] == ["narrative-b", "table-a"]


def test_narrative_boosted_does_not_promote_a_close_scoring_candidate_from_a_different_filing():
    """003-narrative-boost-constrained, HELDOUT-009-shaped regression: 002's unconstrained boost
    let a narrative chunk from CSG Systems's filing outrank BCB Bancorp's own correct table chunk,
    purely because the boosted score happened to land close. The same-filing constraint must
    refuse this -- the table candidate keeps its original rank, exactly as if boosting were off."""
    fake_index = MagicMock()
    fake_index.query.return_value = SimpleNamespace(
        matches=[
            _match("bcb-table", 0.5181, "table", filename="bcb-bancorp.pdf"),
            _match(
                "csg-narrative", 0.4939, "narrative", filename="csg-systems.pdf"
            ),  # within BOOST_MARGIN of bcb-table's score, but a different filing entirely
        ]
    )
    store = _store_with_fake_index(fake_index)

    results = store.search([0.1], namespace="ns", top_k=2, mode="narrative_boosted")

    assert [r["id"] for r in results] == ["bcb-table", "csg-narrative"]


def test_narrative_boosted_across_filings_falls_back_to_raw_score_even_when_both_are_narrative():
    """The same-filing constraint is about comparisons across a filing boundary in general, not
    only the table-vs-narrative case -- two narrative candidates from different filings must still
    be ordered by their real scores, never nudged by a boost that only ever makes sense within one
    filing's own candidates."""
    fake_index = MagicMock()
    fake_index.query.return_value = SimpleNamespace(
        matches=[
            _match("narrative-x", 0.70, "narrative", filename="filing-x.pdf"),
            _match("narrative-y", 0.65, "narrative", filename="filing-y.pdf"),
        ]
    )
    store = _store_with_fake_index(fake_index)

    results = store.search([0.1], namespace="ns", top_k=2, mode="narrative_boosted")

    assert [r["id"] for r in results] == ["narrative-x", "narrative-y"]


def _complete_record(**overrides) -> Record:
    defaults = {
        "record_id": "r1",
        "document_id": "d1",
        "manifest_version": "1.0.0",
        "filename": "a.pdf",
        "page_start": 1,
        "page_end": 1,
        "section": "Intro",
        "position": 0,
    }
    defaults.update(overrides)
    return Record(**defaults)


def test_validate_records_complete_accepts_a_fully_populated_record():
    validate_records_complete([_complete_record()])  # must not raise


def test_validate_records_complete_rejects_a_blank_filename():
    with pytest.raises(IncompleteRecordError, match="filename"):
        validate_records_complete([_complete_record(filename="  ")])


def test_validate_records_complete_rejects_an_invalid_page_range():
    with pytest.raises(IncompleteRecordError, match="page range"):
        validate_records_complete([_complete_record(page_start=5, page_end=2)])


def test_validate_records_complete_rejects_a_negative_position():
    with pytest.raises(IncompleteRecordError, match="position"):
        validate_records_complete([_complete_record(position=-1)])


def test_validate_records_complete_accepts_an_empty_section():
    """SC-003 requires section never be None, but "" is honest when no heading exists yet."""
    validate_records_complete([_complete_record(section="")])
