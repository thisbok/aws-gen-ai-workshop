# Customization Guide — Agent & MCP Server 추가

이 가이드는 새로운 Agent 또는 MCP Server를 이 프로젝트에 추가하는 방법을 설명합니다.

## 두 가지 확장 방식

| 방식 | 사용 시점 | 예시 | 오케스트레이터 연동 |
|------|----------|------|-------------------|
| **Agent** (HTTP) | LLM 추론이 필요한 복잡한 작업 | RDS Text2SQL, 코드 분석 | 오케스트레이터 코드에 `@tool` 추가 필요 |
| **MCP Server** (Gateway) | API 호출 + 결과 반환이 중심인 작업 | Asana, Slack, Confluence | **코드 변경 없이** Gateway에 등록하면 자동 발견 |

**판단 기준**: "중간에 LLM이 판단해야 하는가?" → Agent. "API 결과를 그대로 전달하면 되는가?" → MCP Server.

---

## Part 1: MCP Server 추가 (권장 — 가장 간단)

### 예시: Asana MCP Server

MCP Server는 Gateway에 등록하면 오케스트레이터가 **자동으로 도구를 발견**합니다. 코드 변경이 최소화됩니다.

### Step 1: MCP Server 코드 작성

```
packages/agentcore-mcp-servers/asana-mcp/
├── asana_mcp.py       # FastMCP 서버
├── Dockerfile         # 컨테이너
├── requirements.txt   # 의존성
└── .dockerignore
```

핵심 패턴 (`asana_mcp.py`):

```python
from mcp.server.fastmcp import FastMCP
import boto3

mcp = FastMCP(host="0.0.0.0", stateless_http=True)
ssm_client = boto3.client("ssm")

# SSM에서 설정 로드
def get_config():
    tool_name = os.environ.get("TOOL_NAME", "asana_mcp")
    response = ssm_client.get_parameters(
        Names=[f"/{tool_name}/config/asana_token"],
        WithDecryption=True,
    )
    return {p["Name"].split("/")[-1]: p["Value"] for p in response["Parameters"]}

# 도구 등록
@mcp.tool()
def search_tasks(workspace_gid: str, query: str) -> dict:
    """Search tasks in Asana workspace."""
    # API 호출 + 결과 반환
    return {"status": "success", "tasks": [...]}

@mcp.tool()
def create_task(project_gid: str, name: str) -> dict:
    """Create a new task in Asana."""
    return {"status": "success", "task": {...}}

# 서버 실행
mcp.run(transport="streamable-http")
```

**완성된 샘플**: `samples/asana-mcp-server/` 디렉토리 참고

### Step 2: CDK 스택 생성

`packages/cdk-infra-python/src/stacks/asana_mcp_stack.py` — **`github_mcp_stack.py`를 복제하고 이름만 변경**:

```python
class AsanaMcpAgentCoreStack(Stack):
    def __init__(self, scope, construct_id, **kwargs):
        super().__init__(scope, construct_id, **kwargs)

        agentcore_context = self.node.try_get_context("asana-mcp-agentcore") or {}
        self.tool_name = agentcore_context.get("tool-name", "asana_mcp")

        # 아래 메서드들은 github_mcp_stack.py에서 그대로 복사
        self.agentcore_role = self._create_agentcore_role()
        self.log_group = self._create_log_group()
        self.user_pool, self.user_pool_client, self.user_pool_domain = self._create_cognito()
        self._store_cognito_credentials()
        self.runtime = self._create_agentcore_runtime()     # ← Docker 경로만 변경
        self.runtime_endpoint_url = self._create_endpoint_url()
        self.oauth_provider_arn, self.oauth_secret_arn = self._create_oauth_provider()
        self._create_ssm_parameters(asana_config)           # ← 서비스별 파라미터 변경
        self._create_outputs()
```

변경할 부분만 정리:

| 항목 | GitHub 원본 | Asana 변경 |
|------|------------|-----------|
| 클래스명 | `GitHubMcpAgentCoreStack` | `AsanaMcpAgentCoreStack` |
| context key | `"github-mcp-agentcore"` | `"asana-mcp-agentcore"` |
| tool_name 기본값 | `"github_mcp"` | `"asana_mcp"` |
| Docker 경로 | `"github-mcp"` | `"asana-mcp"` |
| Runtime 이름 | `"GitHubMCPRuntime"` | `"AsanaMCPRuntime"` |
| SSM 파라미터 | `github_token`, `github_username` | `asana_token` |
| 환경변수 config | `GITHUB_TOKEN` env var | `ASANA_TOKEN` env var |

**중요**: `protocol_configuration=agentcore.ProtocolType.MCP` — MCP 프로토콜 사용.

### Step 3: Gateway에 연결

`agentcore_gateway_stack.py` 수정:

```python
def __init__(
    self, scope, construct_id,
    jira_mcp_stack=None,
    github_mcp_stack=None,
    opensearch_mcp_stack=None,
    asana_mcp_stack=None,          # ← 추가
    **kwargs,
):
    ...
    if asana_mcp_stack:
        self._add_mcp_target("asana", asana_mcp_stack)  # ← 추가
```

### Step 4: app.py에 등록

```python
from src.stacks.asana_mcp_stack import AsanaMcpAgentCoreStack

# .env에서 피처 플래그 (선택적)
ENABLE_ASANA = is_enabled("ENABLE_ASANA_MCP", False)

asana_mcp_stack = None
if ENABLE_ASANA:
    asana_mcp_stack = AsanaMcpAgentCoreStack(
        app, "AgentCoreWorkshopAsanaMcp",
        description="Asana MCP Server", env=cdk_env,
    )
    asana_mcp_stack.add_dependency(orchestrator_agent_stack)
    gateway_stack.add_dependency(asana_mcp_stack)

# Gateway에 전달
gateway_stack = AgentCoreGatewayStack(
    app, "AgentCoreWorkshopGateway",
    ...,
    asana_mcp_stack=asana_mcp_stack,    # ← 추가
)
```

### Step 5: cdk.json 컨텍스트 추가

```json
"asana-mcp-agentcore": {
    "tool-name": "asana_mcp"
}
```

### Step 6: .env에 자격증명 추가

```
ASANA_TOKEN=your-asana-personal-access-token
ENABLE_ASANA_MCP=true
```

### Step 7: 배포

```bash
./deploy.sh --profile YOUR_PROFILE --region ap-northeast-2
```

**오케스트레이터 코드 변경 불필요** — Gateway가 Asana MCP 도구를 자동 발견합니다.

---

## Part 2: Agent 추가

### 예시: RDS Text2SQL Agent

Agent는 내부에 LLM을 사용하여 NL→SQL 변환 같은 복잡한 추론을 수행합니다. 오케스트레이터에서 HTTP로 직접 호출합니다.

### Step 1: Agent 코드 작성

```
packages/agentcore-agents/rds-text2sql-agent/
├── rds_text2sql_agent.py    # Strands Agent
├── Dockerfile               # 컨테이너
└── requirements.txt
```

핵심 패턴 (`rds_text2sql_agent.py`):

```python
from bedrock_agentcore import BedrockAgentCoreApp
from strands import Agent, tool
from strands.models import BedrockModel

app = BedrockAgentCoreApp()

@tool
def query_rds_database(natural_language_query: str) -> dict:
    """Convert NL to SQL and execute against RDS."""
    schema = get_schema()       # DB 스키마 조회
    sql = llm_generate_sql(schema, natural_language_query)  # LLM으로 SQL 생성
    return execute_query(sql)   # SQL 실행 + 결과 반환

@app.entrypoint
async def agent_invocation(payload, context):
    prompt = payload.get("prompt", "")
    model = BedrockModel(model_id="global.anthropic.claude-sonnet-4-6", ...)
    agent = Agent(model=model, tools=[query_rds_database])
    async for event in agent.stream_async(prompt):
        yield event
```

**완성된 샘플**: `samples/rds-text2sql-agent/` 디렉토리 참고

### Step 2: CDK 스택 생성

`text2sql_agent_stack.py`를 복제하고 수정:

| 항목 | Text2SQL 원본 | RDS Text2SQL 변경 |
|------|-------------|------------------|
| 클래스명 | `Text2SqlAgentStack` | `RdsText2SqlAgentStack` |
| context key | `"text2sql-agent"` | `"rds-text2sql-agent"` |
| tool_name | `"text2sql_agent"` | `"rds_text2sql_agent"` |
| Docker 경로 | `"text2sql-agent"` | `"rds-text2sql-agent"` |
| IAM 권한 | Athena, Glue, S3 | **RDS, Secrets Manager** |
| 추가 리소스 | Glue DB, S3 버킷 | RDS 연결 정보 SSM |

**중요**: `protocol_configuration=agentcore.ProtocolType.HTTP` — HTTP 프로토콜 사용.

### Step 3: 오케스트레이터에 도구 추가

`orchestrator_agent.py`에 추가:

```python
# 1. 호출 함수 (invoke_text2sql_agent 패턴 복제)
def invoke_rds_agent(question: str, user_id: str) -> dict:
    ssm_client = boto3.client("ssm", region_name=AWS_REGION)
    agent_arn = ssm_client.get_parameter(
        Name="/rds_text2sql_agent/runtime/agent_arn"
    )["Parameter"]["Value"]
    token_manager = CognitoTokenManager(
        secret_name="rds_text2sql_agent/cognito/credentials"
    )
    bearer_token = token_manager.get_fresh_token()

    encoded_arn = agent_arn.replace(":", "%3A").replace("/", "%2F")
    url = f"https://bedrock-agentcore.{AWS_REGION}.amazonaws.com/runtimes/{encoded_arn}/invocations?qualifier=DEFAULT"

    response = requests.post(url,
        headers={"authorization": f"Bearer {bearer_token}", "Content-Type": "application/json"},
        json={"prompt": question, "user_id": user_id},
        timeout=180,
    )
    # SSE 응답 파싱 (기존 패턴 동일)
    ...
    return {"response": full_text}


# 2. @tool 데코레이터
@tool
def query_rds_data(question: str) -> dict:
    """Query the RDS database using natural language.
    Use for questions about relational data, user records, transactions, etc."""
    return invoke_rds_agent(question, f"orchestrator_{uuid.uuid4().hex[:8]}")


# 3. local_tools에 추가 (agent_invocation 함수 내)
local_tools = [query_data, query_rds_data]  # ← 추가
```

### Step 4: 시스템 프롬프트 업데이트

`common/prompts.py`의 라우팅 테이블에 추가:

```python
routing_rows.append(
    "| RDS DATA | users, transactions, relational data | query_rds_data tool |"
)
```

### Step 5: app.py에 등록

```python
from src.stacks.rds_text2sql_stack import RdsText2SqlAgentStack

rds_agent_stack = RdsText2SqlAgentStack(
    app, "AgentCoreWorkshopRdsText2Sql",
    description="RDS Text2SQL Agent", env=cdk_env,
)
rds_agent_stack.add_dependency(orchestrator_agent_stack)
```

---

## Part 3: 파일 구조 요약

### MCP Server 추가 시 변경 파일

```
신규 생성:
  packages/agentcore-mcp-servers/your-mcp/
    ├── your_mcp.py
    ├── Dockerfile
    ├── requirements.txt
    └── .dockerignore
  packages/cdk-infra-python/src/stacks/your_mcp_stack.py

수정:
  packages/cdk-infra-python/app.py                    ← 스택 등록
  packages/cdk-infra-python/cdk.json                  ← context 추가
  packages/cdk-infra-python/.env.example               ← 자격증명/플래그
  packages/cdk-infra-python/src/stacks/agentcore_gateway_stack.py  ← 파라미터 추가
```

### Agent 추가 시 변경 파일

```
신규 생성:
  packages/agentcore-agents/your-agent/
    ├── your_agent.py
    ├── Dockerfile
    └── requirements.txt
  packages/cdk-infra-python/src/stacks/your_agent_stack.py

수정:
  packages/cdk-infra-python/app.py                    ← 스택 등록
  packages/cdk-infra-python/cdk.json                  ← context 추가
  packages/agentcore-agents/orchestrator-agent/orchestrator_agent.py  ← invoke + @tool
  packages/agentcore-agents/orchestrator-agent/common/prompts.py      ← 라우팅 테이블
```

---

## Part 4: 네이밍 컨벤션

| 항목 | 형식 | 예시 |
|------|------|------|
| 디렉토리명 | `kebab-case` | `asana-mcp`, `rds-text2sql-agent` |
| tool_name (SSM) | `snake_case` | `asana_mcp`, `rds_text2sql_agent` |
| CDK context key | `kebab-case` | `"asana-mcp-agentcore"` |
| CDK 스택 클래스 | `PascalCase` | `AsanaMcpAgentCoreStack` |
| CDK 스택 ID | `PascalCase` | `"AgentCoreWorkshopAsanaMcp"` |
| Cognito domain | `kebab-case-accountid` | `asana-mcp-123456789` |
| SSM 경로 | `/{tool_name}/config/*` | `/asana_mcp/config/asana_token` |
| 시크릿 경로 | `{tool_name}/cognito/credentials` | `asana_mcp/cognito/credentials` |
| 로그 그룹 | `/aws/bedrock-agentcore/runtimes/{tool_name}` | |

---

## Part 5: SSM 파라미터 구조

모든 컴포넌트가 동일한 패턴을 따릅니다:

```
/{tool_name}/
├── runtime/
│   ├── agent_name          # tool_name
│   ├── agent_arn           # AgentCore Runtime ARN
│   ├── agent_id            # AgentCore Runtime ID
│   └── endpoint_url        # MCP 서버만: Gateway 연결용 URL
├── config/
│   ├── (서비스별 설정)      # asana_token, rds_host 등
│   └── ...
└── cognito/
    └── credentials         # Secrets Manager (자동 생성)
```

---

## Part 6: DB 엔진 변경 (Text2SQL Agent)

현재 Text2SQL Agent는 **Aurora PostgreSQL** + **SQLAlchemy**를 사용합니다. DB 엔진 변경이 간단합니다.

### PostgreSQL → MySQL로 변경

1. `requirements.txt` 수정:
```
# psycopg2-binary 대신:
pymysql
```

2. CDK 스택 수정 (`text2sql_agent_stack.py`):
```python
# Aurora 엔진 변경
engine=rds.DatabaseClusterEngine.aurora_mysql(
    version=rds.AuroraMysqlEngineVersion.VER_3_07_1,
)
# 환경변수 추가
environment_variables={..., "DB_ENGINE": "mysql"}
```

3. 초기화 SQL: MySQL 문법으로 변경 (`SERIAL` → `AUTO_INCREMENT` 등)

### 외부 DB 연결 (기존 RDS/Aurora 사용)

Aurora 생성 없이 기존 DB에 연결하려면 SSM 파라미터 4개만 변경:

```bash
aws ssm put-parameter --name "/text2sql_agent/config/db_host" --value "your-db.cluster-xxx.rds.amazonaws.com"
aws ssm put-parameter --name "/text2sql_agent/config/db_port" --value "5432"
aws ssm put-parameter --name "/text2sql_agent/config/db_name" --value "your_database"
aws ssm put-parameter --name "/text2sql_agent/config/db_secret_arn" --value "arn:aws:secretsmanager:..."
```

Secret 형식 (Secrets Manager):
```json
{"username": "admin", "password": "your-password"}
```

### Athena 버전 복원

`samples/athena-text2sql-agent/README.md`의 복원 방법을 참고하세요.

---

## 샘플 코드

| 샘플 | 경로 | 유형 | 설명 |
|------|------|------|------|
| Athena Text2SQL Agent | `samples/athena-text2sql-agent/` | Agent (HTTP) | Athena + Glue NL→SQL (이전 기본 버전) |
| RDS Text2SQL Agent | `samples/rds-text2sql-agent/` | Agent (HTTP) | RDS PostgreSQL NL→SQL 변환 |
| Asana MCP Server | `samples/asana-mcp-server/` | MCP (Gateway) | Asana 프로젝트/태스크 관리 |

각 샘플에는 즉시 사용 가능한 `*.py`, `Dockerfile`, `requirements.txt`가 포함되어 있습니다.
