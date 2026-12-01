"""
Scholar.AI Multi-Model Evaluation & Benchmark Suite (Appendix B Expansion)
Evaluates configured AI models across complexity tiers on:
1. Latency (seconds)
2. JSON Schema Syntax & Formatting Compliance
3. Pedagogical Prerequisite Alignment (Untaught concept check)
4. Conversational Fluff / Self-Correction Retry Count
"""
import os
import json
import asyncio
from typing import List, Dict, Any
from app.core.config import settings
from app.schemas.curriculum import GenerationRequest
from app.services.pipeline import CourseGenerationPipeline


def get_candidate_models() -> List[Dict[str, str]]:
    """Returns all candidate models that currently have an active API key in .env."""
    candidates: List[Dict[str, str]] = []

    if settings.GEMINI_API_KEY:
        candidates.extend([
            {"provider": "gemini", "model": "gemini-3-flash-preview", "label": "Google Gemini 3 Flash"},
            {"provider": "gemini", "model": "gemini-3.1-flash-lite-preview", "label": "Google Gemini 3.1 Flash-Lite"},
        ])

    if settings.GROQ_API_KEY:
        candidates.extend([
            {"provider": "groq", "model": "openai/gpt-oss-120b", "label": "OpenAI GPT-OSS 120B (via Groq Free)"},
            {"provider": "groq", "model": "openai/gpt-oss-20b", "label": "OpenAI GPT-OSS 20B (via Groq Free)"},
        ])

    if settings.OPENROUTER_API_KEY:
        candidates.extend([
            {"provider": "openrouter", "model": "nvidia/nemotron-3-ultra-550b-a55b:free", "label": "NVIDIA Nemotron 3 Ultra 550B (Free)"},
            {"provider": "openrouter", "model": "google/gemma-4-31b-it:free", "label": "Google Gemma 4 31B (Free)"},
        ])

    if settings.XAI_API_KEY:
        candidates.append(
            {"provider": "xai", "model": settings.XAI_MODEL or "grok-3-mini", "label": f"xAI Grok ({settings.XAI_MODEL or 'grok-3-mini'})"}
        )

    if settings.OPENAI_API_KEY:
        candidates.append(
            {"provider": "openai", "model": settings.OPENAI_MODEL or "gpt-4o", "label": f"OpenAI ({settings.OPENAI_MODEL or 'gpt-4o'})"}
        )

    return candidates


async def run_multi_model_benchmark():
    print("=" * 78)
    print("      SCHOLAR.AI: MULTI-MODEL EVALUATION & BENCHMARK SUITE (v0.4)")
    print("=" * 78)

    candidates = get_candidate_models()
    if not candidates:
        print("No live API keys found in .env. Running benchmark in Mock Mode.")
        candidates = [{"provider": "mock", "model": "mock", "label": "Mock Baseline"}]

    print(f"\nDetected {len(candidates)} active model configuration(s) to benchmark:")
    for idx, c in enumerate(candidates, start=1):
        print(f"  [{idx}] {c['label']} (provider='{c['provider']}', model='{c['model']}')")

    # Test topic from Proposal Appendix A.1
    topic = "Introduction to Object-Oriented Programming (OOP) using Python, focusing on Classes, Objects, and Inheritance"
    pipeline = CourseGenerationPipeline(max_retries=2)
    results: List[Dict[str, Any]] = []

    for c in candidates:
        print(f"\n----------------------------------------------------------------------")
        print(f"Benchmarking: {c['label']} [{c['model']}]")
        print(f"----------------------------------------------------------------------")
        req = GenerationRequest(
            topic=topic,
            target_complexity="Foundational",
            provider=c["provider"],
            model=c["model"]
        )
        res = await pipeline.execute(req)
        had_fluff = pipeline.synthesizer_service.last_had_markdown_fluff

        entry = {
            "label": c["label"],
            "provider": res.provider_used,
            "model": res.model_used,
            "latency_seconds": res.latency_seconds,
            "schema_compliant": res.success,
            "pedagogical_valid": res.validation_passed,
            "retry_count": res.retry_count,
            "conversational_fluff": "Present (Stripped)" if had_fluff else "None",
            "module_title": res.module.module_title if res.module else "N/A",
            "citations_count": len(res.module.citations) if res.module else 0,
        }
        results.append(entry)
        print(f"  -> Latency: {entry['latency_seconds']}s | Schema Compliant: {entry['schema_compliant']} | Pedagogical Valid: {entry['pedagogical_valid']} | Retries: {entry['retry_count']}")

    # Export JSON and Markdown tables for Capstone Report Appendix B
    os.makedirs("schemas_export", exist_ok=True)
    json_out = "schemas_export/multi_model_benchmark_results.json"
    md_out = "schemas_export/MULTI_MODEL_BENCHMARK.md"

    with open(json_out, "w", encoding="utf-8") as f:
        json.dump(results, f, indent=2)

    md_lines = [
        "# Scholar.AI — Multi-Model Evaluation Matrix (Appendix B Expansion)\n",
        f"**Benchmark Topic**: *{topic}*\n",
        "| Model Tested | Provider Gateway | Latency (s) | JSON Schema Compliance | Pedagogical Validation | Self-Correction Retries | Conversational Fluff |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in results:
        schema_str = "100% (0 Errors)" if r["schema_compliant"] else "Failed"
        ped_str = "Passed" if r["pedagogical_valid"] else "Failed"
        md_lines.append(
            f"| **{r['label']}** (`{r['model']}`) | {r['provider']} | {r['latency_seconds']}s | {schema_str} | {ped_str} | {r['retry_count']} | {r['conversational_fluff']} |"
        )

    with open(md_out, "w", encoding="utf-8") as f:
        f.write("\n".join(md_lines) + "\n")

    print("\n" + "=" * 78)
    print("      BENCHMARK SUMMARY TABLE")
    print("=" * 78)
    for line in md_lines[2:]:
        print(line)
    print("\nSaved benchmark report to:", md_out)
    print("Saved raw JSON metrics to:", json_out)


if __name__ == "__main__":
    asyncio.run(run_multi_model_benchmark())
