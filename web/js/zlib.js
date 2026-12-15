// zlib-format deflate/inflate with the browser's CompressionStream.
// Tests under gjs pass their own pair (web/test/zlib-gjs.js).

async function pipe(data, stream) {
	const out = new Blob([data]).stream().pipeThrough(stream);
	return new Uint8Array(await new Response(out).arrayBuffer());
}

export const browserZlib = {
	deflate: (data) => pipe(data, new CompressionStream("deflate")),
	inflate: (data) => pipe(data, new DecompressionStream("deflate")),
};
