"use client";

const pct = (x) => `${Math.round(x * 100)}%`;

function Meter({ label, value, tone }) {
  return (
    <div className={`meter ${tone}`}>
      <div className="meter-top">
        <span>{label}</span>
        <span className="num big">{pct(value)}</span>
      </div>
      <div className="track" role="meter" aria-label={label} aria-valuemin={0} aria-valuemax={1} aria-valuenow={value}>
        <div className="fill" style={{ transform: `scaleX(${Math.min(Math.max(value, 0), 1)})` }} />
      </div>
    </div>
  );
}

export default function Verdict({ status, result, error, onRetry, elapsed }) {
  return (
    <section className="verdict" data-testid="verdict" aria-live="polite" aria-busy={status === "loading"}>
      {status === "idle" && (
        <div className="empty">
          <span className="pin" aria-hidden="true" />
          <p>Pick an incident or paste logs to begin.</p>
        </div>
      )}
      {status === "loading" && (
        <p className="loading" role="status">
          Analyzing, {elapsed}s elapsed. The agent retrieves runbooks, then makes up to 5 query_logs calls.
        </p>
      )}
      {status === "error" && (
        <div className="error-slip" role="alert">
          <p>{error}</p>
          <button className="btn" onClick={onRetry}>Retry</button>
        </div>
      )}
      {status === "done" && result && (
        <>
          <p className="muted small">Incident {result.incident_id}</p>
          <h2 className="headline">{result.abstain ? "Unresolved" : result.root_cause_id.replaceAll("_", " ")}</h2>
          {result.abstain && (
            <p className="stamp" role="status">
              unresolved{result.failure_reason ? `: ${result.failure_reason}` : ` (model suggests ${result.root_cause_id.replaceAll("_", " ")})`}
            </p>
          )}
          <p className="explain">{result.explanation}</p>
          <p className="fix"><strong>Fix.</strong> {result.fix || "No fix proposed."}</p>
          <div className="meters">
            <Meter label="Stated by model" value={result.signals.model_conf} tone="claim" />
            <Meter label="Runbook evidence" value={result.signals.evidence_score} tone="evidence" />
            <Meter label={result.calibrated ? "Calibrated" : "Calibrated (no calibrator yet)"} value={result.signals.final_conf} tone="truth" />
          </div>
          <p className="muted small">
            Verified citations: <span className="num">{pct(result.signals.citation_rate)}</span>
            {result.threshold != null && <> · abstain threshold <span className="num">{pct(result.threshold)}</span></>}
          </p>
          {result.warning && <p className="warn" role="alert">{result.warning}</p>}
        </>
      )}
    </section>
  );
}
