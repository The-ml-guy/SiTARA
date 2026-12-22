const $ = id => document.getElementById(id);
const app = document.body;
const state = { wakeWordActive: false, ttsEnabled: true };
const glyphs = {
  down: "m6 9 6 6 6-6",
  back: "M20 12H4m7-7-7 7 7 7",
  plus: "M12 4v16M4 12h16",
  arrow: "M12 20V4m-7 7 7-7 7 7",
  mic: "M9 5a3 3 0 1 1 6 0v7a3 3 0 0 1-6 0ZM5 10v2a7 7 0 0 0 14 0v-2M12 19v3",
  speaker: "M11 4 5.8 8H2v8h3.8l5.2 4zM15 8q4 4 0 8m3-11q7 7 0 14",
  mute: "M11 4 5.8 8H2v8h3.8l5.2 4zM16 9l6 6m0-6-6 6",
  wave: "M2 10v4M6 6v12m4-15v18m4-13v8m4-11v14m4-9v4",
  pulse: "M2 12h5l3-9 4 18 3-9h5",
  settings: "M9 4 10 2h4l1 2 2 1 2.4-.1 2 3.6L20 11v2l1.4 2.5-2 3.6L17 19l-2 1-1 2h-4l-1-2-2-1-2.4.1-2-3.6L4 13v-2L2.6 8.5l2-3.6L7 5z M15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0",
  globe: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M2 12h20M12 2q-8 10 0 20 8-10 0-20",
  camera: "M9 4h6l2 3h3q2 0 2 2v9q0 2-2 2H4q-2 0-2-2V9q0-2 2-2h3z M16 13a4 4 0 1 1-8 0 4 4 0 1 1 8 0",
  clock: "M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0M12 6v6l4 2",
  folder: "M2 6q0-2 2-2h5l3 3h8q2 0 2 2v9q0 2-2 2H4q-2 0-2-2z",
  sliders: "M2 6h5m4 0h11M2 12h12m4 0h4M2 18h5m4 0h11M7 6a2 2 0 1 0 4 0 2 2 0 1 0-4 0M14 12a2 2 0 1 0 4 0 2 2 0 1 0-4 0M7 18a2 2 0 1 0 4 0 2 2 0 1 0-4 0",
  chat: "M6 19 2 22V6q0-3 3-3h14q3 0 3 3v10q0 3-3 3z",
  expand: "M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5",
  memory: "M5 21V5q0-2 2-2h10q2 0 2 2v16l-7-5z",
  history: "M3 4v6h6M3 10a9 9 0 1 1 1 7M12 7v5l4 2",
  window: "M2 4h20v16H2ZM2 9h20",
  spark: "M12 2q1 9 10 10-9 1-10 10Q11 13 2 12 11 11 12 2",
  stop: "M5 5h14v14H5z",
};
function icon(name) {
  return `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${glyphs[name]}"/></svg>`;
}
document.querySelectorAll('[data-icon]').forEach(el => el.outerHTML = icon(el.dataset.icon));

function setAIState(mode, target) {
  app.classList.toggle('busy', mode === 'OVERDRIVE' || mode === 'SYNTHESIZING');
  window.portrait?.setAIState(mode, target);
}
function showChat(visible) {
  app.classList.toggle('chat', visible);
  if (!visible && app.dataset.visual === 'face') window.dispatchEvent(new Event('resize'));
  $('resume').classList.toggle('hidden', visible || !chatMessages.children.length);
  chatMessages.scrollTop = chatMessages.scrollHeight;
}
$('home').onclick = () => showChat(false);
$('resume').onclick = () => showChat(true);
$('btn-maximize-chat').onclick = () => app.classList.toggle('wide');
$('chat-input').oninput = function() {
  this.style.height = 'auto';
  this.style.height = this.scrollHeight + 'px';
};
$('chat-input').onkeydown = e => {
  if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) {
    e.preventDefault();
    $('chat-form').requestSubmit();
  }
};
$('action-menu').addEventListener('beforetoggle', e => {
  if (e.newState !== 'open') return;
  const rect = $('actions').getBoundingClientRect();
  $('action-menu').style.left = Math.max(8, rect.left - 8) + 'px';
  $('action-menu').style.bottom = (innerHeight - rect.top + 16) + 'px';
});
document.querySelectorAll('[data-prompt]').forEach(button => {
  button.onclick = () => {
    $('action-menu').hidePopover();
    const prompt = button.dataset.prompt;
    if (!prompt.endsWith(' ')) return sendGoalStream(prompt);
    chatInput.value = prompt + chatInput.value;
    chatInput.focus();
    chatInput.oninput();
  };
});

function loadScript(url) {
  return new Promise((resolve, reject) => {
    const script = document.createElement('script');
    script.onload = resolve;
    script.onerror = reject;
    script.src = url;
    document.head.appendChild(script);
  });
}
async function selectVisual(mode) {
  if (app.dataset.visual === mode) return;
  const face = mode === 'face';
  const faceButton = document.querySelector('[data-mode="face"]');
  faceButton.disabled = true;
  try {
    if (face && app.classList.contains('chat')) showChat(false);
    if (face && !window.THREE) await loadScript('https://cdnjs.cloudflare.com/ajax/libs/three.js/r128/three.min.js');
    if (face && !window.startPortrait) await loadScript('portrait.js');
    app.dataset.visual = mode;
    if (face) {
      if (window.portrait) window.portrait.animate();
      else startPortrait();
      window.dispatchEvent(new Event('resize'));
    }
    $('face-options').hidden = !face;
    $('aura-options').hidden = face;
    document.querySelectorAll('[data-mode]').forEach(btn => btn.setAttribute('aria-pressed', btn.dataset.mode === mode));
    localStorage.setItem('sitara-visual', mode);
  } catch {
    app.dataset.visual = 'aura';
    showToast('Particle face needs WebGL and a connection to load Three.js.');
  } finally {
    faceButton.disabled = false;
  }
}
document.querySelectorAll('[data-mode]').forEach(btn => btn.onclick = () => selectVisual(btn.dataset.mode));
    const API_BASE = window.location.origin;

    function getAuthToken() {
      return localStorage.getItem('sitara_api_token') || '';
    }

    function authHeaders(extra = {}) {
      const headers = { ...extra };
      const token = getAuthToken();
      if (token) headers['Authorization'] = `Bearer ${token}`;
      return headers;
    }

    async function apiFetch(path, options = {}) {
      const merged = {
        ...options,
        headers: authHeaders(options.headers || {})
      };
      let res = await fetch(`${API_BASE}${path}`, merged);
      if (res.status === 401) {
        const entered = window.prompt('Enter SiTARA API Token (from .env):', getAuthToken());
        if (entered && entered.trim()) {
          localStorage.setItem('sitara_api_token', entered.trim());
          res = await fetch(`${API_BASE}${path}`, {
            ...options,
            headers: authHeaders(options.headers || {})
          });
        }
      }
      return res;
    }

    function showToast(msg) {
      const box = document.getElementById('toast-box');
      document.getElementById('toast-text').textContent = msg;
      box.classList.remove('opacity-0', '-translate-y-2');
      box.classList.add('opacity-100', 'translate-y-0');
      clearTimeout(box._timer);
      box._timer = setTimeout(() => {
        box.classList.add('opacity-0', '-translate-y-2');
        box.classList.remove('opacity-100', 'translate-y-0');
      }, 2400);
    }

    const chatForm = document.getElementById('chat-form');
    const chatInput = document.getElementById('chat-input');
    const chatMessages = document.getElementById('chat-messages');
    const compact = matchMedia('(max-width: 680px)');
    function updatePlaceholder() {
      chatInput.placeholder = compact.matches ? 'Ask SiTARA…' : 'Ask anything or give a command…';
    }
    compact.addEventListener('change', updatePlaceholder);
    updatePlaceholder();
    const typingIndicator = document.getElementById('typing-indicator');
    function escapeHtml(str) {
      return str.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
    }

    function appendMessage(sender, text, isUser = false) {
      showChat(true);
      const msgDiv = document.createElement('div');
      msgDiv.className = isUser ? 'message mine' : 'message';
      msgDiv.innerHTML = `<div class="flex justify-between"><span>${escapeHtml(sender)}</span><button type="button" class="copy-msg-btn">Copy</button></div><span class="msg-body">${escapeHtml(text)}</span>`;
      const bodySpan = msgDiv.querySelector('.msg-body');
      msgDiv.querySelector('.copy-msg-btn').addEventListener('click', async () => {
        try {
          await navigator.clipboard.writeText(bodySpan.textContent || '');
          showToast('COPIED TO CLIPBOARD');
        } catch {
          showToast('COPY FAILED');
        }
      });
      chatMessages.appendChild(msgDiv);
      chatMessages.scrollTop = chatMessages.scrollHeight;
      return bodySpan;
    }

    const shownCaptures = new Set();
    function showCapture(id, repeat = false) {
      if (!/^[a-f0-9]{32}$/.test(id) || (!repeat && shownCaptures.has(id))) return;
      if (!['localhost', '127.0.0.1', '[::1]'].includes(location.hostname)) return;
      shownCaptures.add(id);
      const body = appendMessage('Browser screenshot', 'Loading preview…');
      const image = new Image();
      image.alt = 'Captured Chromium page';
      image.onload = () => {
        const download = document.createElement('a');
        download.href = image.src;
        download.download = 'browser-' + id.slice(0, 8) + '.png';
        download.textContent = 'Download PNG';
        body.replaceChildren(image, download);
        chatMessages.scrollTop = chatMessages.scrollHeight;
      };
      image.onerror = () => {
        shownCaptures.delete(id);
        body.textContent = 'Preview unavailable or expired. Please capture the page again.';
      };
      image.src = '/browser-capture/' + id;
    }

    async function sendGoalStream(goalText) {
      const text = goalText.trim();
      if (!text || chatForm.classList.contains('sending')) return;
      chatForm.classList.add('sending');
      chatInput.style.height = '';
      appendMessage('You', text, true);
      chatInput.value = '';

      typingIndicator.classList.remove('hidden');
      setAIState('SYNTHESIZING', 0.42);

      if (/^(?:where (?:is|was)|show(?: me)?|display|open) (?:the |my )?(?:last |latest |captured |browser )*(?:png|screenshot|image)[?.!]*$/i.test(text)) {
        try {
          const response = await apiFetch('/status');
          if (!response.ok) throw Error();
          const id = (await response.json()).browser_capture;
          if (id) showCapture(id, true);
          else appendMessage('SiTARA', 'No browser screenshot is available in memory. Capture the page again.');
        } catch {
          appendMessage('SiTARA', 'Could not retrieve the browser screenshot.');
        } finally {
          typingIndicator.classList.add('hidden');
          chatForm.classList.remove('sending');
          setAIState('SOLID');
        }
        return;
      }
      const bodySpan = appendMessage('SiTARA', '', false);

      try {
        const res = await apiFetch('/stream', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ goal: text })
        });
        if (!res.ok || !res.body) throw new Error(`HTTP ${res.status}`);

        const reader = res.body.getReader();
        const decoder = new TextDecoder();
        let buffer = '';
        let fullText = '';

        while (true) {
          const { value, done } = await reader.read();
          if (done) break;
          buffer += decoder.decode(value, { stream: true });
          const lines = buffer.split('\n');
          buffer = lines.pop() || '';
          for (const line of lines) {
            if (!line.startsWith('data: ')) continue;
            try {
              const evt = JSON.parse(line.slice(6));
              if (evt.type === 'token' || evt.type === 'busy') {
                fullText += evt.content;
                bodySpan.textContent = fullText;
                chatMessages.scrollTop = chatMessages.scrollHeight;
              }
            } catch {}
          }
        }
        setAIState('SOLID');

      } catch (err) {
        bodySpan.textContent = `Connection error: ${err.message}`;
        setAIState('LIQUID');
      } finally {
        typingIndicator.classList.add('hidden');
        chatForm.classList.remove('sending');

        pollStatus();
      }
    }

    chatForm.addEventListener('submit', (e) => {
      e.preventDefault();
      if (window.liveSession?.ask(chatInput.value)) {
        chatInput.value = '';
        return;
      }
      sendGoalStream(chatInput.value);
    });
    let stopVersion = 0;
    async function emergencyStop() {
      window.liveSession?.end();
      stopVersion++;
      try {
        const response = await apiFetch('/stop', { method: 'POST' });
        if (!response.ok) throw Error();
  
        setAIState('LIQUID');
        showToast('Stop requested');
        pollStatus();
      } catch {
        showToast('STOP FAILED // BACKEND OFFLINE');
      }
    }
    document.getElementById('btn-emergency-stop').addEventListener('click', emergencyStop);
    document.getElementById('btn-banner-stop').addEventListener('click', emergencyStop);

    // Voice Controls
    const btnWake = document.getElementById('btn-wakeword');
    
    btnWake.addEventListener('click', async () => {
      const endpoint = state.wakeWordActive ? '/voice/stop' : '/voice/start';
      try {
        const res = await apiFetch(endpoint, { method: 'POST' });
        const data = await res.json();
        if (!res.ok || data.status === 'error') throw Error();
        state.wakeWordActive = !!data.listening;
        btnWake.setAttribute('aria-pressed', state.wakeWordActive);


        showToast(state.wakeWordActive ? 'Listening for “Hey Tara”' : 'Wake word paused');
      } catch { showToast('VOICE ENGINE UNAVAILABLE'); }
    });

    const mic = $('btn-listen-once');
    const voiceLabels = {
      wake_detected: 'Ready', listening: 'Listening…', transcribing: 'Transcribing…',
      thinking: 'Thinking…', speaking: 'Speaking…', waiting_reply: 'Listening for a follow-up…'
    };
    function renderVoice(voice) {
      const label = voiceLabels[voice?.state];
      $('voice-progress').textContent = label || '';
      $('voice-progress').classList.toggle('hidden', !label);
      mic.setAttribute('aria-busy', !!label);
      mic.title = voice?.decode_ms != null
        ? `Last transcription took ${voice.decode_ms} ms` : 'Speak to SiTARA';
      app.classList.toggle('executing', !!label || !!lastActiveGoal);
    }
    mic.addEventListener('click', async () => {
      if (chatForm.classList.contains('sending')) return;
      const version = stopVersion;
      mic.disabled = true;
      renderVoice({state: 'listening'});
      setAIState('SYNTHESIZING', 0.35);
      try {
        const res = await apiFetch('/voice/listen_once', {
          method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}'
        });
        const data = await res.json();
        if (version !== stopVersion) return;
        if (!res.ok) throw Error();
        if (data.transcription) {
          sendGoalStream(data.transcription);
        } else {
          setAIState('SOLID');
          showToast('NO SPEECH DETECTED');
        }
      } catch { setAIState('SOLID'); showToast('STT UNAVAILABLE'); }
      finally { mic.disabled = false; pollStatus(); }
    });

    const btnTts = document.getElementById('btn-tts');

    function displaySpeech(enabled) {
      state.ttsEnabled = enabled;
      if (!enabled) window.liveSession?.silence();
      btnTts.setAttribute('aria-pressed', enabled);
      btnTts.innerHTML = icon(enabled ? 'speaker' : 'mute');
      btnTts.title = enabled ? 'Mute replies' : 'Enable spoken replies';
    }
    btnTts.onclick = async () => {
      btnTts.disabled = true;
      try {
        const enabled = !state.ttsEnabled;
        const res = await apiFetch('/api/settings', {
          method:'POST', headers:{'Content-Type':'application/json'},
          body:JSON.stringify({tts_engine:enabled ? 'piper' : 'browser'})
        });
        if (!res.ok) throw Error();
        displaySpeech(enabled);
        showToast(enabled ? 'Spoken replies on' : 'Spoken replies muted');
      } catch { showToast('Could not update voice settings'); }
      finally { btnTts.disabled = false; }
    };
    function setConnection(online) {
      $('connection').classList.toggle('online', online);
      $('connection').textContent = online ? 'System online' : 'Reconnecting';
    }
    // Status Polling
    let lastActiveGoal = null;
    let liveRevision = 0;
    const question = $('task-question');
    const answer = $('question-answer');
    const proceed = $('question-continue');
    let pendingQuestion = null;
    function displayQuestion(req) {
      if (!req) {
        pendingQuestion = null;
        if (question.open) question.close();
        return;
      }
      if (pendingQuestion?.id === req.id) return;
      pendingQuestion = req;
      $('question-title').textContent = req.question;
      $('question-context').textContent = req.context || 'I’ll continue from this step once you reply.';
      $('question-error').textContent = '';
      answer.value = '';
      answer.hidden = !!req.choices.length;
      proceed.disabled = true;
      $('question-cancel').disabled = false;
      const options = $('question-options');
      options.replaceChildren();
      for (const choice of req.choices) {
        const button = document.createElement('button');
        button.type = 'button';
        button.textContent = choice;
        button.setAttribute('aria-pressed', 'false');
        button.onclick = () => {
          for (const el of options.children) el.setAttribute('aria-pressed', String(el === button));
          answer.value = choice;
          proceed.disabled = false;
        };
        options.appendChild(button);
      }
      if (!question.open) question.showModal();
      (options.firstElementChild || answer).focus();
    }
    answer.oninput = () => { proceed.disabled = !answer.value.trim(); };
    async function submitQuestion(action) {
      const req = pendingQuestion;
      if (!req || $('question-cancel').disabled) return;
      $('question-cancel').disabled = proceed.disabled = true;
      try {
        const response = await apiFetch('/goal/question/' + encodeURIComponent(req.id), {
          method:'POST', headers:{'Content-Type':'application/json'},
          body:JSON.stringify({action, answer:answer.value.trim()})
        });
        if (!response.ok) throw Error();
        if (pendingQuestion === req) displayQuestion(null);
        pollStatus();
      } catch {
        if (pendingQuestion !== req) return;
        $('question-error').textContent = 'Couldn’t send your reply. Please try again.';
        $('question-cancel').disabled = false;
        proceed.disabled = !answer.value.trim();
        pollStatus();
      }
    }
    $('question-form').onsubmit = e => { e.preventDefault(); if (!proceed.disabled) submitQuestion('continue'); };
    $('question-cancel').onclick = () => submitQuestion('cancel');
    question.oncancel = e => { e.preventDefault(); submitQuestion('cancel'); };
    let stepLabel = '';
    async function pollStatus() {
      const revision = liveRevision;
      try {
        const res = await fetch(`${API_BASE}/status`, { headers: authHeaders() });
        if (!res.ok) throw Error();
        const data = await res.json();
        setConnection(true);
        if (revision !== liveRevision) return;
        if (data.browser_capture) showCapture(data.browser_capture);
        displayQuestion(data.pending_question);
        if (data.pending_approvals?.length) showApprovalBanner(data.pending_approvals[0]);
        else if (activeApprovalId && data.pending_approvals) hideApprovalBanner();

        const llm = data.llm || {};
        const modelName = llm.model?.split('/').pop() || llm.provider || 'Choose model';
        $('llm-subtitle').textContent = modelName === 'gemma-4-e4b' ? 'Gemma 4 E4B' : modelName;
        $('llm-subtitle').parentElement.title = [llm.provider, llm.model].filter(Boolean).join(' · ');

        const mem = data.memory?.long_term || {};
        document.getElementById('telemetry-memory').textContent =
          `${mem.skills_count ?? 0} skills · ${mem.vector_stats?.total_vectors ?? 0} vec`;

        const states = data.agent_states || {};
        const workingAgent = Object.entries(states).find(([, v]) => v && v !== 'idle');
        document.getElementById('telemetry-agent').textContent =
          workingAgent ? workingAgent[0].toUpperCase() : 'IDLE';

        const banner = document.getElementById('active-goal-banner');
        if (data.active_goal) {
          banner.classList.remove('hidden');
          if (data.active_goal !== lastActiveGoal) stepLabel = '';
          $('active-goal-text').textContent = stepLabel || data.active_goal;
          if (!lastActiveGoal) setAIState('OVERDRIVE');
        } else {
          banner.classList.add('hidden');
          if (lastActiveGoal) {
            setAIState('SOLID');
            const msgs = data.memory?.short_term || [];
            const lastAssistant = [...msgs].reverse().find(m => m.role === 'assistant');
            if (lastAssistant && lastAssistant.content) {
              appendMessage('Task result', lastAssistant.content, false);
            }
          }
        }
        lastActiveGoal = data.active_goal;
        renderVoice(data.voice);

        const listening = !!data.voice?.wake_word_listening;
        state.wakeWordActive = listening;
        btnWake.setAttribute('aria-pressed', state.wakeWordActive);



        // Update Drawer if open
        if (!drawer.classList.contains('translate-x-full')) {
          renderDrawerTelemetry(data);
        }
      } catch { setConnection(false); }
    }
    setInterval(pollStatus, 4000);
    pollStatus();
    loadSettings();

    // Real-time WebSocket Event Bus (/ws)
    let activeApprovalId = null;
    function showApprovalBanner(req) {
      activeApprovalId = req.id;
      document.getElementById('approval-detail').textContent = `${req.action}: ${req.detail}`;
      document.getElementById('approval-banner').classList.remove('hidden');
    }
    function hideApprovalBanner() {
      activeApprovalId = null;
      document.getElementById('approval-banner').classList.add('hidden');
    }
    document.getElementById('btn-approve-req').addEventListener('click', async () => {
      if (!activeApprovalId) return;
      await apiFetch(`/api/approvals/${activeApprovalId}/approve`, { method: 'POST' });
      hideApprovalBanner();
      showToast('ACTION APPROVED');
    });
    document.getElementById('btn-deny-req').addEventListener('click', async () => {
      if (!activeApprovalId) return;
      await apiFetch(`/api/approvals/${activeApprovalId}/deny`, { method: 'POST' });
      hideApprovalBanner();
      showToast('ACTION DENIED');
    });

    function connectWebSocket() {
      const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      const token = getAuthToken();
      const wsUrl = `${proto}//${window.location.host}/ws${token ? `?token=${encodeURIComponent(token)}` : ''}`;
      try {
        const ws = new WebSocket(wsUrl);
        ws.onmessage = (event) => {
          try {
            const msg = JSON.parse(event.data);
            if (msg.type === 'browser_capture') showCapture(msg.data.id);
            else if (msg.type === 'task_question') {
              liveRevision++;
              displayQuestion(msg.data);
            } else if (msg.type === 'question_resolved') {
              liveRevision++;
              if (pendingQuestion?.id === msg.data.id) displayQuestion(null);
            } else if (msg.type === 'approval_request') showApprovalBanner(msg.data);
            else if (msg.type === 'approval_resolved') hideApprovalBanner();
            else if (msg.type === 'voice_state') {
              liveRevision++;
              renderVoice(msg.data);
            } else if (msg.type === 'task_started') {
              liveRevision++;
              lastActiveGoal = msg.data.goal;
              stepLabel = '';
              $('active-goal-text').textContent = lastActiveGoal;
              $('active-goal-banner').classList.remove('hidden');
              setAIState('OVERDRIVE');
            } else if (msg.type === 'desktop_step' || msg.type === 'desktop_action') {
              liveRevision++;
              const d = msg.data;
              const detail = msg.type === 'desktop_step'
                ? `Reading ${d.window || 'window'} · ${d.observe_ms} ms`
                : `${d.tool.replaceAll('_', ' ')} · ${d.status} · ${d.elapsed_ms} ms elapsed`;
              stepLabel = `Step ${d.step} · ${detail}`;
              $('active-goal-text').textContent = stepLabel;
            }
            else if (msg.type === 'task_complete') {
              liveRevision++;
              $('active-goal-banner').classList.add('hidden');
              setAIState('SOLID');
              lastActiveGoal = null;
              if (msg.data?.message) appendMessage('Task result', msg.data.message, false);
              pollStatus();
            }
          } catch {}
        };
        ws.onclose = () => setTimeout(connectWebSocket, 4000);
      } catch {}
    }
    connectWebSocket();

    // =========================================================================
    // 6. SYSTEM CONSOLE DRAWER (Agents, Logs, Skills, Scheduler, Settings)
    // =========================================================================
    const drawer = document.getElementById('system-drawer');

    let codeTimer;
    async function phoneAction(action) {
      const output = $('phone-message');
      clearTimeout(codeTimer);
      output.textContent = '';
      try {
        const scope = action === 'pair' && $('phone-commands').checked ? '?commands=true' : '';
        const response = await apiFetch('/api/phone/' + action + scope, {
          method: 'POST', headers: {'X-SiTARA-Desktop': '1'}
        });
        const result = await response.json();
        output.textContent = result.code ? result.code + (scope ? ' · Files + AI' : ' · Files only') + ' · 2 min' : result.message || result.detail;
        if (result.code) codeTimer = setTimeout(() => output.textContent = '', 120000);
      } catch { output.textContent = 'Cannot reach the laptop service.'; }
    }
    $('pair-phone').onclick = () => phoneAction('pair');
    $('revoke-phone').onclick = () => phoneAction('revoke');
    function closeDrawer() {
      $('phone-message').textContent = '';
      drawer.classList.add('translate-x-full');
      drawer.inert = true;
      document.querySelectorAll('header,main,footer').forEach(el => el.inert = false);
      app.classList.remove('panel-open');
      lastTrigger?.focus();
    }
    let lastTrigger;
    document.querySelectorAll('[data-open]').forEach(btn => btn.onclick = () => {
      lastTrigger = btn;
      drawer.inert = false;
      document.querySelectorAll('header,main,footer').forEach(el => el.inert = true);
      drawer.classList.remove('translate-x-full');
      app.classList.add('panel-open');
      drawer.querySelector(`[data-tab="${btn.dataset.open}"]`).click();
      $('btn-close-drawer').focus();
      pollStatus();
      loadSkillsAndScheduler();
      loadSettings();
    });
    $('scrim').onclick = closeDrawer;
    $('btn-close-drawer').onclick = closeDrawer;
    window.addEventListener('keydown', e => {
      if (e.key === 'Escape' && !drawer.inert) closeDrawer();
    });
    document.querySelectorAll('.drawer-tab').forEach(tab => {
      tab.addEventListener('click', () => {
        document.querySelectorAll('.drawer-tab').forEach(t => {
          t.classList.remove('active', 'bg-cyan-500/20', 'text-cyan-200', 'border', 'border-cyan-400/30');
          t.classList.add('bg-white/5', 'text-slate-400');
        });
        tab.classList.add('active', 'bg-cyan-500/20', 'text-cyan-200', 'border', 'border-cyan-400/30');
        tab.classList.remove('bg-white/5', 'text-slate-400');
        document.querySelectorAll('.drawer-panel').forEach(p => p.classList.add('hidden'));
        document.getElementById(`tab-${tab.dataset.tab}`).classList.remove('hidden');
        if (tab.dataset.tab === 'files') loadDownloads();
      });
    });

    let currentDownloadsSubpath = '';

    function formatBytes(bytes) {
      if (!bytes) return '0 B';
      if (bytes < 1024) return `${bytes} B`;
      if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
      return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
    }

    async function loadDownloads(subpath = currentDownloadsSubpath) {
      currentDownloadsSubpath = subpath || '';
      const listEl = document.getElementById('drawer-downloads-list');
      const labelEl = document.getElementById('downloads-path-label');
      const upBtn = document.getElementById('btn-downloads-up');
      const q = (document.getElementById('downloads-search')?.value || '').trim();
      labelEl.textContent = currentDownloadsSubpath ? `Downloads/${currentDownloadsSubpath}` : 'Downloads/';
      upBtn.classList.toggle('hidden', !currentDownloadsSubpath);

      try {
        const params = new URLSearchParams();
        if (currentDownloadsSubpath) params.set('subpath', currentDownloadsSubpath);
        if (q) params.set('q', q);
        const res = await apiFetch(`/api/files/downloads?${params.toString()}`);
        const data = await res.json();
        const entries = data.entries || [];
        if (!entries.length) {
          listEl.innerHTML = '<div class="text-slate-500">No files found.</div>';
          return;
        }
        listEl.innerHTML = entries.map(e => {
          const safeRel = escapeHtml(e.relative_path);
          const safeName = escapeHtml(e.name);
          if (e.is_dir) {
            return `<div class="rounded-xl bg-black/40 border border-white/10 px-2.5 py-2 flex items-center justify-between gap-2">
              <button onclick="loadDownloads('${safeRel}')" class="text-left truncate text-amber-300 hover:underline font-mono-tech">📁 ${safeName}/</button>
              <span class="text-[10px] text-slate-500 font-mono-tech">DIR</span>
            </div>`;
          }
          return `<div class="rounded-xl bg-black/40 border border-white/10 px-2.5 py-2 flex items-center justify-between gap-2">
            <div class="min-w-0">
              <div class="truncate text-slate-200">${safeName}</div>
              <div class="text-[10px] text-slate-500 font-mono-tech">${formatBytes(e.size_bytes)}</div>
            </div>
            <button onclick="downloadFromDownloads('${safeRel}', '${safeName}')" class="shrink-0 px-2 py-1 rounded-lg bg-cyan-500/20 border border-cyan-400/30 text-cyan-200 font-mono-tech text-[10px] hover:bg-cyan-500/30">GET</button>
          </div>`;
        }).join('');
      } catch (err) {
        listEl.innerHTML = `<div class="text-rose-400">Failed to load Downloads: ${escapeHtml(err.message || 'error')}</div>`;
      }
    }

    window.loadDownloads = loadDownloads;
    window.downloadFromDownloads = async (relPath, fileName) => {
      try {
        const res = await apiFetch(`/api/files/downloads/download?path=${encodeURIComponent(relPath)}`);
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        const blob = await res.blob();
        const url = URL.createObjectURL(blob);
        const a = document.createElement('a');
        a.href = url;
        a.download = fileName;
        document.body.appendChild(a);
        a.click();
        a.remove();
        URL.revokeObjectURL(url);
      } catch (err) {
        showToast(`Download failed: ${err.message}`);
      }
    };

    document.getElementById('btn-downloads-refresh').addEventListener('click', () => loadDownloads());
    document.getElementById('btn-downloads-up').addEventListener('click', () => {
      const parts = currentDownloadsSubpath.split('/').filter(Boolean);
      parts.pop();
      loadDownloads(parts.join('/'));
    });
    document.getElementById('downloads-search').addEventListener('input', () => loadDownloads());

    function renderDrawerTelemetry(data) {
      const agentsEl = document.getElementById('drawer-agent-states');
      agentsEl.innerHTML = Object.entries(data.agent_states || {}).map(([k, v]) => {
        const active = v && v !== 'idle';
        return `<div class="rounded-xl px-3 py-2 border ${active ? 'border-cyan-400/40 bg-cyan-500/15 text-cyan-200' : 'border-white/10 bg-white/5 text-slate-300'} flex justify-between font-mono-tech">
          <span>${escapeHtml(k)}</span><span>${escapeHtml(String(v))}</span>
        </div>`;
      }).join('');

      const nodes = data.task_graph?.nodes || data.task_graph || {};
      const nodeList = Object.values(nodes);
      document.getElementById('drawer-task-graph').innerHTML = nodeList.length
        ? nodeList.map(n => `<div class="rounded-lg bg-black/40 border border-white/10 px-2.5 py-1.5">[${escapeHtml(n.status || 'pending')}] ${escapeHtml(n.agent || '')}: ${escapeHtml(n.description || '')}</div>`).join('')
        : 'No active subtasks.';

      document.getElementById('drawer-logs').textContent = (data.logs || []).slice(-30).join('\n') || 'No logs yet.';
      document.getElementById('drawer-tool-logs').textContent = (data.tool_logs || []).map(l => JSON.stringify(l)).join('\n') || 'No tool calls yet.';
    }

    document.getElementById('btn-refresh-screen').addEventListener('click', () => {
      const img = document.getElementById('drawer-screenshot');
      img.src = `${API_BASE}/screenshot?t=${Date.now()}`;
      img.classList.remove('hidden');
    });

    async function loadSkillsAndScheduler() {
      try {
        const [skRes, schRes] = await Promise.all([
          apiFetch('/api/skills'), apiFetch('/api/scheduler/tasks')
        ]);
        const sk = await skRes.json();
        document.getElementById('drawer-skills-list').innerHTML = (sk.skills || []).length
          ? sk.skills.map(s => `<div class="rounded-xl bg-black/40 border border-white/10 p-2.5"><div class="font-mono-tech text-cyan-300">${escapeHtml(s.name)}</div><div class="text-slate-400 text-[11px]">${escapeHtml(s.description || '')}</div></div>`).join('')
          : '<div class="text-slate-500">No learned skills yet.</div>';

        const sch = await schRes.json();
        document.getElementById('drawer-scheduler-list').innerHTML = (sch.tasks || []).length
          ? sch.tasks.map(t => `<div class="rounded-xl bg-black/40 border border-white/10 p-2 flex justify-between items-center"><span class="truncate pr-2">${escapeHtml(t.goal)}</span><button onclick="cancelTask('${escapeHtml(t.id)}')" class="text-rose-400 font-mono-tech text-[10px]">DEL</button></div>`).join('')
          : '<div class="text-slate-500">No scheduled tasks.</div>';
      } catch {}
    }

    window.cancelTask = async (id) => {
      await apiFetch(`/api/scheduler/tasks/${id}`, { method: 'DELETE' });
      loadSkillsAndScheduler();
    };

    document.getElementById('scheduler-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const goal = document.getElementById('sched-goal').value.trim();
      const delay = parseFloat(document.getElementById('sched-delay').value || '60');
      if (!goal) return;
      await apiFetch('/api/scheduler/schedule', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ goal, trigger_type: 'once', delay_seconds: delay })
      });
      document.getElementById('sched-goal').value = '';
      loadSkillsAndScheduler();
      showToast('TASK SCHEDULED');
    });

    let savedSettings = {};
    const cloudSwitch = $('cfg-cloud');
    const providerMenu = $('cfg-provider');
    const isLocal = provider => ['lmstudio', 'ollama'].includes(provider);
    const preferred = { cloud: 'vertex', local: 'lmstudio' };
    function syncProviders() {
      for (const option of providerMenu.options) {
        option.hidden = option.disabled = isLocal(option.value) === cloudSwitch.checked;
      }
      providerMenu.value = preferred[cloudSwitch.checked ? 'cloud' : 'local'];
      selectProvider();
    }
    cloudSwitch.addEventListener('change', syncProviders);
    function selectProvider() {
      const provider = document.getElementById('cfg-provider').value;
      const local = isLocal(provider);
      preferred[local ? 'local' : 'cloud'] = provider;
      const key = document.getElementById('cfg-apikey');
      key.value = '';
      key.disabled = local;
      key.placeholder = provider === 'vertex' ? 'Paste Vertex Express Mode API key' : local ? 'No key needed' : 'API key';
      document.getElementById('cfg-model').value = savedSettings[provider + '_model'] || '';
      document.getElementById('cfg-key-status').textContent = local
        ? 'Local inference · ' + savedSettings[provider + '_url']
        : savedSettings[provider + '_api_key_masked'] || 'No saved key';
    }
    document.getElementById('cfg-provider').addEventListener('change', selectProvider);
    async function loadSettings() {
      try {
        const res = await apiFetch('/api/settings');
        const cfg = await res.json();
        const active = cfg.llm_provider || 'gemini';
        cloudSwitch.checked = !isLocal(active);
        preferred[cloudSwitch.checked ? 'cloud' : 'local'] = active;
        $('cfg-voice-mode').value = cfg.fast_dialogue_mode === false ? 'standard' : 'fast';
        savedSettings = cfg;
        displaySpeech(cfg.tts_engine === 'piper');
        syncProviders();
      } catch {}
    }

    document.getElementById('settings-form').addEventListener('submit', async (e) => {
      e.preventDefault();
      const provider = document.getElementById('cfg-provider').value;
      const model = document.getElementById('cfg-model').value.trim();
      const apiKey = document.getElementById('cfg-apikey').value.trim();
      const payload = { llm_provider: provider, fast_dialogue_mode: $('cfg-voice-mode').value === 'fast' };
      if (model) payload[`${provider}_model`] = model;
      if (apiKey) payload[`${provider}_api_key`] = apiKey;
      const saved = await apiFetch('/api/settings', {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload)
      });
      if (!saved.ok) return showToast('Could not save settings');
      document.getElementById('cfg-apikey').value = '';
      showToast('SETTINGS SAVED');
      loadSettings(); pollStatus();
    });

    document.getElementById('btn-test-llm').addEventListener('click', async () => {
      showToast('TESTING LLM...');
      const res = await apiFetch('/api/settings/test-llm', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          provider: document.getElementById('cfg-provider').value,
          model: document.getElementById('cfg-model').value.trim(),
          api_key: document.getElementById('cfg-apikey').value.trim()
        })
      });
      const data = await res.json();
      showToast(data.status === 'success' ? `LLM OK (${data.latency_ms}ms)` : `LLM ERROR: ${data.message}`);
    });

    if (localStorage.getItem('sitara-visual') === 'face') selectVisual('face');

