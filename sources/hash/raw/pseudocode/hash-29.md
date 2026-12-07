<!-- XRH-2 · https://github.com/ngcc-dev/ngcc-harness/blob/main/hash-29/pseudocode.md -->
## Implementation vs specification

Checked: `src/XRH-2-512/CryptHash_AlgorithmInstance.{c,h}` (296 + 52 lines) and
the 768/1024 instances. The three instance directories are **byte-identical
except for `ALGORITHM_INSTANCE` and `DIGEST_BIT_LENGTH`**; rate and capacity are
derived by macro, so one code path serves all three.

Agreements:

- `STATE_LANES 20`, `STATE_CAPACITY (DIGEST_BIT_LENGTH+64)`,
  `STATE_RATE (20*64 - DIGEST_BIT_LENGTH - 64)` reproduce Table 1.1 exactly
  (704/448/192 bits; all byte-aligned, so the byte-wise absorb loop is exact).
- `XRH1280(0, 18, buf)` iterates the round function 18 times = spec R = 18;
  per-round order Sbox → MDS → Sbox → SR_{X|Y|Z} → MDS → SR^{-1} → `x0 ^= RC_r`
  matches Algorithm 3 line-for-line, including the `r mod 3` shift-row schedule
  and the round constant landing only in row 0 (lane `x0`).
- `ROUND_CONSTANTS[0] = 0x243f6a8885a308d3` is frac(π) as the spec states.
- `XRH_dm_permute()` = `f(x) ⊕ x` (copy, 18 rounds, XOR back) — spec Eq. 1.3;
  the squeeze loop calls `XRH1280(0,18,...)` **without** the feed-forward —
  spec Alg. 4 line 12. Correct DM/plain split.
- Padding: `state_bytes[length] ^= 0x80 >> tail_bits` places the leading `1`
  (MSB-first bit order), `state_bytes[rate_bytes-1] ^= 0x01` the trailing `1`
  — pad10*1 as in Eq. 1.8. The `msg_len_bits % rate == rate-1` branch correctly
  spills the trailing `1` into an extra block. A message that is an exact
  multiple of `r` gets a full extra `10^{r-2}1` block. Verified by reading, not
  by execution beyond the KAT PASS already recorded in RESULTS.md (3/3 PASS).
- First squeeze block is read from the post-absorption state with no extra
  permutation (Alg. 4 line 10). For n=512 one 704-bit block is truncated to 512;
  for n=1024 six 192-bit blocks (1152 bits) are truncated to 1024.

Observations / minor discrepancies (none security-affecting as built):

- (c, cosmetic) `ROUND_CONSTANTS[]` has **24** entries but only 18 are used;
  the extra six are dead. `XRH1280(R0,R1,...)` also exposes a round range,
  suggesting the `f = h ∘ g` split mentioned in §1.1 Eq. (1.6); §1.3 fixes
  `f` to the full 18 rounds and both call sites use `(0,18)`, so spec and code
  agree — but the spec's "f is typically instantiated as h ∘ g" wording in
  §1.1/Alg. 4 line 12 is a leftover from the generic mode and is **ambiguous**
  in isolation.
- (b, API ambiguity) `CryptHash()` honours its `digest_len_bits` argument for
  the squeeze length but takes the *rate* from the compile-time
  `DIGEST_BIT_LENGTH`. Calling the 512 library with `digest_len_bits = 768`
  therefore yields "768 bits squeezed at rate 704", which is not any specified
  XRH-2 variant. The NGCC harness only ever calls it with `DIGEST_BIT_LENGTH`,
  so this does not affect the KATs.
- Domain separation between digest lengths is **implicit**: each n uses a
  different rate/capacity split (c = n+64), so the three variants absorb
  differently from the first block onward. There is no explicit domain constant,
  which matches SHA-3 practice and is adequate here.
- Length extension: not applicable in the exploitable sense — the squeezed
  output never reveals the full state (for n=512, 192 rate bits plus 576
  capacity bits stay hidden; for n=1024 the 1088-bit capacity stays hidden), and
  absorption is additionally non-invertible thanks to the DM feed-forward. The
  spec's indifferentiability claim (c/2, §3.2.1) is the usual sponge bound and
  is not contradicted by the implementation.
- **Verified by exhaustive evaluation** (macros extracted into a standalone
  harness, no submission file touched):
  - `sbox_hw25_bitslice64_withtemp()` reproduces the spec's 32-entry S-box table
    exactly for all 32 inputs, with the bit order `x0` = LSB, i.e. the spec's
    `a_i = S[5i][j] + 2·S[5i+1][j] + 4·S[5i+2][j] + 8·S[5i+3][j] + 16·S[5i+4][j]`.
  - the `MDS()` macro equals `(b3,b2,b1,b0)^T = M · (a3,a2,a1,a0)^T` over
    `F_2[x]/(x^5+x^2+1)` with the spec's M, checked over all 2^20 column values.
    `MUL()` is multiplication by x in that field.
- Not verified line-by-line: the `SR_*` / `SR_*_INV` bit-permutation masks
  against the three shift-row definitions (they are self-consistent — each
  `SR_x_INV` undoes its `SR_x` — and the shift amounts 1/2/3 nibbles, 4/8/12
  bits and 16/32/48 bits match `floor(i/5) ∈ {1,2,3}` scaled by 1, 4 and 16
  columns respectively, as the spec requires).

## Review of 2026-11-17

A model written from the specification equals `XRH1280` on random states and the full hash for every bit length from 0 to 2r+70. The S-box (almost bent, degree 2, inverse degree 3), the MDS matrix, the shift-row patterns and all 24 round constants were recomputed and match. Table 3.1's active S-box counts for 1 to 8 rounds were confirmed, the first five exactly. Two analysis statements do not hold: all single-cell impossible differentials exist over 5 rounds, and one round has degree 4 with inverse degree 9; filed as `hash-29-2`. The reference `CryptHash` block count wraps for `msg_len_bits ≥ 2^64 − r`, giving a constant digest without reading the message; filed as `hash-29-1`. The reference and AVX2 trees otherwise agree for all bit lengths from 0 to 4r+70.
