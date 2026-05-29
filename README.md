# AI Health Coach — Multi-Agent System

A production-grade **multi-agent AI assistant** built with [LangGraph](https://github.com/langchain-ai/langgraph), [FastAPI](https://fastapi.tiangolo.com/), and **RAG** (Retrieval-Augmented Generation). It orchestrates multiple specialized agents — coaching, check-in tracking, reminder dispatch, and SMS authentication — to deliver a personalized health management experience.

> **This is NOT a chatbot wrapper.** It is a modular AI engineering system demonstrating agent orchestration, tool calling, RAG pipelines, async service architecture, and multi-platform frontend delivery.

---

## System Architecture

```mermaid
%%{init: {'theme': 'neutral'}}%%
graph TB
    subgraph Client["Client Layer"]
        H5["H5 (uni-app)"]
        MP["WeChat / Alipay Mini Program"]
    end

    subgraph Gateway["API Gateway (FastAPI)"]
        R_Chat["/api/chat"]
        R_Checkin["/api/checkin"]
        R_Profile["/api/profile"]
        R_SMS["/api/sms"]
        R_Health["/health"]
    end

    subgraph Agent["Agent Layer (LangGraph)"]
        Coach["Coach Agent<br/>System Prompt + Tools"]
        Checkin["Checkin Agent<br/>Record and Query"]
        Reminder["Reminder Agent<br/>Email Dispatch"]
        SMS["SMS Agent<br/>Phone Auth"]
    end

    subgraph Tools["Tool Layer"]
        T_BMI["calculate_bmi"]
        T_TDEE["calculate_tdee"]
        T_Weather["get_weather_by_city"]
        T_Image["estimate_calories_from_image"]
        T_Profile["user_profile (CRUD)"]
        T_Log["health_log"]
        T_RAG["knowledge_base (RAG)"]
    end

    subgraph Storage["Storage Layer"]
        DB[("SQLite<br/>(Profiles / Check-ins / Meals)")]
        CP[("LangGraph<br/>Checkpoint Store")]
        VS[("ChromaDB<br/>(Vector Store)")]
    end

    subgraph External["External Services"]
        LLM["LLM API<br/>(DashScope / ZhipuAI)"]
        Embed["Embedding API<br/>(text-embedding-v3)"]
        Rerank["Rerank API"]
        AMap["AMap Weather"]
        SMTP["SMTP (Email)"]
        Spug["Spug (SMS Gateway)"]
    end

    H5 --> Gateway
    MP --> Gateway
    Gateway --> Agent
    Coach --> Tools
    Checkin --> Tools
    Reminder --> Tools
    SMS --> Tools
    Coach -->|RAG Retrieval| T_RAG
    T_RAG --> VS
    Tools --> DB
    Tools --> CP
    Tools --> LLM
    Tools --> Embed
    Tools --> AMap
    Tools --> SMTP
    Tools --> Spug
    T_Image -->|Vision| LLM
    T_Weather --> AMap
    Reminder --> SMTP
    SMS --> Spug
```

---

## Multi-Agent Architecture

The system employs a **supervisor-free, event-driven multi-agent** pattern. Each agent is a self-contained LangGraph `create_react_agent` with its own system prompt, tool set, and checkpoint namespace.

```mermaid
%%{init: {'theme': 'neutral'}}%%
sequenceDiagram
    participant User
    participant API as FastAPI Gateway
    participant Coach as Coach Agent
    participant Checkin as Checkin Agent
    participant Reminder as Reminder Agent
    participant SMS as SMS Agent
    participant Tools
    participant RAG

    User->>API: POST /api/chat {"message": "record my lunch"}
    API->>Coach: Route to Coach Agent
    
    Coach->>Tools: health_log(kind="meal", ...)
    Tools-->>Coach: Record saved
    
    alt Need knowledge
        Coach->>RAG: knowledge_base("lunch nutrition")
        RAG-->>Coach: Retrieved context
    end
    
    Coach-->>API: "Lunch recorded! ~450 kcal 👍"
    API-->>User: Response

    Note over Reminder: Background check-in reminder trigger
    API->>Reminder: Run reminder agent
    Reminder->>Tools: send_email(...)
    Tools-->>Reminder: Email sent
    Reminder-->>API: Done

    User->>API: POST /api/sms/send {"phone": "138xxxx"}
    API->>SMS: Send verification code
    SMS->>Tools: spug_send(...)
    Tools-->>SMS: Sent
    SMS-->>API: Verification code dispatched
```

### Agent Responsibilities

| Agent | Trigger | Tools | Persistence |
|-------|---------|-------|-------------|
| **Coach** | User chat message | All tools + RAG | LangGraph checkpoint per thread |
| **Checkin** | Via Coach tool call | `record_checkin`, `query_checkin_progress`, `checkin_done_today` | Shared SQLite |
| **Reminder** | Background (pre-chat hook) | `send_email` | Namespaced checkpoint (`::reminder`) |
| **SMS** | REST API endpoint | Spug SMS gateway | SQLite `sms_codes` table |

---

## RAG Pipeline

```mermaid
%%{init: {'theme': 'neutral'}}%%
flowchart LR
    subgraph Index["Offline Indexing"]
        MD["Markdown Knowledge Base<br/>(data/ knowledge_base.md)"]
        Split["RecursiveCharacterTextSplitter<br/>chunk_size=1000, overlap=100"]
        Embed["DashScope Embedding<br/>text-embedding-v3"]
        Store["ChromaDB Vector Store"]
        MD --> Split --> Embed --> Store
    end

    subgraph Query["Online Retrieval"]
        Q["User Question"]
        QEmb["Query Embedding"]
        Ret["Initial Retrieval<br/>(top_k=20)"]
        Rerank["DashScope Rerank<br/>(top_n=3)"]
        Ctx["Context Injected<br/>into System Prompt"]
        Q --> QEmb --> Ret
        Store --> Ret
        Ret --> Rerank --> Ctx
    end

    subgraph Gen["Generation"]
        LLM_RAG["Coach Agent LLM"]
        Resp["Final Response"]
        Ctx --> LLM_RAG
        LLM_RAG --> Resp
    end
```

**Key design decisions:**
- **Chunk size 1000 / overlap 100** balances retrieval granularity with context coherence
- **Retrieve 20 → Rerank top 3** multi-stage pipeline improves precision without sacrificing recall
- **Chinese knowledge base** pre-tuned for health/weight-loss domain terminology
- **On-demand indexing**: vector store auto-builds on first startup if no existing store is found

---

## Tool Calling Mechanism

```mermaid
%%{init: {'theme': 'neutral'}}%%
flowchart TB
    subgraph Registration["Tool Registration"]
        DECORATE["@tool decorator<br/>(LangChain)"]
        METADATA["name / description<br/>(schema generation)"]
        BIND["llm.bind_tools(tools)<br/>to Tool schema to LLM API"]
        DECORATE --> METADATA --> BIND
    end

    subgraph Execution["Execution Flow"]
        USER_MSG["User Message"]
        LLM_PLAN["LLM decides: tool call or direct reply"]
        TOOL_CALL["Invoke tool function<br/>(with RunnableConfig)"]
        TOOL_RESULT["Tool returns string result"]
        LLM_FINAL["LLM generates final response<br/>from tool result and context"]
        
        USER_MSG --> LLM_PLAN
        LLM_PLAN -->|"tool_calls detected"| TOOL_CALL
        LLM_PLAN -->|"no tool needed"| LLM_FINAL
        TOOL_CALL --> TOOL_RESULT --> LLM_FINAL
    end

    subgraph Tools["Available Tools"]
        T1["calculate_bmi<br/>(height, weight) to BMI value"]
        T2["calculate_tdee<br/>(weight, height, age, gender, activity) to BMR, TDEE"]
        T3["estimate_calories_from_image<br/>(image URL/Base64) to food items, calories"]
        T4["user_profile<br/>(CRUD) read/update user profile"]
        T5["health_log<br/>(meal/check_in/summary) CRUD health records"]
        T6["get_weather_by_city<br/>(city) to weather and exercise advice"]
        T7["knowledge_base<br/>(query) to RAG-retrieved health knowledge"]
        T8["record_checkin / query_checkin_progress<br/>/ checkin_done_today"]
    end

    TOOL_CALL --> Tools
```

**Tool design principles:**
- Each tool is a **pure function** with typed parameters → Pydantic schema → LLM function calling
- Tools receive `RunnableConfig` for **thread-aware user context** (`thread_id` extraction)
- All tools return **human-readable strings** (not raw JSON) — the LLM can pass through or reformat
- Tools that modify state (`health_log`, `user_profile`) perform **async SQLite operations** with WAL mode

---

## Core Capabilities

| Capability | Implementation |
|---|---|
| **Multi-Agent Orchestration** | LangGraph `create_react_agent` + per-agent checkpoints |
| **RAG (Retrieval-Augmented Gen.)** | ChromaDB + DashScope Embedding + Rerank pipeline |
| **Image Understanding** | Vision LLM (GLM-4V-Flash via ZhipuAI) with Base64/URL/file input |
| **Tool Calling** | 8+ LangChain tools with automatic schema generation |
| **SMS Auth** | Spug gateway integration + rate limiting + pepper-hashed codes |
| **Scheduled Emails** | APScheduler daily/weekly digest generation |
| **Async SQLite** | `aiosqlite` with WAL mode + busy timeout for concurrent access |
| **Multi-Platform Frontend** | uni-app (Vue 3) → H5 / WeChat Mini Program / Alipay / Baidu |

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| **Agent Framework** | LangGraph (ReAct), LangChain |
| **LLM API** | DashScope (QVQ), ZhipuAI (GLM-4V-Flash) |
| **Vector Store** | ChromaDB |
| **Embedding / Rerank** | DashScope text-embedding-v3, DashScopeRerank |
| **Backend** | FastAPI + uvicorn (async) |
| **Database** | SQLite + aiosqlite (WAL mode) |
| **Scheduler** | APScheduler (AsyncIO) |
| **Frontend** | uni-app (Vue 3 + TypeScript + SCSS) |
| **Deployment** | Docker / Docker Compose |

---

## Quick Start

### Docker (Recommended)

```bash
# 1. Clone
git clone https://github.com/your-username/ai-health-coach
cd ai-health-coach

# 2. Configure
cp .env.example .env
# Edit .env: set OPENAI_API_KEY (DashScope or OpenAI-compatible)

# 3. Launch
docker compose -f docker-compose.prod.yml up -d --build

# 4. Verify
curl http://localhost:8000/health
```

### Manual

```bash
python -m venv venv && source venv/bin/activate
pip install -r requirements-backend.txt
cp .env.example .env
# configure .env
uvicorn app.main:app --host 0.0.0.0 --port 8080
```

### Validate

```bash
python scripts/validate_config.py   # check env vars
python scripts/smoke_agents.py      # end-to-end agent test
python scripts/http_feature_check.py # HTTP API test
```

Swagger UI: [http://localhost:8080/docs](http://localhost:8080/docs)

---

## Project Structure

```
ai-health-coach/
├── app/
│   ├── agents/
│   │   ├── coach/          # Coach agent: system prompt + tool aggregation
│   │   ├── checkin/        # Checkin agent: record & query patterns
│   │   ├── reminder/       # Reminder agent: email dispatch
│   │   └── sms/            # SMS agent: phone auth
│   ├── common/
│   │   ├── routers/        # FastAPI route handlers
│   │   ├── config.py       # Environment-based configuration
│   │   ├── llm.py          # LLM client setup
│   │   ├── user_db.py      # Async SQLite operations
│   │   ├── sms_store.py    # SMS code storage + rate limiter
│   │   ├── models.py       # Pydantic models
│   │   └── exceptions.py   # Global exception handlers
│   ├── services/
│   │   ├── email_smtp.py   # SMTP client
│   │   ├── sms_spug.py     # Spug SMS gateway
│   │   └── weather_amap.py # AMap weather API
│   ├── main.py             # FastAPI app entrypoint
│   ├── rag.py              # RAG pipeline (Chroma + Embedding + Rerank)
│   ├── tools.py            # Tool definitions
│   └── scheduled_digests.py# APScheduler digest jobs
├── data/
│   └── 减肥知识库.md        # RAG knowledge base (Chinese, health domain)
├── scripts/
│   ├── validate_config.py  # Environment validation
│   ├── smoke_agents.py     # Agent smoke test
│   └── http_feature_check.py # HTTP integration test
├── frontend/               # uni-app H5 & mini-program source
├── Dockerfile.backend      # Backend container image
├── Dockerfile.frontend     # Frontend container image
├── docker-compose.prod.yml # Production orchestration
├── .env.example            # Environment template
└── README.md
```

---

## Engineering Highlights

- **Multi-agent orchestration**: Coach, Checkin, Reminder, and SMS agents each own a bounded context, communicating through shared storage rather than direct coupling — a pattern that scales horizontally
- **RAG with multi-stage retrieval**: 20-document recall → rerank to top 3, reducing noise while maintaining coverage
- **Async-first SQLite**: WAL mode + busy timeout + `aiosqlite` enables concurrent reads without a separate database server
- **Background agent chaining**: The Reminder agent fires synchronously before Coach in the chat pipeline — a pragmatic trade-off between latency and feature completeness
- **Configurable digest system**: Per-user opt-in for daily/weekly email reports with cron scheduling
- **Defense in depth**: SMS rate limiting (60s cooldown, 20/day), pepper-hashed verification codes, CORS whitelist, timeout-bounded agent invocation
- **Multi-platform frontend**: Single Vue 3 codebase deploys to H5, WeChat Mini Program, Alipay, and Baidu Smart Mini Program

---

## API Endpoints

| Method | Path | Description |
|--------|------|-------------|
| `GET` | `/health` | Health check (includes DB connectivity) |
| `POST` | `/api/chat` | Chat with Coach Agent |
| `GET` | `/api/profile` | Get user profile |
| `POST` | `/api/profile` | Update user profile |
| `GET` | `/api/profile/stats` | Get user stats |
| `POST` | `/api/sms/send` | Send SMS verification code |
| `POST` | `/api/sms/verify` | Verify SMS code (auto-login) |
| `GET` | `/api/checkin` | Check-in summary |
| `POST` | `/api/checkin` | Create check-in record |
| `GET` | `/api/checkin/dashboard` | Today's dashboard |
| `GET` | `/api/checkin/today` | Today's check-in status |
| `GET` | `/api/checkin/progress` | Check-in progress (N days) |

---

## License

[MIT](LICENSE)
