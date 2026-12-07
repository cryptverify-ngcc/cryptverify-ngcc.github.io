<!-- ZC-DMC · https://github.com/ngcc-dev/ngcc-harness/blob/main/hash-31/pseudocode.md -->
## Implementation vs specification

Checked: `src/ZC-DMC-*/CryptHash_AlgorithmInstance.c` (≈195 lines, one file for
all six instances) and the shared `ZuD{1280,1536}-plain.c`. All six instances
KAT-PASS (`results/summary.tsv`). The file is a one-line edit of the ZC-DM file
in two places, which is exactly where the construction differs.

Agreements:

- `absorb_block_custom()`: `AddBytes(M)` → save `oldState` → `Permute_12rounds`
  → `AddBytes(state, rateBytes + oldState, rateBytes, WIDTH_BYTES - rateBytes)`.
  That last call XORs `oldState[r..m)` into `state[r..m)`, i.e. exactly
  `F(X) = ZC-m(X) ⊕ (0^r ‖ X_c)` — the **inner-only** feed-forward of §1.3.
  (Contrast hash-30, which XORs the full `WIDTH_BYTES`.)
- `unsigned int rateOutBytes = 8u;` and `squeeze_bytes(&st, rateOutBytes, …)`
  implement `r′ = 64` bits, decoupled from `rateBytes`. This matches Table 1.2
  and is the second of the two differences from ZC-DM.
- Absorption loop, padding (`01` suffix then pad10*1, MSB-first), zero
  initialisation, `capacity = n + 64` restricted to {576, 832, 1088}, and the
  derived rates 704/448/192 (1280) and 960/704/448 (1536) all match Table 1.2.
- ZuD-1280/1536 `chi`, `rho`, `theta`, `iota` match Algorithms 1 and 2 (same
  verification as hash-30; ZuD-1536's in-place 3-bit χ is equivalent to the
  parallel form — checked over all 8 inputs).

Discrepancies:

- **(a) Real deviation — round-constant schedule (recorded as hash-31-5).** Inherited from the shared
  permutation and from the identical Table 1.1 printed in this spec. Spec
  Table 1.1: `c_{-11..0} = 58, 38, 3C0, D0, 60, 120, 14, 2C, F0, 1A0, 380, 12`;
  implementation (`ZuD1280.h` / `ZuD1536.h`, applied rc12 → rc1):
  `58, 38, 3C0, D0, 120, 14, 60, 2C, 380, F0, 1A0, 12` — the original Xoodoo
  sequence. Six of twelve positions differ. Code written from the spec text
  will not reproduce the submitted KATs. Same issue in hash-30 and hash-32.
- **(b) Spec presentation.** Table 1.2's "Sec. level" column equals `n`; that is
  the preimage level, while collision resistance per §3.1.1 is `n/2` bits.
- (cosmetic) `DIGEST_BIT_LENGTH` is unused by the `.c`; the digest length and
  hence the rate come from the caller's `digest_len_bits`. The six shipped
  libraries of a given width are the same function.

### Length extension — the key check

**ZC-DMC is not length-extendable; the "plain Davies–Meyer Merkle–Damgård chain"
premise does not apply.** It is a sponge:

- the trailing `c = n + 64` capacity bits are never written by the message
  (`AddBytes(state, block, 0, rateBytes)`) and never extracted
  (`ExtractBytes(state, out, 0, take)` with `take ≤ 8`);
- with `r′ = 64`, each squeeze step reveals only 64 of the `m` state bits, so
  after producing the `n`-bit digest at least `m − 64` bits of the final state
  are unknown; the small `r′` makes this *more* conservative than ZC-DM;
- the absorption mapping `F` is non-invertible (`c`-bit feed-forward), so even
  a guessed state cannot be rolled back cheaply.

The spec claims length-extension resistance explicitly (§3.5.1) and `c/2`
indifferentiability (§3.1.1). Both are consistent with the implementation —
**not a finding.** There is no finalization step and no counter, and none is
required by the sponge structure.

### What DM / DMC / EDMC change relative to each other

| | absorption mapping `F(X)`, `X = X_r‖X_c` | squeeze rate r′ | rounds per absorbed block |
|---|---|---|---|
| ZC-DM (hash-30) | `ZC-m(X) ⊕ X` (full-width feed-forward) | r | 12 |
| **ZC-DMC (hash-31)** | `ZC-m(X) ⊕ (0^r ‖ X_c)` (**capacity-only** feed-forward) | **64** | 12 |
| ZC-EDMC (hash-32) | `h(g(X) ⊕ (0^r ‖ X_c))` (feed-forward **in the middle**) | r | 12 (6+6) |

Padding, initialisation, `c = n+64` and the squeezing permutation are identical
in all three. DMC's two changes (inner-only feed-forward, `r′ = 64`) buy a
cheaper feed-forward — the design argument in §1.3 is that the feed-forward may
shrink to `c` bits provided `r > r′ = c − n` — at the cost of `n/64` squeezing
permutation calls instead of `⌈n/r⌉`.
