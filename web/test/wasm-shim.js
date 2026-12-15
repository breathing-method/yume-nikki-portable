// gjs exposes WebAssembly.compile/instantiate but they throw ("WebAssembly
// Promise APIs not supported in this runtime"); the vendored loaders need
// them. Under gjs, replace them with the synchronous API. Browsers and Node
// are left alone.
if (!globalThis.process) {
	WebAssembly.compile = async (bytes) => new WebAssembly.Module(bytes);
	WebAssembly.instantiate = async (source, imports) => {
		if (source instanceof WebAssembly.Module) return new WebAssembly.Instance(source, imports);
		const module = new WebAssembly.Module(source);
		return { module, instance: new WebAssembly.Instance(module, imports) };
	};
}
