# Scholar.AI Frontend Dashboard

This directory houses the frontend web dashboard for Scholar.AI.

## Overview
- **Framework**: Next.js (App Router) or React (Vite) + Tailwind CSS + shadcn/ui.
- **Contract**: Fully typed via `types/curriculum.ts`, mirroring the FastAPI Pydantic v2 schemas.
- **Key Views**:
  1. **Course Generation Wizard**: Ingests topic prompts and course syllabus files (PDF/TXT).
  2. **Educator Scaffolding Inspector & Manual Override**: Interactive tabs for the 4 pedagogical tiers (Theory, Practical, Problem-Solving, Mini-Assessment) with inline section regeneration.
  3. **Drag-and-Drop Sequencing**: Positional reordering updating `sequence_order`.
  4. **Community Library**: Public STEM curriculum directory with search (<1s indexed query target) and export capabilities.

## Getting Started
Ensure [Node.js](https://nodejs.org/) (v18+) is installed on your machine.

```bash
# Install dependencies
npm install

# Start local development server
npm run dev
```

The frontend will communicate with the FastAPI backend at `http://localhost:8000`.
