# FOLM Infrastructure

## Qdrant (Vector Database)

### Option A — Standalone binary (no Docker required)
```powershell
# From the project root
.\qdrant\qdrant.exe
```
Runs on http://localhost:6333  
Dashboard: http://localhost:6333/dashboard

### Option B — Docker
```bash
docker compose -f docker/docker-compose.yml up -d
```

---

## Ollama Models

### LLM (already running)
```bash
ollama pull qwen3:8b
ollama run qwen3:8b
```

### Embeddings (BGE-M3)
```bash
ollama pull bge-m3
```
~1.2 GB download. Only needed once.

---

## Full Start Sequence

```powershell
# 1. Start PostgreSQL (already running)

# 2. Start Qdrant
.\qdrant\qdrant.exe

# 3. Start Ollama (if not already running as a service)
ollama serve

# 4. Start FOLM backend
cd backend
venv\Scripts\uvicorn main:app --reload --port 8000
```
