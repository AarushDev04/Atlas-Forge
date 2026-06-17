import { create } from 'zustand';

export type InsightsTab = 'Context' | 'Graph' | 'Details';

export const SOURCE_SCOPES = [
  'All Sources',
  'Docs Only',
  'Incidents',
  'Tickets',
  'Graph Only',
] as const;

export type SourceScope = (typeof SOURCE_SCOPES)[number];

interface UIState {
  activeConvId: string;
  setActiveConvId: (id: string) => void;
  insightsTab: InsightsTab;
  setInsightsTab: (tab: InsightsTab) => void;
  sourceScope: SourceScope;
  setSourceScope: (scope: SourceScope) => void;
  activeSourceId: string | null;
  openSourceDrawer: (id: string) => void;
  closeSourceDrawer: () => void;
  sidebarOpen: boolean;
  setSidebarOpen: (open: boolean) => void;
  insightsPanelOpen: boolean;
  setInsightsPanelOpen: (open: boolean) => void;
}

export const useUIStore = create<UIState>((set) => ({
  activeConvId: 'conv-1',
  setActiveConvId: (id) => set({ activeConvId: id }),
  insightsTab: 'Context',
  setInsightsTab: (tab) => set({ insightsTab: tab }),
  sourceScope: 'All Sources',
  setSourceScope: (scope) => set({ sourceScope: scope }),
  activeSourceId: null,
  openSourceDrawer: (id) => set({ activeSourceId: id }),
  closeSourceDrawer: () => set({ activeSourceId: null }),
  sidebarOpen: false,
  setSidebarOpen: (open) => set({ sidebarOpen: open }),
  insightsPanelOpen: true,
  setInsightsPanelOpen: (open) => set({ insightsPanelOpen: open }),
}));
