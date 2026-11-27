"""
Write, validate and fall back: turning evidence into the summary text.

    SummaryWriter    the one LLM call; each sentence must cite [evidence-id]
    validate()       rejects any summary with an uncited sentence
    build_template() builds the RCA from evidence alone when there is no
                     usable LLM draft. Its summary passes validate() too.
"""

import json
import logging
import re
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone

from app.config import settings
from app.schemas import RCA, AgentContribution, Alert, Confidence, Evidence, LikelyCause

logger = logging.getLogger(__name__)


# ======================================================================
# Summary writer (the one LLM call)
# ======================================================================
#
# Summary writer.
#
# The only LLM call on the main path. Everything else is code or HTTP.
#
# Given the evidence, it writes a headline and a few findings, picks a cause from
# the fixed list and suggests an action. Each line must carry the id of the
# evidence it used, like "[metric-1]", because the validator rejects anything
# uncited. The summary is stored as the headline, then one "- " line per finding.
#
# Works with any OpenAI-compatible endpoint: Ollama on your own machine,
# OpenAI, Groq, OpenRouter, vLLM. Set LLM_BASE_URL and LLM_MODEL. Unset means
# this step is skipped and the template path is used.
#
# Small local models are handled here on purpose:
#   - they often wrap JSON in markdown fences, so the reply is cleaned first
#   - they drop citations more often, so more RCAs fall back to the template.
#     That is the guardrail working, not a bug. Watch the fallback rate.


CAUSES = (
    "cpu_saturation",
    "memory_pressure",
    "disk_io",
    "scheduled_job",
    "application_error",
    "unknown",
)

SYSTEM_PROMPT = f"""You write the root-cause note an on-call engineer reads seconds after being paged.

You get a host and numbered evidence: what the anomaly models said, and how the host's metrics moved.
Use only that evidence. Never add a fact, number, process or cause that is not in it.

Write:
- "headline": one sentence saying what is wrong on the host and how bad, with the key number.
  Example: "Memory on 3837 is at 93% and still climbing [metric-2]."
- "findings": 2 to 4 short points, most important first. Each is one fact from the evidence in plain
  English, with its number and unit. Say "memory use", not memUsedPct.
  Example: "CPU rose from 57% to 97% over the last hour [metric-1]."
- "likely_cause": one of: {", ".join(CAUSES)}. Pick it from the metrics in the evidence:
  memory use or swap past its line means memory_pressure, CPU past its line means cpu_saturation,
  disk wait or queue past its line means disk_io. If several are past their lines, memory comes first,
  then disk, then CPU: memory and disk pressure push CPU up, not the other way round. Only use
  scheduled_job or application_error if the evidence says so, and "unknown" if no metric is past its line.
- "suggested_action": one or two short sentences starting with a verb: what to check or do first on this host,
  using only what the metrics show (there are no logs to point to).

End the headline and every finding with the id of the evidence it came from, like [metric-1].

Reply with JSON only, no markdown, no explanation:
{{"headline": "...", "findings": ["...", "..."], "likely_cause": "...", "suggested_action": "..."}}"""

MAX_RESPONSE_TOKENS = 500

# Small models wrap JSON in ```json ... ``` despite being told not to.
FENCE = re.compile(r"```(?:json)?\s*(.*?)\s*```", re.DOTALL)


def _parse_json(text: str) -> dict | None:
    """Read the model reply, tolerating markdown fences and stray prose."""
    text = (text or "").strip()
    if not text:
        return None

    fenced = FENCE.search(text)
    if fenced:
        text = fenced.group(1)

    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass

    # Last resort: the first {...} block in the reply.
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            return None
    return None


def compose(headline: str, findings: list[str]) -> str:
    """The stored summary: the headline, then one "- " line per finding."""
    return "\n".join([headline, *(f"- {finding}" for finding in findings)])


@dataclass
class Draft:
    summary: str
    likely_cause: LikelyCause
    suggested_action: str


class SummaryWriter:
    name = "summary_writer"

    def __init__(self, client=None) -> None:
        self._client = client

    def _get_client(self):
        """Built on first use, so the service starts with no model configured."""
        if self._client is not None:
            return self._client
        from openai import OpenAI

        self._client = OpenAI(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key,
            timeout=settings.llm_timeout_seconds,
        )
        return self._client

    def write(self, host: str, evidence: list[Evidence]) -> Draft | None:
        """Return a draft, or None if the model is unavailable or answers badly."""
        if not evidence:
            return None

        lines = "\n".join(f"[{item.id}] {item.type}: {item.value}" for item in evidence)
        user_prompt = f"Host: {host}\n\nEvidence:\n{lines}"

        try:
            response = self._get_client().chat.completions.create(
                model=settings.llm_model,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.2,
                max_tokens=MAX_RESPONSE_TOKENS,
            )
            data = _parse_json(response.choices[0].message.content)
        except Exception as exc:
            # Any failure falls through to the template path.
            logger.warning("Summary writer failed for %s: %s", host, exc)
            return None

        if not data:
            logger.warning("Model returned no usable JSON for %s", host)
            return None

        cause = data.get("likely_cause", "unknown")
        if cause not in CAUSES:
            cause = "unknown"

        headline = str(data.get("headline", "")).strip()
        raw = data.get("findings")
        findings = [str(item).strip() for item in raw if str(item).strip()][:4] if isinstance(raw, list) else []
        action = str(data.get("suggested_action", "")).strip()
        if not headline or not action:
            return None

        return Draft(summary=compose(headline, findings), likely_cause=cause, suggested_action=action)


# ======================================================================
# Citation validator
# ======================================================================
#
# Citation validator.
#
# Rule: every sentence in the summary, headline and findings alike, must point
# to a real evidence item.
#
# This replaces the regex validator in ml/gradient-boosted-risk, which looked
# for the words "increased", "decreased", "shows", "indicates" and passed at 80%
# coverage. That let uncited sentences through whenever they avoided those words.
#
# Here the LLM is required to tag each sentence with the evidence it used, like
# "CPU held above 95% for 30 minutes [metric-1]". A sentence with no tag, or a
# tag naming evidence that does not exist, fails. Coverage must be 100%.

# Matches [metric-1], [log-2], [peer-1] and so on.
CITATION = re.compile(r"\[([a-z]+-\d+)\]")

# Split on sentence endings, but not when a citation tag follows: the tag
# belongs to the sentence before it. "... 53% of cases. [peer-1]" is one
# sentence, not two.
SENTENCE_END = re.compile(r"(?<=[.!?])\s+(?!\[[a-z]+-\d+\])")


@dataclass
class ValidationResult:
    valid: bool
    coverage: float
    problems: list[str] = field(default_factory=list)

    @property
    def reason(self) -> str:
        return "; ".join(self.problems) if self.problems else "all sentences cited"


def split_sentences(text: str) -> list[str]:
    """Every sentence, line by line: the headline and each "- " finding are checked alike."""
    sentences = []
    for line in text.splitlines():
        line = line.strip().removeprefix("- ").strip()
        sentences += [s.strip() for s in SENTENCE_END.split(line) if s.strip()]
    return sentences


def strip_citations(text: str) -> str:
    """The summary as a human should read it, with the tags removed and the lines kept."""
    return re.sub(r"[ \t]*\[[a-z]+-\d+\]", "", text).strip()


def validate(summary: str, evidence: list[Evidence]) -> ValidationResult:
    """Check every sentence cites evidence that exists."""
    known = {item.id for item in evidence}
    sentences = split_sentences(summary)

    if not sentences:
        return ValidationResult(False, 0.0, ["summary is empty"])
    if not known:
        return ValidationResult(False, 0.0, ["no evidence was collected"])

    problems: list[str] = []
    cited = 0

    for index, sentence in enumerate(sentences, start=1):
        tags = CITATION.findall(sentence)
        if not tags:
            problems.append(f"sentence {index} cites nothing")
            continue
        unknown = [tag for tag in tags if tag not in known]
        if unknown:
            problems.append(f"sentence {index} cites missing evidence: {', '.join(unknown)}")
            continue
        cited += 1

    coverage = cited / len(sentences)
    return ValidationResult(coverage == 1.0, round(coverage, 3), problems)


# ======================================================================
# Template fallback
# ======================================================================
#
# Templated fallback.
#
# Builds an RCA without the LLM. Used when the LLM is off, times out, errors,
# or returns a summary that fails validation. An engineer always gets a result.
#
# The summary is assembled from evidence, so every sentence is cited by
# construction and passes the validator for the same reason the LLM path must.

# Which metric points at which cause. Checked in order, first match wins.
CAUSE_BY_METRIC: list[tuple[str, LikelyCause]] = [
    ("memUsedPct", "memory_pressure"),
    ("pgSwapOutGB", "memory_pressure"),
    ("Avg Wait", "disk_io"),
    ("Avg Queue", "disk_io"),
    ("Avg_CPU", "cpu_saturation"),
    ("LoadAvg", "cpu_saturation"),
    # Disk throughput: a flag led by these is still disk I/O, not "unknown".
    ("Write/S", "disk_io"),
    ("Req/S", "disk_io"),
    ("BandwPct", "disk_io"),
]

# What to do first, per cause. `{host}` is the short host name.
ACTIONS: dict[LikelyCause, str] = {
    "cpu_saturation": "Find the processes using the most CPU on {host}, and shed or move load if you can.",
    "memory_pressure": "Find what is using memory on {host}, and restart it if it keeps growing.",
    "disk_io": "Check disk queue and latency on {host}, and look for a slow or failing device.",
    "scheduled_job": "Confirm this is the expected batch window on {host}. No action if so.",
    "application_error": "Check the application on {host} and its most recent deploy.",
    "unknown": "Open the metrics for {host} and decide whether this needs action.",
}

# How a cause opens the headline.
CAUSE_TEXT: dict[LikelyCause, str] = {
    "cpu_saturation": "CPU saturation",
    "memory_pressure": "Memory pressure",
    "disk_io": "Disk I/O pressure",
    "scheduled_job": "A scheduled job",
    "application_error": "An application error",
    "unknown": "Unusual load",
}


def _cause_of(reference: str) -> LikelyCause | None:
    return next((cause for metric, cause in CAUSE_BY_METRIC if metric in reference), None)


def named_by_model(evidence: list[Evidence]) -> str | None:
    """
    The first known metric the flagging model names in its own words.

    Detection lists the metrics behind its score, biggest share first
    ("Behind it: Avg Queue 48.34 (36% of the score); ..."), and forecasting
    names the metric it expects to breach. MoE names experts, not metrics, so
    it gives None and the metric evidence decides.
    """
    text = next((item.value for item in evidence if item.type == "model"), "")
    named = [(text.find(metric), metric) for metric, _ in CAUSE_BY_METRIC if metric in text]
    return min(named)[1] if named else None


def pick_cause(evidence: list[Evidence]) -> LikelyCause:
    """
    Pick a cause. Never invents one outside the list.

    What the model flagged comes first: a metric over its line may only be a
    symptom, or a host's normal state. Without one, the metric evidence decides.
    """
    named = named_by_model(evidence)
    if named:
        return _cause_of(named) or "unknown"
    references = [item.reference for item in evidence if item.type == "metric"]
    for metric, cause in CAUSE_BY_METRIC:
        if any(metric in reference for reference in references):
            return cause
    return "unknown"


def pick_confidence(evidence: list[Evidence], cause: LikelyCause) -> Confidence:
    """
    Honest confidence.

    Low when there is almost nothing to go on, or when the pattern is a known
    scheduled job. High needs several kinds of evidence agreeing.
    """
    if cause == "scheduled_job":
        return "low"
    kinds = {item.type for item in evidence}
    if len(evidence) <= 1 or len(kinds) <= 1:
        return "low"
    if len(kinds) >= 3:
        return "high"
    return "medium"


def _finding(item: Evidence) -> str:
    """One finding: the evidence with its id on every sentence, as the validator checks each (detection's detail has three)."""
    return " ".join(f"{sentence.rstrip('.')} [{item.id}]." for sentence in SENTENCE_END.split(item.value.strip()))


def build_template(
    alert: Alert,
    evidence: list[Evidence],
    contributions: list[AgentContribution],
    peers_at_risk: list[str] | None = None,
    peer_sentence: str | None = None,
) -> RCA:
    """Assemble an RCA from evidence alone. No LLM involved."""
    cause = pick_cause(evidence)
    short_host = alert.host.split(".")[0]

    # A headline, then findings, each carrying an evidence id: this summary
    # must pass the same validator the LLM path does.
    metrics = [item for item in evidence if item.type == "metric"]
    model = next((item for item in evidence if item.type == "model"), None)
    peer_item = next((item for item in evidence if item.type == "peer_risk"), None)
    named = named_by_model(evidence)
    # The headline leads with the metric evidence behind the cause; failing
    # that, with the metric the model named; failing that, any metric.
    primary = next((item for item in metrics if _cause_of(item.reference) == cause), None)
    if primary is None and not (named and model):
        primary = metrics[0] if metrics else None

    findings = [_finding(item) for item in metrics if item is not primary]
    if primary:
        headline = f"{CAUSE_TEXT[cause]} on {short_host}: {primary.value[:1].lower()}{primary.value[1:]} [{primary.id}]."
        if model:
            findings.append(_finding(model))
    elif model and named:
        headline = f"{CAUSE_TEXT[cause]} on {short_host}: {named} led the {model.reference.split('.')[0]} flag [{model.id}]."
        findings.append(_finding(model))
    elif model:
        headline = f"{short_host} was flagged, but no metric is past its alarm line in the hour up to the flagged reading [{model.id}]."
        findings.append(_finding(model))
    else:
        # No evidence at all. Say so plainly rather than inventing a story.
        headline = f"{short_host} was flagged by {alert.source_service}, but no supporting evidence was collected."
    if peer_item:
        findings.append(f"{peer_sentence or peer_item.value} [{peer_item.id}]")

    return RCA(
        id=uuid.uuid4(),
        alert_id=alert.alert_id,
        host=alert.host,
        summary=compose(headline, findings),
        likely_cause=cause,
        evidence=evidence,
        confidence=pick_confidence(evidence, cause),
        suggested_action=ACTIONS[cause].format(host=short_host),
        peers_at_risk=peers_at_risk or [],
        agent_contributions=contributions,
        source="template",
        created_at=datetime.now(timezone.utc),
    )
