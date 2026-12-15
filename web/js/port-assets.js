// The port's own files, from assets/port-assets.json: the same steps as
// scripts/apply-port-assets.py (keep the two in step).
//   copy        port art, fetched from the site's package
//   rebuild_2x  regions of the user's game images at 2x (title, splash)
//   patch_xyz   game pictures with only our changed pixels replaced
import { crc32 } from "./crc32.js";

export function decodeXyz(bytes, raw) {
	const magic = String.fromCharCode(...bytes.subarray(0, 4));
	if (magic !== "XYZ1") throw new Error("not an XYZ image");
	const width = bytes[4] | (bytes[5] << 8);
	const height = bytes[6] | (bytes[7] << 8);
	const pal = raw.subarray(0, 768);
	const idx = raw.subarray(768, 768 + width * height);
	const rgba = new Uint8Array(width * height * 4);
	for (let n = 0; n < width * height; ++n) {
		const i = idx[n];
		if (i === 0) continue; // index 0 is transparent
		rgba[n * 4] = pal[i * 3];
		rgba[n * 4 + 1] = pal[i * 3 + 1];
		rgba[n * 4 + 2] = pal[i * 3 + 2];
		rgba[n * 4 + 3] = 255;
	}
	return { width, height, rgba };
}

/** The zlib payload of an XYZ: palette (index 0 transparent) + indices. */
export function xyzPayload(width, height, rgba) {
	const palette = new Map();
	const indices = new Uint8Array(width * height);
	for (let n = 0; n < width * height; ++n) {
		if (rgba[n * 4 + 3] === 0) continue;
		const key = (rgba[n * 4] << 16) | (rgba[n * 4 + 1] << 8) | rgba[n * 4 + 2];
		let i = palette.get(key);
		if (i === undefined) {
			if (palette.size >= 255) throw new Error("more than 255 colours");
			i = palette.size + 1;
			palette.set(key, i);
		}
		indices[n] = i;
	}
	const out = new Uint8Array(768 + width * height);
	for (const [key, i] of palette) {
		out[i * 3] = key >> 16;
		out[i * 3 + 1] = (key >> 8) & 0xff;
		out[i * 3 + 2] = key & 0xff;
	}
	out.set(indices, 768);
	return out;
}

export function xyzFile(width, height, compressed) {
	const out = new Uint8Array(8 + compressed.length);
	out.set([0x58, 0x59, 0x5a, 0x31], 0); // "XYZ1"
	out[4] = width & 0xff; out[5] = width >> 8;
	out[6] = height & 0xff; out[7] = height >> 8;
	out.set(compressed, 8);
	return out;
}

export function rebuild2x(image, spec) {
	const [x0, y0, x1, y1] = spec.box;
	const [ax, ay] = spec.at;
	const [w, h] = spec.size;
	const [cr, cg, cb] = spec.transparent_rgb;
	const out = new Uint8Array(w * h * 4);
	for (let sy = y0; sy < y1; ++sy) {
		for (let sx = x0; sx < x1; ++sx) {
			const s = (sy * image.width + sx) * 4;
			const r = image.rgba[s], g = image.rgba[s + 1], b = image.rgba[s + 2], a = image.rgba[s + 3];
			if (a === 0 || (r === cr && g === cg && b === cb)) continue;
			for (let dy = 0; dy < 2; ++dy) {
				for (let dx = 0; dx < 2; ++dx) {
					const d = ((ay + (sy - y0) * 2 + dy) * w + ax + (sx - x0) * 2 + dx) * 4;
					out[d] = r; out[d + 1] = g; out[d + 2] = b; out[d + 3] = 255;
				}
			}
		}
	}
	return { width: w, height: h, rgba: out };
}

export function applyPatch(image, patch) {
	if (patch.width !== image.width || patch.height !== image.height) {
		throw new Error(`unexpected size ${image.width}x${image.height}`);
	}
	for (const [x, y, r, g, b, a] of patch.pixels) {
		const d = (y * image.width + x) * 4;
		if (a) {
			image.rgba[d] = r; image.rgba[d + 1] = g; image.rgba[d + 2] = b; image.rgba[d + 3] = 255;
		} else {
			image.rgba.fill(0, d, d + 4);
		}
	}
	return image;
}

function be32(v) {
	return [(v >>> 24) & 0xff, (v >>> 16) & 0xff, (v >>> 8) & 0xff, v & 0xff];
}

function pngChunk(type, data) {
	const head = new Uint8Array(8 + data.length);
	head.set(be32(data.length), 0);
	for (let i = 0; i < 4; ++i) head[4 + i] = type.charCodeAt(i);
	head.set(data, 8);
	const crc = crc32(head.subarray(4));
	const out = new Uint8Array(head.length + 4);
	out.set(head, 0);
	out.set(be32(crc), head.length);
	return out;
}

/** An RGBA PNG (filter 0 on every row). */
export async function encodePng(image, deflate) {
	const { width, height, rgba } = image;
	const rows = new Uint8Array(height * (1 + width * 4));
	for (let y = 0; y < height; ++y) {
		rows.set(rgba.subarray(y * width * 4, (y + 1) * width * 4), y * (1 + width * 4) + 1);
	}
	const ihdr = new Uint8Array([...be32(width), ...be32(height), 8, 6, 0, 0, 0]);
	const parts = [
		new Uint8Array([0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a]),
		pngChunk("IHDR", ihdr),
		pngChunk("IDAT", await deflate(rows)),
		pngChunk("IEND", new Uint8Array(0)),
	];
	const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
	let o = 0;
	for (const p of parts) { out.set(p, o); o += p.length; }
	return out;
}

/**
 * @param spec           assets/port-assets.json
 * @param readGame(rel)  bytes of a file in the user's game folder, any case
 * @param readAsset(rel) bytes of a file under assets/ in the package
 * @param zlib           {deflate, inflate}
 * @returns Map of game-relative path -> bytes to write
 */
export async function buildPortAssets(spec, readGame, readAsset, zlib) {
	const files = new Map();
	const decoded = new Map();
	const decode = async (rel) => {
		if (!decoded.has(rel)) {
			const bytes = await readGame(rel);
			decoded.set(rel, decodeXyz(bytes, await zlib.inflate(bytes.subarray(8))));
		}
		const image = decoded.get(rel);
		return { width: image.width, height: image.height, rgba: image.rgba.slice() };
	};
	for (const rel of spec.copy) {
		files.set(rel, await readAsset(rel));
	}
	for (const item of spec.rebuild_2x) {
		files.set(item.out, await encodePng(rebuild2x(await decode(item.src), item), zlib.deflate));
	}
	for (const item of spec.patch_xyz) {
		const patch = JSON.parse(new TextDecoder().decode(await readAsset(item.patch)));
		const image = applyPatch(await decode(item.file), patch);
		const payload = xyzPayload(image.width, image.height, image.rgba);
		files.set(item.file, xyzFile(image.width, image.height, await zlib.deflate(payload)));
	}
	return files;
}
