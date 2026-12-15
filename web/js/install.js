// What a PSP install holds, built from the user's own Yume Nikki folder: the
// same result as scripts/stage.sh, prune-assets.py, encode-bgm.py,
// encode-se-vag.py and apply-port-assets.py (keep them in step).
//
//   the game's files, except  root *.emu, EBOOT.PBP and PC saves, and in the
//                             asset folders anything the game can't load
//                             (assets/game-assets.json, scripts/asset-usage.py)
//   Music/<name>.mp3          each BGM the game can play, from its WAV, MIDI
//                             or MP3 source; no other Music file
//   Sound/<name>.vag          each sound effect the game can play; its WAV
//                             only if the VAG can't be made
//   the port's files          assets/port-assets.json
//   EBOOT.PBP, port_version.json

// EasyRPG's order when a name has several music files.
const MUSIC_EXTS = [".opus", ".oga", ".ogg", ".wav", ".mid", ".midi", ".mp3",
	".mod", ".xm", ".s3m", ".it", ".wma"];

function ext(name) {
	const dot = name.lastIndexOf(".");
	return dot < 0 ? "" : name.slice(dot).toLowerCase();
}
function stem(name) {
	const dot = name.lastIndexOf(".");
	return dot < 0 ? name : name.slice(0, dot);
}
function base(rel) {
	return rel.slice(rel.lastIndexOf("/") + 1);
}
function dirOf(rel) {
	const i = rel.lastIndexOf("/");
	return i < 0 ? "" : rel.slice(0, i);
}

/**
 * Decide every output file from the list of game paths ("/" separated,
 * relative to the folder holding RPG_RT.ldb).
 * @param portPaths the game-relative paths the port's own files replace
 * @param keep      assets/game-assets.json: {folders: {Folder: [names]}}
 */
export function planInstall(paths, portPaths, keep) {
	const replaced = new Set(portPaths.map((p) => p.toLowerCase()));
	const wanted = new Map(Object.entries(keep.folders).map(
		([folder, names]) => [folder.toLowerCase(), new Set(names.map((n) => n.toLowerCase()))]));
	const music = paths.filter((p) => dirOf(p).toLowerCase() === "music");
	const copy = [];
	const vag = [];
	for (const rel of paths) {
		const name = base(rel);
		const dir = dirOf(rel);
		const top = dir.split("/")[0].toLowerCase();
		if (name === "EBOOT.PBP") continue;
		if (!dir && ext(name) === ".emu") continue; // debug map conversions
		// PC saves stay out, so a full update can't replace the PSP's saves.
		if (!dir && /^save\d+\.lsd$/i.test(name)) continue;
		if (replaced.has(rel.toLowerCase())) continue;
		if (top === "music") continue; // encoded below
		if (wanted.has(top) && !wanted.get(top).has(stem(name).toLowerCase())) continue;
		if (top === "sound" && ext(name) === ".wav") {
			vag.push({ src: rel, out: `${dir}/${stem(name)}.vag` });
			continue;
		}
		copy.push(rel);
	}

	// BGM: each name the game can play, from the source EasyRPG would pick.
	const byName = new Map(music.map((p) => [base(p).toLowerCase(), p]));
	const bgm = [];
	for (const name of keep.folders.Music || []) {
		for (const e of MUSIC_EXTS) {
			const src = byName.get((name + e).toLowerCase());
			if (!src) continue;
			const kind = e === ".wav" ? "wav" : e === ".mid" || e === ".midi" ? "midi" : "decode";
			bgm.push({ src, out: `${dirOf(src)}/${stem(base(src))}.mp3`, kind });
			break;
		}
	}
	return { copy, vag, bgm };
}

/**
 * Run a plan into a ZipWriter.
 * @param o.plan       from planInstall
 * @param o.prefix     folder inside the ZIP ("YUME_NIKKI/")
 * @param o.gameFile(rel)   the user's file as a Blob, or bytes (copied as is)
 * @param o.readGame(rel)   its bytes
 * @param o.portFiles  Map rel -> bytes (buildPortAssets)
 * @param o.extra      Map rel -> bytes or Blob (EBOOT.PBP, port_version.json)
 * @param o.convert    {vag(bytes, name), bgm(job, bytes) -> mp3 bytes}
 *                     bgm gets {kind, src}; may run in workers
 * @param o.parallel   how many conversions at once
 * @param o.onProgress(done, total, label)
 * @returns list of {rel, error} for files that could not be converted
 */
export async function runInstall(o) {
	const { plan, zip, prefix } = o;
	const failures = [];
	const total = plan.copy.length + plan.vag.length + plan.bgm.length +
		o.portFiles.size + o.extra.size;
	let done = 0;
	const step = (label) => o.onProgress?.(++done, total, label);

	// ZIP entries are written one at a time, in the order they finish.
	let chain = Promise.resolve();
	const add = (rel, data) => {
		chain = chain.then(() => zip.add(prefix + rel, data));
		return chain;
	};

	const jobs = [
		...plan.bgm.map((job) => async () => {
			try {
				add(job.out, await o.convert.bgm(job, await o.readGame(job.src)));
			} catch (e) {
				failures.push({ rel: job.src, error: String(e?.message || e) });
			}
			step(job.out);
		}),
		...plan.vag.map((job) => async () => {
			try {
				// The VAG header names the source file, extension included (vagenc.c).
				add(job.out, await o.convert.vag(await o.readGame(job.src), base(job.src)));
			} catch (e) {
				// As encode-se-vag.py: ship the WAV instead; the player opens it
				// when there is no VAG.
				failures.push({ rel: job.src, error: String(e?.message || e) });
				add(job.src, await o.gameFile(job.src));
			}
			step(job.out);
		}),
	];
	let next = 0;
	const lane = async () => {
		while (next < jobs.length) await jobs[next++]();
	};
	await Promise.all(Array.from({ length: Math.max(1, o.parallel || 1) }, lane));

	for (const rel of plan.copy) {
		add(rel, await o.gameFile(rel));
		step(rel);
	}
	for (const [rel, data] of o.portFiles) { add(rel, data); step(rel); }
	for (const [rel, data] of o.extra) { add(rel, data); step(rel); }
	await chain;
	return failures;
}
