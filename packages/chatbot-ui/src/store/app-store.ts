import { create } from 'zustand';

interface ChatConfig {
  region: string;
  agentArn: string;
  cognitoSecret: string;
  documentBucket?: string;
  appTitle?: string;
  appSubtitle?: string;
  cognito: {
    userPoolId: string;
    clientId: string;
    identityPoolId?: string;
  };
}

interface Message {
  role: 'user' | 'agent' | 'system';
  content: string;
  timestamp: Date;
  isError?: boolean;
}

interface UploadedFile {
  name: string;
  size: number;
  status: 'uploading' | 'uploaded' | 'embedding' | 'done' | 'error';
  key?: string;
  error?: string;
}

interface AppStore {
  config: ChatConfig | null;
  authToken: string | null;
  messages: Message[];
  sessionId: string;
  uploadedFiles: UploadedFile[];
  setConfig: (config: ChatConfig) => void;
  setAuthToken: (token: string) => void;
  addMessage: (message: Message) => void;
  clearMessages: () => void;
  addUploadedFile: (file: UploadedFile) => void;
  updateUploadedFile: (name: string, update: Partial<UploadedFile>) => void;
  clearUploadedFiles: () => void;
}

function getOrCreateSessionId(): string {
  const key = 'agentcore-session-id';
  const stored = sessionStorage.getItem(key);
  if (stored) return stored;
  const id = crypto.randomUUID();
  sessionStorage.setItem(key, id);
  return id;
}

export const useAppStore = create<AppStore>((set) => ({
  config: null,
  authToken: null,
  messages: [],
  sessionId: getOrCreateSessionId(),
  uploadedFiles: [],
  setConfig: (config) => set({ config }),
  setAuthToken: (authToken) => set({ authToken }),
  addMessage: (message) => set((state) => ({ messages: [...state.messages, message] })),
  clearMessages: () => set({ messages: [] }),
  addUploadedFile: (file) => set((state) => ({ uploadedFiles: [...state.uploadedFiles, file] })),
  updateUploadedFile: (name, update) => set((state) => ({
    uploadedFiles: state.uploadedFiles.map((f) => f.name === name ? { ...f, ...update } : f),
  })),
  clearUploadedFiles: () => set({ uploadedFiles: [] }),
}));
