import { AlertTriangle, RefreshCw, WifiOff } from 'lucide-react';

interface ErrorStateProps {
  message?: string;
  onRetry?: () => void;
}

export function ErrorState({
  message = 'Something went wrong while retrieving evidence.',
  onRetry,
}: ErrorStateProps) {
  return (
    <div className="mx-auto mt-6 flex max-w-md flex-col items-center rounded-[14px] border border-red-100 bg-red-50 px-6 py-8 text-center" role="alert">
      <div className="mb-4 flex h-12 w-12 items-center justify-center rounded-full bg-red-100">
        <AlertTriangle size={20} className="text-red-600" />
      </div>
      <p className="text-[14px] font-medium text-red-800">{message}</p>
      {onRetry && (
        <button
          onClick={onRetry}
          className="mt-5 inline-flex items-center gap-2 rounded-[10px] bg-red-600 px-4 py-2 text-[13px] font-medium text-white transition hover:bg-red-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-red-500 focus-visible:ring-offset-2"
        >
          <RefreshCw size={14} />
          Try again
        </button>
      )}
    </div>
  );
}

export function InlineError({ message }: { message: string }) {
  const isBackendDown = message.toLowerCase().includes('failed to fetch') || message.includes('502') || message.includes('503') || message.includes('ECONNREFUSED');
  return (
    <div className="flex items-start gap-3 rounded-[10px] border border-red-100 bg-red-50 px-4 py-3 text-[13px] text-red-700" role="alert">
      {isBackendDown ? <WifiOff size={15} className="mt-0.5 shrink-0 text-red-500" /> : <AlertTriangle size={15} className="mt-0.5 shrink-0 text-red-500" />}
      <div>
        <span>{isBackendDown ? 'Backend unreachable — is the API server running on port 8080?' : message}</span>
        {isBackendDown && (
          <code className="mt-1 block text-[11px] text-red-500">uvicorn apps.api.main:app --host 0.0.0.0 --port 8080</code>
        )}
      </div>
    </div>
  );
}
