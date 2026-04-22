# AgentCore Multi-Agent Workshop

Amazon Bedrock AgentCore 기반의 멀티 에이전트 시스템 워크숍입니다. MCP(Model Context Protocol) Gateway를 통한 도구 라우팅, RAG 문서 검색, Text2SQL 데이터 분석을 하나의 오케스트레이터 에이전트가 통합 제공합니다.

## Architecture

```
사용자 브라우저 → CloudFront → S3 (Chatbot UI)
                    ↓
              Cognito 인증
                    ↓
            Orchestrator Agent (Claude Sonnet 4.6)
            ├── Gateway (SigV4, Semantic Search)
            │   ├── Jira MCP Server           ← 프로젝트 관리
            │   ├── GitHub MCP Server         ← 레포지토리 분석
            │   └── OpenSearch MCP Server     ← 문서 RAG 검색 (선택)
            ├── Text2SQL Agent                ← 데이터 분석 (Athena)
            └── Knowledge Base                ← 일반 Q&A (선택)

문서 업로드 (선택):
  브라우저 → S3 (Identity Pool) → Lambda → Titan Embed V2 → OpenSearch Serverless
```

## Quick Start

### Prerequisites

- AWS CLI (configured), CDK >= 2.231.0, Python >= 3.10, Node.js >= 20, pnpm, Docker

### One-Command Deploy

```bash
./deploy.sh --profile YOUR_AWS_PROFILE --region ap-northeast-2
```

이 스크립트가 대화형으로 안내합니다:
1. 피처 선택 (Knowledge Base, Embedding Pipeline, OpenSearch MCP)
2. 자격증명 입력 (Jira, GitHub — Enter로 스킵 가능)
3. `.env` 생성 → Python 환경 → UI 빌드 → CDK 배포 → S3 업로드

### Manual Deploy

```bash
# 1. 가상환경
python3 -m venv venv && source venv/bin/activate
pip install -r packages/cdk-infra-python/requirements.txt

# 2. .env 설정
cp packages/cdk-infra-python/.env.example packages/cdk-infra-python/.env
# .env 편집: 자격증명 + 피처 플래그

# 3. UI 빌드
cd packages/chatbot-ui && pnpm install && pnpm build && cd ../..

# 4. CDK 배포
cd packages/cdk-infra-python
cdk bootstrap aws://ACCOUNT_ID/REGION
cdk deploy --all --require-approval never

# 5. UI 업로드 (CDK 배포 후)
BUCKET=$(aws cloudformation describe-stacks --stack-name WorkshopChatbotUi \
  --query "Stacks[0].Outputs[?contains(OutputKey,'SiteBucket')].OutputValue" --output text)
aws s3 sync ../chatbot-ui/dist/ s3://$BUCKET/ --exclude config.json
```

## Feature Flags

`.env`에서 선택적 컴포넌트를 제어합니다:

| 플래그 | 기본값 | 설명 | 의존성 |
|--------|--------|------|--------|
| `ENABLE_KNOWLEDGE_BASE` | `true` | Bedrock KB + 웹 크롤러 | 없음 |
| `ENABLE_EMBEDDING_PIPELINE` | `false` | S3 문서 업로드, OpenSearch, Lambda 임베딩 | 없음 |
| `ENABLE_OPENSEARCH_MCP` | `false` | OpenSearch RAG 검색 MCP 서버 | Embedding Pipeline 필수 |

### Deployment Scenarios

| 시나리오 | KB | Embed | OS MCP | UI 기능 |
|---------|:---:|:-----:|:------:|---------|
| 최소 | - | - | - | 채팅 + Jira/GitHub/Text2SQL |
| KB만 | O | - | - | + 지식 베이스 검색 |
| 문서 업로드 | - | O | - | + S3 업로드 (검색 불가) |
| 전체 RAG | - | O | O | + 업로드 + RAG 검색 |
| 풀 스택 | O | O | O | 모든 기능 |

## CDK Stacks

| 스택 | 조건 | 리소스 |
|------|------|--------|
| `AgentCoreWorkshopOrchestratorAgent` | 항상 | AgentCore Runtime, Cognito, Memory |
| `AgentCoreWorkshopJiraMcp` | 항상 | Jira MCP Runtime, OAuth2 |
| `AgentCoreWorkshopGitHubMcp` | 항상 | GitHub MCP Runtime, OAuth2 |
| `AgentCoreWorkshopText2SqlAgent` | 항상 | Text2SQL Runtime, Glue, Athena, S3 |
| `AgentCoreWorkshopGateway` | 항상 | Gateway (MCP 타겟은 조건부) |
| `WorkshopKnowledgeBase` | `ENABLE_KNOWLEDGE_BASE` | Bedrock KB, Web Crawler |
| `WorkshopEmbeddingPipeline` | `ENABLE_EMBEDDING_PIPELINE` | S3, OpenSearch Serverless, Lambda, Identity Pool |
| `AgentCoreWorkshopOpenSearchMcp` | `ENABLE_OPENSEARCH_MCP` | OpenSearch MCP Runtime, AOSS Access Policy |
| `WorkshopChatbotUi` | 항상 | S3 + CloudFront, config.json 자동 생성 |

## Repository Structure

```
packages/
├── agentcore-agents/
│   ├── orchestrator-agent/       # 중앙 오케스트레이터 (Strands + Claude Sonnet 4.6)
│   └── text2sql-agent/           # NL→SQL 변환 (Strands + Athena)
├── agentcore-mcp-servers/
│   ├── jira-mcp/                 # Jira MCP (FastMCP)
│   ├── github-mcp/               # GitHub MCP (FastMCP)
│   └── opensearch-mcp/           # OpenSearch RAG MCP (FastMCP)
├── embedding-pipeline/           # S3→Lambda→Titan Embed→OpenSearch
├── chatbot-ui/                   # React + Vite + Tailwind + shadcn/ui
└── cdk-infra-python/             # AWS CDK (Python) — 전체 인프라
deploy.sh                         # 대화형 배포 스크립트
CHATBOT_UI_AND_PIPELINE_GUIDE.md  # 상세 설정/커스터마이징 가이드
```

## Customization

### App Title

`packages/cdk-infra-python/cdk.json`:
```json
"chatbot-ui": {
  "app-title": "My Company",
  "app-subtitle": "AI Assistant"
}
```

### Embedding Model

`packages/cdk-infra-python/cdk.json`:
```json
"embedding-pipeline": {
  "embedding-model-id": "amazon.titan-embed-text-v2:0"
}
```

### LLM Model

`packages/agentcore-agents/orchestrator-agent/orchestrator_agent.py`와 `text2sql-agent/text2sql_agent.py`에서 model_id 변경 후 재배포.

## Tear Down

```bash
./deploy.sh --profile YOUR_AWS_PROFILE --destroy
# 또는
cd packages/cdk-infra-python && cdk destroy --all --force
```

## License

Apache License 2.0 - see [LICENSE](LICENSE)
