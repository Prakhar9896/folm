import React, { useState, useEffect, useRef } from 'react';
import { 
  LayoutDashboard, 
  MessageSquare, 
  FolderOpen, 
  Settings, 
  RefreshCw, 
  Play, 
  CheckCircle2, 
  AlertTriangle, 
  Trash2, 
  FolderPlus, 
  ExternalLink, 
  Database, 
  Sparkles, 
  Sliders, 
  Files, 
  Search,
  Minimize2,
  X
} from 'lucide-react';
import './App.css';

// Safe imports for Tauri APIs
let invoke = null;
let openDialog = null;
let shellOpen = null;

if (window.__TAURI_INTERNALS__) {
  // Dynamically resolve Tauri modules if running inside Tauri
  Promise.all([
    import('@tauri-apps/api/core'),
    import('@tauri-apps/plugin-dialog'),
    import('@tauri-apps/plugin-shell')
  ]).then(([core, dialog, shell]) => {
    invoke = core.invoke;
    openDialog = dialog.open;
    shellOpen = shell.open;
  }).catch(err => {
    console.error("Failed to load Tauri APIs", err);
  });
}

const BASE_URL = 'http://localhost:8000';

function App() {
  const [activeTab, setActiveTab] = useState('dashboard');
  const [messages, setMessages] = useState([]);
  const [messageDeleteStatuses, setMessageDeleteStatuses] = useState({});
  const [messageGroupingStatuses, setMessageGroupingStatuses] = useState({});
  const [inputValue, setInputValue] = useState('');
  const [isThinking, setIsThinking] = useState(false);
  const [syncState, setSyncState] = useState({
    status: 'idle',
    message: 'FOLM Core Active',
    progress: 0,
  });
  
  // Pipeline Stats
  const [extractStats, setExtractStats] = useState({
    total_files: 0,
    indexed_files: 0,
    pending_files: 0,
    total_chunks: 0
  });
  const [embedStats, setEmbedStats] = useState({
    total_files: 0,
    indexed_files: 0,
    embedded_files: 0,
    pending_embedding: 0,
    total_vectors_in_qdrant: 0
  });

  // Folders & Configuration
  const [roots, setRoots] = useState([]);
  const [newRootPath, setNewRootPath] = useState('');
  
  // Tools
  const [duplicates, setDuplicates] = useState([]);
  const [unusedFolders, setUnusedFolders] = useState([]);
  const [unusedDays, setUnusedDays] = useState(365);
  const [loadingTools, setLoadingTools] = useState({ duplicates: false, unused: false });
  const [toolsActiveTab, setToolsActiveTab] = useState('duplicates');

  // History & Connections
  const [recentHistory, setRecentHistory] = useState([]);
  const [connections, setConnections] = useState({
    postgres: false,
    qdrant: false,
    ollama: false
  });

  const chatEndRef = useRef(null);
  const chatInputRef = useRef(null);

  // ── Fetch Operations ───────────────────────────────────────────────────────
  
  const fetchRoots = async () => {
    try {
      const response = await fetch(`${BASE_URL}/scan/roots`);
      if (response.ok) {
        const data = await response.json();
        setRoots(data);
        setConnections(prev => ({ ...prev, postgres: true }));
      } else {
        setConnections(prev => ({ ...prev, postgres: false }));
      }
    } catch (err) {
      console.error('Failed to fetch roots:', err);
      setConnections(prev => ({ ...prev, postgres: false }));
    }
  };

  const fetchStats = async () => {
    try {
      const extRes = await fetch(`${BASE_URL}/extract/stats`);
      if (extRes.ok) {
        const extData = await extRes.json();
        setExtractStats(extData);
      }
      
      const embRes = await fetch(`${BASE_URL}/embed/stats`);
      if (embRes.ok) {
        const embData = await embRes.json();
        setEmbedStats(embData);
        setConnections(prev => ({ ...prev, qdrant: true }));
      } else {
        setConnections(prev => ({ ...prev, qdrant: false }));
      }
    } catch (err) {
      console.error('Failed to fetch statistics:', err);
      setConnections(prev => ({ ...prev, qdrant: false }));
    }
  };

  const fetchHistory = async () => {
    try {
      const response = await fetch(`${BASE_URL}/scan/history?limit=5`);
      if (response.ok) {
        const data = await response.json();
        setRecentHistory(data);
      }
    } catch (err) {
      console.error('Failed to fetch history:', err);
    }
  };

  const checkOllamaHealth = async () => {
    try {
      // Fetch LLM model configuration from settings in python or ping localhost
      const response = await fetch('http://localhost:11434/api/tags');
      setConnections(prev => ({ ...prev, ollama: response.ok }));
    } catch {
      setConnections(prev => ({ ...prev, ollama: false }));
    }
  };

  const fetchSyncStatus = async () => {
    try {
      const response = await fetch(`${BASE_URL}/scan/sync/status`);
      if (response.ok) {
        const data = await response.json();
        setSyncState(data);
      }
    } catch (err) {
      console.error('Failed to fetch sync status:', err);
    }
  };

  // ── Native Tauri APIs & Windows Controls ──────────────────────────────────
  
  const handleMinimize = () => {
    if (invoke) {
      invoke('minimize_window');
    }
  };

  const handleClose = () => {
    if (invoke) {
      invoke('close_window');
    }
  };

  const handleSelectFolderNative = async () => {
    if (!openDialog) {
      alert("Tauri dialog plugin not active. Please type path manually.");
      return;
    }
    try {
      const selected = await openDialog({
        directory: true,
        multiple: false,
        title: 'Select Folder to Index'
      });
      if (selected && typeof selected === 'string') {
        setNewRootPath(selected);
      }
    } catch (err) {
      console.error("Folder picker error:", err);
    }
  };

  const handleOpenFileNative = async (path) => {
    if (invoke) {
      try {
        await invoke('open_file', { path });
      } catch (err) {
        console.error("Failed to open file natively:", err);
        alert(`Error opening file: ${err}`);
      }
    } else {
      console.log("Mock open file natively:", path);
      alert(`Native shell open is only active inside Tauri application. Path: ${path}`);
    }
  };

  // ── Folder Roots Mutation ──────────────────────────────────────────────────
  
  const handleAddRoot = async () => {
    const path = newRootPath.trim();
    if (!path) return;
    try {
      const response = await fetch(`${BASE_URL}/scan/roots`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ path, display_name: null }),
      });
      if (response.ok) {
        setNewRootPath('');
        fetchRoots();
        fetchStats();
      }
    } catch (err) {
      console.error('Failed to add scan folder:', err);
    }
  };

  const handleDeleteRoot = async (id) => {
    if (!confirm("Are you sure you want to remove this root? This will delete all indexed metadata from the database.")) return;
    try {
      const response = await fetch(`${BASE_URL}/scan/roots/${id}`, {
        method: 'DELETE',
      });
      if (response.ok) {
        fetchRoots();
        fetchStats();
      }
    } catch (err) {
      console.error('Failed to delete scan folder:', err);
    }
  };

  // ── Sync Pipeline Trigger ──────────────────────────────────────────────────
  
  const triggerSync = async () => {
    try {
      const response = await fetch(`${BASE_URL}/scan/sync/trigger`, {
        method: 'POST',
      });
      if (response.ok) {
        setSyncState({
          status: 'scanning',
          message: 'Initializing folder scan...',
          progress: 5,
        });
      }
    } catch (err) {
      console.error('Failed to trigger sync:', err);
    }
  };

  // ── Tool Actions (Duplicates & Unused Folders) ──────────────────────────────
  
  const loadDuplicates = async () => {
    setLoadingTools(prev => ({ ...prev, duplicates: true }));
    try {
      const response = await fetch(`${BASE_URL}/scan/duplicates`);
      if (response.ok) {
        const data = await response.json();
        setDuplicates(data);
      }
    } catch (err) {
      console.error("Failed to load duplicates:", err);
    } finally {
      setLoadingTools(prev => ({ ...prev, duplicates: false }));
    }
  };

  const loadUnusedFolders = async () => {
    setLoadingTools(prev => ({ ...prev, unused: true }));
    try {
      const response = await fetch(`${BASE_URL}/scan/unused-folders?days=${unusedDays}`);
      if (response.ok) {
        const data = await response.json();
        setUnusedFolders(data);
      }
    } catch (err) {
      console.error("Failed to load unused folders:", err);
    } finally {
      setLoadingTools(prev => ({ ...prev, unused: false }));
    }
  };

  // ── Assistant Query & Interaction ──────────────────────────────────────────
  
  const handleSendMessage = async (textToSend) => {
    const prompt = textToSend || inputValue.trim();
    if (!prompt) return;

    if (!textToSend) setInputValue('');
    const updatedMessages = [...messages, { role: 'user', content: prompt }];
    setMessages(updatedMessages);
    setIsThinking(true);

    try {
      const response = await fetch(`${BASE_URL}/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ messages: updatedMessages }),
      });

      if (response.ok) {
        const data = await response.json();
        setMessages(prev => [...prev, { 
          role: 'assistant', 
          content: data.response,
          pendingDeletions: data.pending_deletions,
          pendingGrouping: data.pending_grouping 
        }]);
      } else {
        let errMsg = 'Failed to generate response.';
        try {
          const errData = await response.json();
          if (errData.detail && typeof errData.detail === 'string' && errData.detail.trim()) {
            errMsg = errData.detail;
          } else if (response.status === 500) {
            errMsg = 'The AI model may still be loading. Please wait a moment and try again.';
          }
        } catch {
          const errText = await response.text();
          if (errText && errText.trim()) errMsg = errText;
        }
        setMessages(prev => [
          ...prev, 
          { role: 'assistant', content: `Error: ${errMsg}` }
        ]);
      }
    } catch (err) {
      setMessages(prev => [
        ...prev, 
        { role: 'assistant', content: `Connection error: ${err.message}. Ensure Python backend is running.` }
      ]);
    } finally {
      setIsThinking(false);
    }
  };

  const handleConfirmDelete = async (idx, paths) => {
    setMessageDeleteStatuses(prev => ({ ...prev, [idx]: 'deleting' }));
    try {
      const response = await fetch(`${BASE_URL}/chat/confirm-delete`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ paths }),
      });
      if (response.ok) {
        setMessageDeleteStatuses(prev => ({ ...prev, [idx]: 'success' }));
        // Also refresh stats
        fetchStats();
      } else {
        setMessageDeleteStatuses(prev => ({ ...prev, [idx]: 'error' }));
      }
    } catch (err) {
      console.error("Delete call failed:", err);
      setMessageDeleteStatuses(prev => ({ ...prev, [idx]: 'error' }));
    }
  };

  const handleCancelDelete = (idx) => {
    setMessageDeleteStatuses(prev => ({ ...prev, [idx]: 'cancelled' }));
  };

  const handleConfirmGroup = async (idx, paths, targetFolder) => {
    setMessageGroupingStatuses(prev => ({ ...prev, [idx]: 'grouping' }));
    try {
      const response = await fetch(`${BASE_URL}/chat/confirm-group`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ paths, target_folder: targetFolder }),
      });
      if (response.ok) {
        setMessageGroupingStatuses(prev => ({ ...prev, [idx]: 'success' }));
        // Also refresh stats
        fetchStats();
      } else {
        setMessageGroupingStatuses(prev => ({ ...prev, [idx]: 'error' }));
      }
    } catch (err) {
      console.error("Grouping call failed:", err);
      setMessageGroupingStatuses(prev => ({ ...prev, [idx]: 'error' }));
    }
  };

  const handleCancelGroup = (idx) => {
    setMessageGroupingStatuses(prev => ({ ...prev, [idx]: 'cancelled' }));
  };

  const handleSuggestionClick = (promptText) => {
    setActiveTab('chat');
    setTimeout(() => {
      handleSendMessage(promptText);
    }, 100);
  };

  // Auto-scroll chat to bottom
  useEffect(() => {
    if (chatEndRef.current) {
      chatEndRef.current.scrollIntoView({ behavior: 'smooth' });
    }
  }, [messages, isThinking]);

  // Periodic polling & health checks
  useEffect(() => {
    fetchRoots();
    fetchStats();
    fetchHistory();
    checkOllamaHealth();

    const intervalStats = setInterval(() => {
      fetchSyncStatus();
      fetchStats();
    }, 3000);

    const intervalHealth = setInterval(() => {
      checkOllamaHealth();
    }, 10000);

    return () => {
      clearInterval(intervalStats);
      clearInterval(intervalHealth);
    };
  }, []);

  // Hotkey listener for Escape inside Tauri window to minimize/hide
  useEffect(() => {
    const handleKeyDown = (e) => {
      if (e.key === 'Escape') {
        if (window.__TAURI_INTERNALS__) {
          // Tauri toggle window close/hide
          if (invoke) {
            // Safe call to hide window
            handleMinimize();
          }
        }
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, []);

  // Load tools datasets on tab changes
  useEffect(() => {
    if (activeTab === 'cleanup') {
      loadDuplicates();
      loadUnusedFolders();
    }
  }, [activeTab, unusedDays]);

  // ── Custom Markdown & File Path Parser ─────────────────────────────────────
  
  const parseMarkdownAndPaths = (text) => {
    // 1. Decode common HTML entities that might be in file paths returned by LLM
    let cleanText = text
      .replace(/&amp;/g, '&')
      .replace(/&lt;/g, '<')
      .replace(/&gt;/g, '>')
      .replace(/&quot;/g, '"')
      .replace(/&#39;/g, "'")
      .replace(/&apos;/g, "'");

    const paths = [];
    const pathRegex = /([a-zA-Z]:\\[\\\w\s.\-()\[\]{},&'+#@!~]+(\.[\w]+)?)/g;
    
    // Replace paths with tokens to protect them from HTML escaping and formatting
    let formattedText = cleanText.replace(pathRegex, (match) => {
      const token = `__PATH_TOKEN_${paths.length}__`;
      paths.push(match);
      return token;
    });

    // 2. Perform simple markdown pre-formatting
    let htmlContent = formattedText;
    
    // Render code blocks
    htmlContent = htmlContent.replace(/```([\s\S]*?)```/g, (m, code) => {
      return `<pre><code>${escapeHTML(code.trim())}</code></pre>`;
    });

    // Render inline code
    htmlContent = htmlContent.replace(/`([^`\n]+)`/g, (m, code) => {
      return `<code>${escapeHTML(code)}</code>`;
    });

    // Render bold
    htmlContent = htmlContent.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');

    // Render bullet points
    htmlContent = htmlContent.replace(/^\s*-\s+(.+)$/gm, '<li>$1</li>');
    htmlContent = htmlContent.replace(/(<li>[\s\S]*?<\/li>)/g, '<ul>$1</ul>');
    htmlContent = htmlContent.replace(/<\/ul>\s*<ul>/g, '');

    // Line breaks
    htmlContent = htmlContent.replace(/\n/g, '<br>');

    // 3. Split the formatted HTML by path tokens and build output elements
    const outputElements = [];
    const tokenRegex = /__PATH_TOKEN_(\d+)__/g;
    let lastIndex = 0;
    let match;

    while ((match = tokenRegex.exec(htmlContent)) !== null) {
      const matchIndex = match.index;
      const token = match[0];
      const pathIdx = parseInt(match[1], 10);
      const originalPath = paths[pathIdx];

      // Push HTML content before the token
      if (matchIndex > lastIndex) {
        outputElements.push(
          <span
            key={`html-${lastIndex}`}
            dangerouslySetInnerHTML={{ __html: htmlContent.substring(lastIndex, matchIndex) }}
          />
        );
      }

      // Push the interactive file link
      outputElements.push(
        <span
          key={`path-${matchIndex}`}
          className="file-link"
          onClick={() => handleOpenFileNative(originalPath)}
          title="Click to open file in default program"
        >
          {originalPath} <ExternalLink size={10} style={{ marginLeft: '4px', display: 'inline' }} />
        </span>
      );

      lastIndex = matchIndex + token.length;
    }

    // Push remaining HTML content
    if (lastIndex < htmlContent.length) {
      outputElements.push(
        <span
          key="html-end"
          dangerouslySetInnerHTML={{ __html: htmlContent.substring(lastIndex) }}
        />
      );
    }

    return (
      <div>
        {outputElements.length > 0 ? outputElements : <span dangerouslySetInnerHTML={{ __html: htmlContent }} />}
      </div>
    );
  };

  const escapeHTML = (str) => {
    return str
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#039;');
  };

  // ── Render Views ───────────────────────────────────────────────────────────
  
  return (
    <div className="tauri-window">
      {/* Frameless Custom Titlebar */}
      <header className="titlebar">
        <div className="titlebar-drag" data-tauri-drag-region>
          <div className="titlebar-logo">
            <img src="/src/assets/folm_logo.png" alt="FOLM Logo" />
            <span>FOLM CORE</span>
          </div>
        </div>
        <div className="titlebar-controls">
          <button className="win-btn minimize" onClick={handleMinimize} title="Minimize">
            <Minimize2 size={12} />
          </button>
          <button className="win-btn close" onClick={handleClose} title="Close App">
            <X size={12} />
          </button>
        </div>
      </header>

      {/* Main App Workspace */}
      <div className="workspace-wrapper">
        
        {/* Left Sidebar */}
        <aside className="app-sidebar">
          <div className="sidebar-nav">
            <div 
              className={`nav-item ${activeTab === 'dashboard' ? 'active' : ''}`}
              onClick={() => setActiveTab('dashboard')}
            >
              <LayoutDashboard className="nav-icon" />
              <span>Dashboard</span>
            </div>
            
            <div 
              className={`nav-item ${activeTab === 'chat' ? 'active' : ''}`}
              onClick={() => setActiveTab('chat')}
            >
              <MessageSquare className="nav-icon" />
              <span>AI Assistant</span>
            </div>
            
            <div 
              className={`nav-item ${activeTab === 'folders' ? 'active' : ''}`}
              onClick={() => setActiveTab('folders')}
            >
              <FolderOpen className="nav-icon" />
              <span>Manage Folders</span>
            </div>
            
            <div 
              className={`nav-item ${activeTab === 'cleanup' ? 'active' : ''}`}
              onClick={() => setActiveTab('cleanup')}
            >
              <Sliders className="nav-icon" />
              <span>File Clean-up</span>
            </div>
            
            <div 
              className={`nav-item ${activeTab === 'settings' ? 'active' : ''}`}
              onClick={() => setActiveTab('settings')}
            >
              <Settings className="nav-icon" />
              <span>Settings</span>
            </div>
          </div>

          {/* Sync Widget */}
          <div className="sidebar-sync-widget">
            <div className="sync-widget-header">
              <span className="sync-status-label">SYSTEM SYNC</span>
              <span className={`sync-dot ${syncState.status}`}></span>
            </div>
            <div className="sync-widget-text" title={syncState.message}>
              {syncState.message}
            </div>
            <button 
              className="sync-mini-btn"
              onClick={triggerSync}
              disabled={['scanning', 'extracting', 'embedding'].includes(syncState.status)}
            >
              <RefreshCw size={11} className={['scanning', 'extracting', 'embedding'].includes(syncState.status) ? 'spin' : ''} />
              <span>Sync Now</span>
            </button>
          </div>
        </aside>

        {/* Content Pane */}
        <main className="app-content">
          
          {/* TAB 1: DASHBOARD */}
          {activeTab === 'dashboard' && (
            <div className="content-pane">
              <div className="pane-header">
                <h2>System Overview</h2>
                <p>Monitor connection statuses, sync history, and filesystem metadata statistics.</p>
              </div>

              {/* Health/Connections Row */}
              <div className="status-grid">
                <div className={`status-card ${connections.postgres ? 'connected' : ''}`}>
                  <div className="status-icon-wrapper postgres">
                    <Database size={18} />
                  </div>
                  <div className="status-info">
                    <span className="status-name">Postgres DB</span>
                    <span className="status-indicator">
                      <span className="status-indicator-dot"></span>
                      {connections.postgres ? 'Online' : 'Offline'}
                    </span>
                  </div>
                </div>

                <div className={`status-card ${connections.qdrant ? 'connected' : ''}`}>
                  <div className="status-icon-wrapper qdrant">
                    <Sparkles size={18} />
                  </div>
                  <div className="status-info">
                    <span className="status-name">Qdrant Vector</span>
                    <span className="status-indicator">
                      <span className="status-indicator-dot"></span>
                      {connections.qdrant ? 'Online' : 'Offline'}
                    </span>
                  </div>
                </div>

                <div className={`status-card ${connections.ollama ? 'connected' : ''}`}>
                  <div className="status-icon-wrapper ollama">
                    <MessageSquare size={18} />
                  </div>
                  <div className="status-info">
                    <span className="status-name">Ollama Engine</span>
                    <span className="status-indicator">
                      <span className="status-indicator-dot"></span>
                      {connections.ollama ? 'Online' : 'Offline'}
                    </span>
                  </div>
                </div>
              </div>

              {/* Statistics Counter Cards */}
              <div className="stats-grid">
                <div className="stat-metric-card">
                  <div className="stat-label">Total Cataloged Files</div>
                  <div className="stat-value">{extractStats.total_files}</div>
                </div>

                <div className="stat-metric-card qdrant-stats">
                  <div className="stat-label">Stored Text Chunks</div>
                  <div className="stat-value">{extractStats.total_chunks}</div>
                </div>

                <div className="stat-metric-card pending-stats">
                  <div className="stat-label">Qdrant Vectors</div>
                  <div className="stat-value">{embedStats.total_vectors_in_qdrant}</div>
                </div>
              </div>

              {/* Large Sync Card */}
              <div className="sync-dashboard-panel">
                <div className="sync-panel-left">
                  <span className="sync-panel-title">Index and Vector Synchronization</span>
                  <span className="sync-panel-desc">
                    Scan folder roots recursively, chunk text contents, and upload vector embeddings to the semantic database.
                  </span>
                  
                  {['scanning', 'extracting', 'embedding'].includes(syncState.status) && (
                    <div className="sync-dashboard-progress-container">
                      <div className="sync-dashboard-progressbar">
                        <div className="sync-dashboard-progress-fill" style={{ width: `${syncState.progress}%` }}></div>
                      </div>
                      <span className="sync-progress-pct">{syncState.progress}%</span>
                    </div>
                  )}
                </div>
                <button 
                  className={`sync-large-btn ${['scanning', 'extracting', 'embedding'].includes(syncState.status) ? 'running' : ''}`}
                  onClick={triggerSync}
                  disabled={['scanning', 'extracting', 'embedding'].includes(syncState.status)}
                >
                  <RefreshCw size={16} />
                  <span>{['scanning', 'extracting', 'embedding'].includes(syncState.status) ? 'Syncing...' : 'Trigger Sync Pipeline'}</span>
                </button>
              </div>

              {/* Recent Scan History */}
              <div className="recent-activity-panel">
                <div className="recent-activity-title">Recent Folder Scans</div>
                <div className="activity-list">
                  {recentHistory.length === 0 ? (
                    <div style={{ fontSize: '12px', color: 'var(--text-muted)' }}>No recent scans recorded.</div>
                  ) : (
                    recentHistory.map((h, i) => (
                      <div key={h.id || i} className="activity-item">
                        <div className="activity-item-left">
                          <span className="activity-path">{h.scan_root?.path || 'Folder Root'}</span>
                          <span className="activity-stats">
                            New: {h.new_files} | Modified: {h.modified_files} | Deleted: {h.deleted_files} | Total Files: {h.files_scanned}
                          </span>
                        </div>
                        <div style={{ display: 'flex', alignItems: 'center', gap: '12px' }}>
                          <span className="activity-time">{new Date(h.started_at).toLocaleString()}</span>
                          <span className={`activity-status-badge ${h.status}`}>
                            {h.status}
                          </span>
                        </div>
                      </div>
                    ))
                  )}
                </div>
              </div>
            </div>
          )}

          {/* TAB 2: AI ASSISTANT CHAT */}
          {activeTab === 'chat' && (
            <div className="content-pane" style={{ paddingBottom: '20px' }}>
              <div className="chat-container">
                <div className="chat-messages">
                  {messages.length === 0 ? (
                    <div className="chat-empty">
                      <Sparkles className="chat-empty-logo" />
                      <h3>Ask Your Files Anything</h3>
                      <p>FOLM indexes your files semantically. Type a prompt below or click one of the suggestions to query your workspace.</p>
                      
                      <div className="chat-suggestions">
                        <div 
                          className="chat-suggestion-card"
                          onClick={() => handleSuggestionClick('List python files in the project')}
                        >
                          <h4>List Python Files</h4>
                          <p>Find all Python source code files in the index</p>
                        </div>
                        <div 
                          className="chat-suggestion-card"
                          onClick={() => handleSuggestionClick('Are there any duplicate files?')}
                        >
                          <h4>Find Duplicates</h4>
                          <p>Locate identical file copies matching hashes</p>
                        </div>
                        <div 
                          className="chat-suggestion-card"
                          onClick={() => handleSuggestionClick('Explain how the database session is configured')}
                        >
                          <h4>DB Session Config</h4>
                          <p>Explain session configurations and setup</p>
                        </div>
                        <div 
                          className="chat-suggestion-card"
                          onClick={() => handleSuggestionClick('Show folders unused for a year')}
                        >
                          <h4>Clean Up Folders</h4>
                          <p>Search directories not accessed in 365 days</p>
                        </div>
                      </div>
                    </div>
                  ) : (
                    messages.map((m, idx) => (
                      <div key={idx} className={`chat-msg-bubble ${m.role}`}>
                        <span className="chat-msg-sender">
                          {m.role === 'user' ? 'You' : 'FOLM AI'}
                        </span>
                        <div className="chat-msg-content">
                          {m.role === 'assistant' ? parseMarkdownAndPaths(m.content) : m.content}
                          {m.pendingDeletions && m.pendingDeletions.length > 0 && (
                            <DeleteConfirmCard
                              paths={m.pendingDeletions}
                              status={messageDeleteStatuses[idx] || 'pending'}
                              onConfirm={() => handleConfirmDelete(idx, m.pendingDeletions)}
                              onCancel={() => handleCancelDelete(idx)}
                            />
                          )}
                          {m.pendingGrouping && (
                            <GroupConfirmCard
                              paths={m.pendingGrouping.paths}
                              targetFolder={m.pendingGrouping.target_folder}
                              status={messageGroupingStatuses[idx] || 'pending'}
                              onConfirm={() => handleConfirmGroup(idx, m.pendingGrouping.paths, m.pendingGrouping.target_folder)}
                              onCancel={() => handleCancelGroup(idx)}
                            />
                          )}
                        </div>
                      </div>
                    ))
                  )}

                  {isThinking && (
                    <div className="chat-msg-bubble assistant">
                      <span className="chat-msg-sender">FOLM AI</span>
                      <div className="chat-msg-content typing-bubble">
                        <span className="typing-dot"></span>
                        <span className="typing-dot"></span>
                        <span className="typing-dot"></span>
                      </div>
                    </div>
                  )}
                  <div ref={chatEndRef} />
                </div>

                {/* Input Bar */}
                <div className="chat-input-bar">
                  <input 
                    ref={chatInputRef}
                    type="text"
                    placeholder="Search documents, locate file duplicates, ask details..."
                    value={inputValue}
                    onChange={(e) => setInputValue(e.target.value)}
                    onKeyDown={(e) => e.key === 'Enter' && handleSendMessage()}
                    disabled={isThinking}
                  />
                  <button 
                    className="chat-action-btn send"
                    onClick={() => handleSendMessage()}
                    disabled={isThinking || !inputValue.trim()}
                  >
                    <Search size={16} />
                  </button>
                </div>
              </div>
            </div>
          )}

          {/* TAB 3: MANAGE FOLDERS */}
          {activeTab === 'folders' && (
            <div className="content-pane">
              <div className="pane-header">
                <h2>Registered Folders</h2>
                <p>Register directory roots to index their text contents and track files for semantic searches.</p>
              </div>

              {/* Add folder section */}
              <div className="add-folder-section">
                <span className="add-folder-title">Register New Path</span>
                <div className="add-folder-body">
                  <input 
                    type="text"
                    placeholder="e.g., C:\Users\username\Documents\Notes"
                    value={newRootPath}
                    onChange={(e) => setNewRootPath(e.target.value)}
                    onKeyDown={(e) => e.key === 'Enter' && handleAddRoot()}
                  />
                  {window.__TAURI_INTERNALS__ && (
                    <button className="add-folder-btn add-folder-native-btn" onClick={handleSelectFolderNative}>
                      <FolderPlus size={14} />
                      <span>Browse</span>
                    </button>
                  )}
                  <button className="add-folder-btn" onClick={handleAddRoot} disabled={!newRootPath.trim()}>
                    <span>Add Root</span>
                  </button>
                </div>
              </div>

              {/* Roots List */}
              <div className="folders-list-panel">
                <span className="add-folder-title">Active Folder Paths ({roots.length})</span>
                {roots.length === 0 ? (
                  <div className="folders-empty-state">
                    No folders registered yet. Browse or enter a path above to begin indexing.
                  </div>
                ) : (
                  roots.map((r) => (
                    <div key={r.id} className="folder-row">
                      <div className="folder-row-left">
                        <FolderOpen size={20} className="folder-row-icon" />
                        <div className="folder-row-info">
                          <span className="folder-row-name">{r.display_name}</span>
                          <span className="folder-row-path">{r.path}</span>
                        </div>
                      </div>
                      <button className="folder-delete-btn" onClick={() => handleDeleteRoot(r.id)} title="Unregister Folder">
                        <Trash2 size={15} />
                      </button>
                    </div>
                  ))
                )}
              </div>
            </div>
          )}

          {/* TAB 4: FILE CLEAN-UP TOOLS */}
          {activeTab === 'cleanup' && (
            <div className="content-pane">
              <div className="pane-header">
                <h2>File Clean-up Tools</h2>
                <p>Locate identical file copies matching content hashes or find stale directories.</p>
              </div>

              <div className="tools-subnav">
                <button 
                  className={`tools-tab-btn ${toolsActiveTab === 'duplicates' ? 'active' : ''}`}
                  onClick={() => setToolsActiveTab('duplicates')}
                >
                  Duplicates Check
                </button>
                <button 
                  className={`tools-tab-btn ${toolsActiveTab === 'unused' ? 'active' : ''}`}
                  onClick={() => setToolsActiveTab('unused')}
                >
                  Unused Folders
                </button>
              </div>

              {/* Tools Content 1: Duplicates */}
              {toolsActiveTab === 'duplicates' && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
                  <div className="tool-run-bar">
                    <div>
                      <h4 style={{ fontSize: '14px', marginBottom: '4px' }}>Find Duplicate Files</h4>
                      <p style={{ fontSize: '11px', color: 'var(--text-secondary)' }}>Calculates SHA-256 hashes of all file contents to identify identical redundancy.</p>
                    </div>
                    <button className="tool-run-btn" onClick={loadDuplicates} disabled={loadingTools.duplicates}>
                      <RefreshCw size={14} className={loadingTools.duplicates ? 'spin' : ''} />
                      <span>{loadingTools.duplicates ? 'Analyzing...' : 'Analyze Duplicates'}</span>
                    </button>
                  </div>

                  <div style={{ overflowX: 'auto' }}>
                    {duplicates.length === 0 ? (
                      <div className="folders-empty-state">No duplicates database entries found. Run analysis above.</div>
                    ) : (
                      <table className="tools-results-table">
                        <thead>
                          <tr>
                            <th>File Name</th>
                            <th>Size</th>
                            <th>Modified Date</th>
                            <th>Actions</th>
                          </tr>
                        </thead>
                        <tbody>
                          {duplicates.map((group, groupIdx) => (
                            <React.Fragment key={group.hash || groupIdx}>
                              <tr className="duplicate-group-header">
                                <td colSpan="4">
                                  Duplicate Group: Hash {group.hash?.substring(0, 12)}... ({group.count} files, {(group.files[0]?.size_bytes / 1024).toFixed(1)} KB each)
                                </td>
                              </tr>
                              {group.files.map((file, fileIdx) => (
                                <tr key={fileIdx}>
                                  <td style={{ fontFamily: 'var(--font-mono)', fontSize: '11px' }}>
                                    <span className="file-link" onClick={() => handleOpenFileNative(file.absolute_path)}>
                                      {file.file_name}
                                    </span>
                                    <div style={{ fontSize: '10px', color: 'var(--text-muted)', marginTop: '2px' }}>{file.absolute_path}</div>
                                  </td>
                                  <td>{(file.size_bytes / 1024).toFixed(1)} KB</td>
                                  <td>{new Date(file.fs_modified_at).toLocaleString()}</td>
                                  <td>
                                    <button 
                                      className="folder-delete-btn"
                                      onClick={() => handleOpenFileNative(file.absolute_path)}
                                      title="Open location"
                                    >
                                      <ExternalLink size={13} />
                                    </button>
                                  </td>
                                </tr>
                              ))}
                            </React.Fragment>
                          ))}
                        </tbody>
                      </table>
                    )}
                  </div>
                </div>
              )}

              {/* Tools Content 2: Unused Folders */}
              {toolsActiveTab === 'unused' && (
                <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
                  <div className="tool-run-bar">
                    <div>
                      <h4 style={{ fontSize: '14px', marginBottom: '4px' }}>Stale Folder Analysis</h4>
                      <p style={{ fontSize: '11px', color: 'var(--text-secondary)' }}>Identify folder roots with no file read access logs in specified threshold.</p>
                    </div>
                    
                    <div className="tool-slider-container">
                      <span>Threshold: {unusedDays} days</span>
                      <input 
                        type="range" 
                        min="30" 
                        max="730" 
                        step="30"
                        value={unusedDays} 
                        onChange={(e) => setUnusedDays(Number(e.target.value))} 
                      />
                      <button className="tool-run-btn" onClick={loadUnusedFolders} disabled={loadingTools.unused}>
                        <RefreshCw size={14} className={loadingTools.unused ? 'spin' : ''} />
                        <span>{loadingTools.unused ? 'Searching...' : 'Scan Stale'}</span>
                      </button>
                    </div>
                  </div>

                  <div style={{ overflowX: 'auto' }}>
                    {unusedFolders.length === 0 ? (
                      <div className="folders-empty-state">No stale folder groups detected for {unusedDays} days.</div>
                    ) : (
                      <table className="tools-results-table">
                        <thead>
                          <tr>
                            <th>Folder Name</th>
                            <th>Path</th>
                            <th>Last Accessed</th>
                            <th>Actions</th>
                          </tr>
                        </thead>
                        <tbody>
                          {unusedFolders.map((folder, idx) => (
                            <tr key={idx}>
                              <td style={{ fontWeight: '600' }}>{folder.folder_name}</td>
                              <td style={{ fontFamily: 'var(--font-mono)', fontSize: '11px', color: 'var(--text-secondary)' }}>
                                <span className="file-link" onClick={() => handleOpenFileNative(folder.absolute_path)}>
                                  {folder.absolute_path}
                                </span>
                              </td>
                              <td>{folder.last_accessed_at ? new Date(folder.last_accessed_at).toLocaleDateString() : 'Never'}</td>
                              <td>
                                <button 
                                  className="folder-delete-btn" 
                                  onClick={() => handleOpenFileNative(folder.absolute_path)}
                                  title="Browse Folder"
                                >
                                  <FolderOpen size={13} />
                                </button>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    )}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* TAB 5: SETTINGS */}
          {activeTab === 'settings' && (
            <div className="content-pane">
              <div className="pane-header">
                <h2>Application Settings</h2>
                <p>Customize model identifiers, configure local endpoints, and adjust indexing parameters.</p>
              </div>

              <div className="settings-grid">
                <div className="settings-box">
                  <div className="settings-box-title">Ollama AI Configuration</div>
                  
                  <div className="settings-row">
                    <div className="settings-row-info">
                      <span className="settings-row-name">Ollama Service Endpoint</span>
                      <span className="settings-row-desc">Default API URL where Ollama is served.</span>
                    </div>
                    <div className="settings-row-input">
                      <input type="text" defaultValue="http://localhost:11434" disabled />
                    </div>
                  </div>

                  <div className="settings-row">
                    <div className="settings-row-info">
                      <span className="settings-row-name">Active LLM Model</span>
                      <span className="settings-row-desc">Model used for tool execution reasoning.</span>
                    </div>
                    <div className="settings-row-input">
                      <select defaultValue="qwen3:8b">
                        <option value="qwen3:8b">qwen3:8b (Active)</option>
                        <option value="llama3:8b">llama3:8b</option>
                        <option value="mistral:latest">mistral:latest</option>
                      </select>
                    </div>
                  </div>
                </div>

                <div className="settings-box">
                  <div className="settings-box-title">Vector and Chunking Configuration</div>
                  
                  <div className="settings-row">
                    <div className="settings-row-info">
                      <span className="settings-row-name">Embedding Model</span>
                      <span className="settings-row-desc">Model used to generate vector representations.</span>
                    </div>
                    <div className="settings-row-input">
                      <input type="text" defaultValue="bge-m3" disabled />
                    </div>
                  </div>

                  <div className="settings-row">
                    <div className="settings-row-info">
                      <span className="settings-row-name">Vector Dimensions</span>
                      <span className="settings-row-desc">Dense size representation for similarity searches.</span>
                    </div>
                    <div className="settings-row-input">
                      <input type="text" defaultValue="1024" disabled />
                    </div>
                  </div>
                </div>

                <div className="settings-box">
                  <div className="settings-box-title">Global Shortcut Settings</div>
                  
                  <div className="settings-row">
                    <div className="settings-row-info">
                      <span className="settings-row-name">Toggle Search Overlay</span>
                      <span className="settings-row-desc">Hotkey modifier to trigger visual overlay window.</span>
                    </div>
                    <div className="settings-row-input">
                      <input type="text" defaultValue="Ctrl + Shift + Space" disabled />
                    </div>
                  </div>
                </div>
              </div>
            </div>
          )}
        </main>
      </div>
    </div>
  );
}

const DeleteConfirmCard = ({ paths, status, onConfirm, onCancel }) => {
  return (
    <div className="delete-confirm-card">
      <div className="delete-confirm-title">
        <Trash2 size={14} /> Confirm File Deletion ({paths.length} files)
      </div>
      <div className="delete-confirm-list">
        {paths.map((p, i) => (
          <div key={i} className="delete-confirm-item">{p}</div>
        ))}
      </div>
      {status === 'pending' && (
        <div className="delete-confirm-actions">
          <button className="delete-btn-confirm" onClick={onConfirm}>
            Confirm Deletion
          </button>
          <button className="delete-btn-cancel" onClick={onCancel}>
            Cancel
          </button>
        </div>
      )}
      {status === 'deleting' && (
        <div className="delete-status-msg">
          <RefreshCw size={12} className="animate-spin" /> Deleting files...
        </div>
      )}
      {status === 'success' && (
        <div className="delete-status-msg success">
          <CheckCircle2 size={14} /> Successfully deleted duplicate files.
        </div>
      )}
      {status === 'cancelled' && (
        <div className="delete-status-msg cancelled">
          Deletion cancelled.
        </div>
      )}
      {status === 'error' && (
        <div className="delete-status-msg error">
          <AlertTriangle size={14} /> Failed to delete files. They may be in use by another program.
        </div>
      )}
    </div>
  );
};

const GroupConfirmCard = ({ paths, targetFolder, status, onConfirm, onCancel }) => {
  return (
    <div className="group-confirm-card">
      <div className="group-confirm-title">
        <FolderPlus size={14} /> Confirm File Grouping ({paths.length} files)
      </div>
      <div className="group-confirm-dest">
        Destination: <strong>{targetFolder}</strong>
      </div>
      <div className="delete-confirm-list">
        {paths.map((p, i) => (
          <div key={i} className="delete-confirm-item">{p}</div>
        ))}
      </div>
      {status === 'pending' && (
        <div className="delete-confirm-actions">
          <button className="group-btn-confirm" onClick={onConfirm}>
            Confirm Move
          </button>
          <button className="delete-btn-cancel" onClick={onCancel}>
            Cancel
          </button>
        </div>
      )}
      {status === 'grouping' && (
        <div className="group-status-msg">
          <RefreshCw size={12} className="animate-spin" /> Moving files...
        </div>
      )}
      {status === 'success' && (
        <div className="group-status-msg success">
          <CheckCircle2 size={14} /> Successfully grouped files natively.
        </div>
      )}
      {status === 'cancelled' && (
        <div className="group-status-msg cancelled">
          Grouping cancelled.
        </div>
      )}
      {status === 'error' && (
        <div className="group-status-msg error">
          <AlertTriangle size={14} /> Failed to group some files. Ensure paths are valid.
        </div>
      )}
    </div>
  );
};

export default App;
