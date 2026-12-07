<!-- ZC-DM · https://github.com/ngcc-dev/ngcc-harness/blob/main/hash-30/pseudocode.md -->
## Implementation vs specification

Checked: `src/ZC-DM-*/CryptHash_AlgorithmInstance.c` (≈195 lines, essentially
one file for all six instances) and the shared permutation
`ZC-DM/Implementations/lib/low/ZuD-{1280,1536}/plain/ZuD{1280,1536}-plain.c`.
Note the implementation calls the permutation **ZuD**, the spec calls it **ZC-m**;
same object. All six instances KAT-PASS (`results/summary.tsv`).

Agreements:

- `absorb_block_custom()` = `AddBytes(M)` → save `oldState` → `Permute_12rounds`
  → XOR the **full** `oldState` back. That is exactly
  `S ← ZC-m(S ⊕ (M_i‖0^c)) ⊕ (S ⊕ (M_i‖0^c))`, i.e. spec Algorithm 3 lines 7–11
  with the loop re-associated (absorb-then-F each block, starting from 0^m).
- `squeeze_bytes()` uses `rateBytes` (r′ = r) and calls `permute()` = 12 rounds
  *between* extractions, never before the first — spec Alg. 3 lines 13–16.
- Padding: `append_bit_msb_custom(0)`, `(1)` = the `01` suffix; then `1`, zeros,
  and `xor_bit_msb(block, r-1, 1)` = pad10*1. MSB-first bit order. Matches
  Eq. in §1.3 and Alg. 3 lines 2–4, including the extra-block case.
- `capacity = digest_len_bits + 64` restricted to {576, 832, 1088}, so
  `r = m − (n+64)` — Table 1.2 values 704/448/192 (1280) and 960/704/448 (1536)
  are reproduced exactly.
- ZuD-1280 `chi()` uses saved `b0..b4` (true parallel χ) — matches Algorithm 1.
  ZuD-1280 `rho()` lane permutations correspond to `(1,5) (3,24) (0,1) (2,3)`,
  `theta()` to `E[x] = P[x−1]<<<5 ⊕ P[x−1]<<<14`; ZuD-1536 `rho()` to `(3,3)`
  and `(5,0)`, `theta()` to `P[x−1]<<<20 ⊕ P[x−1]<<<56`. All as specified.
- `iota()` XORs `A[0]` only (plane 0, lane x = 0) — matches the spec's own prose
  ("A0[0] denotes the lane at position x = 0 … all other lanes are unchanged").

Discrepancies:

- **(a) Real deviation — round-constant schedule (recorded as hash-30-4).** Spec Table 1.1 lists
  `c_{-11..0} = 58, 38, 3C0, D0, 60, 120, 14, 2C, F0, 1A0, 380, 12`.
  The implementation (`lib/low/ZuD-1280/ZuD1280.h` and `ZuD-1536/ZuD1536.h`,
  applied by `Permute_12rounds` in the order rc12 → rc1) uses
  `58, 38, 3C0, D0, 120, 14, 60, 2C, 380, F0, 1A0, 12`, i.e. the original
  **Xoodoo** constant sequence (the header says so: "derived from Xoodoo 32-bit
  constants, zero-extended"). Six of the twelve positions differ (rounds
  i = −7, −6, −5 and −3, −2, −1 are a cyclic rotation of the spec's entries).
  Consequence: an implementation written from the spec text alone will **not**
  reproduce the submitted KATs. The same Table 1.1 (and therefore the same
  discrepancy) appears in the hash-31 (ZC-DMC) and hash-32 (ZC-EDMC) specs.
  Cryptanalytic impact is expected to be negligible (constant order rarely
  matters), but the spec does not define the implemented function.
- **(c) Deliberate equivalent optimisation.** ZuD-1536 `chi()` updates
  `a0, a1, a2` in place and sequentially rather than from saved copies. I
  checked all 8 input patterns: the in-place 3-bit χ is *identical* to the
  parallel χ of Algorithm 2 (the standard Xoodoo in-place trick). Not a bug.
- **(b) Spec presentation.** Table 1.2's "Sec. level" column equals `n`
  (512/768/1024). That is the *preimage* level; the collision level stated in
  §3.1.1 is `min{2^{c/2}, 2^{n/2}}` = `n/2` bits (256/384/512). The column
  heading is easy to misread as a collision claim.
- (cosmetic) `DIGEST_BIT_LENGTH` is never read by the `.c` file; the digest
  length (and hence the rate) comes from the `digest_len_bits` argument. All six
  shipped libraries of a given width are therefore the same function; the six
  instance directories differ only in `ALGORITHM_INSTANCE`/`DIGEST_BIT_LENGTH`
  plus the 1280/1536 include. Stale comments remain ("SHA3-like rule: output =
  capacity/2", a dead `suffix = 0x06`, several commented-out blocks).

### Length extension — the key check

**ZC-DM is not length-extendable, and the premise of "a plain Davies–Meyer
Merkle–Damgård chain without finalization" does not apply to it.** The
construction is a sponge, verified in the code:

- the state is `m` bits (1280/1536) of which the trailing `c = n+64` capacity
  bits are never output and never directly injected — `absorb_block_custom()`
  XORs the message only over `rateBytes`, and `squeeze_bytes()` extracts only
  from offset 0 up to `rateBytes`;
- the digest is `n` bits while the rate is `r = m − n − 64`, so even for the
  single-squeeze cases (n=512) at least `c = 576` capacity bits plus `r − n`
  rate bits remain unknown to the attacker;
- absorption is additionally non-invertible because of the DM feed-forward.

The spec does claim length-extension resistance explicitly (§3.5.1 "Length
Extension Attack Resistance") and also claims `c/2` indifferentiability
(§3.1.1). Both claims are consistent with the implemented construction —
**this is not a finding.** No finalization or counter is needed or present.

### What DM / DMC / EDMC change relative to each other

| | absorption mapping `F(X)`, `X = X_r‖X_c` | squeeze rate r′ | rounds per absorbed block |
|---|---|---|---|
| ZC-DM (hash-30) | `ZC-m(X) ⊕ X` (feed-forward over the **full** m bits) | r | 12 |
| ZC-DMC (hash-31) | `ZC-m(X) ⊕ (0^r ‖ X_c)` (feed-forward over the **capacity only**) | **64** | 12 |
| ZC-EDMC (hash-32) | `h(g(X) ⊕ (0^r ‖ X_c))` (feed-forward **in the middle**, capacity only) | r | 12 (6+6) |

Padding, initialisation, capacity `c = n+64` and the squeezing permutation are
identical in all three. See `hash-31/pseudocode.md` and `hash-32/pseudocode.md`.
