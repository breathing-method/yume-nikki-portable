// The whole install, as the page runs it, from the Steam folder into a ZIP
// (OUT_ZIP), for web/test/install-compare.py to check against a staged copy.
//   gjs -m web/test/install-e2e.js
// SOUNDFONT: the subset from scripts/sf2-subset.py (build/package/bgm.sf2).
import "./wasm-shim.js";
import { planInstall, runInstall } from "../js/install.js";
import { buildPortAssets } from "../js/port-assets.js";
import { convertVag, convertBgm } from "../js/convert.js";
import { initMidi } from "../js/midi.js";
import { initMp3 } from "../js/mp3.js";
import { ZipWriter } from "../js/zip.js";
import * as io from "./io.js";

const zlib = (await import("./zlib-gjs.js")).gjsZlib;
const root = io.projectRoot();
const game = io.gameDir();
const out = io.env("OUT_ZIP");
const soundfont = io.readFile(io.env("SOUNDFONT") || io.joinPath(root, "build/package/bgm.sf2"));
const spec = JSON.parse(new TextDecoder().decode(io.readFile(io.joinPath(root, "assets/port-assets.json"))));

await initMp3(io.readFile(io.joinPath(root, "web/vendor/wasm-media-encoders/mp3.wasm")));
await initMidi(async (n) => new TextDecoder().decode(io.readFile(io.joinPath(root, "web/vendor/js-synthesizer", n))));

const paths = io.walk(game);
const readGame = async (rel) => io.readFile(io.joinPath(game, rel));
const lower = new Map(paths.map((p) => [p.toLowerCase(), p]));
const portFiles = await buildPortAssets(spec,
	async (rel) => readGame(lower.get(rel.toLowerCase())),
	async (rel) => io.readFile(io.joinPath(root, "assets", rel)), zlib);
const keep = JSON.parse(new TextDecoder().decode(io.readFile(io.joinPath(root, "assets/game-assets.json"))));
const plan = planInstall(paths, [...portFiles.keys()], keep);
io.log(`plan: ${plan.copy.length} copied, ${plan.vag.length} VAG, ${plan.bgm.length} BGM`);

const enc = new TextEncoder();
const extra = new Map([
	["EBOOT.PBP", io.readFile(io.joinPath(root, "build/player/EBOOT.PBP"))],
	["port_version.json", enc.encode(JSON.stringify({ port: "test", audio_pipeline: 1 }, null, "\t") + "\n")],
]);

const t0 = Date.now();
const zip = new ZipWriter();
const failures = await runInstall({
	plan, zip, prefix: "YUME_NIKKI/", portFiles, extra,
	gameFile: readGame, readGame,
	convert: {
		vag: async (bytes, name) => convertVag(bytes, name),
		bgm: async (job, bytes) => {
			if (job.kind === "decode") {
				// The page decodes with the browser (decodeAudioData); here ffmpeg.
				// The source's own channel count, as decodeAudioData keeps it.
				const src = io.joinPath(game, job.src);
				const n = Number(new TextDecoder().decode(await io.run(["ffprobe", "-v", "error",
					"-select_streams", "a:0", "-show_entries", "stream=channels", "-of", "csv=p=0", src])).trim());
				const raw = await io.run(["ffmpeg", "-v", "error", "-i", src, "-f", "f32le", "-ar", "44100", "-"]);
				const f = new Float32Array(raw.buffer, raw.byteOffset, raw.byteLength / 4);
				const frames = f.length / n;
				const channels = Array.from({ length: n }, (_, c) => {
					const out = new Float32Array(frames);
					for (let i = 0; i < frames; ++i) out[i] = f[n * i + c];
					return out;
				});
				return convertBgm({ ...job, kind: "pcm" }, { rate: 44100, channels, frames });
			}
			return convertBgm(job, bytes, soundfont);
		},
	},
	onProgress: (done, total, label) => { if (done % 500 === 0 || done === total) io.log(`${done}/${total} ${label}`); },
});
io.writeFile(out, zip.toBytes());
io.log(`wrote ${out} in ${Date.now() - t0} ms; ${failures.length} not converted`);
for (const f of failures) io.log(`  ${f.rel}: ${f.error}`);
