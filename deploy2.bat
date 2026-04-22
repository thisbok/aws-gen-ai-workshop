@echo off
setlocal enabledelayedexpansion

REM AgentCore Multi-Agent Workshop - Deployment Script (Windows)
REM Usage: deploy2.bat --profile PROFILE --region REGION
REM        deploy2.bat --destroy

set "SCRIPT_DIR=%~dp0"
set "SCRIPT_DIR=%SCRIPT_DIR:~0,-1%"
set "CDK_DIR=%SCRIPT_DIR%\packages\cdk-infra-python"
set "UI_DIR=%SCRIPT_DIR%\packages\chatbot-ui"
set "ENV_FILE=%CDK_DIR%\.env"
set "AWS_PROFILE_ARG="
set "AWS_REGION_ARG="
set "DESTROY_MODE=false"

:parse_args
if "%~1"=="" goto :start
if /i "%~1"=="--profile" set "AWS_PROFILE_ARG=%~2" & shift & shift & goto :parse_args
if /i "%~1"=="--region" set "AWS_REGION_ARG=%~2" & shift & shift & goto :parse_args
if /i "%~1"=="--destroy" set "DESTROY_MODE=true" & shift & goto :parse_args
if /i "%~1"=="--help" echo Usage: deploy2.bat [--profile PROFILE] [--region REGION] [--destroy] & exit /b 0
echo Unknown option: %~1
exit /b 1

:start
echo.
echo ========================================
echo   AgentCore Multi-Agent Workshop
echo ========================================
echo.

REM =====================================================================
REM  PREREQUISITES
REM =====================================================================
echo [INFO] Checking prerequisites...

where aws >nul 2>&1
if !errorlevel! NEQ 0 echo [ERROR] aws not found & exit /b 1
where cdk >nul 2>&1
if !errorlevel! NEQ 0 echo [ERROR] cdk not found & exit /b 1
where node >nul 2>&1
if !errorlevel! NEQ 0 echo [ERROR] node not found & exit /b 1
where pnpm >nul 2>&1
if !errorlevel! NEQ 0 echo [ERROR] pnpm not found & exit /b 1
where docker >nul 2>&1
if !errorlevel! NEQ 0 echo [ERROR] docker not found & exit /b 1

set "PYTHON_CMD="
where python >nul 2>&1
if !errorlevel!==0 (
    for /f "tokens=*" %%v in ('python -c "import sys; print(sys.version_info.minor)" 2^>nul') do (
        if %%v GEQ 10 set "PYTHON_CMD=python"
    )
)
if "%PYTHON_CMD%"=="" (
    echo [ERROR] Python 3.10+ not found
    exit /b 1
)

docker info >nul 2>&1
if !errorlevel! NEQ 0 echo [ERROR] Docker is not running & exit /b 1

echo [OK] All prerequisites found
echo.

REM =====================================================================
REM  AWS CONFIGURATION
REM =====================================================================
echo ========================================
echo   AWS Configuration
echo ========================================
echo.

if "%AWS_PROFILE_ARG%"=="" set /p "AWS_PROFILE_ARG=AWS profile [default]: "
if "%AWS_PROFILE_ARG%"=="" set "AWS_PROFILE_ARG=default"
set "AWS_PROFILE=%AWS_PROFILE_ARG%"
echo [INFO] Profile: %AWS_PROFILE%

for /f "tokens=*" %%a in ('aws sts get-caller-identity --query Account --output text 2^>nul') do set "ACCOUNT_ID=%%a"
if "%ACCOUNT_ID%"=="" echo [ERROR] Authentication failed & exit /b 1
echo [OK] Account: %ACCOUNT_ID%

if "%AWS_REGION_ARG%"=="" set /p "AWS_REGION_ARG=AWS region [ap-northeast-2]: "
if "%AWS_REGION_ARG%"=="" set "AWS_REGION_ARG=ap-northeast-2"

set "AWS_DEFAULT_REGION=%AWS_REGION_ARG%"
set "AWS_REGION=%AWS_REGION_ARG%"
set "CDK_DEFAULT_REGION=%AWS_REGION_ARG%"
set "CDK_DEFAULT_ACCOUNT=%ACCOUNT_ID%"
set "DOCKER_PLATFORM=arm64"

echo [INFO] Region: %AWS_DEFAULT_REGION%
echo [INFO] Docker: arm64
echo.

REM =====================================================================
REM  DESTROY MODE
REM =====================================================================
if not "%DESTROY_MODE%"=="true" goto :skip_destroy

echo [WARN] Destroying all stacks...
cd /d "%CDK_DIR%"
if exist "%SCRIPT_DIR%\venv\Scripts\activate.bat" call "%SCRIPT_DIR%\venv\Scripts\activate.bat"
cmd /c cdk destroy --all --force
echo [OK] All stacks destroyed.
exit /b 0

:skip_destroy

REM =====================================================================
REM  FEATURE SELECTION
REM =====================================================================
echo ========================================
echo   Feature Selection
echo ========================================
echo.
echo Choose which components to deploy:
echo.

echo 1. Knowledge Base - Bedrock KB with web crawler
set /p "_kb=   Enable Knowledge Base? [Y/n]: "
if /i "%_kb%"=="n" (set "ENABLE_KB=false") else (set "ENABLE_KB=true")

echo.
echo 2. Embedding Pipeline - S3 upload + Lambda + OpenSearch
set /p "_ep=   Enable Embedding Pipeline? [y/N]: "
if /i "%_ep%"=="y" (set "ENABLE_EP=true") else (set "ENABLE_EP=false")

set "ENABLE_OS_MCP=false"
set "EMBEDDING_MODE=text"

if not "%ENABLE_EP%"=="true" goto :skip_ep_options

echo.
echo    Embedding mode:
echo      T = Text only - Titan Embed V2
echo      M = Multimodal - Claude Vision + Titan Embed V2
set /p "_emb=   Choose T or M [T]: "
if /i "%_emb%"=="m" set "EMBEDDING_MODE=multimodal"

echo.
echo 3. OpenSearch MCP - RAG document search via Gateway
set /p "_os=   Enable OpenSearch MCP? [y/N]: "
if /i "%_os%"=="y" set "ENABLE_OS_MCP=true"

:skip_ep_options
echo.
echo --- Summary ---
echo   Core: always ON
echo   Knowledge Base: %ENABLE_KB%
echo   Embedding Pipeline: %ENABLE_EP% - %EMBEDDING_MODE%
echo   OpenSearch MCP: %ENABLE_OS_MCP%
echo.

REM =====================================================================
REM  CREDENTIALS
REM =====================================================================
echo ========================================
echo   Credentials (Enter to skip)
echo ========================================
echo.
set "JIRA_BASE_URL="
set "JIRA_EMAIL="
set "JIRA_API_TOKEN="
set "GITHUB_TOKEN="
set "GITHUB_USERNAME="
set /p "JIRA_BASE_URL=Jira Base URL: "
set /p "JIRA_EMAIL=Jira Email: "
set /p "JIRA_API_TOKEN=Jira API Token: "
echo.
set /p "GITHUB_TOKEN=GitHub Token: "
set /p "GITHUB_USERNAME=GitHub Username: "
echo.
set "COGNITO_USERNAME=testuser"
set "COGNITO_PASSWORD=MyPassword123@"
set /p "COGNITO_USERNAME=Cognito username [testuser]: "
if "%COGNITO_USERNAME%"=="" set "COGNITO_USERNAME=testuser"
set /p "COGNITO_PASSWORD=Cognito password [MyPassword123@]: "
if "%COGNITO_PASSWORD%"=="" set "COGNITO_PASSWORD=MyPassword123@"
echo.

REM =====================================================================
REM  GENERATE .ENV
REM =====================================================================
echo [INFO] Generating .env...

> "%ENV_FILE%" echo # Generated by deploy2.bat
>> "%ENV_FILE%" echo.
>> "%ENV_FILE%" echo JIRA_BASE_URL=%JIRA_BASE_URL%
>> "%ENV_FILE%" echo JIRA_EMAIL=%JIRA_EMAIL%
>> "%ENV_FILE%" echo JIRA_API_TOKEN=%JIRA_API_TOKEN%
>> "%ENV_FILE%" echo GITHUB_TOKEN=%GITHUB_TOKEN%
>> "%ENV_FILE%" echo GITHUB_USERNAME=%GITHUB_USERNAME%
>> "%ENV_FILE%" echo COGNITO_TEST_USERNAME=%COGNITO_USERNAME%
>> "%ENV_FILE%" echo COGNITO_TEST_PASSWORD=%COGNITO_PASSWORD%
>> "%ENV_FILE%" echo ENABLE_KNOWLEDGE_BASE=%ENABLE_KB%
>> "%ENV_FILE%" echo ENABLE_EMBEDDING_PIPELINE=%ENABLE_EP%
>> "%ENV_FILE%" echo EMBEDDING_MODE=%EMBEDDING_MODE%
>> "%ENV_FILE%" echo ENABLE_OPENSEARCH_MCP=%ENABLE_OS_MCP%

echo [OK] .env generated
echo.

REM =====================================================================
REM  PYTHON VENV
REM =====================================================================
echo ========================================
echo   Python Environment
echo ========================================
echo.

if not exist "%SCRIPT_DIR%\venv\Scripts\python.exe" (
    echo [INFO] Creating virtual environment...
    %PYTHON_CMD% -m venv "%SCRIPT_DIR%\venv"
)

call "%SCRIPT_DIR%\venv\Scripts\activate.bat"
echo [INFO] Installing dependencies...
cmd /c pip install --upgrade pip
cmd /c pip install -r "%CDK_DIR%\requirements.txt"
cmd /c pip install "aws-cdk.aws-bedrock-agentcore-alpha==2.231.0a0" 2>nul
echo [OK] Python dependencies installed
echo.

REM =====================================================================
REM  BUILD UI
REM =====================================================================
echo ========================================
echo   Building Chatbot UI
echo ========================================
echo.

cd /d "%UI_DIR%"
if not exist "node_modules" (
    echo [INFO] Installing npm dependencies...
    cmd /c pnpm install
)
echo [INFO] Building...
cmd /c pnpm build
echo [OK] UI built
echo.

REM =====================================================================
REM  CDK DEPLOY
REM =====================================================================
echo ========================================
echo   CDK Deployment
echo ========================================
echo.

cd /d "%CDK_DIR%"
call "%SCRIPT_DIR%\venv\Scripts\activate.bat"

echo [INFO] Region: %CDK_DEFAULT_REGION%  Account: %CDK_DEFAULT_ACCOUNT%
echo.
echo [INFO] Bootstrapping CDK...
cmd /c cdk bootstrap "aws://%CDK_DEFAULT_ACCOUNT%/%CDK_DEFAULT_REGION%"
echo.
echo [INFO] Deploying all stacks (15-30 minutes)...
cmd /c cdk deploy --all --require-approval never
echo.
echo [OK] CDK deployment complete!
echo.

REM Set Cognito password
echo [INFO] Setting test user password...
set "_cogscript=%TEMP%\_cog.bat"
> "%_cogscript%" echo @echo off
>> "%_cogscript%" echo for /f "tokens=*" %%%%p in ('aws cognito-idp list-user-pools --max-results 20 --query "UserPools[?contains(Name,`orchestrator`)].Id" --output text 2^^^>nul') do set "POOL_ID=%%%%p"
>> "%_cogscript%" echo if defined POOL_ID aws cognito-idp admin-set-user-password --user-pool-id %%POOL_ID%% --username %COGNITO_USERNAME% --password %COGNITO_PASSWORD% --permanent 2^^^>nul
cmd /c "%_cogscript%"
echo [OK] Password set
echo.

REM =====================================================================
REM  UPLOAD UI TO S3
REM =====================================================================
echo ========================================
echo   Uploading UI to S3
echo ========================================
echo.

set "_qscript=%TEMP%\_cfn.bat"

> "%_qscript%" echo @echo off
>> "%_qscript%" echo aws cloudformation describe-stacks --stack-name WorkshopChatbotUi --query "Stacks[0].Outputs[?contains(OutputKey,'SiteBucket')].OutputValue" --output text
for /f "tokens=*" %%b in ('cmd /c "%_qscript%" 2^>nul') do set "SITE_BUCKET=%%b"

if "%SITE_BUCKET%"=="" echo [WARN] ChatbotUi stack not found, skipping & goto :done
if "%SITE_BUCKET%"=="None" echo [WARN] ChatbotUi stack not found, skipping & goto :done

echo [INFO] Syncing to s3://%SITE_BUCKET%/
aws s3 sync "%UI_DIR%\dist" "s3://%SITE_BUCKET%/" --exclude "config.json"

> "%_qscript%" echo @echo off
>> "%_qscript%" echo aws cloudformation describe-stacks --stack-name WorkshopChatbotUi --query "Stacks[0].Outputs[?contains(OutputKey,'DistributionId')].OutputValue" --output text
for /f "tokens=*" %%d in ('cmd /c "%_qscript%" 2^>nul') do set "DIST_ID=%%d"

if defined DIST_ID if not "%DIST_ID%"=="None" (
    echo [INFO] Invalidating CloudFront...
    aws cloudfront create-invalidation --distribution-id %DIST_ID% --paths "/*" >nul 2>&1
)

echo [OK] UI uploaded
echo.

REM =====================================================================
REM  DONE
REM =====================================================================
:done
echo ========================================
echo   Deployment Complete!
echo ========================================
echo.

> "%_qscript%" echo @echo off
>> "%_qscript%" echo aws cloudformation describe-stacks --stack-name WorkshopChatbotUi --query "Stacks[0].Outputs[?OutputKey=='CloudFrontUrl'].OutputValue" --output text
for /f "tokens=*" %%u in ('cmd /c "%_qscript%" 2^>nul') do set "CF_URL=%%u"

if defined CF_URL if not "%CF_URL%"=="None" echo   URL: %CF_URL%
echo   Login: %COGNITO_USERNAME% / %COGNITO_PASSWORD%
echo.

endlocal
