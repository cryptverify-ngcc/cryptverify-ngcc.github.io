<!-- TaiChi · https://github.com/ngcc-dev/ngcc-harness/blob/main/hash-25/pseudocode.md -->
## Implementation vs specification

Checked: `src/TaiChi-{512,768,1024}/CryptHash_AlgorithmInstance.c`. The three
files are identical apart from `#define TAICHI_INSTANCE` and the output stage
(512 and 768 differ only in that `#define` and a comment; 1024 adds the squeeze
Step). `drng.c` is the unmodified official DRNG. All 3 instances PASS KAT.

Verified:

- **Rate/capacity split.** `RATE_BITS` = 1408 / 1152 / 896 and
  `CAPACITY_WORDS = (1920 - RATE_BITS)/64` = 8 / 12 / 16, so
  (r, c) = (1408,512), (1152,768), (896,1024) and r + c = 1920 with 30 lanes in
  every case ✓ Table 1.2. c = d holds ✓.
- **Round count is 12** (`for(t = 0; t < 12; t++)`) for both P1 and P2 ✓ §1.6.2.
  No reduced-round shortcut.
- **Round order** inside the loop is MRM → S-box → Π10 → constants ✓ Algorithm 3.
- **MRM parameters.** `n1[16]`, `n2[16]`, `m[16]` reproduce spec Table 1.3
  entry for entry (all 48 values checked), and the six output rotations
  (0, 15, 48, 63, 6, 33) match Algorithm 6 ✓.
- **S-box.** All five equations match Algorithm 4 verbatim, including the
  `~0ULL ^ a1` complement in `b1` ✓.
- **Π10.** `np = (10*(n+1) % 31) - 1; ip = np/5; jp = np%5` ✓ Algorithm 9.
- **Round constants.** `precompute_RC()` reproduces the §1.6.6 LFSR exactly
  (taps `s'_0 = s_6`, `s'_1 = s_0 ⊕ s_6`, shift for the rest; bit positions
  {0,2,3,6,13,28,59}). I computed q = 0..9 by hand from the code and they match
  spec Table 1.4 exactly (1, 4, 8, 0x40, 0x2000, 0x10000000,
  0x0800000000000000, 5, 0xc, 0x48) ✓. `q = (b-1)*60 + 5t + j` and the XOR into
  lanes 0..4 (row 0) after Π10 ✓ Algorithm 8. **The P1/P2 domain separation via
  the constant offset 60 is present** (`TaiChi_P1` → b=1, `TaiChi_P2` → b=2).
- **Step function.** `TaiChi_Step()` matches Algorithm 1 line for line,
  including `L' = C` and `R' = B ⊕ C` ✓.
- **Domain tags.** `enc(Ab)=1, enc(Fin)=2, enc(Sq)=3` XORed into `state[29]`,
  the last capacity lane, before P1 ✓ §1.4; the reserved value 0 is never used.
- **Padding.** `TaiChi_Padding()` appends `1`, advances to the smallest
  `total_bits ≡ r−1 (mod r)`, then appends the second `1`, giving a total
  length ≡ 0 (mod r). I checked the boundary case `|M| ≡ r−1 (mod r)`: it
  correctly produces `j = r−1` and one extra block, matching
  `|M| + 2 + j ≡ 0 (mod r)` ✓ §1.3. Trailing partial-byte message bits are
  masked off before the `1` is written.
- **Initial state** `S = L = R = 0` ✓ §1.5; absorb tag `Ab` on all blocks but
  the last, `Fin` on `M_{α−1}` ✓ Algorithm 2.
- **Output.** 512 and 768 take `⌊S0⌋_d` with no squeeze ✓ §1.7.1/§1.7.2.
  **1024 performs exactly one squeeze Step** with an all-zero block and tag
  `Sq`, writing 112 bytes of S0 then 16 bytes of S1 — precisely
  `H = S0 || ⌊S1⌋_128` of §1.7.3 ✓.
- **`ROTL64(x, 0)`** is `(x << 0) | (x >> ((64-0)&63))` = `x`, i.e. the `&63`
  mask makes the six zero rotation amounts in `m[]` well-defined (contrast
  hash-23, which has the same situation without the mask) ✓.
- **Digest-length check.** `CryptHash()` returns −1 unless
  `digest_len_bits == TAICHI_INSTANCE` ✓.

Discrepancies and notes:

- **No round-count, padding, rate/capacity or domain-separation deviation was
  found.** All three instances implement 12 rounds, the `10*1` pad, the Table
  1.2 splits, the three-way phase tag and the P1/P2 constant-offset separation
  as specified, and the per-instance squeeze schedule (0/0/1) is correct.
- **(b) Spec ambiguity — bit order of `enc(D)` inside the c-bit capacity
  string.** §1.4 says `enc(D)` is "zero except in its two least-significant
  bits" but never fixes how the c-bit string maps onto the capacity lanes. The
  implementation XORs into bit 0 of `state[29]` (the last lane). This is the
  natural reading given §1.6.1's "each lane a 64-bit little-endian word", and
  the KATs make it normative, but the spec does not state it.
- **(a) Non-reentrancy / redundant work:** `precompute_RC()` is called at the
  top of **every** `P1920()` invocation and writes a file-scope mutable
  `static uint64_t RC[120]`. This recomputes the 120-constant table twice per
  Step (pure waste) and makes the library **not thread-safe**: two threads
  hashing concurrently race on `RC[]`. The values written are always identical,
  so the race is benign on any real platform, but it is a data race by the C
  memory model and the array should be `const`/computed once.
- **(a) Minor error handling:** on `malloc` failure `TaiChi_Hash()` returns
  without writing `digest`, yet `CryptHash()` still returns 0 — a silent
  success with an uninitialised digest buffer.
- **Spec-acknowledged claim ceiling (not an implementation defect):** §2.1 caps
  preimage security at `2^c` because of the "projected inverse-rate route", and
  since `c = d` for all three instances the spec explicitly states that TaiChi
  has **no capacity margin beyond the digest size**. §2.1 also says second-
  preimage resistance is only an upper bound (`λ_sec ≤ min{d, c}`) and that no
  proof is given. Worth carrying forward: the 2c-bit hidden state does *not*
  buy security above 2^c under the spec's own analysis.

Coverage: no independent differential/linear/algebraic analysis of P1920 was
attempted; §2.4–§2.5's MILP and statistical screening results were read but not
re-derived. The IFS-mode proof of §2.2 was not audited.
