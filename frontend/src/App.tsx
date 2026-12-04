import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import {
  Activity, ArrowDown, BookOpen, Braces, ChevronRight, CircleHelp, Code2, ExternalLink, Info, Layers, LogOut,
  Play, Send, ShieldCheck, Sparkles, X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import Knowledge, { ContractChain, GateLoop } from "./Knowledge";
import Quiz from "./Quiz";
import BookLink from "./BookLink";
import { QrCode } from "lucide-react";
import { PipelineBoard, ResultPanel, stageOrder, useReplayStep } from "./Pipeline";
import { passedStageCount, statusLabel, statusTone } from "./format";
import type { ApiOperation, ContractsDocument, PipelineRun, Provider, Scenario, Session } from "./types";

const knowledgePages = ["About this Project", "From the Book", "Code Explained", "Tools & Frameworks", "Term Glossary", "API Explorer"];
const workspacePages = ["Pipeline Workbench", "Run History"];
const topics = [
  "Multi-agent handoff contracts",
  "Validation gates for model output",
  "Bounded retries in agent pipelines",
];
const scenarioOptions: Scenario[] = [
  "happy", "rate_limited_once", "timeout_once", "researcher_bad_citation", "writer_schema_violation",
  "review_requests_revision", "unknown_outcome", "deadline_exceeded",
];

export default function App() {
  const [page, setPage] = useState("Pipeline Workbench");
  const [key, setKey] = useState("");
  const [keyDraft, setKeyDraft] = useState("");
  const [session, setSession] = useState<Session | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [contracts, setContracts] = useState<ContractsDocument | null>(null);
  const [runs, setRuns] = useState<PipelineRun[]>([]);
  const [selectedId, setSelectedId] = useState("");
  const [topic, setTopic] = useState(topics[0]);
  const [purpose, setPurpose] = useState("Brief the team on how stages hand work over");
  const [provider, setProvider] = useState<Provider>("fixture");
  const [scenario, setScenario] = useState<Scenario>("happy");
  const [deadlineSeconds, setDeadlineSeconds] = useState(30);
  const [maxAttempts, setMaxAttempts] = useState(2);
  const [tokenBudget, setTokenBudget] = useState(20000);
  const [module, setModule] = useState("gates");
  const [source, setSource] = useState("");
  const [operations, setOperations] = useState<ApiOperation[]>([]);
  const [swagger, setSwagger] = useState(false);
  const [latest, setLatest] = useState<PipelineRun | undefined>(undefined);

  const selected = runs.find((run) => run.id === selectedId) ?? runs[0];
  const replayRun = page === "Pipeline Workbench" ? latest : selected;
  const step = useReplayStep(stageOrder.length, replayRun ? `${replayRun.id}-${replayRun.status}` : "none");

  const api = useCallback(async <T,>(path: string, init?: RequestInit): Promise<T> => {
    const response = await fetch(path, {
      ...init,
      headers: { "Content-Type": "application/json", "X-API-Key": key, ...init?.headers },
    });
    const data = await response.json();
    if (!response.ok) throw new Error(`${data.error?.code || response.status}: ${data.error?.message || "Request failed"}`);
    return data;
  }, [key]);

  useEffect(() => {
    if (!session) return;
    let disposed = false;
    void Promise.all([api<ContractsDocument>("/api/v1/contracts"), api<PipelineRun[]>("/api/v1/runs")])
      .then(([document, history]) => {
        if (disposed) return;
        setContracts(document);
        setRuns(history);
        setSelectedId((current) => current || history[0]?.id || "");
      }).catch((failure: unknown) => {
        if (!disposed) setError(failure instanceof Error ? failure.message : "Loading failed");
      });
    return () => { disposed = true; };
  }, [api, session]);

  useEffect(() => {
    if (page !== "Code Explained" || !session) return;
    let disposed = false;
    setSource("");
    api<{ source: string }>(`/api/v1/code/${module}`).then((result) => {
      if (!disposed) setSource(result.source);
    }).catch((failure: unknown) => {
      if (!disposed) setError(failure instanceof Error ? failure.message : "Source loading failed");
    });
    return () => { disposed = true; };
  }, [api, module, page, session]);

  useEffect(() => {
    if (page !== "API Explorer") return;
    let disposed = false;
    api<{ paths: Record<string, Record<string, { summary?: string }>> }>("/openapi.json").then((schema) => {
      if (!disposed) setOperations(Object.entries(schema.paths).flatMap(([path, methods]) =>
        Object.entries(methods).filter(([method]) => ["get", "post"].includes(method))
          .map(([method, operation]) => ({ path, method, summary: operation.summary || path }))));
    }).catch((failure: unknown) => {
      if (!disposed) setError(failure instanceof Error ? failure.message : "OpenAPI loading failed");
    });
    return () => { disposed = true; };
  }, [api, page]);

  const connect = async (event: FormEvent) => {
    event.preventDefault(); setBusy(true); setError("");
    try {
      const response = await fetch("/api/v1/session", { headers: { "X-API-Key": keyDraft } });
      const result = await response.json();
      if (!response.ok) throw new Error(result.error?.message || "Connection failed");
      setKey(keyDraft); setKeyDraft(""); setSession(result);
    } catch (failure) { setError(failure instanceof Error ? failure.message : "Connection failed"); }
    finally { setBusy(false); }
  };

  const run = async () => {
    if (!session) return;
    setBusy(true); setError("");
    try {
      const created = await api<PipelineRun>("/api/v1/runs", {
        method: "POST",
        headers: { "Idempotency-Key": crypto.randomUUID() },
        body: JSON.stringify({
          tenant_id: session.tenant_id, caller_id: session.caller_id, purpose, topic, provider, scenario,
          deadline_ms: Math.round(deadlineSeconds * 1000), max_stage_attempts: maxAttempts, token_budget: tokenBudget,
        }),
      });
      setLatest(created);
      setSelectedId(created.id);
      setRuns((previous) => [created, ...previous.filter((item) => item.id !== created.id)]);
    } catch (failure) { setError(failure instanceof Error ? failure.message : "Run failed"); }
    finally { setBusy(false); }
  };

  const canRun = session !== null && session.role !== "viewer";
  const succeededRuns = runs.filter((item) => item.status === "succeeded").length;
  const nav = (label: string, Icon: LucideIcon, sub = false) => <button key={label}
    className={`nav-item ${page === label ? "active" : ""} ${sub ? "sub" : ""}`}
    aria-current={page === label ? "page" : undefined} onClick={() => setPage(label)}>
    <Icon size={17} /><span>{label}</span>{page === label && <span className="nav-indicator" />}</button>;

  return <div className="app-shell">
    <aside className="sidebar">
      <div className="brand"><div className="brand-icon"><Layers size={23} /></div><div>AGENT<span>ENGINEERING LABS</span></div></div>
      <div className="project-switch"><span className="project-icon">26</span><div>Multi-Agent Pipeline<small>Volume 05 / Project 26</small></div><ChevronRight size={15} /></div>
      <nav aria-label="Main navigation">
        <span className="nav-label">WORKSPACE</span>
        {workspacePages.map((label, index) => nav(label, [Send, QrCode, Activity][index]))}
        <span className="nav-label knowledge-label"><BookOpen size={13} /> KNOWLEDGE BASE</span>
        {knowledgePages.map((label, index) => nav(label, [Info, QrCode, Code2, Layers, BookOpen, Braces][index], true))}
      </nav>
      <div className="sidebar-bottom">
        {nav("Check My Understanding", CircleHelp)}
        <div className="environment"><span className={`connection-dot ${session ? "online" : ""}`} />
          <div>{session ? "Connected workspace" : "Workspace disconnected"}<small>{session ? `${session.tenant_id} · ${session.role}` : "Connect with your API key"}</small></div>
          {session && <button className="icon-button" aria-label="Disconnect" onClick={() => {
            setKey(""); setSession(null); setContracts(null); setRuns([]); setSelectedId(""); setLatest(undefined); setSource("");
          }}><LogOut size={15} /></button>}</div>
      </div>
    </aside>
    <div className="main-shell">
      <header className="topbar"><div>Projects <ChevronRight size={13} /> <span>P26</span><ChevronRight size={13} /><strong>{page}</strong></div>
        <span className="top-label"><ShieldCheck size={14} /> Gated handoffs</span></header>
      <main>
        {error && <div className="error-banner" role="alert">{error}<button aria-label="Dismiss error" onClick={() => setError("")}><X size={16} /></button></div>}
        {!session && <form className="connection-card card" onSubmit={(event) => { void connect(event); }}>
          <div><strong>Connect to your learning workspace</strong><p>Use P26_API_KEY from your local .env. The key stays in memory and is cleared on refresh.</p></div>
          <label className="sr-only" htmlFor="api-key">API key</label>
          <input id="api-key" type="password" autoComplete="off" placeholder="Enter your API key" value={keyDraft} onChange={(event) => setKeyDraft(event.target.value)} required />
          <button className="primary" disabled={busy}>{busy ? "Connecting..." : "Connect"}</button>
        </form>}

        {page === "Pipeline Workbench" && <section className="fade-in">
          <div className="page-title"><div><span className="eyebrow">PROJECT 26 / MULTI-AGENT</span><h1>Run a brief through four gated stages.</h1>
            <p>A planner, a researcher, a writer and a reviewer pass typed artifacts along. Each output must pass its gate before the next stage may use it.</p></div>
            <span className="chapter-tag"><BookOpen size={14} /> Chapter 18</span></div>
          <div className="stat-grid">
            {[["STAGES", "04", "Planner to reviewer", Layers],
              ["HANDOFF CONTRACTS", String(contracts ? Object.keys(contracts.handoffs).length : 0).padStart(2, "0"), "Versioned, typed, extra-forbidden", ShieldCheck],
              ["SUCCEEDED RUNS", String(succeededRuns).padStart(2, "0"), "In your tenant, latest 50", Sparkles],
              ["LATEST GATES PASSED", replayRun ? `${passedStageCount(replayRun)}/4` : "0/4", replayRun ? statusLabel(replayRun.status) : "No run yet", Activity]].map(([label, value, caption, Icon]) => {
                const MetricIcon = Icon as LucideIcon;
                return <article className="stat-card" key={String(label)}><span>{String(label)}<MetricIcon size={16} /></span><strong>{String(value)}</strong><small>{String(caption)}</small></article>;
              })}
          </div>
          <div className="lab-grid">
            <article className="card configuration">
              <div className="card-heading"><div><span className="eyebrow">01 / CONFIGURE AND RUN</span><h2>Research brief</h2></div><Send size={20} className="teal" /></div>
              <label className="purpose-label">Topic<select aria-label="Topic" value={topic} onChange={(event) => setTopic(event.target.value)}>
                {topics.map((item) => <option key={item} value={item}>{item}</option>)}</select></label>
              <label className="purpose-label">Purpose<input aria-label="Purpose" value={purpose} minLength={5} maxLength={200} onChange={(event) => setPurpose(event.target.value)} /></label>
              <div className="form-grid">
                <label>Provider<select aria-label="Provider" value={provider} onChange={(event) => setProvider(event.target.value as Provider)}>
                  <option value="fixture">fixture (offline)</option><option value="azure_openai">azure_openai</option></select></label>
                <label>Injected scenario<select aria-label="Injected scenario" value={scenario} onChange={(event) => setScenario(event.target.value as Scenario)}>
                  {scenarioOptions.map((item) => <option key={item} value={item}>{item}</option>)}</select></label>
                <label>Run deadline (seconds)<input aria-label="Run deadline (seconds)" type="number" min={0.1} max={120} step={0.1} value={deadlineSeconds} onChange={(event) => setDeadlineSeconds(Number(event.target.value))} /></label>
                <label>Attempts per stage<input aria-label="Attempts per stage" type="number" min={1} max={3} value={maxAttempts} onChange={(event) => setMaxAttempts(Number(event.target.value))} /></label>
                <label>Token budget<input aria-label="Token budget" type="number" min={1000} max={200000} value={tokenBudget} onChange={(event) => setTokenBudget(Number(event.target.value))} /></label>
              </div>
              <p className="muted small">{scenario !== "happy" ? "Scenarios need fault injection, which only the fixture provides. Azure is refused before any call." : "Fixture runs are deterministic and offline. Azure needs endpoint and deployment settings; live Azure was not verified."}</p>
              <div className="boundary-note"><ShieldCheck size={15} /><p>The brief is data. Gates and the reviewer decide what passes, whatever the brief says.</p></div>
              <button className="primary send-button" disabled={!canRun || busy || purpose.trim().length < 5} onClick={() => { void run(); }}>
                <Play size={13} /> {busy ? "Running..." : "Run pipeline"}</button>
              {session && session.role === "viewer" && <p className="muted small">Viewer credentials can read runs but not start them.</p>}
            </article>
            <article className="card pipeline-card">
              <div className="card-heading"><div><span className="eyebrow">02 / STAGE REPLAY</span><h2>{replayRun ? `Run ${replayRun.id.slice(0, 8)}` : "No run yet"}</h2></div>
                {replayRun && <span className={`tag tone-${statusTone(replayRun.stages.find((item) => item.status !== "passed")?.status ?? "passed")}`}>{statusLabel(replayRun.status)}</span>}</div>
              {replayRun ? <PipelineBoard run={replayRun} step={step} /> :
                <div className="empty"><Layers size={40} strokeWidth={1.2} /><h3>Nothing run yet.</h3><p>Run the pipeline to watch each stage hand its artifact to the next.</p></div>}
            </article>
          </div>
          {replayRun && step >= stageOrder.length && <ResultPanel run={replayRun} />}
          <div className="section-subheading"><div><span className="eyebrow">ONE RECORD / FOUR STAGES</span><h2>How a handoff is checked</h2></div>
            <button className="text-button" onClick={() => setPage("Code Explained")}>Explore the code <ArrowDown size={14} /></button></div>
          <div className="infographic-row"><ContractChain /><GateLoop /></div>
        </section>}

        {page === "Run History" && <section className="fade-in">
          <div className="section-heading"><span className="eyebrow">OBSERVE / VERIFY / AUDIT</span><h1>Run History</h1>
            <p>Latest 50 runs in your tenant. Select a row to inspect every stage record.</p></div>
          <div className="history-layout">
            <div className="card history-table">{runs.length === 0 ? <div className="empty"><Activity /><h3>No runs yet</h3><p>Run the pipeline in the workbench.</p></div> :
              <table><thead><tr><th>Run</th><th>Topic</th><th>Gates</th><th>Status</th></tr></thead><tbody>{runs.map((item) => <tr key={item.id}>
                <td><button className="text-button" onClick={() => setSelectedId(item.id)}>{item.id.slice(0, 8)}</button><small>{new Date(item.created_at).toLocaleTimeString()}</small></td>
                <td>{item.topic}<small>{item.provider} · {item.scenario}</small></td>
                <td>{passedStageCount(item)}/4</td><td><span className={`status status-${item.status}`}><span />{statusLabel(item.status)}</span></td>
              </tr>)}</tbody></table>}</div>
            {selected ? <div className="history-detail">
              <article className="card"><h2>Stage records</h2><PipelineBoard run={selected} step={stageOrder.length} /></article>
              <ResultPanel run={selected} />
              <article className="card"><h2>Audit events</h2><ol className="evidence-list">{selected.audit.map((event, index) =>
                <li key={`${event.action}-${index}`}><span className="step-check">{index + 1}</span><div><code>{event.action}</code> {event.resource} · {event.outcome}</div></li>)}</ol></article>
            </div> : null}
          </div>
        </section>}

        {page === "API Explorer" && <section className="fade-in">
          <div className="page-title"><div><span className="eyebrow">VERSIONED CONTRACTS / OPENAPI 3.1</span><h1>API Explorer</h1><p>Every endpoint below is loaded from the running backend's OpenAPI schema.</p></div>
            <a className="secondary" href="/docs" target="_blank" rel="noreferrer">Open Swagger <ExternalLink size={14} /></a></div>
          <div className="notice">Send X-API-Key on protected routes. POST /api/v1/runs also requires Idempotency-Key. Tenant and caller must match the credential. Swagger authorization is separate and is not persisted.</div>
          <div className="api-list">{operations.map((operation) => <article className="card api-row" key={`${operation.method}${operation.path}`}>
            <span className={`http-method ${operation.method}`}>{operation.method.toUpperCase()}</span><div><code>{operation.path}</code><p>{operation.summary}</p></div><Braces size={18} className="muted" />
          </article>)}</div>
          <button className="primary" onClick={() => setSwagger(!swagger)}>{swagger ? "Hide" : "Show"} interactive Swagger <ArrowDown size={15} /></button>
          {swagger && <iframe className="swagger-frame" title="Interactive Swagger API documentation" src="/docs" />}
          <div className="knowledge-grid api-examples">
            <article className="card"><h2>Error codes</h2>
              <table className="taxonomy"><thead><tr><th>Code</th><th>HTTP</th><th>Meaning</th></tr></thead><tbody>{Object.entries(contracts?.error_codes ?? {}).map(([code, entry]) =>
                <tr key={code}><td><code>{code}</code></td><td>{entry.status}</td><td>{entry.meaning}</td></tr>)}</tbody></table></article>
            <article className="card"><h2>Run failure codes</h2>
              <table className="taxonomy"><thead><tr><th>Code</th><th>Meaning</th></tr></thead><tbody>{Object.entries(contracts?.failure_codes ?? {}).map(([code, meaning]) =>
                <tr key={code}><td><code>{code}</code></td><td>{meaning}</td></tr>)}</tbody></table></article>
            <article className="card"><h2>Create a run</h2><pre>{JSON.stringify({
              tenant_id: session?.tenant_id || "learning-lab", caller_id: session?.caller_id || "local-engineer",
              purpose: "Brief the team on handoffs", topic: "Multi-agent handoff contracts", provider: "fixture",
              scenario: "researcher_bad_citation", deadline_ms: 30000, max_stage_attempts: 2, token_budget: 20000,
            }, null, 2)}</pre></article>
          </div>
        </section>}

        {knowledgePages.filter((label) => label !== "API Explorer" && label !== "From the Book").includes(page) &&
          <Knowledge page={page} module={module} setModule={setModule} source={source} />}
        {page === "From the Book" && <BookLink />}
        {page === "Check My Understanding" && <Quiz />}
        <footer><span>P26 / Multi-Agent Pipeline</span><span>Learning project. Fixture by default. No production certification.</span></footer>
      </main>
    </div>
  </div>;
}
