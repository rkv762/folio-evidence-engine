"""Unit tests for manifest.py — tasks.md T012."""

import json

import pytest

from folio.manifest import Manifest, ManifestMissingProofError, ManifestNotApprovedError


def _write(tmp_path, data):
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(data))
    return path


def test_approved_class_without_experiment_pointer_is_rejected_on_load(tmp_path):
    data = {
        "version": "0.1.0",
        "classes": {
            "annual_report": {
                "document_class": "annual_report",
                "status": "approved",
                "parser": "docling",
                "chunking_strategy": "structure_aware",
                # justifying_experiment deliberately omitted
            }
        },
    }
    with pytest.raises(ManifestMissingProofError):
        Manifest.load(_write(tmp_path, data))


def test_draft_class_cannot_be_used_for_production(tmp_path):
    data = {
        "version": "0.1.0",
        "classes": {
            "annual_report": {
                "document_class": "annual_report",
                "status": "draft",
                "parser": "docling",
                "chunking_strategy": "structure_aware",
            }
        },
    }
    manifest = Manifest.load(_write(tmp_path, data))
    with pytest.raises(ManifestNotApprovedError):
        manifest.approved_entry("annual_report")


def test_unknown_class_is_rejected_not_defaulted(tmp_path):
    data = {"version": "0.1.0", "classes": {}}
    manifest = Manifest.load(_write(tmp_path, data))
    with pytest.raises(ManifestNotApprovedError):
        manifest.approved_entry("some_unseen_class")


def test_approved_class_with_experiment_pointer_resolves(tmp_path):
    data = {
        "version": "0.1.0",
        "classes": {
            "annual_report": {
                "document_class": "annual_report",
                "status": "approved",
                "parser": "docling",
                "chunking_strategy": "structure_aware",
                "justifying_experiment": "experiments/04_evaluate/annual_report_structure_aware.json",
                "namespace": "annual_report_v1",
            }
        },
    }
    manifest = Manifest.load(_write(tmp_path, data))
    entry = manifest.approved_entry("annual_report")
    assert entry.namespace == "annual_report_v1"
