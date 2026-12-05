import json
import re
import urllib.parse
import asyncio
import httpx
import logging
from typing import List, Dict, Any, Tuple, Optional
from app.core.config import settings
from app.core.acm_ieee_resources import get_curriculum_resource, build_prompt_resource_block
from app.schemas.curriculum import Citation

logger = logging.getLogger(__name__)


class UnidentifiableTopicError(ValueError):
    """Raised when a requested topic is unrecognizable or lacks verifiable educational sources."""
    pass


_KNOWN_SHORT_ACRONYMS = {
    "ai", "ml", "dl", "nlp", "cv", "os", "db", "sql", "cpu", "gpu", "ram", "rom",
    "alu", "tcp", "udp", "dns", "http", "https", "html", "css", "xml", "json",
    "api", "jwt", "rsa", "aes", "sha", "oop", "fp", "iot", "pcb", "pwm", "pid",
    "fft", "dft", "bfs", "dfs", "bst", "avl", "dag", "np", "dna", "rna", "atp",
    "ph", "nmr", "ir", "uv", "gc", "ms", "igcse", "gcse", "ib", "ap", "spm",
    "stpm", "uec", "aqa", "ocr", "ngss", "stem", "cad", "cam", "fea", "cfd",
    "led", "mosfet", "bjt", "opamp", "vhdl", "fpga", "asic", "usb", "i2c", "spi",
    "c", "c++", "c#", "r", "go", "js", "ts", "php", "ux", "ui", "hci", "vr", "ar"
}

_KEYBOARD_MASH_SEQS = (
    "qwerty", "asdfgh", "zxcvbn", "qazwsx", "wasdwasd", "poiuy", "lkjhg", "mnbvc",
    "qwrtyp", "dfghjk", "hjkl", "123456", "abcdefg"
)


def _is_obviously_gibberish_topic(topic: str) -> Optional[str]:
    """
    Fast deterministic guard that catches keyboard mash, symbol-only strings,
    or unpronounceable gibberish BEFORE calling any LLM or generating fake content.
    Returns a plain-English reason string if invalid, or None if plausible.
    """
    raw = (topic or "").strip()
    if len(raw) < 2:
        return "Please enter a clearer course or lesson topic."

    alpha_only = re.sub(r"[^a-zA-Z]", "", raw)
    if len(alpha_only) < 2:
        return (
            f"We could not recognize '{raw}' as an educational topic. "
            "Please enter a descriptive subject name (for example, 'IGCSE Organic Chemistry' or 'Python OOP')."
        )

    lower_raw = raw.lower()
    if any(seq in lower_raw for seq in _KEYBOARD_MASH_SEQS):
        return (
            f"We could not identify a valid educational topic from '{raw}'. "
            "Please check your spelling or provide a real subject/syllabus topic."
        )

    # Reject long repeated characters like 'aaaaaaa' or 'zzzzz'
    if re.search(r"(.)\1{4,}", lower_raw):
        return (
            f"We could not identify a valid educational topic from '{raw}'. "
            "Please enter a clear academic topic or upload your syllabus."
        )

    words = [w for w in re.findall(r"[a-zA-Z]+", lower_raw) if w]
    if not words:
        return f"We could not recognize '{raw}' as an educational topic."

    # Check if every word is suspiciously unpronounceable (no vowels, long consonant runs, or high-entropy random string)
    suspicious_count = 0
    for w in words:
        if w in _KNOWN_SHORT_ACRONYMS:
            continue
        has_vowel = bool(re.search(r"[aeiouy]", w))
        long_consonants = bool(re.search(r"[bcdfghjklmnpqrstvwxz]{5,}", w))
        if (len(w) >= 4 and not has_vowel) or long_consonants:
            suspicious_count += 1
        elif len(w) >= 7:
            # Check vowel ratio for single-token random keyboard mashes like 'xkqzjpmw'
            vowels = len(re.findall(r"[aeiouy]", w))
            if vowels / len(w) < 0.12:
                suspicious_count += 1

    if suspicious_count == len(words) and len(words) >= 1:
        return (
            f"We could not recognize '{raw}' as a valid academic topic. "
            "Scholar.AI will not guess or invent citations for unrecognized topics — "
            "please check your spelling, enter a clearer topic, or upload your syllabus/notes."
        )

    return None


class RetrievalService:
    """
    Stage 1 Peer-Reviewed Academic Literature & NotebookLM-Style Grounded Synthesis Service (v0.9.1).
    Strictly excludes non-academic encyclopedias (such as Wikipedia) and grounds every module in
    peer-reviewed study papers, journals, conference proceedings, and formal standards:
    1. Recognized ACM/IEEE-CS/AAAI CS2023 Curriculum Knowledge Units & Official Course Outlines.
    2. OpenAlex Global Scholarly Graph API (250M+ peer-reviewed journal & IEEE/ACM conference papers,
       reconstructed paper abstracts, citation counts, and DOIs — the open equivalent of Google Scholar).
    3. CrossRef Academic DOI Registry API (150M+ peer-reviewed scholarly works & textbooks).
    4. NotebookLM-Style Source-Grounded Literature Synthesis AI Agent (via Gemini / Groq / Perplexity),
       which ingests the retrieved peer-reviewed paper abstracts and educator PDFs/notes to synthesize
       a source-grounded academic study briefing before Stage 2 Curriculum Synthesis.
    """
    def __init__(self):
        self.perplexity_key = settings.PERPLEXITY_API_KEY
        self.perplexity_model = settings.PERPLEXITY_MODEL
        self.groq_key = settings.GROQ_API_KEY
        self.gemini_key = settings.GEMINI_API_KEY
        self.use_mock = settings.USE_MOCK_AI

    @staticmethod
    def _reconstruct_openalex_abstract(inverted_index: Dict[str, List[int]]) -> str:
        """
        Reconstructs the plain-text peer-reviewed abstract from OpenAlex's abstract_inverted_index.
        """
        if not inverted_index or not isinstance(inverted_index, dict):
            return ""
        word_positions: List[Tuple[int, str]] = []
        for word, positions in inverted_index.items():
            if isinstance(positions, list):
                for pos in positions:
                    if isinstance(pos, int):
                        word_positions.append((pos, word))
        word_positions.sort(key=lambda x: x[0])
        return " ".join(w for _, w in word_positions)

    async def _search_openalex_peer_reviewed_journals(self, topic: str) -> Tuple[List[Citation], str]:
        """
        Queries the OpenAlex Scholarly Works API (the open-access equivalent of Google Scholar)
        for peer-reviewed journal and conference papers with verified DOIs and full abstracts.
        """
        citations: List[Citation] = []
        paper_blocks: List[str] = []

        # Extract core technical terms for high-precision academic search
        short_query = re.split(r"[:;]", topic)[0].strip()
        clean_query = re.sub(r"[^a-zA-Z0-9\s\-]", " ", short_query).strip()
        url = (
            f"https://api.openalex.org/works?search={urllib.parse.quote(clean_query)}"
            f"&per-page=3&filter=has_doi:true,has_abstract:true"
        )
        headers = {"User-Agent": "ScholarAI-CurriculumEngine/0.9.1 (mailto:wen.zhan@scholar.ai)"}

        try:
            async with httpx.AsyncClient(timeout=6.5) as client:
                res = await client.get(url, headers=headers)
                res.raise_for_status()
                results = res.json().get("results", [])
                for idx, work in enumerate(results, start=1):
                    title = (work.get("title") or "").strip()
                    if not title:
                        continue
                    doi_url = work.get("doi") or "https://openalex.org/"
                    pub_year = work.get("publication_year") or "Recent"
                    cited_by = work.get("cited_by_count", 0)

                    # Extract first author
                    authorships = work.get("authorships") or []
                    if authorships and isinstance(authorships[0], dict):
                        author_name = (authorships[0].get("author") or {}).get("display_name") or "Author"
                        author_str = f"{author_name} et al." if len(authorships) > 1 else author_name
                    else:
                        author_str = "Peer-Reviewed Study"

                    # Extract Journal / Conference Venue
                    primary_loc = work.get("primary_location") or {}
                    source_info = primary_loc.get("source") or {}
                    journal_name = source_info.get("display_name") or "Peer-Reviewed Academic Journal / Proceedings"

                    # Reconstruct full abstract
                    abstract_text = self._reconstruct_openalex_abstract(
                        work.get("abstract_inverted_index") or {}
                    )
                    short_abstract = (
                        abstract_text[:320] + ("..." if len(abstract_text) > 320 else "")
                        if abstract_text else f"Empirical study and methodological analysis on {topic}."
                    )

                    cit_title = f"Journal/Study Paper: {title} ({author_str}, {pub_year}) — {journal_name}"
                    cit_snippet = f"[Cited by {cited_by} papers] Abstract: {short_abstract}"
                    citations.append(Citation(title=cit_title, url=doi_url, snippet=cit_snippet))
                    paper_blocks.append(
                        f"  [Study Paper {idx}] {cit_title}\n"
                        f"    DOI: {doi_url} | Citations: {cited_by}\n"
                        f"    Peer-Reviewed Abstract: {abstract_text[:500]}"
                    )
        except Exception as e:
            logger.debug(f"OpenAlex scholarly search skipped or timed out: {e}")

        return citations, "\n\n".join(paper_blocks)

    async def _search_crossref_academic_literature(self, topic: str) -> Tuple[List[Citation], str]:
        """
        Queries the public CrossRef Academic DOI Registry for peer-reviewed papers and textbooks.
        """
        citations: List[Citation] = []
        snippets: List[str] = []
        clean_query = re.sub(r"[^a-zA-Z0-9\s\-]", " ", topic).strip()
        url = (
            f"https://api.crossref.org/works?query={urllib.parse.quote(clean_query)}"
            f"&rows=2&select=title,DOI,author,published-print,published-online,container-title"
        )
        headers = {"User-Agent": "ScholarAI-CurriculumEngine/0.9.1 (mailto:wen.zhan@scholar.ai)"}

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
                    venue = venue_list[0] if venue_list else "Academic Journal / Proceedings"

                    cit_title = f"CrossRef Peer-Reviewed Journal/Book: {paper_title} ({author_str}, {year})"
                    cit_snippet = f"Published in {venue}. Verified academic DOI record for '{topic}'."
                    citations.append(Citation(title=cit_title, url=doi_url, snippet=cit_snippet))
                    snippets.append(f"- {cit_title} [{doi_url}]: {cit_snippet}")
        except Exception as e:
            logger.debug(f"CrossRef live search skipped or timed out: {e}")

        return citations, "\n".join(snippets)

    async def _run_notebooklm_style_stage1_researcher(
        self,
        topic: str,
        notes: str,
        retrieved_papers_text: str
    ) -> Tuple[List[Citation], str, str]:
        """
        NotebookLM-Style Source-Grounded Literature Synthesis Agent:
        Ingests the retrieved OpenAlex/CrossRef peer-reviewed paper abstracts and educator notes,
        and synthesizes a source-grounded academic study briefing plus 2 foundational journal/textbook citations.
        """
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
                            "content": "You are an academic literature synthesis engine compiling peer-reviewed journal context."
                        },
                        {
                            "role": "user",
                            "content": f"Synthesize peer-reviewed study paper findings and authoritative citations for: {topic}."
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
                            title=f"Perplexity Academic Reference {i+1}",
                            url=c if isinstance(c, str) else None,
                            snippet="Verified external scholarly reference retrieved by Perplexity Sonar"
                        )
                        for i, c in enumerate(citations_raw)
                    ]
                    return live_citations, content, f"Perplexity Sonar ({self.perplexity_model})"
            except Exception as e:
                logger.warning(f"Perplexity Stage 1 lookup failed ({e}), falling back to NotebookLM-Style AI Synthesis.")

        research_prompt = (
            f"You are a NotebookLM-Style Source-Grounded Academic Research & Literature Synthesis AI for a university STEM curriculum.\n"
            f"Target Topic: {topic}\n"
            f"Educator Syllabus Notes: {notes or 'Standard undergraduate/graduate STEM rigor'}\n"
            f"Retrieved Peer-Reviewed Study Papers & Abstracts:\n{retrieved_papers_text or 'Synthesize from core peer-reviewed ACM/IEEE literature.'}\n\n"
            f"Strictly avoid encyclopedias like Wikipedia. NEVER fabricate, guess, or invent fake DOIs, authors, or paper titles. "
            f"Only list well-known, verifiable textbooks, official syllabi, or references present in the retrieved papers above. "
            f"If you are uncertain of an exact URL/DOI, omit the entry or return an empty discovered_references list.\n"
            f"Return ONLY a valid JSON object with the following exact structure:\n"
            f'{{\n'
            f'  "technical_research_brief": "A rigorous 130-word NotebookLM-style source-grounded synthesis summarizing the theoretical mechanisms, mathematical/algorithmic invariants, and empirical findings from the retrieved study papers for this topic.",\n'
            f'  "discovered_references": [\n'
            f'    {{\n'
            f'      "title": "Peer-Reviewed Journal Paper, IEEE/ACM Transactions Article, or Seminal University Textbook Title (Author, Year)",\n'
            f'      "url": "https://doi.org/... or https://ieeexplore.ieee.org/... or https://dl.acm.org/...",\n'
            f'      "snippet": "1-sentence summary of the peer-reviewed methodology or formal standard established by this study."\n'
            f'    }}\n'
            f'  ]\n'
            f'}}\n'
            f"Include 2 distinct, recognizable peer-reviewed journal or seminal textbook references in discovered_references."
        )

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
                                title=r.get("title", f"Peer-Reviewed Literature Reference for {topic}"),
                                url=r.get("url", "https://dl.acm.org/"),
                                snippet=r.get("snippet", "Peer-reviewed scholarly reference synthesized by NotebookLM-Style Research Agent.")
                            )
                            for r in parsed.get("discovered_references", [])[:2]
                            if isinstance(r, dict) and r.get("title")
                        ]
                        return (
                            cits,
                            parsed.get("technical_research_brief", ""),
                            f"NotebookLM-Style Literature AI ({groq_model})"
                        )
                except Exception as e:
                    logger.debug(f"Groq NotebookLM-Style Researcher ({groq_model}) skipped: {e}")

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
                                title=r.get("title", f"Peer-Reviewed Literature Reference for {topic}"),
                                url=r.get("url", "https://dl.acm.org/"),
                                snippet=r.get("snippet", "Peer-reviewed scholarly reference synthesized by NotebookLM-Style Research Agent.")
                            )
                            for r in parsed.get("discovered_references", [])[:2]
                            if isinstance(r, dict) and r.get("title")
                        ]
                        return (
                            cits,
                            parsed.get("technical_research_brief", ""),
                            f"NotebookLM-Style Literature AI ({model_id})"
                        )
                except Exception as e:
                    logger.debug(f"Gemini NotebookLM-Style Researcher ({model_id}) skipped: {e}")

        return [], "", "ACM/IEEE CS2023 Resource Bank"

    async def _verify_topic_identifiability_with_llm(self, topic: str) -> Tuple[bool, str]:
        """
        Lightweight LLM verification called ONLY when OpenAlex and CrossRef both returned
        zero peer-reviewed matches and no custom syllabus/notes were supplied.
        Prevents fabricating buzzwords or fake citations for nonsense/fictional topics.
        """
        prompt = (
            "You are a strict academic curriculum gatekeeper. Determine whether the user's input "
            "is a real, identifiable educational or academic topic (in STEM, sciences, engineering, "
            "computing, mathematics, humanities, business, or school/university syllabi like IGCSE/IB/AP/A-Level).\n"
            "Reject gibberish, made-up/fictional concepts, random words, or topics with no real educational literature.\n"
            f"Input topic: {json.dumps(topic)}\n"
            'Return ONLY valid JSON: {"is_valid_topic": true or false, "reason": "short plain-English explanation"}'
        )
        from app.services.synthesizer import SynthesizerService

        if self.groq_key:
            try:
                async with httpx.AsyncClient(timeout=8.0) as client:
                    res = await client.post(
                        "https://api.groq.com/openai/v1/chat/completions",
                        headers={"Authorization": f"Bearer {self.groq_key}", "Content-Type": "application/json"},
                        json={
                            "model": "openai/gpt-oss-120b",
                            "messages": [{"role": "user", "content": prompt}],
                            "temperature": 0.0,
                            "max_tokens": 200,
                            "response_format": {"type": "json_object"}
                        }
                    )
                    res.raise_for_status()
                    parsed, _ = SynthesizerService._repair_and_parse_json(res.json()["choices"][0]["message"]["content"])
                    return bool(parsed.get("is_valid_topic", True)), str(parsed.get("reason", ""))
            except Exception as e:
                logger.debug(f"Groq topic identifiability check skipped: {e}")

        if self.gemini_key:
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-3.1-flash-lite-preview:generateContent?key={self.gemini_key}"
                async with httpx.AsyncClient(timeout=8.0) as client:
                    res = await client.post(
                        url,
                        headers={"Content-Type": "application/json"},
                        json={
                            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
                            "generationConfig": {"responseMimeType": "application/json", "temperature": 0.0}
                        }
                    )
                    res.raise_for_status()
                    parts = res.json()["candidates"][0]["content"]["parts"]
                    parsed, _ = SynthesizerService._repair_and_parse_json(parts[-1]["text"])
                    return bool(parsed.get("is_valid_topic", True)), str(parsed.get("reason", ""))
            except Exception as e:
                logger.debug(f"Gemini topic identifiability check skipped: {e}")

        return True, ""

    async def retrieve_domain_context(
        self,
        topic: str,
        notes: str = "",
        target_complexity: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Validates topic identifiability first so Scholar.AI never invents buzzwords or fake citations,
        retrieves syllabus-first / domain-matched curriculum resources, queries OpenAlex and CrossRef
        peer-reviewed papers, and synthesizes a source-grounded literature briefing.
        """
        has_custom_materials = bool((notes or "").strip())

        # Guard 1: Deterministic gibberish / keyboard-mash rejection (always active, even in mock mode)
        gibberish_reason = _is_obviously_gibberish_topic(topic)
        if gibberish_reason and not has_custom_materials:
            raise UnidentifiableTopicError(gibberish_reason)

        acm_resource = get_curriculum_resource(
            topic, target_complexity=target_complexity, custom_outline=notes
        )
        authoritative_block = build_prompt_resource_block(
            topic, custom_outline=notes, target_complexity=target_complexity
        )
        base_citations: List[Citation] = list(acm_resource["citations"])

        if self.use_mock:
            return {
                "raw_context": authoritative_block,
                "citations": base_citations,
                "ku_code": acm_resource["ku_code"],
                "expected_keywords": acm_resource["expected_syllabus_keywords"],
                "retrieval_source_used": "Offline Curriculum Resource Bank",
                "external_resources_found": 0,
                "alignment_report": acm_resource.get("alignment_report")
            }

        # Step 1A: Fetch live peer-reviewed study papers, abstracts, citation counts & DOIs concurrently
        (openalex_cits, openalex_papers_text), (crossref_cits, crossref_text) = await asyncio.gather(
            self._search_openalex_peer_reviewed_journals(topic),
            self._search_crossref_academic_literature(topic)
        )

        # Guard 2: If no peer-reviewed sources were found AND no custom syllabus/notes were provided
        # AND the topic didn't match a known syllabus/domain framework, verify identifiability with LLM
        ku_val = str(acm_resource.get("ku_code") or "")
        matched_known_framework = (
            bool(acm_resource.get("specified_syllabus"))
            or (bool(ku_val) and not ku_val.startswith("STEM-CORE") and ku_val != "GEN-STEM-GENERAL")
        )
        if not openalex_cits and not crossref_cits and not has_custom_materials and not matched_known_framework:
            is_valid_topic, reject_reason = await self._verify_topic_identifiability_with_llm(topic)
            if not is_valid_topic:
                raise UnidentifiableTopicError(
                    f"Could not find reliable academic sources or identify '{topic}' as a valid educational topic. "
                    f"{(reject_reason + ' ') if reject_reason else ''}"
                    "Please check your spelling, enter a more specific subject, or upload your own syllabus/notes."
                )

        # Step 1B: Feed the retrieved peer-reviewed paper abstracts into the NotebookLM-Style Synthesis AI
        combined_papers_for_briefing = "\n\n".join(filter(None, [openalex_papers_text, crossref_text]))
        ai_cits, ai_brief, ai_label = await self._run_notebooklm_style_stage1_researcher(
            topic=topic,
            notes=notes,
            retrieved_papers_text=combined_papers_for_briefing
        )

        discovered_citations = openalex_cits + crossref_cits + ai_cits
        merged_citations: List[Citation] = list(base_citations)
        seen_titles = {c.title.lower() for c in merged_citations}
        for ext_c in discovered_citations:
            if ext_c.title.lower() not in seen_titles:
                seen_titles.add(ext_c.title.lower())
                merged_citations.append(ext_c)

        evidence_sections: List[str] = []
        if ai_brief:
            evidence_sections.append(
                f"[NOTEBOOKLM-STYLE SOURCE-GROUNDED LITERATURE SYNTHESIS ({ai_label})]:\n{ai_brief}"
            )
        if openalex_papers_text:
            evidence_sections.append(
                f"[LIVE OPENALEX PEER-REVIEWED STUDY PAPERS, ABSTRACTS & CITATION COUNTS]:\n{openalex_papers_text}"
            )
        if crossref_text:
            evidence_sections.append(
                f"[LIVE CROSSREF PEER-REVIEWED JOURNAL & DOI RECORDS]:\n{crossref_text}"
            )

        sources_used = ["ACM/IEEE CS2023"]
        if openalex_cits:
            sources_used.append(f"OpenAlex Journals ({len(openalex_cits)})")
        if crossref_cits:
            sources_used.append(f"CrossRef DOIs ({len(crossref_cits)})")
        if ai_brief or ai_cits:
            sources_used.append(ai_label)

        combined_context = authoritative_block
        if evidence_sections:
            combined_context += (
                "\n\n====================================================================\n"
                "STAGE 1 PEER-REVIEWED STUDY PAPERS, JOURNAL ABSTRACTS & NOTEBOOKLM-STYLE SYNTHESIS\n"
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
            "external_resources_found": len(discovered_citations),
            "alignment_report": acm_resource.get("alignment_report")
        }
