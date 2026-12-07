<!-- LLH · https://github.com/ngcc-dev/ngcc-harness/blob/main/hash-16/pseudocode.md -->
## Implementation vs specification

Checked: `src/LLH-*/llh_core.c` (the algorithm) and
`src/LLH-*/CryptHash_AlgorithmInstance.c` (the API wrapper, which `#include`s
`llh_core.c` after `#define W ...`; `hash-16/Makefile` correctly compiles only
`CryptHash_AlgorithmInstance.c` + `drng.c`). The LLH_ASIC tree was ignored as
instructed. The four `llh_core.c` copies differ only in `word_t`/`llh_rotl`
(32 / 64 / 96-as-{u32,u64} / `__uint128_t`), the `SIGMA` table and the `RC`
table.

Verified agreements:

- **Rounds:** `NR_DEFAULT = 8 + (W/32)*8` gives 16 / 24 / 32 / 40, identical to
  the spec rule `N_r = 8 + ceil(w/4)` and to Table 1-3 for all four w. **No
  round reduction.**
- **Rate/capacity:** `RATE_ROWS 8`, `CAP_ROWS 16`, `ROWS 24` ⇒ r = 8w,
  c = 16w, b = 24w — matches Table 1-3 for every instance.
- **S6:** `llh_round`'s six `T[]` equations are exactly
  `x_k ^ x_{k+2} ^ (x_{k+1} & x_{k+3})` over each of the four columns
  {0,4,8,12,16,20}, {1,5,…}, {2,6,…}, {3,7,…}, with `WORD_NOT` applied on rows
  k = 0,1,3,4 and not on k = 2,5 — i.e. XOR with `0x1B = 0b011011` in the
  spec's LSB-first 6-bit convention. Exact match.
- **Derangement:** I extracted the image of spec Table 2-3 (page 9 of the PDF,
  it is a figure and not extractable as text) and compared it to the six
  `LLH_MIX_FAMILY` index tuples. The spec's output matrix is
  `4 9 18 23 / 8 1 22 15 / 12 17 6 3 / 20 5 10 19 / 0 21 14 11 / 16 13 2 7`,
  identical to the code's tuples. It is a genuine derangement (no fixed point)
  and a bijection on 0..23.
- **D matrix:** `LLH_MIX_FAMILY` computes `R'_j = XOR_{i != j} R_i`, which is
  right-multiplication by the spec's `D` over GF(2). Match.
- **ShiftRows:** all 24 `SIGMA` values match spec Table 2-4 for each of
  w = 32, 64, 96, 128 (checked all 96 entries).
- **AddConstant:** `state[23] ^= rc` = `W_23 ^= RC_t` (last word only). All
  round constants match Appendix A tables A-1…A-4 (16 / 24 / 32 / 40 entries,
  the digits of frac(e)); the w = 64 and w = 128 tables are literally the
  w = 32 stream re-segmented, as the spec's derivation rule requires.
- **Mode:** `hash_process_block` = `permutation(); capacity ^= prev_capacity;
  rate ^= block` = `S^(i) = P(S^(i-1)) ⊕ (M_i ‖ S^(i-1)_cap)` of Sect. 2.2.2(2),
  and `hash_final` performs the final `P` and reads the first 8 words —
  Sect. 2.2.2(3). Match.
- **Initialization:** `hash_init` writes the 64-bit message length into the
  last 64 bits of the state: `row[23] = L` for w >= 64, and `row[22] = L_lo32,
  row[23] = L_hi32` for w = 32 (where a single word is only 32 bits). Under the
  little-endian word/byte convention of Sect. 2.2.1 this is the same
  `0^(b-64) ‖ L` for w = 32 and 64. For w = 96 and 128 the code stores L in
  bits 0..63 of word 23 and leaves the last w−64 state bits zero, which the
  formula does not determine; the C code, the RTL and the KATs agree with each
  other.
- **Padding:** `hash_final` appends a block only when `buf_len != 0`, filling
  with `0xFF` — i.e. `1*` padding, and no padding at all when `L mod r == 0`.
  Exactly Sect. 2.2.1 rules (1) and (2).
- **Bit order:** `load_word` is little-endian (`0A 01 03 04 -> 0x0403010A`, the
  spec's own example), and the non-byte-aligned tail handling in
  `CryptHash_AlgorithmInstance.c` reverses the API's MSB-first tail bits into
  LSB-first and ORs in `0xFF << rem_bits`. For the spec's example (2-bit
  message "10") this yields `0xFD`, exactly the value the spec states.

Discrepancies: **none found.** No round-count reduction, no altered padding
rule, no rate/capacity mismatch, and no constant hard-wired that the spec says
should vary (in particular `N_r`, `SIGMA` and `RC` all scale with `w`).

Notes / observations (not deviations):

- The padding is `1*` with no length field in the message stream; message
  encoding injectivity depends entirely on `L` in the initial state. The spec
  is explicit about this, and the API always supplies `L`, so it is sound for
  the one-shot interface — but any incremental/streaming API built on
  `hash_init/hash_absorb/hash_final` must know `L` up front. The shipped
  `hash_init(ctx, msg_len_bits)` signature reflects that constraint.
- `llh_rotl` is UB for a 0-bit rotation; no `SIGMA` entry is 0 for any w.
- The w = 96 instance emulates a 96-bit word as `{uint32 hi, uint64 lo}` with a
  hand-written branchy rotation. I reviewed the branches (n<32, n==32, …) and
  found no boundary error, but I did not exhaustively test them; the KAT for
  LLH-768 passes, which exercises the concrete `SIGMA` values used.
- `CryptHash()` correctly validates `digest_len_bits` and NULL pointers, unlike
  several sibling candidates.
- Not verified: the "ultra-low latency" depth claims, and any cryptanalysis of
  the super S-box `S24` or of the reduced-round permutation. The spec contains
  no differential/linear bound tables to check against.

## Review of 2026-11-17

S6, the derangement matrix, σ, the round counts and all 112 round constants were recomputed and match the code and Appendix A. The reference and optimized C trees agree for every bit length from 0 to 11 blocks. The submitted ASIC RTL does not: its padder discards a short final block; filed as `hash-16-1`. The optimized AVX-512 path uses aligned loads on unaligned table entries and crashes when enabled, but the shipped Makefiles force the AVX2 path.
