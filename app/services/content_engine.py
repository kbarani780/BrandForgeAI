"""
BrandForge AI — Strategy-Driven Content Engine (no AI call).

Writes platform-specific posts for automations directly from the saved brand strategy
(messaging pillars, taglines, UVP, differentiators, values, audience insights, opportunities).
Selection is deterministic and rotates with a running index, so consecutive runs never
repeat the same pillar/format/supporting fact combination until the whole cycle is used.
Free, offline and reproducible; AI-written copy remains available in Chat and "Improve".
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from app.database.models import BrandStrategy

HASHTAG_LIMITS = {"linkedin": 5, "instagram": 8, "facebook": 4}
_PLAYFUL = re.compile(r"playful|friendly|warm|casual|fun|energetic|bold|inspir|approachable", re.I)
_FORMAL = re.compile(r"formal|authoritative|professional|expert|serious|corporate", re.I)


def _s(value: Any) -> str:
    return re.sub(r"\s+", " ", str(value or "")).strip()


def _strip_end(text: str) -> str:
    return _s(text).rstrip(" .!?;:,-–—")


def _sentence(text: str) -> str:
    t = _strip_end(text)
    return f"{t}." if t else ""


def _lower_first(text: str) -> str:
    t = _s(text)
    if len(t) > 1 and t[0].isupper() and not t[1].isupper():
        return t[0].lower() + t[1:]
    return t


def _clip(text: str, limit: int) -> str:
    t = _s(text)
    if len(t) <= limit:
        return t
    return t[:limit].rsplit(" ", 1)[0].rstrip(",;:-") + "…"


def _label(text: str, max_words: int = 5) -> str:
    """Short label for a pillar/value: text before ':' / dash, else the first few words."""
    t = _strip_end(text)
    head = re.split(r"\s[-–—:]\s|:\s", t, maxsplit=1)[0]
    words = head.split()
    return " ".join(words[:max_words]) if words else t


def _list(value: Any) -> List[str]:
    if isinstance(value, str):
        value = [value]
    return [x for x in (_s(v) for v in (value or [])) if x]


@dataclass
class BrandKnowledge:
    brand: str
    industry: str
    audience: str
    tone: str
    mission: str
    uvp: str
    elevator: str
    taglines: List[str]
    pillars: List[str]
    differentiators: List[str]
    values: List[str]
    insights: List[str]
    opportunities: List[str]
    goals: List[str]
    colors: List[str] = field(default_factory=list)
    from_strategy: bool = False


def extract_brand_knowledge(strategy: Optional[BrandStrategy], automation: Any) -> BrandKnowledge:
    brand = _s(getattr(automation, "brand_name", "")) or (strategy.brand_name if strategy else "Our brand")
    audience = _s(getattr(automation, "target_audience", "")) or (strategy.target_audience if strategy else "our audience")
    report = (strategy.strategy_report if strategy is not None and isinstance(strategy.strategy_report, dict) else {}) or {}
    persona = report.get("brand_persona") if isinstance(report.get("brand_persona"), dict) else {}
    pos = report.get("positioning") if isinstance(report.get("positioning"), dict) else {}
    market = report.get("market_research") if isinstance(report.get("market_research"), dict) else {}

    tone = persona.get("tone_of_voice")
    tone_text = ", ".join(_list(tone)) if isinstance(tone, list) else _s(tone)
    tone_text = tone_text or _s(getattr(automation, "brand_voice", ""))

    pillars = _list(pos.get("messaging_pillars"))
    goals = _list(strategy.business_goals) if strategy is not None else []
    if not pillars:
        pillars = goals or ([_s(strategy.product_or_service)] if strategy is not None else [])
    colors = _list(report.get("brand_colors") or persona.get("brand_colors"))

    return BrandKnowledge(
        brand=brand,
        industry=_s(strategy.industry) if strategy is not None else "",
        audience=audience,
        tone=tone_text,
        mission=_s(persona.get("mission")),
        uvp=_s(pos.get("unique_value_proposition")),
        elevator=_s(pos.get("elevator_pitch")),
        taglines=_list(pos.get("taglines")),
        pillars=pillars,
        differentiators=_list(pos.get("key_differentiators")),
        values=_list(persona.get("core_values")),
        insights=_list(market.get("target_audience_insights")),
        opportunities=_list(market.get("market_opportunities")),
        goals=goals,
        colors=colors,
        from_strategy=bool(pillars and (pos or persona)),
    )


def _pick(items: Sequence[str], index: int, step: int = 1, fallback: str = "") -> str:
    if not items:
        return fallback
    return items[(index * step) % len(items)]


@dataclass
class Ctx:
    k: BrandKnowledge
    i: int  # rotation index
    platform: str
    pillar_full: str
    pillar: str
    diff: str
    value: str
    insight: str
    opp: str
    tag: str
    uvp: str
    mission: str
    emoji: bool

    def e(self, symbol: str) -> str:
        return f"{symbol} " if self.emoji else ""


QUESTIONS = {
    "linkedin": [
        "What is the first thing you would change in your own approach?",
        "Where does your team stand on this today?",
        "How are you handling this in your business?",
        "What has worked best for you? Share it below.",
        "Agree or disagree? Tell us why.",
        "Which part of this matters most to you right now?",
    ],
    "instagram": [
        "Which one are you starting with? Tell us below.",
        "Save this for later and share it with someone who needs it.",
        "Double tap if this sounds like you.",
        "Send this to a friend who would love it.",
        "Which one would you add? Comment below.",
        "Follow along for more.",
    ],
    "facebook": [
        "Tell us in the comments — we read every one.",
        "What is your experience? Share it with the community.",
        "Know someone who needs to see this? Tag them.",
        "Join the conversation below.",
        "What would you like us to cover next?",
        "Drop your thoughts below.",
    ],
}


def _li_insight(c: Ctx) -> Tuple[str, str, str]:
    body = (
        f"{_sentence(c.insight) or _sentence(c.k.audience)}\n\n"
        f"That is why {c.k.brand} builds around {c.pillar}: {_sentence(c.pillar_full)}\n\n"
        f"One way it shows up: {_sentence(c.diff)}"
    )
    return c.pillar, body, ""


def _li_values(c: Ctx) -> Tuple[str, str, str]:
    lead = _sentence(c.mission or c.uvp or c.pillar_full)
    body = (
        f"{c.k.brand} runs on a simple idea. {lead}\n\n"
        f"Value in focus: {_label(c.value, 6)}.\n"
        f"Why it matters to {c.k.audience}: {_sentence(c.insight or c.pillar_full)}"
    )
    return f"What {_label(c.value, 4)} means at {c.k.brand}", body, ""


def _li_different(c: Ctx) -> Tuple[str, str, str]:
    body = f"{_sentence(c.diff)}\n\n{_sentence(c.uvp) if c.uvp else _sentence(c.pillar_full)}\n\nBuilt for {c.k.audience}."
    return f"What makes {c.k.brand} different", body, ""


def _li_opportunity(c: Ctx) -> Tuple[str, str, str]:
    body = (
        f"{_sentence(c.opp or c.insight)}\n\n"
        f"Our answer: {c.tag}\n\n"
        f"Focus area — {c.pillar}: {_sentence(c.pillar_full)}"
    )
    return "Where the opportunity is", body, ""


def _ig_list(c: Ctx) -> Tuple[str, str, str]:
    bullets = [c.pillar, _label(c.value, 6), _clip(_strip_end(c.diff), 80)]
    body = (
        f"{c.e('✨')}3 things {c.k.brand} stands for:\n\n"
        + "\n".join(f"{c.e('👉') or '- '}{b}" for b in bullets)
        + f"\n\nBuilt for {c.k.audience}."
    )
    return f"3 things {c.k.brand} stands for", body, ""


def _ig_tagline(c: Ctx) -> Tuple[str, str, str]:
    body = f"{c.e('💡')}{c.tag}\n\n{c.pillar}: {_sentence(_clip(c.pillar_full, 160))}"
    return c.tag, body, ""


def _ig_audience(c: Ctx) -> Tuple[str, str, str]:
    body = f"{c.e('👋')}Calling {c.k.audience}.\n\n{_sentence(_clip(c.insight or c.pillar_full, 170))}\n\nThat is exactly why we focus on {c.pillar}."
    return f"For {_clip(c.k.audience, 50)}", body, ""


def _ig_tip(c: Ctx) -> Tuple[str, str, str]:
    body = f"{c.e('📌')}Quick take on {c.pillar}:\n\n{_sentence(_clip(c.pillar_full, 170))}\n\n{c.e('✅')}{_sentence(_clip(c.diff, 140))}"
    return f"Quick take: {c.pillar}", body, ""


def _fb_community(c: Ctx) -> Tuple[str, str, str]:
    body = (
        f"{c.e('👋')}Hello everyone!\n\n"
        f"At {c.k.brand}, we think a lot about {c.pillar}. {_sentence(_clip(c.insight or c.pillar_full, 170))}"
    )
    return f"{c.k.brand} community check-in", body, ""


def _fb_story(c: Ctx) -> Tuple[str, str, str]:
    body = f"{c.e('💬')}Why we do what we do.\n\n{_sentence(c.mission or c.uvp or c.pillar_full)}\n\nValue we hold close: {_label(c.value, 6)}."
    return f"Why {c.k.brand} does what it does", body, ""


def _fb_tip(c: Ctx) -> Tuple[str, str, str]:
    body = f"{c.e('💡')}Tip for {c.k.audience}:\n\n{_sentence(_clip(c.pillar_full, 170))}\n\n{_sentence(_clip(c.diff, 150))}"
    return f"A tip on {c.pillar}", body, ""


def _fb_update(c: Ctx) -> Tuple[str, str, str]:
    body = f"{c.e('📣')}{c.tag}\n\n{_sentence(c.uvp or c.k.elevator or c.pillar_full)}"
    return c.tag, body, ""

FORMATS: Dict[str, List[Tuple[str, Callable[[Ctx], Tuple[str, str, str]]]]] = {
    "linkedin": [("insight", _li_insight), ("values", _li_values), ("differentiator", _li_different), ("opportunity", _li_opportunity)],
    "instagram": [("list", _ig_list), ("tagline", _ig_tagline), ("audience", _ig_audience), ("tip", _ig_tip)],
    "facebook": [("community", _fb_community), ("story", _fb_story), ("tip", _fb_tip), ("update", _fb_update)],
}


def _hashtags(k: BrandKnowledge, platform: str, preferences: Sequence[str], pillar: str) -> List[str]:
    def tag(text: str) -> str:
        words = re.findall(r"[A-Za-z0-9]+", text)
        return "#" + "".join(w[:1].upper() + w[1:] for w in words[:3]) if words else ""

    candidates = list(preferences or []) + [tag(k.brand), tag(k.industry), tag(pillar)]
    seen, out = set(), []
    for raw in candidates:
        t = _s(raw)
        if not t:
            continue
        if not t.startswith("#"):
            t = tag(t)
        key = t.lower()
        if len(t) > 1 and key not in seen:
            seen.add(key)
            out.append(t)
    return out[: HASHTAG_LIMITS.get(platform, 5)]


def build_post(
    k: BrandKnowledge,
    *,
    platform: str,
    index: int,
    preferences: Sequence[str],
    scheduled_at: Optional[datetime],
) -> Dict[str, Any]:
    """Build one post for rotation ``index`` (monotonically increasing per automation + platform)."""
    platform = platform if platform in FORMATS else "linkedin"
    formats = FORMATS[platform]
    fmt_name, fmt_fn = formats[index % len(formats)]
    pillar_full = _pick(k.pillars, index, fallback=k.uvp or k.brand)
    # Advance supporting facts at a different pace than pillars so combinations keep changing.
    cycle = index // max(1, len(formats))
    tone = k.tone or ""
    emoji = platform != "linkedin" and not (_FORMAL.search(tone) and not _PLAYFUL.search(tone))
    c = Ctx(
        k=k,
        i=index,
        platform=platform,
        pillar_full=pillar_full,
        pillar=_label(pillar_full),
        diff=_pick(k.differentiators, index + cycle, fallback=k.uvp or pillar_full),
        value=_pick(k.values, index + 2 * cycle, fallback=_label(pillar_full)),
        insight=_pick(k.insights, index + cycle, 3, fallback=""),
        opp=_pick(k.opportunities, index + cycle, 2, fallback=""),
        tag=_strip_end(_pick(k.taglines, index + cycle, fallback=k.brand)),
        uvp=k.uvp,
        mission=k.mission,
        emoji=emoji,
    )
    headline, body, _ = fmt_fn(c)
    cta = _pick(QUESTIONS[platform], index + cycle)
    content = f"{body}\n\n{cta}"
    hashtags = _hashtags(k, platform, preferences, c.pillar)
    return {
        "platform": platform,
        "headline": _clip(headline, 120),
        "content": content.strip(),
        "hashtags": hashtags,
        "call_to_action": cta,
        "media_urls": [],
        "scheduled_time": scheduled_at,
        "engine": {"format": fmt_name, "pillar": c.pillar, "index": index},
        "card": {
            "headline": _clip(headline, 90),
            "kicker": _clip(c.pillar, 30),
            "tagline": _clip(_strip_end(c.tag if fmt_name not in ("tagline", "update") else c.pillar_full), 100),
        },
    }


def weekly_plan(k: BrandKnowledge, platforms: Sequence[str], start_index: int, days: int = 7) -> List[Dict[str, Any]]:
    """Seven-day plan: which pillar and format goes out on which day per platform."""
    names = ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"]
    plan: List[Dict[str, Any]] = []
    for d in range(days):
        row: Dict[str, Any] = {"day": names[d % 7], "items": []}
        for p in platforms:
            p = p if p in FORMATS else "linkedin"
            idx = start_index + d
            row["items"].append(
                {
                    "platform": p,
                    "format": FORMATS[p][idx % len(FORMATS[p])][0],
                    "pillar": _label(_pick(k.pillars, idx, fallback=k.brand)),
                }
            )
        plan.append(row)
    return plan
