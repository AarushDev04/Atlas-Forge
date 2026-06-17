import { useEffect } from 'react';
import { useParams, Navigate } from 'react-router-dom';
import { Sidebar } from './sidebar/Sidebar';
import { ChatHeader } from './chat/ChatHeader';
import { ChatPage } from './chat/ChatPage';
import { InsightsPanel } from './insights/InsightsPanel';
import { SourceDrawer } from './shared/SourceDrawer';
import { SourcesPage } from './pages/SourcesPage';
import { EvalsPage } from './pages/EvalsPage';
import { SettingsPage } from './pages/SettingsPage';
import { useUIStore } from '../store/ui';
import { useConversationById } from '../store/conversations';

function ChatRouteInner({ convId }: { convId: string }) {
  const isNew = convId === 'new';
  const { setActiveConvId, activeSourceId, closeSourceDrawer } = useUIStore();
  const conversation = useConversationById(isNew ? null : convId);

  useEffect(() => {
    if (!isNew) setActiveConvId(convId);
  }, [convId, isNew, setActiveConvId]);

  const title = isNew ? 'New Conversation' : (conversation?.title ?? 'Loading…');
  const allSources = conversation?.sourceCards ?? [];
  const activeSource = allSources.find((s) => s.id === activeSourceId) ?? null;

  return (
    <div className="flex h-full w-full min-w-0 flex-col">
      <ChatHeader title={title} />
      <div className="flex min-h-0 flex-1 overflow-hidden">
        <div className="flex min-w-0 flex-1 flex-col">
          <ChatPage convId={convId} />
        </div>
        <InsightsPanel convId={isNew ? null : convId} />
      </div>
      <SourceDrawer source={activeSource} onClose={closeSourceDrawer} />
    </div>
  );
}

export function ChatRoute() {
  const { convId } = useParams<{ convId: string }>();
  if (!convId) return <Navigate to="/chat/new" replace />;
  return <ChatRouteInner convId={convId} />;
}

export { SourcesPage, EvalsPage, SettingsPage };

export function AppShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex h-full w-full overflow-hidden bg-[#F7F8FA]">
      <Sidebar />
      <main className="flex min-w-0 flex-1 flex-col overflow-hidden">{children}</main>
    </div>
  );
}
