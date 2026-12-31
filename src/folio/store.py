"""Pinecone client wrapper — plan.md LLD §9 (Record ID & idempotency), T013.

Everything here is namespace-scoped (FR-021: one namespace per experiment during the lab, one per
approved config in production) and every write is followed by a read-back check (FR-027/SC-004/SC-005)
rather than trusting the upsert call's own success response, since Pinecone writes are eventually
consistent.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from functools import cmp_to_key
from typing import Literal

from pinecone import Pinecone, ServerlessSpec
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

from .document import Record

EMBEDDING_MODEL = "llama-text-embed-v2"  # FR-017 — fixed across all experiments
EMBEDDING_DIMENSION = 1024
EMBEDDING_TOKEN_LIMIT = 2048  # llama-text-embed-v2's documented per-input limit
MAX_UPSERT_BATCH = 1000  # Pinecone's documented per-request record limit
MAX_UPSERT_BYTES = 1_800_000  # stay under Pinecone's hard 2MB/request limit, bytes not records --
# a record's own encoded size varies a lot with its metadata (a full-10-K table chunk's
# original_text can be far larger than a pre-extracted filing's), so the count-based limit above
# alone doesn't protect every document class, only the ones whose chunks happen to stay small.
MAX_EMBED_BATCH = 96  # Pinecone-hosted embedding's documented per-request input limit
MAX_FETCH_BATCH = 100  # index.fetch() puts ids in the URL; keeps requests well under a 414 limit

# 002-metadata-based-retrieval (research.md Unknowns 1-2): a narrative candidate is promoted above
# a competing table candidate only when within this additive score margin of it -- misses cluster
# in the 0.48-0.63 range while hits cluster near 0.9+ (EVALUATION_FINDINGS.md), so a margin targets
# "two close, plausible candidates" without touching a table match that clearly wins outright.
BOOST_MARGIN = 0.05
# How much wider a candidate pool "narrative_boosted" mode fetches before re-ranking down to top_k,
# since the boost can only promote a candidate that was actually retrieved in the first place.
CANDIDATE_MULTIPLIER = 4


@dataclass
class VectorRecord:
    id: str
    values: list[float]
    metadata: dict


class IncompleteRecordError(ValueError):
    """T040/SC-003: a Record is missing required source attribution — refused rather than
    silently written with a blank field."""


def validate_records_complete(records: list[Record]) -> None:
    """Call before upsert (T013/T040): 100% of records in the index must carry a filename, page
    range, section, and position (SC-003) — Pydantic's field types already reject `None` for
    filename/page_start/page_end/position, so this checks the business-rule completeness those
    types alone don't: a non-blank filename, a valid (start <= end, >= 1) page range, and a
    non-negative position. `section` is a `str` (never `None`, see document.py), so the only way
    it could fail this check is a future change loosening its type.
    """
    for r in records:
        if not r.filename.strip():
            raise IncompleteRecordError(f"record {r.record_id}: missing filename")
        if r.page_start < 1 or r.page_end < r.page_start:
            raise IncompleteRecordError(
                f"record {r.record_id}: invalid page range {r.page_start}-{r.page_end}"
            )
        if r.section is None:
            raise IncompleteRecordError(f"record {r.record_id}: missing section")
        if r.position < 0:
            raise IncompleteRecordError(f"record {r.record_id}: invalid position {r.position}")


def _record_size(r: VectorRecord) -> int:
    """Estimated encoded size of one record's upsert payload, in bytes."""
    return len(json.dumps({"id": r.id, "values": r.values, "metadata": r.metadata}))


def _split_by_size(records: list[VectorRecord]) -> list[list[VectorRecord]]:
    """Split `records` into sub-batches each under `MAX_UPSERT_BYTES`. A single record over the
    limit on its own still gets its own one-record batch -- Pinecone will reject it, but splitting
    further wouldn't help, and failing loudly on that one record beats silently dropping it.
    """
    batches: list[list[VectorRecord]] = []
    current: list[VectorRecord] = []
    current_size = 0
    for r in records:
        size = _record_size(r)
        if current and current_size + size > MAX_UPSERT_BYTES:
            batches.append(current)
            current, current_size = [], 0
        current.append(r)
        current_size += size
    if current:
        batches.append(current)
    return batches


class PineconeStore:
    """Thin wrapper — no pipeline logic lives here, only Pinecone mechanics."""

    def __init__(
        self,
        *,
        api_key: str | None = None,
        index_name: str | None = None,
        cloud: str | None = None,
        region: str | None = None,
    ) -> None:
        self._api_key = api_key or os.environ["PINECONE_API_KEY"]
        self._index_name = index_name or os.environ.get("PINECONE_INDEX_NAME", "folio-evidence")
        self._cloud = cloud or os.environ.get("PINECONE_CLOUD", "aws")
        self._region = region or os.environ.get("PINECONE_REGION", "us-east-1")
        self._client = Pinecone(api_key=self._api_key)
        self._index = None

    def ensure_index(self, *, dimension: int = EMBEDDING_DIMENSION) -> None:
        """Create the index if it doesn't exist yet. Idempotent — safe to call every run."""
        existing = {idx["name"] for idx in self._client.list_indexes()}
        if self._index_name not in existing:
            self._client.create_index(
                name=self._index_name,
                dimension=dimension,
                metric="cosine",
                spec=ServerlessSpec(cloud=self._cloud, region=self._region),
            )
            # Serverless index creation is near-instant but not synchronous; poll until ready.
            while not self._client.describe_index(self._index_name).status["ready"]:
                time.sleep(1)
        self._index = self._client.Index(self._index_name)

    def _get_index(self):
        if self._index is None:
            self.ensure_index()
        return self._index

    @retry(
        reraise=True,
        stop=stop_after_attempt(4),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type(Exception),
    )
    def upsert(self, records: list[VectorRecord], *, namespace: str) -> None:
        """Batched upsert respecting both Pinecone's per-request record limit and its per-request
        byte limit (FR-028 generalization) -- a batch of `MAX_UPSERT_BATCH` records can still be
        too many bytes when individual records are large, so each count-capped batch is further
        split on estimated size before it's sent.
        """
        index = self._get_index()
        for i in range(0, len(records), MAX_UPSERT_BATCH):
            for sub_batch in _split_by_size(records[i : i + MAX_UPSERT_BATCH]):
                index.upsert(
                    vectors=[
                        {"id": r.id, "values": r.values, "metadata": r.metadata} for r in sub_batch
                    ],
                    namespace=namespace,
                )

    def read_back(
        self, ids: list[str], *, namespace: str, max_wait_seconds: int = 30
    ) -> set[str]:
        """FR-027/SC-005: confirm IDs are actually present before a caller marks a file complete.

        Returns the subset of `ids` that were found. Polls briefly because serverless writes are
        eventually consistent — a fetch right after upsert can miss records that *are* there.

        `index.fetch()` puts every id in the request URL, not the body — with ~250+ record ids (a
        filing chunked finely enough) that blows past a proxy's URL-length limit and the whole call
        fails with a 414, even though the upsert itself succeeded. Batched at MAX_FETCH_BATCH to stay
        well under that limit regardless of how many chunks one filing produces.
        """
        index = self._get_index()
        deadline = time.monotonic() + max_wait_seconds
        found: set[str] = set()
        remaining = list(ids)
        first_attempt = True
        while remaining and (first_attempt or time.monotonic() < deadline):
            first_attempt = False
            for i in range(0, len(remaining), MAX_FETCH_BATCH):
                batch = remaining[i : i + MAX_FETCH_BATCH]
                result = index.fetch(ids=batch, namespace=namespace)
                found |= set(result.vectors.keys())
            remaining = [i for i in remaining if i not in found]
            if remaining and time.monotonic() < deadline:
                time.sleep(1)
        return found

    def fetch_one(self, record_id: str, *, namespace: str) -> dict | None:
        """FR-039/US1: resolve a single record back to its stored metadata for `folio trace`."""
        index = self._get_index()
        result = index.fetch(ids=[record_id], namespace=namespace)
        vector = result.vectors.get(record_id)
        if vector is None:
            return None
        return {"id": record_id, "metadata": vector.metadata}

    def delete(self, ids: list[str], *, namespace: str) -> None:
        """T046: remove a prior manifest version's now-superseded records, by id — called only
        after the new version's records are written and read-back confirmed (never the reverse),
        so a migration can never leave a document with zero records in the store.
        """
        if not ids:
            return
        index = self._get_index()
        for i in range(0, len(ids), MAX_FETCH_BATCH):
            index.delete(ids=ids[i : i + MAX_FETCH_BATCH], namespace=namespace)

    def search(
        self,
        query_vector: list[float],
        *,
        namespace: str,
        top_k: int = 3,
        mode: Literal["fixed", "narrative_boosted"] = "fixed",
    ) -> list[dict]:
        """FR-017: fixed similarity search is the default and, with `mode="fixed"` (or omitted),
        is unchanged — no filters, no reranking. `mode="narrative_boosted"`
        (002-metadata-based-retrieval FR-003/FR-004) is a new, explicitly-opted-into mode: it does
        not alter the "fixed" path at all, it is an additional behavior a caller must ask for.
        """
        index = self._get_index()
        if mode == "fixed":
            result = index.query(
                vector=query_vector, top_k=top_k, namespace=namespace, include_metadata=True
            )
            return [{"id": m.id, "score": m.score, "metadata": m.metadata} for m in result.matches]

        result = index.query(
            vector=query_vector,
            top_k=top_k * CANDIDATE_MULTIPLIER,
            namespace=namespace,
            include_metadata=True,
        )
        candidates = [{"id": m.id, "score": m.score, "metadata": m.metadata} for m in result.matches]

        def _boosted_score(c: dict) -> float:
            # Narrative chunks get a virtual +BOOST_MARGIN for ranking purposes only -- promotes a
            # narrative candidate only over a table candidate it is already within BOOST_MARGIN of;
            # a table candidate that beats every narrative candidate by more than the margin is
            # unaffected. Each returned result keeps its real, un-adjusted score -- the adjustment
            # is a ranking device, never presented as if it were a similarity score.
            return c["score"] + (BOOST_MARGIN if c["metadata"].get("chunk_type") == "narrative" else 0.0)

        # 003-narrative-boost-constrained (research.md Unknown 2): the boost above is only a valid
        # reason to reorder two candidates from the SAME filing -- a narrative chunk from a
        # different filing is never a relevant answer to a question about a different filing's
        # table, so comparing across filings always falls back to raw, unboosted scores. This is
        # the direct fix for HELDOUT-009 (002-metadata-based-retrieval's own write-up): an unrelated
        # filing's narrative chunk must never outrank a different filing's correct table chunk just
        # because its boosted score happened to land close to it.
        def _compare(a: dict, b: dict) -> int:
            same_filing = a["metadata"].get("filename") == b["metadata"].get("filename")
            a_key = _boosted_score(a) if same_filing else a["score"]
            b_key = _boosted_score(b) if same_filing else b["score"]
            if a_key > b_key:
                return -1
            if a_key < b_key:
                return 1
            return 0

        candidates.sort(key=cmp_to_key(_compare))
        return candidates[:top_k]

    @retry(
        reraise=True,
        stop=stop_after_attempt(4),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        retry=retry_if_exception_type(Exception),
    )
    def embed(
        self, texts: list[str], *, input_type: str = "passage"
    ) -> tuple[list[list[float]], list[int]]:
        """FR-016: no silent truncation — Pinecone's own 'END' truncation mode is used so a call
        never hard-fails on an oversized input, but every index whose *approximate* token count
        exceeds `EMBEDDING_TOKEN_LIMIT` is detected and returned, not silently accepted as if the
        full text had been embedded. Callers (pipeline.py) should flag those chunks for review.
        """
        from .chunk import approx_token_count  # local import: avoid a chunk<->store import cycle

        truncated_indices = [
            i for i, t in enumerate(texts) if approx_token_count(t) > EMBEDDING_TOKEN_LIMIT
        ]

        vectors: list[list[float]] = []
        for i in range(0, len(texts), MAX_EMBED_BATCH):
            batch = texts[i : i + MAX_EMBED_BATCH]
            response = self._client.inference.embed(
                model=EMBEDDING_MODEL,
                inputs=batch,
                parameters={"input_type": input_type, "truncate": "END"},
            )
            vectors.extend(item.values for item in response.data)
        return vectors, truncated_indices
