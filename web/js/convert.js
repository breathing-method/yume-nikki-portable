// The per-file conversions, shared by the browser worker and the tests.
import { encodeVag } from "./vag.js";
import { readWav } from "./wav.js";
import { renderMidi } from "./midi.js";
import { encodeBgm } from "./mp3.js";

export function convertVag(bytes, name) {
	return encodeVag(bytes, name);
}

/**
 * @param job {kind: "wav"|"midi"|"pcm"}
 * @param input bytes of the WAV/MIDI, or PCM for "pcm" (decoded elsewhere)
 * @param soundfont bytes of the .sf2 (MIDI only)
 */
export async function convertBgm(job, input, soundfont) {
	let pcm;
	if (job.kind === "midi") pcm = await renderMidi(input, soundfont);
	else if (job.kind === "wav") pcm = readWav(input);
	else if (job.kind === "pcm") pcm = input;
	else throw new Error(`cannot convert ${job.kind}`);
	return encodeBgm(pcm);
}
