# PNPM Monorepo - Developer Guide

## Getting Started

### Pre-requisites

1. Install Node.js (v20.18.1 or later), preferably using [nvm](https://github.com/nvm-sh/nvm?tab=readme-ov-file#installing-and-updating)
2. [Install pnpm](https://pnpm.io/installation) (v9.15.0 or later):
   ```bash
   npm install -g pnpm@10-latest
   ```
3. [Install uv](https://docs.astral.sh/uv/getting-started/installation/)
4. Install Python (v3.12 or later), preferably using [uv](https://docs.astral.sh/uv/guides/install-python/)

### Setting up a new repository from this template

1. Create a new repository for your project in GitLab

2. Clone the template

   ```bash
   git clone git@ssh.gitlab.aws.dev:samcaso/pnpm-monorepo-template.git new-project-name
   cd new-project-name
   ```

3. Remove git history and Initialize new repository

   ```bash
   rm -rf .git
   git init
   ```

4. Install dependencies:

   ```bash
   pnpm install
   ```

5. Enable git hooks:

   ```bash
   pnpm prepare
   ```

6. Create your LICENSE file

   ```bash
   # Make sure you update license-config.json with the appropriate license type
   pnpm license:init
   ```

7. Setup new repository as remote and push initial commit

   ```bash
   git remote add origin <new-project-repo-url>
   git add .
   git commit --no-verify -m "Initial commit"
   git push -u origin main
   ```

**Start developing!**

The tools will automatically:

- Format and Lint your code (JS/TS/Python/Jupyter Notebooks) when committing to your repo
- Validate your commit messages following [conventional commits](https://www.conventionalcommits.org/en/v1.0.0/)

> You can also (optionally) configure your IDE to format and lint your files on save. For example, by using the [Prettier](https://marketplace.visualstudio.com/items?itemName=esbenp.prettier-vscode) and/or [Ruff](https://marketplace.visualstudio.com/items?itemName=charliermarsh.ruff) vscode extensions

**Package repository to deliver to external parties**

- When you're ready to share this code with external parties, you can run `pnpm package:add-license-headers` to add/update license headers to all your code files

## Creating Applications in the Monorepo

### Application Templates

Our monorepo supports multiple types of applications in the `packages` directory. Below are examples for creating common application types.

Start by creating a `packages` directory:

```bash
mkdir packages
```

#### CDK Applications

> You must install the AWS CDK CLI as mentioned in the [Getting Started Guide](https://docs.aws.amazon.com/cdk/v2/guide/getting_started.html)

##### 1. AWS CDK TypeScript Application

```bash
cd packages
mkdir cdk-infra && cd cdk-infra
npx cdk init app --language typescript
rm package-lock.json
# removing package-lock.json as dependencies will be managed by PNPM
```

##### 2. AWS CDK Python Application

```bash
cd packages
mkdir cdk-infra-python && cd cdk-infra-python
npx cdk init app --language python
```

Then create a package.json file to enable integration with the monorepo:

```bash
{
  "name": "cdk-infra-python",
  "version": "0.1.0",
  "scripts": {
    "cdk": "cdk"
  },
  "devDependencies": {
    "@types/jest": "^29.5.14",
    "@types/node": "22.7.9",
    "jest": "^29.7.0",
    "ts-jest": "^29.2.5",
    "aws-cdk": "2.1023.0",
    "ts-node": "^10.9.2",
    "typescript": "~5.6.3"
  },
  "dependencies": {
    "aws-cdk-lib": "2.206.0",
    "constructs": "^10.0.0"
  }
}
```

#### ReactJS Applications

##### 3. React + Vite Typescript Web Application

```bash
cd packages
pnpm create vite reactjs-ts-ui --template react-ts
cd reactjs-ts-ui
pnpm install
```

##### 4. React + Vite Javascript Web Application

```bash
cd packages
pnpm create vite reactjs-ui --template react
cd reactjs-ui
pnpm install
```

#### Adding NPM scripts to root `package.json`

Once you have created one or more applications, you can then update the root `package.json` scripts section to use the scripts you declare in your packages.

- To add the cdk cli as a script, add this line to the scripts section:

  For cdk typescript based application

  ```text
  "cdk": "pnpm --filter cdk-infra cdk"
  ```

  For cdk python based application

  ```text
  "cdk": "pnpm --filter cdk-infra-python cdk"
  ```

  Then you can run `pnpm cdk` to execute AWS CDK CLI commands on your application from the root directory.

- To add vite cli as a script, add this line to the scripts section:

  For React + Vite Typescript application

  ```text
  "vite:dev": "pnpm --filter reactjs-ts-ui dev",
  "vite:build": "pnpm --filter reactjs-ts-ui build"
  ```

  For React + Vite Javascript application

  ```text
  "vite:dev": "pnpm --filter reactjs-ui dev",
  "vite:build": "pnpm --filter reactjs-ui build"
  ```

  Then you can run `pnpm vite:dev` to run your application in development mode from the root directory. Or you can run `pnpm vite:build` to build your application.

## Project Tools & Conventions

This project uses several tools to ensure code quality, consistency, and maintainability across the monorepo. Here's what you need to know:

### Javascript/Typescript Package Management

We use **pnpm** with workspaces for efficient package management in our monorepo structure.

```bash
# Install dependencies across all packages
pnpm install

# Add a dependency to a specific package
pnpm --filter package-name add dependency-name

# Run a script in a specific package
pnpm --filter package-name run script-name
```

### Code Formatting

We maintain consistent code style using two formatters:

- **Prettier** for JavaScript/TypeScript and other web files

```bash
# Format Javascript/Typescript files (js,mjs,jsx,ts,tsx,json,css,scss,md)
pnpm format:js

# Check formatting without making changes
pnpm format:js:check
```

- **Ruff** for Python files

> Make sure you have uv installed.

```bash
# Format Python files (py, pyi)
pnpm format:py

# Check formatting without making changes
pnpm format:py:check
```

- Format all files at once

```bash
pnpm format
```

### Code Linting

We use dedicated linters to catch code quality issues and enforce best practices:

- **ESLint** for JavaScript/TypeScript files

```bash
# Lint Javascript/Typescript files and auto-fix issues
pnpm lint:js

# Check linting without making changes
pnpm lint:js:check
```

- **Ruff** for Python files (also handles linting in addition to formatting)

```bash
# Lint Python files and auto-fix issues
pnpm lint:py

# Check linting without making changes
pnpm lint:py:check
```

- Lint all files (runs both JavaScript/TypeScript and Python linting)

```bash
pnpm lint
```

### License Management

Our custom license-tools package automatically manages the generation of LICENSE and NOTICE files, as well as the insertion of license headers across the codebase.

The repository can be configured to support three types of licenses, and we prefer to use ASL as the default one:

- Amazon Software License (ASL)
- MIT License (MIT)
- Apache License 2.0 (APACHE2)

To manage the license used in this repository, update the license configuration file (`license-config.json`):

```json
{
  "licenseType": "ASL",
  "organization": "Amazon.com and its affiliates",
  "year": "2025",
  "additionalNotice": "Optional additional notice, only used if selecting the Apache License 2.0",
  "rootDir": "."
}
```

```bash
# Generate/update LICENSE file (and NOTICE file if using APACHE2 license)
pnpm license:init

# Add/update license headers across all source files (run when ready to share externally)
pnpm package:add-license-headers
```

### Git Workflow Tools

#### Pre-commit Hooks (Husky)

We use Husky to enforce quality checks before commits. The pre-commit hook automatically runs:

1. **License File Management**: Generates/updates LICENSE file (and NOTICE file if using APACHE2 license) in the root directory
2. **Code Formatting and Linting via lint-staged**:
   - **JavaScript/TypeScript files** (`.js`, `.mjs`, `.jsx`, `.ts`, `.tsx`, `.json`, `.css`, `.scss`, `.md`):
     - Formatted with Prettier
     - Linted and auto-fixed with ESLint
   - **Python files** (`.py`, `.pyi`, `.ipynb`):
     - Formatted with Ruff
     - Linted and auto-fixed with Ruff

The commit message hook validates that your commit messages follow the conventional commits format.

These checks run automatically when you commit changes, ensuring consistent code quality across the repository.

> **Note**: License headers are NOT automatically added to source files during commits. Use `pnpm package:add-license-headers` when you're ready to share code with external parties.

#### Commit Messages (Commitlint)

We follow the Conventional Commits specification. Commit messages must follow this format:
`type(optional-scope): description`

##### Examples

- feat(auth): add login functionality
- fix(api): correct response handling
- docs: update README

##### Valid types

- feat: New feature
- fix: Bug fix
- docs: Documentation changes
- style: Formatting changes
- refactor: Code restructuring
- perf: Performance improvements
- test: Adding/updating tests
- build: Build system changes
- ci: CI configuration changes
- chore: Maintenance tasks

#### Interactive Commit Tool (Commitizen)

To help write conventional commits, use our interactive commit tool:

```bash
# Instead of git commit, use:
pnpm commit
```

This will guide you through creating a properly formatted commit message.

### VS Code Integration

For the best development experience in VS Code, install these extensions:

- `esbenp.prettier-vscode` for Prettier code formatting for JS/TS
- `charliermarsh.ruff` for Ruff code formatting and linting for Python
- `dbaeumer.vscode-eslint` for ESLint code linting for JS/TS

Recommended settings (settings.json):

```json
{
  "editor.formatOnSave": true,
  "editor.defaultFormatter": "esbenp.prettier-vscode",
  "editor.codeActionsOnSave": {
    "source.fixAll.eslint": "explicit"
  },
  "[python]": {
    "editor.defaultFormatter": "charliermarsh.ruff",
    "editor.formatOnSave": true
  },
  "[typescript]": {
    "editor.defaultFormatter": "esbenp.prettier-vscode"
  },
  "[javascript]": {
    "editor.defaultFormatter": "esbenp.prettier-vscode"
  },
  "eslint.workingDirectories": ["./"]
}
```

### Jetbrains IntelliJ IDEA Integration

TBD

### Common Issues and Solutions

#### Commit Rejected?

- Ensure your code is properly formatted: `pnpm format`
- Check your commit message follows the conventional format
- Use `pnpm commit` for guided commits

#### Formatting Not Working?

- Check your editor settings
- Run formatters manually: pnpm format
- Ensure all dependencies are installed

#### License Headers Missing?

- Run `pnpm run license:init`

### Repository Structure

This repository follows a monorepo structure using PNPM workspaces. Here's a map of the key files and directories:

```
.
├── .husky/                 # Git hooks configuration directory
├── packages/               # All software projects within the monorepo (CDK Application, ReactJS UI, etc.)
├── tools/                  # Internal tooling and utilities
│   ├── license-tools/      # License management tools
├── .prettierrc             # Prettier code formatting configuration
├── commitlint.config.mjs    # Commit message linting rules
├── eslint.config.js         # ESLint configuration for JavaScript/TypeScript linting
├── license-config.json      # License configuration for headers
├── package.json            # Root package configuration and scripts
├── ruff.toml               # Ruff code formatter and linter configuration
├── tsconfig.json            # TypeScript configuration with project references
├── pnpm-lock.yaml          # PNPM lock file
├── pnpm-workspace.yaml     # PNPM workspace configuration
├── LICENSE                 # Repository license file
└── README.md               # Repo README file
```

#### Key Components:

- **Root Configuration**

  - `package.json`: Defines project-wide scripts, development dependencies, and tooling configuration
  - `pnpm-workspace.yaml`: Configures the PNPM workspace and package locations
  - `commitlint.config.mjs`: Rules for standardized commit messages
  - `license-config.json`: Configuration for license headers in source files

- **Tools Directory**

  - `license-tools/`: TypeScript-based tools for managing license headers and files
  - `python-venv-tool/`: Scripts for Python virtual environment setup and management

- **Development Setup**
  - `.husky/`: Contains Git hooks for maintaining code quality and standards
  - Various configuration files for formatting, linting, and development tools

### NPM Scripts Glossary

This document describes all the available scripts in the root `package.json` file and their purposes.

#### Formatting Scripts

- `format`: Runs both JavaScript and Python formatters
  - `format:js`: Formats JavaScript, TypeScript, JSON, CSS, SCSS and Markdown files using Prettier
  - `format:py`: Formats Python files using Ruff
- `format:js:check`: Checks formatting of JavaScript files without modifying them
- `format:py:check`: Checks formatting of Python files without modifying them

#### Linting Scripts

- `lint`: Runs both JavaScript/TypeScript and Python linting (default linter)
- `lint:js`: Lints JavaScript/TypeScript files with ESLint and auto-fixes issues
- `lint:js:check`: Checks JavaScript/TypeScript files with ESLint without making changes
- `lint:py`: Lints Python files with Ruff and auto-fixes issues
- `lint:py:check`: Checks Python files with Ruff without making changes

#### License Management

- `license:init`: Generates/updates LICENSE file (and NOTICE file if using APACHE2 license) using the license configuration
- `package:add-license-headers`: Adds/updates license headers across all source files

#### Git Hooks and Commit Tools

- `prepare`: Sets up Husky git hooks
- `commit`: Runs Commitizen for standardized commit messages
- `pre-commit`: Runs pre-commit hooks including license file generation and lint-staged
- `commit-msg`: Validates commit messages using commitlint

> These scripts are designed to maintain code quality, consistent formatting, and proper licensing across the monorepo.

### Further Reading

- [PNPM Workspaces](https://pnpm.io/workspaces)
- [Conventional Commits](https://www.conventionalcommits.org/en/v1.0.0/)
- [Prettier](https://prettier.io/docs/en/)
- [ESLint](https://eslint.org/docs/latest/)
- [Ruff](https://docs.astral.sh/ruff/)
- [Husky](https://typicode.github.io/husky/)
- [CommitLint](https://commitlint.js.org/), and its [rules](https://commitlint.js.org/reference/rules.html#type-empty)
- [Lint-staged](https://github.com/lint-staged/lint-staged)
