# FlowBalancer - System Setup and Running Guide

This guide explains how to set up and run the FlowBalancer system properly, which consists of:

1. A graph_server for orchestration and API endpoints
2. Multiple main_server containers for processing workloads
3. A frontend for visualization

## Prerequisites

- Docker and Docker Compose installed
- Python 3.8+ with required dependencies
- Node.js and npm/yarn for frontend

## Step 1: Install Dependencies

```bash
# Install Python dependencies for graph_server
pip install flask flask-cors docker requests networkx numpy

# Install frontend dependencies
cd frontend
npm install # or yarn install
```

## Step 2: Build Docker Images

```bash
# From the project root
docker-compose build
```

This builds:
- flowflex_main_server image for worker containers
- flowflex_graph_server image for the orchestration service

## Step 3: Start the System

Option A: Using Docker Compose (recommended)
```bash
docker-compose up -d
```

Option B: Running graph_server directly
```bash
# From the project root
python graph_server.py
```

## Step 4: Start the Frontend

```bash
cd frontend
npm run dev # or yarn dev
```

## Step 5: Testing the System

### Check Service Health

- Graph Server: http://localhost:5001/health
- Main Server: http://localhost:5000/health

### Test Workloads

- Light workload: POST to http://localhost:5001/work-light with JSON body: {"intensity": 5}
- Heavy workload: POST to http://localhost:5001/work-heavy with JSON body: {"intensity": 5}

### View the Graph

- Access the frontend at: http://localhost:5173/
- Or directly view the graph data: http://localhost:5001/graph

## Troubleshooting

### Docker Container Issues

1. Check container status:
```bash
docker ps
```

2. View container logs:
```bash
docker logs <container_id>
```

3. Check network connectivity:
```bash
docker network inspect flow_net
```

4. Restart containers:
```bash
docker-compose restart
```

5. Full system rebuild:
```bash
docker-compose down
docker-compose up -d --build
```

### Connection Timeouts

If you're experiencing connection timeouts:

1. Make sure port 5000 is properly exposed in docker-compose.yml
2. Verify the Flask server is running on 0.0.0.0 (not 127.0.0.1)
3. Check Docker network isolation settings
4. Try running services directly without Docker for testing