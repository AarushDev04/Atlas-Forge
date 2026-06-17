import { Navigate, Route, Routes } from 'react-router-dom';
import { AppShell, ChatRoute, SourcesPage, EvalsPage, SettingsPage } from './components/Layout';
import { useConversationsStore } from './store/conversations';

export default function App() {
  const conversations = useConversationsStore((s) => s.conversations);
  const firstId = conversations[0]?.id ?? 'new';
  return (
    <AppShell>
      <Routes>
        <Route index element={<Navigate to={`/chat/${firstId}`} replace />} />
        <Route path="chat/:convId" element={<ChatRoute />} />
        <Route path="sources" element={<SourcesPage />} />
        <Route path="evals" element={<EvalsPage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="*" element={<Navigate to={`/chat/${firstId}`} replace />} />
      </Routes>
    </AppShell>
  );
}
