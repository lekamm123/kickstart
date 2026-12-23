"""Knowledge ingestion CLI (spec 7.2, developer commands in Section 12).

Usage:
    uv run python -m scripts.ingest_knowledge --manifest data/sources.yaml

Prints the ingestion summary and exits non-zero on errors. Safe by design:
local-file allowlist, no crawling, private-URL blocklist (see app/rag/loader).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from app.config import get_settings
from app.dependencies import build_container
from app.rag.ingest import ingest_manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Ingest the FinAssist knowledge corpus")
    parser.add_argument(
        "--manifest",
        default="data/sources.yaml",
        help="Path to the source manifest YAML",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Print the summary as JSON (for scripts/CI)",
    )
    args = parser.parse_args(argv)

    manifest = Path(args.manifest)
    settings = get_settings()
    container = build_container(settings)

    summary = ingest_manifest(
        manifest, store=container.vector_store, embeddings=container.embeddings
    )

    if args.json:
        print(json.dumps(summary.model_dump(), indent=2))
    else:
        print(
            f"Ingestion complete: {summary.documents} documents, "
            f"{summary.chunks_upserted} chunks upserted, "
            f"{summary.chunks_deleted} obsolete chunks deleted."
        )
        print(
            f"Embedding model: {summary.embedding_model} "
            f"(dim={summary.dimension}, fixture={summary.fixture_embeddings})"
        )
        if summary.errors:
            print("Errors:", file=sys.stderr)
            for err in summary.errors:
                print(f"  - {err}", file=sys.stderr)
            return 1
        print("No errors.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
