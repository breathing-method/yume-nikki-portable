// File access for the tests: gjs (GLib) now, Node when available.
// Run with: gjs -m web/test/<test>.js   or   node web/test/<test>.js

const isGjs = typeof imports !== "undefined" || typeof globalThis.print === "function" && !globalThis.process;
export const isNode = !isGjs;

let GLib = null;
let nodeFs = null;
let nodePath = null;
if (isGjs) {
	GLib = (await import("gi://GLib")).default;
} else {
	nodeFs = await import("node:fs");
	nodePath = await import("node:path");
}

export function readFile(path) {
	if (GLib) {
		const [ok, bytes] = GLib.file_get_contents(path);
		if (!ok) throw new Error(`cannot read ${path}`);
		return bytes;
	}
	return new Uint8Array(nodeFs.readFileSync(path));
}

export function writeFile(path, data) {
	if (GLib) {
		GLib.file_set_contents(path, data);
		return;
	}
	nodeFs.writeFileSync(path, data);
}

export function exists(path) {
	if (GLib) return GLib.file_test(path, GLib.FileTest.EXISTS);
	return nodeFs.existsSync(path);
}

export function listDir(path) {
	if (GLib) {
		const dir = GLib.Dir.open(path, 0);
		const names = [];
		let name;
		while ((name = dir.read_name()) !== null) names.push(name);
		dir.close();
		return names.sort();
	}
	return nodeFs.readdirSync(path).sort();
}

export function isDir(path) {
	if (GLib) return GLib.file_test(path, GLib.FileTest.IS_DIR);
	return nodeFs.statSync(path).isDirectory();
}

export function env(name) {
	if (GLib) return GLib.getenv(name);
	return globalThis.process.env[name] ?? null;
}

export function homeDir() {
	if (GLib) return GLib.get_home_dir();
	return globalThis.process.env.HOME;
}

export function joinPath(...parts) {
	return parts.join("/").replace(/\/+/g, "/");
}

export function log(...args) {
	if (typeof print === "function" && GLib) print(args.join(" "));
	else console.log(...args);
}

export function exit(code) {
	if (GLib) {
		if (code) imports.system.exit(code);
		return;
	}
	globalThis.process.exitCode = code;
}

export function projectRoot() {
	// web/test/io.js -> repository root (no URL class in gjs).
	const path = decodeURIComponent(import.meta.url.replace(/^file:\/\//, ""));
	return path.replace(/\/web\/test\/[^/]*$/, "");
}

export function gameDir() {
	return env("GAME_SRC")
		|| joinPath(homeDir(), ".local/share/Steam/steamapps/common/Yume Nikki/yumenikki");
}

/** Run a command; returns its stdout bytes. Throws on failure. */
export async function run(argv) {
	if (GLib) {
		const Gio = (await import("gi://Gio")).default;
		const proc = Gio.Subprocess.new(argv, Gio.SubprocessFlags.STDOUT_PIPE | Gio.SubprocessFlags.STDERR_SILENCE);
		const [, stdout] = proc.communicate(null, null);
		if (!proc.get_successful()) throw new Error(`${argv[0]} failed`);
		return stdout ? stdout.toArray() : new Uint8Array(0);
	}
	const { execFileSync } = await import("node:child_process");
	return new Uint8Array(execFileSync(argv[0], argv.slice(1), { maxBuffer: 1 << 30 }));
}

/** Every file under dir, as "/" separated relative paths. */
export function walk(dir, prefix = "") {
	const out = [];
	for (const name of listDir(dir)) {
		const path = joinPath(dir, name);
		if (isDir(path)) out.push(...walk(path, prefix + name + "/"));
		else out.push(prefix + name);
	}
	return out;
}
