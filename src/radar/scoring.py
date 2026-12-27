"""Horizon-style deterministic rubric scorer, deduplicator, and per-niche quota balancer."""

from __future__ import annotations

import math
import os
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol

from radar.config import RadarConfig
from radar.db import canonicalize_url
from radar.models import NICHES, PROFILES, RawSignal, ScoredSignal

_WORD_RE = re.compile(r"[a-z0-9][a-z0-9._+-]*")
_STOPWORDS = {
    "the", "and", "for", "with", "from", "that", "this", "into", "your",
    "have", "will", "about", "what", "when", "where", "how", "why", "are",
    "was", "were", "show", "ask", "hn", "new", "using", "based", "over",
}

_POLICY_CUES = (
    "refus", "guardrail", "policy", "trust", "ban", "censor", "recall",
    "privacy", "terms", "lawsuit", "copyright", "alignment", "safety",
    "silent", "deleted", "flagged", "where did you move", "move to from",
    "pricing", "lock-in", "account", "suspend", "restrict",
    "stopping my", "quitting", "out of control",
)
_SECURITY_ADVISORY_CUES = (
    "cve-", "advisory", "hcsec", "nsa", "breach", "zero-day", "incident",
    "disclosure", "security update", "post-quantum", "pqc", "openssh",
    "hashicorp", "ci system", "supply chain", "exploit", "malware",
    "rce", "xss", "sandbox escape",
)
_SECURITY_TOOL_CUES = (
    "artex", "bughunter", "pentest", "penetration testing",
    "vulnerability scanner", "security scanner",
)
_SECURITY_CUES = (
    *_SECURITY_ADVISORY_CUES,
    *_SECURITY_TOOL_CUES,
    "vulnerability", "cryptograph", "tls", "pki",
)
_RESEARCH_CUES = (
    "benchmark", "paper", "arxiv", "dataset", "ablation", "evaluation",
    "eval", "sentiment", "tracking hn sentiment", "survey", "theoretical",
    "study", "empirical", "training", "scaling law", "playground", "bench",
)
_NOVELTY_CUES = (
    "v1", "v2", "v3", "v4", "v5", "release", "launch", "introducing",
    "announcing", "show hn", "goodbye", "transition", "advisory", "breakthrough",
    "open-weight", "open weight", "bench", "new", "2026",
)
_TECH_DEPTH_CUES = (
    "rust", "go", "c++", "cuda", "metal", "sqlite", "fts5", "sandbox",
    "kernel", "ebpf", "moe", "quant", "gguf", "mlx", "vllm", "llama.cpp",
    "ml-dsa", "ecdsa", "compiler", "runtime", "architecture", "benchmark",
    "self-hosted", "local", "inference", "protocol", "latency", "memory",
)


@dataclass(slots=True)
class SignalClassification:
    """Output of a deterministic or LLM classifier for a single RawSignal."""

    niche: str
    profile: str
    niche_fit_score: float
    fact: str | None = None
    takeaway: str | None = None


class ClassifierProtocol(Protocol):
    """Pluggable classifier interface (deterministic default or optional LLM batch)."""

    def classify_batch(
        self,
        items: list[RawSignal],
        config: RadarConfig,
    ) -> list[SignalClassification]: ...


def validate_profile(profile: str) -> str:
    """Strictly enforce the 4 documented Horizon Processing Profiles."""
    if profile not in PROFILES:
        raise ValueError(f"Invalid Horizon profile {profile!r}; must be one of {PROFILES}")
    return profile


def _keyword_hits(text: str, keywords: list[str]) -> list[str]:
    low = text.lower()
    matched: list[str] = []
    for kw in keywords:
        k = kw.lower().strip()
        if not k:
            continue
        if len(k) <= 3 and k.isalnum():
            if re.search(rf"\b{re.escape(k)}\b", low):
                matched.append(kw)
        elif k in low:
            matched.append(kw)
    return matched


def _infer_profile(item: RawSignal, niche: str, combined_low: str) -> str:
    origin = str(item.extra.get("origin") or "")
    has_policy = any(c in combined_low for c in _POLICY_CUES)
    has_advisory = any(c in combined_low for c in _SECURITY_ADVISORY_CUES)
    has_sec_tool = any(c in combined_low for c in _SECURITY_TOOL_CUES)
    has_research = any(c in combined_low for c in _RESEARCH_CUES)

    if origin == "hf_papers":
        return "Research"
    if has_policy and not (niche == "security" and has_advisory):
        return "Policy & Trust"
    if niche == "security":
        if has_research and not has_advisory:
            return "Research"
        if has_advisory:
            return "Security Advisory"
        if origin == "github_trending" or has_sec_tool:
            return "Engine / OSS"
        return "Security Advisory"
    if has_research and origin != "github_trending":
        return "Research"
    if has_advisory:
        return "Security Advisory"
    return "Engine / OSS"


def _format_date_label(published_at: str, source: str) -> str:
    if len(published_at) >= 10 and published_at[4] == "-" and published_at[7] == "-":
        yyyy, mm, dd = published_at[:4], published_at[5:7], published_at[8:10]
        if "GitHub Trending" in source:
            return f"T{int(mm)}/{yyyy} (Trending)"
        return f"{dd}/{mm}/{yyyy}"
    return published_at or "Gần đây"


_DOUBLE_PUNCT_RE = re.compile(r"([\u2026\u3002\uff01\uff1f])\.+")


def _truncate_clean(text: str, max_len: int) -> str:
    cleaned = _DOUBLE_PUNCT_RE.sub(r"\1", " ".join(text.split()).strip())
    if len(cleaned) <= max_len:
        return cleaned
    cut = cleaned[: max_len - 1].rsplit(" ", 1)[0].rstrip(".,;:- \u2026。，；：！？")
    if not cut:
        cut = cleaned[: max_len - 1].rstrip(".,;:- \u2026。，；：！？")
    return f"{cut}\u2026" if cut else cleaned[:max_len]


def _finish_snippet(text: str, max_len: int) -> str:
    truncated = _DOUBLE_PUNCT_RE.sub(r"\1", _truncate_clean(text, max_len).rstrip())
    if not truncated:
        return ""
    if truncated.endswith(("\u2026", ".", "!", "?", "。", "！", "？")):
        return truncated
    return f"{truncated}."


def _build_fact_and_takeaway(
    item: RawSignal,
    niche: str,
    profile: str,
) -> tuple[str, str]:
    origin = str(item.extra.get("origin") or "")

    # 1. Fact (strictly sourced from verified upstream fields)
    if origin == "github_trending":
        repo = str(item.extra.get("repo") or item.title.split("—")[0].strip())
        lang = str(item.extra.get("language") or "").strip()
        total_stars = int(item.extra.get("total_stars") or 0)
        forks = int(item.extra.get("forks") or 0)
        desc = item.summary.strip()
        meta_bits = [item.metric_text]
        if total_stars > 0:
            meta_bits.append(f"{total_stars:,}★ tổng")
        if forks > 0:
            meta_bits.append(f"{forks:,} forks")
        if lang:
            meta_bits.append(lang)
        desc_part = f" — {_finish_snippet(desc, 180)}" if desc else "."
        fact = f"Repo {repo} ghi nhận {', '.join(meta_bits)} trên {item.source}{desc_part}"
    elif origin == "hf_papers":
        desc = item.summary.strip()
        snippet = f" Tóm tắt: {_finish_snippet(desc, 185)}" if desc else ""
        fact = f"Paper đạt {item.metric_text} trên {item.source} (công bố {item.published_at or 'gần đây'}).{snippet}"
    else:
        desc = item.summary.strip()
        snippet = f" Nội dung trích: {_finish_snippet(desc, 160)}" if desc else ""
        fact = f"Ghi nhận {item.metric_text} trên {item.source} ngày {_format_date_label(item.published_at, item.source)}.{snippet}"

    # 2. Takeaway (clearly separated inference / recommendation)
    takeaway_map = {
        ("agents", "Policy & Trust"): (
            "Áp lực chính sách/guardrail đang thúc đẩy nhu cầu kiến trúc đa-harness để dễ chuyển đổi provider khi workflow bị gián đoạn."
        ),
        ("agents", "Engine / OSS"): (
            "Đáng theo dõi hoặc thử nghiệm trên repo nhỏ để kiểm chứng độ ổn định, chi phí token và tốc độ vòng lặp agent."
        ),
        ("agents", "Research"): (
            "Nên đối chiếu phương pháp đo lường trong bài để làm eval chuẩn trước khi điều chỉnh harness agent hiện có."
        ),
        ("agents", "Security Advisory"): (
            "Cần rà soát lại sandbox, quyền truy cập file và secret khi chạy coding agent tự động trên máy dev hoặc CI."
        ),
        ("local", "Engine / OSS"): (
            "Tín hiệu rõ cho stack inference tự chủ — nên benchmark throughput, RAM/VRAM và độ chính xác tool-use trên phần cứng thực tế."
        ),
        ("local", "Research"): (
            "Kỹ thuật tối ưu/đánh giá này có thể giúp giảm chi phí suy luận local mà vẫn giữ chất lượng đầu ra."
        ),
        ("local", "Policy & Trust"): (
            "Cần kiểm tra giấy phép weights và điều kiện thương mại trước khi đưa model mở vào pipeline dài hạn."
        ),
        ("local", "Security Advisory"): (
            "Nên kiểm tra lại bề mặt bảo mật khi mở cổng API inference local hoặc chạy weights từ nguồn bên thứ ba."
        ),
        ("labs", "Policy & Trust"): (
            "Tách biệt phản ứng về chính sách/niềm tin hãng với hiệu năng model thực tế; nên thêm kiểm thử tự động để phát hiện refusal hoặc cắt dữ liệu."
        ),
        ("labs", "Research"): (
            "Hữu ích làm mốc đối chiếu độc lập cho năng lực model và độ bền sentiment sau giai đoạn hype ra mắt."
        ),
        ("labs", "Engine / OSS"): (
            "Theo dõi phản hồi cộng đồng trong 2–4 tuần tiếp theo để kiểm chứng mức ổn định trước khi chuyển tải chính."
        ),
        ("labs", "Security Advisory"): (
            "Cần cập nhật kiểm soát an toàn và kiểm chứng output khi tích hợp API model vào tác vụ nhạy cảm."
        ),
        ("security", "Security Advisory"): (
            "Ưu tiên rà soát ảnh hưởng trực tiếp tới hạ tầng CI/CD, khóa mã hóa và chuỗi cung ứng thay vì chờ sự cố lan rộng."
        ),
        ("security", "Engine / OSS"): (
            "Công cụ OSS đang tăng tốc mạnh — phù hợp đánh giá trong môi trường cô lập trước khi tích hợp vào quy trình DevSecOps."
        ),
        ("security", "Research"): (
            "Tín hiệu học thuật xác thực hướng tự động hóa kiểm thử bảo mật ở quy mô repository thay vì snippet đơn lẻ."
        ),
        ("security", "Policy & Trust"): (
            "Đáng theo dõi tác động tuân thủ và quản trị rủi ro hạ tầng trong kế hoạch vận hành quý tới."
        ),
    }
    takeaway = takeaway_map.get(
        (niche, profile),
        "Nên lưu vào danh sách theo dõi và kiểm chứng trên môi trường thử nghiệm trước khi áp dụng rộng rãi.",
    )
    return fact, takeaway


class DeterministicClassifier:
    """Zero-dependency rule-based classifier used by default with no API keys."""

    def classify_batch(
        self,
        items: list[RawSignal],
        config: RadarConfig,
    ) -> list[SignalClassification]:
        results: list[SignalClassification] = []
        for item in items:
            title_low = item.title.lower()
            body_low = f"{item.summary} {item.source} {item.extra.get('repo', '')} {item.extra.get('language', '')}".lower()
            combined_low = f"{title_low} {body_low}"

            scores: dict[str, float] = {}
            for niche in NICHES:
                kws = list(config.niches[niche].get("keywords", []))
                title_hits = _keyword_hits(title_low, kws)
                body_hits = _keyword_hits(body_low, kws)
                raw_score = len(title_hits) * 2.5 + len(body_hits) * 1.1
                if item.niche_hint == niche:
                    raw_score += 4.0
                # Light tie-breakers for source affinity
                if niche == "labs" and item.extra.get("origin") == "hf_papers":
                    raw_score += 0.6
                if niche == "security" and any(c in combined_low for c in _SECURITY_CUES):
                    raw_score += 2.2
                scores[niche] = raw_score

            best_niche = max(NICHES, key=lambda n: (scores[n], -NICHES.index(n)))
            best_raw = scores[best_niche]

            # Map raw keyword match strength to 0..10 niche_fit score
            if best_raw <= 0:
                niche_fit = 3.0
            else:
                niche_fit = min(10.0, 5.2 + min(4.8, best_raw * 0.9))

            profile = validate_profile(_infer_profile(item, best_niche, combined_low))
            fact, takeaway = _build_fact_and_takeaway(item, best_niche, profile)

            results.append(
                SignalClassification(
                    niche=best_niche,
                    profile=profile,
                    niche_fit_score=round(niche_fit, 2),
                    fact=fact,
                    takeaway=takeaway,
                )
            )
        return results


def build_classifier(config: RadarConfig) -> ClassifierProtocol:
    """Return configured classifier (defaults to DeterministicClassifier without API keys)."""
    llm_cfg = config.llm_classifier
    if llm_cfg.get("enabled"):
        api_key_env = str(llm_cfg.get("api_key_env") or "RADAR_LLM_API_KEY")
        if os.environ.get(api_key_env):
            # Hook point: an optional LLM batch classifier can be wired here when enabled.
            # Falls back safely to DeterministicClassifier if no custom LLM backend is configured.
            return DeterministicClassifier()
    return DeterministicClassifier()


def _velocity_score(item: RawSignal) -> float:
    origin = str(item.extra.get("origin") or "")
    val = max(0.0, float(item.metric_value))
    if origin == "github_trending":
        # 500 stars -> ~5.5, 5,000 -> ~8.2, 30,000 -> 10.0
        return min(10.0, max(2.5, math.log10(val + 10.0) * 2.25))
    if origin == "hf_papers":
        # 15 upvotes -> ~5.6, 80 -> ~8.2, 200+ -> 9.8
        return min(10.0, max(3.0, math.log10(val + 5.0) * 4.2))
    # Default HN points + comments boost
    comments = max(0, int(item.extra.get("num_comments") or 0))
    effective = val + comments * 0.35
    # 120 -> ~5.9, 500 -> ~7.6, 1500 -> ~9.0, 3000+ -> 10.0
    return min(10.0, max(2.5, math.log10(effective + 10.0) * 2.85))


def _novelty_score(item: RawSignal, now_utc: datetime) -> float:
    combined = f"{item.title} {item.summary}".lower()
    cue_hits = sum(1 for c in _NOVELTY_CUES if c in combined)
    score = 5.6 + min(2.6, cue_hits * 0.85)
    # Recency bonus within 28 days
    if len(item.published_at) >= 10:
        try:
            pub = datetime.strptime(item.published_at[:10], "%Y-%m-%d").replace(tzinfo=timezone.utc)
            age_days = max(0.0, (now_utc.astimezone(timezone.utc) - pub).total_seconds() / 86400.0)
            if age_days <= 3:
                score += 1.6
            elif age_days <= 7:
                score += 1.2
            elif age_days <= 14:
                score += 0.7
            elif age_days <= 28:
                score += 0.3
        except ValueError:
            pass
    return min(10.0, max(0.0, score))


def _technical_depth_score(item: RawSignal) -> float:
    combined = f"{item.title} {item.summary} {item.extra.get('language', '')}".lower()
    cue_hits = sum(1 for c in _TECH_DEPTH_CUES if c in combined)
    origin = str(item.extra.get("origin") or "")
    base = 5.4
    if origin == "hf_papers":
        base = 6.8
    elif origin == "github_trending":
        base = 6.4
    elif int(item.extra.get("num_comments") or 0) >= 200:
        base = 6.2
    return min(10.0, max(0.0, base + min(3.4, cue_hits * 0.75)))


def _title_tokens(title: str) -> set[str]:
    return {
        tok
        for tok in _WORD_RE.findall(title.lower())
        if (len(tok) >= 3 or any(ch.isdigit() for ch in tok)) and tok not in _STOPWORDS
    }


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    union = a | b
    return len(a & b) / len(union) if union else 0.0


def score_and_select_signals(
    items: list[RawSignal],
    config: RadarConfig,
    *,
    now_utc: datetime | None = None,
    classifier: ClassifierProtocol | None = None,
) -> list[ScoredSignal]:
    """Score candidates on 0-10 Horizon rubric, deduplicate, and balance strict per-niche quotas."""
    if not items:
        return []

    now = (now_utc or datetime.now(timezone.utc)).astimezone(timezone.utc)
    active_classifier = classifier or build_classifier(config)
    classifications = active_classifier.classify_batch(items, config)
    if len(classifications) != len(items):
        raise ValueError("Classifier returned mismatched result count")

    weights = config.rubric_weights
    candidates: list[ScoredSignal] = []

    for item, cls in zip(items, classifications):
        niche = cls.niche if cls.niche in NICHES else "labs"
        profile = validate_profile(cls.profile)

        novelty = round(_novelty_score(item, now), 2)
        tech_depth = round(_technical_depth_score(item), 2)
        velocity = round(_velocity_score(item), 2)
        niche_fit = round(min(10.0, max(0.0, float(cls.niche_fit_score))), 2)

        total = (
            novelty * weights["novelty"]
            + tech_depth * weights["technical_depth"]
            + velocity * weights["community_velocity"]
            + niche_fit * weights["niche_fit"]
        )
        total = round(min(10.0, max(0.0, total)), 1)

        fact = cls.fact
        takeaway = cls.takeaway
        if not fact or not takeaway:
            default_fact, default_takeaway = _build_fact_and_takeaway(item, niche, profile)
            fact = fact or default_fact
            takeaway = takeaway or default_takeaway

        canon = canonicalize_url(item.url)
        candidates.append(
            ScoredSignal(
                title=item.title.strip(),
                url=item.url.strip(),
                canonical_url=canon,
                source=item.source.strip(),
                niche=niche,
                niche_label=config.niche_label(niche),
                profile=profile,
                score=total,
                score_breakdown={
                    "novelty": novelty,
                    "technical_depth": tech_depth,
                    "community_velocity": velocity,
                    "niche_fit": niche_fit,
                },
                published_at=item.published_at or now.strftime("%Y-%m-%d"),
                date_label=_format_date_label(item.published_at, item.source),
                metric_text=item.metric_text,
                metric_value=float(item.metric_value),
                fact=fact,
                takeaway=takeaway,
                raw=dict(item.extra),
            )
        )

    # Sort globally highest-first before deduplication so strongest copy wins
    candidates.sort(
        key=lambda s: (s.score, s.score_breakdown["niche_fit"], s.metric_value, s.published_at),
        reverse=True,
    )

    deduped: list[ScoredSignal] = []
    seen_urls: set[str] = set()
    seen_token_sets: list[set[str]] = []

    for sig in candidates:
        if sig.canonical_url and sig.canonical_url in seen_urls:
            continue
        toks = _title_tokens(sig.title)
        if any(_jaccard(toks, prev) >= 0.72 for prev in seen_token_sets):
            continue
        if sig.canonical_url:
            seen_urls.add(sig.canonical_url)
        seen_token_sets.append(toks)
        deduped.append(sig)

    # Strict per-niche quota balancing (never exceed quota_per_niche per niche)
    quota = config.quota_per_niche
    buckets: dict[str, list[ScoredSignal]] = {n: [] for n in NICHES}
    for sig in deduped:
        if len(buckets[sig.niche]) < quota:
            buckets[sig.niche].append(sig)

    selected: list[ScoredSignal] = []
    for niche in NICHES:
        selected.extend(buckets[niche])

    return selected
