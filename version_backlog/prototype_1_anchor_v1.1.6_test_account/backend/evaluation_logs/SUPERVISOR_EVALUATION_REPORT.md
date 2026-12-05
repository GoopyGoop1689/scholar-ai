# Scholar.AI — Comprehensive Technical Subject, Prompt Evolution & 6-AI Multi-Company Evaluation Report (`v0.7`)

This report directly addresses all supervisor review feedback regarding **technical subject scoping**, **recognized authoritative curriculum sources (ACM/IEEE CS2023)**, **course outline prompt injection**, **prototype & prompt evolution (`v0.0` $\rightarrow$ `v0.1` $\rightarrow$ `v0.2`)**, and **multi-criteria evaluation across 6 live AI models spanning 4 distinct AI creators (Google, OpenAI, NVIDIA, and Alibaba Qwen)**.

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
| **Prototype `v0.1`** *(Schema-Only)* | `prompt_v0.1_schema_only.json` | **Yes (100%)** | No | 100.0% | 381 | Eliminates JSON syntax errors (0 errors), but lacks complete course outline unit coverage and ACM/IEEE citations. |
| **Prototype `v0.2`** *(ACM/IEEE + Course Outline Resourced)* | `prompt_v0.2_acm_ieee_resourced.json` | **Yes (100%)** | **Yes (All 5 Units + 4 Citations)** | **100.0%** | **914** | Achieves highest comprehensiveness, complete ACM/IEEE CS2023 syllabus coverage, and full citation grounding. |

---

## 3. Peer-Reviewed AI Evaluation Framework & Criteria Definitions

To evaluate the generated outputs objectively across multiple AI models, our evaluation engine (`backend/app/services/evaluator.py`) synthesizes metrics from four peer-reviewed works:

1. **FLASK (*Ye et al., 2024*, ICLR 2024 Spotlight — [https://doi.org/10.48550/arXiv.2307.10928](https://doi.org/10.48550/arXiv.2307.10928))**: Decomposes LLM evaluation into fine-grained 1–5 rubrics for **Correctness (Factuality)**, **Description Quality (Readability/Clarity)**, and **Comprehensiveness (Completeness / Information Coverage)**.
2. **G-Eval (*Liu et al., 2023*, EMNLP 2023 — [https://doi.org/10.18653/v1/2023.emnlp-main.153](https://doi.org/10.18653/v1/2023.emnlp-main.153))**: Evaluates **Consistency** (prerequisite alignment between Theory and Practical tiers) and **Coherence** (pedagogical sequencing).
3. **SoEval (*Liu et al., 2024*, IP&M — [https://doi.org/10.1016/j.ipm.2024.103809](https://doi.org/10.1016/j.ipm.2024.103809))**: Evaluates **JSON Schema Compliance** and absence of conversational fluff.
4. **ACM/IEEE CS2023 Competency Alignment (*Kumar et al., 2024* — [https://doi.org/10.1145/3664191](https://doi.org/10.1145/3664191))**: Evaluates **Authoritative Resource & Citation Grounding** and percentage coverage of the 10 mandated course outline keywords (`class`, `object`, `__init__`, `self`, `attribute`, `method`, `encapsulation`, `inheritance`, `super`, `polymorphism`).

---

## 4. Quantitative Evaluation of 6 Live AI Models Across 4 AI Creators (Outcome, Comprehensiveness, & Resources)

### Table 4A: Rubric Scores (1.0 to 5.0 Scale)
| AI Model Evaluated | Architecture Type | Correctness (1–5) | Description Clarity (1–5) | Comprehensiveness (1–5) | Resource Grounding (1–5) | Schema Compliance (1–5) | **Overall Weighted Score** |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **Google Gemini 3 Flash** (`gemini-3-flash-preview`) | Google Proprietary Frontier Hybrid-Reasoning Model | **5.0** | **5.0** | **5.0** | **5.0** | **5.0** | **5.0 / 5.0** |
| **OpenAI GPT-OSS 120B (Groq)** (`openai/gpt-oss-120b`) | OpenAI 120B Flagship Open-Weight Reasoning Model on LPU | **5.0** | **5.0** | **5.0** | **5.0** | **5.0** | **5.0 / 5.0** |
| **NVIDIA Nemotron 3 Ultra 550B (OpenRouter)** (`nvidia/nemotron-3-ultra-550b-a55b:free`) | NVIDIA 550B Total / 55B Active Ultra Mixture-of-Experts Model | **5.0** | **5.0** | **5.0** | **5.0** | **5.0** | **5.0 / 5.0** |
| **Alibaba Qwen 3.8 27B (Groq)** (`qwen/qwen3.8-27b`) | Alibaba Cloud 27B Dense Reasoning & Coding Model on LPU | **5.0** | **5.0** | **5.0** | **5.0** | **5.0** | **5.0 / 5.0** |
| **Google Gemini 3.1 Flash-Lite** (`gemini-3.1-flash-lite-preview`) | Google Proprietary High-Throughput Low-Latency Model | **5.0** | **5.0** | **4.2** | **5.0** | **5.0** | **4.8 / 5.0** |
| **Google Gemma 4 26B-A4B IT** (`gemma-4-26b-a4b-it`) | Google Open-Weight Mixture-of-Experts (26B Total / 4B Active) Model | **5.0** | **5.0** | **5.0** | **5.0** | **5.0** | **5.0 / 5.0** |

### Table 4B: Granular Comprehensiveness, Information Coverage & Cross-Company Peer Audit Metrics
| AI Model Evaluated | Cross-Company Peer Auditor (Stage 3B) | Raw Output Log | Latency (s) | Syllabus Coverage (%) | Total Words | Theory Words | Slide Notes | Practical Steps | Quiz Items | Citations |
| :--- | :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Google Gemini 3 Flash** | `openai/gpt-oss-120b` | `original_output_model_1_gemini_3_flash.json` | 23.39s | **100.0%** | **914 words** | 236 words | 6 | 4 | 3 | 7 |
| **OpenAI GPT-OSS 120B (Groq)** | `gemini-3.1-flash-lite-preview` | `original_output_model_2_openai_gpt_oss_120b.json` | 15.4s | **100.0%** | **1000 words** | 250 words | 10 | 4 | 3 | 8 |
| **NVIDIA Nemotron 3 Ultra 550B (OpenRouter)** | `gemini-3.1-flash-lite-preview` | `original_output_model_3_nvidia_nemotron_550b.json` | 169.7s | **100.0%** | **2338 words** | 587 words | 11 | 5 | 5 | 8 |
| **Alibaba Qwen 3.8 27B (Groq)** | `gemini-3.1-flash-lite-preview` | `original_output_model_4_alibaba_qwen_3_8_27b.json` | 12.27s | **100.0%** | **1184 words** | 322 words | 10 | 4 | 3 | 8 |
| **Google Gemini 3.1 Flash-Lite** | `openai/gpt-oss-120b` | `original_output_model_5_gemini_3_1_flash_lite.json` | 9.98s | **100.0%** | **443 words** | 80 words | 5 | 2 | 3 | 7 |
| **Google Gemma 4 26B-A4B IT** | `openai/gpt-oss-120b` | `original_output_model_6_gemma_4_26b_moe.json` | 58.51s | **100.0%** | **849 words** | 218 words | 7 | 4 | 3 | 6 |

---

## 5. Understanding What Each AI Model Is Best For (Comparative Analysis)

### - **Google Gemini 3 Flash** (`gemini-3-flash-preview`)
  - **Architecture**: Google Proprietary Frontier Hybrid-Reasoning Model
  - **Cross-Company Peer AI Auditor**: Independently verified by `openai/gpt-oss-120b`
  - **Information Coverage & Depth**: Generated **914 total words** (236 words in Theory), covering **100.0%** of the ACM/IEEE CS2023 syllabus keywords (`class, object, __init__, self, attribute, method, encapsulation, inheritance, super, polymorphism`).
  - **Resource & Citation Grounding**: Integrated **7 authoritative citations** (Score: 5.0/5.0).
  - **Best Use Case in Scholar.AI**: High information density (914 words, 100.0% ACM/IEEE syllabus coverage); Rich theoretical explanations and detailed assessment rationales; 100% zero-shot JSON schema & prerequisite scaffolding compliance.

### - **OpenAI GPT-OSS 120B (Groq)** (`openai/gpt-oss-120b`)
  - **Architecture**: OpenAI 120B Flagship Open-Weight Reasoning Model on LPU
  - **Cross-Company Peer AI Auditor**: Independently verified by `gemini-3.1-flash-lite-preview`
  - **Information Coverage & Depth**: Generated **1000 total words** (250 words in Theory), covering **100.0%** of the ACM/IEEE CS2023 syllabus keywords (`class, object, __init__, self, attribute, method, encapsulation, inheritance, super, polymorphism`).
  - **Resource & Citation Grounding**: Integrated **8 authoritative citations** (Score: 5.0/5.0).
  - **Best Use Case in Scholar.AI**: High information density (1000 words, 100.0% ACM/IEEE syllabus coverage); Rich theoretical explanations and detailed assessment rationales; 100% zero-shot JSON schema & prerequisite scaffolding compliance.

### - **NVIDIA Nemotron 3 Ultra 550B (OpenRouter)** (`nvidia/nemotron-3-ultra-550b-a55b:free`)
  - **Architecture**: NVIDIA 550B Total / 55B Active Ultra Mixture-of-Experts Model
  - **Cross-Company Peer AI Auditor**: Independently verified by `gemini-3.1-flash-lite-preview`
  - **Information Coverage & Depth**: Generated **2338 total words** (587 words in Theory), covering **100.0%** of the ACM/IEEE CS2023 syllabus keywords (`class, object, __init__, self, attribute, method, encapsulation, inheritance, super, polymorphism`).
  - **Resource & Citation Grounding**: Integrated **8 authoritative citations** (Score: 5.0/5.0).
  - **Best Use Case in Scholar.AI**: High information density (2338 words, 100.0% ACM/IEEE syllabus coverage); Rich theoretical explanations and detailed assessment rationales; 100% zero-shot JSON schema & prerequisite scaffolding compliance.

### - **Alibaba Qwen 3.8 27B (Groq)** (`qwen/qwen3.8-27b`)
  - **Architecture**: Alibaba Cloud 27B Dense Reasoning & Coding Model on LPU
  - **Cross-Company Peer AI Auditor**: Independently verified by `gemini-3.1-flash-lite-preview`
  - **Information Coverage & Depth**: Generated **1184 total words** (322 words in Theory), covering **100.0%** of the ACM/IEEE CS2023 syllabus keywords (`class, object, __init__, self, attribute, method, encapsulation, inheritance, super, polymorphism`).
  - **Resource & Citation Grounding**: Integrated **8 authoritative citations** (Score: 5.0/5.0).
  - **Best Use Case in Scholar.AI**: High information density (1184 words, 100.0% ACM/IEEE syllabus coverage); Rich theoretical explanations and detailed assessment rationales; 100% zero-shot JSON schema & prerequisite scaffolding compliance.

### - **Google Gemini 3.1 Flash-Lite** (`gemini-3.1-flash-lite-preview`)
  - **Architecture**: Google Proprietary High-Throughput Low-Latency Model
  - **Cross-Company Peer AI Auditor**: Independently verified by `openai/gpt-oss-120b`
  - **Information Coverage & Depth**: Generated **443 total words** (80 words in Theory), covering **100.0%** of the ACM/IEEE CS2023 syllabus keywords (`class, object, __init__, self, attribute, method, encapsulation, inheritance, super, polymorphism`).
  - **Resource & Citation Grounding**: Integrated **7 authoritative citations** (Score: 5.0/5.0).
  - **Best Use Case in Scholar.AI**: Ultra-low latency (9.98s) ideal for interactive real-time regeneration; Rich theoretical explanations and detailed assessment rationales; 100% zero-shot JSON schema & prerequisite scaffolding compliance.

### - **Google Gemma 4 26B-A4B IT** (`gemma-4-26b-a4b-it`)
  - **Architecture**: Google Open-Weight Mixture-of-Experts (26B Total / 4B Active) Model
  - **Cross-Company Peer AI Auditor**: Independently verified by `openai/gpt-oss-120b`
  - **Information Coverage & Depth**: Generated **849 total words** (218 words in Theory), covering **100.0%** of the ACM/IEEE CS2023 syllabus keywords (`class, object, __init__, self, attribute, method, encapsulation, inheritance, super, polymorphism`).
  - **Resource & Citation Grounding**: Integrated **6 authoritative citations** (Score: 5.0/5.0).
  - **Best Use Case in Scholar.AI**: High information density (849 words, 100.0% ACM/IEEE syllabus coverage); Rich theoretical explanations and detailed assessment rationales; 100% zero-shot JSON schema & prerequisite scaffolding compliance.
