@echo off
setlocal enabledelayedexpansion

REM #######################################################################
REM  AgentCore Multi-Agent Workshop — Interactive Deployment Script (Windows)
REM
REM  Usage:
REM    deploy.bat                          # Interactive mode
REM    deploy.bat --profile demo1          # Specify AWS profile
REM    deploy.bat --region ap-northeast-2  # Specify region
REM    deploy.bat --destroy                # Tear down all stacks
REM #######################################################################

set "SCRIPT_DIR=%~dp0"
set "SCRIPT_DIR=%SCRIPT_DIR:~0,-1%"
set "CDK_DIR=%SCRIPT_DIR%\packages\cdk-infra-python"
set "UI_DIR=%SCRIPT_DIR%\packages\chatbot-ui"
set "ENV_FILE=%CDK_DIR%\.env"

set "AWS_PROFILE_ARG="
set "AWS_REGION_ARG="
set "DESTROY_MODE=false"

REM Parse arguments
:parse_args
if "%~1"=="" goto :end_parse
if /i "%~1"=="--profile" (set "AWS_PROFILE_ARG=%~2" & shift & shift & goto :parse_args)
if /i "%~1"=="--region" (set "AWS_REGION_ARG=%~2" & shift & shift & goto :parse_args)
if /i "%~1"=="--destroy" (set "DESTROY_MODE=true" & shift & goto :parse_args)
if /i "%~1"=="-h" (goto :show_help)
if /i "%~1"=="--help" (goto :show_help)
echo Unknown option: %~1
exit /b 1
:end_parse

goto :main

:show_help
echo Usage: deploy.bat [--profile AWS_PROFILE] [--region REGION] [--destroy]
exit /b 0

REM #######################################################################
REM  Helper functions
REM #######################################################################

:banner
echo.
echo ========================================
echo   %~1
echo ========================================
echo.
goto :eof

:info
echo [INFO] %~1
goto :eof

:success
echo [OK] %~1
goto :eof

:warn
echo [WARN] %~1
goto :eof

:error
echo [ERROR] %~1
goto :eof

:ask_yes_no
set /p "_yn=%~1 [%~2]: "
if "%_yn%"=="" set "_yn=%~2"
if /i "%_yn%"=="y" (set "%~3=true" & goto :eof)
if /i "%_yn%"=="yes" (set "%~3=true" & goto :eof)
set "%~3=false"
goto :eof

:ask_input
set /p "_val=%~1 [%~2]: "
if "%_val%"=="" set "_val=%~2"
set "%~3=%_val%"
goto :eof

REM #######################################################################
REM  Prerequisites check
REM #######################################################################
:check_prerequisites
call :banner "Prerequisites Check"
set "MISSING=false"

where aws >nul 2>&1 && (call :success "aws: found") || (call :error "aws: not found" & set "MISSING=true")
where cdk >nul 2>&1 && (call :success "cdk: found") || (call :error "cdk: not found" & set "MISSING=true")
where node >nul 2>&1 && (call :success "node: found") || (call :error "node: not found" & set "MISSING=true")
where pnpm >nul 2>&1 && (call :success "pnpm: found") || (call :error "pnpm: not found" & set "MISSING=true")
where docker >nul 2>&1 && (call :success "docker: found") || (call :error "docker: not found" & set "MISSING=true")

REM Check Python 3.10+
set "PYTHON_CMD="
where python >nul 2>&1
if !errorlevel!==0 (
    for /f "tokens=*" %%v in ('python -c "import sys; print(sys.version_info.minor)" 2^>nul') do (
        if %%v GEQ 10 (
            set "PYTHON_CMD=python"
            call :success "python: found"
            goto :python_found
        )
    )
)
where python3 >nul 2>&1
if !errorlevel!==0 (
    for /f "tokens=*" %%v in ('python3 -c "import sys; print(sys.version_info.minor)" 2^>nul') do (
        if %%v GEQ 10 (
            set "PYTHON_CMD=python3"
            call :success "python3: found"
            goto :python_found
        )
    )
)
call :error "Python 3.10+ not found"
set "MISSING=true"
:python_found

if "%MISSING%"=="true" (
    call :error "Missing prerequisites. Please install them and retry."
    exit /b 1
)

REM Check Docker running
docker info >nul 2>&1
if !errorlevel! NEQ 0 (
    call :error "Docker is not running. Please start Docker Desktop."
    exit /b 1
)
call :success "Docker is running"

REM Check Docker buildx
docker buildx version >nul 2>&1
if !errorlevel! NEQ 0 (
    call :error "Docker buildx not found. Please update Docker Desktop to the latest version."
    exit /b 1
)
call :success "Docker buildx: found"

REM Check ARM64 cross-platform build support (AgentCore requires ARM64)
set "_arm64_ok=false"
set "_bxcheck=%TEMP%\_bx_check.bat"
> "%_bxcheck%" echo @docker buildx ls 2^>nul
for /f "tokens=*" %%L in ('call "%_bxcheck%"') do (
    echo %%L | findstr /i "arm64" >nul 2>&1
    if !errorlevel!==0 set "_arm64_ok=true"
)

if "%_arm64_ok%"=="true" (
    call :success "ARM64 build support: ready"
) else (
    call :warn "ARM64 build support not found. Installing QEMU..."
    docker run --privileged --rm tonistiigi/binfmt --install arm64
    if !errorlevel! NEQ 0 (
        call :error "Failed to install QEMU ARM64 support."
        echo.
        echo   Please run manually:
        echo     docker run --privileged --rm tonistiigi/binfmt --install arm64
        echo.
        echo   If that fails, see: docs/guide/prerequisites.html
        exit /b 1
    )
    call :success "ARM64 build support: installed via QEMU"
)
echo.
goto :eof

REM #######################################################################
REM  AWS Configuration
REM #######################################################################
:configure_aws
call :banner "AWS Configuration"

if "%AWS_PROFILE_ARG%"=="" (
    echo Available AWS profiles:
    aws configure list-profiles 2>nul
    echo.
    call :ask_input "AWS profile" "default" "AWS_PROFILE_ARG"
)
set "AWS_PROFILE=%AWS_PROFILE_ARG%"
call :info "Using profile: %AWS_PROFILE%"

REM Verify identity
for /f "tokens=*" %%a in ('aws sts get-caller-identity --query Account --output text 2^>nul') do set "ACCOUNT_ID=%%a"
if "%ACCOUNT_ID%"=="" (
    call :error "Failed to authenticate with profile '%AWS_PROFILE%'"
    exit /b 1
)
call :success "Account: %ACCOUNT_ID%"

if "%AWS_REGION_ARG%"=="" (
    call :ask_input "AWS region" "ap-northeast-2" "AWS_REGION_ARG"
)

set "AWS_DEFAULT_REGION=%AWS_REGION_ARG%"
set "AWS_REGION=%AWS_REGION_ARG%"
set "CDK_DEFAULT_REGION=%AWS_REGION_ARG%"
set "CDK_DEFAULT_ACCOUNT=%ACCOUNT_ID%"

REM AgentCore Runtime requires ARM64 containers
set "DOCKER_PLATFORM=arm64"

call :info "Region: %AWS_DEFAULT_REGION%"
call :info "CDK env: %CDK_DEFAULT_ACCOUNT% / %CDK_DEFAULT_REGION%"
call :info "Docker platform: %DOCKER_PLATFORM%"
echo.
goto :eof

REM #######################################################################
REM  Destroy mode
REM #######################################################################
:destroy_stacks
call :banner "Destroying All Stacks"
call :warn "This will destroy ALL deployed stacks in this project."
call :ask_yes_no "Are you sure?" "n" "CONFIRM_DESTROY"
if "%CONFIRM_DESTROY%"=="false" (
    call :info "Cancelled."
    exit /b 0
)

cd /d "%CDK_DIR%"
if exist "%SCRIPT_DIR%\venv\Scripts\activate.bat" call "%SCRIPT_DIR%\venv\Scripts\activate.bat"

cdk destroy --all --force
call :success "All stacks destroyed."
exit /b 0

REM #######################################################################
REM  Feature Selection
REM #######################################################################
:configure_features
call :banner "Feature Selection"

echo Choose which components to deploy:
echo.
echo 1. Knowledge Base — Bedrock KB with web crawler for general Q^&A
call :ask_yes_no "   Enable Knowledge Base?" "y" "ENABLE_KB"

echo.
echo 2. Embedding Pipeline — S3 document upload + Lambda + OpenSearch Serverless
echo    (Enables document upload in the UI)
call :ask_yes_no "   Enable Embedding Pipeline?" "n" "ENABLE_EP"

set "ENABLE_OS_MCP=false"
set "EMBEDDING_MODE=text"
goto :eof

:ask_embedding_options
echo.
echo    Embedding mode:
echo      T = Text only - Titan Embed V2, fast and cheap
echo      M = Multimodal - Claude Vision + Titan Embed V2, supports scanned PDFs
set /p "_emb_mode=   Choose embedding mode - T or M: "
if /i "%_emb_mode%"=="m" set "EMBEDDING_MODE=multimodal"
echo.
echo 3. OpenSearch MCP - RAG document search via Gateway
echo    Enables semantic search over uploaded documents
call :ask_yes_no "   Enable OpenSearch MCP?" "n" "ENABLE_OS_MCP"
goto :eof

:print_summary
echo.
echo Summary:
echo   Core: Orchestrator, Jira, GitHub, Text2SQL, Gateway, UI - always
if "%ENABLE_KB%"=="true" (echo   Knowledge Base:     ON) else (echo   Knowledge Base:     OFF)
if "%ENABLE_EP%"=="true" (echo   Embedding Pipeline: ON - %EMBEDDING_MODE%) else (echo   Embedding Pipeline: OFF)
if "%ENABLE_OS_MCP%"=="true" (echo   OpenSearch MCP:     ON) else (echo   OpenSearch MCP:     OFF)
echo.
goto :eof

REM #######################################################################
REM  Credentials
REM #######################################################################
:configure_credentials
call :banner "Service Credentials"

echo Enter credentials for external services (press Enter to skip).
echo.
call :ask_input "Jira Base URL" "" "JIRA_BASE_URL"
call :ask_input "Jira Email" "" "JIRA_EMAIL"
call :ask_input "Jira API Token" "" "JIRA_API_TOKEN"
echo.
call :ask_input "GitHub Token" "" "GITHUB_TOKEN"
call :ask_input "GitHub Username" "" "GITHUB_USERNAME"
echo.
call :ask_input "Cognito test username" "testuser" "COGNITO_USERNAME"
call :ask_input "Cognito test password" "MyPassword123!" "COGNITO_PASSWORD"
goto :eof

REM #######################################################################
REM  Generate .env
REM #######################################################################
:generate_env
call :banner "Generating .env"

(
echo # Generated by deploy.bat
echo.
echo # Jira Configuration
echo JIRA_BASE_URL=%JIRA_BASE_URL%
echo JIRA_EMAIL=%JIRA_EMAIL%
echo JIRA_API_TOKEN=%JIRA_API_TOKEN%
echo.
echo # GitHub Configuration
echo GITHUB_TOKEN=%GITHUB_TOKEN%
echo GITHUB_USERNAME=%GITHUB_USERNAME%
echo.
echo # Cognito Test User
echo COGNITO_TEST_USERNAME=%COGNITO_USERNAME%
echo COGNITO_TEST_PASSWORD=%COGNITO_PASSWORD%
echo.
echo # Feature Flags
echo ENABLE_KNOWLEDGE_BASE=%ENABLE_KB%
echo ENABLE_EMBEDDING_PIPELINE=%ENABLE_EP%
echo EMBEDDING_MODE=%EMBEDDING_MODE%
echo ENABLE_OPENSEARCH_MCP=%ENABLE_OS_MCP%
) > "%ENV_FILE%"

call :success "Generated %ENV_FILE%"
echo.
goto :eof

REM #######################################################################
REM  Setup Python venv
REM #######################################################################
:setup_python
call :banner "Python Environment"

if not exist "%SCRIPT_DIR%\venv\Scripts\python.exe" (
    call :info "Creating virtual environment with %PYTHON_CMD%..."
    if exist "%SCRIPT_DIR%\venv" rmdir /s /q "%SCRIPT_DIR%\venv"
    %PYTHON_CMD% -m venv "%SCRIPT_DIR%\venv"
)

call "%SCRIPT_DIR%\venv\Scripts\activate.bat"
call :info "Activated venv"

call :info "Installing CDK dependencies (this may take a few minutes)..."
cmd /c pip install --upgrade pip
cmd /c pip install -r "%CDK_DIR%\requirements.txt"
cmd /c pip install "aws-cdk.aws-bedrock-agentcore-alpha==2.231.0a0" 2>nul
call :success "Python dependencies installed"
echo.
goto :eof

REM #######################################################################
REM  Build UI
REM #######################################################################
:build_ui
call :banner "Building Chatbot UI"

cd /d "%UI_DIR%"

if not exist "node_modules" (
    call :info "Installing npm dependencies..."
    cmd /c pnpm install
)

call :info "Building production bundle..."
cmd /c pnpm build
call :success "UI built: %UI_DIR%\dist\"
echo.
goto :eof

REM #######################################################################
REM  CDK Deploy
REM #######################################################################
:deploy_cdk
call :banner "CDK Deployment"

cd /d "%CDK_DIR%"
call "%SCRIPT_DIR%\venv\Scripts\activate.bat"

echo [INFO] Account: %CDK_DEFAULT_ACCOUNT%  Region: %CDK_DEFAULT_REGION%  Platform: %DOCKER_PLATFORM%
echo.

call :info "Bootstrapping CDK..."
cmd /c cdk bootstrap "aws://%CDK_DEFAULT_ACCOUNT%/%CDK_DEFAULT_REGION%"
echo.

call :info "Deploying all stacks (this may take 15-30 minutes)..."
echo.
cmd /c cdk deploy --all --require-approval never
echo.

call :success "CDK deployment complete!"

REM Ensure Cognito test user password is set
call :info "Setting Cognito test user password..."
set "_cogscript=%TEMP%\_cog_setup.bat"
> "%_cogscript%" echo @echo off
>> "%_cogscript%" echo for /f "tokens=*" %%%%p in ('aws cognito-idp list-user-pools --max-results 20 --query "UserPools[?contains(Name,'orchestrator')].Id" --output text') do set "POOL_ID=%%%%p"
>> "%_cogscript%" echo if not "%%POOL_ID%%"=="" aws cognito-idp admin-set-user-password --user-pool-id %%POOL_ID%% --username %COGNITO_USERNAME% --password %COGNITO_PASSWORD% --permanent
cmd /c call "%_cogscript%"
call :success "Test user password configured"

goto :eof

REM #######################################################################
REM  Upload UI to S3
REM #######################################################################
:upload_ui
call :banner "Uploading UI to S3"

REM Use a temp script to avoid special character issues in for /f
set "_qscript=%TEMP%\_cfn_query.bat"

> "%_qscript%" echo @echo off
>> "%_qscript%" echo aws cloudformation describe-stacks --stack-name WorkshopChatbotUi --query "Stacks[0].Outputs[?contains(OutputKey,'SiteBucket')].OutputValue" --output text
for /f "tokens=*" %%b in ('call "%_qscript%" 2^>nul') do set "SITE_BUCKET=%%b"

if "%SITE_BUCKET%"=="" (
    call :warn "ChatbotUi stack not found, skipping UI upload"
    goto :eof
)
if "%SITE_BUCKET%"=="None" (
    call :warn "ChatbotUi stack not found, skipping UI upload"
    goto :eof
)

call :info "Syncing UI files to s3://%SITE_BUCKET%/"
aws s3 sync "%UI_DIR%\dist" "s3://%SITE_BUCKET%/" --exclude "config.json"

> "%_qscript%" echo @echo off
>> "%_qscript%" echo aws cloudformation describe-stacks --stack-name WorkshopChatbotUi --query "Stacks[0].Outputs[?contains(OutputKey,'DistributionId')].OutputValue" --output text
for /f "tokens=*" %%d in ('call "%_qscript%" 2^>nul') do set "DIST_ID=%%d"

if not "%DIST_ID%"=="" if not "%DIST_ID%"=="None" (
    call :info "Invalidating CloudFront cache..."
    aws cloudfront create-invalidation --distribution-id %DIST_ID% --paths "/*" >nul 2>&1
)

call :success "UI uploaded and cache invalidated"
echo.
goto :eof

REM #######################################################################
REM  Print Results
REM #######################################################################
:print_results
call :banner "Deployment Complete!"

> "%_qscript%" echo @echo off
>> "%_qscript%" echo aws cloudformation describe-stacks --stack-name WorkshopChatbotUi --query "Stacks[0].Outputs[?OutputKey=='CloudFrontUrl'].OutputValue" --output text
for /f "tokens=*" %%u in ('call "%_qscript%" 2^>nul') do set "CF_URL=%%u"

if not "%CF_URL%"=="" if not "%CF_URL%"=="None" (
    echo   UI URL: %CF_URL%
)
echo.
echo   Login: %COGNITO_USERNAME% / %COGNITO_PASSWORD%
echo.
echo   Features:
if "%ENABLE_KB%"=="true" (echo     Knowledge Base:     ON) else (echo     Knowledge Base:     OFF)
if "%ENABLE_EP%"=="true" (echo     Embedding Pipeline: ON) else (echo     Embedding Pipeline: OFF)
if "%ENABLE_OS_MCP%"=="true" (echo     OpenSearch MCP:     ON) else (echo     OpenSearch MCP:     OFF)
echo.
goto :eof

REM #######################################################################
REM  Main
REM #######################################################################
:main

call :banner "AgentCore Multi-Agent Workshop Deployer"

if "%DESTROY_MODE%"=="true" (
    call :configure_aws
    call :destroy_stacks
    goto :end
)

echo [STEP] 1-prerequisites
call :check_prerequisites
echo [STEP] 2-aws
call :configure_aws
echo [STEP] 3-features
call :configure_features
if "%ENABLE_EP%"=="true" call :ask_embedding_options
call :print_summary
echo [STEP] 4-credentials
call :configure_credentials
echo [STEP] 5-env
call :generate_env
echo [STEP] 6-python
call :setup_python
echo [STEP] 7-build_ui
call :build_ui
echo [STEP] 8-deploy_cdk
call :deploy_cdk
echo [STEP] 9-upload_ui
call :upload_ui
echo [STEP] 10-results
call :print_results

:end
endlocal
