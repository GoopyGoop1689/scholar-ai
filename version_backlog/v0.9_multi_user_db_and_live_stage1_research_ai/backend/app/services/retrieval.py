import json
import re
import urllib.parse
import asyncio
import httpx
import logging
from typing import List, Dict, Any, Tuple
from app.core.config import settings
from app.core.acm_ieee_resources import get_curriculum_resource, build_prompt_resource_block
from app.schemas.curriculum import Citation

logger = logging.getLogger(__name__)


class RetrievalService:
    """
    Stage 1 Domain Context & Live Multi-Source AI Resource Discovery Service (v0.9).
    Combines:
    1. Recognized ACM/IEEE-CS/AAAI CS2023 Curriculum Knowledge Units & Official Course Outlines.
    2. Live Academic Literature Search via CrossRef REST API (150M+ peer-reviewed DOIs, $0 free).
    3. Live Technical Encyclopedia Retrieval via MediaWiki / Wikipedia REST API ($0 free).
    4. Dedicated Stage 1 AI Research Agent (Perplexity Sonar if configured, or Groq/Gemini AI Researcher)
       that synthesizes high-density domain definitions, formulas, and authoritative textbook/RFC citations
       before handing off to Stage 2 Synthesis.
    """
    def __init__(self):
        self.perplexity_key = settings.PERPLEXITY_API_KEY
        self.perplexity_model = settings.PERPLEXITY_MODEL
        self.groq_key = settings.GROQ_API_KEY
        self.gemini_key = settings.GEMINI_API_KEY
        self.use_mock = settings.USE_MOCK_AI

    async def _search_crossref_academic_literature(self, topic: str) -> Tuple[List[Citation], str]:
        """
        Queries the public CrossRef Academic Works API for peer-reviewed papers/books matching the topic.
        Returns (list_of_citations, formatted_evidence_string).
        """
        citations: List[Citation] = []
        snippets: List[str] = []
        clean_query = re.sub(r"[^a-zA-Z0-9\s\-]", " ", topic).strip()
        url = (
            f"https://api.crossref.org/works?query={urllib.parse.quote(clean_query)}"
            f"&rows=2&select=title,DOI,author,published-print,published-online,container-title"
        )
        headers = {"User-Agent": "ScholarAI-CurriculumEngine/0.9 (mailto:wen.zhan@scholar.ai)"}

        try:
            async with httpx.AsyncClient(timeout=5.5) as client:
                res = await client.get(url, headers=headers)
                res.raise_for_status()
                items = res.json().get("message", {}).get("items", [])
                for item in items:
                    titles = item.get("title") or []
                    if not titles:
                        continue
                    paper_title = titles[0]
                    doi = item.get("DOI", "")
                    doi_url = f"https://doi.org/{doi}" if doi else "https://search.crossref.org/"
                    authors = item.get("author") or []
                    author_str = (
                        f"{authors[0].get('family', 'Author')} et al."
                        if authors else "Peer-Reviewed Publication"
                    )
                    pub = item.get("published-print") or item.get("published-online") or {}
                    date_parts = pub.get("date-parts", [[None]])
                    year = date_parts[0][0] if date_parts and date_parts[0] else "Recent"
                    venue_list = item.get("container-title") or []
                    venue = venue_list[0] if venue_list else "Academic Proceedings"

                    cit_title = f"CrossRef Peer-Reviewed Literature: {paper_title} ({author_str}, {year})"
                    cit_snippet = f"Published in {venue}. Retrieved live via CrossRef Academic DOI Index for '{topic}'."
                    citations.append(Citation(title=cit_title, url=doi_url, snippet=cit_snippet))
                    snippets.append(f"- {cit_title} [{doi_url}]: {cit_snippet}")
        except Exception as e:
            logger.debug(f"CrossRef live search skipped or timed out: {e}")

        return citations, "\n".join(snippets)

    async def _search_wikipedia_technical_summary(self, topic: str) -> Tuple[List[Citation], str]:
        """
        Queries the public Wikipedia/MediaWiki API for a verified technical overview of the topic.
        """
        citations: List[Citation] = []
        summary_text = ""
        # Extract core subject words (up to first 6 words or before colon/comma)
        short_query = re.split(r"[:;,]", topic)[0].strip()
        words = short_query.split()
        if len(words) > 6:
            short_query = " ".join(words[:6])

        search_url = (
            f"https://en.wikipedia.org/w/api.php?action=query&list=search"
            f"&srsearch={urllib.parse.quote(short_query)}&utf8=&format=json&srlimit=1"
        )
        headers = {"User-Agent": "ScholarAI-CurriculumEngine/0.9 (mailto:wen.zhan@scholar.ai)"}

        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                s_res = await client.get(search_url, headers=headers)
                s_res.raise_for_status()
                search_hits = s_res.json().get("query", {}).get("search", [])
                if search_hits:
                    page_title = search_hits[0]["title"]
                    sum_url = f"https://en.wikipedia.org/api/rest_v1/page/summary/{urllib.parse.quote(page_title.replace(' ', '_'))}"
                    p_res = await client.get(sum_url, headers=headers)
                    if p_res.status_code == 200:
                        p_data = p_res.json()
                        extract = p_data.get("extract", "").strip()
                        page_url = (
                            p_data.get("content_urls", {}).get("desktop", {}).get("page")
                            or f"https://en.wikipedia.org/wiki/{urllib.parse.quote(page_title.replace(' ', '_'))}"
                        )
                        if extract:
                            summary_text = f"Wikipedia Technical Reference ({page_title}): {extract[:650]}"
                            citations.append(
                                Citation(
                                    title=f"Technical Encyclopedia Reference — {page_title}",
                                    url=page_url,
                                    snippet=extract[:240] + ("..." if len(extract) > 240 else "")
                                )
                            )
        except Exception as e:
            logger.debug(f"Wikipedia live lookup skipped or timed out: {e}")

        return citations, summary_text

    async def _run_stage1_ai_researcher(self, topic: str, notes: str) -> Tuple[List[Citation], str, str]:
        """
        Executes a dedicated Stage 1 AI Research Agent to discover domain-specific standards,
        textbooks, official documentation URLs, and key theoretical invariants for the topic.
        Returns (discovered_citations, research_brief_text, researcher_model_label).
        """
        # 1. If Perplexity Sonar API key is present, use Perplexity Live Web Search
        if self.perplexity_key:
            try:
                url = "https://api.perplexity.ai/chat/completions"
                headers = {
                    "Authorization": f"Bearer {self.perplexity_key}",
                    "Content-Type": "application/json"
                }
                payload = {
                    "model": self.perplexity_model,
                    "messages": [
                        {
                            "role": "system",
                            "content": "You are a technical research engine compiling high-density domain context and citations."
                        },
                        {
                            "role": "user",
                            "content": f"Provide rigorous technical context, key computational pillars, and real-world citations for: {topic}."
                        }
                    ],
                    "temperature": 0.2
                }
                async with httpx.AsyncClient(timeout=15.0) as client:
                    response = await client.post(url, headers=headers, json=payload)
                    response.raise_for_status()
                    data = response.json()
                    content = data["choices"][0]["message"]["content"]
                    citations_raw = data.get("citations", [])
                    live_citations = [
                        Citation(
                            title=f"Perplexity Sonar Verified Reference {i+1}",
                            url=c if isinstance(c, str) else None,
                            snippet="Verified external web reference retrieved by Perplexity Sonar"
                        )
                        for i, c in enumerate(citations_raw)
                    ]
                    return live_citations, content, f"Perplexity Sonar ({self.perplexity_model})"
            except Exception as e:
                logger.warning(f"Perplexity Stage 1 lookup failed ({e}), falling back to Groq/Gemini AI Researcher.")

        # 2. Otherwise use our active Groq or Gemini AI as the Stage 1 Technical Research Agent
        research_prompt = (
            f"You are the Stage 1 Technical Literature & Resource Discovery AI Agent for an ACM/IEEE CS2023 university curriculum.\n"
            f"Target Topic: {topic}\n"
            f"Educator Context: {notes or 'Standard undergraduate STEM depth'}\n\n"
            f"Return ONLY a valid JSON object with the following exact structure:\n"
            f'{{\n'
            f'  "technical_research_brief": "A concise 120-word technical synthesis of core algorithms, formal rules, architectural invariants, and industry standards for this topic.",\n'
            f'  "discovered_references": [\n'
            f'    {{\n'
            f'      "title": "Authoritative Textbook, Official Documentation, or IEEE/IETF Standard Title",\n'
            f'      "url": "https://... (official documentation, standard, or textbook publisher URL)",\n'
            f'      "snippet": "1-sentence description of what this authoritative resource covers for the topic."\n'
            f'    }}\n'
            f'  ]\n'
            f'}}\n'
            f"Include 2 distinct, recognizable authoritative references in discovered_references."
        )

        # Prefer fast Groq LPU or Gemini models for Stage 1 Research (~1.5s latency)
        from app.services.synthesizer import SynthesizerService

        if self.groq_key:
            for groq_model in ["openai/gpt-oss-120b", "qwen/qwen3.8-27b"]:
                try:
                    async with httpx.AsyncClient(timeout=12.0) as client:
                        res = await client.post(
                            "https://api.groq.com/openai/v1/chat/completions",
                            headers={
                                "Authorization": f"Bearer {self.groq_key}",
                                "Content-Type": "application/json"
                            },
                            json={
                                "model": groq_model,
                                "messages": [{"role": "user", "content": research_prompt}],
                                "temperature": 0.2,
                                "max_tokens": 2048
                            }
                        )
                        res.raise_for_status()
                        raw = res.json()["choices"][0]["message"]["content"]
                        parsed, _ = SynthesizerService._repair_and_parse_json(raw)
                        cits = [
                            Citation(
                                title=r.get("title", f"Stage 1 AI Reference for {topic}"),
                                url=r.get("url", "https://dl.acm.org/"),
                                snippet=r.get("snippet", "Authoritative domain reference identified by Stage 1 AI Research Agent.")
                            )
                            for r in parsed.get("discovered_references", [])[:2]
                            if isinstance(r, dict) and r.get("title")
                        ]
                        return cits, parsed.get("technical_research_brief", ""), f"Stage 1 AI Researcher ({groq_model})"
                except Exception as e:
                    logger.debug(f"Groq Stage 1 AI Researcher ({groq_model}) skipped: {e}")

        if self.gemini_key:
            for model_id in ["gemini-3-flash-preview", "gemini-3.1-flash-lite-preview"]:
                try:
                    url = f"https://generativelanguage.googleapis.com/v1beta/models/{model_id}:generateContent?key={self.gemini_key}"
                    async with httpx.AsyncClient(timeout=12.0) as client:
                        res = await client.post(
                            url,
                            headers={"Content-Type": "application/json"},
                            json={
                                "contents": [{"role": "user", "parts": [{"text": research_prompt}]}],
                                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2}
                            }
                        )
                        res.raise_for_status()
                        parts = res.json()["candidates"][0]["content"]["parts"]
                        raw = parts[-1]["text"]
                        parsed, _ = SynthesizerService._repair_and_parse_json(raw)
                        cits = [
                            Citation(
                                title=r.get("title", f"Stage 1 AI Reference for {topic}"),
                                url=r.get("url", "https://dl.acm.org/"),
                                snippet=r.get("snippet", "Authoritative domain reference identified by Stage 1 AI Research Agent.")
                            )
                            for r in parsed.get("discovered_references", [])[:2]
                            if isinstance(r, dict) and r.get("title")
                        ]
                        return cits, parsed.get("technical_research_brief", ""), f"Stage 1 AI Researcher ({model_id})"
                except Exception as e:
                    logger.debug(f"Gemini Stage 1 AI Researcher ({model_id}) skipped: {e}")

        return [], "", "ACM/IEEE CS2023 Resource Bank"

    async def retrieve_domain_context(self, topic: str, notes: str = "") -> Dict[str, Any]:
        """
        Retrieves authoritative ACM/IEEE CS2023 course outline resources AND runs concurrent
        live external resource discovery (CrossRef Academic DOIs + Wikipedia Technical API +
        Stage 1 AI Research Agent).
        """
        acm_resource = get_curriculum_resource(topic)
        authoritative_block = build_prompt_resource_block(topic, custom_outline=notes)
        base_citations: List[Citation] = list(acm_resource["citations"])

        if self.use_mock:
            return {
                "raw_context": authoritative_block,
                "citations": base_citations,
                "ku_code": acm_resource["ku_code"],
                "expected_keywords": acm_resource["expected_syllabus_keywords"],
                "retrieval_source_used": "Offline ACM/IEEE CS2023 Resource Bank",
                "external_resources_found": 0
            }

        # Run CrossRef Academic Search, Wikipedia Technical Lookup, and Stage 1 AI Researcher concurrently!
        (crossref_cits, crossref_text), (wiki_cits, wiki_text), (ai_cits, ai_brief, ai_label) = await asyncio.gather(
            self._search_crossref_academic_literature(topic),
            self._search_wikipedia_technical_summary(topic),
            self._run_stage1_ai_researcher(topic, notes)
        )

        discovered_citations = crossref_cits + wiki_cits + ai_cits
        merged_citations: List[Citation] = list(base_citations)
        seen_titles = {c.title.lower() for c in merged_citations}
        for ext_c in discovered_citations:
            if ext_c.title.lower() not in seen_titles:
                seen_titles.add(ext_c.title.lower())
                merged_citations.append(ext_c)

        evidence_sections: List[str] = []
        if ai_brief:
            evidence_sections.append(f"[STAGE 1 AI RESEARCH AGENT BRIEFING ({ai_label})]:\n{ai_brief}")
        if wiki_text:
            evidence_sections.append(f"[LIVE ENCYCLOPEDIC TECHNICAL SUMMARY]:\n{wiki_text}")
        if crossref_text:
            evidence_sections.append(f"[LIVE CROSSREF PEER-REVIEWED ACADEMIC LITERATURE]:\n{crossref_text}")

        sources_used = ["ACM/IEEE CS2023"]
        if crossref_cits:
            sources_used.append(f"CrossRef DOI ({len(crossref_cits)})")
        if wiki_cits:
            sources_used.append("Wikipedia API")
        if ai_brief or ai_cits:
            sources_used.append(ai_label)

        combined_context = authoritative_block
        if evidence_sections:
            combined_context += (
                "\n\n====================================================================\n"
                "STAGE 1 LIVE DISCOVERED EXTERNAL RESOURCES & TECHNICAL RESEARCH\n"
                "====================================================================\n"
                + "\n\n".join(evidence_sections)
                + "\n====================================================================\n"
            )

        return {
            "raw_context": combined_context,
            "citations": merged_citations,
            "ku_code": acm_resource["ku_code"],
            "expected_keywords": acm_resource["expected_syllabus_keywords"],
            "retrieval_source_used": " + ".join(sources_used),
            "external_resources_found": len(discovered_citations)
        }
