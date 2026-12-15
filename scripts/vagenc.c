/*
 * vagenc - minimal PCM WAV -> Sony VAG ADPCM (PSP sceSasCore) encoder.
 *
 * Only used at staging time; the game's original WAV files are not modified.
 * The resulting .vag files are preferred by the PSP build's SOUND_TYPES list.
 *
 * Usage: vagenc input.wav output.vag
 */

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>

static const int ftable[16][2] = {
	{   0,   0 }, {  60,   0 }, { 115,  52 }, {  98,  55 },
	{ 122,  60 }, {   0,   0 }, {   0,   0 }, {  52,   0 },
	{  55,   2 }, {  60, 125 }, {   0,   0 }, {   0,  91 },
	{   0,   0 }, {   2, 216 }, { 125,   6 }, {   0, 151 },
};

static int16_t clamp16(int x) {
	if (x > 32767) return 32767;
	if (x < -32768) return -32768;
	return (int16_t)x;
}

static uint32_t be32(const uint8_t* p) {
	return ((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) |
		((uint32_t)p[2] << 8) | (uint32_t)p[3];
}
static uint32_t le32(const uint8_t* p) {
	return (uint32_t)p[0] | ((uint32_t)p[1] << 8) |
		((uint32_t)p[2] << 16) | ((uint32_t)p[3] << 24);
}
static void put_be32(uint8_t* p, uint32_t v) {
	p[0] = (uint8_t)(v >> 24); p[1] = (uint8_t)(v >> 16);
	p[2] = (uint8_t)(v >> 8); p[3] = (uint8_t)v;
}

int main(int argc, char** argv) {
	if (argc != 3) {
		fprintf(stderr, "usage: %s input.wav output.vag\n", argv[0]);
		return 1;
	}
	FILE* in = fopen(argv[1], "rb");
	if (!in) { perror("input"); return 1; }

	uint8_t header[12];
	if (fread(header, 1, sizeof(header), in) != sizeof(header) ||
		memcmp(header, "RIFF", 4) != 0 || memcmp(header + 8, "WAVE", 4) != 0) {
		fprintf(stderr, "not a RIFF/WAVE file: %s\n", argv[1]);
		fclose(in);
		return 1;
	}

	int rate = 22050, channels = 1, bits = 16;
	long data_off = -1;
	uint32_t data_size = 0;
	uint8_t chunk[8];
	while (fread(chunk, 1, 8, in) == 8) {
		uint32_t size = le32(chunk + 4);
		if (memcmp(chunk, "fmt ", 4) == 0) {
			uint8_t fmt[40];
			uint32_t n = size < sizeof(fmt) ? size : sizeof(fmt);
			if (fread(fmt, 1, n, in) != n) break;
			int format = fmt[0] | (fmt[1] << 8);
			if (format != 1) { fprintf(stderr, "unsupported WAV format %d\n", format); fclose(in); return 1; }
			channels = fmt[2] | (fmt[3] << 8);
			rate = (int)le32(fmt + 4);
			bits = fmt[14] | (fmt[15] << 8);
			if (size > n) fseek(in, size - n, SEEK_CUR);
		} else if (memcmp(chunk, "data", 4) == 0) {
			data_off = ftell(in);
			data_size = size;
			break;
		} else {
			fseek(in, size + (size & 1), SEEK_CUR);
		}
	}
	if (data_off < 0 || (bits != 8 && bits != 16)) {
		fprintf(stderr, "no PCM data chunk (bits=%d)\n", bits);
		fclose(in);
		return 1;
	}
	if (rate != 22050 && rate != 44100 && rate != 12000) {
		fprintf(stderr, "unsupported sample rate %d\n", rate);
		fclose(in);
		return 1;
	}

	uint32_t source_frames = data_size / channels / (bits / 8);
	// ADPCM block packing reads 28 samples for the final partial block.
	// Zero-pad the PCM explicitly so the end marker follows silence, not
	// uninitialized heap contents (which can become a click on playback).
	int16_t* pcm = (int16_t*)calloc((size_t)source_frames + 27, sizeof(int16_t));
	if (!pcm) { fclose(in); return 1; }
	fseek(in, data_off, SEEK_SET);
	for (uint32_t i = 0; i < source_frames; ++i) {
		int v = 0;
		if (bits == 8) {
			int b = fgetc(in);
			v = (b - 128) << 8;
			for (int c = 1; c < channels; ++c) fgetc(in);
		} else {
			uint8_t b[2];
			if (fread(b, 1, 2, in) != 2) { v = 0; }
			else v = (int16_t)((uint16_t)b[0] | ((uint16_t)b[1] << 8));
			for (int c = 1; c < channels; ++c) {
				uint8_t x[2];
				if (fread(x, 1, 2, in) == 2) {
					v += (int16_t)((uint16_t)x[0] | ((uint16_t)x[1] << 8));
				}
			}
			if (channels > 1) v /= channels;
		}
		pcm[i] = clamp16(v);
	}
	fclose(in);

	// Give short one-shot effects a 5 ms tail to silence. This changes only
	// the generated VAG, never the source WAV, and prevents an abrupt final
	// sample from clicking when sceSasCore reaches the VAG end flag.
	// Many source WAVs stop abruptly mid-waveform and then pad with silence,
	// so the fade must end at the last non-zero sample, not at the file end.
	uint32_t signal_end = source_frames;
	while (signal_end > 0 && pcm[signal_end - 1] == 0) --signal_end;
	uint32_t fade_frames = (uint32_t)rate / 200;
	if (fade_frames > signal_end) fade_frames = signal_end;
	if (fade_frames > 1) {
		const uint32_t fade_start = signal_end - fade_frames;
		for (uint32_t i = fade_start; i < signal_end; ++i) {
			const uint32_t remaining = signal_end - 1 - i;
			pcm[i] = (int16_t)((int32_t)pcm[i] * (int32_t)remaining
				/ (int32_t)(fade_frames - 1));
		}
		for (uint32_t i = signal_end; i < source_frames; ++i) pcm[i] = 0;
	}

	// Payload: a silent lead-in block, 28-sample blocks, then an end block.
	uint32_t blocks = (source_frames + 27) / 28;
	uint8_t* vag = (uint8_t*)calloc((size_t)(blocks + 2) * 16, 1);
	if (!vag) { free(pcm); return 1; }
	// Block 0 is a silent lead-in (standard VAG practice; SAS starts at s1=s2=0).
	int s1 = 0, s2 = 0;
	for (uint32_t b = 0; b < blocks; ++b) {
		uint8_t* out = vag + (b + 1) * 16;
		const int16_t* src = pcm + b * 28;
		int64_t best_cost = (int64_t)1 << 60;
		int best_p = 0, best_s = 0, best_last1 = 0, best_last2 = 0;
		for (int p = 0; p <= 4; ++p) {
			const int coef1 = ftable[p][0];
			const int coef2 = -ftable[p][1];
			for (int shift = 0; shift <= 12; ++shift) {
				int a = 0, z = 0;
				int ns1 = s1, ns2 = s2;
				int64_t cost = 0;
				uint8_t nibbles[14];
				for (int i = 0; i < 28; i += 2) {
					int pred1 = (ns1 * coef1 + ns2 * coef2) >> 6;
					int d1 = (int)src[i] - pred1;
					int n1 = d1 >> (12 - shift);
					if (n1 > 7) n1 = 7;
					if (n1 < -8) n1 = -8;
					int r1 = clamp16((int16_t)(n1 << (12 - shift))) + pred1;
					ns2 = clamp16(r1);

					int pred2 = (ns2 * coef1 + ns1 * coef2) >> 6;
					int d2 = (int)src[i + 1] - pred2;
					int n2 = d2 >> (12 - shift);
					if (n2 > 7) n2 = 7;
					if (n2 < -8) n2 = -8;
					int r2 = clamp16((int16_t)(n2 << (12 - shift))) + pred2;
					ns1 = clamp16(r2);

					nibbles[a++] = (uint8_t)((n1 & 0xf) | ((n2 & 0xf) << 4));
					int e1 = src[i] - ns2;
					int e2 = src[i + 1] - ns1;
					cost += e1 * e1 + e2 * e2;
					if (cost >= best_cost) break;
				}
				if (cost < best_cost) {
					best_cost = cost;
					best_p = p;
					best_s = shift;
					best_last1 = ns1;
					best_last2 = ns2;
					memcpy(out + 2, nibbles, 14);
				}
			}
		}
		out[0] = (uint8_t)((best_p << 4) | best_s);
		out[1] = 0;
		s1 = best_last1;
		s2 = best_last2;
	}
	uint8_t* end = vag + (blocks + 1) * 16;
	end[0] = 0;
	end[1] = 7; // VAG end flag

	uint32_t payload_size = (blocks + 2) * 16;
	FILE* fo = fopen(argv[2], "wb");
	if (!fo) { perror("output"); free(vag); free(pcm); return 1; }
	uint8_t vhead[0x30] = {0};
	memcpy(vhead, "VAGp", 4);
	put_be32(vhead + 4, 2);
	put_be32(vhead + 0x0c, payload_size);
	put_be32(vhead + 0x10, (uint32_t)rate);
	const char* base = strrchr(argv[1], '/');
	base = base ? base + 1 : argv[1];
	size_t len = strlen(base);
	if (len > 15) len = 15;
	memcpy(vhead + 0x20, base, len);
	fwrite(vhead, 1, sizeof(vhead), fo);
	fwrite(vag, 1, payload_size, fo);
	fclose(fo);
	free(vag);
	free(pcm);
	return 0;
}
