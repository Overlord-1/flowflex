import React, { useState, useEffect } from 'react';
import CytoscapeComponent from 'react-cytoscapejs';
import axios from 'axios';
import './App.css';

const mockData = {
  elements: [
    { data: { id: 'main-1', label: 'Container 1', type: 'healthy' } },
    { data: { id: 'main-2', label: 'Container 2', type: 'healthy' } },
    { data: { id: 'main-3', label: 'Container 3', type: 'warning' } },
    { data: { id: 'main-4', label: 'Container 4', type: 'danger' } },
    { data: { id: 'main-5', label: 'Container 5', type: 'healthy' } },
    { data: { source: 'main-1', target: 'main-2' } },
    { data: { source: 'main-2', target: 'main-3' } },
    { data: { source: 'main-3', target: 'main-4' } },
    { data: { source: 'main-4', target: 'main-5' } },
    { data: { source: 'main-5', target: 'main-1' } }
  ]
};

const layout = {
  name: 'cose',
  idealEdgeLength: 100,
  nodeOverlap: 20,
  refresh: 20,
  fit: true,
  padding: 30,
  randomize: false,
  componentSpacing: 100,
  nodeRepulsion: 400000,
  edgeElasticity: 100,
  nestingFactor: 5,
  gravity: 80,
  numIter: 1000,
  initialTemp: 200,
  coolingFactor: 0.95,
  minTemp: 1.0
};

const style = [
  {
    selector: 'node',
    style: {
      'background-color': '#1976D2',
      'label': 'data(label)',
      'color': '#ffffff',
      'text-valign': 'center',
      'text-halign': 'center',
      'font-size': '14px',
      'width': '70px',
      'height': '70px',
      'border-color': '#ffffff',
      'border-width': '2px',
      'text-outline-width': 2,
      'text-outline-color': '#1976D2'
    }
  },
  {
    selector: 'node[type="healthy"]',
    style: {
      'background-color': '#4CAF50',
      'text-outline-color': '#4CAF50'
    }
  },
  {
    selector: 'node[type="warning"]',
    style: {
      'background-color': '#FFC107',
      'text-outline-color': '#FFC107'
    }
  },
  {
    selector: 'node[type="danger"]',
    style: {
      'background-color': '#F44336',
      'text-outline-color': '#F44336'
    }
  },
  {
    selector: 'edge',
    style: {
      'width': '3px',
      'line-color': 'rgba(255,255,255,0.5)',
      'target-arrow-color': 'rgba(255,255,255,0.5)',
      'target-arrow-shape': 'triangle',
      'curve-style': 'bezier'
    }
  }
];

function App() {
  const [graphData, setGraphData] = useState(mockData);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [isConnected, setIsConnected] = useState(true);

  // Function to convert API response to Cytoscape format
  const transformApiResponse = (apiData) => {
    const elements = [];
    
    // Add nodes
    apiData.nodes.forEach(node => {
      elements.push({
        data: { 
          id: node.id, 
          label: node.label, 
          type: node.color === 'green' ? 'healthy' : 
                node.color === 'yellow' ? 'warning' : 'danger'
        }
      });
    });
    
    // Add edges
    apiData.edges.forEach(edge => {
      elements.push({
        data: { 
          source: edge.source, 
          target: edge.target 
        }
      });
    });
    
    return { elements };
  };

  useEffect(() => {
    const fetchData = async () => {
      try {
        setLoading(true);
        setError('');
        
        // Fetch data from the graph_server endpoint
        const response = await axios.get('http://localhost:5001/graph', { timeout: 5000 });
        const transformedData = transformApiResponse(response.data);
        setGraphData(transformedData);
        setIsConnected(true);
      } catch (err) {
        console.error('Error fetching graph data:', err);
        setError('Error fetching graph data. Please check if the graph server is running.');
        setIsConnected(false);
        // Fallback to mock data in case of error
        if (!graphData || graphData.elements.length === 0) {
          setGraphData(mockData);
        }
      } finally {
        setLoading(false);
      }
    };
    
    fetchData();
    
    // Refresh data every 10 seconds only if connected
    const interval = setInterval(() => {
      if (isConnected) {
        fetchData();
      }
    }, 10000);
    
    return () => clearInterval(interval);
  }, [isConnected]);

  return (
    <div className="dashboard-container">
      <header className="dashboard-header">
        <h1>Container Graph Dashboard</h1>
        <h3>Visualize container load and connections in real time</h3>
      </header>
      {loading ? (
        <div className="loading-container">
          <div className="spinner"></div>
          <span>Loading graph data...</span>
        </div>
      ) : error ? (
        <div className="error-container">
          <strong>Error:</strong> {error}
          <div className="error-actions">
            <button 
              onClick={() => {
                setError('');
                setLoading(true);
                setTimeout(async () => {
                  try {
                    const response = await axios.get('http://localhost:5001/graph');
                    const transformedData = transformApiResponse(response.data);
                    setGraphData(transformedData);
                    setIsConnected(true);
                    setError('');
                  } catch (err) {
                    setError('Failed to reconnect to graph server');
                    setIsConnected(false);
                  } finally {
                    setLoading(false);
                  }
                }, 1000);
              }}
            >
              Try Again
            </button>
          </div>
        </div>
      ) : (
        <div className="graph-container">
          <CytoscapeComponent
            elements={graphData.elements}
            style={{ width: '100%', height: '100%' }}
            layout={layout}
            stylesheet={style}
            cy={(cy) => {
              // Center the graph after it's rendered
              cy.on('layoutready', () => {
                cy.center();
                cy.fit();
              });
              
              cy.on('tap', 'node', function(evt) {
                const node = evt.target;
                console.log('Tapped node:', node.id());
              });
            }}
          />
          <div className="graph-legend">
            <div style={{display: 'flex', alignItems: 'center', marginBottom: '5px'}}>
              <span style={{display: 'inline-block', width: '12px', height: '12px', backgroundColor: '#4CAF50', marginRight: '5px', borderRadius: '3px'}}></span>
              <span>Healthy</span>
            </div>
            <div style={{display: 'flex', alignItems: 'center', marginBottom: '5px'}}>
              <span style={{display: 'inline-block', width: '12px', height: '12px', backgroundColor: '#FFC107', marginRight: '5px', borderRadius: '3px'}}></span>
              <span>Warning</span>
            </div>
            <div style={{display: 'flex', alignItems: 'center'}}>
              <span style={{display: 'inline-block', width: '12px', height: '12px', backgroundColor: '#F44336', marginRight: '5px', borderRadius: '3px'}}></span>
              <span>Critical</span>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

export default App;