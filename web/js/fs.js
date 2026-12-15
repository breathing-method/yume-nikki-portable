// The user's Yume Nikki folder, from <input webkitdirectory> or a drop.
// Returns {root, files: Map<relativePath, File>} for the folder that holds
// RPG_RT.ldb (the user may pick its parent, such as "Yume Nikki").

function fromList(entries) {
	// entries: [{path: "a/b/c.ext", file}]
	const ldb = entries
		.filter((e) => e.path.split("/").pop().toLowerCase() === "rpg_rt.ldb")
		.sort((a, b) => a.path.length - b.path.length)[0];
	if (!ldb) return null;
	const root = ldb.path.slice(0, ldb.path.length - "rpg_rt.ldb".length);
	const files = new Map();
	for (const e of entries) {
		if (e.path.startsWith(root)) files.set(e.path.slice(root.length), e.file);
	}
	return { root: root.replace(/\/$/, ""), files };
}

/** From an <input type=file webkitdirectory> FileList. */
export function fromInput(fileList) {
	return fromList([...fileList].map((file) => ({ path: file.webkitRelativePath || file.name, file })));
}

function readAll(reader) {
	return new Promise((resolve, reject) => {
		const out = [];
		const more = () => reader.readEntries((batch) => {
			if (!batch.length) resolve(out);
			else { out.push(...batch); more(); }
		}, reject);
		more();
	});
}

async function walk(entry, prefix, out) {
	if (entry.isFile) {
		const file = await new Promise((resolve, reject) => entry.file(resolve, reject));
		out.push({ path: prefix + entry.name, file });
	} else if (entry.isDirectory) {
		for (const child of await readAll(entry.createReader())) {
			await walk(child, prefix + entry.name + "/", out);
		}
	}
}

/** From a drop event's DataTransfer (folders only work this way). */
export async function fromDrop(dataTransfer) {
	const entries = [...dataTransfer.items]
		.map((item) => item.webkitGetAsEntry?.())
		.filter(Boolean);
	const out = [];
	for (const entry of entries) await walk(entry, "", out);
	return fromList(out);
}

export async function sha256(blob) {
	const digest = await crypto.subtle.digest("SHA-256", await blob.arrayBuffer());
	return [...new Uint8Array(digest)].map((b) => b.toString(16).padStart(2, "0")).join("");
}

/** The file at rel, ignoring case (Windows folders keep any case). */
export function find(files, rel) {
	if (files.has(rel)) return files.get(rel);
	const lower = rel.toLowerCase();
	for (const [path, file] of files) if (path.toLowerCase() === lower) return file;
	return null;
}
