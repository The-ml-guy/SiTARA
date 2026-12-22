// The browser applies echo cancellation before delivering samples to the worklet.
class LiveMic extends AudioWorkletProcessor {
  constructor() {
    super();
    this.block = new Int16Array(512);
    this.index = 0;
    this.floor = 0.003;
    this.silent = 0;
    this.reset();
  }
  reset() {
    this.blocks = [];
    this.hot = this.quiet = 0;
    this.active = false;
  }
  process(inputs) {
    for (const sample of inputs[0]?.[0] || []) {
      this.block[this.index++] = Math.max(-32768, Math.min(32767, sample * 32768));
      if (this.index === 512) {
        this.accept(this.block);
        this.block = new Int16Array(512);
        this.index = 0;
      }
    }
    return true;
  }
  accept(block) {
    let sum = 0;
    for (const x of block) sum += x * x;
    const rms = Math.sqrt(sum / block.length) / 32768;
    if (rms < 0.00004) {
      if (++this.silent === 94) this.port.postMessage('no-signal');
    } else {
      if (this.silent >= 94) this.port.postMessage('signal');
      this.silent = 0;
    }
    const loud = rms > Math.max(this.active ? 0.007 : 0.013, this.floor * 3);
    this.blocks.push(block);
    if (!this.active) {
      if (this.blocks.length > 10) this.blocks.shift();
      if (!loud) this.floor = 0.95 * this.floor + 0.05 * rms;
      this.hot = loud ? this.hot + 1 : 0;
      if (this.hot < 3) return;
      this.active = true;
      this.port.postMessage('interrupt');
    }
    this.quiet = loud ? 0 : this.quiet + 1;
    if (this.quiet >= 16 || this.blocks.length >= 465) {
      const pcm = new Int16Array(this.blocks.length * 512);
      this.blocks.forEach((b, i) => pcm.set(b, i * 512));
      this.port.postMessage(pcm.buffer, [pcm.buffer]);
      this.reset();
    }
  }
}
registerProcessor('live-mic', LiveMic);
