import { useState, useEffect, useCallback, useRef } from 'react';
import { Card } from '@/components/ui/card';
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

interface S3File {
  key: string;
  size: number;
  lastModified: Date;
}

export function DocumentsPage() {
  const { config, uploadedFiles, addUploadedFile, updateUploadedFile } = useAppStore();
  const { user } = useAuthenticator();
  const [s3Files, setS3Files] = useState<S3File[]>([]);
  const [loadingS3, setLoadingS3] = useState(false);
  const [indexResult, setIndexResult] = useState('');
  const [loadingIndex, setLoadingIndex] = useState(false);
  const [error, setError] = useState('');
  const fileInputRef = useRef<HTMLInputElement>(null);

  const loadS3Files = useCallback(async () => {
    if (!config?.documentBucket || !config?.region) return;
    setLoadingS3(true);
    setError('');
    try {
      const session = await fetchAuthSession();
      const credentials = session.credentials;
      if (!credentials) throw new Error('No credentials');
      const { S3Client, ListObjectsV2Command } = await import('@aws-sdk/client-s3');
      const s3 = new S3Client({
        region: config.region,
        credentials: { accessKeyId: credentials.accessKeyId, secretAccessKey: credentials.secretAccessKey, sessionToken: credentials.sessionToken },
      });
      const result = await s3.send(new ListObjectsV2Command({ Bucket: config.documentBucket, MaxKeys: 200 }));
      setS3Files((result.Contents || []).map(obj => ({ key: obj.Key || '', size: obj.Size || 0, lastModified: obj.LastModified || new Date() })));
    } catch (e: any) {
      setError(`S3: ${e.message}`);
    } finally {
      setLoadingS3(false);
    }
  }, [config]);

  const checkIndexed = useCallback(async () => {
    if (!config?.region || !config?.agentArn) return;
    setLoadingIndex(true);
    setIndexResult('');
    setError('');
    try {
      const session = await fetchAuthSession();
      const bearerToken = session.tokens?.accessToken?.toString();
      if (!bearerToken) throw new Error('No token');

      const encodedArn = config.agentArn.replace(/:/g, '%3A').replace(/\//g, '%2F');
      const url = `https://bedrock-agentcore.${config.region}.amazonaws.com/runtimes/${encodedArn}/invocations`;

      const response = await fetch(url, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', authorization: `Bearer ${bearerToken}` },
        body: JSON.stringify({
          prompt: 'List all indexed documents in OpenSearch using the list_indexed_documents tool. Show the document names and chunk counts in a markdown table.',
          session_id: `docs-${Date.now()}`,
          customer_id: user?.username || 'docs-viewer',
        }),
      });

      if (!response.ok) throw new Error(`HTTP ${response.status}`);

      const reader = response.body?.getReader();
      const decoder = new TextDecoder();
      let fullText = '';

      if (reader) {
        while (true) {
          const { done, value } = await reader.read();
          if (done) break;
          const chunk = decoder.decode(value, { stream: true });
          for (const line of chunk.split('\n')) {
            if (!line.startsWith('data: ')) continue;
            try {
              const parsed = JSON.parse(line.substring(6));
              if (parsed.event?.contentBlockDelta?.delta?.text) {
                fullText += parsed.event.contentBlockDelta.delta.text;
                setIndexResult(fullText);
              }
            } catch { /* ignore */ }
          }
        }
      }
      if (!fullText) setIndexResult('No response from agent.');
    } catch (e: any) {
      setError(`Index query: ${e.message}`);
    } finally {
      setLoadingIndex(false);
    }
  }, [config, user]);

  const uploadFile = useCallback(async (file: File) => {
    if (!config?.documentBucket || !config?.region) return;
    const fileName = file.name;
    const key = `uploads/${Date.now()}-${fileName}`;
    addUploadedFile({ name: fileName, size: file.size, status: 'uploading', key });
    try {
      const session = await fetchAuthSession();
      const credentials = session.credentials;
      if (!credentials) throw new Error('No credentials');
      const { S3Client, PutObjectCommand } = await import('@aws-sdk/client-s3');
      const s3 = new S3Client({
        region: config.region,
        credentials: { accessKeyId: credentials.accessKeyId, secretAccessKey: credentials.secretAccessKey, sessionToken: credentials.sessionToken },
      });
      const buf = await file.arrayBuffer();
      await s3.send(new PutObjectCommand({ Bucket: config.documentBucket, Key: key, Body: new Uint8Array(buf), ContentType: file.type || 'application/octet-stream' }));
      updateUploadedFile(fileName, { status: 'embedding' });
      loadS3Files();
    } catch (e: any) {
      updateUploadedFile(fileName, { status: 'error', error: e.message });
    }
  }, [config, addUploadedFile, updateUploadedFile, loadS3Files]);

  useEffect(() => { loadS3Files(); }, [loadS3Files]);

  const formatSize = (b: number) => b < 1024 ? `${b} B` : b < 1024*1024 ? `${(b/1024).toFixed(1)} KB` : `${(b/(1024*1024)).toFixed(1)} MB`;
  const formatDate = (d: Date) => new Date(d).toLocaleString('ko-KR', { month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit' });
  const getIcon = (k: string) => { const ext = k.split('.').pop()?.toUpperCase(); return ext || 'FILE'; };
  const statusColor = (s: string) => s === 'uploading' ? 'bg-yellow-100 text-yellow-800' : s === 'embedding' ? 'bg-blue-100 text-blue-800' : s === 'done' ? 'bg-green-100 text-green-800' : 'bg-red-100 text-red-800';

  if (!config) return null;

  return (
    <div className="p-6 max-w-6xl mx-auto">
      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <div>
          <h2 className="text-xl font-bold text-slate-900">문서 관리</h2>
          <p className="text-sm text-slate-500">S3: <code className="bg-slate-100 px-1 rounded text-xs">{config.documentBucket}</code></p>
        </div>
        <div className="flex gap-2">
          <input ref={fileInputRef} type="file" multiple accept={ACCEPTED_EXTENSIONS} className="hidden" onChange={(e) => { if (e.target.files) Array.from(e.target.files).forEach((f) => {
            if (f.size > MAX_FILE_SIZE_BYTES) { setError(`"${f.name}" 파일 크기(${(f.size / 1024 / 1024).toFixed(1)}MB)가 최대 ${MAX_FILE_SIZE_MB}MB를 초과합니다.`); return; }
            uploadFile(f);
          }); }} />
          <Button size="sm" onClick={() => fileInputRef.current?.click()} className="bg-blue-600 text-xs hover:bg-blue-700">파일 업로드</Button>
          <Button size="sm" onClick={loadS3Files} disabled={loadingS3} variant="outline" className="text-xs">{loadingS3 ? '로딩 중...' : '새로고침'}</Button>
        </div>
      </div>

      {error && <div className="mb-4 rounded-lg bg-red-50 border border-red-200 p-3 text-sm text-red-700">{error}</div>}

      {/* Upload Status */}
      {uploadedFiles.length > 0 && (
        <Card className="p-3 mb-4">
          <h3 className="text-xs font-bold text-slate-600 mb-2">최근 업로드</h3>
          <div className="space-y-1">
            {uploadedFiles.map((f, i) => (
              <div key={i} className="flex items-center justify-between rounded bg-slate-50 px-3 py-1.5 text-xs">
                <span className="font-medium text-slate-700">{f.name} <span className="text-slate-400">({formatSize(f.size)})</span></span>
                <span className={`rounded-full px-2 py-0.5 font-medium ${statusColor(f.status)}`}>
                  {f.status === 'uploading' ? '업로드 중...' : f.status === 'embedding' ? '임베딩 처리 중 (비동기)' : f.status === 'done' ? '완료' : `오류: ${f.error}`}
                </span>
              </div>
            ))}
          </div>
        </Card>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        {/* S3 Files */}
        <Card className="p-4">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-bold text-slate-700">S3 업로드 파일</h3>
            <Badge variant="secondary" className="text-xs">{s3Files.length}개 파일</Badge>
          </div>
          {loadingS3 ? (
            <div className="text-center py-8 text-sm text-slate-400">로딩 중...</div>
          ) : s3Files.length === 0 ? (
            <div className="text-center py-8 text-sm text-slate-400">아직 업로드된 파일이 없습니다.</div>
          ) : (
            <div className="space-y-1 max-h-[55vh] overflow-y-auto">
              {s3Files.map((f, i) => (
                <div key={i} className="flex items-center justify-between rounded-md bg-slate-50 px-3 py-2 text-xs hover:bg-slate-100">
                  <div className="flex items-center gap-2 min-w-0">
                    <span className="inline-flex h-6 w-8 items-center justify-center rounded bg-blue-100 text-blue-700 text-[10px] font-bold shrink-0">{getIcon(f.key)}</span>
                    <span className="font-medium text-slate-700 truncate" title={f.key}>{f.key.split('/').pop()}</span>
                  </div>
                  <div className="flex items-center gap-3 shrink-0 ml-2">
                    <span className="text-slate-400">{formatSize(f.size)}</span>
                    <span className="text-slate-400">{formatDate(f.lastModified)}</span>
                  </div>
                </div>
              ))}
            </div>
          )}
        </Card>

        {/* OpenSearch 인덱스 현황 */}
        <Card className="p-4">
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-bold text-slate-700">OpenSearch 인덱스 현황</h3>
            <Button size="sm" onClick={checkIndexed} disabled={loadingIndex} variant="outline" className="text-xs">
              {loadingIndex ? '조회 중...' : '인덱스 확인'}
            </Button>
          </div>
          {loadingIndex ? (
            <div className="text-center py-8">
              <div className="flex justify-center gap-1 mb-2">
                <span className="h-2 w-2 animate-bounce rounded-full bg-green-500"></span>
                <span className="h-2 w-2 animate-bounce rounded-full bg-green-500" style={{animationDelay: '0.2s'}}></span>
                <span className="h-2 w-2 animate-bounce rounded-full bg-green-500" style={{animationDelay: '0.4s'}}></span>
              </div>
              <p className="text-xs text-slate-400 mb-3">에이전트가 OpenSearch를 조회하고 있습니다...</p>
              {indexResult && (
                <div className="text-left rounded-lg bg-green-50 p-3 max-h-[40vh] overflow-y-auto">
                  <div className="prose prose-sm max-w-none prose-table:text-xs prose-th:bg-slate-100 prose-th:p-1.5 prose-td:p-1.5 prose-td:border prose-th:border">
                    <ReactMarkdown remarkPlugins={[remarkGfm]}>{indexResult}</ReactMarkdown>
                  </div>
                </div>
              )}
            </div>
          ) : indexResult ? (
            <div className="rounded-lg bg-green-50 p-3 max-h-[55vh] overflow-y-auto">
              <div className="prose prose-sm max-w-none prose-table:text-xs prose-th:bg-slate-100 prose-th:p-1.5 prose-td:p-1.5 prose-td:border prose-th:border">
                <ReactMarkdown remarkPlugins={[remarkGfm]}>{indexResult}</ReactMarkdown>
              </div>
            </div>
          ) : (
            <div className="text-center py-8">
              <p className="text-sm text-slate-400 mb-2">"인덱스 확인" 버튼을 클릭하면 OpenSearch에 인덱싱된 문서 목록을 조회합니다.</p>
              <p className="text-xs text-slate-300">에이전트가 Gateway를 통해 list_indexed_documents 도구를 호출합니다.</p>
            </div>
          )}
        </Card>
      </div>

      {/* Pipeline Info */}
      <Card className="mt-6 p-4 bg-slate-50">
        <h4 className="text-xs font-bold text-slate-600 mb-2">임베딩 파이프라인</h4>
        <div className="flex items-center gap-2 text-xs text-slate-500 flex-wrap">
          <span className="rounded bg-blue-100 px-2 py-1 text-blue-700 font-medium">S3 업로드</span>
          <span>-&gt;</span>
          <span className="rounded bg-yellow-100 px-2 py-1 text-yellow-700 font-medium">S3 이벤트</span>
          <span>-&gt;</span>
          <span className="rounded bg-purple-100 px-2 py-1 text-purple-700 font-medium">Lambda (10 워커)</span>
          <span>-&gt;</span>
          <span className="rounded bg-orange-100 px-2 py-1 text-orange-700 font-medium">Titan Embed V2</span>
          <span>-&gt;</span>
          <span className="rounded bg-green-100 px-2 py-1 text-green-700 font-medium">OpenSearch (배치 50)</span>
        </div>
        <p className="text-xs text-slate-400 mt-2">PDF 2000+ 청크 처리: 약 30초 (병렬 10 워커 + 배치 인덱싱)</p>
      </Card>
    </div>
  );
}
