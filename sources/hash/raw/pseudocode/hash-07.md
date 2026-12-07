<!-- Dragon · https://github.com/ngcc-dev/ngcc-harness/blob/main/hash-07/pseudocode.md -->
## Implementation vs specification

Source reviewed: `hash-07/src/Dragon-*/CryptHash_AlgorithmInstance.{c,h}`.
The `.c` file is identical for Dragon-512 / -768 / -1024 (191 lines); the
three XOF instances share a second, 245-line variant that adds a real
multi-block squeeze loop. All instance parameters live in the header.

Verified agreements:

- `TOTAL_ROUNDS 16`, `RC[16]` (c ll. 18–25) equal spec Table 3 exactly, and
  `ra,rb,rc,rd,re = 1,10,24,33,49` (l. 28) equal the spec's offsets.
- `Update()` (ll. 36–52) is a statement-by-statement transcription of the
  spec's Update; `phi()` (ll. 55–67) applies the five diagonals
  `(S[0][j],S[1][j+1],...)` then the five columns, i.e. `phi = Col o Diag`;
  `permutation()` does `iota` then `phi` per round — matches `R_i = phi o iota_i`.
- Per-instance `CAPACITY_BITS` = 576 / 832 / 1088 (and the same for the three
  XOFs), with `RATE_BITS = 1600 - CAPACITY_BITS` — matches Tables 4 and 6 for
  all six instances. `SQUEEZE_BIT_LENGTH` = 1280 / 1152 / 1024 matches r' in
  Table 6.
- IV loading: the header stores the IV array in **reverse** spec order
  (`IV[0] = IV_{n_c-1}`, documented in the header comment) and the code reads
  `IV[IV_LANE_NUM-1-i]` into lane `i`, so lane j receives spec `IV_j`. The
  9 lanes of Dragon-512 and of Dragon-XOF-256 were checked against Table 5;
  they match. The rate lanes start at zero (`u64 X[5][5] = {0}`).
- Message-to-lane mapping (ll. 111–114): `msg` bytes `8i..8i+7` are loaded
  big-endian into lane `24-i`, i.e. the first wire word goes to lane 24 and
  the last to lane `25-n_r` — exactly the spec's `M_i -> lane 25-n_r+i` with
  `M' = M_{n_r-1}||...||M_0`.
- Feed-forward: the capacity lanes are copied to `S[]` before the permutation
  and XORed back afterwards (ll. 108–120, 161–169) — matches
  `X <- P(X) XOR (0^r || right_c(X))`. In the final block the save happens
  *after* `X[0][0] ^= 1`, which is correct: the spec's line 9 operates on the
  state that already contains `C`.
- Final-block rule (ll. 126–184): `X[0][0] ^= (!need_extra_zero_block)`
  implements the spec's exception that `M_rem || 1` filling a whole block is
  *not* domain separated and the following `0^r` block carries `C` instead.
  The `t = 0` case yields `pad_block[0] = 0x80`, i.e. `1 || 0^(r-1)`.
- Digest extraction (ll. 186–189): lane `n_d-1` first, lane 0 last, each
  big-endian — matches `D = D_{n_d-1}||...||D_0` of §2.5.4. For every fixed
  instance `n_d < n_c`, so the digest comes entirely from the capacity, as
  §2.7 assumes (`c > h`).
- **Partial-byte input is handled correctly** (ll. 134–139):
  `pad_block[k] = msg[k] & (0xFF << (8-partial_bits)); pad_block[k] |= 0x80 >> partial_bits;`
  masks the bits beyond `msg_len_bits` before inserting the `1` bit, so the
  digest depends only on the declared bits. This is the correct behaviour that
  hash-05 and hash-10 lack.
- XOF squeeze loop (XOF `.c` ll. 211–241): honours the caller's
  `digest_len_bits` for any ν, emitting `SQUEEZE_BIT_LENGTH` bits per
  permutation call with the feed-forward applied between squeezes, and
  bit-accurate MSB-first assembly via `copy_bits_msb()`. This matches Fig. 1
  lines 11–16. The fixed `DIGEST_BIT_LENGTH` in the header is only the value
  advertised to the KAT harness.

**No deviation from the specification was found for hash-07.** Parameter
constants, round constants, rotation offsets, lane mapping, padding,
domain-separation rule, feed-forward and digest order all agree.

### Minor observations (not deviations)

- `CryptHash()` in the fixed-output instances ignores `digest_len_bits`
  entirely: it always writes `DIGEST_LANE_NUM` lanes and returns 0. A caller
  passing a smaller value gets a buffer overflow; a caller passing a larger
  one gets a short, silently-truncated answer. The XOF variant only rejects
  `digest_len_bits < 0`. Filed as `hash-07-2`.
- `ROTL64(x, shift)` is undefined behaviour for `shift == 0`, but no rotation
  constant used is 0, so it is unreachable.
- The security claims hold "for messages of length up to 2^64 bits" (§2.7);
  the implementation's absorbing loop uses `unsigned long long` throughout and
  has no lower internal limit.

### Verified on 2026-11-17

- All six IV tables were recomputed from the stated rule and match the headers
  and Table 5: the stream `SM3(string ‖ ctr)` for a 32-bit big-endian counter
  from 0 fills `IV_{n_c-1}` first and `IV_0` last, with the strings
  `Dragon-512|IV|r=1024|c=576|` and `Dragon-XOF-256|IV|r=1024|c=576|r'=1280|`
  and their analogues.
- Table 7 (bit-level diffusion) reproduces exactly: 568 and 1600 fully diffused
  bits after one and two forward rounds, 0, 879 and 1600 after one, two and
  three inverse rounds.
- Table 9 reproduces (correlation 1 after one round, 2^-0.42 after two for the
  listed pair). The listed two-round pair is not the strongest single-bit pair:
  the same input difference `S[2][0]` bit 39 gives 2^-0.22 on `S[3][2]` bit 0.
  After three rounds no single-bit pair exceeded the noise floor of a
  2^22-sample scan over all 1600 input bits (about 2^-8.5).

### Not verified

- The mode's security proof (§4.1), the MILP trail searches and UNSAT bounds
  (§4.2.3), and the integral search (§4.2.5) were not re-run; the numbers in
  the parameter table are the spec's claims.
