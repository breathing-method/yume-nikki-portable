// A conversion worker (module worker). Messages:
//   {id, op: "vag", bytes, name}            -> {id, result: Uint8Array}
//   {id, op: "bgm", job, input, soundfont?} -> {id, result: Uint8Array}
// Errors come back as {id, error}.
import { convertVag, convertBgm } from "./convert.js";
import { initMp3 } from "./mp3.js";
import { initMidi } from "./midi.js";

const base = new URL("../", import.meta.url);
let mp3Ready = null;
let midiReady = null;
let soundfont = null;

async function text(rel) {
	const r = await fetch(new URL(rel, base));
	if (!r.ok) throw new Error(`cannot load ${rel}`);
	return r.text();
}

async function ensureMp3() {
	if (!mp3Ready) {
		mp3Ready = (async () => {
			const r = await fetch(new URL("vendor/wasm-media-encoders/mp3.wasm", base));
			if (!r.ok) throw new Error("cannot load the MP3 encoder");
			await initMp3(new Uint8Array(await r.arrayBuffer()));
		})();
	}
	return mp3Ready;
}

function ensureMidi() {
	if (!midiReady) midiReady = initMidi((name) => text(`vendor/js-synthesizer/${name}`));
	return midiReady;
}

self.onmessage = async (e) => {
	const { id, op } = e.data;
	try {
		let result;
		if (op === "vag") {
			result = convertVag(e.data.bytes, e.data.name);
		} else if (op === "bgm") {
			await ensureMp3();
			if (e.data.job.kind === "midi") {
				await ensureMidi();
				if (e.data.soundfont) soundfont = e.data.soundfont;
				if (!soundfont) throw new Error("no soundfont");
			}
			result = await convertBgm(e.data.job, e.data.input, soundfont);
		} else {
			throw new Error(`unknown op ${op}`);
		}
		self.postMessage({ id, result }, [result.buffer]);
	} catch (err) {
		self.postMessage({ id, error: String(err?.message || err) });
	}
};
