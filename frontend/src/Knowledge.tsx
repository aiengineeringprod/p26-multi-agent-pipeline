import { ArrowRight, BookOpen, CheckCircle2, Code2, Layers, ShieldCheck } from "lucide-react";
import { glossary, tools } from "./knowledge-data";

export const sourceModules = [
  "contracts", "gates", "orchestrator", "service", "store", "providers", "corpus",
  "base", "planner", "researcher", "writer", "reviewer", "main",
] as const;

const moduleCaptions: Record<string, string> = {
  contracts: "Versioned Pydantic handoff contracts, run records and the error codes. extra=forbid on every model.",
  gates: "Handoff checks and validation gates: JSON, typed contract, then semantic rules, with safe violation messages.",
  orchestrator: "The LangGraph state graph and the shared run_stage loop: attempts, deadline, budget and repair notes.",
  service: "Authorisation, identity, capability gates, idempotency, capacity and the contracts document.",
  store: "Run records in PostgreSQL and in memory, with tenant-scoped reads and a unique idempotency constraint.",
  providers: "The fixture provider that reads typed input and injects scripted faults, and the Azure OpenAI adapter.",
  corpus: "The static research corpus. Sources the researcher may cite are only the titles listed here.",
  base: "The Agent contract every stage implements: input builder, semantic check and gate rule names.",
  planner: "Stage 1. Turns the brief into two to five distinct questions. Gate: topic must match the brief.",
  researcher: "Stage 2. Cites only corpus sources and answers every planned question. Gate: citations must resolve.",
  writer: "Stage 3. Drafts sections where every section cites research. Gate: citations and headings.",
  reviewer: "Stage 4. Checks grounding and coverage, then returns approve or revise. Gate: verdict must agree with checks.",
  main: "FastAPI routes, X-API-Key authentication, tenant-scoped reads, the audit endpoint and this allowlist.",
};

const stageNames = ["Planner", "Researcher", "Writer", "Reviewer"];
const contractNames = ["p26.brief", "p26.plan", "p26.research", "p26.draft", "p26.review"];

export function Architecture() {
  return <div className="architecture" aria-label="Four specialist stages, each followed by a validation gate">
    {stageNames.map((name, index) => <div className="arch-pair" key={name}>
      <div className={`arch-node node-${index}`}><span>{String(index + 1).padStart(2, "0")}</span><strong>{name}</strong>
        <small>{["Plan the questions", "Gather cited evidence", "Draft cited sections", "Verdict and checks"][index]}</small></div>
      {index < 3 && <ArrowRight className="flow-arrow" size={18} />}
    </div>)}
  </div>;
}

export function ContractChain() {
  return <figure className="retry-flow card" aria-label="Typed contracts passed between stages">
    <svg viewBox="0 0 860 190" role="img" aria-labelledby="chain-title">
      <title id="chain-title">A brief becomes a plan, then sources, then a draft, then a verdict, with a contract at each boundary</title>
      <path className="flow-track" d="M70 80 H790" />
      <path className="flow-pulse" d="M70 80 H790" />
      {contractNames.map((name, index) => {
        const x = 70 + index * 180;
        return <g key={name}>
          <rect x={x - 62} y={54} width={124} height={52} rx={10} className="node-step" />
          <text x={x} y={76} textAnchor="middle" className="svg-label">{name.split(".")[1]}</text>
          <text x={x} y={94} textAnchor="middle" className="svg-caption">{name}</text>
        </g>;
      })}
      {[0, 1, 2, 3].map((index) => <g key={`gate-${index}`}>
        <path className="gate-diamond" d={`M${135 + index * 180} 140 l10 -10 l10 10 l-10 10 z`} />
      </g>)}
      <text x={430} y={172} textAnchor="middle" className="svg-caption">diamonds: a validation gate runs before each handoff is used</text>
    </svg>
    <figcaption>Each arrow carries one versioned artifact. The next stage checks it again before use.</figcaption>
  </figure>;
}

export function GateLoop() {
  const steps = ["Stage attempt", "Gate", "Passed?", "Repair notes", "Attempts left?"];
  return <figure className="retry-flow card" aria-label="Attempt, gate and bounded repair loop">
    <svg viewBox="0 0 760 186" role="img" aria-labelledby="loop-title">
      <title id="loop-title">Attempt the stage, run its gate, pass to the next stage or repair within the attempt limit</title>
      <path className="flow-track" d="M70 85 H690" />
      <path className="flow-pulse" d="M70 85 H690" />
      {steps.map((label, index) => {
        const x = 70 + index * 155;
        return <g key={label}>
          <rect x={x - 56} y={62} width={112} height={46} rx={10} className={index === 2 ? "node-back" : "node-step"} />
          <text x={x} y={90} textAnchor="middle" className="svg-label">{label}</text>
        </g>;
      })}
      <path className="flow-return" d="M690 118 C690 160 70 160 70 118" />
      <text x={380} y={180} textAnchor="middle" className="svg-caption">no attempts left: the run stops as gate_failed and later stages are not_run</text>
    </svg>
    <figcaption>A failed gate loops back with repair notes. A timeout or unknown outcome never loops.</figcaption>
  </figure>;
}

export default function Knowledge({ page, module, setModule, source }: {
  page: string; module: string; setModule: (module: string) => void; source: string;
}) {
  return <section className="fade-in">
    <div className="section-heading"><span className="eyebrow">KNOWLEDGE BASE / P26</span>
      <h1>{page}</h1><p>Understand how stages hand work to each other, and how each handoff is checked.</p></div>
    {page === "About this Project" && <>
      <article className="hero knowledge-hero"><div><span className="pill">CHAPTER 18 / MULTI-AGENT</span>
        <h2>Four specialists.<br />Four gates.<br />One record.</h2>
        <p>Watch a research brief move through a planner, a researcher, a writer and a reviewer. Every boundary passes a typed contract, and every stage output must pass a gate before the next stage may use it.</p></div>
        <Layers size={100} strokeWidth={1} /></article>
      <Architecture />
      <ContractChain />
      <GateLoop />
      <div className="knowledge-grid">
        <article className="card"><BookOpen className="teal" /><h2>Contracts at every boundary</h2>
          <p>Each handoff is a versioned Pydantic model that forbids extra fields. A payload from the wrong version fails before any model is called.</p></article>
        <article className="card"><ShieldCheck className="teal" /><h2>Gates decide, not prose</h2>
          <p>JSON shape, typed contract and semantic rules run in that order. A researcher citation to an unlisted source is caught by code, not by trust.</p></article>
        <article className="card"><Layers className="teal" /><h2>Bounded by one deadline and budget</h2>
          <p>All stages share one deadline and one token budget. Retries are limited per stage, and unknown outcomes are recorded rather than repeated.</p></article>
        <article className="card"><CheckCircle2 className="teal" /><h2>Everything is inspectable</h2>
          <p>Each run keeps stage inputs, outputs, gate results, attempts, artifact hashes and an audit trail. Not-run stages are shown, not hidden.</p></article>
      </div></>}
    {page === "Term Glossary" && <div className="glossary-grid">{glossary.map(([term, definition], index) =>
      <article className="card" key={term}><span className="term-number">{String(index + 1).padStart(2, "0")}</span>
        <h2>{term}</h2><p>{definition}</p></article>)}</div>}
    {page === "Tools & Frameworks" && <div className="tools-grid">{tools.map(([name, description, tag]) =>
      <article className="card tool-card" key={name}><span className="tag">{tag}</span><Layers size={24} className="teal" />
        <h2>{name}</h2><p>{description}</p></article>)}</div>}
    {page === "Code Explained" && <>
      <div className="card code-intro"><Code2 className="teal" /><div><h2>Read the code that is actually running</h2>
        <p>These are allowlisted backend modules, read from the API container. Configuration, keys and environment files are never exposed.</p></div></div>
      <div className="tabs">{sourceModules.map((name) =>
        <button key={name} className={module === name ? "selected" : ""} onClick={() => setModule(name)}>{name}.py</button>)}</div>
      <div className="code-caption">{moduleCaptions[module]}</div>
      <pre className="source-code"><code>{source || "Connect to the API to load source."}</code></pre>
    </>}
  </section>;
}
