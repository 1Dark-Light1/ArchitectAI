# ArchitectAI

**AI-powered system for selecting software technologies and designing software architectures.**

ArchitectAI is a system that helps developers transform an initial software project description into a structured technical proposal. It uses a Large Language Model (LLM) to analyze project requirements, recommend suitable technologies, design the software architecture, and prepare supporting technical documentation.

The system is designed to work with both simple project descriptions and more detailed specifications.

## Key Features

- **Project Analysis** — identifies project goals, requirements, constraints, assumptions, and missing information.
- **Technology Selection** — recommends technologies and explains their suitability for the project.
- **Architecture Design** — proposes a software architecture and describes its main components and interactions.
- **Database Design** — identifies entities, relationships, fields, constraints, and indexes.
- **API Design** — defines the structure and responsibilities of the application's API.
- **Security Analysis** — identifies potential security risks and proposes mitigation strategies.
- **Development Planning** — organizes implementation into development phases and tasks.
- **Structured LLM Workflow** — executes each stage through separate analysis, generation, and validation substages.
- **Context Management** — transfers relevant information between stages without repeatedly sending the entire conversation history.
- **Adaptive Token Management** — handles model context limits, incomplete responses, and generation retries.

## Workflow

ArchitectAI uses a sequential workflow consisting of seven main stages. Each stage contains three substages:

1. **Analysis** — examines the available project information and previous results.
2. **Generation** — produces the requested technical output.
3. **Validation** — checks the generated result for completeness, consistency, and alignment with requirements.

This results in 21 substages across the complete workflow.

### Workflow Stages

| Stage | Description |
|---|---|
| 1. Project Analysis | Analyzes the project description and identifies requirements, constraints, assumptions, and missing information. |
| 2. Technology Selection | Selects appropriate programming languages, frameworks, databases, and supporting tools. |
| 3. Architecture Design | Defines the architecture style, components, responsibilities, and communication between components. |
| 4. Database Design | Defines the database structure, entities, relationships, and integrity constraints. |
| 5. API Design | Describes API resources, endpoints, operations, and communication rules. |
| 6. Security Analysis | Identifies security risks and recommends appropriate protection mechanisms. |
| 7. Development Planning | Organizes the implementation process into phases and tasks. |

A stage is accepted only after its validation step passes. The results of completed stages are stored and used as context for dependent stages.

## Technology Stack

### Backend

- Python
- Pydantic
- OpenAI Python SDK
- python-dotenv

### AI Integration

ArchitectAI uses a cloud-based Large Language Model through an API instead of requiring a locally hosted model.

The model and API endpoint are configurable through environment variables. The integration uses a provider-neutral interface with an OpenAI-compatible API adapter.

### Data Validation and Workflow

- Pydantic models for structured data validation.
- A workflow engine responsible for stage execution and dependencies.
- Context management for passing relevant information between stages.
- Adaptive token budget management for handling model limitations.

## Installation

### 1. Clone the repository

```bash
git clone https://github.com/1Dark-Light1/ArchitectAI.git
cd ArchitectAI
```

### 2. Create a virtual environment

```bash
python -m venv .venv
```

Activate it:

**Windows (PowerShell):**

```powershell
.venv\Scripts\Activate.ps1
```

**Windows (Git Bash):**

```bash
source .venv/Scripts/activate
```

**Linux / macOS:**

```bash
source .venv/bin/activate
```

### 3. Install dependencies

```bash
pip install -r requirements.txt
```

### 4. Configure environment variables

Create a `.env` file in the project root directory:

```env
OPENAI_API_KEY=your_api_key
OPENAI_BASE_URL=https://api.openai.com/v1
LLM_MODEL=gpt-6-luna
```

Replace the example API key with your own valid key.

The model and API endpoint can be changed through environment variables without modifying the workflow implementation.

**Important:** Never commit your `.env` file or expose your API key publicly.

## Running the Application

Run the workflow from the project root directory:

```bash
python -m backend.project_workflow_v2
```

The application will request a project description and execute the workflow.

Example input:

```text
I want to build an e-commerce web application
for selling clothes.

The application should support user registration,
product browsing, shopping carts, online payments,
and order management.
```

ArchitectAI processes the description through all seven stages and generates a structured workflow report containing the results.

## Running Tests

Run the backend tests using pytest:

```bash
pytest backend/
```

## Token Management

ArchitectAI includes adaptive token budget management to handle different model and provider limitations.

The system:

- Maintains separate input and output budgets for workflow substages.
- Accounts for the configured model context window and provider limits.
- Detects incomplete model responses.
- Can retry incomplete generation requests with an increased output budget.
- Uses context reduction strategies when a prompt exceeds the available input budget.
- Records estimated and API-reported token usage separately.

For detailed configuration and implementation information, see [ADAPTIVE_BUDGETS.md](backend/ADAPTIVE_BUDGETS.md).

## Project Goal

ArchitectAI aims to simplify the early stages of software development by providing structured technical recommendations based on project requirements.

Instead of manually researching technologies and designing an architecture from scratch, developers can use the system to obtain an initial technical proposal that can be reviewed and refined before implementation.

---

**Author:** [1Dark-Light1 / Artem Knysh](https://github.com/1Dark-Light1)