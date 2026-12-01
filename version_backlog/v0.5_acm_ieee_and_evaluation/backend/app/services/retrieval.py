import httpx
import logging
from typing import List, Dict, Any
from app.core.config import settings
from app.core.acm_ieee_resources import get_curriculum_resource, build_prompt_resource_block
from app.schemas.curriculum import Citation

logger = logging.getLogger(__name__)


class RetrievalService:
    """
    Domain Context & Authoritative Resource Retrieval Service (v0.5).
    Combines:
    1. Recognized ACM/IEEE-CS/AAAI CS2023 Curriculum Knowledge Units & Official Course Outlines.
    2. Real-time Perplexity API search (when PERPLEXITY_API_KEY is configured).
    """
    def __init__(self):
        self.api_key = settings.PERPLEXITY_API_KEY
        self.model = settings.PERPLEXITY_MODEL
        self.use_mock = settings.USE_MOCK_AI or not self.api_key

    async def retrieve_domain_context(self, topic: str, notes: str = "") -> Dict[str, Any]:
        """
        Retrieves authoritative ACM/IEEE CS2023 course outline resources and merges
        live Perplexity domain retrieval if configured.
        """
        acm_resource = get_curriculum_resource(topic)
        authoritative_block = build_prompt_resource_block(topic, custom_outline=notes)
        base_citations: List[Citation] = list(acm_resource["citations"])

        if self.use_mock:
            return {
                "raw_context": authoritative_block,
                "citations": base_citations,
                "ku_code": acm_resource["ku_code"],
                "expected_keywords": acm_resource["expected_syllabus_keywords"]
            }

        url = "https://api.perplexity.ai/chat/completions"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json"
        }

        system_prompt = (
            "You are a technical research engine compiling high-density domain context for an ACM/IEEE CS2023 "
            "computing curriculum. Isolate foundational definitions, verified industry standards, empirical references, "
            "and citations. Do not output conversational greetings."
        )
        user_query = (
            f"Provide rigorous technical context, key computational pillars, and real-world citations for: {topic}.\n"
            f"Course Outline Context:\n{authoritative_block}"
        )

        payload = {
            "model": self.model,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_query}
            ],
            "temperature": 0.2
        }

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.post(url, headers=headers, json=payload)
                response.raise_for_status()
                data = response.json()
                content = data["choices"][0]["message"]["content"]
                citations_raw = data.get("citations", [])

                live_citations = [
                    Citation(
                        title=f"Perplexity Verified Reference {i+1}",
                        url=c if isinstance(c, str) else None,
                        snippet="Verified external technical reference"
                    )
                    for i, c in enumerate(citations_raw)
                ]
                return {
                    "raw_context": f"{authoritative_block}\n\n[LIVE RETRIEVED DOMAIN EVIDENCE]:\n{content}",
                    "citations": base_citations + live_citations,
                    "ku_code": acm_resource["ku_code"],
                    "expected_keywords": acm_resource["expected_syllabus_keywords"]
                }
        except Exception as e:
            logger.warning(f"Perplexity API request failed ({e}), using ACM/IEEE CS2023 authoritative resource bank.")
            return {
                "raw_context": authoritative_block,
                "citations": base_citations,
                "ku_code": acm_resource["ku_code"],
                "expected_keywords": acm_resource["expected_syllabus_keywords"]
            }
