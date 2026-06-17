import { useState, useEffect } from 'react';
import { Settings, RefreshCw, CheckCircle2, XCircle, AlertCircle, Cpu, Database, Shield, FlaskConical, Server } from 'lucide-react';
import { api } from '../../lib/api';

type SettingsData = Record<string, unknown>;

interface SectionProps {
  title: string;
  icon: React.ReactNode;
  children: React.ReactNode;
}

function Section({ title, icon, children }: SectionProps) {
  return (
    <div className="rounded-[14px] border border-[#E2E8F0] bg-white p-6 shadow-[0_2px_8px_rgba(15,23,42,0.04)]">
      <div className="flex items-center gap-2 border-b border-[#F1F5F9] pb-4">
        <span className="text-brand-600">{icon}</span>
        <h2 className="text-[15px] font-semibold text-[#0F172A]">{title}</h2>
      </div>
      <dl className="mt-4 space-y-3">
        {children}
      </dl>
    </div>
  );
}

function Row({ label, value, mono = false }: { label: string; value: unknown; mono?: boolean }) {
  const display = typeof value === 'boolean'
    ? (value
        ? <span className="flex items-center gap-1 text-green-600"><CheckCircle2 size={13} />Enabled</span>
        : <span className="flex items-center gap-1 text-red-500"><XCircle size={13} />Disabled</span>)
    : <span className={`text-[12px] font-medium text-[#0F172A] ${mono ? 'font-mono' : ''}`}>{String(value ?? '—')}</span>;

  return (
    <div className="flex items-center justify-between gap-4">
      <dt className="text-[12px] text-[#94A3B8]">{label}</dt>
      <dd className="text-right text-[12px]">{display}</dd>
    </div>
  );
}

function Skeleton() {
  return (
    <div className="space-y-6">
      {[1, 2, 3, 4].map((i) => (
        <div key={i} className="h-[200px] animate-pulse rounded-[14px] bg-[#E2E8F0]" />
      ))}
    </div>
  );
}

export function SettingsPage() {
  const [settings, setSettings] = useState<SettingsData | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  async function load() {
    setIsLoading(true);
    setError(null);
    try {
      const data = await api.getSettings();
      setSettings(data);
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to load settings.');
    } finally {
      setIsLoading(false);
    }
  }

  useEffect(() => { load(); }, []);

  const s = settings;

  return (
    <div className="flex flex-1 flex-col overflow-y-auto bg-[#F7F8FA]">
      <div className="mx-auto w-full max-w-3xl space-y-6 px-8 py-8">

        {/* Header */}
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-[10px] bg-brand-50">
              <Settings size={20} className="text-brand-600" />
            </div>
            <div>
              <h1 className="text-[20px] font-semibold text-[#0F172A]">System Settings</h1>
              <p className="text-[13px] text-[#94A3B8]">Read-only live configuration from environment variables</p>
            </div>
          </div>
          <button
            onClick={load}
            className="flex items-center gap-1.5 rounded-[8px] border border-[#E2E8F0] bg-white px-3 py-1.5 text-[13px] text-[#475569] transition hover:bg-[#F1F5F9]"
          >
            <RefreshCw size={13} />
            Refresh
          </button>
        </div>

        {/* Environment badge */}
        {s && (
          <div className="flex items-center gap-3 rounded-[12px] border border-[#E2E8F0] bg-white px-4 py-3">
            <Server size={15} className="text-[#94A3B8]" />
            <span className="text-[13px] text-[#475569]">
              Environment: <strong className="text-[#0F172A]">{String(s.environment ?? 'unknown')}</strong>
            </span>
            <span className="ml-auto text-[12px] text-[#94A3B8]">v{String(s.version ?? '?')}</span>
          </div>
        )}

        {error && (
          <div className="flex items-center gap-3 rounded-[12px] border border-red-200 bg-red-50 px-4 py-3">
            <AlertCircle size={16} className="text-red-500" />
            <p className="text-[13px] font-medium text-red-700">{error}</p>
          </div>
        )}

        {isLoading ? <Skeleton /> : s && (
          <>
            {/* LLM */}
            <Section title="Language Models" icon={<Cpu size={16} />}>
              <Row label="Primary Model (LLM_MODEL)" value={s.llm_model} mono />
              <Row label="Fast Model (LLM_FAST_MODEL)" value={s.llm_fast_model} mono />
              <Row label="Embedding Model" value={s.embedding_model} mono />
              <Row label="Sparse Embedding (SPLADE)" value={s.sparse_embedding_model} mono />
              <Row label="Reranker Model" value={s.reranker_model} mono />
              <Row label="Vector Dimension" value={s.vector_dim} />
            </Section>

            {/* Databases */}
            <Section title="Databases & Services" icon={<Database size={16} />}>
              <Row label="Qdrant (vector store)" value={s.qdrant_url} mono />
              <Row label="Qdrant Collection" value={s.qdrant_collection} mono />
              <Row label="CLaRa Memory Collection" value={s.qdrant_clara_collection} mono />
              <Row label="OpenSearch (BM25)" value={s.opensearch_url} mono />
              <Row label="OpenSearch Index" value={s.opensearch_index} mono />
              <Row label="Neo4j (graph store)" value={s.neo4j_uri} mono />
              <Row label="Redis (cache + memory)" value={s.redis_url} mono />
            </Section>

            {/* Retrieval */}
            <Section title="Retrieval Configuration" icon={<FlaskConical size={16} />}>
              <Row label="Fusion Method" value={s.fusion_method} />
              <Row label="Top-K Dense" value={s.top_k_dense} />
              <Row label="Top-K Sparse" value={s.top_k_sparse} />
              <Row label="Top-K Graph" value={s.top_k_graph} />
              <Row label="Top-K Rerank" value={s.top_k_rerank} />
              <Row label="Max Retrieval Iterations" value={s.max_retrieval_iterations} />
              <Row label="CLaRa Compression Min Words" value={s.compression_min_words} />
              <Row label="LangGraph Checkpointer" value={s.checkpointer_type} />
            </Section>

            {/* Guardrails */}
            <Section title="Guardrails & Security" icon={<Shield size={16} />}>
              <Row label="Guardrails" value={s.guardrails_enabled} />
              <Row label="PII Detection" value={s.pii_detection_enabled} />
              <Row label="Jailbreak Detection" value={s.jailbreak_detection_enabled} />
              <Row label="Toxicity Threshold" value={`${((s.toxicity_threshold as number) * 100).toFixed(0)}%`} />
              <Row label="API Authentication" value={s.auth_enabled} />
            </Section>

            {/* Evals */}
            <Section title="Evaluation Thresholds" icon={<FlaskConical size={16} />}>
              <Row label="Faithfulness Target" value={`${((s.eval_faithfulness_threshold as number) * 100).toFixed(0)}%`} />
              <Row label="Recall Target" value={`${((s.eval_recall_threshold as number) * 100).toFixed(0)}%`} />
            </Section>
          </>
        )}

        <p className="pb-4 text-center text-[11px] text-[#94A3B8]">
          To change configuration, update the corresponding environment variable and redeploy.
          Secrets (passwords, API keys) are never exposed through this page.
        </p>
      </div>
    </div>
  );
}
