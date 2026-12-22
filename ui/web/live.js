(() => {
  const panel = $('live-panel'), start = $('live-start'), status = $('live-state');
  const caption = $('live-caption');
  const stopTracks = stream => stream?.getTracks().forEach(track => track.stop());
  const idle = 'Screen shared · Listening';

  async function begin() {
    if (window.liveSession) return;
    const video = document.createElement('video');
    const canvas = document.createElement('canvas');
    const ctx = canvas.getContext('2d', {willReadFrequently: true});
    let screen, input, socket, audio, worklet, interval, ping, lastFrame;
    let turn = 0, ended = false, speaking = false, ready = false, recording = false;
    let playQueue = Promise.resolve(), playing;
    function silence() {
      if (playing) playing.stop();
      playing = null;
      speaking = false;
      playQueue = Promise.resolve();
    }
    function end(reason) {
      if (ended) return;
      ended = true;
      ready = false;
      clearInterval(interval);
      clearInterval(ping);
      silence();
      socket?.close();
      worklet?.disconnect();
      audio?.close();
      video.srcObject = null;
      stopTracks(screen);
      stopTracks(input);
      canvas.width = 0;
      lastFrame = null;
      caption.textContent = '';
      panel.hidden = true;
      start.hidden = mic.hidden = btnWake.disabled = false;
      window.liveSession = null;
      if (reason) showToast(reason);
    }
    function capture() {
      if (ended || socket.readyState !== 1 || !video.videoWidth || socket.bufferedAmount > 300000) return;
      const scale = Math.min(1, 1152 / video.videoWidth, 768 / video.videoHeight);
      canvas.width = Math.round(video.videoWidth * scale);
      canvas.height = Math.round(video.videoHeight * scale);
      ctx.drawImage(video, 0, 0, canvas.width, canvas.height);
      const frame = canvas.toDataURL('image/jpeg', 0.72);
      if (frame !== lastFrame && frame.length <= 900000) {
        socket.send(frame);
        lastFrame = frame;
      }
    }
    function interrupt() {
      turn++;
      silence();
      socket.send('interrupt');
      status.textContent = 'Screen shared · Hearing you…';
    }
    function ask(text) {
      if (!ready || recording || !text.trim() || text.length > 2000) {
        showToast('Wait for the microphone or enter a shorter question');
        return true;
      }
      interrupt();
      capture();
      socket.send('ask:' + text.trim());
      status.textContent = 'Screen shared · Thinking…';
      return true;
    }
    async function play(msg) {
      if (ended || msg.turn !== turn || !state.ttsEnabled) return;
      const bytes = Uint8Array.from(atob(msg.wav), c => c.charCodeAt(0));
      const buffer = await audio.decodeAudioData(bytes.buffer);
      if (ended || msg.turn !== turn || !state.ttsEnabled) return;
      const source = audio.createBufferSource();
      source.buffer = buffer;
      source.connect(audio.destination);
      playing = source;
      speaking = true;
      status.textContent = 'Screen shared · Speaking and listening';
      return new Promise(resolve => {
        source.onended = () => {
          if (playing === source) {
            playing = null;
            speaking = false;
            status.textContent = idle;
          }
          resolve();
        };
        source.start();
      });
    }
    window.liveSession = {ask, end, silence};
    panel.hidden = false;
    start.hidden = mic.hidden = btnWake.disabled = true;
    status.textContent = 'Choose a screen and allow microphone access';
    caption.textContent = 'Ask about the screen. Start PC commands with “Tara”. Say “stop” to end.';
    try {
      audio = new AudioContext({sampleRate: 16000});
      const resumed = audio.resume();
      screen = await navigator.mediaDevices.getDisplayMedia({video: {frameRate: 3}, audio: false});
      if (ended) return stopTracks(screen);
      const display = screen.getVideoTracks()[0];
      display.onended = () => end();
      display.onmute = () => end('Screen sharing paused. Live ended.');
      video.muted = true;
      video.srcObject = screen;
      input = await navigator.mediaDevices.getUserMedia({audio: {
        echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1
      }});
      if (ended) return stopTracks(input);
      input.getAudioTracks()[0].onended = () => end();
      await Promise.all([resumed, video.play(), audio.audioWorklet.addModule('/live-mic.js')]);
      if (ended) return;
      worklet = new AudioWorkletNode(audio, 'live-mic');
      socket = new WebSocket('ws://' + location.host + '/voice/live');
      socket.onclose = event => end(event.reason || 'Live session ended');
      socket.onerror = () => end('Could not connect to local SiTara');
      socket.onmessage = event => {
        if (ended) return;
        const msg = JSON.parse(event.data);
        if (msg.turn != null && msg.turn !== turn) return;
        if (msg.type === 'ready') {
          if (!ready) {
            ready = true;
            capture();
            interval = setInterval(capture, 350);
            ping = setInterval(() => { if (socket.readyState === 1) socket.send('ping'); }, 4000);
            audio.createMediaStreamSource(input).connect(worklet).connect(audio.destination);
          }
          if (!speaking) status.textContent = idle;
        }
        if (msg.type === 'caption' || msg.type === 'error') caption.textContent = msg.text;
        if (msg.type === 'heard') {
          appendMessage('You', msg.text, true);
          status.textContent = 'Screen shared · Thinking…';
        }
        if (msg.type === 'reply') appendMessage('SiTARA', msg.text);
        if (msg.type === 'audio') {
          playQueue = playQueue.then(() => play(msg)).catch(() => showToast('Playback unavailable'));
        }
      };
      worklet.port.onmessage = ({data}) => {
        if (ended || socket.readyState !== 1) return;
        if (data === 'no-signal' || data === 'signal') {
          $('live-mic-warning').hidden = data === 'signal';
          return;
        }
        recording = data === 'interrupt';
        if (recording) interrupt();
        else {
          capture();
          socket.send(data);
          status.textContent = 'Screen shared · Transcribing…';
        }
      };
    } catch {
      end('Live needs screen and microphone access in a desktop browser');
    }
  }
  start.onclick = begin;
  $('live-end').onclick = () => window.liveSession?.end();
  window.addEventListener('pagehide', () => window.liveSession?.end());
})();
