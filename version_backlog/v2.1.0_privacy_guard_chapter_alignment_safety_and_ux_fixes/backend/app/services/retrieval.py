import json
import re
import urllib.parse
import asyncio
import httpx
import logging
from typing import List, Dict, Any, Tuple, Optional
from app.core.config import settings
from app.core.acm_ieee_resources import (
    get_curriculum_resource,
    build_prompt_resource_block,
    is_k12_or_pupil_level,
)
from app.schemas.curriculum import Citation

logger = logging.getLogger(__name__)


class UnidentifiableTopicError(ValueError):
    """Raised when a requested topic is unrecognizable or lacks verifiable educational sources."""
    pass


class InsufficientSourcesError(ValueError):
    """
    Raised when Stage 1 live URL verification & deduplication finds fewer than the minimum
    required verified, reachable academic sources and the educator has not explicitly confirmed
    proceeding (`allow_low_sources=False`). Mapped to HTTP 409 so the UI prompts the educator
    to refine the topic, upload their own syllabus/notes, proceed anyway, or cancel.
    """
    def __init__(
        self,
        message: str,
        topic: str,
        verified_count: int,
        minimum_required: int,
        discarded_invalid_count: int = 0,
        verified_titles: Optional[List[str]] = None
    ):
        super().__init__(message)
        self.payload = {
            "code": "insufficient_sources",
            "topic": topic,
            "verified_count": verified_count,
            "minimum_required": minimum_required,
            "discarded_invalid_count": discarded_invalid_count,
            "verified_titles": verified_titles or [],
            "message": message,
        }


MIN_VERIFIED_EXTERNAL_SOURCES = 2

# Major peer-reviewed publishers whose anti-bot firewalls sometimes return HTTP 401/403 to
# automated HEAD probes even when the article link opens cleanly in an educator's browser.
_TRUSTED_PUBLISHER_HOSTS = (
    "ieeexplore.ieee.org", "dl.acm.org", "sciencedirect.com", "link.springer.com",
    "springer.com", "onlinelibrary.wiley.com", "tandfonline.com", "nature.com",
    "academic.oup.com", "cambridge.org", "jstor.org", "journals.sagepub.com",
    "mdpi.com", "frontiersin.org", "plos.org", "arxiv.org", "pubmed.ncbi.nlm.nih.gov",
    "openstax.org", "goldbook.iupac.org", "cambridgeinternational.org"
)


_OFF_LEVEL_RESEARCH_TERMS = (
    "surveillance", "military", "weapon", "weapons", "combat", "warfare", "tactical",
    "reinforcement learning", "deep reinforcement", "neural network", "convolutional neural",
    "slam", "lidar", "swarm optimization", "kalman filter", "path planning", "cyberattack",
    "jamming", "counter-uav", "anti-drone", "radar detection", "multi-agent", "autonomous navigation",
    "deep learning", "target tracking", "adversarial", "reconnaissance"
)


def is_off_level_research_citation(
    title: str,
    snippet_or_abstract: str,
    topic: str,
    is_k12_or_beginner: bool
) -> bool:
    """
    Filters out graduate/research/military/surveillance papers (e.g., reinforcement-learning
    or surveillance UAV papers) for K-12/pupil/Foundational topics unless the educator
    explicitly asked for those terms in the topic prompt.
    """
    if not is_k12_or_beginner:
        return False
    topic_low = (topic or "").lower()
    haystack = f"{title or ''} {snippet_or_abstract or ''}".lower()
    for term in _OFF_LEVEL_RESEARCH_TERMS:
        if term in haystack and term not in topic_low:
            return True
    return False


async def _verify_single_citation_url(
    client: httpx.AsyncClient,
    cit: Citation
) -> Tuple[Optional[Citation], str]:
    """
    Verifies that a citation's URL/DOI is actually reachable and usable (not dead, 404, 410,
    5xx, Wikipedia, or timing out like broken book-chapter stubs).
    Returns (verified_citation_or_None, normalized_final_url).
    """
    raw_url = (cit.url or "").strip()
    if not raw_url or not re.match(r"^https?://", raw_url, flags=re.IGNORECASE):
        return None, ""
    low_u = raw_url.lower()
    if "wikipedia.org" in low_u or "example.com" in low_u or "localhost" in low_u:
        return None, ""

    try:
        resp = await client.head(raw_url)
        if resp.status_code == 405:
            # Server forbids HEAD; issue lightweight range GET
            resp = await client.get(raw_url, headers={"Range": "bytes=0-1024"})

        final_url = str(resp.url or raw_url).strip()
        final_host = (urllib.parse.urlparse(final_url).hostname or "").lower()

        if 200 <= resp.status_code < 400:
            # Reject generic DOI-not-found landing pages that return 200 with error path
            if "doi.org/doi-not-found" in final_url.lower():
                return None, ""
            return cit, final_url

        if resp.status_code in (401, 403) and any(h in final_host for h in _TRUSTED_PUBLISHER_HOSTS):
            return cit, final_url

        return None, ""
    except Exception:
        return None, ""


async def verify_citation_urls(
    citations: List[Citation],
    timeout: float = 4.5
) -> Tuple[List[Citation], int]:
    """
    Concurrently verifies all citation URLs, drops unreachable/dead/404/timeout links,
    and deduplicates again using the resolved final redirect URL as well as DOI & title.
    Returns (verified_unique_citations, discarded_count).
    """
    pre_dedup = deduplicate_citations(citations)
    if not pre_dedup:
        return [], 0

    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; ScholarAI-CitationVerifier/2.0; +https://scholar-ai.local)"
    }
    async with httpx.AsyncClient(timeout=timeout, follow_redirects=True, headers=headers) as client:
        checks = await asyncio.gather(*[_verify_single_citation_url(client, c) for c in pre_dedup])

    verified: List[Citation] = []
    seen_final_urls: set = set()
    discarded = 0

    for cit_ok, final_url in checks:
        if cit_ok is None:
            discarded += 1
            continue
        norm_final = re.sub(r"^https?://(www\.)?", "", (final_url or "").lower()).split("?")[0].rstrip("/")
        if norm_final and norm_final in seen_final_urls:
            continue
        if norm_final:
            seen_final_urls.add(norm_final)
        verified.append(cit_ok)

    return deduplicate_citations(verified), discarded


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

# Obvious non-academic pop-culture / fictional / celebrity bare-name prompts (without academic framing)
_NON_ACADEMIC_BARE_PROMPTS = {
    "michael jordan", "william afton", "freddy fazbear", "fnaf", "spongebob",
    "spongebob squarepants", "patrick star", "naruto", "goku", "luffy", "pikachu",
    "taylor swift", "cristiano ronaldo", "lionel messi", "lebron james", "elon musk",
    "kanye west", "kim kardashian", "batman", "spiderman", "spider-man", "iron man",
    "darth vader", "harry potter", "voldemort", "shrek", "skibidi", "skibidi toilet",
    "amogus", "among us", "minecraft steve", "pewdiepie", "mrbeast", "mr beast",
    "hello", "hi", "hey", "test", "testing", "hello world", "blah", "nothing", "idk",
    "random", "nonsense", "abc", "xyz", "lol", "lmao", "bruh", "meme", "memes"
}

_ACADEMIC_FRAMING_HINTS = (
    "physics", "chemistry", "biology", "math", "mathematics", "calculus", "algebra",
    "statistics", "probability", "programming", "python", "java", "algorithm",
    "computer", "engineering", "mechanics", "biomechanics", "thermodynamics",
    "circuits", "electronics", "robotics", "genetics", "economics", "finance",
    "psychology", "sociology", "history", "literature", "ethics", "law", "medicine",
    "anatomy", "physiology", "igcse", "gcse", "a-level", "ib ", "ap ", "spm",
    "syllabus", "curriculum", "theory", "analysis", "architecture", "database",
    "network", "security", "cryptography", "machine learning", "ai", "data science"
)


def deduplicate_citations(citations: List[Citation]) -> List[Citation]:
    """
    Strictly deduplicates citations across Stage 1, Stage 2, and Exports by:
      1. Canonical DOI identifier (e.g., 10.1000/xyz regardless of http/https/dx.doi.org prefix)
      2. Normalized URL (ignoring protocol, trailing slash, and query parameters)
      3. Normalized core paper title (stripping OpenAlex/CrossRef prefixes, author/year suffixes & punctuation)
    """
    unique: List[Citation] = []
    seen_dois: set = set()
    seen_urls: set = set()
    seen_titles: set = set()

    for c in citations or []:
        if not c or not (c.title or "").strip():
            continue

        raw_url = (c.url or "").strip()
        doi_match = re.search(r"(10\.\d{4,9}/[^\s\"'<>]+)", raw_url, flags=re.IGNORECASE)
        norm_doi = doi_match.group(1).rstrip(".,;)").lower() if doi_match else ""

        norm_url = ""
        if raw_url:
            cleaned_u = re.sub(r"^https?://(www\.|dx\.)?", "", raw_url.lower()).split("?")[0].rstrip("/")
            # Ignore generic landing pages so distinct books don't collide on https://dl.acm.org
            if cleaned_u not in {"openalex.org", "search.crossref.org", "dl.acm.org", "ieeexplore.ieee.org"}:
                norm_url = cleaned_u

        core_t = (c.title or "").strip()
        core_t = re.sub(
            r"^(?:journal/study paper|crossref peer-reviewed journal/book|perplexity academic reference)\s*:\s*",
            "",
            core_t,
            flags=re.IGNORECASE,
        )
        core_t = re.sub(r"\s*\([^)]*\)\s*(?:—.*)?$", "", core_t)
        norm_title = re.sub(r"[^a-z0-9]+", " ", core_t.lower()).strip()

        if norm_doi and norm_doi in seen_dois:
            continue
        if norm_url and norm_url in seen_urls:
            continue
        if norm_title and norm_title in seen_titles:
            continue

        if norm_doi:
            seen_dois.add(norm_doi)
        if norm_url:
            seen_urls.add(norm_url)
        if norm_title:
            seen_titles.add(norm_title)
        unique.append(c)

    return unique


def _is_obviously_non_academic_prompt(topic: str) -> Optional[str]:
    """
    Deterministic check catching bare pop-culture, fictional-character, celebrity, or greeting
    prompts (e.g., 'Michael Jordan', 'William Afton') that have no academic curriculum framing.
    """
    raw = (topic or "").strip()
    low = re.sub(r"\s+", " ", raw.lower()).strip(" .!?,;:")
    if not low:
        return "Please enter a clear academic course or lesson topic."

    has_academic_framing = any(h in f" {low} " or h in low for h in _ACADEMIC_FRAMING_HINTS)
    if not has_academic_framing and low in _NON_ACADEMIC_BARE_PROMPTS:
        return (
            f"'{raw}' does not look like a school or university subject. "
            "Please enter a clear topic such as 'IGCSE Chemistry: Alkanes and Alkenes' or 'Python Programming'."
        )
    return None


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

    async def _search_openalex_peer_reviewed_journals(
        self,
        topic: str,
        is_k12_or_beginner: bool = False
    ) -> Tuple[List[Citation], str]:
        """
        Queries the OpenAlex Scholarly Works API for peer-reviewed journal and conference papers
        with verified DOIs and full abstracts, filtering out off-level graduate/surveillance
        papers when generating K-12/pupil or beginner lessons.
        """
        citations: List[Citation] = []
        paper_blocks: List[str] = []

        # Extract core technical terms for high-precision academic search
        short_query = re.split(r"[:;]", topic)[0].strip()
        clean_query = re.sub(r"[^a-zA-Z0-9\s\-]", " ", short_query).strip()
        if is_k12_or_beginner and "education" not in clean_query.lower() and "school" not in clean_query.lower():
            search_q = f"{clean_query} STEM education"
        else:
            search_q = clean_query
        url = (
            f"https://api.openalex.org/works?search={urllib.parse.quote(search_q)}"
            f"&per-page=5&filter=has_doi:true,has_abstract:true"
        )
        headers = {"User-Agent": "ScholarAI-CurriculumEngine/0.9.1 (mailto:wen.zhan@scholar.ai)"}

        try:
            async with httpx.AsyncClient(timeout=4.5) as client:
                res = await client.get(url, headers=headers)
                res.raise_for_status()
                results = res.json().get("results", [])
                for idx, work in enumerate(results, start=1):
                    title = (work.get("title") or "").strip()
                    if not title:
                        continue
                    abstract_text = self._reconstruct_openalex_abstract(
                        work.get("abstract_inverted_index") or {}
                    )
                    if is_off_level_research_citation(title, abstract_text, topic, is_k12_or_beginner):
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

                    short_abstract = (
                        abstract_text[:240] + ("..." if len(abstract_text) > 240 else "")
                        if abstract_text else f"Educational study and guidance on {topic}."
                    )

                    cit_title = f"Journal/Study Paper: {title} ({author_str}, {pub_year}) — {journal_name}"
                    cit_snippet = f"[Cited by {cited_by} papers] Abstract: {short_abstract}"
                    citations.append(Citation(title=cit_title, url=doi_url, snippet=cit_snippet))
                    paper_blocks.append(
                        f"  [Study Paper {len(citations)}] {cit_title}\n"
                        f"    DOI: {doi_url} | Citations: {cited_by}\n"
                        f"    Peer-Reviewed Abstract: {abstract_text[:450]}"
                    )
                    if len(citations) >= 3:
                        break
        except Exception as e:
            logger.debug(f"OpenAlex scholarly search skipped or timed out: {e}")

        return citations, "\n\n".join(paper_blocks)

    async def _search_crossref_academic_literature(
        self,
        topic: str,
        is_k12_or_beginner: bool = False
    ) -> Tuple[List[Citation], str]:
        """
        Queries the public CrossRef Academic DOI Registry for peer-reviewed papers and textbooks,
        filtering out off-level graduate/surveillance research for K-12/pupil lessons.
        """
        citations: List[Citation] = []
        snippets: List[str] = []
        clean_query = re.sub(r"[^a-zA-Z0-9\s\-]", " ", topic).strip()
        if is_k12_or_beginner and "education" not in clean_query.lower():
            search_q = f"{clean_query} education"
        else:
            search_q = clean_query
        url = (
            f"https://api.crossref.org/works?query={urllib.parse.quote(search_q)}"
            f"&rows=4&select=title,DOI,author,published-print,published-online,container-title"
        )
        headers = {"User-Agent": "ScholarAI-CurriculumEngine/0.9.1 (mailto:wen.zhan@scholar.ai)"}

        try:
            async with httpx.AsyncClient(timeout=4.5) as client:
                res = await client.get(url, headers=headers)
                res.raise_for_status()
                items = res.json().get("message", {}).get("items", [])
                for item in items:
                    titles = item.get("title") or []
                    if not titles:
                        continue
                    paper_title = titles[0]
                    venue_list = item.get("container-title") or []
                    venue = venue_list[0] if venue_list else "Academic Journal / Proceedings"
                    if is_off_level_research_citation(paper_title, venue, topic, is_k12_or_beginner):
                        continue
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

                    cit_title = f"CrossRef Peer-Reviewed Journal/Book: {paper_title} ({author_str}, {year})"
                    cit_snippet = f"Published in {venue}. Verified academic DOI record for '{topic}'."
                    citations.append(Citation(title=cit_title, url=doi_url, snippet=cit_snippet))
                    snippets.append(f"- {cit_title} [{doi_url}]: {cit_snippet}")
                    if len(citations) >= 2:
                        break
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
        Strict LLM academic gatekeeper called whenever a prompt does not match a recognized
        syllabus or STEM discipline keyword and no custom syllabus/notes were supplied.
        Rejects gibberish, fictional characters (e.g. 'William Afton'), bare celebrity/athlete names
        (e.g. 'Michael Jordan'), memes, and non-academic prompts so Scholar.AI never fabricates
        lessons or duplicates unrelated citations.
        """
        prompt = (
            "You are a strict university and school curriculum gatekeeper for Scholar.AI.\n"
            "Determine whether the user's input is a real, teachable academic, technical, or syllabus topic "
            "(such as STEM, computing, engineering, science, math, medicine, economics, history, law, or "
            "recognized school/university curricula like IGCSE/IB/AP/A-Level).\n"
            "STRICTLY REJECT (is_valid_topic: false):\n"
            "1. Bare celebrity, athlete, entertainer, or politician names without an academic subject (e.g., 'Michael Jordan', 'Taylor Swift').\n"
            "2. Fictional characters, video-game lore, anime/movie characters, or memes (e.g., 'William Afton', 'Freddy Fazbear', 'SpongeBob', 'Naruto').\n"
            "3. Gibberish, random words, casual greetings ('hello', 'test'), or nonsensical phrases.\n"
            "ACCEPT (is_valid_topic: true) real academic subjects, scientific concepts, engineering skills, "
            "or historical/academic topics framed for teaching (e.g., 'Newton's Laws of Motion', 'DIY Mechanics using recycle material', 'Mendelian Genetics').\n"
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
        target_complexity: Optional[str] = None,
        allow_low_sources: bool = False
    ) -> Dict[str, Any]:
        """
        Validates topic identifiability first so Scholar.AI never invents buzzwords or fake citations,
        retrieves syllabus-first / domain-matched curriculum resources, queries OpenAlex and CrossRef
        peer-reviewed papers, and synthesizes a source-grounded literature briefing.
        """
        has_custom_materials = bool((notes or "").strip())

        # Guard 1: Deterministic gibberish / keyboard-mash / non-academic prompt rejection (always active, even in mock mode)
        gibberish_reason = _is_obviously_gibberish_topic(topic)
        if gibberish_reason and not has_custom_materials:
            raise UnidentifiableTopicError(gibberish_reason)

        non_acad_reason = _is_obviously_non_academic_prompt(topic)
        if non_acad_reason and not has_custom_materials:
            raise UnidentifiableTopicError(non_acad_reason)

        acm_resource = get_curriculum_resource(
            topic, target_complexity=target_complexity, custom_outline=notes
        )
        authoritative_block = build_prompt_resource_block(
            topic, custom_outline=notes, target_complexity=target_complexity
        )
        base_citations: List[Citation] = deduplicate_citations(list(acm_resource["citations"]))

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

        # Guard 2: Whenever the prompt did NOT match an explicit syllabus or known STEM discipline framework
        # and no custom syllabus/notes were provided, verify it is a genuine academic topic BEFORE trusting
        # accidental OpenAlex/CrossRef surname hits (e.g., 'Michael Jordan' or 'William Afton').
        ku_val = str(acm_resource.get("ku_code") or "")
        matched_known_framework = (
            bool(acm_resource.get("specified_syllabus"))
            or (bool(ku_val) and not ku_val.startswith("STEM-CORE") and ku_val != "GEN-STEM-GENERAL")
        )
        if not has_custom_materials and not matched_known_framework:
            is_valid_topic, reject_reason = await self._verify_topic_identifiability_with_llm(topic)
            if not is_valid_topic:
                raise UnidentifiableTopicError(
                    f"'{topic}' does not look like a clear school or university subject. "
                    "Please enter a clearer topic or upload your own course notes."
                )

        # Step 1A: Fetch live peer-reviewed study papers, abstracts, citation counts & DOIs concurrently
        is_k12 = is_k12_or_pupil_level(topic, target_complexity, notes)
        (openalex_cits, openalex_papers_text), (crossref_cits, crossref_text) = await asyncio.gather(
            self._search_openalex_peer_reviewed_journals(topic, is_k12_or_beginner=is_k12),
            self._search_crossref_academic_literature(topic, is_k12_or_beginner=is_k12)
        )

        # Step 1B: Live-verify all discovered OpenAlex/CrossRef URLs concurrently & discard dead/broken links
        raw_external_cits = deduplicate_citations(openalex_cits + crossref_cits)
        verified_external_cits, discarded_invalid_count = await verify_citation_urls(raw_external_cits, timeout=3.0)

        # Step 1C: Insufficient Verified Sources Guard (prompts user to refine, upload syllabus, proceed, or cancel)
        if not has_custom_materials and not allow_low_sources:
            needs_confirmation = (
                (not matched_known_framework and len(verified_external_cits) < MIN_VERIFIED_EXTERNAL_SOURCES)
                or (len(verified_external_cits) == 0 and len(base_citations) < MIN_VERIFIED_EXTERNAL_SOURCES)
            )
            if needs_confirmation:
                count_found = len(verified_external_cits)
                if count_found == 0:
                    msg = f"No reliable sources were found for '{topic}'."
                elif count_found == 1:
                    msg = f"Only 1 reliable source was found for '{topic}'."
                else:
                    msg = f"Not enough reliable sources were found for '{topic}'."
                raise InsufficientSourcesError(
                    message=msg,
                    topic=topic,
                    verified_count=count_found,
                    minimum_required=MIN_VERIFIED_EXTERNAL_SOURCES,
                    discarded_invalid_count=discarded_invalid_count,
                    verified_titles=[c.title for c in verified_external_cits[:5]],
                )

        # Step 1D: Build briefing STRICTLY from live-verified, deduplicated citations (never pass broken URLs to Stage 2!)
        verified_papers_text = "\n\n".join(
            f"  [Verified Source {idx}] {c.title}\n    URL/DOI: {c.url}\n    Summary: {c.snippet}"
            for idx, c in enumerate(verified_external_cits, start=1)
        )
        ai_cits_raw, ai_brief, ai_label = await self._run_notebooklm_style_stage1_researcher(
            topic=topic,
            notes=notes,
            retrieved_papers_text=verified_papers_text
        )
        # Verify any AI-suggested references live too so no hallucinated or broken DOIs can enter the deck!
        ai_cits_filtered = [
            c for c in ai_cits_raw
            if not is_off_level_research_citation(c.title, c.snippet or "", topic, is_k12)
        ]
        ai_cits_verified, ai_discarded = await verify_citation_urls(ai_cits_filtered, timeout=2.5)
        discarded_invalid_count += ai_discarded

        discovered_citations = deduplicate_citations(verified_external_cits + ai_cits_verified)
        merged_citations: List[Citation] = deduplicate_citations(discovered_citations + base_citations)

        evidence_sections: List[str] = []
        if ai_brief:
            evidence_sections.append(
                f"[NOTEBOOKLM-STYLE SOURCE-GROUNDED LITERATURE SYNTHESIS ({ai_label})]:\n{ai_brief}"
            )
        if verified_papers_text:
            evidence_sections.append(
                f"[LIVE VERIFIED PEER-REVIEWED STUDY PAPERS & REACHABLE DOIS ({len(verified_external_cits)} verified, {discarded_invalid_count} broken removed)]:\n{verified_papers_text}"
            )

        sources_used = ["ACM/IEEE CS2023"]
        if verified_external_cits:
            sources_used.append(f"Verified OpenAlex/CrossRef DOIs ({len(verified_external_cits)})")
        if ai_brief or ai_cits_verified:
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
