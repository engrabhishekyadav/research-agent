import { useEffect, useRef, useState } from "react";
import ReactMarkdown from "react-markdown";
import "./App.css";

// Where the FastAPI server runs. Open this UI at http://localhost:5173
// (the server only allows that origin and http://localhost:3000).
const API = "http://127.0.0.1:8000";

const STAGES = ["Plan", "Approve", "Research", "Reflect", "Report", "Verify"];

async function api(path, options = {}) {
  const res = await fetch(API + path, {
    headers: { "Content-Type": "application/json" },
    ...options,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail);
    } catch {
      /* keep the status text */
    }
    throw new Error(detail);
  }
  return res.json();
}

// The report's "Sources" lines look like "[1] Title - https://...".
// Turn them into a bullet list with clickable links.
function prepareMarkdown(md) {
  return md
    .split("\n")
    .map((line) =>
      /^\[\d+\]\s/.test(line) ? "- " + line.replace(/(https?:\/\/\S+)/, "[$1]($1)") : line
    )
    .join("\n");
}

function Stepper({ stage }) {
  return (
    <ol className="stepper">
      {STAGES.map((name, i) => (
        <li key={name} className={i < stage ? "done" : i === stage ? "active" : ""}>
          {name}
        </li>
      ))}
    </ol>
  );
}

function ApprovalPanel({ plan, setPlan, onApprove }) {
  const change = (i, value) => setPlan(plan.map((q, j) => (j === i ? value : q)));
  const remove = (i) => setPlan(plan.filter((_, j) => j !== i));
  const add = () => setPlan([...plan, ""]);

  return (
    <section className="card approval">
      <h3>Review the research plan</h3>
      <p className="hint">Edit, remove or add questions (maximum 6), then approve.</p>
      {plan.map((q, i) => (
        <div className="row" key={i}>
          <textarea rows={2} value={q} onChange={(e) => change(i, e.target.value)} />
          <button className="ghost" onClick={() => remove(i)} title="Remove this question">
            ✕
          </button>
        </div>
      ))}
      <div className="actions">
        <button className="ghost" onClick={add} disabled={plan.length >= 6}>
          + Add question
        </button>
        <button onClick={onApprove}>Approve and continue</button>
      </div>
    </section>
  );
}

function VerificationCard({ counts }) {
  const supported = counts.supported || 0;
  const partial = counts.partial || 0;
  const unsupported = counts.unsupported || 0;
  const uncited = counts.uncited_claim || 0;
  const factual = supported + partial + unsupported + uncited;
  if (!factual) return null;
  const pct = (n) => Math.round((100 * n) / factual);

  return (
    <section className="card verification">
      <div className="big">{pct(supported)}%</div>
      <div>
        <strong>of {factual} factual sentences fully supported</strong> by their cited source
        <div className="hint">
          {pct(supported + partial)}% fully or partly · {supported} supported · {partial} partly ·{" "}
          {unsupported} unsupported · {uncited} uncited
        </div>
        <div className="hint">Checked automatically by an LLM, so spot-check important claims.</div>
      </div>
    </section>
  );
}

export default function App() {
  const [topic, setTopic] = useState("Rooftop solar adoption for households in India");
  const [requireApproval, setRequireApproval] = useState(true);
  const [runId, setRunId] = useState(null);
  const [log, setLog] = useState([]);
  const [stage, setStage] = useState(-1);
  const [progress, setProgress] = useState({ done: 0, total: 0 });
  const [plan, setPlan] = useState([]);
  const [awaiting, setAwaiting] = useState(false);
  const [report, setReport] = useState("");
  const [verification, setVerification] = useState(null);
  const [error, setError] = useState("");
  const [unfinished, setUnfinished] = useState(false);
  const [history, setHistory] = useState([]);
  const sourceRef = useRef(null);

  async function loadHistory() {
    try {
      setHistory(await api("/runs"));
    } catch {
      /* the server may be offline */
    }
  }

  useEffect(() => {
    loadHistory();
    return () => sourceRef.current?.close();
  }, []);

  function resetView() {
    setLog([]);
    setStage(-1);
    setProgress({ done: 0, total: 0 });
    setPlan([]);
    setAwaiting(false);
    setReport("");
    setVerification(null);
    setError("");
    setUnfinished(false);
  }

  // Open the live event stream of a run. The server replays the whole history first,
  // so we start from a clean slate and rebuild the view from the events.
  function connect(id, approvalRequired = true) {
    sourceRef.current?.close();
    setLog([]);
    setProgress({ done: 0, total: 0 });
    setAwaiting(false);
    setStage(-1);

    const source = new EventSource(`${API}/runs/${id}/events`);
    sourceRef.current = source;

    const addLog = (text) => setLog((lines) => [...lines, text]);
    const on = (type, handler) =>
      source.addEventListener(type, (e) => handler(JSON.parse(e.data)));

    on("status", (d) => {
      setStage((s) => Math.max(s, 0));
      addLog(`status: ${d.status}`);
    });
    on("plan", (d) => {
      setPlan(d.sub_questions);
      setProgress({ done: 0, total: d.sub_questions.length });
      setStage(approvalRequired ? 1 : 2);
      addLog(`plan ready: ${d.sub_questions.length} questions`);
    });
    on("approval_needed", (d) => {
      setPlan(d.sub_questions);
      setAwaiting(true);
      setStage(1);
      addLog("waiting for your approval");
    });
    on("plan_approved", (d) => {
      setPlan(d.sub_questions);
      setAwaiting(false);
      setProgress({ done: 0, total: d.sub_questions.length });
      setStage(2);
      addLog(`plan approved (${d.sub_questions.length} questions)`);
    });
    on("research_done", (d) => {
      setProgress((p) => ({ ...p, done: p.done + 1 }));
      setStage((s) => Math.max(s, 2));
      addLog(`researched (${d.sources} sources): ${d.question}`);
    });
    on("reflect", (d) => {
      if (d.gaps.length) {
        setProgress((p) => ({ ...p, total: p.total + d.gaps.length }));
        setStage(2);
        addLog(`reflect: ${d.gaps.length} gap(s) found, researching them`);
      } else {
        setStage(4);
        addLog("reflect: nothing more to research");
      }
    });
    on("report_drafted", () => {
      setStage(5);
      addLog("report drafted, now fact-checking it");
    });
    on("verification_done", () => addLog("verification done"));
    on("done", (d) => {
      setReport(d.report);
      setVerification(d.verification);
      setStage(6);
      addLog("done");
      source.close();
      loadHistory();
    });
    on("run_error", (d) => {
      setError(d.message);
      source.close();
      loadHistory();
    });
  }

  async function start() {
    resetView();
    try {
      const res = await api("/runs", {
        method: "POST",
        body: JSON.stringify({ topic, require_approval: requireApproval }),
      });
      setRunId(res.run_id);
      connect(res.run_id, requireApproval);
      loadHistory();
    } catch (e) {
      setError(e.message);
    }
  }

  async function approve() {
    const questions = plan.map((q) => q.trim()).filter(Boolean);
    if (!questions.length) {
      setError("Keep at least one question.");
      return;
    }
    setError("");
    try {
      await api(`/runs/${runId}/approve`, {
        method: "POST",
        body: JSON.stringify({ sub_questions: questions }),
      });
      setAwaiting(false);
      const src = sourceRef.current;
      if (!src || src.readyState === EventSource.CLOSED) connect(runId);
    } catch (e) {
      setError(e.message);
    }
  }

  async function resume() {
    try {
      await api(`/runs/${runId}/resume`, { method: "POST" });
      setUnfinished(false);
      connect(runId);
    } catch (e) {
      setError(e.message);
    }
  }

  async function openRun(id) {
    sourceRef.current?.close();
    resetView();
    setRunId(id);
    try {
      const info = await api(`/runs/${id}`);
      setTopic(info.topic || "");
      if (info.status === "done") {
        setReport(info.report);
        setVerification(info.verification);
        setStage(6);
      } else if (info.status === "unfinished") {
        setUnfinished(true);
      } else {
        connect(id); // running, queued or waiting for approval
      }
    } catch (e) {
      setError(e.message);
    }
  }

  return (
    <div className="layout">
      <aside className="sidebar">
        <div className="side-head">
          <h2>Past runs</h2>
          <button className="ghost small" onClick={loadHistory}>
            Refresh
          </button>
        </div>
        {history.length === 0 && <p className="hint">No runs yet.</p>}
        <ul className="history">
          {history.map((r) => (
            <li
              key={r.run_id}
              className={r.run_id === runId ? "active" : ""}
              onClick={() => openRun(r.run_id)}
            >
              <span className="topic">{r.topic}</span>
              <span className={`badge ${r.status}`}>{r.status.replace("_", " ")}</span>
            </li>
          ))}
        </ul>
      </aside>

      <main className="main">
        <h1>Research Agent</h1>
        <p className="hint">
          Plans, researches in parallel, reviews its own work, writes a cited report, then
          fact-checks it.
        </p>

        <div className="form">
          <input
            value={topic}
            onChange={(e) => setTopic(e.target.value)}
            placeholder="What should I research?"
          />
          <button onClick={start} disabled={topic.trim().length < 3}>
            Start research
          </button>
        </div>
        <label className="check">
          <input
            type="checkbox"
            checked={requireApproval}
            onChange={(e) => setRequireApproval(e.target.checked)}
          />
          Ask me to approve the plan first
        </label>

        {error && <div className="error">{error}</div>}

        {stage >= 0 && <Stepper stage={stage} />}

        {progress.total > 0 && stage >= 2 && stage < 6 && (
          <div className="progress">
            <progress max={progress.total} value={Math.min(progress.done, progress.total)} />
            <span>
              researched {progress.done} of {progress.total}
            </span>
          </div>
        )}

        {awaiting && <ApprovalPanel plan={plan} setPlan={setPlan} onApprove={approve} />}

        {unfinished && (
          <div className="card notice">
            This run did not finish. <button onClick={resume}>Resume it</button>
          </div>
        )}

        {log.length > 0 && (
          <details className="card" open={!report}>
            <summary>Activity ({log.length})</summary>
            <ul className="log">
              {log.map((line, i) => (
                <li key={i}>{line}</li>
              ))}
            </ul>
          </details>
        )}

        {verification && <VerificationCard counts={verification} />}

        {report && (
          <article className="report">
            <ReactMarkdown
              components={{
                a: (props) => <a {...props} target="_blank" rel="noreferrer" />,
              }}
            >
              {prepareMarkdown(report)}
            </ReactMarkdown>
          </article>
        )}
      </main>
    </div>
  );
}