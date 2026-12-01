# Scholar.AI — Comprehensive Technical Subject, Prompt Evolution & 3-AI Model Evaluation Report (`v0.5`)

This report directly addresses all supervisor review feedback regarding **technical subject scoping**, **recognized authoritative curriculum sources (ACM/IEEE CS2023)**, **course outline prompt injection**, **prototype & prompt evolution (`v0.0` $\rightarrow$ `v0.1` $\rightarrow$ `v0.2`)**, and **multi-criteria evaluation across 3 AI models**.

---

## 1. Zoomed-In Technical Subject & Recognized Authoritative Resources (Methodology Alignment)

To ensure rigorous academic depth and verifiable pedagogical accuracy, **Scholar.AI** focuses specifically on **Undergraduate Computer Science — Software Development Fundamentals (`CS2023-SDF`)**, anchored to the following recognized global standards:

- **Focused Technical Subject**: *Object-Oriented Programming and Algorithmic Data Structures in Python*
- **Recognized Curriculum Standard**: **ACM/IEEE-CS/AAAI Computer Science Curricula 2023 (CS2023)** (*Kumar et al., 2024*, DOI: [https://doi.org/10.1145/3664191](https://doi.org/10.1145/3664191))
- **Target Knowledge Unit**: `CS2023-SDF-OOP & PL-OOP` — *Object-Oriented Programming Fundamentals (Classes, Objects, Encapsulation, Inheritance, Polymorphism)*

### Embedded Course Outline Injected Into Every Prompt (`acm_ieee_resources.py`):
- Unit 1: Object-Oriented Design Paradigm — Classes as Blueprints and Object Instantiation
- Unit 2: State & Behavior — Instance Attributes, Class Attributes, __init__ Constructor, and self Reference
- Unit 3: Information Hiding & Encapsulation — Public, _Protected, __Private Name Mangling, and @property Getters/Setters
- Unit 4: Class Hierarchies & Inheritance — Base/Derived Classes, super().__init__() Chaining, and Code Reuse
- Unit 5: Polymorphism & Dynamic Dispatch — Method Overriding, Duck Typing, and Abstract Interfaces

### Authoritative Reference Sources Injected Into Prompting:
1. **ACM/IEEE-CS/AAAI Computer Science Curricula 2023 (CS2023) — SDF: Software Development Fundamentals** — [https://doi.org/10.1145/3664191](https://doi.org/10.1145/3664191) (*Mandates core competencies in object-oriented decomposition, encapsulation of state, inheritance hierarchies, and polymorphic dispatch.*)
2. **Python Software Foundation (2026) — The Python Tutorial, Section 9: Classes** — [https://docs.python.org/3/tutorial/classes.html](https://docs.python.org/3/tutorial/classes.html) (*Authoritative specification for Python class syntax, instance objects, method objects, inheritance, and private variables.*)
3. **Lott, S. F., & Phillips, D. (2021). Python 3 Object-Oriented Programming (4th ed.). Packt Publishing.** — [https://www.packtpub.com/en-us/product/python-3-object-oriented-programming-9781801077262](https://www.packtpub.com/en-us/product/python-3-object-oriented-programming-9781801077262) (*Industry and academic reference covering object-oriented design principles, inheritance vs. composition, and Pythonic data modeling.*)
4. **Gamma, E., Helm, R., Johnson, R., & Vlissides, J. (1994). Design Patterns: Elements of Reusable Object-Oriented Software. Addison-Wesley.** — [https://dl.acm.org/doi/book/10.5555/186897](https://dl.acm.org/doi/book/10.5555/186897) (*Foundational software engineering text establishing interface-based programming and object-oriented behavioral contracts.*)

---

## 2. Prototype & Prompt Evolution Log (`Prompt v0.0` $\rightarrow$ `v0.1` $\rightarrow$ `v0.2`)

All original prompt versions and their raw AI outputs are archived in `backend/evaluation_logs/`:

| Prototype Version | Archived Raw Output File | JSON Schema Enforced? | ACM/IEEE Course Outline Injected? | Syllabus Keyword Coverage | Total Words | Key Findings |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| **Prototype `v0.0`** *(Naive Baseline)* | `prompt_v0.0_naive_unstructured.json` | No | No | N/A *(Unstructured)* | ~250 | Outputs flat Markdown text; breaks database ingestion; 0 verifiable citations; no prerequisite verification. |
| **Prototype `v0.1`** *(Schema-Only)* | `prompt_v0.1_schema_only.json` | **Yes (100%)** | No | 100.0% | 371 | Eliminates JSON syntax errors (0 errors), but lacks complete course outline unit coverage and ACM/IEEE citations. |
| **Prototype `v0.2`** *(ACM/IEEE + Course Outline Resourced)* | `prompt_v0.2_acm_ieee_resourced.json` | **Yes (100%)** | **Yes (All 5 Units + 4 Citations)** | **100.0%** | **806** | Achieves highest comprehensiveness, complete ACM/IEEE CS2023 syllabus coverage, and full citation grounding. |

---

## 3. Peer-Reviewed AI Evaluation Framework & Criteria Definitions

To evaluate the generated outputs objectively across multiple AI models, our evaluation engine (`backend/app/services/evaluator.py`) synthesizes metrics from four peer-reviewed works:

1. **FLASK (*Ye et al., 2024*, ICLR 2024 Spotlight — [https://doi.org/10.48550/arXiv.2307.10928](https://doi.org/10.48550/arXiv.2307.10928))**: Decomposes LLM evaluation into fine-grained 1–5 rubrics for **Correctness (Factuality)**, **Description Quality (Readability/Clarity)**, and **Comprehensiveness (Completeness / Information Coverage)**.
2. **G-Eval (*Liu et al., 2023*, EMNLP 2023 — [https://doi.org/10.18653/v1/2023.emnlp-main.153](https://doi.org/10.18653/v1/2023.emnlp-main.153))**: Evaluates **Consistency** (prerequisite alignment between Theory and Practical tiers) and **Coherence** (pedagogical sequencing).
3. **SoEval (*Liu et al., 2024*, IP&M — [https://doi.org/10.1016/j.ipm.2024.103809](https://doi.org/10.1016/j.ipm.2024.103809))**: Evaluates **JSON Schema Compliance** and absence of conversational fluff.
4. **ACM/IEEE CS2023 Competency Alignment (*Kumar et al., 2024* — [https://doi.org/10.1145/3664191](https://doi.org/10.1145/3664191))**: Evaluates **Authoritative Resource & Citation Grounding** and percentage coverage of the 10 mandated course outline keywords (`class`, `object`, `__init__`, `self`, `attribute`, `method`, `encapsulation`, `inheritance`, `super`, `polymorphism`).

---

## 4. Quantitative Evaluation of 3 AI Models (Outcome, Comprehensiveness, & Resources)

### Table 4A: Rubric Scores (1.0 to 5.0 Scale)
| AI Model Evaluated | Architecture Type | Correctness (1–5) | Description Clarity (1–5) | Comprehensiveness (1–5) | Resource Grounding (1–5) | Schema Compliance (1–5) | **Overall Weighted Score** |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Google Gemini 3 Flash** (`gemini-3-flash-preview`) | Proprietary Frontier Hybrid-Reasoning Model | **5.0** | **5.0** | **5.0** | **5.0** | **5.0** | **5.0 / 5.0** |
| **Google Gemini 3.1 Flash-Lite** (`gemini-3.1-flash-lite-preview`) | Proprietary High-Throughput Low-Latency Model | **5.0** | **4.6** | **4.6** | **5.0** | **5.0** | **4.82 / 5.0** |
| **Google Gemma 4 26B-A4B IT** (`gemma-4-26b-a4b-it`) | Open-Weight Mixture-of-Experts (26B Total / 4B Active) Model | **5.0** | **5.0** | **5.0** | **5.0** | **5.0** | **5.0 / 5.0** |

### Table 4B: Granular Comprehensiveness & Information Coverage Metrics (*"Which AI Covers the Most Info"*)
| AI Model Evaluated | Raw Output Log | Latency (s) | Syllabus Keyword Coverage (%) | Total Word Count | Theory Explanation Words | Slide Notes | Practical Steps | Quiz Questions | Verified Citations |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Google Gemini 3 Flash** | `original_output_...gemini-3-fla.json` | 14.57s | **100.0%** | **806 words** | 221 words | 6 | 4 | 3 | 7 |
| **Google Gemini 3.1 Flash-Lite** | `original_output_...gemini-3.1-f.json` | 9.51s | **100.0%** | **431 words** | 76 words | 5 | 3 | 3 | 8 |
| **Google Gemma 4 26B-A4B IT** | `original_output_...gemma-4-26b-.json` | 61.16s | **100.0%** | **930 words** | 280 words | 7 | 4 | 3 | 7 |

---

## 5. Understanding What Each AI Model Is Best For (Comparative Analysis)

### - **Google Gemini 3 Flash** (`gemini-3-flash-preview`)
  - **Architecture**: Proprietary Frontier Hybrid-Reasoning Model
  - **Information Coverage & Depth**: Generated **806 total words** (221 words in Theory), covering **100.0%** of the ACM/IEEE CS2023 syllabus keywords (`class, object, __init__, self, attribute, method, encapsulation, inheritance, super, polymorphism`).
  - **Resource & Citation Grounding**: Integrated **7 authoritative citations** (Score: 5.0/5.0).
  - **Best Use Case in Scholar.AI**: High information density (806 words, 100.0% ACM/IEEE syllabus coverage); Rich theoretical explanations and detailed assessment rationales; 100% zero-shot JSON schema & prerequisite scaffolding compliance.

### - **Google Gemini 3.1 Flash-Lite** (`gemini-3.1-flash-lite-preview`)
  - **Architecture**: Proprietary High-Throughput Low-Latency Model
  - **Information Coverage & Depth**: Generated **431 total words** (76 words in Theory), covering **100.0%** of the ACM/IEEE CS2023 syllabus keywords (`class, object, __init__, self, attribute, method, encapsulation, inheritance, super, polymorphism`).
  - **Resource & Citation Grounding**: Integrated **8 authoritative citations** (Score: 5.0/5.0).
  - **Best Use Case in Scholar.AI**: Ultra-low latency (9.51s) ideal for interactive real-time regeneration; High information density (431 words, 100.0% ACM/IEEE syllabus coverage); Rich theoretical explanations and detailed assessment rationales; 100% zero-shot JSON schema & prerequisite scaffolding compliance.

### - **Google Gemma 4 26B-A4B IT** (`gemma-4-26b-a4b-it`)
  - **Architecture**: Open-Weight Mixture-of-Experts (26B Total / 4B Active) Model
  - **Information Coverage & Depth**: Generated **930 total words** (280 words in Theory), covering **100.0%** of the ACM/IEEE CS2023 syllabus keywords (`class, object, __init__, self, attribute, method, encapsulation, inheritance, super, polymorphism`).
  - **Resource & Citation Grounding**: Integrated **7 authoritative citations** (Score: 5.0/5.0).
  - **Best Use Case in Scholar.AI**: High information density (930 words, 100.0% ACM/IEEE syllabus coverage); Rich theoretical explanations and detailed assessment rationales; 100% zero-shot JSON schema & prerequisite scaffolding compliance.
