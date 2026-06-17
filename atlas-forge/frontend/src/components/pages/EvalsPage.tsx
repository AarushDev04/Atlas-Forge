import { useState, useEffect, useCallback } from 'react';
import { BarChart2, Play, RefreshCw, AlertCircle, CheckCircle2, TrendingUp } from 'lucide-react';
import { api } from '../../lib/api';

interface EvalMetrics {
  faithfulness?: number;
  answer_relevancy?: number;
  context_precision?: number;
  context_recall?: number;
  hallucination_score?: number;
  recall_at_k?: number;
  mrr?: number;
  avg_latency_ms?: number;
  total_questions?: number;
  error?: string;
}

interface EvalStatus {
  status: 'idle' | 'running' | 'started';
  results: EvalMetrics | null;
}

function MetricBar({ label, value, good = true }: { label: string; value: number; good?: boolean }) {
  const pct = Math.round(value * 100);
  const color = good
    ? pct >= 80 ? 'bg-green-500' : pct >= 60 ? 'bg-amber-500' : 'bg-red-500'
    : pct <= 30 ? 'bg-green-500' : pct <= 50 ? 'bg-amber-500' : 'bg-red-500';

  return (
    <div>
      <div className="flex items-center justify-between">
        <span className="text-[12px] text-[#475569]">{label}</span>
        <span className="text-[13px] font-semibold tabular-nums text-[#0F172A]">{pct}%</span>
      </div>
      <div className="mt-1.5 h-2 w-full overflow-hidden rounded-full bg-[#F1F5F9]">
        <div className={`h-full rounded-full transition-all duration-500 ${color}`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

function ScoreCard({
  label, value, format = 'pct', goodHigh = true,
}: {
  label: string;
  value: number | undefined;
  format?: 'pct' | 'ms' | 'count';
  goodHigh?: boolean;
}) {
  if (value == null) return null;
  const display =
    format === 'pct' ? `${(value * 100).toFixed(1)}%`
    : format === 'ms' ? `${value.toFixed(0)} ms`
    : value.toLocaleString();

  const pct = format === 'pct' ? value : 0;
  const isGood = goodHigh ? pct >= 0.75 : pct <= 0.25;
  const border = isGood ? 'border-green-200' : pct >= 0.5 ? 'border-amber-200' : 'border-red-200';
  const dot = isGood ? 'bg-green-500' : pct >= 0.5 ? 'bg-amber-500' : 'bg-red-500';

  return (
    <div className={`rounded-[12px] border ${border} bg-white p-4 shadow-[0_2px_8px_rgba(15,23,42,0.04)]`}>
      <div className="flex items-center justify-between">
        <p className="text-[11px] font-medium uppercase tracking-wide text-[#94A3B8]">{label}</p>
        {format === 'pct' && <span className={`h-2 w-2 rounded-full ${dot}`} />}
      </div>
      <p className="mt-2 text-[26px] font-semibold tabular-nums text-[#0F172A]">{display}</p>
    </div>
  );
}

export function EvalsPage() {
  const [evalState, setEvalState] = useState<EvalStatus>({ status: 'idle', results: null });
  const [isLoading, setIsLoading] = useState(true);
  const [isTriggeringRun, setIsTriggeringRun] = useState(false);
  const [limit, setLimit] = useState(50);
  const [error, setError] = useState<string | null>(null);
  const isRunning = evalState.status === 'running' || evalState.status === 'started';

  const poll = useCallback(async () => {
    try {
      const data = await api.evalResults();
      setEvalState(data as EvalStatus);
      setIsLoading(false);
    } catch {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    poll();
    const id = setInterval(poll, isRunning ? 4000 : 30000);
    return () => clearInterval(id);
  }, [poll, isRunning]);

  async function handleTrigger() {
    setError(null);
    setIsTriggeringRun(true);
    try {
      await api.triggerEval(limit);
      setEvalState((prev) => ({ ...prev, status: 'started' }));
      setTimeout(poll, 1000);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to start evaluation.');
    } finally {
      setIsTriggeringRun(false);
    }
  }

  const r = evalState.results as EvalMetrics | null;

  return (
    <div className="flex flex-1 flex-col overflow-y-auto bg-[#F7F8FA]">
      <div className="mx-auto w-full max-w-4xl space-y-6 px-8 py-8">

        {/* Header */}
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-[10px] bg-brand-50">
              <BarChart2 size={20} className="text-brand-600" />
            </div>
            <div>
              <h1 className="text-[20px] font-semibold text-[#0F172A]">Evaluations</h1>
              <p className="text-[13px] text-[#94A3B8]">Ragas + DeepEval quality metrics against golden dataset</p>
            </div>
          </div>
          <button
            onClick={poll}
            className="flex items-center gap-1.5 rounded-[8px] border border-[#E2E8F0] bg-white px-3 py-1.5 text-[13px] text-[#475569] transition hover:bg-[#F1F5F9]"
          >
            <RefreshCw size={13} />
            Refresh
          </button>
        </div>

        {/* Status Banner */}
        {isRunning && (
          <div className="flex items-center gap-3 rounded-[12px] border border-blue-200 bg-blue-50 px-4 py-3">
            <RefreshCw size={16} className="animate-spin text-blue-500" />
            <p className="text-[13px] font-medium text-blue-700">Evaluation suite running — results will appear below when complete…</p>
          </div>
        )}
        {!isRunning && r && !r.error && (
          <div className="flex items-center gap-3 rounded-[12px] border border-green-200 bg-green-50 px-4 py-3">
            <CheckCircle2 size={16} className="text-green-600" />
            <p className="text-[13px] font-medium text-green-700">
              Evaluation complete · {r.total_questions ?? '?'} questions evaluated
            </p>
          </div>
        )}
        {r?.error && (
          <div className="flex items-center gap-3 rounded-[12px] border border-red-200 bg-red-50 px-4 py-3">
            <AlertCircle size={16} className="text-red-500" />
            <p className="text-[13px] font-medium text-red-700">Last run failed: {r.error}</p>
          </div>
        )}

        {/* Score Cards */}
        {r && !r.error && (
          <>
            <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
              <ScoreCard label="Faithfulness" value={r.faithfulness} />
              <ScoreCard label="Answer Relevancy" value={r.answer_relevancy} />
              <ScoreCard label="Context Precision" value={r.context_precision} />
              <ScoreCard label="Context Recall" value={r.context_recall} />
              <ScoreCard label="Recall@K" value={r.recall_at_k} />
              <ScoreCard label="MRR" value={r.mrr} />
              {r.hallucination_score != null && (
                <ScoreCard label="Hallucination" value={r.hallucination_score} goodHigh={false} />
              )}
              {r.avg_latency_ms != null && (
                <ScoreCard label="Avg Latency" value={r.avg_latency_ms} format="ms" goodHigh={false} />
              )}
            </div>

            {/* Metric bars */}
            <div className="rounded-[14px] border border-[#E2E8F0] bg-white p-6 shadow-[0_2px_8px_rgba(15,23,42,0.04)]">
              <div className="flex items-center gap-2">
                <TrendingUp size={16} className="text-brand-600" />
                <h2 className="text-[14px] font-semibold text-[#0F172A]">Score Breakdown</h2>
              </div>
              <div className="mt-5 space-y-5">
                {r.faithfulness != null && <MetricBar label="Faithfulness" value={r.faithfulness} />}
                {r.answer_relevancy != null && <MetricBar label="Answer Relevancy" value={r.answer_relevancy} />}
                {r.context_precision != null && <MetricBar label="Context Precision" value={r.context_precision} />}
                {r.context_recall != null && <MetricBar label="Context Recall" value={r.context_recall} />}
                {r.recall_at_k != null && <MetricBar label="Recall@K" value={r.recall_at_k} />}
                {r.mrr != null && <MetricBar label="MRR" value={r.mrr} />}
              </div>
              <div className="mt-4 flex flex-wrap gap-4 border-t border-[#F1F5F9] pt-4 text-[12px]">
                <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-green-500" />≥ 80% — Strong</span>
                <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-amber-500" />60–79% — Acceptable</span>
                <span className="flex items-center gap-1.5"><span className="h-2 w-2 rounded-full bg-red-500" />{'<'} 60% — Needs improvement</span>
              </div>
            </div>
          </>
        )}

        {isLoading && !r && (
          <div className="grid grid-cols-3 gap-4">
            {[1, 2, 3, 4, 5, 6].map((i) => (
              <div key={i} className="h-[88px] animate-pulse rounded-[12px] bg-[#E2E8F0]" />
            ))}
          </div>
        )}

        {/* Trigger Run */}
        <div className="rounded-[14px] border border-[#E2E8F0] bg-white p-6 shadow-[0_2px_8px_rgba(15,23,42,0.04)]">
          <h2 className="text-[15px] font-semibold text-[#0F172A]">Run Evaluation</h2>
          <p className="mt-1 text-[13px] text-[#94A3B8]">
            Runs the Ragas suite against the golden dataset (<code>evals/datasets/golden_set.json</code>). The job runs in the background — poll for results above.
          </p>
          <div className="mt-5 flex items-end gap-4">
            <div>
              <label className="block text-[12px] font-medium text-[#475569]">Question limit</label>
              <input
                type="number"
                min={1}
                max={500}
                className="mt-1.5 w-24 rounded-[8px] border border-[#E2E8F0] bg-[#F7F8FA] px-3 py-2 text-[13px] text-[#0F172A] outline-none focus:border-brand-400 focus:ring-2 focus:ring-brand-100"
                value={limit}
                onChange={(e) => setLimit(Math.max(1, parseInt(e.target.value) || 50))}
              />
            </div>
            <button
              onClick={handleTrigger}
              disabled={isRunning || isTriggeringRun}
              className="flex items-center gap-2 rounded-[8px] bg-brand-600 px-4 py-2 text-[13px] font-medium text-white transition hover:bg-brand-700 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {isRunning ? (
                <><RefreshCw size={14} className="animate-spin" /> Running…</>
              ) : (
                <><Play size={14} /> Start Eval</>
              )}
            </button>
          </div>
          {error && <p className="mt-3 text-[13px] text-red-600">{error}</p>}
        </div>

        {/* Metrics info */}
        <div className="rounded-[14px] border border-[#E2E8F0] bg-white p-6 shadow-[0_2px_8px_rgba(15,23,42,0.04)]">
          <h2 className="text-[15px] font-semibold text-[#0F172A]">Metric Definitions</h2>
          <dl className="mt-4 space-y-3">
            {[
              { name: 'Faithfulness', desc: 'Fraction of answer claims supported by the retrieved context. Target: ≥ 0.85' },
              { name: 'Answer Relevancy', desc: 'Semantic similarity between the answer and the question. Target: ≥ 0.80' },
              { name: 'Context Precision', desc: 'Fraction of retrieved chunks that are actually relevant. Target: ≥ 0.75' },
              { name: 'Context Recall', desc: 'Fraction of ground-truth evidence that appears in context. Target: ≥ 0.80' },
              { name: 'MRR', desc: 'Mean Reciprocal Rank — how highly the first relevant document is ranked.' },
              { name: 'Recall@K', desc: 'Fraction of questions where at least one relevant document appears in top-K.' },
            ].map(({ name, desc }) => (
              <div key={name} className="flex gap-3">
                <dt className="w-[140px] shrink-0 text-[12px] font-semibold text-[#0F172A]">{name}</dt>
                <dd className="text-[12px] text-[#475569]">{desc}</dd>
              </div>
            ))}
          </dl>
        </div>

      </div>
    </div>
  );
}
