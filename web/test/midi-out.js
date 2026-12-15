// Renders the Music MIDI named by TRACK with web/js/midi.js and writes a
// 16-bit stereo WAV to OUT_WAV, for comparison with the fluidsynth CLI.
import "./wasm-shim.js";
import { initMidi, renderMidi } from "../js/midi.js";
import * as io from "./io.js";

const root = io.projectRoot();
const vendor = io.joinPath(root, "web/vendor/js-synthesizer");
await initMidi(async (name) => new TextDecoder().decode(io.readFile(io.joinPath(vendor, name))));
const sf = io.readFile(io.env("SOUNDFONT") || "/usr/share/soundfonts/FluidR3_GM.sf2");
const tracks = io.env("TRACK").split(",");
for (const track of tracks) {
	const t0 = Date.now();
	const fx = { off: { reverbActive: false, chorusActive: false }, reverb: { chorusActive: false }, chorus: { reverbActive: false } }[io.env("FX")] || {};
	const pcm = await renderMidi(io.readFile(io.joinPath(io.gameDir(), "Music", track)), sf, fx);
	const data = new Uint8Array(44 + pcm.frames * 4);
	const dv = new DataView(data.buffer);
	const str = (o, s) => { for (let i = 0; i < 4; ++i) data[o + i] = s.charCodeAt(i); };
	str(0, "RIFF"); dv.setUint32(4, 36 + pcm.frames * 4, true); str(8, "WAVE");
	str(12, "fmt "); dv.setUint32(16, 16, true); dv.setUint16(20, 1, true); dv.setUint16(22, 2, true);
	dv.setUint32(24, pcm.rate, true); dv.setUint32(28, pcm.rate * 4, true);
	dv.setUint16(32, 4, true); dv.setUint16(34, 16, true);
	str(36, "data"); dv.setUint32(40, pcm.frames * 4, true);
	for (let i = 0; i < pcm.frames; ++i) {
		dv.setInt16(44 + i * 4, Math.round(pcm.channels[0][i] * 32768), true);
		dv.setInt16(46 + i * 4, Math.round(pcm.channels[1][i] * 32768), true);
	}
	const out = io.joinPath(io.env("OUT_DIR"), track.replace(/\.midi?$/i, ".wav"));
	io.writeFile(out, data);
	io.log(`${track}: ${pcm.frames} frames in ${Date.now() - t0} ms -> ${out}`);
}
