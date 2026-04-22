import { useEffect, useState } from 'react';
import { BrowserRouter, Routes, Route, Navigate, useLocation, useNavigate } from 'react-router';
import { Amplify } from 'aws-amplify';
import { Authenticator } from '@aws-amplify/ui-react';
import { ChatPage } from './pages/chat';
import { DocumentsPage } from './pages/documents';
import { useAppStore } from './store/app-store';

const DEFAULT_TITLE = 'AI Workshop';
import '@aws-amplify/ui-react/styles.css';

function NavTabs() {
  const location = useLocation();
  const navigate = useNavigate();
  const active = location.pathname;
  const config = useAppStore((state) => state.config);

  const tabs = [
    { path: '/chat', label: '대화' },
    ...(config?.documentBucket ? [{ path: '/documents', label: '문서 관리' }] : []),
  ];

  return (
    <div className="flex border-b bg-white">
      {tabs.map(({ path, label }) => (
        <button
          key={path}
          onClick={() => navigate(path)}
          className={`px-6 py-2 text-sm font-medium transition-colors ${
            active === path
              ? 'border-b-2 border-blue-600 text-blue-600'
              : 'text-slate-500 hover:text-slate-700'
          }`}
        >
          {label}
        </button>
      ))}
    </div>
  );
}

function AuthenticatedApp() {
  return (
    <BrowserRouter>
      <NavTabs />
      <Routes>
        <Route path="/" element={<Navigate to="/chat" replace />} />
        <Route path="/chat" element={<ChatPage />} />
        <Route path="/documents" element={<DocumentsPage />} />
      </Routes>
    </BrowserRouter>
  );
}

function App() {
  const [configLoaded, setConfigLoaded] = useState(false);
  const setConfig = useAppStore((state) => state.setConfig);

  useEffect(() => {
    fetch('/config.json')
      .then((res) => res.json())
      .then((config) => {
        Amplify.configure({
          Auth: {
            Cognito: {
              userPoolId: config.cognito.userPoolId,
              userPoolClientId: config.cognito.clientId,
              identityPoolId: config.cognito.identityPoolId,
            }
          }
        });
        setConfig(config);
        setConfigLoaded(true);
      })
      .catch((err) => console.error('Failed to load config:', err));
  }, [setConfig]);

  if (!configLoaded) {
    return (
      <div className="flex h-screen items-center justify-center bg-slate-50">
        <div className="text-slate-600">로딩 중...</div>
      </div>
    );
  }

  return (
    <Authenticator
      loginMechanisms={['username']}
      initialState="signIn"
      formFields={{
        signIn: {
          username: { defaultValue: 'testuser' },
          password: { defaultValue: 'MyPassword123@' },
        },
      }}
      components={{
        Header() {
          return (
            <div className="text-center py-6">
              <div className="mx-auto mb-4 flex h-16 w-16 items-center justify-center rounded-full bg-gradient-to-br from-blue-500 to-indigo-600 shadow-lg">
                <span className="text-3xl text-white font-bold">AI</span>
              </div>
              <h1 className="text-2xl font-bold text-slate-900">{DEFAULT_TITLE}</h1>
              <p className="text-sm text-slate-600">로그인하여 시작하세요</p>
            </div>
          );
        },
      }}
    >
      <AuthenticatedApp />
    </Authenticator>
  );
}

export default App;
