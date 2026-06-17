import React, { useState, useRef, useEffect } from "react";
import { v4 as uuidv4 } from "uuid";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { sendQuery, submitFeedback } from "./api";
import type { Message, Citation } from "./types";
import clsx from "clsx";

const SOURCE_COLORS: Record<string, string> = {
  incident: "bg-red-900/40 text-red-300 border-red-700",
  wiki: "bg-blue-900/40 text-blue-300 border-blue-700",
  runbook: "bg-green-900/40 text-green-300 border-green-700",
  policy: "bg-yellow-900/40 text-yellow-300 border-yellow-700",
  ticket: "bg-purple-900/40 text-purple-300 border-purple-700",
  product_doc: "bg-indigo-900/40 text-indigo-300 border-indigo-700",
};

function CitationCard({ c }: { c: Citation }) {
  const colorClass = SOURCE_COLORS[c.source] || "bg-gray-800 text-gray-300 border-gray-600";
  return (
    <div className={clsx("border rounded-lg p-3 text-xs", colorClass)}>
      <div className="flex items-center gap-2 mb-1">
        <span className="font-semibold uppercase tracking-wide text-[10px]">{c.source}</span>
        <span className="text-gray-400">·</span>
        <span className="text-gray-400">{c.department}</span>
        <span className="ml-auto opacity-60">{(c.score * 100).toFixed(0)}%</span>
      </div>
      <div className="font-medium mb-1 truncate">{c.title}</div>
      <div className="opacity-75 leading-relaxed line-clamp-2">{c.excerpt}</div>
    </div>
  );
}

function ConfidenceBadge({ value }: { value: number }) {
  const pct = Math.round(value * 100);
  const color =
    pct >= 80 ? "text-green-400" : pct >= 50 ? "text-yellow-400" : "text-red-400";
  return (
    <span className={clsx("text-xs font-mono", color)}>
      {pct}% confident
    </span>
  );
}

function QueryTypeBadge({ type }: { type: string }) {
  const colors: Record<string, string> = {
    simple: "bg-gray-700 text-gray-300",
    multi_hop: "bg-blue-900 text-blue-200",
    graph_heavy: "bg-violet-900 text-violet-200",
    policy_sensitive: "bg-yellow-900 text-yellow-200",
    tool_required: "bg-orange-900 text-orange-200",
  };
  return (
    <span className={clsx("text-[10px] px-2 py-0.5 rounded font-mono uppercase", colors[type] || "bg-gray-700 text-gray-300")}>
      {type.replace("_", " ")}
    </span>
  );
}

function FeedbackButtons({
  message,
  conversationId,
  onFeedback,
}: {
  message: Message;
  conversationId: string;
  onFeedback: (id: string, rating: "up" | "down") => void;
}) {
  const [submitting, setSubmitting] = useState(false);

  async function handle(rating: "up" | "down") {
    if (message.feedback || submitting) return;
    setSubmitting(true);
    try {
      await submitFeedback({
        conversationId,
        traceId: message.trace_id ?? null,
        question: "",
        answer: message.content,
        rating,
      });
      onFeedback(message.id, rating);
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div className="flex items-center gap-1 mt-2">
      <button
        onClick={() => handle("up")}
        disabled={!!message.feedback || submitting}
        className={clsx(
          "p-1.5 rounded text-sm transition-colors",
          message.feedback === "up"
            ? "bg-green-800 text-green-300"
            : "hover:bg-gray-700 text-gray-500 hover:text-gray-300"
        )}
        title="Helpful"
      >
        ▲
      </button>
      <button
        onClick={() => handle("down")}
        disabled={!!message.feedback || submitting}
        className={clsx(
          "p-1.5 rounded text-sm transition-colors",
          message.feedback === "down"
            ? "bg-red-900 text-red-300"
            : "hover:bg-gray-700 text-gray-500 hover:text-gray-300"
        )}
        title="Not helpful"
      >
        ▼
      </button>
      {message.latency_ms && (
        <span className="ml-2 text-[10px] text-gray-600 font-mono">
          {Math.round(message.latency_ms)}ms
        </span>
      )}
    </div>
  );
}

function AssistantMessage({
  message,
  conversationId,
  onFeedback,
}: {
  message: Message;
  conversationId: string;
  onFeedback: (id: string, rating: "up" | "down") => void;
}) {
  const [citationsOpen, setCitationsOpen] = useState(false);

  return (
    <div className="flex gap-3 group">
      <div className="w-7 h-7 rounded-full bg-brand-600 flex items-center justify-center text-xs font-bold shrink-0 mt-0.5">
        AF
      </div>
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2 mb-1.5">
          {message.query_type && <QueryTypeBadge type={message.query_type} />}
          {message.confidence !== undefined && <ConfidenceBadge value={message.confidence} />}
        </div>
        <div className="prose prose-invert prose-sm max-w-none text-gray-200 leading-relaxed">
          <ReactMarkdown remarkPlugins={[remarkGfm]}>{message.content}</ReactMarkdown>
        </div>

        {message.citations && message.citations.length > 0 && (
          <div className="mt-3">
            <button
              onClick={() => setCitationsOpen(!citationsOpen)}
              className="text-xs text-gray-500 hover:text-gray-300 flex items-center gap-1 transition-colors"
            >
              <span>{citationsOpen ? "▾" : "▸"}</span>
              {message.citations.length} source{message.citations.length !== 1 ? "s" : ""}
            </button>
            {citationsOpen && (
              <div className="mt-2 grid grid-cols-1 sm:grid-cols-2 gap-2">
                {message.citations.map((c) => (
                  <CitationCard key={c.chunk_id} c={c} />
                ))}
              </div>
            )}
          </div>
        )}

        <FeedbackButtons
          message={message}
          conversationId={conversationId}
          onFeedback={onFeedback}
        />
      </div>
    </div>
  );
}

const EXAMPLE_QUERIES = [
  "Which customers are exposed if we change API rate limiting in APAC?",
  "Summarize the last 3 SSO failure incidents and recommend the safest fix.",
  "What does BillingService depend on and who owns it?",
  "What is our GDPR breach notification requirement?",
];

export default function App() {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const [conversationId] = useState(() => uuidv4());
  const [error, setError] = useState<string | null>(null);
  const bottomRef = useRef<HTMLDivElement>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  async function handleSubmit(queryText?: string) {
    const query = queryText ?? input.trim();
    if (!query || loading) return;

    setInput("");
    setError(null);

    const userMsg: Message = { id: uuidv4(), role: "user", content: query };
    setMessages((prev) => [...prev, userMsg]);
    setLoading(true);

    try {
      const data = await sendQuery(query, conversationId);
      const assistantMsg: Message = {
        id: uuidv4(),
        role: "assistant",
        content: data.answer,
        citations: data.citations,
        confidence: data.confidence,
        query_type: data.query_type,
        trace_id: data.trace_id,
        latency_ms: data.latency_ms,
        feedback: null,
      };
      setMessages((prev) => [...prev, assistantMsg]);
    } catch (err: any) {
      setError(err.message || "Request failed");
    } finally {
      setLoading(false);
    }
  }

  function handleFeedback(id: string, rating: "up" | "down") {
    setMessages((prev) =>
      prev.map((m) => (m.id === id ? { ...m, feedback: rating } : m))
    );
  }

  function handleKeyDown(e: React.KeyboardEvent) {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      handleSubmit();
    }
  }

  return (
    <div className="flex flex-col h-screen bg-gray-950">
      {/* Header */}
      <header className="border-b border-gray-800 px-6 py-3 flex items-center gap-3 shrink-0">
        <div className="w-7 h-7 rounded bg-brand-600 flex items-center justify-center font-bold text-sm">
          AF
        </div>
        <span className="font-semibold text-gray-100">Atlas Forge</span>
        <span className="text-gray-600 text-sm">Enterprise Research OS</span>
      </header>

      {/* Messages */}
      <div className="flex-1 overflow-y-auto px-4 py-6 space-y-6">
        {messages.length === 0 && (
          <div className="max-w-2xl mx-auto mt-12">
            <h2 className="text-xl font-semibold text-gray-200 mb-2">
              Ask the enterprise knowledge base
            </h2>
            <p className="text-gray-500 text-sm mb-6">
              Hybrid RAG + GraphRAG + Agentic reasoning across incidents, runbooks, policies, and more.
            </p>
            <div className="grid gap-2">
              {EXAMPLE_QUERIES.map((q) => (
                <button
                  key={q}
                  onClick={() => handleSubmit(q)}
                  className="text-left text-sm text-gray-400 border border-gray-800 rounded-lg px-4 py-3 hover:border-gray-600 hover:text-gray-200 transition-colors"
                >
                  {q}
                </button>
              ))}
            </div>
          </div>
        )}

        <div className="max-w-3xl mx-auto w-full space-y-6">
          {messages.map((msg) =>
            msg.role === "user" ? (
              <div key={msg.id} className="flex gap-3 justify-end">
                <div className="bg-gray-800 rounded-2xl rounded-tr-sm px-4 py-2.5 text-sm text-gray-200 max-w-xl">
                  {msg.content}
                </div>
              </div>
            ) : (
              <AssistantMessage
                key={msg.id}
                message={msg}
                conversationId={conversationId}
                onFeedback={handleFeedback}
              />
            )
          )}

          {loading && (
            <div className="flex gap-3">
              <div className="w-7 h-7 rounded-full bg-brand-600 flex items-center justify-center text-xs font-bold shrink-0 mt-0.5">
                AF
              </div>
              <div className="flex items-center gap-1.5 text-gray-500 text-sm py-2">
                <span className="animate-pulse">●</span>
                <span className="animate-pulse" style={{ animationDelay: "0.2s" }}>●</span>
                <span className="animate-pulse" style={{ animationDelay: "0.4s" }}>●</span>
              </div>
            </div>
          )}

          {error && (
            <div className="text-sm text-red-400 bg-red-950/40 border border-red-800 rounded-lg px-4 py-3">
              {error}
            </div>
          )}

          <div ref={bottomRef} />
        </div>
      </div>

      {/* Input */}
      <div className="border-t border-gray-800 px-4 py-4 shrink-0">
        <div className="max-w-3xl mx-auto flex gap-3 items-end">
          <textarea
            ref={textareaRef}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder="Ask anything about Atlas Cloud..."
            rows={1}
            className="flex-1 resize-none bg-gray-900 border border-gray-700 rounded-xl px-4 py-3 text-sm text-gray-100 placeholder-gray-600 focus:outline-none focus:border-brand-500 min-h-[44px] max-h-36"
            style={{ height: "auto" }}
            onInput={(e) => {
              const el = e.currentTarget;
              el.style.height = "auto";
              el.style.height = Math.min(el.scrollHeight, 144) + "px";
            }}
          />
          <button
            onClick={() => handleSubmit()}
            disabled={!input.trim() || loading}
            className="px-4 py-3 bg-brand-600 hover:bg-brand-700 disabled:opacity-40 disabled:cursor-not-allowed text-white rounded-xl text-sm font-medium transition-colors shrink-0"
          >
            Send
          </button>
        </div>
        <p className="text-center text-[10px] text-gray-700 mt-2">
          Hybrid RAG · GraphRAG · Agentic · Evals · Guardrails
        </p>
      </div>
    </div>
  );
}
