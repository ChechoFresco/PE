"""Read-only related-item search for any PolicyEdge agenda detail page."""

from __future__ import annotations

import math
import re

from bson import ObjectId

from story_topics import CLUSTERS

GENERIC_TOPICS = {
    "amendment", "ordinance", "permit", "public hearing", "resolution",
    "presentation", "notice", "proclamation", "recognition", "study",
    "purchase", "lease", "program", "tax",
}
STOP_WORDS = {
    "about", "adopt", "adopted", "adopting", "after", "again", "against",
    "agenda", "also", "among", "and", "another", "approve", "approved",
    "approving", "are", "authorize", "authorizing", "before", "being",
    "between", "city", "consent", "council", "could", "county", "department",
    "document", "documents", "from", "have", "into", "item", "manager",
    "mayor", "meeting", "members", "more", "ordinance", "other", "pdf",
    "public", "recommend", "recommendation", "recommended", "recommending",
    "recommends", "report", "reports", "resolution", "shall", "staff", "that",
    "their", "there", "these", "this", "those", "through", "under", "upon",
    "will", "with", "works", "would",
}
REFERENCE_RE = re.compile(
    r"\b(ordinance|resolution|agreement|contract|project|case|rfp|rfq|cip)"
    r"\s*(?:no\.?\s*)?([a-z0-9]{1,10}(?:[./-][a-z0-9]{1,10})+|[a-z]?\d{2,8})\b",
    re.IGNORECASE,
)


def normalize(text):
    text = str(text or "").replace("\\n", " ")
    return " ".join(re.sub(r"[^a-z0-9]+", " ", text.lower()).split())


def item_title(item):
    text = (item.get("Description") or "").replace("\\n", "\n").strip()
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    title = lines[0] if lines else "(untitled item)"
    return re.sub(r"^(?:\(?\d+[.)]?(?:[A-Za-z]\.?)?|[A-Za-z][.)])\s+", "", title)[:180]


def find_recent_grade3_items(collection, city, exclude_item_id=None, limit=3):
    """Return the most recent grade-3 agenda items for one city."""
    query = {
        "City": city,
        "newsworthiness": 3,
        "Description": {"$nin": ["", None]},
    }
    if exclude_item_id:
        query["_id"] = {"$ne": ObjectId(exclude_item_id)}

    return [
        {
            "id": str(agenda.get("_id", "")),
            "date": agenda.get("Date", ""),
            "item_num": agenda.get("Num", ""),
            "meeting_type": agenda.get("MeetingType", ""),
            "title": item_title(agenda),
        }
        for agenda in collection.find(query).sort("Date", -1).limit(limit)
    ]


def _tokens(text):
    words = normalize(text).split()
    return {word for word in words if len(word) > 3 and word not in STOP_WORDS}


def _references(text):
    return {
        f"{kind.lower()}:{value.lower()}"
        for kind, value in REFERENCE_RE.findall(text or "")
    }


def _topic_terms(item, story=None):
    """Return meaningful curated or configured policy topics for an item."""
    text = item.get("Description") or ""
    normalized = f" {normalize(text)} "
    terms = []
    seen = set()

    for topic in (story or {}).get("topics", []):
        topic = str(topic).strip().lower()
        if topic and topic not in GENERIC_TOPICS and topic not in seen:
            seen.add(topic)
            terms.append(topic)

    for cluster in CLUSTERS:
        for topic in cluster["topics"]:
            if f" {normalize(topic)} " in normalized and topic not in seen:
                seen.add(topic)
                terms.append(topic)
    return terms[:14]


def search_terms(item, story=None):
    """Build topic phrases plus a small lexical fallback for any agenda item."""
    terms = _topic_terms(item, story)
    if not terms:
        words = _tokens(item.get("Description") or "")
        for word in sorted(words, key=lambda value: (-len(value), value))[:8]:
            terms.append(word)
    return terms[:14]


def _query(collection, item, terms, *, same_city):
    if not terms:
        return []
    query = {
        "Date": {"$lt": item.get("Date")},
        "_id": {"$ne": item.get("_id")},
        "Description": {"$nin": ["", None]},
        "$or": [
            {"Description": {"$regex": re.escape(term), "$options": "i"}}
            for term in terms
        ],
    }
    if item.get("County"):
        query["County"] = item.get("County")
    if same_city:
        query["City"] = item.get("City")
    elif item.get("City"):
        query["City"] = {"$ne": item.get("City")}
    return list(collection.find(query).sort("Date", -1).limit(160))


def _rank(item, candidates, terms, topic_terms, limit):
    current_text = item.get("Description") or ""
    current_tokens = _tokens(current_text)
    current_refs = _references(current_text)
    found = []
    for candidate in candidates:
        candidate_text = candidate.get("Description") or ""
        candidate_normalized = f" {normalize(candidate_text)} "
        shared_topics = [
            term for term in topic_terms
            if f" {normalize(term)} " in candidate_normalized
        ]
        shared_refs = sorted(current_refs & _references(candidate_text))
        candidate_tokens = _tokens(candidate_text)
        overlap = (
            len(current_tokens & candidate_tokens) / math.sqrt(
                max(1, len(current_tokens)) * max(1, len(candidate_tokens))
            )
        )
        if not shared_refs and not shared_topics and overlap < 0.18:
            continue
        if shared_refs or overlap >= 0.42:
            relation = "likely follow-up"
        elif shared_topics:
            relation = "related topic"
        else:
            relation = "possible text match"
        found.append({
            "prior_id": str(candidate.get("_id", "")),
            "prior_date": candidate.get("Date", ""),
            "prior_item_num": candidate.get("Num", ""),
            "prior_title": item_title(candidate),
            "prior_city": candidate.get("City", ""),
            "relation": relation,
            "shared_topics": shared_topics[:6],
            "shared_references": shared_refs[:4],
            "text_similarity": round(overlap, 3),
            "_rank": 2 if relation == "likely follow-up" else 1 if relation == "related topic" else 0,
        })
    found.sort(key=lambda result: (
        -result["_rank"], -result["text_similarity"],
        -int(result["prior_date"] or 0),
    ))
    for result in found:
        result.pop("_rank", None)
    return found[:limit]


def find_previous_items(collection, item, story=None, limit=4):
    """Return same-city and same-county prior matches, with curated history first."""
    topic_terms = _topic_terms(item, story)
    terms = search_terms(item, story)
    city_candidates = _query(collection, item, terms, same_city=True)
    county_candidates = _query(collection, item, terms, same_city=False)

    city_related = []
    seen = set()
    for prior in (story or {}).get("history", []):
        prior_id = str(prior.get("prior_id", ""))
        if prior_id and prior_id not in seen:
            city_related.append(dict(prior))
            seen.add(prior_id)
    for candidate in _rank(item, city_candidates, terms, topic_terms, limit):
        if candidate["prior_id"] not in seen:
            city_related.append(candidate)
            seen.add(candidate["prior_id"])
    city_related = city_related[:limit]

    county_related = [
        candidate
        for candidate in _rank(
            item, county_candidates, terms, topic_terms, limit
        )
        if candidate["prior_id"] not in seen
    ][:limit]
    return city_related, county_related
