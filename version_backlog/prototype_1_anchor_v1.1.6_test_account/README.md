# Scholar.AI: Automated STEM Pedagogical Authoring Platform

**Capstone Project 1**  
- **Author**: Goo Wen Zhan (24004715)  
- **Supervisor**: Assoc. Prof. Dr Sim Tze Ying  
- **Institution**: School of Computing and Artificial Intelligence, Sunway University  

---

## 📌 Project Overview

**Scholar.AI** is an automated, web-based pedagogical authoring platform designed for STEM educators and technical workshop facilitators. It addresses structural hallucinations and sequencing errors inherent in general LLMs by enforcing a strict **4-tier pedagogical scaffolding framework** with deterministic **Pydantic schema constraints** and **dual-model orchestration** (Perplexity API for real-time citations + ChatGPT API for structured JSON generation).

### The 4 Mandated Educational Tiers
1. **Theory**: Foundational concepts, core syntax, theoretical principles, and slide breakdown notes.
2. **Practical Application**: Step-by-step hands-on guided implementation (verifying that no untaught complex concepts are introduced).
3. **Problem-Solving Scenario**: Realistic unguided technical challenge requiring critical thinking.
4. **Mini-Assessment**: 3-question conceptual/code-based quiz (MCQ / fill-in-the-blank) with pedagogical answer explanations.

---

## 🏗️ Repository Architecture

```text
scholar-ai/
├── backend/
│   ├── app/
│   │   ├── api/                 # API endpoints & route handlers
│   │   ├── core/                # Configuration and settings (config.py)
│   │   ├── models/              # SQLAlchemy ERD entities (User, Course, CourseModule, SupplementalAsset)
│   │   ├── schemas/             # Pydantic v2 data contracts (curriculum.py, database.py)
│   │   ├── services/
│   │   │   ├── retrieval.py     # Perplexity API gateway + citations
│   │   │   ├── synthesizer.py   # OpenAI structured generation gateway
│   │   │   ├── validator.py     # Pedagogical scaffolding & prerequisite validator
│   │   │   └── pipeline.py      # Dual-model pipeline with self-correcting retry loop
│   │   └── main.py              # FastAPI application entrypoint
│   ├── .env                     # Local environment configurations
│   ├── .env.example             # Sample template
│   ├── requirements.txt         # Python dependencies
│   └── test_pipeline.py         # End-to-end Sprint 1 verification script
├── frontend/
│   ├── types/
│   │   └── curriculum.ts        # TypeScript data contracts matching backend schemas
│   └── README.md                # Frontend setup guide
└── README.md                    # Project documentation
```

---

## 🚀 Quick Start

### 1. Run Pipeline Diagnostics & Tests
To verify the 4-tier schema enforcement, pedagogical untaught-concept detection, and database handshake:

```powershell
cd backend
python test_pipeline.py
```

### 2. Launch FastAPI Backend Server
```powershell
cd backend
uvicorn app.main:app --reload --port 8000
```
Interactive API documentation will be available at:
- **Swagger UI**: [http://localhost:8000/docs](http://localhost:8000/docs)
- **ReDoc**: [http://localhost:8000/redoc](http://localhost:8000/redoc)

### 3. Enabling Live AI Gateways
By default, the backend runs in mock mode (`USE_MOCK_AI=True`) so you can develop and test immediately without consuming API credits. To switch to live generation:
1. Open `backend/.env`.
2. Add your keys:
   ```env
   OPENAI_API_KEY=your_actual_key
   PERPLEXITY_API_KEY=your_actual_key
   USE_MOCK_AI=False
   ```
