// A store-only (uncompressed) ZIP writer.
//
// The archive is a Blob assembled from parts, so a copied game file can be
// added as the user's own File without reading it into memory: only its CRC
// is computed, streaming. MP3/VAG/PNG data does not compress, so storing
// costs nothing. No ZIP64: the install is far below 4 GB and 65535 entries.
import { crc32 } from "./crc32.js";

function dosDateTime(date) {
	const time = (date.getHours() << 11) | (date.getMinutes() << 5) | (date.getSeconds() >> 1);
	const day = ((date.getFullYear() - 1980) << 9) | ((date.getMonth() + 1) << 5) | date.getDate();
	return { time, day };
}

function le16(v) { return [v & 0xff, (v >>> 8) & 0xff]; }
function le32(v) { return [v & 0xff, (v >>> 8) & 0xff, (v >>> 16) & 0xff, (v >>> 24) & 0xff]; }

async function crcOf(data) {
	if (data instanceof Uint8Array) return crc32(data);
	// A Blob/File: stream it.
	let crc = 0;
	const reader = data.stream().getReader();
	for (;;) {
		const { done, value } = await reader.read();
		if (done) break;
		crc = crc32(value, crc);
	}
	return crc;
}

export class ZipWriter {
	constructor(date = new Date()) {
		this.parts = [];
		this.central = [];
		this.offset = 0;
		this.count = 0;
		this.stamp = dosDateTime(date);
		this.names = new Set();
	}

	/** @param name path inside the archive, "/" separated
	 *  @param data Uint8Array or Blob/File */
	async add(name, data) {
		if (this.names.has(name)) throw new Error(`duplicate ZIP entry ${name}`);
		this.names.add(name);
		const nameBytes = new TextEncoder().encode(name);
		const size = data instanceof Uint8Array ? data.length : data.size;
		if (size >= 0xffffffff || this.offset >= 0xffffffff) throw new Error("ZIP too large");
		const crc = await crcOf(data);
		const { time, day } = this.stamp;
		// Bit 11: the name is UTF-8.
		const common = [...le16(20), ...le16(0x0800), ...le16(0), ...le16(time), ...le16(day),
			...le32(crc), ...le32(size), ...le32(size), ...le16(nameBytes.length), ...le16(0)];
		const local = new Uint8Array([...le32(0x04034b50), ...common]);
		this.parts.push(local, nameBytes, data);
		const entry = new Uint8Array([...le32(0x02014b50), ...le16(20), ...common,
			...le16(0), ...le16(0), ...le16(0), ...le32(0), ...le32(this.offset)]);
		this.central.push(entry, nameBytes);
		this.offset += local.length + nameBytes.length + size;
		++this.count;
	}

	/** The finished archive. */
	toBlob() {
		const centralSize = this.central.reduce((n, p) => n + p.length, 0);
		const end = new Uint8Array([...le32(0x06054b50), ...le16(0), ...le16(0),
			...le16(this.count), ...le16(this.count), ...le32(centralSize), ...le32(this.offset),
			...le16(0)]);
		return new Blob([...this.parts, ...this.central, end], { type: "application/zip" });
	}

	/** For tests without Blob: the archive as one array (Uint8Array data only). */
	toBytes() {
		const all = [...this.parts, ...this.central];
		const centralSize = this.central.reduce((n, p) => n + p.length, 0);
		all.push(new Uint8Array([...le32(0x06054b50), ...le16(0), ...le16(0),
			...le16(this.count), ...le16(this.count), ...le32(centralSize), ...le32(this.offset),
			...le16(0)]));
		const out = new Uint8Array(all.reduce((n, p) => n + p.length, 0));
		let o = 0;
		for (const p of all) { out.set(p, o); o += p.length; }
		return out;
	}
}
