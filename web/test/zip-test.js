// Writes a ZIP with web/js/zip.js to OUT_ZIP; check it with `unzip -t`.
import { ZipWriter } from "../js/zip.js";
import * as io from "./io.js";

const out = io.env("OUT_ZIP");
if (!out) throw new Error("set OUT_ZIP");
const zip = new ZipWriter(new Date(2026, 11, 14, 12, 0, 0));
const enc = new TextEncoder();
await zip.add("YUME_NIKKI/readme.txt", enc.encode("hello\n"));
await zip.add("YUME_NIKKI/Title/1-howtoplay.png",
	io.readFile(io.joinPath(io.projectRoot(), "assets/Title/1-howtoplay.png")));
await zip.add("YUME_NIKKI/empty.bin", new Uint8Array(0));
await zip.add("YUME_NIKKI/名前.txt", enc.encode("utf-8 name\n"));
const big = new Uint8Array(3 * 1024 * 1024);
for (let i = 0; i < big.length; ++i) big[i] = (i * 2654435761) >>> 24;
await zip.add("YUME_NIKKI/big.bin", big);
io.writeFile(out, zip.toBytes());
io.log(`wrote ${out}`);
