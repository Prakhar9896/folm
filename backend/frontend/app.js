const BASE_URL = 'http://localhost:8000';
const chatMessages = document.getElementById('chat-messages');
const searchInput = document.getElementById('search-input');
const suggestions = document.getElementById('suggestions');
let chatHistory = [];

// Focus input on startup
window.addEventListener('DOMContentLoaded', () => {
  searchInput.focus();
});

// ESC key to close/hide spotlight window
window.addEventListener('keydown', (e) => {
  if (e.key === 'Escape') {
    e.preventDefault();
    if (window.pywebview) {
      window.pywebview.api.hide_window();
    }
  }
});

// Input enter trigger
searchInput.addEventListener('keydown', async (e) => {
  if (e.key === 'Enter') {
    const text = searchInput.value.trim();
    if (!text) return;
    
    searchInput.value = '';
    suggestions.style.display = 'none'; // hide suggestions once chat starts
    
    // Add user bubble
    appendMessage(text, 'user');
    chatHistory.push({ role: 'user', content: text });

    // Add thinking loader
    const loaderId = appendLoader();
    
    try {
      const response = await fetch(`${BASE_URL}/chat`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ messages: chatHistory })
      });
      
      removeLoader(loaderId);

      if (response.ok) {
        const data = await response.json();
        appendMessage(data.response, 'assistant');
        chatHistory.push({ role: 'assistant', content: data.response });
      } else {
        const errText = await response.text();
        appendMessage(`Error: ${errText || 'Failed to get response.'}`, 'assistant');
      }
    } catch (err) {
      removeLoader(loaderId);
      appendMessage(`Network Error: ${err.message}`, 'assistant');
    }
  }
});

// Quick suggestion search
function quickSearch(promptText) {
  searchInput.value = promptText;
  searchInput.focus();
  // Trigger Enter
  const event = new KeyboardEvent('keydown', { key: 'Enter' });
  searchInput.dispatchEvent(event);
}

// Helper to append message bubbles
function appendMessage(text, role) {
  const bubble = document.createElement('div');
  bubble.className = `message-bubble ${role}`;
  
  if (role === 'assistant') {
    // Simple basic markdown parser to render lists, bold, and code blocks
    bubble.innerHTML = parseMarkdown(text);
  } else {
    bubble.textContent = text;
  }
  
  chatMessages.appendChild(bubble);
  chatMessages.scrollTop = chatMessages.scrollHeight;
  // Automatically scroll parent container too
  document.querySelector('.chat-workspace').scrollTop = document.querySelector('.chat-workspace').scrollHeight;
}

// Loader bubble
function appendLoader() {
  const id = 'loader-' + Date.now();
  const bubble = document.createElement('div');
  bubble.id = id;
  bubble.className = 'message-bubble assistant thinking-bubble';
  bubble.innerHTML = '<span class="dot"></span><span class="dot"></span><span class="dot"></span>';
  
  chatMessages.appendChild(bubble);
  document.querySelector('.chat-workspace').scrollTop = document.querySelector('.chat-workspace').scrollHeight;
  return id;
}

function removeLoader(id) {
  const loader = document.getElementById(id);
  if (loader) loader.remove();
}

// Simple Markdown parser for client display
function parseMarkdown(text) {
  let html = text;
  
  // Code blocks (```code```)
  html = html.replace(/```([\s\S]*?)```/g, (match, code) => {
    return `<pre><code>${escapeHTML(code.trim())}</code></pre>`;
  });
  
  // Inline code (`code`)
  html = html.replace(/`([^`]+)`/g, (match, code) => {
    return `<code>${escapeHTML(code)}</code>`;
  });
  
  // Bold (**bold**)
  html = html.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>');
  
  // Unordered list items (- item)
  html = html.replace(/^\s*-\s+(.+)$/gm, '<li>$1</li>');
  // Wrap li groups in ul (approximate)
  html = html.replace(/(<li>[\s\S]*?<\/li>)/g, '<ul>$1</ul>');
  // Fix double wrap
  html = html.replace(/<\/ul>\s*<ul>/g, '');

  // Line breaks
  html = html.replace(/\n/g, '<br>');
  
  return html;
}

function escapeHTML(str) {
  return str
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#039;');
}
