// Runs the page's full install and quick update with the game files served by
// web/test/serve-e2e.py, and posts the ZIPs back for install-compare.py.
import { loadManifest, checkGame, buildFull, buildQuick } from "../js/build.js";

const post = (path, body) => fetch(path, { method: "POST", body });
const log = (text) => { document.getElementById("out").textContent += "\n" + text; return post("/log", text); };

try {
	await log(`browser: ${navigator.userAgent}`);
	const manifest = await loadManifest();
	await log("manifest loaded");
	const list = await (await fetch("/game-list.json")).json();
	await log(`${list.length} game files listed`);
	const files = new Map();
	let next = 0;
	const lane = async () => {
		while (next < list.length) {
			const rel = list[next++];
			const r = await fetch("/game/" + rel.split("/").map(encodeURIComponent).join("/"));
			if (!r.ok) throw new Error(`${rel}: ${r.status}`);
			files.set(rel, new File([await r.blob()], rel.split("/").pop()));
		}
	};
	await Promise.all(Array.from({ length: 8 }, lane));
	await log("game files fetched");
	const folder = { root: "yumenikki", files };
	const check = await checkGame(folder);
	if (check.error) throw new Error(check.error);
	await log(`game: ${check.game.name}, ${files.size} files; port ${manifest.port_version}`);

	const t0 = performance.now();
	let last = 0;
	const full = await buildFull(folder, check.game, (done, total, label) => {
		if (done - last >= 500 || done === total) { last = done; log(`${label}`); }
	});
	await log(`full install: ${(full.blob.size / 1e6).toFixed(1)} MB in ${Math.round(performance.now() - t0)} ms, ` +
		`${full.failures.length} not converted ${JSON.stringify(full.failures)}`);
	await post("/result/install.zip", full.blob);

	const quick = await buildQuick({ port_version: "0.0.1", game: check.game.name }, () => {});
	await post("/result/quick.zip", quick.blob);
	await log("quick update built");
} catch (e) {
	await log(`FAILED: ${e?.stack || e}`);
}
await post("/result/done", "1");
