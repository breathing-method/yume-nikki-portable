// zlib deflate/inflate for the gjs tests (Gio), standing in for the
// browser's CompressionStream.
const Gio = (await import("gi://Gio")).default;
const GLibMod = (await import("gi://GLib")).default;

function convert(converter, data) {
	const input = Gio.MemoryInputStream.new_from_bytes(new GLibMod.Bytes(data));
	const stream = new Gio.ConverterInputStream({ base_stream: input, converter });
	const chunks = [];
	let total = 0;
	for (;;) {
		const bytes = stream.read_bytes(65536, null);
		const n = bytes.get_size();
		if (n === 0) break;
		const arr = bytes.toArray();
		chunks.push(arr);
		total += n;
	}
	const out = new Uint8Array(total);
	let o = 0;
	for (const c of chunks) { out.set(c, o); o += c.length; }
	return out;
}


export const gjsZlib = {
	deflate: async (data) => convert(
		new Gio.ZlibCompressor({ format: Gio.ZlibCompressorFormat.ZLIB, level: 9 }), data),
	inflate: async (data) => convert(
		new Gio.ZlibDecompressor({ format: Gio.ZlibCompressorFormat.ZLIB }), data),
};
