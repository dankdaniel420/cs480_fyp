"""
Orchestrator.

Takes an alert and produces an RCA. Built with LangGraph, which the repo
already pins in the `agents` extra.

Four steps. Only one calls an LLM:

    gather                     no LLM
      - model tools: the detector's flag, and recent metrics from the data service
      - peer warning: applies the fitted rules
    There are no logs: the RCA rests on the metrics and the models' results.
    write                      one LLM call
    validate                   no LLM, plain code
    finish                     no LLM

If the LLM is off, times out, errors, or writes something uncited, the
template path produces the RCA instead. An engineer always gets a result.
"""

import logging
from typing import TypedDict

from langgraph.graph import END, StateGraph

from app.config import llm_enabled
from app.evidence import ModelTools, PeerWarningService
from app.schemas import RCA, AgentContribution, Alert, Evidence
from app.summary import SummaryWriter, build_template, strip_citations, validate

logger = logging.getLogger(__name__)


class State(TypedDict, total=False):
    alert: Alert
    evidence: list[Evidence]
    contributions: list[AgentContribution]
    peers_at_risk: list[str]
    peer_sentence: str | None
    draft: object | None
    valid: bool
    rca: RCA


class Orchestrator:
    def __init__(
        self,
        model_tools: ModelTools,
        peer_service: PeerWarningService,
        summary_writer: SummaryWriter,
    ) -> None:
        self._models = model_tools
        self._peers = peer_service
        self._writer = summary_writer
        self._graph = self._build()

    # ----- steps -------------------------------------------------------

    def _gather(self, state: State) -> State:
        """Collect evidence from every source. Nothing here calls an LLM."""
        alert = state["alert"]
        evidence: list[Evidence] = []
        contributions: list[AgentContribution] = []

        model_evidence = self._models.signal(alert) + self._models.recent_metrics(alert)
        if model_evidence:
            evidence += model_evidence
            contributions.append(
                AgentContribution(
                    agent=self._models.name,
                    evidence_ids=[e.id for e in model_evidence],
                )
            )

        peers: list[str] = []
        sentence = None
        warning = self._peers.check(alert.host)
        if warning:
            item = warning.as_evidence(alert.detected_at)
            evidence.append(item)
            peers = warning.peers
            sentence = warning.sentence()
            contributions.append(AgentContribution(agent="peer_warning", evidence_ids=[item.id]))

        return {
            **state,
            "evidence": evidence,
            "contributions": contributions,
            "peers_at_risk": peers,
            "peer_sentence": sentence,
        }

    def _write(self, state: State) -> State:
        """One LLM call. Skipped entirely when Azure OpenAI is not configured."""
        if not llm_enabled() or not state["evidence"]:
            return {**state, "draft": None}
        draft = self._writer.write(state["alert"].host, state["evidence"])
        return {**state, "draft": draft}

    def _validate(self, state: State) -> State:
        """Every sentence must cite real evidence. No LLM."""
        draft = state.get("draft")
        if draft is None:
            return {**state, "valid": False}

        result = validate(draft.summary, state["evidence"])
        if not result.valid:
            logger.info(
                "Summary rejected for %s (coverage %.0f%%): %s",
                state["alert"].host,
                result.coverage * 100,
                result.reason,
            )
        return {**state, "valid": result.valid}

    def _finish(self, state: State) -> State:
        """Build the RCA from the draft if it passed, from the template if not."""
        alert = state["alert"]
        evidence = state["evidence"]
        contributions = list(state["contributions"])

        if not state.get("valid"):
            rca = build_template(
                alert=alert,
                evidence=evidence,
                contributions=contributions,
                peers_at_risk=state.get("peers_at_risk"),
                peer_sentence=state.get("peer_sentence"),
            )
            # Cited so it passes the validator; shown without the tags, like the LLM's.
            return {**state, "rca": rca.model_copy(update={"summary": strip_citations(rca.summary)})}

        draft = state["draft"]
        contributions.append(AgentContribution(agent=self._writer.name, evidence_ids=[e.id for e in evidence]))

        template = build_template(
            alert=alert,
            evidence=evidence,
            contributions=contributions,
            peers_at_risk=state.get("peers_at_risk"),
            peer_sentence=state.get("peer_sentence"),
        )
        rca = template.model_copy(
            update={
                "summary": strip_citations(draft.summary),
                "likely_cause": draft.likely_cause,
                "suggested_action": draft.suggested_action,
                "agent_contributions": contributions,
                "source": "llm",
            }
        )
        return {**state, "rca": rca}

    # ----- wiring ------------------------------------------------------

    def _build(self):
        graph = StateGraph(State)
        graph.add_node("gather", self._gather)
        graph.add_node("write", self._write)
        graph.add_node("validate", self._validate)
        graph.add_node("finish", self._finish)

        graph.set_entry_point("gather")
        graph.add_edge("gather", "write")
        graph.add_edge("write", "validate")
        graph.add_edge("validate", "finish")
        graph.add_edge("finish", END)
        return graph.compile()

    def investigate(self, alert: Alert) -> RCA:
        result = self._graph.invoke({"alert": alert})
        return result["rca"]
