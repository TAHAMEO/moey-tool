// 0.8.4: passes the microphone's sound on in small blocks. Runs only while the owner has listening switched on.
class MicBlocks extends AudioWorkletProcessor {
  constructor() { super(); this.block = new Float32Array(1024); this.at = 0; }
  process(inputs) {
    const sound = inputs[0]?.[0];
    if (sound) for (let i = 0; i < sound.length; i++) {
      this.block[this.at++] = sound[i];
      if (this.at === this.block.length) { this.port.postMessage(this.block); this.block = new Float32Array(1024); this.at = 0; }
    }
    return true;
  }
}
registerProcessor("mic-blocks", MicBlocks);
