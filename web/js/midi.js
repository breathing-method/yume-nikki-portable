// MIDI BGM -> PCM, as scripts/encode-bgm.py does with the fluidsynth CLI:
//   fluidsynth -ni -F out.wav -r 22050 -g 1.0 soundfont.sf2 track.mid
// Here fluidsynth is the WebAssembly build in web/vendor/js-synthesizer,
// with its default reverb and chorus like the CLI. A fresh synthesizer
// renders each track, in 64-frame blocks (the CLI's audio.period-size), until
// the MIDI player stops, so the length matches the CLI's.

export const MIDI_RATE = 22050;
const BLOCK = 64;
// The vendored fluidsynth (2.4.6) renders 0.4 dB quieter than the 2.6.3 CLI
// that staging used, for every track; web/test/midi-out.js measured the
// ratio. Matching it keeps the browser's BGM at the same loudness.
export const GAIN = 1.0472;
// The CLI's reverb defaults (fluidsynth 2.6.3); 2.4.6 defaulted damp to 0.3.
const REVERB = { reverbRoomSize: 0.5, reverbDamp: 0.2, reverbWidth: 0.8, reverbLevel: 0.7 };

let ready = null;

/**
 * Load fluidsynth. The two vendored scripts are classic scripts that define
 * globals (Module, JSSynth), so their text is evaluated at global scope.
 * @param loadText(name) the text of a file in web/vendor/js-synthesizer
 */
export function initMidi(loadText) {
	if (!ready) {
		ready = (async () => {
			// Keep fluidsynth's console output quiet.
			globalThis.Module = globalThis.Module || { print: () => {}, printErr: () => {} };
			(0, eval)(await loadText("libfluidsynth-2.4.6.js"));
			(0, eval)(await loadText("js-synthesizer.js"));
			await globalThis.JSSynth.waitForReady();
			globalThis.JSSynth.disableLogging();
		})();
	}
	return ready;
}

/**
 * @param midi Uint8Array of a .mid file
 * @param soundfont Uint8Array of the .sf2
 * @returns {rate, channels: [left, right] Float32Array, frames}
 */
export async function renderMidi(midi, soundfont, extraSettings = {}) {
	await ready;
	const synth = new globalThis.JSSynth.Synthesizer();
	synth.init(MIDI_RATE, { initialGain: GAIN, ...REVERB, ...extraSettings });
	try {
		await synth.loadSFont(soundfont.slice().buffer);
		await synth.addSMFDataToPlayer(midi.slice().buffer);
		await synth.playPlayer();
		let capacity = MIDI_RATE * 60;
		let left = new Float32Array(capacity);
		let right = new Float32Array(capacity);
		const block = [new Float32Array(BLOCK), new Float32Array(BLOCK)];
		let frames = 0;
		while (synth.isPlayerPlaying()) {
			synth.render(block);
			if (frames + BLOCK > capacity) {
				capacity *= 2;
				const l = new Float32Array(capacity); l.set(left); left = l;
				const r = new Float32Array(capacity); r.set(right); right = r;
			}
			left.set(block[0], frames);
			right.set(block[1], frames);
			frames += BLOCK;
		}
		// As the CLI writes 16-bit WAV: quantise, so the MP3 encoder sees
		// the same samples.
		const out = [left.slice(0, frames), right.slice(0, frames)];
		for (const ch of out) {
			for (let i = 0; i < frames; ++i) {
				const v = Math.round(Math.max(-1, Math.min(1, ch[i])) * 32767);
				ch[i] = v / 32768;
			}
		}
		return { rate: MIDI_RATE, channels: out, frames };
	} finally {
		synth.close();
	}
}
