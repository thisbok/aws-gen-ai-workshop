# AnyCompany Inc. - AgentCore Chat UI

A professional web interface for the AgentCore Multi-Agent Workshop orchestrator agent. This application provides an intuitive chat interface to interact with an AI agent that intelligently routes queries to Jira, GitHub, and Knowledge Base services.

## Features

- 🏢 **Professional Branding** - AnyCompany Inc. branded interface with gradient design
- 🤖 **AI-Powered Orchestration** - Intelligent routing to Jira, GitHub, and Knowledge Base
- 🔐 **AWS Cognito Authentication** - Secure authentication with automatic token management
- 💬 **Real-time Chat** - Beautiful chat interface with message history
- 🎨 **Modern UI** - Built with React, TypeScript, Tailwind CSS, and shadcn/ui
- ⚡ **Fast Development** - Vite for lightning-fast builds and hot reload

## Prerequisites

- Node.js 18+ or 20+
- npm or pnpm
- AWS Account with deployed orchestrator agent
- AWS credentials configured locally

## Quick Start

### 1. Install Dependencies

```bash
npm install
```

### 2. Configure AWS Settings

The application uses a `config.json` file for AWS configuration. This file is automatically loaded on startup.

**Location:** `public/config.json`

**Current Configuration:**
```json
{
  "region": "<your-aws-region>",
  "agentArn": "<your-agent-arn>",
  "cognitoSecret": "orchestrator_agent/cognito/credentials",
  "cognito": {
    "userPoolId": "<your-user-pool-Id>",
    "clientId": "<your-client-id>"
  }
}
```

### 3. Start Development Server

```bash
npm run dev
```

The application will start at **http://localhost:5173**

### 4. Test the Application

1. **Open Browser** - Navigate to http://localhost:5173
2. **Chat Interface Loads** - You'll see the AnyCompany Inc. branded interface
3. **Try Example Queries** - Click on the suggested queries or type your own:

#### Jira Queries
```
Show me open issues in project DEMO
What's the status of sprint 5?
Create a new task for user authentication
```

#### GitHub Queries
```
Get statistics for the workshop repository
Show me recent commits
What pull requests are open?
```

#### Knowledge Base Queries
```
What is Amazon Bedrock AgentCore?
How do I set up MCP servers?
Explain the workshop architecture
```

## Configuration Details

### AWS Region
- **Current:** `us-west-2`
- **Update:** Change `region` in `public/config.json`

### Agent ARN
- **Current:** `arn:aws:bedrock-agentcore:us-west-2:590183947895:runtime/orchestrator_agent-kzDrzeG6ZQ`
- **How to Get:** Run `aws cloudformation describe-stacks --stack-name AgentCoreWorkshopOrchestratorAgent --region us-west-2 --query 'Stacks[0].Outputs[?OutputKey==`RuntimeArn`].OutputValue' --output text`
- **Update:** Change `agentArn` in `public/config.json`

### Cognito Credentials
- **Secret Name:** `orchestrator_agent/cognito/credentials`
- **How to Get:** Run `aws secretsmanager get-secret-value --secret-id orchestrator_agent/cognito/credentials --region us-west-2 --query SecretString --output text`
- **Update:** Change `cognito` object in `public/config.json`

## Project Structure

```
packages/chatbot-ui/
├── public/
│   └── config.json              # AWS configuration (IMPORTANT!)
├── src/
│   ├── components/
│   │   ├── ui/                  # shadcn/ui components
│   │   └── chat/                # Chat-specific components
│   ├── pages/
│   │   ├── chat.tsx             # Main chat interface
│   │   ├── config.tsx           # Configuration page (unused)
│   │   └── ...
│   ├── store/
│   │   └── app-store.ts         # Zustand state management
│   ├── App.tsx                  # Main app component
│   └── main.tsx                 # Entry point
├── package.json
└── README.md
```

## How It Works

### 1. Configuration Loading
On startup, the app fetches `public/config.json` and loads AWS settings into the Zustand store.

### 2. Authentication Flow
```
User sends message → Fetch Cognito credentials from config
                  → Authenticate with Cognito
                  → Get AccessToken
                  → Call Bedrock AgentCore with Bearer token
```

### 3. Message Flow
```
User Input → Cognito Auth → Bedrock AgentCore Runtime
                                    ↓
                            Orchestrator Agent
                                    ↓
                        ┌───────────┼───────────┐
                        ↓           ↓           ↓
                    Jira MCP    GitHub MCP    KB
                        ↓           ↓           ↓
                        └───────────┴───────────┘
                                    ↓
                            Response to UI
```

## Development Commands

```bash
# Start development server
npm run dev

# Build for production
npm run build

# Preview production build
npm run preview

# Lint code
npm run lint

# Type check
npm run type-check
```

## Troubleshooting

### Issue: 403 Forbidden Error
**Cause:** Cognito authentication failed or token expired
**Solution:** 
1. Verify Cognito credentials in `public/config.json`
2. Check that the user exists in the Cognito User Pool
3. Ensure the password is correct

### Issue: 404 Not Found Error
**Cause:** Incorrect agent ARN or region
**Solution:**
1. Verify agent ARN in `public/config.json`
2. Check that the orchestrator agent is deployed
3. Ensure the region matches your deployment

### Issue: Service is busy / 503 Error
**Cause:** Bedrock throttling - too many concurrent requests
**Solution:**
1. Wait 30-60 seconds between requests
2. Request quota increase in AWS Service Quotas → Bedrock
3. Avoid rapid-fire testing

### Issue: Configuration not loading
**Cause:** `config.json` file missing or malformed
**Solution:**
1. Ensure `public/config.json` exists
2. Validate JSON syntax
3. Check browser console for errors

## Testing Checklist

- [ ] Install dependencies (`npm install`)
- [ ] Verify `public/config.json` exists with correct values
- [ ] Start dev server (`npm run dev`)
- [ ] Open http://localhost:5173
- [ ] See AnyCompany Inc. branded interface
- [ ] Try a Jira query (e.g., "Show me open issues")
- [ ] Try a GitHub query (e.g., "Get repository statistics")
- [ ] Try a Knowledge Base query (e.g., "What is AgentCore?")
- [ ] Verify responses appear in chat
- [ ] Check browser console for errors
- [ ] Test "Clear Chat" button
- [ ] Verify session ID displays in header

## Production Deployment

### Build for Production
```bash
npm run build
```

This creates an optimized build in the `dist/` directory.

### Deploy to AWS Amplify Hosting
```bash
# Install Amplify CLI
npm install -g @aws-amplify/cli

# Initialize Amplify
amplify init

# Add hosting
amplify add hosting

# Publish
amplify publish
```

### Deploy to S3 + CloudFront
```bash
# Build
npm run build

# Upload to S3
aws s3 sync dist/ s3://your-bucket-name --delete

# Invalidate CloudFront cache
aws cloudfront create-invalidation --distribution-id YOUR_DIST_ID --paths "/*"
```

## Technology Stack

- **React** 18.3.1 - UI library
- **TypeScript** 5.7.2 - Type safety
- **Vite** 6.1.0 - Build tool
- **Tailwind CSS** 3 - Styling
- **shadcn/ui** - Component library
- **Zustand** 5.0.3 - State management
- **AWS Amplify** 6.14.2 - AWS integration

## Support

For issues or questions:
- Check the troubleshooting section above
- Review CloudWatch logs for the orchestrator agent
- Verify all AWS resources are deployed correctly

## License

Part of the AgentCore Multi-Agent Workshop project.
