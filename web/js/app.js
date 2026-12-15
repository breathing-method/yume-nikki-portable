// The installer page: menu, folder choice, conversion and the ZIP download.
import { fromInput, fromDrop } from "./fs.js";
import { loadManifest, checkGame, buildFull, buildQuick } from "./build.js";

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];
let manifest = null;
const state = { install: null, update: null, installed: null, needsGame: false };

// ------------------------------------------------------------------ menu --

const commands = $$(".command");
const help = $("#help");
const defaultHelp = help.textContent;

function select(index, focus = true) {
	commands.forEach((c, i) => c.setAttribute("aria-current", String(i === index)));
	help.textContent = commands[index].dataset.help || defaultHelp;
	if (focus) commands[index].focus();
}

function open(index) {
	select(index, false);
	const name = commands[index].dataset.pane;
	for (const pane of $$(".pane")) pane.hidden = pane.id !== `pane-${name}`;
	return $(`#pane-${name}`);
}

commands.forEach((c, i) => {
	c.addEventListener("click", () => open(i));
	c.addEventListener("focus", () => select(i, false));
	c.addEventListener("mouseenter", () => { help.textContent = c.dataset.help; });
	// Back to the selected command's help when the pointer leaves.
	c.addEventListener("mouseleave", () => {
		const selected = commands.find((s) => s.getAttribute("aria-current") === "true");
		help.textContent = selected?.dataset.help || defaultHelp;
	});
});

document.addEventListener("keydown", (e) => {
	if (e.target.matches("input, textarea")) return;
	const inMenu = commands.includes(document.activeElement);
	const current = Math.max(0, commands.findIndex((c) => c.getAttribute("aria-current") === "true"));
	if (inMenu && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
		e.preventDefault();
		select((current + (e.key === "ArrowDown" ? 1 : commands.length - 1)) % commands.length);
	} else if (inMenu && (e.key === "z" || e.key === "Z" || e.key === "Enter")) {
		e.preventDefault();
		const pane = open(current);
		$("button, a[href], summary, label.button", pane)?.focus();
	} else if (!inMenu && (e.key === "Escape" || e.key === "x" || e.key === "X")) {
		select(current);
	}
});
for (const label of $$("label.button")) {
	label.tabIndex = 0;
	label.addEventListener("keydown", (e) => {
		if (e.key === "Enter" || e.key === " ") { e.preventDefault(); $("input", label).click(); }
	});
}
open(0);

// ------------------------------------------------------------- helpers --

function status(name, text, kind = "") {
	const el = $(`[data-status="${name}"]`);
	el.textContent = text;
	el.className = `status ${kind}`;
}
function show(step, visible = true) { $(`[data-step="${step}"]`).hidden = !visible; }

function progress(name) {
	const box = $(`[data-progress="${name}"]`);
	box.hidden = false;
	const fill = $(".fill", box);
	const label = $("[data-label]", box);
	return (done, total, text) => {
		fill.style.width = `${Math.round((done / total) * 100)}%`;
		label.textContent = text;
	};
}

function offerDownload(name, blob) {
	const link = $(`[data-download="${name}"]`);
	if (link.href) URL.revokeObjectURL(link.href);
	link.href = URL.createObjectURL(blob);
	link.textContent = `${link.textContent.replace(/ \(.*\)$/, "")} (${(blob.size / 1e6).toFixed(0)} MB)`;
}

// ------------------------------------------------------- game folders --

function wireFolder(name, onFolder) {
	const input = $(`[data-folder="${name}"]`);
	const drop = $(`[data-drop="${name}"]`);
	const take = async (getFolder) => {
		status(`${name}-folder`, "Reading the folder...");
		try {
			const folder = await getFolder();
			const check = await checkGame(folder);
			if (check.error) { status(`${name}-folder`, check.error, "error"); return; }
			status(`${name}-folder`, `Found ${check.game.name}: ${folder.files.size} files.`, "ok");
			onFolder(folder, check.game);
		} catch (e) {
			status(`${name}-folder`, `Could not read the folder: ${e.message}`, "error");
		}
	};
	input.addEventListener("change", () => take(async () => fromInput(input.files)));
	drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("over"); });
	drop.addEventListener("dragleave", () => drop.classList.remove("over"));
	drop.addEventListener("drop", (e) => {
		e.preventDefault();
		drop.classList.remove("over");
		take(() => fromDrop(e.dataTransfer));
	});
}

// ----------------------------------------------------------- building --

async function run(name, build) {
	const button = $(`[data-action="${name}-build"]`);
	button.disabled = true;
	const report = progress(name);
	const t0 = performance.now();
	try {
		const { blob, failures } = await build(report);
		const secs = Math.round((performance.now() - t0) / 1000);
		report(1, 1, `Done in ${secs} s.` + (failures.length
			? ` ${failures.length} sound(s) could not be converted and will use the original WAV.` : ""));
		offerDownload(name, blob);
		show(`${name}-done`);
		$(`[data-download="${name}"]`).focus();
	} catch (e) {
		report(0, 1, `Something went wrong: ${e.message}`);
		$(`[data-progress="${name}"] [data-label]`).classList.add("error");
	} finally {
		button.disabled = false;
	}
}

// ------------------------------------------------------------- install --

wireFolder("install", (folder, game) => {
	state.install = { folder, game };
	show("install-build");
	show("install-done", false);
});
$('[data-action="install-build"]').addEventListener("click", () =>
	run("install", (report) => buildFull(state.install.folder, state.install.game, report)));

// -------------------------------------------------------------- update --

function planUpdate(installed) {
	state.installed = installed;
	show("update-done", false);
	if (!installed) {
		state.needsGame = true;
		status("update-version", "Without a version file the update rebuilds everything.");
	} else if (installed.port_version === manifest.port_version) {
		status("update-version", `Your PSP already has the latest version, ${manifest.port_version}.`, "ok");
		show("update-folder", false);
		show("update-build", false);
		return;
	} else {
		state.needsGame = installed.audio_pipeline !== manifest.audio_pipeline ||
			installed.game_assets !== manifest.game_assets;
		status("update-version", `Your PSP has ${installed.port_version}; the latest is ${manifest.port_version}.` +
			(state.needsGame ? "" : " Only the PSP program and the port's pictures change: a small download."), "ok");
	}
	show("update-folder", state.needsGame);
	show("update-build", !state.needsGame);
	$('[data-heading="update-build"]').textContent = state.needsGame ? "3. Make the update" : "2. Make the update";
}

$('[data-file="update-version"]').addEventListener("change", async (e) => {
	try {
		const installed = JSON.parse(await e.target.files[0].text());
		if (!installed.port_version) throw new Error("no version in it");
		planUpdate(installed);
	} catch (err) {
		status("update-version", `That isn't a port_version.json file (${err.message}).`, "error");
	}
});
$('[data-action="update-unknown"]').addEventListener("click", () => planUpdate(null));
wireFolder("update", (folder, game) => {
	state.update = { folder, game };
	show("update-build");
});
$('[data-action="update-build"]').addEventListener("click", () =>
	run("update", (report) => state.needsGame
		? buildFull(state.update.folder, state.update.game, report)
		: buildQuick(state.installed, report)));

// ---------------------------------------------------------------- start --

(async () => {
	try {
		manifest = await loadManifest();
		$("#version").textContent = `Version: ${manifest.port_version}`;
	} catch (e) {
		$("#version").textContent = `The installer's files could not be loaded (${e.message}).`;
		for (const b of $$('[data-action], input[type="file"]')) b.disabled = true;
	}
	if (typeof Worker === "undefined" || typeof CompressionStream === "undefined" || !crypto.subtle) {
		$("#version").textContent += " This browser is too old for the installer; use a current Chrome, Edge, Firefox or Safari.";
	}
})();
