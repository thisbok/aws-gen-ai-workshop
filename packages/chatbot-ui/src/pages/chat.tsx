import { useState, useRef, useEffect, useCallback } from 'react';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { useAppStore } from '@/store/app-store';
import { useAuthenticator } from '@aws-amplify/ui-react';
import { fetchAuthSession } from 'aws-amplify/auth';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';

const ACCEPTED_EXTENSIONS = '.pdf,.txt,.md,.html,.json,.csv,.pptx,.docx,.xlsx';
const MAX_FILE_SIZE_MB = 100;
const MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024;

interface ToolCall {
  id: string;
  name: string;
  input: string;
  result?: string;
  status: 'calling' | 'done' | 'error';
}

interface RefDoc {
  filename: string;
  s3_key: string;
  url?: string;
}

interface AgentFlow {
  toolCalls: ToolCall[];
  thinking: string;
  response: string;
  tokens?: { input: number; output: number };
  latencyMs?: number;
  referencedDocs: RefDoc[];
}

function extractReferencedDocs(toolCalls: ToolCall[]): RefDoc[] {
  const seen = new Set<string>();
  const docs: RefDoc[] = [];
  for (const tc of toolCalls) {
    if (!tc.result) continue;
    try {
      const parsed = JSON.parse(tc.result);
      const results = parsed.results || [];
      for (const r of results) {
        const key = r.s3_key || r.s3Key || '';
        const name = r.filename || '';
        if (key && !seen.has(key)) {
          seen.add(key);
          docs.push({ filename: name, s3_key: key });
        }
      }
      if (parsed.s3_key && !seen.has(parsed.s3_key)) {
        seen.add(parsed.s3_key);
        docs.push({ filename: parsed.filename || '', s3_key: parsed.s3_key });
      }
    } catch { /* not JSON */ }
  }
  return docs;
}

async function generatePresignedUrl(bucket: string, key: string, region: string): Promise<string> {
  try {
    const session = await fetchAuthSession();
    const credentials = session.credentials;
    if (!credentials) return '';
    const { S3Client, GetObjectCommand } = await import('@aws-sdk/client-s3');
    const { getSignedUrl } = await import('@aws-sdk/s3-request-presigner');
    const s3 = new S3Client({ region, credentials: { accessKeyId: credentials.accessKeyId, secretAccessKey: credentials.secretAccessKey, sessionToken: credentials.sessionToken } });
    return await getSignedUrl(s3, new GetObjectCommand({ Bucket: bucket, Key: key }), { expiresIn: 3600 });
  } catch { return ''; }
}

export function ChatPage() {
  const { config, messages, sessionId, uploadedFiles, addMessage, clearMessages, addUploadedFile, updateUploadedFile, clearUploadedFiles } = useAppStore();
  const { signOut, user } = useAuthenticator();
  const [input, setInput] = useState('');
  const [loading, setLoading] = useState(false);
  const [showUpload, setShowUpload] = useState(false);
  const [showFlow, setShowFlow] = useState(true);
  const [dragOver, setDragOver] = useState(false);
  const [currentFlow, setCurrentFlow] = useState<AgentFlow | null>(null);
  const messagesEndRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, currentFlow]);

  const uploadFileToS3 = useCallback(async (file: File) => {
    if (!config?.documentBucket || !config?.region) return;
    const fileName = file.name;
    const key = `uploads/${Date.now()}-${fileName}`;
    addUploadedFile({ name: fileName, size: file.size, status: 'uploading', key });
    try {
      const session = await fetchAuthSession();
      const credentials = session.credentials;
      if (!credentials) throw new Error('인증 정보 없음');
      const { S3Client, PutObjectCommand } = await import('@aws-sdk/client-s3');
      const s3 = new S3Client({ region: config.region, credentials: { accessKeyId: credentials.accessKeyId, secretAccessKey: credentials.secretAccessKey, sessionToken: credentials.sessionToken } });
      const arrayBuffer = await file.arrayBuffer();
      await s3.send(new PutObjectCommand({ Bucket: config.documentBucket, Key: key, Body: new Uint8Array(arrayBuffer), ContentType: file.type || 'application/octet-stream' }));
      updateUploadedFile(fileName, { status: 'embedding' });
      addMessage({ role: 'system', content: `"${fileName}" S3 업로드 완료. 임베딩 파이프라인이 비동기로 실행됩니다. 처리 완료까지 수십 초~수 분이 소요될 수 있습니다.`, timestamp: new Date() });
    } catch (error: any) {
      updateUploadedFile(fileName, { status: 'error', error: error.message });
      addMessage({ role: 'system', content: `업로드 실패: ${error.message}`, timestamp: new Date(), isError: true });
    }
  }, [config, addUploadedFile, updateUploadedFile, addMessage]);

  const handleFileSelect = useCallback((files: FileList | null) => {
    if (!files) return;
    Array.from(files).forEach((file) => {
      if (file.size > MAX_FILE_SIZE_BYTES) {
        addMessage({ role: 'system', content: `"${file.name}" 파일 크기(${(file.size / 1024 / 1024).toFixed(1)}MB)가 최대 허용 크기(${MAX_FILE_SIZE_MB}MB)를 초과합니다.`, timestamp: new Date(), isError: true });
        return;
      }
      uploadFileToS3(file);
    });
  }, [uploadFileToS3, addMessage]);

  const handleDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault();
    setDragOver(false);
    handleFileSelect(e.dataTransfer.files);
  }, [handleFileSelect]);

  const sendMessage = async (text: string) => {
    if (!text.trim() || !config) return;
    addMessage({ role: 'user', content: text, timestamp: new Date() });
    setInput('');
    setLoading(true);
    setCurrentFlow({ toolCalls: [], thinking: '', response: '', referencedDocs: [] });

    let agentText = '';
    let currentToolId = '';
    let currentToolInput = '';
    const flow: AgentFlow = { toolCalls: [], thinking: '', response: '', referencedDocs: [] };

    try {
      const session = await fetchAuthSession();
      const bearerToken = session.tokens?.accessToken?.toString();
      if (!bearerToken) throw new Error('인증되지 않았습니다.');

      const encodedArn = config.agentArn.replace(/:/g, '%3A').replace(/\//g, '%2F');
      const url = `https://bedrock-agentcore.${config.region}.amazonaws.com/runtimes/${encodedArn}/invocations`;
      const response = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', authorization: `Bearer ${bearerToken}` },
        body: JSON.stringify({ prompt: text, session_id: sessionId, customer_id: sessionId }),
      });

      if (!response.ok) throw new Error(`HTTP ${response.status}`);

      const reader = response.body?.getReader();
      const decoder = new TextDecoder();

      addMessage({ role: 'agent', content: '', timestamp: new Date() });
      const agentMsgIdx = messages.length + 1;

      if (reader) {
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          const chunk = decoder.decode(value, { stream: true });
          const lines = chunk.split('\n').filter(l => l.trim());

          for (const line of lines) {
            if (!line.startsWith('data: ')) continue;
            let parsed: any;
            try { parsed = JSON.parse(line.substring(6)); } catch { continue; }

            if (parsed.message?.content) {
              for (const c of parsed.message.content) {
                if (c.toolResult) {
                  const tc = flow.toolCalls.find(t => t.id === c.toolResult.toolUseId);
                  if (tc) {
                    const resultText = c.toolResult.content?.map((r: any) => r.text || '').join('') || '';
                    tc.result = resultText.substring(0, 500) + (resultText.length > 500 ? '...' : '');
                    tc.status = c.toolResult.status === 'success' ? 'done' : 'error';
                    flow.referencedDocs = extractReferencedDocs(flow.toolCalls);
                    setCurrentFlow({ ...flow });
                  }
                }
              }
              continue;
            }

            if (!parsed.event) continue;
            const evt = parsed.event;

            if (evt.contentBlockStart?.start?.toolUse) {
              const tu = evt.contentBlockStart.start.toolUse;
              currentToolId = tu.toolUseId;
              currentToolInput = '';
              flow.toolCalls.push({ id: currentToolId, name: tu.name, input: '', status: 'calling' });
              setCurrentFlow({ ...flow });
            }

            if (evt.contentBlockDelta?.delta?.toolUse?.input !== undefined) {
              currentToolInput += evt.contentBlockDelta.delta.toolUse.input;
              const tc = flow.toolCalls.find(t => t.id === currentToolId);
              if (tc) tc.input = currentToolInput;
              setCurrentFlow({ ...flow });
            }

            if (evt.contentBlockDelta?.delta?.text) {
              agentText += evt.contentBlockDelta.delta.text;
              flow.response = agentText;
              useAppStore.setState(state => ({
                messages: state.messages.map((msg, idx) => idx === agentMsgIdx ? { ...msg, content: agentText } : msg)
              }));
              setCurrentFlow({ ...flow });
            }

            if (evt.metadata?.usage) {
              flow.tokens = { input: evt.metadata.usage.inputTokens, output: evt.metadata.usage.outputTokens };
              flow.latencyMs = evt.metadata.metrics?.latencyMs;
              setCurrentFlow({ ...flow });
            }
          }
        }
      }

      if (flow.referencedDocs.length > 0 && config.documentBucket) {
        const docsWithUrls = await Promise.all(
          flow.referencedDocs.map(async (doc) => ({
            ...doc,
            url: await generatePresignedUrl(config.documentBucket!, doc.s3_key, config.region),
          }))
        );
        flow.referencedDocs = docsWithUrls;
        setCurrentFlow({ ...flow });
      }

      if (!agentText) {
        useAppStore.setState(state => ({
          messages: state.messages.map((msg, idx) => idx === agentMsgIdx ? { ...msg, content: '응답을 받지 못했습니다.' } : msg)
        }));
      }
    } catch (error: any) {
      addMessage({ role: 'agent', content: `오류: ${error.message}`, timestamp: new Date(), isError: true });
    } finally {
      setLoading(false);
    }
  };

  if (!config) return <div className="flex h-screen items-center justify-center bg-slate-50"><p>로딩 중...</p></div>;

  const statusColor = (s: string) => {
    if (s === 'uploading') return 'bg-yellow-100 text-yellow-800';
    if (s === 'embedding') return 'bg-blue-100 text-blue-800';
    if (s === 'done') return 'bg-green-100 text-green-800';
    return 'bg-red-100 text-red-800';
  };
  const statusLabel = (s: string) => {
    if (s === 'uploading') return '업로드 중...';
    if (s === 'embedding') return '임베딩 처리 중 (비동기)';
    if (s === 'done') return '완료';
    return '오류';
  };

  const parseToolName = (name: string) => {
    const parts = name.split('___');
    const target = (parts[0] || '').replace(/-mcp-target$/, '').replace(/-/g, ' ');
    const tool = parts[1] || name;
    return { target, tool };
  };

  const ReferencedDocsPanel = ({ docs }: { docs: RefDoc[] }) => {
    if (!docs.length) return null;
    return (
      <div className="mx-auto max-w-4xl mb-3">
        <div className="rounded-lg border border-blue-200 bg-blue-50 p-3">
          <h4 className="text-xs font-bold text-blue-700 mb-2">참조 문서</h4>
          <div className="space-y-1">
            {docs.map((doc, i) => (
              <div key={i} className="flex items-center gap-2 text-xs">
                <span className="inline-flex h-5 w-7 items-center justify-center rounded bg-blue-100 text-blue-700 text-[9px] font-bold shrink-0">
                  {doc.filename.split('.').pop()?.toUpperCase() || 'FILE'}
                </span>
                {doc.url ? (
                  <a href={doc.url} target="_blank" rel="noopener noreferrer" className="text-blue-600 hover:underline truncate">
                    {doc.filename || doc.s3_key}
                  </a>
                ) : (
                  <span className="text-slate-600 truncate">{doc.filename || doc.s3_key}</span>
                )}
              </div>
            ))}
          </div>
        </div>
      </div>
    );
  };

  const FlowPanel = ({ flow }: { flow: AgentFlow }) => (
    <div className="mx-auto max-w-4xl mb-3">
      <div className="rounded-xl border border-indigo-200 bg-gradient-to-br from-indigo-50 to-white p-4 shadow-sm">
        <div className="flex items-center justify-between mb-3">
          <h4 className="text-xs font-bold text-indigo-700 uppercase tracking-wide">에이전트 실행 흐름</h4>
          {flow.tokens && (
            <span className="text-xs text-slate-400">
              토큰: {flow.tokens.input} 입력 / {flow.tokens.output} 출력
              {flow.latencyMs ? ` | ${(flow.latencyMs / 1000).toFixed(1)}초` : ''}
            </span>
          )}
        </div>
        <div className="space-y-2">
          {flow.toolCalls.map((tc, i) => {
            const { target, tool } = parseToolName(tc.name);
            let inputPreview = '';
            try {
              const p = JSON.parse(tc.input);
              inputPreview = Object.entries(p).map(([k, v]) => `${k}: ${JSON.stringify(v)}`).join(', ');
            } catch { inputPreview = tc.input; }

            return (
              <div key={i} className="rounded-lg border bg-white p-3">
                <div className="flex items-center gap-2 mb-1">
                  <span className={`inline-block h-2 w-2 rounded-full ${tc.status === 'calling' ? 'bg-yellow-400 animate-pulse' : tc.status === 'done' ? 'bg-green-500' : 'bg-red-500'}`} />
                  <span className="text-xs font-semibold text-slate-700">오케스트레이터</span>
                  <span className="text-xs text-slate-400">-&gt;</span>
                  <Badge variant="secondary" className="text-xs bg-indigo-100 text-indigo-700">{target || 'MCP'}</Badge>
                  <span className="text-xs text-slate-400">-&gt;</span>
                  <code className="text-xs font-mono bg-slate-100 px-1.5 py-0.5 rounded text-slate-700">{tool}</code>
                </div>
                {inputPreview && (
                  <div className="ml-4 mt-1 text-xs text-slate-500 font-mono bg-slate-50 rounded px-2 py-1 truncate">
                    입력: {inputPreview.substring(0, 150)}{inputPreview.length > 150 ? '...' : ''}
                  </div>
                )}
                {tc.result && (
                  <div className={`ml-4 mt-1 text-xs font-mono rounded px-2 py-1 max-h-24 overflow-y-auto ${tc.status === 'done' ? 'bg-green-50 text-green-800' : 'bg-red-50 text-red-800'}`}>
                    결과: {tc.result.substring(0, 300)}{tc.result.length > 300 ? '...' : ''}
                  </div>
                )}
              </div>
            );
          })}
          {flow.toolCalls.length === 0 && loading && (
            <div className="text-xs text-slate-400 italic">에이전트가 도구를 선택하는 중...</div>
          )}
        </div>
      </div>
    </div>
  );

  return (
    <div
      className={`flex flex-col bg-gradient-to-br from-slate-50 via-blue-50 to-slate-100 ${dragOver ? 'ring-4 ring-inset ring-blue-400' : ''}`}
      style={{ height: 'calc(100vh - 41px)' }}
      onDragOver={(e) => { e.preventDefault(); setDragOver(true); }}
      onDragLeave={() => setDragOver(false)}
      onDrop={handleDrop}
    >
      {/* 헤더 */}
      <div className="border-b bg-gradient-to-r from-blue-600 to-indigo-700 px-6 py-3 shadow-lg">
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-4">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-white/20 backdrop-blur-sm text-white font-bold">AI</div>
            <div>
              <h1 className="text-xl font-bold text-white">{config.appTitle || 'AI Workshop'}</h1>
              <p className="text-xs text-blue-100">{config.appSubtitle || 'Multi-Agent Orchestrator'}</p>
            </div>
          </div>
          <div className="flex items-center gap-2">
            <Badge variant="secondary" className="bg-white/20 text-white text-xs backdrop-blur-sm">{user?.username}</Badge>
            <Button variant="outline" size="sm" onClick={() => setShowFlow(!showFlow)} className={`border-white/30 text-white text-xs hover:bg-white/20 ${showFlow ? 'bg-white/20' : 'bg-white/10'}`}>
              {showFlow ? '흐름 숨기기' : '흐름 보기'}
            </Button>
            {config.documentBucket && (
            <Button variant="outline" size="sm" onClick={() => setShowUpload(!showUpload)} className="border-white/30 bg-white/10 text-white text-xs hover:bg-white/20">
              문서 업로드
            </Button>
            )}
            <Button variant="outline" size="sm" onClick={() => { clearMessages(); clearUploadedFiles(); setCurrentFlow(null); }} className="border-white/30 bg-white/10 text-white text-xs hover:bg-white/20">
              초기화
            </Button>
            <Button variant="outline" size="sm" onClick={signOut} className="border-white/30 bg-white/10 text-white text-xs hover:bg-white/20">
              로그아웃
            </Button>
          </div>
        </div>
      </div>

      {/* 업로드 패널 */}
      {showUpload && (
        <div className="border-b bg-white px-6 py-3 shadow-sm">
          <div className="mx-auto max-w-4xl">
            <div className="flex items-center justify-between mb-2">
              <div>
                <h3 className="text-sm font-semibold text-slate-700">문서 업로드 (비동기 임베딩)</h3>
                <p className="text-xs text-slate-500">S3 업로드 후 자동으로 텍스트 추출, 청킹, 벡터 임베딩이 실행됩니다.</p>
              </div>
              <input ref={fileInputRef} type="file" multiple accept={ACCEPTED_EXTENSIONS} className="hidden" onChange={(e) => handleFileSelect(e.target.files)} />
              <Button size="sm" onClick={() => fileInputRef.current?.click()} className="bg-blue-600 text-xs hover:bg-blue-700">파일 선택</Button>
            </div>
            <div className="rounded-lg border-2 border-dashed border-slate-300 bg-slate-50 p-3 text-center hover:border-blue-400 transition-colors cursor-pointer" onClick={() => fileInputRef.current?.click()}>
              <p className="text-xs text-slate-500">파일을 드래그하거나 클릭하여 선택하세요 (PDF, TXT, MD, HTML, JSON, CSV, PPTX, DOCX, XLSX)</p>
            </div>
            {uploadedFiles.length > 0 && (
              <div className="mt-2 space-y-1">
                {uploadedFiles.map((f, i) => (
                  <div key={i} className="flex items-center justify-between rounded bg-slate-50 px-3 py-1.5 text-xs">
                    <span className="font-medium text-slate-700">{f.name} <span className="text-slate-400">({(f.size / 1024).toFixed(1)} KB)</span></span>
                    <span className={`rounded-full px-2 py-0.5 text-xs font-medium ${statusColor(f.status)}`}>{statusLabel(f.status)}</span>
                  </div>
                ))}
              </div>
            )}
          </div>
        </div>
      )}

      {/* 대화 영역 */}
      <div className="flex-1 overflow-y-auto p-4">
        <div className="mx-auto max-w-4xl">
          {messages.length === 0 && (
            <Card className="mx-auto max-w-2xl border-2 border-blue-100 bg-gradient-to-br from-white to-blue-50 p-6 shadow-xl">
              <div className="mb-4 text-center">
                <h3 className="mb-1 text-xl font-bold text-slate-900">{config.appTitle || 'AI'} 어시스턴트</h3>
                <p className="text-sm text-slate-600">RAG 문서 검색, Text2SQL 데이터 분석, 지식 베이스 질의를 MCP Gateway로 통합 제공합니다.</p>
              </div>
              <div className="space-y-2 rounded-lg bg-white/80 p-3">
                <p className="font-semibold text-slate-700 text-xs mb-1">이런 질문을 해보세요:</p>
                {[
                  { label: 'RAG 검색', q: '업로드한 문서에서 핵심 내용을 요약해줘', cls: 'border-purple-200 bg-gradient-to-r from-purple-50 to-purple-50 text-purple-700' },
                  { label: 'Text2SQL', q: '회원별 총 주문 금액을 보여줘', cls: 'border-amber-200 bg-gradient-to-r from-amber-50 to-amber-50 text-amber-700' },
                  { label: 'Text2SQL', q: 'VIP 회원의 카테고리별 매출을 분석해줘', cls: 'border-cyan-200 bg-gradient-to-r from-cyan-50 to-cyan-50 text-cyan-700' },
                  { label: 'Text2SQL', q: '가장 많이 팔린 상품 TOP 5', cls: 'border-rose-200 bg-gradient-to-r from-rose-50 to-rose-50 text-rose-700' },
                  { label: 'Text2SQL', q: '최근 3개월 월별 매출 추이를 보여줘', cls: 'border-orange-200 bg-gradient-to-r from-orange-50 to-orange-50 text-orange-700' },
                  { label: '지식 베이스', q: 'Amazon Bedrock AgentCore란 무엇인가?', cls: 'border-green-200 bg-gradient-to-r from-green-50 to-green-50 text-green-700' },
                ].map(({ label, q, cls }) => (
                  <button key={q} onClick={() => setInput(q)} className={`block w-full rounded-lg border p-2 text-left text-xs hover:shadow-md transition-all ${cls}`}>
                    <span className="font-medium">{label}:</span> {q}
                  </button>
                ))}
              </div>
              <div className="mt-3 rounded-lg bg-blue-50 p-2 text-xs text-blue-700">
                Tip: "흐름 보기"를 켜면 에이전트가 어떤 도구를 호출하고 어떤 결과를 받았는지 실시간으로 볼 수 있습니다.
              </div>
            </Card>
          )}

          {messages.map((msg, idx) => (
            <div key={idx} className={`mb-2 flex ${msg.role === 'user' ? 'justify-end' : 'justify-start'}`}>
              <div className={`max-w-[75%] rounded-2xl px-4 py-2.5 shadow-sm ${
                msg.role === 'user' ? 'bg-gradient-to-br from-blue-600 to-indigo-600 text-white'
                : msg.role === 'system' ? 'border border-blue-200 bg-blue-50 text-blue-900'
                : msg.isError ? 'border-2 border-red-200 bg-red-50 text-red-900'
                : 'border border-slate-200 bg-white'
              }`}>
                <div className="mb-1 flex items-center gap-2 text-xs opacity-70">
                  <span className="font-semibold">{msg.role === 'user' ? '나' : msg.role === 'system' ? '시스템' : '에이전트'}</span>
                  <span>{msg.timestamp.toLocaleTimeString()}</span>
                </div>
                {msg.role === 'user' ? (
                  <div className="whitespace-pre-wrap text-sm">{msg.content}</div>
                ) : (
                  <div className="prose prose-sm max-w-none prose-headings:text-slate-900 prose-p:text-slate-700 prose-table:text-sm prose-th:bg-slate-100 prose-th:p-2 prose-td:p-2 prose-td:border prose-th:border">
                    <ReactMarkdown remarkPlugins={[remarkGfm]}>{msg.content}</ReactMarkdown>
                  </div>
                )}
              </div>
            </div>
          ))}

          {!loading && currentFlow && currentFlow.referencedDocs.length > 0 && <ReferencedDocsPanel docs={currentFlow.referencedDocs} />}
          {showFlow && currentFlow && currentFlow.toolCalls.length > 0 && <FlowPanel flow={currentFlow} />}

          {loading && !currentFlow?.toolCalls.length && (
            <div className="flex justify-start">
              <div className="rounded-2xl border border-slate-200 bg-white px-4 py-2.5 shadow-sm">
                <div className="flex items-center gap-2">
                  <div className="flex gap-1">
                    <span className="h-2 w-2 animate-bounce rounded-full bg-blue-500"></span>
                    <span className="h-2 w-2 animate-bounce rounded-full bg-indigo-500" style={{animationDelay: '0.2s'}}></span>
                    <span className="h-2 w-2 animate-bounce rounded-full bg-purple-500" style={{animationDelay: '0.4s'}}></span>
                  </div>
                  <span className="text-xs text-slate-600">에이전트가 생각하고 있습니다...</span>
                </div>
              </div>
            </div>
          )}
          <div ref={messagesEndRef} />
        </div>
      </div>

      {/* 입력 */}
      <div className="border-t bg-white p-3 shadow-lg">
        <form onSubmit={(e) => { e.preventDefault(); sendMessage(input); }} className="mx-auto flex max-w-4xl gap-2">
          <Input value={input} onChange={(e) => setInput(e.target.value)} placeholder="데이터, 문서, 지식에 대해 질문하세요..." disabled={loading} className="flex-1 border-slate-300 bg-slate-50 text-sm" />
          <Button type="submit" disabled={loading || !input.trim()} className="bg-gradient-to-r from-blue-600 to-indigo-600 px-5 text-sm hover:from-blue-700 hover:to-indigo-700">
            {loading ? '전송 중...' : '전송'}
          </Button>
        </form>
      </div>

      {dragOver && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-blue-500/20 backdrop-blur-sm pointer-events-none">
          <div className="rounded-2xl bg-white p-8 shadow-2xl"><p className="text-lg font-semibold text-blue-700">파일을 놓아서 업로드하세요</p></div>
        </div>
      )}
    </div>
  );
}
