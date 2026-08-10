"""Command-line entry point for the UL​TY catalogue reliability pipeline."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import pandas as pd

from src.catalogue_quality.config import PipelineConfig
from src.catalogue_quality.pipeline import CataloguePipeline
from src.catalogue_quality.semantic import GeminiSemanticEnricher, SemanticEnrichmentError


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate and clean an ULTY product catalogue")
    parser.add_argument("input", type=Path, help="Input CSV")
    parser.add_argument("--output", type=Path, default=Path("data/output"))
    parser.add_argument("--taxonomy", type=Path, default=Path("data/reference/taxonomy.txt"))
    parser.add_argument("--separator", default=None, help="CSV separator (auto-detected by default)")
    parser.add_argument("--enable-llm", action="store_true", help="Enable Gemini for selected semantic cases")
    parser.add_argument("--gemini-model", default=None, help="Override GOOGLE_GEMINI_MODEL")
    arguments = parser.parse_args()
    frame = pd.read_csv(arguments.input, sep=arguments.separator, engine="python", dtype=str)
    config = PipelineConfig.with_taxonomy_file(arguments.taxonomy) if arguments.taxonomy.exists() else PipelineConfig()
    enricher = None
    if arguments.enable_llm:
        try:
            enricher = GeminiSemanticEnricher(config.taxonomy_paths, model=arguments.gemini_model)
        except SemanticEnrichmentError as error:
            parser.error(str(error))
    result = CataloguePipeline(config, semantic_enricher=enricher).run(frame)
    paths = result.export(arguments.output)
    print(json.dumps({"metrics": result.metrics, "outputs": {key: str(value) for key, value in paths.items()}}, indent=2))


if __name__ == "__main__":
    main()
