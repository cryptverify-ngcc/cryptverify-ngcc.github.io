<!-- AFS-TrEDM · https://github.com/ngcc-dev/ngcc-harness/blob/main/hash-01/pseudocode.md -->
## Implementation vs specification

Checked: `hash-01/src/AFS-TrEDM-512/{afs_sbox64.c, afs_lmds1600_s6.c,
afs_p1600.c, afs_tredm.c, CryptHash_AlgorithmInstance.c}`. The three instance
directories ship **byte-identical** `.c` sources; only
`CryptHash_AlgorithmInstance.h` differs (`ALGORITHM_INSTANCE`,
`DIGEST_BIT_LENGTH`), and `afs_p1600.h` derives the round split from
`DIGEST_BIT_LENGTH`.

Verified agreements (computed, not just eyeballed):

- **S-box**: `afs64_t5_k2()` reproduces Alg. 3 line for line, including the
  explicit `ROTR32(x, 0)` in step 7 and the `^= k` placement on steps 0/1/6/7
  only.
- **Round constants**: `afs_round_lane_constant()` is exactly the §1.7 formula.
  I recomputed all 300 / 500 / 600 constants for the three tiers: each set is
  entirely **nonzero and collision-free**, confirming the check the spec
  attributes to `check_round_constants.py`.
- **IVs**: I re-derived `IV_512`, `IV_768`, `IV_1024` from the domain strings
  of Alg. 7 (FNV-1a64 seed + 25 SplitMix64 outputs) and they match the
  hard-coded tables in `afs_tredm.c:12-34`.
- **Cauchy MDS matrix `C`** (`afs_lmds1600_s6.c:34-40`) matches Table 2. I
  verified over `GF(32) = F2[a]/(a^5+a^2+1)` that **every** square minor of `C`
  is non-singular (so `C` really is MDS, branch number 6), and I solved for the
  Cauchy sets: `X = {1F, 0C, 1A, 09, 06}`, `Y = {07, 02, 0D, 1E, 08}`, which
  matches the (partly garbled) sets printed in §1.6.2 — they are disjoint with
  distinct elements, as required.
- **`xtime`** (`gf32_xtime`) is exactly the §1.6.1 map `(s4, s0, s1^s4, s2, s3)`.
- **`rho` table** matches Table 3 entry for entry; **`pi`** is
  `(x,y) -> ((x+y) mod 5, 3x mod 5)`; **`mu`** is
  `X ^ ROTR64(X,17) ^ ROTR64(X,32)` — all as §1.6.3-§1.6.5.
- **`tau_dir` and its inverse**: `tau_d(x,y) = ((y - d*x) mod 5, x)` and
  `tau_d^{-1}(x,y) = (y, (x + d*y) mod 5)`; I checked these compose to the
  identity. Direction schedule `[INF,0,1,2,3,4][ir mod 6]` matches Table 4.
- **Layer order** `M_col -> rho -> pi -> mu` matches Alg. 4, and
  `tau -> L_P -> tau^{-1}` matches Alg. 5.
- **Round counts are the specified ones**: `AFS_P1600_SPLIT_ROUNDS` = 6/10/12
  for `DIGEST_BIT_LENGTH` 512/768/1024 (`afs_p1600.h`), giving 12/20/24 total
  rounds, matching Table 1. The round index passed to `h` starts at `s`, not 0
  (`afs_p1600_h()`), so `RC32` and the direction schedule are continuous across
  the g/h boundary exactly as §1.8 requires. The per-directory
  `PERF_SPLIT_ROUNDS` defaults in the shipped Makefiles are also 6/10/12, so
  even the "performance profile" build is full-round.
- **Mode**: `absorb_prepared_block()` is exactly the five steps of §1.10 in
  order, with `T` taken after the block XOR and the feed-forward applied to the
  capacity lanes between `g` and `h`.
- **Rate/capacity split**: `rate_bits/capacity_bits` = 1024/576, 768/832,
  512/1088, and `S` starts at lane `r/64`, matching Table 1 and §1.3
  (`A[16..24]`, `A[12..24]`, `A[8..24]`).
- **Frame encoding**: `absorb_final_framed_blocks()` builds
  `M||1||0^j||enc64(|M|)||enc16(d)||enc16(r)||enc16(c)||enc16(2)` with
  big-endian fields and MSB-first bit placement, matching Alg. 2. The
  byte-aligned fast path writes the same bytes (I checked that `suffix_byte`
  can never collide with the `0x80` byte, because the suffix always ends the
  final rate block and `zero_pad = 7 mod 8` in that case).
- **Digest extraction**: `extract_digest()` writes `d/64` big-endian lanes from
  `A[r/64]`, i.e. `left_d(proj_S(X))`.

Discrepancies and observations:

- **(b) spec gap — the lane serialisation `l <-> (x,y)` is never defined.**
  §1.7 indexes round constants by a flat lane index `l in [0,24]`, §1.10
  places the rate in "lanes A[0..r/64-1]", and §1.6 indexes `rho` and `pi` by
  `(x,y)` — but the spec only says "under the lane-serialization convention of
  §1.2", and §1.2 defines no such convention. The implementation uses
  `l = x + 5y` (`AFS_IDX` in `afs_lmds1600_s6.c:23`). The alternative
  `l = 5x + y` would give a different (and incompatible) hash with the same
  written specification. This is a genuine reproducibility gap: an independent
  implementer has a 50/50 chance of not matching the KATs. **Worth reporting.**
- **(b) latent hazard — the round count is a compile-time constant while the
  mode is run-time dispatched.** `afs_tredm_hash()` (`afs_tredm.c:312-326`)
  selects `r`, `c` and the IV at run time from `digest_len_bits` and happily
  accepts all three values, but `g`/`h` use `AFS_P1600_SPLIT_ROUNDS`, fixed at
  compile time from `DIGEST_BIT_LENGTH`. In the `AFS-TrEDM-512` build,
  `afs_tredm_hash(768, ...)` would run the 768-bit rate/capacity/IV through a
  **12-round** permutation instead of the specified 20. The exported
  `CryptHash()` guards this (`digest_len_bits != DIGEST_BIT_LENGTH` -> `-11`),
  so the built library and the KATs are unaffected, but `afs_tredm_hash()` is
  an exported symbol with no such guard and its own API contract advertises all
  three lengths. This is the "hard-wired round count" pattern; here it is
  currently unreachable, so I classify it as a latent defect, not a KAT-visible
  deviation.
- **(b) no length-limit enforcement.** §1.4 caps `|M|` at `2^64 - 1` bits; the
  code accepts any `unsigned long long` (so `|M| = 2^64 - 1` is the natural
  cap) but never rejects out-of-range values — harmless in practice.
- **(b) `absorb_final_framed_blocks()` uses `unsigned` for bit offsets.** All
  the quantities involved are bounded by `2r <= 2048`, so no overflow; noted
  only because the surrounding code mixes `unsigned` and `unsigned long long`.
- **Not verified:** the claimed active-S-box lower bounds and solver UNSAT
  results of §3.3, the indifferentiability argument of §3.2, and the claim that
  the cumulative `rho` offset along the 24-lane `pi` orbit is 23 (I did not
  recompute it). No differential/linear/rotational analysis was run. The
  candidate's KATs pass in the build for all three instances
  (`hash-01/security_findings.md`), which shows self-consistency only.
- **No deviation found** in round count, padding/frame rule, rate/capacity
  split, IV, round constants, S-box, or MDS matrix. Everything the spec states
  numerically that I could recompute, I recomputed and it matched.
