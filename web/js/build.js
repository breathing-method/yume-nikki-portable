// Building the install and update ZIPs: no page code, so the browser test
// (web/test/browser-e2e.html) runs exactly what the page runs.
import { sha256, find } from "./fs.js";
import { planInstall, runInstall } from "./install.js";
import { buildPortAssets } from "./port-assets.js";
import { browserZlib } from "./zlib.js";
import { ZipWriter } from "./zip.js";
import { WorkerPool } from "./pool.js";

const PACKAGE = new URL("../package/", import.meta.url);
const PREFIX = "YUME_NIKKI/";
export let manifest = null;

export async function loadManifest() {
	manifest = await fetchPackage("manifest.json", "json");
	return manifest;
}

// Package files keep their names across releases, so a copy the browser
// cached from an older release would not match the new manifest. "no-cache"
// revalidates every request with the server (a 304 when unchanged); a file
// that still does not match is fetched once more past the cache.
export async function fetchPackage(rel, as = "bytes") {
	const url = new URL(rel, PACKAGE);
	const want = manifest?.files?.[rel];
	for (const cache of ["no-cache", "reload"]) {
		const r = await fetch(url, { cache });
		if (!r.ok) throw new Error(`could not download ${rel} (${r.status})`);
		if (as === "json") return r.json();
		const bytes = new Uint8Array(await r.arrayBuffer());
		if (!want || await sha256(new Blob([bytes])) === want.sha256) return bytes;
	}
	throw new Error(`${rel} did not download correctly; reload and try again`);
}

export function versionFile(gameName) {
	return new TextEncoder().encode(JSON.stringify({
		port_version: manifest.port_version,
		audio_pipeline: manifest.audio_pipeline,
		game_assets: manifest.game_assets,
		game: gameName,
		made: new Date().toISOString().slice(0, 10),
		made_by: "web installer",
	}, null, "\t") + "\n");
}

export async function checkGame(folder) {
	if (!folder) return { error: "That folder has no RPG_RT.ldb. Choose the yumenikki folder inside Steam's Yume Nikki folder." };
	const ldb = find(folder.files, "RPG_RT.ldb");
	const lmt = find(folder.files, "RPG_RT.lmt");
	if (!lmt) return { error: "That folder is missing RPG_RT.lmt. Verify the game's files in Steam and try again." };
	const [hl, ht] = await Promise.all([sha256(ldb), sha256(lmt)]);
	const game = manifest.games.find((g) => g["RPG_RT.ldb"] === hl && g["RPG_RT.lmt"] === ht);
	if (!game) {
		return { error: "This doesn't look like the Steam version of Yume Nikki (0.10a). " +
			"If you changed the game, verify its files in Steam (Properties → Installed Files)." };
	}
	return { game };
}

/** Decode an MP3/OGG BGM source to 44100 Hz PCM with the browser's decoder
 * (staging: ffmpeg -ar 44100), so LAME encodes it without resampling. */
async function decodeAudio(bytes) {
	const ctx = new OfflineAudioContext(2, 1, 44100);
	const buffer = await ctx.decodeAudioData(bytes.buffer);
	const channels = [];
	for (let c = 0; c < buffer.numberOfChannels; ++c) channels.push(buffer.getChannelData(c).slice());
	return { rate: buffer.sampleRate, channels, frames: buffer.length };
}

async function portAssets(folder) {
	const spec = await fetchPackage("assets/port-assets.json", "json");
	return buildPortAssets(spec,
		async (rel) => new Uint8Array(await find(folder.files, rel).arrayBuffer()),
		(rel) => fetchPackage(`assets/${rel}`),
		browserZlib);
}

export async function buildFull(folder, game, onProgress) {
	const pool = new WorkerPool(Math.min(4, Math.max(1, (navigator.hardwareConcurrency || 2) - 1)));
	try {
		onProgress(0, 1, "Downloading the PSP program and soundfont...");
		const [eboot, soundfont, portFiles, keep] = await Promise.all([
			fetchPackage("EBOOT.PBP"), fetchPackage("bgm.sf2"), portAssets(folder),
			fetchPackage("assets/game-assets.json", "json")]);
		const plan = planInstall([...folder.files.keys()], [...portFiles.keys()], keep);
		let soundfontSent = false;
		const zip = new ZipWriter();
		const failures = await runInstall({
			plan, zip, prefix: PREFIX, portFiles,
			extra: new Map([["EBOOT.PBP", eboot], ["port_version.json", versionFile(game.name)]]),
			gameFile: async (rel) => folder.files.get(rel),
			readGame: async (rel) => new Uint8Array(await folder.files.get(rel).arrayBuffer()),
			convert: {
				vag: (bytes, name) => pool.run({ op: "vag", bytes, name }, { transfer: [bytes.buffer] }),
				bgm: async (job, bytes) => {
					if (job.kind === "decode") {
						const pcm = await decodeAudio(bytes);
						return pool.run({ op: "bgm", job: { ...job, kind: "pcm" }, input: pcm },
							{ transfer: pcm.channels.map((c) => c.buffer) });
					}
					const message = { op: "bgm", job, input: bytes };
					if (job.kind === "midi" && !soundfontSent) { message.soundfont = soundfont; soundfontSent = true; }
					return pool.run(message, { midi: job.kind === "midi", transfer: [bytes.buffer] });
				},
			},
			parallel: pool.workers.length + 1,
			onProgress: (done, total, label) => onProgress(done, total, `${done} / ${total}  ${label}`),
		});
		return { blob: zip.toBlob(), failures };
	} finally {
		pool.terminate();
	}
}

export async function buildQuick(installed, onProgress) {
	onProgress(0, 1, "Downloading...");
	const spec = await fetchPackage("assets/port-assets.json", "json");
	const zip = new ZipWriter();
	const eboot = await fetchPackage("EBOOT.PBP");
	await zip.add(`${PREFIX}EBOOT.PBP`, eboot);
	for (const rel of spec.copy) await zip.add(PREFIX + rel, await fetchPackage(`assets/${rel}`));
	await zip.add(`${PREFIX}port_version.json`, versionFile(installed?.game || manifest.games[0].name));
	onProgress(1, 1, "Done");
	return { blob: zip.toBlob(), failures: [] };
}

