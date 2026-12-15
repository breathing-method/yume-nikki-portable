// Minimal RIFF/WAVE PCM reader: 8- or 16-bit integer PCM, any channel count.

export function readWav(bytes) {
	const dv = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
	const tag = (o) => String.fromCharCode(bytes[o], bytes[o + 1], bytes[o + 2], bytes[o + 3]);
	if (bytes.length < 12 || tag(0) !== "RIFF" || tag(8) !== "WAVE") throw new Error("not a WAV file");
	let pos = 12;
	let fmt = null;
	while (pos + 8 <= bytes.length) {
		const id = tag(pos);
		const size = dv.getUint32(pos + 4, true);
		const body = pos + 8;
		if (id === "fmt ") {
			fmt = {
				format: dv.getUint16(body, true),
				channels: dv.getUint16(body + 2, true),
				rate: dv.getUint32(body + 4, true),
				bits: dv.getUint16(body + 14, true),
			};
		} else if (id === "data") {
			if (!fmt) throw new Error("WAV data before fmt");
			if (fmt.format !== 1 || (fmt.bits !== 8 && fmt.bits !== 16)) {
				throw new Error(`unsupported WAV format ${fmt.format}/${fmt.bits}-bit`);
			}
			const length = Math.min(size, bytes.length - body);
			const step = fmt.channels * (fmt.bits / 8);
			const frames = Math.floor(length / step);
			const channels = [];
			for (let c = 0; c < fmt.channels; ++c) channels.push(new Float32Array(frames));
			for (let f = 0; f < frames; ++f) {
				for (let c = 0; c < fmt.channels; ++c) {
					const o = body + f * step + c * (fmt.bits / 8);
					channels[c][f] = fmt.bits === 16
						? dv.getInt16(o, true) / 32768
						: (bytes[o] - 128) / 128;
				}
			}
			return { rate: fmt.rate, channels, frames };
		}
		pos = body + size + (size & 1);
	}
	throw new Error("no WAV data chunk");
}
