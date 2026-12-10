import math
import re
from collections import Counter


TOKEN_PATTERN = re.compile(r"[a-z0-9']+")


def retrieve_memories(memories: list[dict], query: str, limit: int = 5) -> list[dict]:
    if not memories or limit <= 0:
        return []
    documents = [TOKEN_PATTERN.findall(item["event_text"].lower()) for item in memories]
    query_terms = TOKEN_PATTERN.findall(query.lower())
    document_frequency = Counter(
        term for terms in documents for term in set(terms)
    )
    total_documents = len(documents)

    def vectorize(terms):
        counts = Counter(terms)
        vector = {}
        for term, count in counts.items():
            inverse_frequency = math.log(
                (total_documents + 1) / (document_frequency[term] + 1)
            ) + 1
            vector[term] = (1 + math.log(count)) * inverse_frequency
        return vector

    query_vector = vectorize(query_terms)
    query_norm = math.sqrt(sum(weight * weight for weight in query_vector.values()))
    ranked = []
    for item, terms in zip(memories, documents):
        vector = vectorize(terms)
        norm = math.sqrt(sum(weight * weight for weight in vector.values()))
        similarity = (
            sum(weight * query_vector.get(term, 0) for term, weight in vector.items())
            / (norm * query_norm)
            if norm and query_norm
            else 0
        )
        importance = float(item.get("importance", 0.5))
        ranked.append((similarity * 0.7 + importance * 0.3, item))
    ranked.sort(key=lambda result: result[0], reverse=True)
    return [item for _, item in ranked[:limit]]
