"""Group weekly CityBytes into human-readable policy topic clusters."""

from __future__ import annotations

CLUSTERS = [
    {
        "key": "rules",
        "label": "Moratoriums & urgent rules",
        "topics": {"moratorium", "urgency"},
        "blurb": "Temporary pauses and fast-moving regulations",
    },
    {
        "key": "emergency",
        "label": "Emergency & resilience",
        "topics": {"emergency", "el nino", "water", "fire"},
        "blurb": "Emergency declarations, storm response and essential services",
    },
    {
        "key": "housing",
        "label": "Housing & development",
        "topics": {"housing", "accessory dwelling", "short term rental", "rent",
                   "mobile home", "development"},
        "blurb": "Housing rules, zoning and development standards",
    },
    {
        "key": "safety",
        "label": "Safety & surveillance",
        "topics": {"flock", "police", "safety", "bicycle", "drug"},
        "blurb": "Public safety, enforcement and surveillance policy",
    },
    {
        "key": "technology",
        "label": "Technology & commerce",
        "topics": {"data", "artificial intelligence", "cannabis", "alcohol",
                   "retail", "film"},
        "blurb": "New technology, business rules and commercial activity",
    },
    {
        "key": "other",
        "label": "Other public business",
        "topics": set(),
        "blurb": "Additional items moving through local government",
    },
]


def build_topic_groups(stories):
    """Assign each non-lead story to one topic cluster without duplication."""
    by_key = {
        cluster["key"]: {
            "key": cluster["key"],
            "label": cluster["label"],
            "blurb": cluster["blurb"],
            "stories": [],
        }
        for cluster in CLUSTERS
    }

    for story in stories[1:]:
        topics = {str(topic).lower() for topic in (story.get("topics") or [])}
        selected = next(
            (cluster for cluster in CLUSTERS
             if cluster["topics"] and topics & cluster["topics"]),
            CLUSTERS[-1],
        )
        by_key[selected["key"]]["stories"].append(story)

    order = {cluster["key"]: index for index, cluster in enumerate(CLUSTERS)}
    groups = [group for group in by_key.values() if group["stories"]]
    groups.sort(key=lambda group: (
        group["key"] == "other", -len(group["stories"]), order[group["key"]]
    ))
    return groups
