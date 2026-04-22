# Athena Text2SQL Agent (Sample)

이 디렉토리는 Athena 기반 Text2SQL Agent의 백업본입니다.
현재 배포 버전은 Aurora PostgreSQL을 사용합니다.

## 복원 방법

Athena 버전으로 되돌리려면:

```bash
# 1. Agent 코드 복원
cp samples/athena-text2sql-agent/text2sql_agent.py packages/agentcore-agents/text2sql-agent/
cp samples/athena-text2sql-agent/requirements.txt packages/agentcore-agents/text2sql-agent/
cp samples/athena-text2sql-agent/Dockerfile packages/agentcore-agents/text2sql-agent/
cp -r samples/athena-text2sql-agent/sample_data/ packages/agentcore-agents/text2sql-agent/

# 2. CDK 스택 복원
cp samples/athena-text2sql-agent/athena_text2sql_agent_stack.py packages/cdk-infra-python/src/stacks/text2sql_agent_stack.py

# 3. 재배포
cd packages/cdk-infra-python
cdk deploy AgentCoreWorkshopText2SqlAgent
```

## 파일 구조

| 파일 | 설명 |
|------|------|
| `text2sql_agent.py` | Athena + Bedrock 기반 NL→SQL Agent |
| `requirements.txt` | Python 의존성 |
| `Dockerfile` | 컨테이너 빌드 설정 |
| `sample_data/*.csv` | Athena 외부 테이블용 CSV 데이터 |
| `athena_text2sql_agent_stack.py` | CDK 스택 (Athena + Glue + S3) |
