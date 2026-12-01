# Scholar.AI — Phase 5A Empirical Stress Test & Performance Benchmark Report

**Generated:** 2026-12-01 15:32:09  
**System Version:** `v1.1.2` (FastAPI + SQLAlchemy + Multi-AI Cross-Validation Pipeline)  
**Proposal Targets Verified:** 100% Format Compliance (Page 22), `< 1.0s` Indexed Repository Search at Scale (Page 17), Zero-Wikipedia Peer-Reviewed Grounding, and Cryptographic Security Latency (Page 17).

---

## Executive Summary Scorecard

| Proposal Evaluation Metric | Target | Measured Result | Verdict |
| :--- | :---: | :---: | :---: |
| **4-Tier JSON Schema & Prerequisite Compliance (12 STEM Topics)** | 100% | **12/12 (100.0%)** | **PASS** |
| **End-to-End Export Integrity (`.pptx` / `.pdf` / Google Forms `.gs`)** | 100% | **PPTX 12/12 • PDF 12/12 • GS 12/12** | **PASS** |
| **Zero-Wikipedia Academic Citation Integrity** | 0 Wikipedia | **12/12 clean (Avg 13.17 citations/topic)** | **PASS** |
| **Stage 3B Cross-Company Peer AI Mean Confidence** | >= 4.0 / 5.0 | **4.98 / 5.0** | **PASS** |
| **Mean Full-Pipeline Generation Latency (Stages 1–3B)** | Interactive | **30.23s** (Avg 1211 words, Fallbacks: 0) | **PASS** |
| **Community Library Search Latency @ 1,200 Courses** | `< 1,000 ms` | **Mean 95.05 ms • p95 551.63 ms • Max 587.03 ms** | **PASS** |
| **PBKDF2-HMAC-SHA256 / HS256 JWT / AES-256-GCM Overhead** | Production-grade | **PBKDF2 227.51 ms • JWT 0.625 ms • AES 0.608 ms** | **PASS** |

---

## Benchmark 1: 12-Topic Diverse STEM Format Compliance Stress Test

| Run ID | Discipline | Level | Synthesizer Model | Peer Auditor | Stage 3A | Stage 3B Score | Retries | Latency | Citations (Wiki) | Words | Exports (PPTX/PDF/GS) |
| :---: | :--- | :---: | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| `STEM-01` | Computer Science | Foundational | `gemini-3-flash-preview` | `openai/gpt-oss-120b` | PASS | 5.0/5.0 | 0 (bo:0) | 28.8s | 15 (0) | 1286 | ✓/✓/✓ |
| `STEM-02` | Computer Science | Intermediate | `gemini-3-flash-preview` | `openai/gpt-oss-120b` | PASS | 5.0/5.0 | 0 (bo:0) | 31.62s | 13 (0) | 1281 | ✓/✓/✓ |
| `STEM-03` | Computer Science | Advanced | `gemini-3-flash-preview` | `openai/gpt-oss-120b` | PASS | 5.0/5.0 | 0 (bo:0) | 37.88s | 13 (0) | 1379 | ✓/✓/✓ |
| `STEM-04` | Data Science & AI | Intermediate | `gemini-3-flash-preview` | `openai/gpt-oss-120b` | PASS | 5.0/5.0 | 1 (bo:0) | 43.98s | 12 (0) | 1256 | ✓/✓/✓ |
| `STEM-05` | Mathematics | Foundational | `gemini-3-flash-preview` | `openai/gpt-oss-120b` | PASS | 5.0/5.0 | 0 (bo:0) | 25.66s | 11 (0) | 1021 | ✓/✓/✓ |
| `STEM-06` | Physics | Foundational | `gemini-3-flash-preview` | `openai/gpt-oss-120b` | PASS | 5.0/5.0 | 0 (bo:0) | 25.37s | 13 (0) | 1153 | ✓/✓/✓ |
| `STEM-07` | Biology | Foundational | `gemini-3-flash-preview` | `openai/gpt-oss-120b` | PASS | 4.8/5.0 | 0 (bo:0) | 24.49s | 15 (0) | 1137 | ✓/✓/✓ |
| `STEM-08` | Chemistry | Intermediate | `gemini-3-flash-preview` | `openai/gpt-oss-120b` | PASS | 5.0/5.0 | 0 (bo:0) | 28.1s | 14 (0) | 1239 | ✓/✓/✓ |
| `STEM-09` | Electrical Engineering | Intermediate | `gemini-3-flash-preview` | `openai/gpt-oss-120b` | PASS | 5.0/5.0 | 0 (bo:0) | 37.82s | 12 (0) | 1137 | ✓/✓/✓ |
| `STEM-10` | Mechanical Engineering | Foundational | `gemini-3-flash-preview` | `openai/gpt-oss-120b` | PASS | 5.0/5.0 | 0 (bo:0) | 25.14s | 13 (0) | 1251 | ✓/✓/✓ |
| `STEM-11` | Cybersecurity | Advanced | `gemini-3-flash-preview` | `openai/gpt-oss-120b` | PASS | 5.0/5.0 | 0 (bo:0) | 25.87s | 14 (0) | 1239 | ✓/✓/✓ |
| `STEM-12` | Software Engineering | Intermediate | `gemini-3-flash-preview` | `openai/gpt-oss-120b` | PASS | 5.0/5.0 | 0 (bo:0) | 28.0s | 13 (0) | 1151 | ✓/✓/✓ |

---

## Benchmark 2: Indexed Community Library Search @ 1,200 Courses (Proposal Page 17)

- **Dataset Size:** `1,200` published courses seeded in relational `courses` table with indexed `course_title` and `is_published` columns.
- **Queries Executed:** `50` diverse STEM & edge-case queries via live FastAPI `GET /api/courses/?published_only=true&search=<query>`.
- **Latency Distribution:** Min `3.63 ms` | Mean `95.05 ms` | Median (p50) `40.21 ms` | p95 `551.63 ms` | p99 `587.03 ms` | Max `587.03 ms`.
- **Compliance with `< 1.0 second` (`1,000 ms`) Requirement:** **100.0% PASS** (max latency is `1.7x` faster than the 1.0s ceiling).

---

## Benchmark 3: Security & Cryptographic Overhead (Proposal Page 17)

- **PBKDF2-HMAC-SHA256 (200,000 iterations, hash + verify):** `227.51 ms` mean — strong brute-force resistance while staying well under perceptible login delay.
- **HS256 JWT Token Issue & Signature Verification:** `0.625 ms` mean — negligible per-request overhead.
- **AES-256-GCM BYOK Key Vault Encrypt + Decrypt:** `0.608 ms` mean — authenticated encryption at rest with sub-millisecond runtime.

---

## Raw Empirical Data Exports
- `backend/evaluation_logs/phase5_stem_compliance_results.csv`
- `backend/evaluation_logs/phase5_search_scale_results.csv`
