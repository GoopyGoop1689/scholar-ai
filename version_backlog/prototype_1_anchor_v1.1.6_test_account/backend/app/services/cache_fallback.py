"""
Scholar.AI — Safe Cached Fallback Service (v1.0.6)
Implements Capstone Proposal Pages 9, 16 & 22 resilience guarantees:
  - Persists every Stage 3A/3B validated module into SQLite (`generation_cache`).
  - When all live AI providers exhaust exponential-backoff retries or rate limits,
    serves the best verified cached curriculum (exact match -> semantic token match -> saved course module)
    so educators never hit a 500 outage screen.
"""
import datetime
import json
import logging
import re
from typing import Optional, Set, Tuple
from app.core.database import SessionLocal
from app.models.entities import CourseModule, GenerationCache
from app.schemas.curriculum import (
    Citation,
    CourseModuleSchema,
    MiniAssessment,
    PracticalApplication,
    ProblemSolvingScenario,
    TheorySection,
)

logger = logging.getLogger(__name__)

_CACHE_STOPWORDS = {
    "a", "an", "and", "the", "of", "in", "to", "for", "with", "using", "on", "by",
    "intro", "introduction", "course", "module", "lesson", "unit", "fundamentals",
    "foundational", "intermediate", "advanced", "basics", "guide", "overview", "study"
}


def normalize_topic_key(topic: str) -> str:
    clean = re.sub(r"[^a-z0-9\s]+", " ", (topic or "").lower())
    return re.sub(r"\s+", " ", clean).strip()[:240]


def _tokenize(text: str) -> Set[str]:
    norm = normalize_topic_key(text)
    toks = {t for t in norm.split() if len(t) >= 2 and t not in _CACHE_STOPWORDS}
    return toks or {t for t in norm.split() if len(t) >= 2}


def _topic_similarity(a: str, b: str) -> float:
    na, nb = normalize_topic_key(a), normalize_topic_key(b)
    if not na or not nb:
        return 0.0
    if na == nb:
        return 1.0
    ta, tb = _tokenize(a), _tokenize(b)
    if not ta or not tb:
        return 0.0
    overlap = ta & tb
    if not overlap:
        return 0.0
    jaccard = len(overlap) / len(ta | tb)
    containment = len(overlap) / min(len(ta), len(tb))
    return round(max(jaccard, 0.72 * containment if len(overlap) >= 2 or len(ta) == 1 else jaccard), 2)


class SafeCurriculumCache:
    """SQLite-backed validated curriculum cache for Safe Cached Fallback."""

    @staticmethod
    def save_validated_module(
        topic: str,
        target_complexity: str,
        module: CourseModuleSchema,
        provider_used: str = "default",
        model_used: str = "default"
    ) -> None:
        norm = normalize_topic_key(topic)
        if not norm:
            return
        comp = (target_complexity or "Intermediate").strip()
        db = SessionLocal()
        try:
            existing = db.query(GenerationCache).filter(
                GenerationCache.topic_norm == norm,
                GenerationCache.target_complexity == comp
            ).first()
            mod_json = module.model_dump_json()
            if existing:
                existing.original_topic = topic[:500]
                existing.module_json = mod_json
                existing.provider_used = (provider_used or "default")[:120]
                existing.model_used = (model_used or "default")[:120]
                existing.updated_at = datetime.datetime.utcnow()
            else:
                db.add(GenerationCache(
                    topic_norm=norm,
                    original_topic=topic[:500],
                    target_complexity=comp,
                    module_json=mod_json,
                    provider_used=(provider_used or "default")[:120],
                    model_used=(model_used or "default")[:120],
                    hit_count=0
                ))
            db.commit()
        except Exception as exc:
            logger.debug(f"SafeCurriculumCache save skipped: {exc}")
            db.rollback()
        finally:
            db.close()

    @staticmethod
    def lookup_safe_fallback(
        topic: str,
        target_complexity: str
    ) -> Optional[Tuple[CourseModuleSchema, str]]:
        """
        Attempts to retrieve a previously verified module from SQLite `generation_cache`
        (or existing `course_modules`) matching the requested topic.
        Returns (CourseModuleSchema, source_description) or None if no relevant cache exists.
        """
        norm = normalize_topic_key(topic)
        comp = (target_complexity or "Intermediate").strip()
        if not norm:
            return None

        db = SessionLocal()
        try:
            # 1. Exact topic + complexity match in generation_cache
            exact = db.query(GenerationCache).filter(
                GenerationCache.topic_norm == norm,
                GenerationCache.target_complexity == comp
            ).first()
            if exact:
                mod = CourseModuleSchema.model_validate_json(exact.module_json)
                exact.hit_count = (exact.hit_count or 0) + 1
                db.commit()
                return mod, f"Exact Verified Cache ({exact.model_used}, {comp})"

            # 2. Best similarity match across generation_cache
            all_entries = db.query(GenerationCache).order_by(GenerationCache.updated_at.desc()).limit(100).all()
            best_entry = None
            best_score = 0.0
            for entry in all_entries:
                sim = _topic_similarity(topic, entry.original_topic)
                if entry.target_complexity.lower() == comp.lower():
                    sim = min(1.0, sim + 0.05)
                if sim >= 0.50 and sim > best_score:
                    best_score = sim
                    best_entry = entry
            if best_entry:
                mod = CourseModuleSchema.model_validate_json(best_entry.module_json)
                mod.target_complexity = comp
                best_entry.hit_count = (best_entry.hit_count or 0) + 1
                db.commit()
                return mod, f"Verified Topic Cache ({int(best_score * 100)}% match, {best_entry.model_used})"

            # 3. Fallback search across previously validated saved course_modules
            saved_mods = db.query(CourseModule).order_by(CourseModule.module_id.desc()).limit(60).all()
            best_saved = None
            best_saved_sim = 0.0
            for m in saved_mods:
                sim = _topic_similarity(topic, m.module_title)
                if sim >= 0.55 and sim > best_saved_sim:
                    best_saved_sim = sim
                    best_saved = m
            if best_saved:
                mod = CourseModuleSchema(
                    module_title=best_saved.module_title,
                    sequence_order=1,
                    target_complexity=comp,
                    theory=TheorySection.model_validate_json(best_saved.theory_content),
                    practical_application=PracticalApplication.model_validate_json(best_saved.practical_project),
                    problem_solving_scenario=ProblemSolvingScenario.model_validate_json(best_saved.problem_scenario),
                    mini_assessment=MiniAssessment.model_validate_json(best_saved.questions_json),
                    citations=[Citation.model_validate(c) for c in json.loads(best_saved.citations_json or "[]")]
                )
                return mod, f"Verified Repository Module Cache ({int(best_saved_sim * 100)}% match)"
        except Exception as exc:
            logger.debug(f"SafeCurriculumCache lookup failed: {exc}")
        finally:
            db.close()

        return None

    @staticmethod
    def get_stats() -> dict:
        db = SessionLocal()
        try:
            total = db.query(GenerationCache).count()
            hits = sum((r.hit_count or 0) for r in db.query(GenerationCache).all())
            return {"cached_modules": total, "fallback_hits": hits}
        except Exception:
            return {"cached_modules": 0, "fallback_hits": 0}
        finally:
            db.close()
