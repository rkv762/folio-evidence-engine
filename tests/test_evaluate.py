"""Unit tests for evaluate.py's run_experiment — 002-metadata-based-retrieval T010.

A fake store stands in here, same style as test_pipeline.py's FakeStore and test_store.py's fake
index, so these run without Pinecone credentials.
"""

from __future__ import annotations

from folio.evaluate import run_experiment
from folio.score import GoldenQuestion


class FakeStore:
    def __init__(self):
        self.search_calls: list[dict] = []

    def embed(self, texts, *, input_type="passage"):
        return [[0.1] * 1024 for _ in texts], []

    def search(self, query_vector, *, namespace, top_k=3, mode="fixed"):
        self.search_calls.append({"namespace": namespace, "top_k": top_k, "mode": mode})
        return [
            {
                "id": "r1",
                "score": 0.9,
                "metadata": {
                    "filename": "a.pdf",
                    "page_start": 1,
                    "page_end": 1,
                    "original_text": "some text",
                },
            }
        ]


def _question() -> GoldenQuestion:
    return GoldenQuestion(
        question_id="Q1",
        question="What was revenue?",
        expected_answer="$1",
        citations=[("a.pdf", 1)],
        ground_truth_context="Revenue was $1.",
        difficulty="easy",
        category="figure",
        answerable=True,
    )


def test_run_experiment_defaults_to_fixed_mode_matching_todays_behavior():
    store = FakeStore()

    run_experiment([_question()], store=store, namespace="ns")

    assert store.search_calls == [{"namespace": "ns", "top_k": 3, "mode": "fixed"}]


def test_run_experiment_threads_retrieval_mode_through_to_store_search():
    store = FakeStore()

    run_experiment([_question()], store=store, namespace="ns", retrieval_mode="narrative_boosted")

    assert store.search_calls == [{"namespace": "ns", "top_k": 3, "mode": "narrative_boosted"}]
