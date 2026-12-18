"""
Scholar.AI — Recognized Authoritative Curriculum & Course Outline Resource Bank (v0.5)
Grounded in:
1. ACM/IEEE-CS/AAAI Computer Science Curricula 2023 (CS2023) — DOI: https://doi.org/10.1145/3664191
2. Official Python Software Foundation Language Documentation — https://docs.python.org/3/
3. Peer-Reviewed Computer Science Textbooks (Lott & Phillips, 2021; Gamma et al., 1994; Cormen et al., 2022)
"""
import json
import re
import logging
import httpx
from typing import Dict, Any, List, Optional
from app.core.config import settings
from app.schemas.curriculum import Citation

logger = logging.getLogger(__name__)

# In-memory LRU cache for Universal Semantic AI Topic Classification
_SEMANTIC_TOPIC_CACHE: Dict[str, Dict[str, Any]] = {}

# Primary Focused Technical Domain for Scholar.AI
PRIMARY_TECHNICAL_DOMAIN = {
    "discipline": "Computer Science (ACM/IEEE-CS/AAAI CS2023)",
    "knowledge_area": "SDF — Software Development Fundamentals & AL — Algorithms and Complexity",
    "course_code": "CSC2023-SDF",
    "course_title": "Object-Oriented Programming and Algorithmic Data Structures in Python",
    "standard_reference": "Kumar et al. (2024). Computer Science Curricula 2023 (CS2023). ACM/IEEE-CS/AAAI Joint Task Force. https://doi.org/10.1145/3664191"
}

# Curated ACM/IEEE CS2023 Course Outlines & Knowledge Units
ACM_IEEE_CURRICULUM_BANK: Dict[str, Dict[str, Any]] = {
    "oop": {
        "ku_code": "CS2023-SDF-OOP & PL-OOP",
        "ku_title": "Object-Oriented Programming Fundamentals (Classes, Objects, Encapsulation, Inheritance, Polymorphism)",
        "course_outline_weeks": [
            "Unit 1: Object-Oriented Design Paradigm — Classes as Blueprints and Object Instantiation",
            "Unit 2: State & Behavior — Instance Attributes, Class Attributes, __init__ Constructor, and self Reference",
            "Unit 3: Information Hiding & Encapsulation — Public, _Protected, __Private Name Mangling, and @property Getters/Setters",
            "Unit 4: Class Hierarchies & Inheritance — Base/Derived Classes, super().__init__() Chaining, and Code Reuse",
            "Unit 5: Polymorphism & Dynamic Dispatch — Method Overriding, Duck Typing, and Abstract Interfaces"
        ],
        "expected_syllabus_keywords": [
            "class",
            "object",
            "__init__",
            "self",
            "attribute",
            "method",
            "encapsulation",
            "inheritance",
            "super",
            "polymorphism"
        ],
        "cs2023_learning_outcomes": [
            "[CS2023-SDF-OOP-LO1 (Know/Understand)] Explain the relationship between classes and objects, and distinguish between instance state and class-level state.",
            "[CS2023-SDF-OOP-LO2 (Apply)] Design and implement a modular Python class utilizing encapsulation and constructor initialization.",
            "[CS2023-SDF-OOP-LO3 (Apply/Analyze)] Construct a multi-level inheritance hierarchy using super() and method overriding to eliminate code duplication.",
            "[CS2023-SDF-OOP-LO4 (Evaluate)] Critically evaluate object-oriented designs for prerequisite consistency, coupling, and extensibility."
        ],
        "citations": [
            Citation(
                title="ACM/IEEE-CS/AAAI Computer Science Curricula 2023 (CS2023) — SDF: Software Development Fundamentals",
                url="https://doi.org/10.1145/3664191",
                snippet="Mandates core competencies in object-oriented decomposition, encapsulation of state, inheritance hierarchies, and polymorphic dispatch."
            ),
            Citation(
                title="Python Software Foundation (2026) — The Python Tutorial, Section 9: Classes",
                url="https://docs.python.org/3/tutorial/classes.html",
                snippet="Authoritative specification for Python class syntax, instance objects, method objects, inheritance, and private variables."
            ),
            Citation(
                title="Lott, S. F., & Phillips, D. (2021). Python 3 Object-Oriented Programming (4th ed.). Packt Publishing.",
                url="https://www.packtpub.com/en-us/product/python-3-object-oriented-programming-9781801077262",
                snippet="Industry and academic reference covering object-oriented design principles, inheritance vs. composition, and Pythonic data modeling."
            ),
            Citation(
                title="Gamma, E., Helm, R., Johnson, R., & Vlissides, J. (1994). Design Patterns: Elements of Reusable Object-Oriented Software. Addison-Wesley.",
                url="https://dl.acm.org/doi/book/10.5555/186897",
                snippet="Foundational software engineering text establishing interface-based programming and object-oriented behavioral contracts."
            )
        ]
    },
    "data_structures": {
        "ku_code": "CS2023-SDF-DS & AL-Foundations",
        "ku_title": "Fundamental Data Structures and Asymptotic Complexity Analysis",
        "course_outline_weeks": [
            "Unit 1: Abstract Data Types (ADTs) and Asymptotic Time/Space Complexity (Big-O, Big-Omega, Big-Theta)",
            "Unit 2: Linear Structures — Dynamic Arrays, Singly/Doubly Linked Lists, and Pointer Manipulation",
            "Unit 3: LIFO & FIFO Access — Stack and Queue Implementations and Call-Stack Execution",
            "Unit 4: Hash Tables — Hash Functions, Collision Resolution (Chaining vs. Open Addressing), and O(1) Lookup",
            "Unit 5: Trees & Priority Queues — Binary Search Trees (BST) and Binary Heaps"
        ],
        "expected_syllabus_keywords": [
            "big-o",
            "complexity",
            "array",
            "linked list",
            "stack",
            "queue",
            "hash",
            "collision",
            "tree",
            "node"
        ],
        "cs2023_learning_outcomes": [
            "[CS2023-SDF-DS-LO1 (Know/Understand)] Compare worst-case and average-case time/space bounds of linear and hash-based data structures.",
            "[CS2023-SDF-DS-LO2 (Apply)] Implement custom Node-based and array-backed data structures in Python.",
            "[CS2023-SDF-DS-LO3 (Analyze)] Select optimal data structures to resolve throughput and memory bottlenecks in real-world engineering scenarios."
        ],
        "citations": [
            Citation(
                title="ACM/IEEE-CS/AAAI Computer Science Curricula 2023 (CS2023) — SDF-Data Structures & AL-Foundations",
                url="https://doi.org/10.1145/3664191",
                snippet="Defines required undergraduate mastery of arrays, linked lists, stacks, queues, hash tables, and asymptotic complexity analysis."
            ),
            Citation(
                title="Cormen, T. H., Leiserson, C. E., Rivest, R. L., & Stein, C. (2022). Introduction to Algorithms (4th ed.). MIT Press.",
                url="https://mitpress.mit.edu/9780262046305/introduction-to-algorithms/",
                snippet="Canonical algorithmic reference for asymptotic notation, elementary data structures, hash tables, and search trees."
            ),
            Citation(
                title="Python Software Foundation (2026) — Data Structures & collections Module Documentation",
                url="https://docs.python.org/3/tutorial/datastructures.html",
                snippet="Official documentation for Python lists, dicts, sets, tuples, and collections.deque complexity characteristics."
            )
        ]
    }
}


def _classify_topic_universal_fallback(topic: str) -> Dict[str, Any]:
    """
    Cross-disciplinary fallback classifier covering Computer Science, Mechanical/DIY Engineering,
    Physics, Chemistry, Biology, Mathematics, Economics, and General STEM when offline.
    """
    t_lower = (topic or "").lower().strip()

    # Cross-disciplinary discipline detection
    if any(k in t_lower for k in ["diy", "recycle", "upcycle", "mechanic", "kinematic", "gear", "lever", "pulley", "structural", "material", "thermodynamic", "fluid", "cad"]):
        discipline = "Mechanical, Materials & Sustainable Engineering"
    elif any(k in t_lower for k in ["biology", "genetics", "mendelian", "punnett", "cell", "dna", "rna", "crispr", "ecology", "anatomy", "physiology", "protein"]):
        discipline = "Biological & Life Sciences"
    elif any(k in t_lower for k in ["chemistry", "organic", "inorganic", "alkane", "periodic", "stoichiometry", "titration", "molecular", "electrochemistry"]):
        discipline = "Chemistry & Molecular Sciences"
    elif any(k in t_lower for k in ["physics", "newton", "electromagnetism", "optics", "quantum", "relativity", "wave", "circuit", "voltage"]):
        discipline = "Physics & Physical Sciences"
    elif any(k in t_lower for k in ["economics", "supply and demand", "microeconomics", "macroeconomics", "finance", "stochastic", "econometrics", "accounting", "market"]):
        discipline = "Economics, Finance & Quantitative Social Sciences"
    elif any(k in t_lower for k in ["calculus", "linear algebra", "differential equation", "topology", "probability", "statistics", "matrix", "geometry"]):
        discipline = "Mathematics & Applied Statistics"
    elif any(k in t_lower for k in ["robot", "drone", "arduino", "sensor", "pid", "embedded", "iot", "control"]):
        discipline = "Robotics, Cyber-Physical & Control Systems Engineering"
    else:
        discipline = "Computer Science & Software Engineering (ACM/IEEE CS2023)"

    foundational_markers = [
        "programming 1", "programming i", "cs1", "cs 101", "cs101", "101",
        "intro to", "introduction to", "basic", "fundamentals", "elementary",
        "variables", "loops", "conditionals", "if-else", "hello world",
        "beginner", "procedural programming", "first-year", "year 1",
        "diy", "recycle", "upcycle", "maker", "craft", "simple machine",
        "household", "everyday", "mendelian", "punnett", "supply and demand",
        "stoichiometry", "newton's laws", "cell structure", "arithmetic"
    ]
    advanced_markers = [
        "compiler", "distributed", "consensus", "raft", "paxos",
        "deep learning", "transformer", "neural", "cryptography", "zero-trust",
        "kernel", "quantum", "cyber-physical", "autonomous", "pid",
        "reinforcement learning", "microservices", "blockchain", "byzantine",
        "formal verification", "year 3", "final year", "advanced",
        "stochastic", "finite element", "partial differential", "econometrics",
        "crispr", "epigenetics", "nonlinear", "navier-stokes", "electrodynamics"
    ]

    if any(k in t_lower for k in foundational_markers):
        canonical_tier = "Foundational"
        rationale = (
            f"'{topic}' in {discipline} relies on introductory concepts, direct empirical/hands-on observation, "
            f"or first-year foundations without requiring multi-year university prerequisite chains."
        )
    elif any(k in t_lower for k in advanced_markers):
        canonical_tier = "Advanced"
        rationale = (
            f"'{topic}' in {discipline} requires upper-year mathematical/theoretical maturity, multi-stage "
            f"prerequisite mastery, and complex systems optimization."
        )
    else:
        canonical_tier = "Intermediate"
        rationale = (
            f"'{topic}' in {discipline} represents core second-year analytical coursework bridging foundational "
            f"principles with quantitative modeling and domain design."
        )

    is_cs = "Computer Science" in discipline
    if is_cs:
        up_outline = [
            f"Unit 1 (Spiral 3rd Turn — Runtime Architecture): Execution Model, AST Parsing, and Compiler/Interpreter Internals of {topic}",
            f"Unit 2 (Spiral 3rd Turn — Memory & Type Formalism): Stack Frame Allocation, Heap Mutability Invariants, and Static Type Contracts in {topic}",
            f"Unit 3 (Spiral 3rd Turn — Systems Lab): Profiling Bytecode Disassembly (`dis`), Memory Footprint, and Algorithmic Complexity of {topic}",
            f"Unit 4 (Spiral 3rd Turn — Edge Cases & Safety): Concurrency Hazards, Boundary Failures, and Formal Invariant Verification in {topic}",
            f"Unit 5 (Spiral 3rd Turn — Production Engineering): Designing High-Reliability, Extensible Abstractions for {topic}"
        ]
    else:
        up_outline = [
            f"Unit 1 (Spiral 3rd Turn — Theoretical & Mathematical Formalism): Governing Differential/Analytical Equations and Micro-Structural Physics of {topic}",
            f"Unit 2 (Spiral 3rd Turn — Quantitative Material & System Modeling): Stress-Strain, Tolerance Variance, and Non-Ideal Boundary Invariants in {topic}",
            f"Unit 3 (Spiral 3rd Turn — Instrumented Experimental & Computational Lab): Quantitative Simulation, Sensor Calibration, and Empirical Profiling of {topic}",
            f"Unit 4 (Spiral 3rd Turn — Failure Mode & Fatigue Analysis): Cyclic Degradation, Edge-Case Instability, and Factor-of-Safety Optimization in {topic}",
            f"Unit 5 (Spiral 3rd Turn — Advanced Engineering Synthesis): Designing Fault-Tolerant, High-Efficiency Systems for {topic}"
        ]

    down_outline = [
        f"Unit 1 (ZPD Prerequisite Bridge): Intuitive Mental Models, Everyday Analogies, and Year 1 Foundations for {topic}",
        f"Unit 2 (Controlled Degrees of Freedom): Core Principles of {topic} Expressed Without Upper-Year Math Prerequisites",
        f"Unit 3 (Guided Foundational Lab): Step-by-Step Beginner-Accessible Experiment / Simulation of {topic}",
        f"Unit 4 (Visualizing State & Correctness): Tracing Inputs, Outputs, and Simple Edge Cases in {topic}",
        f"Unit 5 (Scaffolded Concept Check): Foundational Problem-Solving & Diagnostic Verification for {topic}"
    ]

    return {
        "detected_discipline": discipline,
        "canonical_complexity": canonical_tier,
        "canonical_rationale": rationale,
        "classification_method": "Universal Cross-Disciplinary Classifier",
        "depth_ceiling_map": {
            "Foundational": f"Year 1 (Foundational): Introductory principles, qualitative mental models, basic formulas, and guided hands-on exploration of {topic}.",
            "Intermediate": f"Year 2 (Intermediate): Quantitative analytical modeling, multi-variable trade-offs, domain instrumentation, and efficiency calculations for {topic}.",
            "Advanced": f"Year 3 (Advanced Ceiling): Formal mathematical/computational modeling, non-ideal tolerance/fatigue optimization, and research-grade system synthesis for {topic}."
        },
        "up_scaffolded_outline": up_outline,
        "down_scaffolded_outline": down_outline
    }


def _classify_topic_semantically_with_ai(topic: str, use_ai: bool = True) -> Dict[str, Any]:
    """
    Universal Semantic AI Topic & Academic Level Classifier.
    Evaluates ANY topic regardless of discipline (Engineering, DIY/Maker, Biology, Physics,
    Chemistry, Economics, Mathematics, Computer Science, Humanities) to determine:
      1. detected_discipline
      2. canonical_complexity ('Foundational' [Year 1], 'Intermediate' [Year 2], or 'Advanced' [Year 3])
      3. canonical_rationale (based on prerequisite chain & theoretical maturity)
      4. depth_ceiling_map (how in-depth the topic can get at Year 1, Year 2, and Year 3)
      5. discipline-authentic up_scaffolded_outline and down_scaffolded_outline
    """
    cache_key = (topic or "").lower().strip()
    if not cache_key:
        return _classify_topic_universal_fallback(topic)
    if cache_key in _SEMANTIC_TOPIC_CACHE:
        return _SEMANTIC_TOPIC_CACHE[cache_key]

    fallback_res = _classify_topic_universal_fallback(topic)
    if not use_ai or settings.USE_MOCK_AI or (not settings.GROQ_API_KEY and not settings.GEMINI_API_KEY):
        return fallback_res

    prompt = (
        f"You are an expert University Curriculum Dean across all academic disciplines (STEM, Mechanical/Materials Engineering, "
        f"Natural Sciences, Computer Science, Economics, Mathematics, Applied Maker/DIY, and Humanities).\n"
        f"Analyze the following course topic and determine its intrinsic university academic level and depth ceiling:\n"
        f"Topic: \"{topic}\"\n\n"
        f"Classification Rules:\n"
        f"- 'Foundational' (Year 1): Introductory university level, applied DIY/maker projects, basic mechanics, 101-level courses, or topics requiring no prior university coursework (e.g., 'Programming 1', 'DIY Mechanics using recycle material', 'Mendelian Genetics and Punnett Squares', 'Intro to Microeconomics').\n"
        f"- 'Intermediate' (Year 2): Requires 1 year of university prerequisites; involves formal quantitative analysis, standard domain data structures/mechanisms, or intermediate theory (e.g., 'Data Structures & Big-O', 'Object-Oriented Programming', 'Thermodynamics', 'Organic Chemistry Reactions').\n"
        f"- 'Advanced' (Year 3 / Final Year): Requires 2+ years of prerequisites; involves advanced mathematical/computational modeling, formal proofs, distributed/quantum/kernel systems, or research-grade optimization (e.g., 'Distributed Consensus & Raft', 'Stochastic Differential Equations', 'Compiler Optimization', 'Autonomous Drone PID Flight Control').\n\n"
        f"Return ONLY a valid JSON object with this exact structure:\n"
        f"{{\n"
        f'  "detected_discipline": "Exact academic discipline and sub-field",\n'
        f'  "canonical_complexity": "Foundational" | "Intermediate" | "Advanced",\n'
        f'  "canonical_rationale": "1-sentence pedagogical explanation of why this topic belongs to that canonical year level based on prerequisites and theoretical maturity.",\n'
        f'  "depth_ceiling_map": {{\n'
        f'    "Foundational": "1-sentence summary of how this topic is taught at Year 1 (Foundational).",\n'
        f'    "Intermediate": "1-sentence summary of how this topic scales to Year 2 (Intermediate quantitative/analytical depth).",\n'
        f'    "Advanced": "1-sentence summary of the maximum Year 3 (Advanced) scientific/engineering depth ceiling for this topic."\n'
        f'  }},\n'
        f'  "up_scaffolded_outline": [\n'
        f'    "Unit 1 (Spiral 3rd Turn): ...",\n'
        f'    "Unit 2 (Spiral 3rd Turn): ...",\n'
        f'    "Unit 3 (Spiral 3rd Turn): ...",\n'
        f'    "Unit 4 (Spiral 3rd Turn): ...",\n'
        f'    "Unit 5 (Spiral 3rd Turn): ..."\n'
        f'  ],\n'
        f'  "down_scaffolded_outline": [\n'
        f'    "Unit 1 (ZPD Prerequisite Bridge): ...",\n'
        f'    "Unit 2 (ZPD Guided Mechanics): ...",\n'
        f'    "Unit 3 (ZPD Foundational Lab): ...",\n'
        f'    "Unit 4 (ZPD Troubleshooting): ...",\n'
        f'    "Unit 5 (ZPD Concept Check): ..."\n'
        f'  ]\n'
        f"}}"
    )

    from app.services.synthesizer import SynthesizerService

    if settings.GROQ_API_KEY:
        for groq_model in ["qwen/qwen3.8-27b", "openai/gpt-oss-120b"]:
            try:
                with httpx.Client(timeout=7.5) as client:
                    res = client.post(
                        "https://api.groq.com/openai/v1/chat/completions",
                        headers={
                            "Authorization": f"Bearer {settings.GROQ_API_KEY}",
                            "Content-Type": "application/json"
                        },
                        json={
                            "model": groq_model,
                            "messages": [{"role": "user", "content": prompt}],
                            "temperature": 0.1,
                            "max_tokens": 1400
                        }
                    )
                    res.raise_for_status()
                    raw = res.json()["choices"][0]["message"]["content"]
                    parsed, _ = SynthesizerService._repair_and_parse_json(raw)
                    c_tier = str(parsed.get("canonical_complexity", "")).strip().title()
                    if c_tier in ("Foundational", "Intermediate", "Advanced"):
                        result = {
                            "detected_discipline": parsed.get("detected_discipline") or fallback_res["detected_discipline"],
                            "canonical_complexity": c_tier,
                            "canonical_rationale": parsed.get("canonical_rationale") or fallback_res["canonical_rationale"],
                            "classification_method": f"Universal Semantic AI Classifier ({groq_model})",
                            "depth_ceiling_map": parsed.get("depth_ceiling_map") or fallback_res["depth_ceiling_map"],
                            "up_scaffolded_outline": parsed.get("up_scaffolded_outline") or fallback_res["up_scaffolded_outline"],
                            "down_scaffolded_outline": parsed.get("down_scaffolded_outline") or fallback_res["down_scaffolded_outline"],
                        }
                        _SEMANTIC_TOPIC_CACHE[cache_key] = result
                        return result
            except Exception as e:
                logger.debug(f"Groq Semantic Topic Classifier ({groq_model}) skipped: {e}")

    if settings.GEMINI_API_KEY:
        for gem_model in ["gemini-3.1-flash-lite-preview", "gemini-3-flash-preview"]:
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{gem_model}:generateContent?key={settings.GEMINI_API_KEY}"
                with httpx.Client(timeout=7.5) as client:
                    res = client.post(
                        url,
                        headers={"Content-Type": "application/json"},
                        json={
                            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.1}
                        }
                    )
                    res.raise_for_status()
                    parts = res.json()["candidates"][0]["content"]["parts"]
                    raw = parts[-1]["text"]
                    parsed, _ = SynthesizerService._repair_and_parse_json(raw)
                    c_tier = str(parsed.get("canonical_complexity", "")).strip().title()
                    if c_tier in ("Foundational", "Intermediate", "Advanced"):
                        result = {
                            "detected_discipline": parsed.get("detected_discipline") or fallback_res["detected_discipline"],
                            "canonical_complexity": c_tier,
                            "canonical_rationale": parsed.get("canonical_rationale") or fallback_res["canonical_rationale"],
                            "classification_method": f"Universal Semantic AI Classifier ({gem_model})",
                            "depth_ceiling_map": parsed.get("depth_ceiling_map") or fallback_res["depth_ceiling_map"],
                            "up_scaffolded_outline": parsed.get("up_scaffolded_outline") or fallback_res["up_scaffolded_outline"],
                            "down_scaffolded_outline": parsed.get("down_scaffolded_outline") or fallback_res["down_scaffolded_outline"],
                        }
                        _SEMANTIC_TOPIC_CACHE[cache_key] = result
                        return result
            except Exception as e:
                logger.debug(f"Gemini Semantic Topic Classifier ({gem_model}) skipped: {e}")

    _SEMANTIC_TOPIC_CACHE[cache_key] = fallback_res
    return fallback_res


def analyze_topic_complexity_alignment(
    topic: str,
    target_complexity: str = "Intermediate",
    use_ai: bool = True
) -> Dict[str, Any]:
    """
    Universal Semantic AI Topic-to-Complexity Alignment & Depth Ceiling Analyzer.
    Evaluates ANY topic across ANY discipline (Computer Science, Mechanical/DIY Engineering,
    Biology, Physics, Chemistry, Economics, Mathematics, etc.), detects contradictions between
    the topic's canonical level and selected target_complexity, returns its 3-year Depth Ceiling Map,
    and generates a 4-Framework Pedagogical Reframing specification:
      1. Bruner's Spiral Curriculum Theory (Bruner, 1960; Harden, 1999 — doi:10.1080/01421599979752)
      2. Bloom's Revised 2D Taxonomy: Knowledge × Cognitive Process (Anderson & Krathwohl, 2001; Olaniyan et al., 2025)
      3. Vygotsky's Zone of Proximal Development & Instructional Scaffolding (Wood, Bruner, & Ross, 1976 — doi:10.1111/j.1469-7610.1976.tb00381.x)
      4. ACM/IEEE CS2023 & University Competency Progression Standards (Kumar et al., 2024 — doi:10.1145/3664191)
    """
    sel_clean = (target_complexity or "Intermediate").strip().title()
    if sel_clean not in ("Foundational", "Intermediate", "Advanced"):
        sel_clean = "Intermediate"

    tier_ranks = {"Foundational": 1, "Intermediate": 2, "Advanced": 3}
    tier_year_labels = {
        "Foundational": "Year 1 — Foundational",
        "Intermediate": "Year 2 — Intermediate",
        "Advanced": "Year 3 — Advanced"
    }

    sem = _classify_topic_semantically_with_ai(topic, use_ai=use_ai)
    canonical_tier = sem["canonical_complexity"]
    discipline = sem["detected_discipline"]
    rationale = sem["canonical_rationale"]
    depth_map = sem["depth_ceiling_map"]
    method_used = sem["classification_method"]

    c_rank = tier_ranks[canonical_tier]
    s_rank = tier_ranks[sel_clean]

    if s_rank == c_rank:
        return {
            "has_contradiction": False,
            "contradiction_type": "aligned",
            "detected_discipline": discipline,
            "classification_method": method_used,
            "canonical_complexity": canonical_tier,
            "canonical_label": tier_year_labels[canonical_tier],
            "canonical_rationale": rationale,
            "selected_complexity": sel_clean,
            "selected_label": tier_year_labels[sel_clean],
            "depth_ceiling_map": depth_map,
            "framework_applied": "Direct University Competency Alignment (Bloom's 2D Matrix & ACM/IEEE Standards)",
            "warning_message": (
                f"Direct Level Alignment ({discipline}): '{topic}' is evaluated as {tier_year_labels[canonical_tier]} "
                f"({rationale})"
            ),
            "reframing_directive": (
                f"DETECTED DISCIPLINE: {discipline}\n"
                f"TARGET DEPTH CEILING ({tier_year_labels[sel_clean]}): {depth_map.get(sel_clean, '')}"
            ),
            "reframed_outline": [],
            "framework_citation": None
        }

    if s_rank > c_rank:
        # UP-SCAFFOLDING: Lower-tier topic (e.g. DIY Mechanics or Programming 1) taught at a higher tier (e.g. Year 3 Advanced)
        spiral_turn = "3rd Turn (Advanced Systems, Mathematical Modeling & Optimization)" if sel_clean == "Advanced" else "2nd Turn (Quantitative & Analytical Modeling)"
        reframed_outline = sem["up_scaffolded_outline"]
        target_ceiling_desc = depth_map.get(sel_clean, "")
        directive = (
            f"CRITICAL PEDAGOGICAL CONTRADICTION RESOLUTION (UP-SCAFFOLDING VIA BRUNER'S SPIRAL CURRICULUM — HARDEN, 1999 & BLOOM'S 2D MATRIX):\n"
            f"- Detected Academic Discipline: {discipline}\n"
            f"- Intrinsic Canonical Level of '{topic}': {tier_year_labels[canonical_tier]} ({rationale})\n"
            f"- Educator Selected Target Tier: {tier_year_labels[sel_clean]}\n"
            f"- Target {sel_clean} Depth Ceiling to Achieve: {target_ceiling_desc}\n"
            f"DO NOT generate a superficial beginner tutorial. Instead, apply Bruner's Spiral Curriculum ({spiral_turn}) and "
            f"Anderson & Krathwohl's 2D Bloom's Taxonomy (Systemic/Metacognitive Knowledge × Analyze/Evaluate Cognitive Process):\n"
            f"  1. Elevate '{topic}' into authentic {tier_year_labels[sel_clean]} academic rigor within {discipline}: cover the underlying mathematical laws, quantitative stress/performance modeling, boundary failure modes, and formal verification.\n"
            f"  2. Ensure the Tier 2 Practical Lab and Tier 3 Problem-Solving Challenge demand genuine {sel_clean}-level analytical, experimental, or computational engineering rigor."
        )
        return {
            "has_contradiction": True,
            "contradiction_type": "up_scaffolding",
            "detected_discipline": discipline,
            "classification_method": method_used,
            "canonical_complexity": canonical_tier,
            "canonical_label": tier_year_labels[canonical_tier],
            "canonical_rationale": rationale,
            "selected_complexity": sel_clean,
            "selected_label": tier_year_labels[sel_clean],
            "depth_ceiling_map": depth_map,
            "framework_applied": (
                "Bruner's Spiral Curriculum Theory (Harden, 1999; Bruner, 1960) + "
                "Bloom's 2D Knowledge×Cognitive Matrix (Anderson & Krathwohl, 2001; Olaniyan et al., 2025)"
            ),
            "warning_message": (
                f"Detected Discipline: {discipline}. \"{topic}\" is canonically a {tier_year_labels[canonical_tier]} topic "
                f"({rationale}), but \"{tier_year_labels[sel_clean]}\" is selected. If kept at {sel_clean}, Scholar.AI applies "
                f"Bruner's Spiral Curriculum (Harden, 1999) to elevate the topic to its {sel_clean} depth ceiling: {target_ceiling_desc}"
            ),
            "reframing_directive": directive,
            "reframed_outline": reframed_outline,
            "framework_citation": Citation(
                title="Bruner's Spiral Curriculum Theory in Higher Education (Harden, 1999; Bruner, 1960)",
                url="https://doi.org/10.1080/01421599979752",
                snippet=(
                    f"Establishes the Spiral Curriculum framework used to elevate '{topic}' ({discipline}) from "
                    f"{canonical_tier} foundations to {sel_clean}-tier analytical and systemic rigor."
                )
            )
        }

    # DOWN-SCAFFOLDING: Higher-tier topic taught at a lower tier (e.g. Year 1 Foundational)
    reframed_outline = sem["down_scaffolded_outline"]
    target_ceiling_desc = depth_map.get(sel_clean, "")
    directive = (
        f"CRITICAL PEDAGOGICAL CONTRADICTION RESOLUTION (DOWN-SCAFFOLDING VIA VYGOTSKY'S ZPD & WOOD, BRUNER, & ROSS, 1976):\n"
        f"- Detected Academic Discipline: {discipline}\n"
        f"- Intrinsic Canonical Level of '{topic}': {tier_year_labels[canonical_tier]} ({rationale})\n"
        f"- Educator Selected Target Tier: {tier_year_labels[sel_clean]}\n"
        f"- Target {sel_clean} Accessible Scope: {target_ceiling_desc}\n"
        f"DO NOT overwhelm the learner with unlearned upper-year math or advanced prerequisites. Instead, apply "
        f"Instructional Scaffolding (Wood, Bruner, & Ross, 1976) and Vygotsky's Zone of Proximal Development (ZPD):\n"
        f"  1. Insert an explicit Prerequisite Bridge in Tier 1 Theory explaining '{topic}' through concrete visual mental models, physical/real-world analogies, and first-principles intuition.\n"
        f"  2. Control degrees of freedom in the Tier 2 Practical Lab so any Year 1 student can complete and verify the experiment or simulation without prior advanced coursework."
    )
    return {
        "has_contradiction": True,
        "contradiction_type": "down_scaffolding",
        "detected_discipline": discipline,
        "classification_method": method_used,
        "canonical_complexity": canonical_tier,
        "canonical_label": tier_year_labels[canonical_tier],
        "canonical_rationale": rationale,
        "selected_complexity": sel_clean,
        "selected_label": tier_year_labels[sel_clean],
        "depth_ceiling_map": depth_map,
        "framework_applied": (
            "Vygotsky's Zone of Proximal Development & Instructional Scaffolding (Wood, Bruner, & Ross, 1976) + "
            "Bloom's 2D Foundational Bridging"
        ),
        "warning_message": (
            f"Detected Discipline: {discipline}. \"{topic}\" is canonically a {tier_year_labels[canonical_tier]} topic "
            f"({rationale}), but \"{tier_year_labels[sel_clean]}\" is selected. If kept at {sel_clean}, Scholar.AI applies "
            f"Vygotsky's ZPD & Instructional Scaffolding (Wood et al., 1976) to bridge prerequisites: {target_ceiling_desc}"
        ),
        "reframing_directive": directive,
        "reframed_outline": reframed_outline,
        "framework_citation": Citation(
            title="Instructional Scaffolding & Zone of Proximal Development (Wood, Bruner, & Ross, 1976)",
            url="https://doi.org/10.1111/j.1469-7610.1976.tb00381.x",
            snippet=(
                f"Establishes the ZPD Prerequisite Bridging framework used to adapt the {canonical_tier} topic '{topic}' "
                f"({discipline}) into an accessible {sel_clean}-tier guided module."
            )
        )
    }


def _detect_specified_syllabus(topic: str, custom_outline: str = "") -> Optional[Dict[str, str]]:
    """
    Detects whether the educator explicitly requested a recognized examination/curriculum syllabus
    (e.g., Cambridge IGCSE, A-Level, IB, AP, SPM, STPM, GCSE, O-Level, UEC, NGSS, Edexcel, AQA)
    in either the topic prompt or uploaded/pasted syllabus notes.
    """
    combined = f"{topic or ''} {custom_outline or ''}".lower()
    syllabus_patterns = [
        (r"\bigcse\b", "Cambridge IGCSE Syllabus", "https://www.cambridgeinternational.org/programmes-and-qualifications/cambridge-upper-secondary/cambridge-igcse/", "Follow official Cambridge IGCSE learning objectives, command words (State, Define, Describe, Explain, Deduce), core/extended scope, and IGCSE-style structured/MCQ assessment."),
        (r"\ba[\-\s]?level\b|\bas[\-\s]?level\b", "Cambridge / UK A-Level Syllabus", "https://www.cambridgeinternational.org/programmes-and-qualifications/cambridge-advanced/cambridge-international-as-and-a-levels/", "Follow official A-Level rigorous analytical depth, experimental planning/evaluation conventions, and A-Level exam command terms."),
        (r"\bo[\-\s]?level\b", "Cambridge O-Level Syllabus", "https://www.cambridgeinternational.org/programmes-and-qualifications/cambridge-upper-secondary/cambridge-o-level/", "Follow official Cambridge O-Level scope, terminology, practical procedures, and exam assessment style."),
        (r"\bib\b(?:\s+(?:diploma|sl|hl|chemistry|physics|biology|math|mathematics|computer|cs|ess|science))|\binternational baccalaureate\b", "International Baccalaureate (IB) Diploma Programme Syllabus", "https://www.ibo.org/programmes/diploma-programme/curriculum/", "Follow official IB Diploma Programme syllabus topics, SL/HL conceptual depth, Nature of Science links, and IB Paper 1/2 command terms."),
        (r"\bap\s+(?:chemistry|physics|biology|calculus|statistics|computer science|cs|environmental|precalculus)\b|\badvanced placement\b", "College Board AP (Advanced Placement) Course & Exam Description", "https://apcentral.collegeboard.org/courses", "Follow official College Board AP Big Ideas, Science/Computational Practices, enduring understandings, and AP FRQ/MCQ style."),
        (r"\bspm\b", "Malaysian SPM (KSSM) National Syllabus", "https://www.moe.gov.my/", "Follow official Malaysian Ministry of Education KSSM / SPM syllabus learning standards, terminology, and SPM Paper 1/2 assessment format."),
        (r"\bstpm\b", "Malaysian STPM (MPM) Pre-University Syllabus", "https://www.mpm.edu.my/", "Follow official Malaysian Examinations Council (MPM) STPM pre-university syllabus scope and analytical assessment rigor."),
        (r"\buec\b", "Malaysian UEC (Dong Zong) Syllabus", "https://www.dongzong.my/", "Follow official UEC syllabus progression, terminology, and problem-solving standards."),
        (r"\bgcse\b", "UK GCSE National Curriculum Syllabus", "https://www.gov.uk/government/collections/national-curriculum", "Follow official UK GCSE subject content, required practicals, and GCSE assessment objectives (AO1–AO3)."),
        (r"\bedexcel\b", "Pearson Edexcel Specification", "https://qualifications.pearson.com/", "Follow official Pearson Edexcel specification units, core practicals, and assessment objectives."),
        (r"\baqa\b", "AQA Subject Specification", "https://www.aqa.org.uk/", "Follow official AQA specification points, required practical activities, and mark-scheme terminology."),
        (r"\bngss\b", "Next Generation Science Standards (NGSS)", "https://www.nextgenscience.org/", "Follow NGSS three-dimensional learning: Disciplinary Core Ideas (DCIs), Science & Engineering Practices (SEPs), and Crosscutting Concepts (CCCs)."),
    ]
    for pattern, name, url, directive in syllabus_patterns:
        if re.search(pattern, combined, re.IGNORECASE):
            return {
                "syllabus_name": name,
                "syllabus_url": url,
                "syllabus_directive": directive
            }
    return None


def _has_any_term(text_lower: str, terms: List[str]) -> bool:
    """Matches STEM keywords with word boundaries to prevent substring collisions (e.g., 'kaRNAugh' != 'rna')."""
    for term in terms:
        if re.search(r"\b" + re.escape(term.strip()), text_lower):
            return True
    return False


def is_k12_or_pupil_level(
    topic: str,
    target_complexity: Optional[str] = None,
    custom_outline: str = ""
) -> bool:
    """
    Detects K-12, school-pupil, or introductory/beginner learner contexts so Scholar.AI
    never injects university accreditation bodies (ABET/ASME) or graduate research papers
    into pupil or beginner STEM courses.
    """
    combined = f"{topic or ''} {custom_outline or ''}".lower()
    pupil_cues = [
        "pupil", "pupils", "kid", "kids", "children", "child", "primary", "elementary",
        "middle school", "high school", "secondary", "k-12", "k12", "school club",
        "grade 4", "grade 5", "grade 6", "grade 7", "grade 8", "grade 9", "grade 10",
        "year 4", "year 5", "year 6", "year 7", "year 8", "year 9", "year 10",
        "igcse", "gcse", "spm", "key stage", "young learners", "beginner", "beginners",
        "for students", "for teens", "maker club"
    ]
    if any(cue in combined for cue in pupil_cues):
        return True
    if (target_complexity or "").strip().lower() == "foundational":
        intro_hw_cues = ["drone", "diy", "recycle", "maker", "craft", "toy", "simple machine", "robot kit", "scratch"]
        if any(cue in combined for cue in intro_hw_cues):
            return True
    return False


def _resolve_stem_domain_standard(topic: str, is_k12_or_beginner: bool = False) -> Dict[str, Any]:
    """
    Maps any STEM topic without a specified exam syllabus to its own discipline's authoritative
    standard & references (zero ACM/IEEE CS2023 leakage into Chemistry, Biology, Physics, Math, etc.,
    and age/level-appropriate school standards instead of ABET/ASME for K-12/pupil topics).
    """
    t = (topic or "").lower()

    # 1. Chemistry
    if _has_any_term(t, [
        "chemistry", "chemical", "stoichiometry", "thermodynamic", "enthalpy", "entropy", "gibbs",
        "acid", "bases", "alkali", "salt", "titration", "alkane", "alkene", "organic", "inorganic",
        "periodic table", "covalent", "ionic", "electrochemistry", "mole", "moles", "molarity",
        "redox", "polymer", "equilibrium", "reaction rate", "kinetics", "atomic structure", "bonding"
    ]):
        return {
            "discipline_label": "Chemistry (IUPAC & Royal Society of Chemistry Standards)",
            "ku_code": "STEM-CHEM (Chemistry & Molecular Sciences)",
            "standard_ref": "IUPAC Compendium of Chemical Terminology (Gold Book) & Royal Society of Chemistry (RSC) Education Framework",
            "outline": [
                f"Unit 1: Core Atomic/Molecular Principles & Nomenclature in {topic}",
                f"Unit 2: Chemical Equations, Stoichiometric Relationships & Governing Laws of {topic}",
                f"Unit 3: Guided Practical Chemistry Investigation, Apparatus & Safety Procedures for {topic}",
                f"Unit 4: Quantitative Analysis, Limiting Factors & Experimental Error in {topic}",
                f"Unit 5: Applied Industrial/Environmental Problem-Solving & Diagnostic Mastery of {topic}"
            ],
            "learning_outcomes": [
                f"LO1 (Understand): Explain the governing chemical principles, balanced equations, and IUPAC conventions of {topic}.",
                f"LO2 (Apply): Perform a safe, step-by-step practical experiment or quantitative calculation applying {topic}.",
                f"LO3 (Analyze & Evaluate): Interpret empirical observations, diagnose experimental anomalies, and solve unfamiliar problems in {topic}."
            ],
            "citations": [
                Citation(
                    title="IUPAC Compendium of Chemical Terminology (The Gold Book) — Standardized Chemical Definitions",
                    url="https://goldbook.iupac.org/",
                    snippet=f"International Union of Pure and Applied Chemistry authoritative terminology, symbols, and nomenclature standards governing {topic}."
                ),
                Citation(
                    title="Royal Society of Chemistry (RSC) Education — Chemistry Curriculum & Practical Lab Guidelines",
                    url="https://edu.rsc.org/",
                    snippet=f"Peer-reviewed chemistry education standards covering conceptual progression, laboratory safety, and experimental techniques for {topic}."
                ),
                Citation(
                    title="OpenStax Chemistry 2e — Peer-Reviewed Textbook Reference",
                    url="https://openstax.org/details/books/chemistry-2e",
                    snippet=f"Openly peer-reviewed academic chemistry textbook providing worked stoichiometry, molecular models, and conceptual checks for {topic}."
                ),
            ]
        }

    # 2. Biology & Life Sciences
    if _has_any_term(t, [
        "biology", "genetics", "mendelian", "punnett", "cell", "cellular", "dna", "rna",
        "mitosis", "meiosis", "ecology", "evolution", "enzyme", "photosynthesis", "respiration",
        "anatomy", "physiology", "microbiology", "crispr", "chromosome", "inheritance", "protein synthesis",
        "osmosis", "diffusion", "ecosystem", "taxonomy"
    ]):
        return {
            "discipline_label": "Biology & Life Sciences (AAAS Vision and Change & OpenStax)",
            "ku_code": "STEM-BIO (Biological & Life Sciences)",
            "standard_ref": "AAAS Vision and Change in Biology Education & OpenStax Biology 2e",
            "outline": [
                f"Unit 1: Cellular/Molecular Foundations & Biological Terminology of {topic}",
                f"Unit 2: Core Mechanisms, Pathways & Quantitative Models in {topic}",
                f"Unit 3: Guided Biological Investigation, Microscopy/Data Lab & Controls for {topic}",
                f"Unit 4: Variation, Regulation & Experimental Edge Cases in {topic}",
                f"Unit 5: Real-World Biomedical/Ecological Case Study & Diagnostic Evaluation of {topic}"
            ],
            "learning_outcomes": [
                f"LO1 (Understand): Describe the biological structures, mechanisms, and causal pathways underlying {topic}.",
                f"LO2 (Apply): Execute a controlled investigation, genetic cross, or empirical data analysis for {topic}.",
                f"LO3 (Analyze & Evaluate): Predict physiological or ecological outcomes under altered conditions in {topic}."
            ],
            "citations": [
                Citation(
                    title="OpenStax Biology 2e — Peer-Reviewed Life Sciences Curriculum Reference",
                    url="https://openstax.org/details/books/biology-2e",
                    snippet=f"Peer-reviewed foundational biology reference establishing core mechanisms, terminology, and experimental frameworks for {topic}."
                ),
                Citation(
                    title="AAAS Vision and Change in Undergraduate Biology Education — Core Concepts & Competencies",
                    url="https://www.aaas.org/",
                    snippet=f"Establishes evidence-based biological inquiry, quantitative reasoning, and systems-level competencies for {topic}."
                ),
            ]
        }

    # 3. Physics
    if _has_any_term(t, [
        "physics", "mechanics", "newton", "kinematics", "dynamics", "electromagnetism", "optics",
        "wave", "quantum", "relativity", "nuclear", "electricity", "magnetism", "momentum",
        "projectile", "force", "work-energy", "gravity", "gravitation", "capacitor", "refraction"
    ]):
        return {
            "discipline_label": "Physics (Institute of Physics & OpenStax University Physics)",
            "ku_code": "STEM-PHYS (Physics & Physical Sciences)",
            "standard_ref": "Institute of Physics (IOP) Education Standards & OpenStax University Physics",
            "outline": [
                f"Unit 1: Physical Quantities, SI Units & Conceptual Laws Governing {topic}",
                f"Unit 2: Mathematical Formulations, Free-Body/Vector Diagrams & Derivations in {topic}",
                f"Unit 3: Guided Experimental Measurement, Uncertainty & Verification Lab for {topic}",
                f"Unit 4: Non-Ideal Effects, Boundary Conditions & Conservation Limits in {topic}",
                f"Unit 5: Applied Engineering/Astrophysical Problem-Solving & Diagnostic Mastery of {topic}"
            ],
            "learning_outcomes": [
                f"LO1 (Understand): State the physical laws, SI unit relationships, and conservation principles governing {topic}.",
                f"LO2 (Apply): Solve quantitative problems and conduct a controlled experimental verification for {topic}.",
                f"LO3 (Analyze & Evaluate): Quantify measurement uncertainty and resolve multi-step physical scenarios in {topic}."
            ],
            "citations": [
                Citation(
                    title="OpenStax University Physics — Peer-Reviewed Physics Curriculum Reference",
                    url="https://openstax.org/details/books/university-physics-volume-1",
                    snippet=f"Peer-reviewed physics reference detailing SI formalism, analytical derivations, and worked applications for {topic}."
                ),
                Citation(
                    title="Institute of Physics (IOP) — Physics Curriculum & Experimental Inquiry Standards",
                    url="https://www.iop.org/education",
                    snippet=f"Authoritative physics education guidelines emphasizing mathematical modeling, error analysis, and laboratory verification for {topic}."
                ),
            ]
        }

    # 4. Mathematics
    if _has_any_term(t, [
        "mathematics", "maths", "math", "calculus", "linear algebra", "matrix", "matrices",
        "eigenvalue", "determinant", "trigonometry", "probability", "statistics", "differential equation",
        "discrete math", "geometry", "number theory", "integral", "derivative", "vector space"
    ]):
        return {
            "discipline_label": "Mathematics (AMS / MAA Curriculum Guide & OpenStax)",
            "ku_code": "STEM-MATH (Pure & Applied Mathematics)",
            "standard_ref": "Mathematical Association of America (MAA) CUPM Curriculum Guide & OpenStax Mathematics",
            "outline": [
                f"Unit 1: Axioms, Definitions & Formal Notation of {topic}",
                f"Unit 2: Core Theorems, Proof Techniques & Algebraic/Analytical Operations in {topic}",
                f"Unit 3: Guided Worked Computations & Numerical Verification Lab for {topic}",
                f"Unit 4: Special Cases, Convergence/Invertibility Conditions & Counterexamples in {topic}",
                f"Unit 5: Applied Quantitative Modeling Problem & Diagnostic Mastery of {topic}"
            ],
            "learning_outcomes": [
                f"LO1 (Understand): Define the formal notation, axioms, and theorems underlying {topic}.",
                f"LO2 (Apply): Compute accurate analytical solutions and verify results step-by-step in {topic}.",
                f"LO3 (Analyze & Evaluate): Construct proofs/justifications and model real-world quantitative problems using {topic}."
            ],
            "citations": [
                Citation(
                    title="Mathematical Association of America (MAA) — CUPM Curriculum Guide to Majors in the Mathematical Sciences",
                    url="https://www.maa.org/",
                    snippet=f"Authoritative mathematics education framework specifying formal rigor, proof reasoning, and applied modeling for {topic}."
                ),
                Citation(
                    title="OpenStax Mathematics Series — Peer-Reviewed Academic Reference",
                    url="https://openstax.org/subjects/math",
                    snippet=f"Peer-reviewed mathematical definitions, theorem proofs, and progressive worked exercises covering {topic}."
                ),
            ]
        }

    # 5. Electrical & Electronic Engineering
    if _has_any_term(t, [
        "circuit", "digital logic", "boolean", "karnaugh", "flip-flop", "microcontroller",
        "arduino", "signal processing", "transistor", "op-amp", "voltage", "resistor",
        "fpga", "vhdl", "verilog", "embedded", "sensor", "pid", "control system"
    ]):
        ee_citations = (
            [
                Citation(
                    title="Next Generation Science Standards (NGSS) — Energy, Waves & Engineering Design",
                    url="https://www.nextgenscience.org/",
                    snippet=f"School-level STEM engineering standards guiding safe hands-on electrical inquiry for {topic}."
                ),
                Citation(
                    title="Institute of Physics (IOP) Spark — Classroom Electricity & Circuits Guide",
                    url="https://spark.iop.org/",
                    snippet=f"Accessible teacher and student guide explaining circuits, voltage, and safe classroom experiments for {topic}."
                ),
            ]
            if is_k12_or_beginner
            else [
                Citation(
                    title="IEEE Educational Activities — Electrical & Electronic Engineering Curriculum Standards",
                    url="https://www.ieee.org/education/",
                    snippet=f"Global electrical engineering standards covering circuit/logic rigor, instrumentation, and design verification for {topic}."
                ),
                Citation(
                    title="ABET Criteria for Accrediting Engineering Programs (Electrical & Computer Engineering)",
                    url="https://www.abet.org/",
                    snippet=f"Defines engineering design, experimentation, and analytical problem-solving outcomes for {topic}."
                ),
            ]
        )
        return {
            "discipline_label": "School Electronics & STEM Design (NGSS & IOP Spark)" if is_k12_or_beginner else "Electrical & Electronic Engineering (IEEE & ABET)",
            "ku_code": "STEM-EE (Electrical & Electronic Engineering)",
            "standard_ref": "NGSS Engineering Design & IOP Spark Classroom Standards" if is_k12_or_beginner else "IEEE Educational Activities & ABET Electrical Engineering Program Criteria",
            "outline": [
                f"Unit 1: Fundamental Electrical/Logical Principles & Signal Representation in {topic}",
                f"Unit 2: Electrical Safety, Component Ratings & Pre-Power Checklist for {topic}",
                f"Unit 3: Formal Circuit Laws, Rules & Design Calculations for {topic}",
                f"Unit 4: Guided Benchtop / Simulation Lab & Measurement Verification for {topic}",
                f"Unit 5: Real-World Hardware Problem-Solving & Diagnostic Mastery of {topic}"
            ],
            "learning_outcomes": [
                f"LO1 (Understand): Explain the electrical laws, safety precautions, and schematics governing {topic}.",
                f"LO2 (Apply): Safely build, simulate, or test a verified working prototype applying {topic}.",
                f"LO3 (Analyze & Evaluate): Debug circuit/signal anomalies and evaluate hardware trade-offs in {topic}."
            ],
            "citations": ee_citations
        }

    # 6. Mechanical / Materials / Civil / Maker / Drone Engineering
    if _has_any_term(t, [
        "statics", "free-body", "rigid bod", "fluid mechanics", "solid mechanics", "cad",
        "material", "heat transfer", "robot", "drone", "solar", "vehicle", "diy", "recycle",
        "aerodynamic", "structural", "beam", "truss", "stress", "strain", "mechanical"
    ]):
        is_drone_or_flight = _has_any_term(t, ["drone", "uav", "quadcopter", "aerodynamic", "flight"])
        if is_k12_or_beginner:
            me_citations = [
                Citation(
                    title="Next Generation Science Standards (NGSS) — Forces, Motion & Engineering Design",
                    url="https://www.nextgenscience.org/",
                    snippet=f"Age-appropriate K-12 STEM standards covering forces, safe prototyping, and hands-on engineering for {topic}."
                ),
                Citation(
                    title=(
                        "NASA STEM Engagement — Beginner's Guide to Aeronautics & Flight"
                        if is_drone_or_flight
                        else "TeachEngineering (University of Colorado Boulder) — K-12 Hands-On Engineering Curriculum"
                    ),
                    url=(
                        "https://www1.grc.nasa.gov/beginners-guide-to-aeronautics/"
                        if is_drone_or_flight
                        else "https://www.teachengineering.org/"
                    ),
                    snippet=f"Accessible classroom explanations of forces, motion, and safe engineering practice for {topic}."
                ),
            ]
        else:
            me_citations = [
                Citation(
                    title="ASME (American Society of Mechanical Engineers) — Engineering Design & Education Standards",
                    url="https://www.asme.org/",
                    snippet=f"Authoritative mechanical engineering standards governing structural analysis, materials, and design verification for {topic}."
                ),
                Citation(
                    title="ABET Criteria for Accrediting Engineering Programs (Mechanical Engineering)",
                    url="https://www.abet.org/",
                    snippet=f"Establishes quantitative modeling, hands-on experimentation, and safety-factor outcomes for {topic}."
                ),
            ]
        return {
            "discipline_label": "School Engineering & Applied STEM (NGSS & NASA/TeachEngineering)" if is_k12_or_beginner else "Mechanical & Applied Engineering (ASME & ABET)",
            "ku_code": "STEM-ME (Mechanical, Materials & Applied Engineering)",
            "standard_ref": "Next Generation Science Standards (NGSS) & NASA/TeachEngineering STEM Guides" if is_k12_or_beginner else "ASME Engineering Standards & ABET Mechanical Engineering Program Criteria",
            "outline": [
                f"Unit 1: Core Components, Forces & Physical Principles of {topic}",
                f"Unit 2: Safety Rules, Pre-Operation / Pre-Flight Checks & Hazard Prevention for {topic}",
                f"Unit 3: Governing Rules, Balance, Stability & Control Mechanisms in {topic}",
                f"Unit 4: Guided Hands-On Build, Safe Trial & Observation Lab for {topic}",
                f"Unit 5: Troubleshooting, Design Improvements & Applied Challenge for {topic}"
            ],
            "learning_outcomes": [
                f"LO1 (Understand): Explain the core components, physical forces, and mandatory safety checks for {topic}.",
                f"LO2 (Apply): Follow pre-operation safety protocols to build or test a working setup for {topic}.",
                f"LO3 (Analyze & Evaluate): Diagnose performance issues, safety margins, and design trade-offs in {topic}."
            ],
            "citations": me_citations
        }

    # 7. Computer Science, Software Engineering, AI & Cybersecurity (ACM/IEEE CS2023)
    if _has_any_term(t, [
        "python", "java", "c++", "javascript", "typescript", "programming", "software", "algorithm",
        "data structure", "oop", "object-oriented", "ai", "machine learning", "deep learning",
        "neural", "nlp", "llm", "rag", "sql", "database", "normalization", "nosql", "postgres",
        "security", "cyber", "cryptography", "rsa", "encryption", "jwt", "owasp",
        "network", "http", "rest", "api", "tcp", "cloud", "distributed", "raft", "consensus",
        "docker", "blockchain", "compiler", "operating system", "concurrency", "web",
        "react", "frontend", "backend", "html", "css", "vue", "angular", "node", "git"
    ]):
        if any(k in t for k in ["ai", "machine learning", "neural", "deep learning", "rag", "llm", "nlp", "vision"]):
            ku_code = "CS2023-AI (Artificial Intelligence & Machine Learning)"
        elif any(k in t for k in ["sql", "database", "relational", "normalization", "nosql", "query", "postgres"]):
            ku_code = "CS2023-DM (Data Management & Database Systems)"
        elif any(k in t for k in ["security", "cyber", "encryption", "cryptography", "rsa", "jwt", "auth", "owasp", "firewall"]):
            ku_code = "CS2023-SEC (Cybersecurity & Information Assurance)"
        elif any(k in t for k in ["network", "http", "rest", "api", "tcp", "cloud", "distributed", "raft", "consensus", "docker", "blockchain"]):
            ku_code = "CS2023-NC & SPD (Networking, Web & Distributed Platforms)"
        else:
            ku_code = "CS2023-SDF & SE (Software Development Fundamentals)"
        return {
            "discipline_label": PRIMARY_TECHNICAL_DOMAIN["discipline"],
            "ku_code": ku_code,
            "standard_ref": PRIMARY_TECHNICAL_DOMAIN["standard_reference"],
            "outline": [
                f"Unit 1: Foundational Concepts, Architecture & Theoretical Principles of {topic}",
                f"Unit 2: Core Syntax, Formal Rules & Algorithmic Mechanics of {topic}",
                f"Unit 3: Guided Practical Implementation & Modular Software Engineering for {topic}",
                f"Unit 4: Edge Cases, Performance Optimization & Reliability Constraints in {topic}",
                f"Unit 5: Real-World Engineering Problem-Solving & Diagnostic Verification of {topic}"
            ],
            "learning_outcomes": [
                f"LO1 (Understand): Explain the foundational theoretical principles and system architecture of {topic}.",
                f"LO2 (Apply): Implement a functional, step-by-step hands-on project applying the core rules of {topic}.",
                f"LO3 (Analyze & Evaluate): Diagnose complex engineering trade-offs and solve unguided challenges in {topic}."
            ],
            "citations": [
                Citation(
                    title=f"ACM/IEEE-CS/AAAI Computer Science Curricula 2023 (CS2023) — {ku_code}",
                    url="https://doi.org/10.1145/3664191",
                    snippet=f"Global computing curriculum standard defining core competencies, knowledge units, and cognitive progression for {topic}."
                ),
                Citation(
                    title=f"IEEE Xplore & ACM Digital Library — Peer-Reviewed Technical Standards for {topic}",
                    url="https://dl.acm.org/",
                    snippet=f"Authoritative computing reference establishing formal design rules, implementation patterns, and verification criteria for {topic}."
                ),
            ]
        }

    # 8. General STEM Fallback
    return {
        "discipline_label": "Interdisciplinary STEM (ABET & NGSS Framework)",
        "ku_code": "STEM-CORE (Interdisciplinary STEM Foundations)",
        "standard_ref": "ABET STEM Criteria & Next Generation Science Standards (NGSS)",
        "outline": [
            f"Unit 1: Foundational Concepts, Terminology & Core Models of {topic}",
            f"Unit 2: Governing Laws, Formal Rules & Quantitative Relationships in {topic}",
            f"Unit 3: Guided Practical Experiment / Applied Investigation for {topic}",
            f"Unit 4: Boundary Conditions, Error Analysis & System Constraints in {topic}",
            f"Unit 5: Real-World Applied Problem-Solving & Diagnostic Assessment of {topic}"
        ],
        "learning_outcomes": [
            f"LO1 (Understand): Explain the core scientific/technical principles and formal rules of {topic}.",
            f"LO2 (Apply): Execute a structured hands-on investigation or technical task applying {topic}.",
            f"LO3 (Analyze & Evaluate): Diagnose real-world scenarios and justify evidence-based solutions in {topic}."
        ],
        "citations": [
            Citation(
                title="Next Generation Science Standards (NGSS) & ABET STEM Core Framework",
                url="https://www.nextgenscience.org/",
                snippet=f"Interdisciplinary STEM curriculum standard grounding conceptual progression, inquiry-based labs, and applied reasoning for {topic}."
            ),
        ]
    }


def get_curriculum_resource(
    topic: str,
    target_complexity: Optional[str] = None,
    custom_outline: str = ""
) -> Dict[str, Any]:
    """
    Syllabus-First & Domain-Matched STEM Curriculum Resolver (v1.1.7):
      - Priority 1: If the educator specifies a recognized syllabus (e.g., IGCSE Chemistry, A-Level Physics,
        IB Biology, AP Calculus, SPM) or provides an uploaded syllabus outline, aligns strictly to that syllabus.
      - Priority 2: Otherwise, routes automatically to the topic's own STEM discipline standard
        (IUPAC/RSC Chemistry, OpenStax/AAAS Biology, IOP Physics, MAA Math, IEEE EE, ASME ME, or ACM/IEEE CS2023).
      - Applies Bruner's Spiral Curriculum (up-scaffolding) or Vygotsky's ZPD Bridging (down-scaffolding)
        when target_complexity contradicts the topic's canonical tier.
    """
    t_lower = (topic or "").lower()
    specified_syllabus = _detect_specified_syllabus(topic, custom_outline)

    if not specified_syllabus and any(k in t_lower for k in ["oop", "object-oriented", "object oriented", "encapsulation", "polymorphism", "inheritance"]):
        base_res = dict(ACM_IEEE_CURRICULUM_BANK["oop"])
        base_res["discipline_label"] = PRIMARY_TECHNICAL_DOMAIN["discipline"]
        base_res["standard_ref"] = PRIMARY_TECHNICAL_DOMAIN["standard_reference"]
        base_res["specified_syllabus"] = None
        base_res["citations"] = list(ACM_IEEE_CURRICULUM_BANK["oop"]["citations"])
        base_res["course_outline_weeks"] = list(ACM_IEEE_CURRICULUM_BANK["oop"]["course_outline_weeks"])
    elif not specified_syllabus and any(k in t_lower for k in ["data structure", "stack", "queue", "linked list", "hash table", "binary search tree", "big-o"]):
        base_res = dict(ACM_IEEE_CURRICULUM_BANK["data_structures"])
        base_res["discipline_label"] = PRIMARY_TECHNICAL_DOMAIN["discipline"]
        base_res["standard_ref"] = PRIMARY_TECHNICAL_DOMAIN["standard_reference"]
        base_res["specified_syllabus"] = None
        base_res["citations"] = list(ACM_IEEE_CURRICULUM_BANK["data_structures"]["citations"])
        base_res["course_outline_weeks"] = list(ACM_IEEE_CURRICULUM_BANK["data_structures"]["course_outline_weeks"])
    else:
        is_k12 = is_k12_or_pupil_level(topic, target_complexity, custom_outline)
        domain_std = _resolve_stem_domain_standard(topic, is_k12_or_beginner=is_k12)
        words = [
            w for w in re.findall(r"[a-zA-Z0-9_-]{3,}", t_lower)
            if w not in {"introduction", "using", "focusing", "with", "from", "into", "that", "this", "for", "and", "the", "how", "design", "designing"}
        ]
        custom_keywords = list(dict.fromkeys(words))[:8] or ["principles", "application", "verification"]

        bloom_citation = Citation(
            title="Bloom's Revised Taxonomy for STEM Instructional Design (Olaniyan et al., 2025)",
            url="https://doi.org/10.3390/computers14110494",
            snippet="Enforces progressive cognitive scaffolding from foundational theory (Understand) to practical application (Apply) and unguided problem solving (Analyze)."
        )

        citations_list: List[Citation] = list(domain_std["citations"])
        discipline_label = domain_std["discipline_label"]
        standard_ref = domain_std["standard_ref"]
        ku_code = domain_std["ku_code"]
        ku_title = f"Structured Curriculum Unit: {topic}"

        if specified_syllabus:
            syl_name = specified_syllabus["syllabus_name"]
            discipline_label = f"{syl_name} — {domain_std['discipline_label']}"
            standard_ref = f"{syl_name} ({specified_syllabus['syllabus_url']})"
            ku_code = f"SYLLABUS-ALIGNED ({syl_name})"
            ku_title = f"{syl_name} Unit: {topic}"
            citations_list.insert(
                0,
                Citation(
                    title=f"{syl_name} — Official Curriculum Specification for {topic}",
                    url=specified_syllabus["syllabus_url"],
                    snippet=specified_syllabus["syllabus_directive"]
                )
            )

        if not is_k12:
            citations_list.append(bloom_citation)

        base_res = {
            "discipline_label": discipline_label,
            "standard_ref": standard_ref,
            "specified_syllabus": specified_syllabus,
            "ku_code": ku_code,
            "ku_title": ku_title,
            "course_outline_weeks": list(domain_std["outline"]),
            "expected_syllabus_keywords": custom_keywords,
            "cs2023_learning_outcomes": list(domain_std["learning_outcomes"]),
            "citations": citations_list
        }

    if target_complexity:
        alignment = analyze_topic_complexity_alignment(topic, target_complexity)
        base_res["alignment_report"] = alignment
        if alignment["has_contradiction"]:
            if alignment["reframed_outline"]:
                base_res["course_outline_weeks"] = alignment["reframed_outline"]
            if alignment["framework_citation"]:
                base_res["citations"].append(alignment["framework_citation"])

    return base_res


def build_prompt_resource_block(
    topic: str,
    custom_outline: str = "",
    target_complexity: Optional[str] = None
) -> str:
    """
    Constructs the authoritative Curriculum & Syllabus Resource prompt block:
      - Follows the educator's specified exam syllabus or uploaded outline strictly when provided.
      - Otherwise grounds the module in its own STEM discipline's authoritative standard.
    """
    res = get_curriculum_resource(topic, target_complexity=target_complexity, custom_outline=custom_outline)
    outline_lines = "\n".join(f"  - {item}" for item in res["course_outline_weeks"])
    lo_lines = "\n".join(f"  - {lo}" for lo in res["cs2023_learning_outcomes"])
    citation_lines = "\n".join(
        f"  [{i+1}] {c.title} ({c.url}) — {c.snippet}"
        for i, c in enumerate(res["citations"])
    )
    keywords_str = ", ".join(res["expected_syllabus_keywords"])
    disc_label = res.get("discipline_label") or PRIMARY_TECHNICAL_DOMAIN["discipline"]
    std_ref = res.get("standard_ref") or PRIMARY_TECHNICAL_DOMAIN["standard_reference"]
    specified_syl = res.get("specified_syllabus")

    block = (
        "====================================================================\n"
        "RECOGNIZED AUTHORITATIVE CURRICULUM & COURSE OUTLINE RESOURCES\n"
        "====================================================================\n"
        f"Detected Discipline / Framework: {disc_label}\n"
        f"Curriculum Unit: {res['ku_code']} — {res['ku_title']}\n"
        f"Primary Authoritative Standard: {std_ref}\n\n"
    )
    if specified_syl:
        block += (
            f"STRICT SYLLABUS ADHERENCE DIRECTIVE ({specified_syl['syllabus_name']}):\n"
            f"  {specified_syl['syllabus_directive']}\n"
            f"  Ensure all theory explanations, practical labs/experiments, problem scenarios, and quiz questions "
            f"strictly match {specified_syl['syllabus_name']} scope and terminology — do NOT substitute unrelated Computer Science standards.\n\n"
        )
    elif custom_outline and custom_outline.strip():
        block += (
            "STRICT EDUCATOR SYLLABUS DIRECTIVE:\n"
            "  The educator provided a specific Course Outline / Syllabus below. Follow their exact unit sequence, "
            "topics, and scope faithfully.\n\n"
        )

    block += (
        "1. RECOMMENDED COURSE OUTLINE & SYLLABUS SEQUENCE:\n"
        f"{outline_lines}\n\n"
        "2. COGNITIVE LEARNING OUTCOMES (BLOOM'S REVISED TAXONOMY):\n"
        f"{lo_lines}\n\n"
        "3. CORE DOMAIN CONCEPTS & KEYWORDS TO COVER:\n"
        f"  {keywords_str}\n\n"
        "4. AUTHORITATIVE REFERENCE SOURCES (MUST BE CITED IN MODULE OUTPUT):\n"
        f"{citation_lines}\n"
    )
    alignment = res.get("alignment_report")
    if alignment and alignment.get("has_contradiction"):
        block += (
            f"\n5. PEDAGOGICAL CONTRADICTION REFRAMING ({alignment['framework_applied']}):\n"
            f"{alignment['reframing_directive']}\n"
        )
    if custom_outline and custom_outline.strip():
        block += f"\n6. EDUCATOR UPLOADED SYLLABUS / ADDITIONAL NOTES (HIGHEST PRIORITY):\n{custom_outline.strip()}\n"
    block += "====================================================================\n"
    return block
