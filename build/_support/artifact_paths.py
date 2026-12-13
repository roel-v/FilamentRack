"""Canonical repository-local artifact path generation."""

from __future__ import annotations

from pathlib import Path
import re


REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
ARTIFACT_ROOT = REPOSITORY_ROOT / ".artifacts"
OUTPUT_ROOT = ARTIFACT_ROOT / "output"
REFERENCE_ROOT = ARTIFACT_ROOT / "reference"
TEMPORARY_ROOT = ARTIFACT_ROOT / "tmp"

_ARTIFACT_ID_PATTERN = re.compile(r"^[a-z][a-z0-9_]*$")
_FAMILY_PATTERN = re.compile(r"^[a-z][a-z0-9-]*$")
_EXTENSION_PATTERN = re.compile(r"^[a-z0-9]+$")


def validate_artifact_id(artifact_id: str) -> str:
    """Return a canonical snake_case artifact ID or fail clearly."""
    if not isinstance(artifact_id, str) or not _ARTIFACT_ID_PATTERN.fullmatch(artifact_id):
        raise ValueError(
            "Artifact ID must be lowercase snake_case and start with a letter: "
            f"{artifact_id!r}"
        )
    return artifact_id


def validate_family(family: str) -> str:
    """Return a canonical kebab-case artifact family or fail clearly."""
    if not isinstance(family, str) or not _FAMILY_PATTERN.fullmatch(family):
        raise ValueError(
            "Artifact family must be lowercase kebab-case and start with a letter: "
            f"{family!r}"
        )
    return family


def artifact_filename(artifact_id: str, extension: str) -> str:
    """Derive the only permitted filename for an artifact identity and type."""
    validate_artifact_id(artifact_id)
    if not isinstance(extension, str) or not _EXTENSION_PATTERN.fullmatch(extension):
        raise ValueError(f"Artifact extension must be lowercase alphanumeric: {extension!r}")
    return f"{artifact_id}.{extension}"


def output_directory(family: str) -> Path:
    """Return the canonical shallow output directory for one product or entry point."""
    return OUTPUT_ROOT / validate_family(family)


def output_path(directory: Path, artifact_id: str, extension: str) -> Path:
    """Resolve a canonical filename directly below an explicitly selected directory."""
    return Path(directory).resolve() / artifact_filename(artifact_id, extension)
