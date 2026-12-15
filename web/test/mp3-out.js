// Encodes the Music WAV named by TRACK (from the game folder, or WAV_PATH) to
// OUT_MP3 with web/js/mp3.js, for web/test/mp3-check.py to compare.
import "./wasm-shim.js";
import { initMp3, encodeBgm } from "../js/mp3.js";
import { readWav } from "../js/wav.js";
import * as io from "./io.js";

const out = io.env("OUT_MP3");
const path = io.env("WAV_PATH") || io.joinPath(io.gameDir(), "Music", io.env("TRACK"));
await initMp3(io.readFile(io.joinPath(io.projectRoot(), "web/vendor/wasm-media-encoders/mp3.wasm")));
const pcm = readWav(io.readFile(path));
const t0 = Date.now();
const mp3 = await encodeBgm(pcm);
io.writeFile(out, mp3);
io.log(`${path}: ${pcm.frames} frames at ${pcm.rate} Hz, ${pcm.channels.length} ch -> ${mp3.length} bytes in ${Date.now() - t0} ms`);
