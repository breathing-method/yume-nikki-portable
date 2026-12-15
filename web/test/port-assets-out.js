// Writes the port files web/js/port-assets.js builds from the user's game
// folder into OUT_DIR, for web/test/port-assets-compare.py to compare with
// what scripts/apply-port-assets.py staged.
import { buildPortAssets } from "../js/port-assets.js";
import * as io from "./io.js";

const zlib = io.isNode ? (await import("./zlib-node.js")).nodeZlib
	: (await import("./zlib-gjs.js")).gjsZlib;
const out = io.env("OUT_DIR");
if (!out) throw new Error("set OUT_DIR");

const root = io.projectRoot();
const game = io.gameDir();
const spec = JSON.parse(new TextDecoder().decode(io.readFile(io.joinPath(root, "assets/port-assets.json"))));

// Case-insensitive lookup, as the installer's folder index does.
function findGame(rel) {
	let dir = game;
	for (const part of rel.split("/")) {
		const name = io.listDir(dir).find((n) => n.toLowerCase() === part.toLowerCase());
		if (!name) throw new Error(`${rel} not found`);
		dir = io.joinPath(dir, name);
	}
	return io.readFile(dir);
}

const files = await buildPortAssets(spec, async (rel) => findGame(rel),
	async (rel) => io.readFile(io.joinPath(root, "assets", rel)), zlib);
for (const [rel, bytes] of files) {
	const name = rel.replace(/\//g, "__");
	io.writeFile(io.joinPath(out, name), bytes);
	io.log(`wrote ${rel} (${bytes.length} bytes)`);
}
