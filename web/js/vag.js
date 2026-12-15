// PCM WAV -> Sony VAG ADPCM for the PSP's sceSasCore.
//
// A line-for-line port of scripts/vagenc.c, including its integer quirks, so
// the installer writes the same bytes as staging (web/test/vag-parity.js
// checks every sound effect). Change both together.

const FTABLE = [
	[0, 0], [60, 0], [115, 52], [98, 55],
	[122, 60], [0, 0], [0, 0], [52, 0],
	[55, 2], [60, 125], [0, 0], [0, 91],
	[0, 0], [2, 216], [125, 6], [0, 151],
];

function clamp16(x) {
	if (x > 32767) return 32767;
	if (x < -32768) return -32768;
	return x;
}

// (int16_t) cast: wrap to 16 bits.
function toInt16(x) {
	return (x << 16) >> 16;
}

function le16(b, o) { return b[o] | (b[o + 1] << 8); }
function le32(b, o) { return (b[o] | (b[o + 1] << 8) | (b[o + 2] << 16) | (b[o + 3] << 24)) >>> 0; }

function putBe32(b, o, v) {
	b[o] = (v >>> 24) & 0xff;
	b[o + 1] = (v >>> 16) & 0xff;
	b[o + 2] = (v >>> 8) & 0xff;
	b[o + 3] = v & 0xff;
}

function ascii(b, o, s) {
	for (let i = 0; i < s.length; ++i) {
		if (b[o + i] !== s.charCodeAt(i)) return false;
	}
	return true;
}

export class VagError extends Error {}

/**
 * @param {Uint8Array} wav  the source WAV file
 * @param {string} name     its file name (the first 15 bytes go in the header)
 * @returns {Uint8Array}    the .vag file
 */
export function encodeVag(wav, name) {
	if (wav.length < 12 || !ascii(wav, 0, "RIFF") || !ascii(wav, 8, "WAVE")) {
		throw new VagError("not a RIFF/WAVE file");
	}
	let rate = 22050, channels = 1, bits = 16;
	let dataOff = -1, dataSize = 0;
	let pos = 12;
	while (pos + 8 <= wav.length) {
		const size = le32(wav, pos + 4);
		const id = pos;
		pos += 8;
		if (ascii(wav, id, "fmt ")) {
			const n = Math.min(size, 40);
			if (pos + n > wav.length) break;
			const format = le16(wav, pos);
			if (format !== 1) throw new VagError(`unsupported WAV format ${format}`);
			channels = le16(wav, pos + 2);
			rate = le32(wav, pos + 4) | 0;
			bits = le16(wav, pos + 14);
			// vagenc.c skips the rest of fmt without the pad byte.
			pos += size;
		} else if (ascii(wav, id, "data")) {
			dataOff = pos;
			dataSize = size;
			break;
		} else {
			pos += size + (size & 1);
		}
	}
	if (dataOff < 0 || (bits !== 8 && bits !== 16)) {
		throw new VagError(`no PCM data chunk (bits=${bits})`);
	}
	if (rate !== 22050 && rate !== 44100 && rate !== 12000) {
		throw new VagError(`unsupported sample rate ${rate}`);
	}

	const sourceFrames = Math.floor(Math.floor(dataSize / channels) / (bits / 8)) >>> 0;
	const pcm = new Int16Array(sourceFrames + 27);
	// fgetc/fread past the end of the file: -1 per byte for 8-bit, no read
	// for 16-bit.
	let rp = dataOff;
	const getc = () => (rp < wav.length ? wav[rp++] : (rp++, -1));
	for (let i = 0; i < sourceFrames; ++i) {
		let v = 0;
		if (bits === 8) {
			const b = getc();
			v = (b - 128) << 8;
			for (let c = 1; c < channels; ++c) getc();
		} else {
			if (rp + 2 <= wav.length) {
				v = toInt16(wav[rp] | (wav[rp + 1] << 8));
				rp += 2;
			} else {
				v = 0;
				rp = wav.length;
			}
			for (let c = 1; c < channels; ++c) {
				if (rp + 2 <= wav.length) {
					v += toInt16(wav[rp] | (wav[rp + 1] << 8));
					rp += 2;
				} else {
					rp = wav.length;
				}
			}
			if (channels > 1) v = Math.trunc(v / channels);
		}
		pcm[i] = clamp16(v);
	}

	// 5 ms fade to silence ending at the last non-zero sample.
	let signalEnd = sourceFrames;
	while (signalEnd > 0 && pcm[signalEnd - 1] === 0) --signalEnd;
	let fadeFrames = Math.floor(rate / 200) >>> 0;
	if (fadeFrames > signalEnd) fadeFrames = signalEnd;
	if (fadeFrames > 1) {
		const fadeStart = signalEnd - fadeFrames;
		for (let i = fadeStart; i < signalEnd; ++i) {
			const remaining = signalEnd - 1 - i;
			pcm[i] = toInt16(Math.trunc((pcm[i] * remaining) / (fadeFrames - 1)));
		}
		for (let i = signalEnd; i < sourceFrames; ++i) pcm[i] = 0;
	}

	const blocks = Math.floor((sourceFrames + 27) / 28);
	const vag = new Uint8Array((blocks + 2) * 16);
	let s1 = 0, s2 = 0;
	const nibbles = new Uint8Array(14);
	for (let b = 0; b < blocks; ++b) {
		const out = (b + 1) * 16;
		const base = b * 28;
		let bestCost = 2 ** 60;
		let bestP = 0, bestS = 0, bestLast1 = 0, bestLast2 = 0;
		for (let p = 0; p <= 4; ++p) {
			const coef1 = FTABLE[p][0];
			const coef2 = -FTABLE[p][1];
			for (let shift = 0; shift <= 12; ++shift) {
				let a = 0;
				let ns1 = s1, ns2 = s2;
				let cost = 0;
				for (let i = 0; i < 28; i += 2) {
					const src1 = pcm[base + i];
					const src2 = pcm[base + i + 1];
					const pred1 = (ns1 * coef1 + ns2 * coef2) >> 6;
					const d1 = src1 - pred1;
					let n1 = d1 >> (12 - shift);
					if (n1 > 7) n1 = 7;
					if (n1 < -8) n1 = -8;
					const r1 = clamp16(toInt16(n1 << (12 - shift))) + pred1;
					ns2 = clamp16(r1);

					const pred2 = (ns2 * coef1 + ns1 * coef2) >> 6;
					const d2 = src2 - pred2;
					let n2 = d2 >> (12 - shift);
					if (n2 > 7) n2 = 7;
					if (n2 < -8) n2 = -8;
					const r2 = clamp16(toInt16(n2 << (12 - shift))) + pred2;
					ns1 = clamp16(r2);

					nibbles[a++] = (n1 & 0xf) | ((n2 & 0xf) << 4);
					const e1 = src1 - ns2;
					const e2 = src2 - ns1;
					// In C this is int arithmetic that can overflow (undefined);
					// gcc -O2, which staging uses, computes it without wrapping,
					// and the parity test agrees on every sound effect.
					cost += e1 * e1 + e2 * e2;
					if (cost >= bestCost) break;
				}
				if (cost < bestCost) {
					bestCost = cost;
					bestP = p;
					bestS = shift;
					bestLast1 = ns1;
					bestLast2 = ns2;
					vag.set(nibbles, out + 2);
				}
			}
		}
		vag[out] = (bestP << 4) | bestS;
		vag[out + 1] = 0;
		s1 = bestLast1;
		s2 = bestLast2;
	}
	const end = (blocks + 1) * 16;
	vag[end] = 0;
	vag[end + 1] = 7; // VAG end flag

	const payloadSize = (blocks + 2) * 16;
	const file = new Uint8Array(0x30 + payloadSize);
	file.set([0x56, 0x41, 0x47, 0x70], 0); // "VAGp"
	putBe32(file, 4, 2);
	putBe32(file, 0x0c, payloadSize);
	putBe32(file, 0x10, rate >>> 0);
	const nameBytes = new TextEncoder().encode(name).subarray(0, 15);
	file.set(nameBytes, 0x20);
	file.set(vag, 0x30);
	return file;
}
