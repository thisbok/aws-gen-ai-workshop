# Chatbot UI, Embedding Pipeline & RAG 설정 가이드

## Architecture

```
사용자 브라우저 → CloudFront → S3 (정적 UI)
                  ↓
            Cognito 인증 (User Pool + Identity Pool)
                  ↓
          Orchestrator Agent (Claude Sonnet 4.6)
          ├── Gateway (SigV4, Semantic Search)
          │   ├── Jira MCP              ← 항상
          │   ├── GitHub MCP            ← 항상
          │   └── OpenSearch MCP        ← 선택 (ENABLE_OPENSEARCH_MCP)
          ├── Text2SQL Agent            ← 항상
          └── Knowledge Base            ← 선택 (ENABLE_KNOWLEDGE_BASE)

문서 임베딩 파이프라인 (선택: ENABLE_EMBEDDING_PIPELINE):
  브라우저 → S3 (Identity Pool 임시 자격증명)
              ↓ S3 이벤트 (uploads/ prefix)
            Lambda (Docker, ARM64, 15분)
              ├── 텍스트 추출 (PDF, PPTX, DOCX, XLSX, HTML, TXT, MD, CSV, JSON)
              ├── 재귀 텍스트 청킹 (파일 유형별 설정)
              ├── Titan Embed V2 (10 워커 병렬)
              └── OpenSearch Serverless (bulk 인덱싱, knn_vector)
```

## Feature Flags

`packages/cdk-infra-python/.env`에서 선택적 컴포넌트를 제어합니다.

| 플래그 | 기본값 | 설명 | 의존성 |
|--------|--------|------|--------|
| `ENABLE_KNOWLEDGE_BASE` | `true` | Bedrock Knowledge Base + 웹 크롤러 | 없음 |
| `ENABLE_EMBEDDING_PIPELINE` | `false` | S3 문서 버킷, OpenSearch Serverless, Lambda, Cognito Identity Pool | 없음 |
| `ENABLE_OPENSEARCH_MCP` | `false` | OpenSearch MCP 서버 (RAG 검색) + Gateway 타겟 | `ENABLE_EMBEDDING_PIPELINE=true` 필수 |

**의존성 규칙**: `ENABLE_OPENSEARCH_MCP=true` 설정 시 `ENABLE_EMBEDDING_PIPELINE=true`가 필수입니다. 위반 시 `cdk synth`에서 `ValueError`가 발생합니다.

### Deployment Scenarios

| 시나리오 | KB | Embed | OS MCP | UI 기능 |
|---------|:---:|:-----:|:------:|---------|
| **최소** | - | - | - | 채팅 + Jira/GitHub/Text2SQL |
| **KB만** | O | - | - | + 지식 베이스 검색 |
| **문서 업로드만** | - | O | - | + S3 업로드/임베딩 (검색은 불가) |
| **전체 RAG** | - | O | O | + 문서 업로드 + OpenSearch RAG 검색 |
| **풀 스택** | O | O | O | 모든 기능 |

### UI 자동 적응

| 조건 | 문서 관리 탭 | 업로드 버튼 | KB 도구 | OpenSearch 도구 |
|------|:-----------:|:----------:|:-------:|:--------------:|
| Embedding Pipeline OFF | 숨김 | 숨김 | - | - |
| Embedding Pipeline ON | 표시 | 표시 | - | - |
| Knowledge Base OFF | - | - | 제외 | - |
| OpenSearch MCP ON | - | - | - | Gateway 자동 발견 |

## 배포 방법

### deploy.sh (권장)

```bash
./deploy.sh --profile YOUR_PROFILE --region ap-northeast-2
```

스크립트 흐름:
1. Prerequisites 확인 (aws, cdk, node, pnpm, python 3.10+, docker)
2. AWS 프로필/리전 설정 + `CDK_DEFAULT_ACCOUNT/REGION` 자동 설정
3. Feature 선택 (대화형)
4. 자격증명 입력 (Enter로 스킵 가능)
5. `.env` 생성
6. Python venv + CDK 의존성 설치
7. UI 빌드 (`pnpm build`)
8. CDK bootstrap + 전체 배포
9. UI S3 동기화 + CloudFront 캐시 무효화
10. 결과 출력 (URL, 로그인 정보)

### 수동 배포

```bash
# .env 설정
cp packages/cdk-infra-python/.env.example packages/cdk-infra-python/.env
# .env 편집

# UI 빌드
cd packages/chatbot-ui && pnpm install && pnpm build && cd ../..

# CDK 배포
cd packages/cdk-infra-python
source ../../venv/bin/activate
export AWS_PROFILE=xxx CDK_DEFAULT_ACCOUNT=123456789 CDK_DEFAULT_REGION=ap-northeast-2
cdk bootstrap aws://$CDK_DEFAULT_ACCOUNT/$CDK_DEFAULT_REGION
cdk deploy --all --require-approval never

# UI S3 업로드 (CDK 배포 후 필수)
BUCKET=$(aws cloudformation describe-stacks --stack-name WorkshopChatbotUi \
  --query "Stacks[0].Outputs[?contains(OutputKey,'SiteBucket')].OutputValue" --output text)
aws s3 sync ../chatbot-ui/dist/ s3://$BUCKET/ --exclude config.json
DIST_ID=$(aws cloudformation describe-stacks --stack-name WorkshopChatbotUi \
  --query "Stacks[0].Outputs[?contains(OutputKey,'DistributionId')].OutputValue" --output text)
aws cloudfront create-invalidation --distribution-id $DIST_ID --paths "/*"
```

**중요**: CDK 배포만으로는 UI 파일이 S3에 업로드되지 않을 수 있습니다. `aws s3 sync` 단계를 반드시 실행하세요. `deploy.sh`는 이를 자동으로 처리합니다.

## CDK 스택 구성

| 스택 | 조건 | 주요 리소스 |
|------|------|------------|
| `AgentCoreWorkshopOrchestratorAgent` | 항상 | AgentCore Runtime, Cognito User Pool, Memory |
| `AgentCoreWorkshopJiraMcp` | 항상 | Jira MCP Runtime, Cognito OAuth2 |
| `AgentCoreWorkshopGitHubMcp` | 항상 | GitHub MCP Runtime, Cognito OAuth2 |
| `AgentCoreWorkshopText2SqlAgent` | 항상 | Text2SQL Runtime, Glue DB, Athena, S3 |
| `AgentCoreWorkshopGateway` | 항상 | Gateway (MCP 타겟 조건부: Jira + GitHub + OpenSearch) |
| `WorkshopKnowledgeBase` | `ENABLE_KNOWLEDGE_BASE` | Bedrock KB, Web Crawler |
| `WorkshopEmbeddingPipeline` | `ENABLE_EMBEDDING_PIPELINE` | S3 Bucket, OpenSearch Serverless, Lambda Docker, Identity Pool |
| `AgentCoreWorkshopOpenSearchMcp` | `ENABLE_OPENSEARCH_MCP` | OpenSearch MCP Runtime, AOSS Access Policy, OAuth2 |
| `WorkshopChatbotUi` | 항상 | S3 + CloudFront, config.json 자동 생성 |

### 스택 의존성

```
OrchestratorAgent (root)
├── JiraMcp ──────────────────→ Gateway
├── GitHubMcp ─────────────────→ Gateway
├── Text2SqlAgent
├── KnowledgeBase (optional, independent)
├── EmbeddingPipeline (optional)
│   └── OpenSearchMcp (optional) → Gateway
└── ChatbotUi (depends on all above)
```

## config.json

CDK 배포 시 `chatbot_ui_stack.py`가 자동 생성합니다. 수동 편집 불필요.

```json
{
  "region": "ap-northeast-2",
  "agentArn": "arn:aws:bedrock-agentcore:ap-northeast-2:...:runtime/...",
  "cognitoSecret": "orchestrator_agent/cognito/credentials",
  "documentBucket": "embedding-pipeline-docs-...",
  "appTitle": "AI Workshop",
  "appSubtitle": "Multi-Agent Orchestrator",
  "cognito": {
    "userPoolId": "ap-northeast-2_xxxxx",
    "clientId": "xxxxxxxxx",
    "identityPoolId": "ap-northeast-2:xxxxxxxx-..."
  }
}
```

| 필드 | 빈 문자열이면 |
|------|-------------|
| `documentBucket` | 문서 관리 탭 + 업로드 버튼 숨김 |
| `cognito.identityPoolId` | S3 브라우저 접근 비활성화 |

## 커스터마이징

### 앱 제목 변경

`cdk.json` → `context` → `chatbot-ui`:
```json
"chatbot-ui": {
  "app-title": "My Company",
  "app-subtitle": "AI Assistant"
}
```

### Embedding Pipeline 설정

`cdk.json` → `context` → `embedding-pipeline`:
```json
"embedding-pipeline": {
  "tool-name": "embedding_pipeline",
  "index-name": "documents",
  "embedding-model-id": "amazon.titan-embed-text-v2:0"
}
```

### LLM 모델 변경

현재 모든 에이전트가 `global.anthropic.claude-sonnet-4-6` (Global CRIS)을 사용합니다.

변경 시 두 파일을 수정하고 재배포:
- `packages/agentcore-agents/orchestrator-agent/orchestrator_agent.py` (line ~181)
- `packages/agentcore-agents/text2sql-agent/text2sql_agent.py` (line ~137, ~220)

Global CRIS 모델만 서울 리전(`ap-northeast-2`)에서 사용 가능합니다.

## OpenSearch MCP 서버

`ENABLE_OPENSEARCH_MCP=true`일 때 Gateway에 자동 등록. 오케스트레이터가 자동 발견합니다.

| 도구 | 설명 |
|------|------|
| `search_documents(query, max_results)` | Titan Embed V2로 쿼리 임베딩 → k-NN 벡터 검색 |
| `list_indexed_documents()` | 인덱싱된 문서 목록 + 청크 수 (aggregation) |

오케스트레이터 코드 수정 불필요 — Gateway 도구 자동 발견 + 시스템 프롬프트 동적 라우팅.

## Embedding Pipeline 세부

### 처리 흐름

S3 업로드 → S3 이벤트 → Lambda → 텍스트 추출 → 재귀 청킹 → Titan Embed V2 (병렬) → OpenSearch bulk 인덱싱

### 파일 유형별 청킹

| 파일 유형 | 청크 크기 (문자) | 오버랩 |
|----------|-----------------|--------|
| PDF | 1000 | 250 |
| PPTX | 2000 | 0 |
| DOCX | 1000 | 200 |
| XLSX | 1500 | 0 |
| HTML/MD/TXT | 800 | 200 |
| CSV/JSON | 1000 | 100 |

### 인덱스 매핑

Lambda가 첫 실행 시 `ensure_index_mapping()`으로 올바른 매핑을 자동 생성합니다:
- `embedding`: `knn_vector` (1024차원, FAISS HNSW)
- `filename`, `s3_key`, `file_extension`: `keyword` (aggregation 지원)
- `text`: `text` (전문 검색)

### 제한 사항

| 항목 | 값 |
|------|-----|
| 최대 파일 크기 | 100 MB (UI + Lambda 양쪽 검증) |
| 동시 임베딩 워커 | 10 |
| OpenSearch bulk 크기 | 50 문서 |
| Lambda 타임아웃 | 15분 |
| Lambda 메모리 | 3008 MB |
| 중복 방지 | 동일 S3 key 업로드 시 기존 청크 자동 삭제 |
| 지원 형식 | PDF, TXT, MD, HTML, JSON, CSV, PPTX, DOCX, XLSX |

## Troubleshooting

### 로그인 화면이 안 나옴
정상 동작입니다. Amplify가 Cognito Refresh Token(30일)으로 세션을 자동 유지합니다. 강제 로그아웃은 UI 헤더의 "로그아웃" 버튼을 사용하세요.

### 채팅에서 응답 없음
1. 브라우저 개발자 도구(F12) → Network 탭에서 `/invocations` 요청 확인
2. HTTP 200인데 에러 메시지 → 모델 ID 문제 가능 (`global.anthropic.claude-sonnet-4-6` 사용 중인지 확인)
3. 오케스트레이터 로그: CloudWatch → `/aws/bedrock-agentcore/runtimes/orchestrator_agent-{ID}-DEFAULT`

### "문서 관리" 탭이 안 보임
`ENABLE_EMBEDDING_PIPELINE=true`로 배포했는지 확인. config.json의 `documentBucket`이 비어있으면 탭이 숨겨짐.

### 인덱스 확인 에러 (aggregation failed)
OpenSearch 인덱스 매핑이 잘못된 경우. 인덱스를 삭제하고 문서를 다시 업로드하면 Lambda가 올바른 매핑으로 재생성합니다.

### S3 업로드 실패 ("No credentials")
Identity Pool이 설정되지 않음. `ENABLE_EMBEDDING_PIPELINE=true`로 배포 시 자동 생성됨.

### CDK 배포 시 리전 오류 ("us-east-1 bootstrap not found")
`CDK_DEFAULT_ACCOUNT`와 `CDK_DEFAULT_REGION` 환경변수가 설정되었는지 확인. `deploy.sh`는 자동으로 설정합니다.

### UI 배포 후 404 에러
CDK BucketDeployment 타이밍 이슈. `aws s3 sync` 수동 실행 또는 `deploy.sh` 사용 (자동 처리).

## Tear Down

```bash
./deploy.sh --profile YOUR_PROFILE --destroy
# 또는
cd packages/cdk-infra-python
cdk destroy --all --force
```
