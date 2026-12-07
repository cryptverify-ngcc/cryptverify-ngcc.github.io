<!-- Cuishen · https://github.com/ngcc-dev/ngcc-harness/blob/main/hash-06/pseudocode.md -->
## Implementation vs specification

Source reviewed: `hash-06/src/Cuishen-{512,768,1024}/CryptHash_Cuishen-<inst>.c`
(400/410/410 lines; three separate, self-contained C99 files — the -768 and
-1024 files differ only in the IV constants and the final store width).

Verified agreements (line numbers from `CryptHash_Cuishen-512.c` unless noted):

- `ROUNDS = 64` (l.16) for both Octarx versions — matches Table 1.
- Round function `round_function()` (ll. 215–228) is a literal transcription
  of Algorithm 2, with rotations A/B/C/D = 7/31/56/20 (ll. 25–28). The
  Octarx-512 version (`Cuishen-768` ll. 25–32, 224–248) uses 18/33/47/60 and
  49/20/16/21 exactly as Algorithm 3.
- Key schedule `key_schedule()` (ll. 160–212) reproduces Algorithm 4
  word-for-word, including all message rotations
  (MA..MH = 14,43,28,19,29,63,12,6), `BA = 27` (Octarx-512: 47) and the
  counter update `c0'=c1, c1'=c0<<<2`. (b) Figure 9 (p. 13) rotates the other
  word (`c0'=c1<<<2, c1'=c0`); that rule reproduces only the empty-message KAT.
- Round-key derivation `m[0]^b[0]^cnt[0]`, `m[1]^b[1]^cnt[1]`, `m[8]^b[2]`,
  `m[9]^b[3]` (ll. 178–181) matches Alg. 4 lines 19–20 including the fact
  that the counter is *not* mixed into `w^c`, `w^d`.
- Round constants `PI[64]` (ll. 51–73) are exactly the spec's π table; the
  -768/-1024 files use the e-derived table.
- Effective cipher key width: 20 words key + 2 words counter = 1408 bits for
  Octarx-256, 24 + 2 = 1664 for Octarx-512 — matches Table 1. (The source
  comment "1280 bits" at l. 22 counts only the part passed in the `key[]`
  array; the counter is a separate argument.)
- `CF_DBL`: `lsb_separate()` (ll. 252–256) gives `P1 = t`, `P2 = t XOR 1`
  with the XOR landing on the big-endian least significant word — matches
  `P2 = t_{i-1} XOR [1]_n`. Feed-forward `XOR P1 / XOR P2` present
  (ll. 280–287).
- `finalization()` (ll. 296–330) encrypts `make_const256(2)` and
  `make_const256(3)` under key `t‖b‖m_final` + counter, with **no**
  feed-forward — matches §3.5 eqs (4)–(5).
- Cuishen-768 truncation is `store768_be()` over the first 12 of 16 output
  words, i.e. the leftmost 768 bits — matches Alg. 1 line 22.
- Counter semantics match §3.2: `(block+1)*1024` per iteration (l. 378),
  `final_counter_bits = msg_len_bits` (l. 373), and 0 for the empty message.
- **Partial-byte input is handled correctly.** `copy_partial_bits()`
  (ll. 120–134) masks the final byte with `0xFF << (8 - tail_bits)` before
  copying, so bits beyond `msg_len_bits` cannot influence the digest. This is
  the correct behaviour that hash-05 and hash-10 lack, and it matches the
  MSB-first partial-byte convention stated in the shipped ICCS `README`.
- `CryptHash()` rejects `digest_len_bits != DIGEST_BIT_LENGTH` with `-1`
  (l. 359) and rejects a NULL message with a non-zero length.

### Discrepancy 1 (spec error / ambiguity, implementation is the sane reading): `N = floor(l/1024)`

Spec §3.1 and Alg. 1 line 6 say the number of full iteration blocks is
`N = floor(l/1024)`. That is inconsistent with the padding rule whenever
`l mod 1024 > 768` (n = 256) or `> 512` (n = 512): e.g. for `l = 1000` and
n = 256 the rule gives `x = 792`, so `|M'| = 1792 = 1*1024 + 768` and one
full block *must* be absorbed, yet `floor(1000/1024) = 0`. The correct count
is `N = (l + x - |m_final|)/1024`.

The implementation does the right thing: after absorbing
`floor(l/1024)` complete blocks it compresses one extra zero-padded block when
`rem_bits > 768` (l. 386; `> 512` in the -768/-1024 files at l. 399) and then
uses an all-zero `m_final`. So this is a **specification defect**, not an
implementation one: Alg. 1 cannot parse M′ at those lengths, so it defines no
digest there.

### Discrepancy 2 (real deviation, all instances): the 128-bit counter is only 64 bits

`compress_one_block()` l. 271–272 and `finalization()` l. 310–311:

```c
counter[0] = 0;
counter[1] = (uint64_t)msg_bits_processed;
```

The high half of the 128-bit `Cnt` is hard-wired to zero. §1 of the spec
claims support for messages "up to 2^128 − 1 bits" and §2 defines `Cnt` as a
128-bit counter; the implementation therefore caps the distinguishable
message length at 2^64 − 1 bits. In practice the ICCS API only passes an
`unsigned long long msg_len_bits`, so the defect is unreachable through the
tested interface, but the stated 2^128-bit capability is not implemented and
the counter word `c0` starts at a constant instead of a message-dependent
value.

### Minor observations

- No `params.h`/`config.h`; all constants are `enum`s and `static const`
  arrays in the single instance `.c` file. The parameter spot-check above
  covers rounds, all 13 rotation constants of each Octarx version, the 64
  round constants, the key/word layout and the truncation width.
- The IV words were verified only as plausible `frac(sqrt(p))·2^64` values
  for the first Chen prime of each range (101 → `0x0cc4a61194f81760`,
  149 → `0x34e0d42e61a33f99`); the remaining 36 words were not recomputed.
- The indifferentiability, differential and MitM analyses of §5 were not
  reviewed; the security numbers in the table above are the spec's own.

## Review of 2026-11-17

All 40 IV words and all round constants were regenerated from the stated rules and match. The §5.2.2 diffusion figures were confirmed structurally. The §5.2.1 differential figures for Cases 1, 2 and 4 are contradicted by probability-1 trails through 6 rounds of Octarx-256 and 5 rounds of Octarx-512; filed as `hash-06-1`. Algorithm 1's block count `N = ⌊ℓ/1024⌋` is wrong for the longest residues, where the code processes the extra block the padding needs. All implementation trees agree with the reference for every bit length from 0 to 4,400.
