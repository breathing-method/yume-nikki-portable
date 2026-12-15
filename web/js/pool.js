// A small pool of conversion workers. MIDI jobs all go to the first worker,
// so only it loads fluidsynth and holds a copy of the soundfont.

export class WorkerPool {
	constructor(size) {
		this.workers = [];
		this.busy = [];
		this.waiting = [];
		this.calls = new Map();
		this.nextId = 1;
		this.soundfontSent = false;
		for (let i = 0; i < size; ++i) {
			const w = new Worker(new URL("./worker.js", import.meta.url), { type: "module" });
			w.onmessage = (e) => this.done(i, e.data);
			w.onerror = (e) => this.fail(i, e.message || "worker failed");
			this.workers.push(w);
			this.busy.push(false);
		}
	}

	done(index, { id, result, error }) {
		const call = this.calls.get(id);
		this.calls.delete(id);
		this.busy[index] = false;
		if (error) call.reject(new Error(error));
		else call.resolve(result);
		this.pump();
	}

	fail(index, message) {
		for (const [id, call] of this.calls) {
			if (call.worker === index) { this.calls.delete(id); call.reject(new Error(message)); }
		}
		this.busy[index] = false;
		this.pump();
	}

	pump() {
		for (let i = 0; i < this.waiting.length; ++i) {
			const task = this.waiting[i];
			const index = task.midi ? (this.busy[0] ? -1 : 0) : this.busy.findIndex((b) => !b);
			if (index < 0) continue;
			this.waiting.splice(i--, 1);
			this.busy[index] = true;
			const id = this.nextId++;
			this.calls.set(id, { ...task, worker: index });
			this.workers[index].postMessage({ id, ...task.message }, task.transfer);
		}
	}

	run(message, { midi = false, transfer = [] } = {}) {
		return new Promise((resolve, reject) => {
			this.waiting.push({ message, midi, transfer, resolve, reject });
			this.pump();
		});
	}

	terminate() {
		for (const w of this.workers) w.terminate();
	}
}
