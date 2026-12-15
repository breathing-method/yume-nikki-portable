// Every sound effect in the game (all of them, not only the ones that ship)
// encoded by web/js/vag.js must match, byte for byte, scripts/vagenc.c's
// output (build/vagenc, built by scripts/encode-se-vag.py).
import { encodeVag, VagError } from "../js/vag.js";
import * as io from "./io.js";

const game = io.joinPath(io.gameDir(), "Sound");
const vagenc = io.joinPath(io.projectRoot(), "build/vagenc");
const tmp = io.joinPath(io.env("TMPDIR") || "/tmp", `vag-parity-${Date.now()}`);
await io.run(["mkdir", "-p", tmp]);

let same = 0, differ = 0, skipped = 0, missing = 0;
for (const name of io.listDir(game)) {
	if (!/\.wav$/i.test(name)) continue;
	const reference = io.joinPath(tmp, name.replace(/\.wav$/i, ".vag"));
	try {
		await io.run([vagenc, io.joinPath(game, name), reference]);
	} catch {
		// vagenc rejected it: no reference, as in staging.
	}
	let out;
	try {
		out = encodeVag(io.readFile(io.joinPath(game, name)), name);
	} catch (e) {
		if (!(e instanceof VagError)) throw e;
		if (io.exists(reference)) {
			io.log(`DIFFER ${name}: rejected (${e.message}) but staging encoded it`);
			++differ;
		} else {
			++skipped;
		}
		continue;
	}
	if (!io.exists(reference)) {
		io.log(`MISSING reference for ${name}`);
		++missing;
		continue;
	}
	const ref = io.readFile(reference);
	let equal = ref.length === out.length;
	for (let i = 0; equal && i < ref.length; ++i) equal = ref[i] === out[i];
	if (equal) {
		++same;
	} else {
		++differ;
		let first = 0;
		while (first < Math.min(ref.length, out.length) && ref[first] === out[first]) ++first;
		io.log(`DIFFER ${name}: sizes ${out.length}/${ref.length}, first difference at ${first}`);
	}
}
await io.run(["rm", "-rf", tmp]);
io.log(`VAG parity: ${same} identical, ${differ} different, ${skipped} rejected by both, ${missing} without a reference`);
io.exit(differ || missing ? 1 : 0);
