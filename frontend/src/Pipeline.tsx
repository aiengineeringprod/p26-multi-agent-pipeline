import { useEffect, useState } from "react";
import { Check, ChevronDown, FileJson, ShieldCheck, ShieldX } from "lucide-react";
import { artifactShort, attemptLines, formatLatency, gateLabel, outcomeSentence, stageDisplay, statusLabel, statusTone } from "./format";
import type { Artifact, PipelineRun, StageName, StageRecord } from "./types";

export const stageOrder: StageName[] = ["planner", "researcher", "writer", "reviewer"];
const stagePurpose: Record<StageName, string> = {
  planner: "Turns the brief into research questions",
  researcher: "Gathers cited evidence from the corpus",
  writer: "Drafts sections that cite the evidence",
  reviewer: "Checks grounding and issues the verdict",
};
const stageTitle: Record<StageName, string> = { planner: "Planner", researcher: "Researcher", writer: "Writer", reviewer: "Reviewer" };

function reducedMotion(): boolean {
  return typeof window !== "undefined" && typeof window.matchMedia === "function"
    && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** Advances the replay one stage at a time. With reduced motion the whole run appears at once. */
export function useReplayStep(total: number, replayKey: string): number {
  const [step, setStep] = useState(() => (reducedMotion() ? total : 0));
  useEffect(() => {
    if (reducedMotion()) { setStep(total); return; }
    setStep(0);
    let current = 0;
    const timer = window.setInterval(() => {
      current += 1;
      setStep(current);
      if (current >= total) window.clearInterval(timer);
    }, 520);
    return () => window.clearInterval(timer);
  }, [replayKey, total]);
  return step;
}

function displayLabel(display: string, stage: StageRecord | undefined): string {
  if (display === "pending") return "Waiting";
  if (display === "running") return "Running";
  if (display === "skipped") return "Skipped";
  const status = stage?.status ?? "failed";
  return {
    passed: "Passed", gate_failed: "Gate failed", failed: "Failed", timed_out: "Timed out",
    unknown_outcome: "Unknown outcome", not_run: "Skipped",
  }[status] ?? statusLabel(status);
}

function JsonBlock({ label, value }: { label: string; value: unknown }) {
  return <div className="json-block">
    <span className="panel-subheading"><FileJson size={13} /> {label}</span>
    <pre aria-label={label}>{value === null || value === undefined ? "Not produced" : JSON.stringify(value, null, 2)}</pre>
  </div>;
}

export function StageCard({ stage, order, step }: { stage: StageRecord | undefined; order: number; step: number }) {
  const name = stageOrder[order];
  const display = stageDisplay(stage, order, step);
  const [open, setOpen] = useState(false);
  const tone = stage && display === "done" ? statusTone(stage.status) : "muted";
  return <article className={`stage-card stage-${display} tone-${tone}`} aria-label={`${stageTitle[name]} stage`}
    data-display={display} data-testid={`stage-${name}`}>
    <div className="stage-head">
      <span className="stage-number">{String(order + 1).padStart(2, "0")}</span>
      <div><strong>{stageTitle[name]}</strong><small>{stagePurpose[name]}</small></div>
    </div>
    <div className="stage-state" role="status" aria-live="polite">
      {display === "running" && <span className="spinner" aria-hidden="true" />}
      {display === "done" && stage?.status === "passed" && <Check size={14} />}
      {display === "done" && stage && stage.status !== "passed" && <ShieldX size={14} />}
      {displayLabel(display, stage)}
    </div>
    {display === "done" && stage && <>
      <p className="stage-gate"><ShieldCheck size={13} /> {gateLabel(stage)}</p>
      <div className="stage-metrics">
        <span>{stage.attempts.length} attempt(s)</span>
        <span>{stage.tokens} tokens</span>
        <span>{formatLatency(stage.latency_ms)}</span>
      </div>
      <button className="text-button stage-toggle" aria-expanded={open} onClick={() => setOpen(!open)}>
        <ChevronDown size={14} className={open ? "turned" : ""} /> {open ? "Hide" : "Inspect"} input and output</button>
      {open && <div className="stage-details">
        <span className="contract-tag">{stage.input_contract} → {stage.output_contract}</span>
        <JsonBlock label="Input" value={stage.input} />
        <JsonBlock label="Output" value={stage.output} />
        {stage.gate && stage.gate.violations.length > 0 && <ul className="violations" aria-label="Gate violations">
          {stage.gate.violations.map((violation, index) => <li key={`${violation.code}-${index}`}><code>{violation.code}</code> {violation.message}</li>)}
        </ul>}
        <ol className="evidence-list">{attemptLines(stage).map((line) => <li key={line}>{line}</li>)}</ol>
        {stage.gate && <p className="muted small">Rules: {stage.gate.rules.join("; ")}</p>}
      </div>}
    </>}
  </article>;
}

export function PipelineBoard({ run, step }: { run: PipelineRun; step: number }) {
  return <div className="pipeline-board" aria-label="Pipeline stages">
    {stageOrder.map((name, index) => {
      const stage = run.stages.find((item) => item.stage === name);
      const connected = step > index;
      return <div className="stage-slot" key={name}>
        <StageCard stage={stage} order={index} step={step} />
        {index < stageOrder.length - 1 && <div className={`handoff ${connected ? "handoff-live" : ""}`} aria-hidden="true">
          <span className="handoff-track" /><span className="handoff-label">{stage?.output_contract ?? ""}</span>
        </div>}
      </div>;
    })}
  </div>;
}

export function ArtifactList({ artifacts }: { artifacts: Artifact[] }) {
  if (artifacts.length === 0) return <p className="muted small">No artifacts: no stage passed its gate.</p>;
  return <ul className="artifact-list" aria-label="Artifacts">{artifacts.map((artifact) =>
    <li key={artifact.id}><span className="contract-tag">{artifact.contract}</span>
      <div><strong>{artifact.summary}</strong><small><code>{artifactShort(artifact)}</code> · {artifact.size_bytes} bytes · {artifact.stage}</small></div></li>)}</ul>;
}

export function ResultPanel({ run }: { run: PipelineRun }) {
  const draft = run.result?.draft;
  const review = run.result?.review;
  return <article className="card result-panel">
    <div className="card-heading"><div><span className="eyebrow">VERDICT AND DRAFT</span><h2>{run.status === "succeeded" ? "Approved draft" : "Run outcome"}</h2></div>
      <span className={`status status-${run.status}`}><span />{statusLabel(run.status)}</span></div>
    <p className="outcome-sentence">{outcomeSentence(run)}</p>
    {run.failure && <div className="error-card" role="alert"><strong>{run.failure.code}</strong>
      {run.failure.stage && <code>stage: {run.failure.stage}</code>}<p>{run.failure.message}</p></div>}
    {draft && <>
      <h3 className="panel-subheading">Draft</h3>
      <h3 className="draft-title">{draft.title}</h3>
      {draft.sections.map((section) => <div className="draft-section" key={section.heading}>
        <strong>{section.heading}</strong><p>{section.body}</p>
        <span className="citations">{section.citations.map((cid) => <code key={cid}>[{cid}]</code>)}</span></div>)}
    </>}
    {review && <>
      <h3 className="panel-subheading">Reviewer checks · verdict {review.verdict}</h3>
      <ul className="check-list">{review.checks.map((check) => <li key={check.name} className={check.passed ? "pass" : "fail"}>
        {check.passed ? <Check size={14} /> : <ShieldX size={14} />}<code>{check.name}</code><span>{check.detail}</span></li>)}</ul>
    </>}
    <h3 className="panel-subheading">Artifacts</h3>
    <ArtifactList artifacts={run.artifacts} />
    <div className="receipt-footer"><span>Trace {run.trace_id.slice(0, 16) || "n/a"}</span><span>Run {run.id.slice(0, 8)}</span>
      <span>{run.total_tokens} tokens</span></div>
  </article>;
}
