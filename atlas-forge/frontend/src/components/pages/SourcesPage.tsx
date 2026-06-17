import { useState, useEffect, useCallback } from 'react';
import { Database, RefreshCw, Play, CheckCircle2, Clock, AlertCircle, ChevronDown } from 'lucide-react';
import { api } from '../../lib/api';

interface IngestResult {
  chunks_indexed?: number;
  documents_processed?: number;
  neo4j_entities?: number;
  neo4j_edges?: number;
  clara_memories?: number;
  elapsed_s?: number;
  error?: string;
}

interface IngestStatus {
  running: boolean;
  last_result: IngestResult | null;
}

const CHUNK_STRATEGIES = ['recursive', 'fixed', 'semantic', 'agentic'] as const;

function StatCard({ label, value, unit }: { label: string; value: string | number; unit?: string }) {
  return (
    <div className="rounded-[12px] border border-[#E2E8F0] bg-white p-4 shadow-[0_2px_8px_rgba(15,23,42,0.04)]">
      <p className="text-[11px] font-medium uppercase tracking-wide text-[#94A3B8]">{label}</p>
      <p className="mt-1.5 text-[26px] font-semibold tabular-nums text-[#0F172A]">
        {typeof value === 'number' ? value.toLocaleString() : value}
        {unit && <span className="ml-1 text-[13px] font-normal text-[#94A3B8]">{unit}</span>}
      </p>
    </div>
  );
}

export function SourcesPage() {
  const [status, setStatus] = useState<IngestStatus>({ running: false, last_result: null });
  const [isLoading, setIsLoading] = useState(true);
  const [isTriggeringIngest, setIsTriggeringIngest] = useState(false);
  const [sourceDir, setSourceDir] = useState('datasets');
  const [chunkStrategy, setChunkStrategy] = useState<typeof CHUNK_STRATEGIES[number]>('recursive');
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);

  const poll = useCallback(async () => {
    try {
      const data = await api.ingestStatus();
      setStatus(data as IngestStatus);
      setIsLoading(false);
    } catch {
      setIsLoading(false);
    }
  }, []);

  useEffect(() => {
    poll();
    const id = setInterval(poll, status.running ? 3000 : 15000);
    return () => clearInterval(id);
  }, [poll, status.running]);

  async function handleTrigger() {
    setErrorMsg(null);
    setSuccessMsg(null);
    setIsTriggeringIngest(true);
    try {
      await api.triggerIngest({ source_dir: sourceDir, chunk_strategy: chunkStrategy });
      setSuccessMsg('Ingestion pipeline started. Stats will update automatically.');
      poll();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to start ingestion.');
    } finally {
      setIsTriggeringIngest(false);
    }
  }

  const result = status.last_result;

  return (
    <div className="flex flex-1 flex-col overflow-y-auto bg-[#F7F8FA]">
      <div className="mx-auto w-full max-w-4xl space-y-6 px-8 py-8">

        {/* Header */}
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-[10px] bg-brand-50">
              <Database size={20} className="text-brand-600" />
            </div>
            <div>
              <h1 className="text-[20px] font-semibold text-[#0F172A]">Data Sources</h1>
              <p className="text-[13px] text-[#94A3B8]">Corpus ingestion and indexing health</p>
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
        {status.running && (
          <div className="flex items-center gap-3 rounded-[12px] border border-blue-200 bg-blue-50 px-4 py-3">
            <RefreshCw size={16} className="animate-spin text-blue-500" />
            <p className="text-[13px] font-medium text-blue-700">Ingestion pipeline is running…</p>
          </div>
        )}
        {!status.running && result && !result.error && (
          <div className="flex items-center gap-3 rounded-[12px] border border-green-200 bg-green-50 px-4 py-3">
            <CheckCircle2 size={16} className="text-green-600" />
            <p className="text-[13px] font-medium text-green-700">
              Last ingestion completed in {result.elapsed_s?.toFixed(1) ?? '?'}s
            </p>
          </div>
        )}
        {!status.running && result?.error && (
          <div className="flex items-center gap-3 rounded-[12px] border border-red-200 bg-red-50 px-4 py-3">
            <AlertCircle size={16} className="text-red-500" />
            <p className="text-[13px] font-medium text-red-700">Last run failed: {result.error}</p>
          </div>
        )}

        {/* Stats Grid */}
        {result && !result.error && (
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3">
            {result.documents_processed != null && (
              <StatCard label="Documents Processed" value={result.documents_processed} />
            )}
            {result.chunks_indexed != null && (
              <StatCard label="Chunks Indexed" value={result.chunks_indexed} />
            )}
            {result.neo4j_entities != null && (
              <StatCard label="Graph Entities" value={result.neo4j_entities} />
            )}
            {result.neo4j_edges != null && (
              <StatCard label="Graph Edges" value={result.neo4j_edges} />
            )}
            {result.clara_memories != null && (
              <StatCard label="CLaRa Memories" value={result.clara_memories} />
            )}
            {result.elapsed_s != null && (
              <StatCard label="Ingestion Time" value={result.elapsed_s.toFixed(1)} unit="s" />
            )}
          </div>
        )}

        {isLoading && !result && (
          <div className="grid grid-cols-3 gap-4">
            {[1, 2, 3].map((i) => (
              <div key={i} className="h-[80px] animate-pulse rounded-[12px] bg-[#E2E8F0]" />
            ))}
          </div>
        )}

        {/* Trigger Ingestion */}
        <div className="rounded-[14px] border border-[#E2E8F0] bg-white p-6 shadow-[0_2px_8px_rgba(15,23,42,0.04)]">
          <h2 className="text-[15px] font-semibold text-[#0F172A]">Trigger Ingestion</h2>
          <p className="mt-1 text-[13px] text-[#94A3B8]">
            Run the full ingestion pipeline: chunk → embed → index into Qdrant, OpenSearch, Neo4j, and CLaRa memory.
          </p>
          <div className="mt-5 grid gap-4 sm:grid-cols-2">
            <div>
              <label className="block text-[12px] font-medium text-[#475569]">Source Directory</label>
              <input
                className="mt-1.5 w-full rounded-[8px] border border-[#E2E8F0] bg-[#F7F8FA] px-3 py-2 text-[13px] text-[#0F172A] outline-none focus:border-brand-400 focus:ring-2 focus:ring-brand-100"
                value={sourceDir}
                onChange={(e) => setSourceDir(e.target.value)}
                placeholder="datasets"
              />
            </div>
            <div>
              <label className="block text-[12px] font-medium text-[#475569]">Chunk Strategy</label>
              <div className="relative mt-1.5">
                <select
                  className="w-full appearance-none rounded-[8px] border border-[#E2E8F0] bg-[#F7F8FA] px-3 py-2 text-[13px] text-[#0F172A] outline-none focus:border-brand-400 focus:ring-2 focus:ring-brand-100"
                  value={chunkStrategy}
                  onChange={(e) => setChunkStrategy(e.target.value as typeof CHUNK_STRATEGIES[number])}
                >
                  {CHUNK_STRATEGIES.map((s) => (
                    <option key={s} value={s}>{s}</option>
                  ))}
                </select>
                <ChevronDown size={14} className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-[#94A3B8]" />
              </div>
            </div>
          </div>

          {errorMsg && (
            <p className="mt-3 text-[13px] text-red-600">{errorMsg}</p>
          )}
          {successMsg && (
            <p className="mt-3 text-[13px] text-green-600">{successMsg}</p>
          )}

          <button
            onClick={handleTrigger}
            disabled={status.running || isTriggeringIngest}
            className="mt-5 flex items-center gap-2 rounded-[8px] bg-brand-600 px-4 py-2 text-[13px] font-medium text-white transition hover:bg-brand-700 disabled:cursor-not-allowed disabled:opacity-50"
          >
            {status.running ? (
              <><RefreshCw size={14} className="animate-spin" /> Running…</>
            ) : (
              <><Play size={14} /> Run Ingestion</>
            )}
          </button>
        </div>

        {/* Pipeline Steps */}
        <div className="rounded-[14px] border border-[#E2E8F0] bg-white p-6 shadow-[0_2px_8px_rgba(15,23,42,0.04)]">
          <h2 className="text-[15px] font-semibold text-[#0F172A]">Pipeline Steps</h2>
          <ol className="mt-4 space-y-3">
            {[
              { step: '1', label: 'Load documents', sub: 'Unstructured, PDFs, JSON, Markdown' },
              { step: '2', label: 'Chunk', sub: 'Recursive / semantic / fixed / agentic' },
              { step: '3', label: 'Deduplicate', sub: 'MinHash LSH + exact SHA-256' },
              { step: '4', label: 'Embed (dense + sparse)', sub: 'sentence-transformers + SPLADE' },
              { step: '5', label: 'Index into Qdrant', sub: 'Dense + sparse hybrid vectors' },
              { step: '6', label: 'Index into OpenSearch', sub: 'BM25 with English analyzer' },
              { step: '7', label: 'Extract entities → Neo4j', sub: 'LLM entity + relation extraction' },
              { step: '8', label: 'Encode CLaRa memories', sub: '~4× compressed memory index' },
            ].map(({ step, label, sub }) => (
              <li key={step} className="flex items-start gap-3">
                <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-full bg-brand-50 text-[11px] font-semibold text-brand-600">{step}</span>
                <div>
                  <p className="text-[13px] font-medium text-[#0F172A]">{label}</p>
                  <p className="text-[12px] text-[#94A3B8]">{sub}</p>
                </div>
              </li>
            ))}
          </ol>
        </div>

      </div>
    </div>
  );
}
