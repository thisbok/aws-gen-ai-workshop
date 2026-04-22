#!/usr/bin/env bash
set -euo pipefail

#######################################################################
# AgentCore Multi-Agent Workshop — Interactive Deployment Script
#
# Usage:
#   ./deploy.sh                     # Interactive mode
#   ./deploy.sh --profile demo1     # Specify AWS profile
#   ./deploy.sh --region us-east-1  # Specify region
#   ./deploy.sh --destroy           # Tear down all stacks
#######################################################################

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
CDK_DIR="$SCRIPT_DIR/packages/cdk-infra-python"
UI_DIR="$SCRIPT_DIR/packages/chatbot-ui"
ENV_FILE="$CDK_DIR/.env"

# Colors
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
CYAN='\033[0;36m'
BOLD='\033[1m'
NC='\033[0m'

# Defaults
AWS_PROFILE_ARG=""
AWS_REGION_ARG=""
DESTROY_MODE=false

#######################################################################
# Parse CLI arguments
#######################################################################
while [[ $# -gt 0 ]]; do
    case "$1" in
        --profile)  AWS_PROFILE_ARG="$2"; shift 2 ;;
        --region)   AWS_REGION_ARG="$2"; shift 2 ;;
        --destroy)  DESTROY_MODE=true; shift ;;
        -h|--help)
            echo "Usage: ./deploy.sh [--profile AWS_PROFILE] [--region REGION] [--destroy]"
            exit 0 ;;
        *) echo "Unknown option: $1"; exit 1 ;;
    esac
done

#######################################################################
# Helper functions
#######################################################################
banner() {
    echo ""
    echo -e "${BLUE}${BOLD}========================================${NC}"
    echo -e "${BLUE}${BOLD}  $1${NC}"
    echo -e "${BLUE}${BOLD}========================================${NC}"
    echo ""
}

info()    { echo -e "${CYAN}[INFO]${NC} $1"; }
success() { echo -e "${GREEN}[OK]${NC} $1"; }
warn()    { echo -e "${YELLOW}[WARN]${NC} $1"; }
error()   { echo -e "${RED}[ERROR]${NC} $1"; }

ask_yes_no() {
    local prompt="$1"
    local default="${2:-n}"
    local yn
    if [[ "$default" == "y" ]]; then
        read -rp "$(echo -e "${BOLD}$prompt [Y/n]:${NC} ")" yn
        yn="${yn:-y}"
    else
        read -rp "$(echo -e "${BOLD}$prompt [y/N]:${NC} ")" yn
        yn="${yn:-n}"
    fi
    [[ "$yn" =~ ^[Yy] ]]
}

ask_input() {
    local prompt="$1"
    local default="$2"
    local value
    read -rp "$(echo -e "${BOLD}$prompt${NC} [${default}]: ")" value
    echo "${value:-$default}"
}

#######################################################################
# Prerequisites check
#######################################################################
check_prerequisites() {
    banner "Prerequisites Check"
    local missing=false

    for cmd in aws cdk node pnpm docker; do
        if command -v "$cmd" &>/dev/null; then
            success "$cmd: $(command -v "$cmd")"
        else
            error "$cmd: not found"
            missing=true
        fi
    done

    # Check Python 3.10+
    local python_cmd=""
    for candidate in python3.13 python3.12 python3.11 python3.10 python3; do
        if command -v "$candidate" &>/dev/null; then
            local ver
            ver=$("$candidate" -c "import sys; print(f'{sys.version_info.minor}')" 2>/dev/null || echo "0")
            if [[ "$ver" -ge 10 ]]; then
                python_cmd="$candidate"
                success "python: $candidate (3.$ver)"
                break
            fi
        fi
    done
    if [[ -z "$python_cmd" ]]; then
        # Try pyenv
        if command -v pyenv &>/dev/null; then
            local pyenv_ver
            pyenv_ver=$(pyenv versions --bare 2>/dev/null | grep -E "^3\.1[0-9]" | tail -1)
            if [[ -n "$pyenv_ver" ]]; then
                python_cmd="$(pyenv prefix "$pyenv_ver")/bin/python3"
                success "python: $python_cmd (pyenv $pyenv_ver)"
            fi
        fi
    fi
    if [[ -z "$python_cmd" ]]; then
        error "Python 3.10+ not found. Install via pyenv: pyenv install 3.13"
        missing=true
    fi
    PYTHON_CMD="$python_cmd"

    if $missing; then
        error "Missing prerequisites. Please install them and retry."
        exit 1
    fi

    # Check Docker running
    if ! docker info &>/dev/null; then
        error "Docker is not running. Please start Docker."
        exit 1
    fi
    success "Docker is running"
    echo ""
}

#######################################################################
# AWS Profile & Region
#######################################################################
configure_aws() {
    banner "AWS Configuration"

    if [[ -z "$AWS_PROFILE_ARG" ]]; then
        echo -e "Available AWS profiles:"
        aws configure list-profiles 2>/dev/null | head -20
        echo ""
        AWS_PROFILE_ARG=$(ask_input "AWS profile" "default")
    fi
    export AWS_PROFILE="$AWS_PROFILE_ARG"
    info "Using profile: $AWS_PROFILE"

    # Verify identity
    local identity
    identity=$(aws sts get-caller-identity 2>/dev/null) || {
        error "Failed to authenticate with profile '$AWS_PROFILE'"
        exit 1
    }
    ACCOUNT_ID=$(echo "$identity" | python3 -c "import sys,json; print(json.load(sys.stdin)['Account'])")
    success "Account: $ACCOUNT_ID"

    if [[ -z "$AWS_REGION_ARG" ]]; then
        AWS_REGION_ARG=$(ask_input "AWS region" "ap-northeast-2")
    fi

    # Set ALL region env vars to prevent CDK from using profile's default region
    export AWS_DEFAULT_REGION="$AWS_REGION_ARG"
    export AWS_REGION="$AWS_REGION_ARG"
    export CDK_DEFAULT_REGION="$AWS_REGION_ARG"
    export CDK_DEFAULT_ACCOUNT="$ACCOUNT_ID"

    # AgentCore Runtime requires ARM64 containers
    export DOCKER_PLATFORM="arm64"
    info "Docker platform: arm64 (AgentCore requirement)"

    info "Region: $AWS_DEFAULT_REGION"
    info "CDK env: $CDK_DEFAULT_ACCOUNT / $CDK_DEFAULT_REGION"
    echo ""
}

#######################################################################
# Destroy mode
#######################################################################
destroy_stacks() {
    banner "Destroying All Stacks"
    warn "This will destroy ALL deployed stacks in this project."
    if ! ask_yes_no "Are you sure?"; then
        info "Cancelled."
        exit 0
    fi

    cd "$CDK_DIR"
    if [[ -f "$SCRIPT_DIR/venv/bin/activate" ]]; then
        source "$SCRIPT_DIR/venv/bin/activate"
    fi

    cdk destroy --all --force
    success "All stacks destroyed."
    exit 0
}

#######################################################################
# Feature selection
#######################################################################
configure_features() {
    banner "Feature Selection"

    echo -e "${BOLD}Choose which components to deploy:${NC}"
    echo ""

    echo -e "${CYAN}1. Knowledge Base${NC} — Bedrock KB with web crawler for general Q&A"
    ENABLE_KB=false
    ask_yes_no "   Enable Knowledge Base?" "y" && ENABLE_KB=true

    echo ""
    echo -e "${CYAN}2. Embedding Pipeline${NC} — S3 document upload + Lambda + OpenSearch Serverless"
    echo "   (Enables document upload in the UI)"
    ENABLE_EP=false
    ask_yes_no "   Enable Embedding Pipeline?" "n" && ENABLE_EP=true

    ENABLE_OS_MCP=false
    EMBEDDING_MODE="text"
    if $ENABLE_EP; then
        echo ""
        echo -e "   ${BOLD}Embedding mode:${NC}"
        echo -e "     ${CYAN}T${NC} = Text only — Titan Embed V2 (fast, cheap)"
        echo -e "     ${CYAN}M${NC} = Multimodal — Claude Vision + Titan Embed V2 (supports scanned PDFs)"
        read -rp "$(echo -e "   ${BOLD}Choose embedding mode [T/m]:${NC} ")" _emb
        [[ "$_emb" =~ ^[Mm] ]] && EMBEDDING_MODE="multimodal"
        echo ""
        echo -e "${CYAN}3. OpenSearch MCP${NC} — RAG document search via Gateway"
        echo "   (Enables semantic search over uploaded documents)"
        ask_yes_no "   Enable OpenSearch MCP?" "n" && ENABLE_OS_MCP=true
    fi

    echo ""
    echo -e "${BOLD}Summary:${NC}"
    echo -e "  Core (Orchestrator, Jira, GitHub, Text2SQL, Gateway, UI): ${GREEN}always${NC}"
    $ENABLE_KB     && echo -e "  Knowledge Base:     ${GREEN}enabled${NC}" || echo -e "  Knowledge Base:     ${YELLOW}disabled${NC}"
    $ENABLE_EP     && echo -e "  Embedding Pipeline: ${GREEN}enabled${NC} [${EMBEDDING_MODE}]" || echo -e "  Embedding Pipeline: ${YELLOW}disabled${NC}"
    $ENABLE_OS_MCP && echo -e "  OpenSearch MCP:     ${GREEN}enabled${NC}" || echo -e "  OpenSearch MCP:     ${YELLOW}disabled${NC}"
    echo ""

    if ! ask_yes_no "Proceed with this configuration?" "y"; then
        info "Cancelled."
        exit 0
    fi
}

#######################################################################
# Credentials input
#######################################################################
configure_credentials() {
    banner "Service Credentials"

    echo -e "Enter credentials for external services (press Enter to skip)."
    echo ""

    JIRA_BASE_URL=$(ask_input "Jira Base URL" "")
    JIRA_EMAIL=$(ask_input "Jira Email" "")
    JIRA_API_TOKEN=$(ask_input "Jira API Token" "")
    echo ""
    GITHUB_TOKEN=$(ask_input "GitHub Token" "")
    GITHUB_USERNAME=$(ask_input "GitHub Username" "")
    echo ""
    COGNITO_USERNAME=$(ask_input "Cognito test username" "testuser")
    COGNITO_PASSWORD=$(ask_input "Cognito test password" "MyPassword123@")
}

#######################################################################
# Generate .env
#######################################################################
generate_env() {
    banner "Generating .env"

    cat > "$ENV_FILE" <<EOF
# Generated by deploy.sh on $(date -Iseconds)

# Jira Configuration
JIRA_BASE_URL=${JIRA_BASE_URL}
JIRA_EMAIL=${JIRA_EMAIL}
JIRA_API_TOKEN=${JIRA_API_TOKEN}

# GitHub Configuration
GITHUB_TOKEN=${GITHUB_TOKEN}
GITHUB_USERNAME=${GITHUB_USERNAME}

# Cognito Test User
COGNITO_TEST_USERNAME=${COGNITO_USERNAME}
COGNITO_TEST_PASSWORD=${COGNITO_PASSWORD}

# Feature Flags
ENABLE_KNOWLEDGE_BASE=${ENABLE_KB}
ENABLE_EMBEDDING_PIPELINE=${ENABLE_EP}
EMBEDDING_MODE=${EMBEDDING_MODE}
ENABLE_OPENSEARCH_MCP=${ENABLE_OS_MCP}
EOF

    success "Generated $ENV_FILE"
    echo ""
}

#######################################################################
# Setup Python venv & dependencies
#######################################################################
setup_python() {
    banner "Python Environment"

    if [[ ! -d "$SCRIPT_DIR/venv" ]] || ! "$SCRIPT_DIR/venv/bin/python3" -c "import sys; assert sys.version_info >= (3,10)" 2>/dev/null; then
        info "Creating virtual environment with $PYTHON_CMD..."
        rm -rf "$SCRIPT_DIR/venv"
        "$PYTHON_CMD" -m venv "$SCRIPT_DIR/venv"
    fi

    source "$SCRIPT_DIR/venv/bin/activate"
    info "Activated venv: $(python3 --version)"

    info "Installing CDK dependencies..."
    pip install --quiet --upgrade pip
    pip install --quiet -r "$CDK_DIR/requirements.txt"
    pip install --quiet "aws-cdk.aws-bedrock-agentcore-alpha==2.231.0a0" 2>/dev/null || true
    success "Python dependencies installed"
    echo ""
}

#######################################################################
# Build UI
#######################################################################
build_ui() {
    banner "Building Chatbot UI"

    cd "$UI_DIR"

    if [[ ! -d "node_modules" ]]; then
        info "Installing npm dependencies..."
        pnpm install --frozen-lockfile 2>/dev/null || pnpm install
    fi

    info "Building production bundle..."
    pnpm build
    success "UI built: $UI_DIR/dist/"
    echo ""
}

#######################################################################
# CDK Bootstrap & Deploy
#######################################################################
deploy_cdk() {
    banner "CDK Deployment"

    cd "$CDK_DIR"
    source "$SCRIPT_DIR/venv/bin/activate"

    # Bootstrap with explicit account/region
    info "Bootstrapping CDK (if needed)..."
    cdk bootstrap "aws://$CDK_DEFAULT_ACCOUNT/$CDK_DEFAULT_REGION" 2>/dev/null || true

    # List stacks
    echo ""
    info "Stacks to deploy:"
    cdk list 2>/dev/null | while read -r stack; do
        echo -e "  ${GREEN}+${NC} $stack"
    done
    echo ""

    if ! ask_yes_no "Deploy all stacks now?" "y"; then
        info "Skipped. You can deploy manually with: cd $CDK_DIR && cdk deploy --all"
        return
    fi

    info "Deploying all stacks (this may take 15-30 minutes)..."
    echo ""
    cdk deploy --all --require-approval never

    echo ""
    success "CDK deployment complete!"

    # Ensure Cognito test user password is set
    info "Setting Cognito test user password..."
    local pool_id
    pool_id=$(aws cognito-idp list-user-pools --max-results 20 \
        --query "UserPools[?contains(Name,'orchestrator')].Id" --output text 2>/dev/null)
    if [[ -n "$pool_id" ]]; then
        aws cognito-idp admin-set-user-password \
            --user-pool-id "$pool_id" \
            --username "$COGNITO_USERNAME" \
            --password "$COGNITO_PASSWORD" \
            --permanent 2>/dev/null
        success "Test user password configured"
    fi
}

#######################################################################
# Upload UI to S3 (ensures UI files are always deployed)
#######################################################################
upload_ui() {
    banner "Uploading UI to S3"

    local site_bucket
    site_bucket=$(aws cloudformation describe-stacks \
        --stack-name WorkshopChatbotUi \
        --query "Stacks[0].Outputs[?contains(OutputKey,'SiteBucket')].OutputValue" \
        --output text 2>/dev/null || echo "")

    if [[ -z "$site_bucket" || "$site_bucket" == "None" ]]; then
        warn "ChatbotUi stack not found, skipping UI upload"
        return
    fi

    info "Syncing UI files to s3://$site_bucket/"
    aws s3 sync "$UI_DIR/dist/" "s3://$site_bucket/" --exclude "config.json"

    # Invalidate CloudFront cache
    local dist_id
    dist_id=$(aws cloudformation describe-stacks \
        --stack-name WorkshopChatbotUi \
        --query "Stacks[0].Outputs[?contains(OutputKey,'DistributionId')].OutputValue" \
        --output text 2>/dev/null || echo "")

    if [[ -n "$dist_id" && "$dist_id" != "None" ]]; then
        info "Invalidating CloudFront cache..."
        aws cloudfront create-invalidation --distribution-id "$dist_id" --paths "/*" --query "Invalidation.Id" --output text 2>/dev/null
    fi

    success "UI uploaded and cache invalidated"
    echo ""
}

#######################################################################
# Print results
#######################################################################
print_results() {
    banner "Deployment Complete!"

    local cf_url
    cf_url=$(aws cloudformation describe-stacks \
        --stack-name WorkshopChatbotUi \
        --query "Stacks[0].Outputs[?OutputKey=='CloudFrontUrl'].OutputValue" \
        --output text 2>/dev/null || echo "")

    if [[ -n "$cf_url" && "$cf_url" != "None" ]]; then
        echo -e "  ${GREEN}UI URL:${NC} ${BOLD}$cf_url${NC}"
    fi

    echo ""
    echo -e "  ${BOLD}Login:${NC} ${COGNITO_USERNAME} / ${COGNITO_PASSWORD}"
    echo ""
    echo -e "  ${BOLD}Features:${NC}"
    $ENABLE_KB     && echo -e "    Knowledge Base:     ${GREEN}ON${NC}" || echo -e "    Knowledge Base:     ${YELLOW}OFF${NC}"
    $ENABLE_EP     && echo -e "    Embedding Pipeline: ${GREEN}ON${NC}" || echo -e "    Embedding Pipeline: ${YELLOW}OFF${NC}"
    $ENABLE_OS_MCP && echo -e "    OpenSearch MCP:     ${GREEN}ON${NC}" || echo -e "    OpenSearch MCP:     ${YELLOW}OFF${NC}"
    echo ""
}

#######################################################################
# Main
#######################################################################
main() {
    banner "AgentCore Multi-Agent Workshop Deployer"

    if $DESTROY_MODE; then
        configure_aws
        destroy_stacks
    fi

    check_prerequisites
    configure_aws
    configure_features
    configure_credentials
    generate_env
    setup_python
    build_ui
    deploy_cdk
    upload_ui
    print_results
}

main
