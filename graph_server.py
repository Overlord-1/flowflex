"""
FlowBalancer Graph Server

This script serves as the core of the FlowBalancer application, orchestrating:
1. Container load monitoring: Tracks CPU utilization of Docker containers
2. Load balancing: Routes requests to the least-loaded containers
3. Dynamic container scaling: Spawns new containers when needed and removes idle ones
4. Graph API: Provides visualization data for the frontend

The system automatically scales up when all containers are busy (>70% CPU load)
and scales down by removing containers that have been idle (<30% load) for 5+ minutes.
It maintains a minimum number of containers to ensure responsiveness.
"""

import os
import time
import json
import threading
import requests
import docker
import networkx as nx
from flask import Flask, request, jsonify
from flask_cors import CORS

# Initialize Flask app
app = Flask(__name__)
CORS(app)  # Enable CORS for all routes

# Docker client setup
docker_client = docker.from_env()

# Configuration
MAX_CONTAINERS = 10       # Maximum number of containers to maintain
MIN_CONTAINERS = 1        # Minimum number of containers to maintain
HIGH_LOAD_THRESHOLD = 70  # 70% CPU utilization threshold for spawning new containers
LOW_LOAD_THRESHOLD = 30   # 30% CPU utilization threshold for idle detection
IDLE_TIME_THRESHOLD = 300 # 5 minutes in seconds before removing an idle container
MONITORING_INTERVAL = 5   # Check container loads every 5 seconds

# Global state
containers_data = {}      # Track container CPU loads and timestamps: {container_id: {name, load, last_updated}}
container_lock = threading.Lock()  # Lock for thread-safe container data access
graph = nx.Graph()        # NetworkX graph for visualization

# Idle container tracking
idle_containers = {}      # Track containers that are idle: {container_id: idle_since_timestamp}

def get_container_stats(container):
    """Get CPU load percentage for a container."""
    try:
        stats = container.stats(stream=False)
        
        # Calculate CPU usage percentage
        cpu_delta = stats["cpu_stats"]["cpu_usage"]["total_usage"] - stats["precpu_stats"]["cpu_usage"]["total_usage"]
        system_cpu_delta = stats["cpu_stats"]["system_cpu_usage"] - stats["precpu_stats"]["system_cpu_usage"]
        
        if system_cpu_delta > 0 and cpu_delta > 0:
            cpu_percent = (cpu_delta / system_cpu_delta) * 100.0
            return cpu_percent
        return 0.0
    except Exception as e:
        print(f"Error getting stats for container {container.name}: {e}")
        return 0.0

def monitor_containers():
    """Continuously monitor container loads and update the graph."""
    global containers_data, graph
    
    while True:
        try:
            # Get all running containers with the main_server service
            # Use partial match to find all main_server containers
            all_containers = docker_client.containers.list(
                filters={"status": "running"}
            )
            
            # Filter for main_server containers manually to handle potential naming variations
            all_containers = [c for c in all_containers if "main_server" in c.name]
            
            # Update container stats
            with container_lock:
                # Clear the graph and rebuild
                graph.clear()
                
                # Add the graph_server node
                graph.add_node("graph_server", type="server", load=0.0)
                
                for container in all_containers:
                    container_id = container.id
                    load = get_container_stats(container)
                    
                    # Store container data
                    containers_data[container_id] = {
                        "name": container.name,
                        "load": load,
                        "last_updated": time.time()
                    }
                    
                    # Update idle container tracking
                    if load < LOW_LOAD_THRESHOLD:
                        if container_id not in idle_containers:
                            idle_containers[container_id] = time.time()
                    else:
                        # Container is active, remove from idle tracking
                        if container_id in idle_containers:
                            del idle_containers[container_id]
                    
                    # Add node to graph
                    graph.add_node(container_id, 
                                   name=container.name,
                                   type="server",
                                   load=load)
                    
                    # Add edge to graph_server
                    graph.add_edge("graph_server", container_id)
            
            # Check if we need to cleanup idle containers
            check_for_idle_containers()
            
            # Sleep before next check
            time.sleep(MONITORING_INTERVAL)
            
        except Exception as e:
            print(f"Error in monitoring thread: {e}")
            time.sleep(MONITORING_INTERVAL)

def check_for_idle_containers():
    """Check for idle containers and remove if necessary."""
    current_time = time.time()
    containers_to_remove = []
    
    with container_lock:
        # Count active (non-idle) containers
        active_containers = sum(1 for c_id in containers_data if c_id not in idle_containers)
        
        # Only remove containers if we have more than MIN_CONTAINERS active
        if len(containers_data) > MIN_CONTAINERS:
            for container_id, idle_since in list(idle_containers.items()):
                # Check if container has been idle for too long
                if current_time - idle_since > IDLE_TIME_THRESHOLD:
                    # Don't remove if it would bring us below MIN_CONTAINERS
                    if len(containers_data) - len(containers_to_remove) > MIN_CONTAINERS:
                        containers_to_remove.append(container_id)
    
    # Remove containers outside of the lock to avoid deadlock with Docker API
    for container_id in containers_to_remove:
        try:
            container = docker_client.containers.get(container_id)
            print(f"Removing idle container: {container.name}")
            container.stop(timeout=5)
            container.remove()
            
            # Clean up tracking data
            with container_lock:
                if container_id in containers_data:
                    del containers_data[container_id]
                if container_id in idle_containers:
                    del idle_containers[container_id]
        except Exception as e:
            print(f"Error removing container {container_id}: {e}")

# Start the monitoring thread
monitoring_thread = threading.Thread(target=monitor_containers, daemon=True)
monitoring_thread.start()

def find_least_loaded_container():
    """Find the container with the lowest CPU load."""
    with container_lock:
        if not containers_data:
            return None
        
        # Find the container with the lowest load
        least_loaded_id = min(
            containers_data.keys(), 
            key=lambda c_id: containers_data[c_id]["load"]
        )
        
        return least_loaded_id, containers_data[least_loaded_id]

def spawn_new_container():
    """Spawn a new main_server container."""
    try:
        # Check if we're at the maximum container limit
        with container_lock:
            if len(containers_data) >= MAX_CONTAINERS:
                print(f"Cannot spawn new container: reached maximum limit of {MAX_CONTAINERS}")
                return None
        
        # Get the existing containers to determine the next index
        existing_containers = docker_client.containers.list(
            all=True,
            filters={"name": "flowflex-main_server"}
        )
        
        # Extract index numbers from existing container names
        indices = []
        for container in existing_containers:
            name = container.name
            if name.startswith("flowflex-main_server"):
                try:
                    index = int(name.split("-")[-1])
                    indices.append(index)
                except (ValueError, IndexError):
                    continue
        
        # Determine the next available index
        next_index = 1
        if indices:
            next_index = max(indices) + 1
        
        container_name = f"flowflex-main_server-{next_index}"
        print(f"Spawning new container: {container_name}")
        
        # Create the new container
        container = docker_client.containers.run(
            "flowflex-main_server",
            detach=True,
            name=container_name,
            network="flowflex_flow_net",  # This should match the network name in docker-compose.yml
            environment=["PYTHONUNBUFFERED=1"],
            healthcheck={
                "test": ["CMD", "python", "-c", "import requests; exit(0 if requests.get('http://localhost:5000/health').status_code == 200 else 1)"],
                "interval": 10000000,  # 10 seconds
                "timeout": 5000000,    # 5 seconds
                "retries": 5
            }
        )
        
        # Wait for container to be ready (simple approach)
        time.sleep(5)
        
        return container.id
    
    except Exception as e:
        print(f"Error spawning new container: {e}")
        return None

def check_and_spawn_if_needed():
    """Check if all containers are busy and spawn a new one if needed."""
    with container_lock:
        # Check if we have any containers
        if not containers_data:
            return spawn_new_container()
            
        # Check if all containers are busy
        all_busy = all(data["load"] > HIGH_LOAD_THRESHOLD for data in containers_data.values())
        
        # If all containers are busy and we're below MAX_CONTAINERS, spawn a new one
        if all_busy and len(containers_data) < MAX_CONTAINERS:
            return spawn_new_container()
    
    return None

def forward_request(endpoint, data):
    """Forward a request to the least loaded container."""
    container_id, container_info = find_least_loaded_container()
    
    if not container_id:
        # No containers available, try to spawn one
        new_container_id = spawn_new_container()
        if not new_container_id:
            return jsonify({"error": "No containers available"}), 503
        
        # Give it a bit more time to start up
        time.sleep(2)
        container_id = new_container_id
    
    # Get container name from info
    container_name = container_info["name"] if container_info else None
    
    # If the container is highly loaded, consider spawning a new one in the background
    if container_info and container_info["load"] > HIGH_LOAD_THRESHOLD:
        threading.Thread(target=check_and_spawn_if_needed, daemon=True).start()
    
    try:
        # Get the container to find its connection details
        container = docker_client.containers.get(container_id)
        
        # Detect if we're running in Docker or on the host
        running_in_docker = os.path.exists('/.dockerenv')
        
        # Create a list of URLs to try, in order of preference
        urls_to_try = []
        
        if running_in_docker:
            # When running in Docker, try container network IP first
            network_settings = container.attrs["NetworkSettings"]
            
            # Try to find the IP address in the flow_net network
            for network_name, network_config in network_settings["Networks"].items():
                if "flow_net" in network_name:
                    ip_address = network_config.get("IPAddress")
                    if ip_address:
                        urls_to_try.append(f"http://{ip_address}:5000/{endpoint}")
                        
            # Also try container name as hostname (Docker DNS)
            urls_to_try.append(f"http://{container_name}:5000/{endpoint}")
        else:
            # When running outside Docker, use port mappings to localhost
            # Check if the container has port 5000 mapped to the host
            port_mappings = container.attrs["NetworkSettings"]["Ports"].get("5000/tcp", [])
            if port_mappings:
                host_port = port_mappings[0]["HostPort"]
                urls_to_try.append(f"http://localhost:{host_port}/{endpoint}")
            else:
                # If running on host but no port mapping, try the default port (assuming it's mapped in docker-compose)
                urls_to_try.append(f"http://localhost:5000/{endpoint}")
        
        # Try each URL until one works
        last_error = None
        for url in urls_to_try:
            try:
                print(f"Trying to connect to: {url}")
                response = requests.post(url, json=data, timeout=10)  # Reduced timeout for faster fallback
                print(f"Successfully connected to: {url}")
                return jsonify(response.json()), response.status_code
            except requests.exceptions.RequestException as e:
                print(f"Failed to connect to {url}: {e}")
                last_error = e
                continue
        
        # If all connection attempts fail
        raise last_error if last_error else Exception("All connection attempts failed")
        
    except requests.exceptions.RequestException as e:
        print(f"Error forwarding request to {container_name}: {e}")
        error_details = {
            "error": f"Failed to forward request: {str(e)}",
            "container_name": container_name,
            "tried_urls": urls_to_try,
            "running_in_docker": running_in_docker
        }
        return jsonify(error_details), 500
    except Exception as e:
        print(f"Unexpected error handling request: {e}")
        return jsonify({"error": f"Unexpected error: {str(e)}"}), 500

# Flask routes
@app.route('/health', methods=['GET'])
def health_check():
    """Health check endpoint."""
    return jsonify({
        "status": "healthy",
        "server": "graph_server",
        "containers": len(containers_data),
        "time": time.time()
    })

@app.route('/work-light', methods=['POST'])
def work_light():
    """Handle light workload."""
    data = request.json or {}
    return forward_request('light', data)

@app.route('/work-heavy', methods=['POST'])
def work_heavy():
    """Handle heavy workload."""
    data = request.json or {}
    return forward_request('heavy', data)

@app.route('/spawn', methods=['POST'])
def spawn_container():
    """Manually spawn a new container."""
    container_id = spawn_new_container()
    if container_id:
        return jsonify({"status": "success", "container_id": container_id}), 201
    else:
        return jsonify({"status": "error", "message": "Failed to spawn container"}), 500

@app.route('/containers', methods=['GET'])
def list_containers():
    """List all containers and their current loads."""
    with container_lock:
        return jsonify({
            "containers": containers_data,
            "count": len(containers_data)
        })

@app.route('/graph', methods=['GET'])
def get_graph():
    """Return the current graph data for visualization."""
    with container_lock:
        # Convert networkx graph to JSON serializable format
        nodes = []
        for node_id in graph.nodes():
            node_data = graph.nodes[node_id]
            nodes.append({
                "id": node_id,
                "name": node_data.get("name", node_id),
                "type": node_data.get("type", "unknown"),
                "load": node_data.get("load", 0)
            })
        
        edges = []
        for source, target in graph.edges():
            edges.append({
                "source": source,
                "target": target
            })
        
        return jsonify({
            "nodes": nodes,
            "edges": edges,
            "timestamp": time.time()
        })

@app.route('/stats', methods=['GET'])
def get_stats():
    """Return statistics about the container system."""
    with container_lock:
        active_containers = len(containers_data)
        idle_count = len(idle_containers)
        
        # Calculate average load
        avg_load = 0
        if active_containers > 0:
            avg_load = sum(data["load"] for data in containers_data.values()) / active_containers
        
        return jsonify({
            "active_containers": active_containers,
            "idle_containers": idle_count,
            "average_load": avg_load,
            "max_containers": MAX_CONTAINERS,
            "min_containers": MIN_CONTAINERS,
            "high_load_threshold": HIGH_LOAD_THRESHOLD,
            "low_load_threshold": LOW_LOAD_THRESHOLD,
            "idle_time_threshold": IDLE_TIME_THRESHOLD,
            "timestamp": time.time()
        })

if __name__ == '__main__':
    # Print Docker networks information for debugging
    print("Available Docker networks:")
    networks = docker_client.networks.list()
    for network in networks:
        print(f"  - {network.name} (ID: {network.id})")
    
    # Print container information
    print("\nAvailable containers:")
    containers = docker_client.containers.list()
    for container in containers:
        print(f"  - {container.name} (ID: {container.short_id})")
        # Print networks and IPs
        networks = container.attrs.get("NetworkSettings", {}).get("Networks", {})
        for network_name, network_config in networks.items():
            print(f"    - Network: {network_name}, IP: {network_config.get('IPAddress')}")
    
    # Ensure we have at least one container at startup
    main_servers = [c for c in docker_client.containers.list() if "main_server" in c.name]
    if not main_servers:
        print("\nStarting initial container...")
        spawn_new_container()
    else:
        print(f"\nFound {len(main_servers)} existing main_server container(s)")
    
    print("\nStarting FlowBalancer Graph Server on port 5001...")
    # Start the Flask server
    app.run(host='0.0.0.0', port=5001, debug=False, threaded=True)
