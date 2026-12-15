// BGM -> MP3 for the PSP's Media Engine decoder, as scripts/encode-bgm.py
// does: 44100 Hz, 96 kbit/s CBR, no ID3 tags, then a "YNLP" trailer with the
// source length and encoder delay so the player loops exactly.
//
// LAME (WebAssembly, web/vendor/wasm-media-encoders) resamples 22050 Hz
// sources to 44100 Hz itself.
import { createEncoder } from "../vendor/wasm-media-encoders/index.mjs";

export const BITRATE = 96;
export const RATE = 44100;
export const LOOP_MAGIC = "YNLP";
// LAME's encoder delay (576) plus the decoder delay (529), in output samples.
// Checked for this encoder by web/test/mp3-check.js.
export let ENCODER_DELAY = 1105;

let encoderPromise = null;

/** @param wasm the bytes of web/vendor/wasm-media-encoders/mp3.wasm */
export function initMp3(wasm) {
	encoderPromise = createEncoder("audio/mpeg", wasm);
	return encoderPromise;
}

/**
 * @param pcm {rate, channels: Float32Array[], frames}
 * @returns Uint8Array MP3 with the loop trailer
 */
export async function encodeBgm(pcm) {
	const encoder = await encoderPromise;
	const channels = pcm.channels.length >= 2 ? 2 : 1;
	encoder.configure({
		sampleRate: pcm.rate,
		channels,
		bitrate: BITRATE,
		outputSampleRate: RATE,
	});
	const input = channels === 2 ? pcm.channels.slice(0, 2) : [pcm.channels[0]];
	const chunks = [];
	let total = 0;
	const CHUNK = 65536;
	for (let start = 0; start < pcm.frames; start += CHUNK) {
		const end = Math.min(pcm.frames, start + CHUNK);
		const out = encoder.encode(input.map((c) => c.subarray(start, end)));
		chunks.push(out.slice());
		total += out.length;
	}
	const last = encoder.finalize();
	chunks.push(last.slice());
	total += last.length;

	const sourceFrames = Math.round(pcm.frames * RATE / pcm.rate);
	const trailer = new Uint8Array(16);
	const dv = new DataView(trailer.buffer);
	for (let i = 0; i < 4; ++i) trailer[i] = LOOP_MAGIC.charCodeAt(i);
	dv.setUint32(4, 1, true);
	dv.setUint32(8, ENCODER_DELAY, true);
	dv.setUint32(12, sourceFrames, true);

	const out = new Uint8Array(total + trailer.length);
	let o = 0;
	for (const c of chunks) { out.set(c, o); o += c.length; }
	out.set(trailer, o);
	return out;
}
