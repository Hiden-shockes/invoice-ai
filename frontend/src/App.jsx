import React, { useCallback, useEffect, useState } from "react";

const api = async (url, opts) => {
  const r = await fetch(url, opts);
  if (!r.ok) {
    let msg = r.statusText;
    try { msg = (await r.json()).detail || msg; } catch {}
    throw new Error(typeof msg === "string" ? msg : JSON.stringify(msg));
  }
  return r.json();
};

const COLORS = { queued: "grey", processing: "blue", completed: "green", needs_review: "amber", failed: "red" };
const FIELDS = ["invoice_number", "invoice_date", "supplier_name", "customer_name", "subtotal", "tax", "total", "currency"];
const NUMS = ["subtotal", "tax", "total"];

function Badge({ status }) {
  return <span className={"badge " + (COLORS[status] || "grey")}>{status}</span>;
}

function Stats({ s }) {
  if (!s) return null;
  const by = s.by_status || {};
  return (
    <div className="stats">
      <div><b>{s.total_documents}</b><span>Documents</span></div>
      <div><b>{by.completed || 0}</b><span>Completed</span></div>
      <div><b>{by.needs_review || 0}</b><span>Needs review</span></div>
      <div><b>{by.failed || 0}</b><span>Failed</span></div>
      <div><b>{s.success_rate_pct ?? "-"}%</b><span>Success rate</span></div>
    </div>
  );
}

function Upload({ onUploaded }) {
  const [files, setFiles] = useState([]);
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState("");

  const send = async () => {
    if (!files.length) return;
    setBusy(true);
    setMsg("");
    try {
      const fd = new FormData();
      files.forEach((f) => fd.append("files", f));
      const res = await api("/api/documents/upload", { method: "POST", body: fd });
      const bad = res.documents.filter((d) => !d.accepted);
      const ok = res.documents.length - bad.length;
      setMsg(ok + " queued" + (bad.length ? ". Rejected: " + bad.map((b) => b.filename + " (" + b.error + ")").join("; ") : ""));
      setFiles([]);
      onUploaded();
    } catch (e) {
      setMsg("Upload failed: " + e.message);
    }
    setBusy(false);
  };

  return (
    <div className="card">
      <h3>Upload documents</h3>
      <input type="file" multiple accept=".pdf,.jpg,.jpeg,.png,.tif,.tiff,.xlsx,.xls,.csv"
        onChange={(e) => setFiles(Array.from(e.target.files))} />
      <p className="muted">{files.length} file(s) selected. PDF, JPG, PNG, TIFF, XLSX, XLS, CSV.</p>
      <button disabled={busy || !files.length} onClick={send}>{busy ? "Uploading..." : "Upload and process"}</button>
      {msg && <p className="note">{msg}</p>}
    </div>
  );
}

function DocList({ docs, selected, onSelect }) {
  if (!docs.length) return <p className="muted">No documents yet.</p>;
  return (
    <div className="list">
      {docs.map((d) => (
        <div key={d.id} className={"row" + (selected === d.id ? " active" : "")} onClick={() => onSelect(d.id)}>
          <div className="grow">
            <b>{d.filename}</b>
            <div className="muted">#{d.id} · {d.file_type} · {d.page_count || 0} pages · {d.invoice_count} invoice(s){d.score !== undefined ? " · score " + d.score : ""}</div>
          </div>
          <Badge status={d.status} />
        </div>
      ))}
    </div>
  );
}



function InvoiceCard({ inv, onSaved }) {
  const [form, setForm] = useState({});
  const [saving, setSaving] = useState(false);
  const [err, setErr] = useState("");

  useEffect(() => {
    const f = {};
    FIELDS.forEach((k) => (f[k] = inv[k] ?? ""));
    setForm(f);
  }, [inv]);

  const issueFields = new Set((inv.validation_issues || []).map((i) => i.field));

  const save = async () => {
    setSaving(true);
    setErr("");
    const body = {};
    FIELDS.forEach((k) => {
      const old = inv[k] ?? "";
      if (String(form[k]) !== String(old)) {
        if (NUMS.includes(k)) body[k] = form[k] === "" ? null : Number(form[k]);
        else body[k] = form[k] === "" ? null : form[k];
      }
    });
    if (!Object.keys(body).length) {
      setErr("Nothing changed");
      setSaving(false);
      return;
    }
    try {
      await api("/api/invoices/" + inv.id, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      onSaved();
    } catch (e) {
      setErr(e.message);
    }
    setSaving(false);
  };

  return (
    <div className="card">
      <div className="between">
        <h3>Invoice #{inv.id} {inv.corrected && <span className="badge blue">corrected</span>}</h3>
        <Badge status={inv.needs_review ? "needs_review" : "completed"} />
      </div>
      <div className="grid">
        {FIELDS.map((k) => (
          <label key={k} className={issueFields.has(k) ? "flag" : ""}>
            {k.replace("_", " ")}
            <input value={form[k] ?? ""} onChange={(e) => setForm({ ...form, [k]: e.target.value })}
              placeholder="not found" />
            {inv.confidence && inv.confidence[k] !== undefined && (
              <small>confidence {Number(inv.confidence[k]).toFixed(2)}</small>
            )}
          </label>
        ))}
      </div>

      {(inv.line_items || []).length > 0 && (
        <table>
          <thead><tr><th>Description</th><th>Qty</th><th>Unit price</th><th>Amount</th></tr></thead>
          <tbody>
            {inv.line_items.map((li, i) => (
              <tr key={i}><td>{li.description}</td><td>{li.quantity}</td><td>{li.unit_price}</td><td>{li.amount}</td></tr>
            ))}
          </tbody>
        </table>
      )}

      {(inv.validation_issues || []).length > 0 && (
        <div className="issues">
          <h4>Validation issues</h4>
          {inv.validation_issues.map((i, n) => (
            <div key={n} className={"issue " + i.severity}>
              <b>{i.code}</b> {i.message}
            </div>
          ))}
        </div>
      )}
      {!(inv.validation_issues || []).length && <p className="ok">All validation checks passed.</p>}

      <button disabled={saving} onClick={save}>{saving ? "Saving..." : "Save corrections"}</button>
      {err && <p className="note">{err}</p>}
    </div>
  );
}

function Detail({ id, onChanged }) {
  const [data, setData] = useState(null);
  const [st, setSt] = useState(null);
  const [err, setErr] = useState("");

  const load = useCallback(async () => {
    try {
      const [r, s] = await Promise.all([api("/api/documents/" + id + "/results"), api("/api/documents/" + id)]);
      setData(r);
      setSt(s);
      setErr("");
    } catch (e) {
      setErr(e.message);
    }
  }, [id]);

  useEffect(() => { setData(null); setSt(null); load(); }, [load]);

  useEffect(() => {
    if (!st || !["queued", "processing"].includes(st.status)) return;
    const t = setInterval(() => { load(); onChanged(); }, 2000);
    return () => clearInterval(t);
  }, [st, load, onChanged]);

  const act = async (url, method) => {
    try {
      await api(url, { method });
      load();
      onChanged();
    } catch (e) {
      setErr(e.message);
    }
  };

  if (err && !data) return <p className="note">{err}</p>;
  if (!data || !st) return <p className="muted">Loading...</p>;

  return (
    <div>
      <div className="card">
        <div className="between">
          <h3>{st.filename}</h3>
          <Badge status={st.status} />
        </div>
        <p className="muted">{st.page_count} pages · read in {st.seconds ?? "-"}s</p>
        {st.error && <div className="issue error">{st.error}</div>}
        {(st.warnings || []).map((w, i) => <div key={i} className="issue warning">{w}</div>)}
        <div className="actions">
          <button onClick={() => act("/api/documents/" + id + "/reprocess", "POST")}>Reprocess</button>
          <button className="danger" onClick={async () => {
            if (window.confirm("Delete this document?")) {
              await act("/api/documents/" + id, "DELETE");
              onChanged(null);
            }
          }}>Delete</button>
        </div>
        <details>
          <summary>Processing history</summary>
          {st.history.map((h, i) => (
            <div key={i} className="muted">{String(h.at).slice(0, 19).replace("T", " ")} · <b>{h.event}</b> {h.detail}</div>
          ))}
        </details>
      </div>
      {data.invoices.map((inv) => (
        <InvoiceCard key={inv.id} inv={inv} onSaved={() => { load(); onChanged(); }} />
      ))}
      {!data.invoices.length && st.status !== "failed" && st.status !== "queued" && st.status !== "processing" && (
        <p className="muted">No invoices found in this document.</p>
      )}
    </div>
  );
}

function Search({ selected, onSelect }) {
  const [q, setQ] = useState("");
  const [mode, setMode] = useState("keyword");
  const [review, setReview] = useState("");
  const [res, setRes] = useState(null);
  const [err, setErr] = useState("");

  const go = async () => {
    setErr("");
    try {
      const p = new URLSearchParams({ mode });
      if (q) p.set("q", q);
      if (review) p.set("needs_review", review);
      const r = await api("/api/search?" + p.toString());
      setRes(r.results);
    } catch (e) {
      setErr(e.message);
    }
  };

  return (
    <div className="card">
      <h3>Search documents</h3>
      <div className="searchbar">
        <input value={q} placeholder="Supplier, invoice number, or a description" onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && go()} />
        <select value={mode} onChange={(e) => setMode(e.target.value)}>
          <option value="keyword">Keyword</option>
          <option value="semantic">Semantic</option>
        </select>
        <select value={review} onChange={(e) => setReview(e.target.value)} disabled={mode === "semantic"}>
          <option value="">All</option>
          <option value="true">Needs review</option>
          <option value="false">Clean</option>
        </select>
        <button onClick={go}>Search</button>
      </div>
      {err && <p className="note">{err}</p>}
      {res && <DocList docs={res} selected={selected} onSelect={onSelect} />}
    </div>
  );
}

export default function App() {
  const [docs, setDocs] = useState([]);
  const [stats, setStats] = useState(null);
  const [selected, setSelected] = useState(null);
  const [tab, setTab] = useState("docs");

  const refresh = useCallback(async (clear) => {
    try {
      const [d, s] = await Promise.all([api("/api/documents"), api("/api/stats")]);
      setDocs(d.documents);
      setStats(s);
    } catch {}
    if (clear === null) setSelected(null);
  }, []);

  useEffect(() => {
    refresh();
    const t = setInterval(refresh, 4000);
    return () => clearInterval(t);
  }, [refresh]);

  return (
    <div className="app">
      <header>
        <h1>AI Document Intelligence</h1>
        <nav>
          <button className={tab === "docs" ? "on" : ""} onClick={() => setTab("docs")}>Documents</button>
          <button className={tab === "search" ? "on" : ""} onClick={() => setTab("search")}>Search</button>
        </nav>
      </header>
      <Stats s={stats} />
      <div className="layout">
        <div>
          <Upload onUploaded={refresh} />
          {tab === "docs" ? (
            <div className="card">
              <h3>Documents</h3>
              <DocList docs={docs} selected={selected} onSelect={setSelected} />
            </div>
          ) : (
            <Search selected={selected} onSelect={setSelected} />
          )}
        </div>
        <div>
          {selected ? <Detail id={selected} onChanged={refresh} /> : <p className="muted">Select a document to see its extracted data.</p>}
        </div>
      </div>
    </div>
  );
}