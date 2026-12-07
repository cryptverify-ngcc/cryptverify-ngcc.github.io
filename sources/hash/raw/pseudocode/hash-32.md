<!-- ZC-EDMC · https://github.com/ngcc-dev/ngcc-harness/blob/main/hash-32/pseudocode.md -->
## Implementation vs specification

Checked: `src/ZC-EDMC-*/CryptHash_AlgorithmInstance.c` (≈195 lines, one file for
all six instances) and the shared
`ZC-EDMC/Implementations/lib/low/ZuD-{1280,1536}/plain/ZuD*-plain.c`.
All six instances KAT-PASS (`results/summary.tsv`).

Agreements:

- `absorb_block_custom()`: `AddBytes(M)` → save `oldState` → `permute_half()` →
  `AddBytes(state, rateBytes + oldState, rateBytes, WIDTH_BYTES - rateBytes)` →
  `permute_half()`. Structurally this is the EDM mapping of §1.3: half-permute,
  XOR the **capacity part** of the input in the middle, half-permute.
- `squeeze_bytes(&st, rateBytes, …)` with `permute()` = `Permute_12rounds`:
  `r′ = r` and the full 12-round permutation during squeezing — Alg. 3 lines
  13–16 and Table 1.2.
- Padding (`01` suffix then pad10*1, MSB-first bit order), zero initialisation,
  `capacity = n + 64` restricted to {576, 832, 1088} and the derived rates
  704/448/192 (1280) and 960/704/448 (1536) match Table 1.2 exactly.
- ZuD `chi`, `rho`, `theta`, `iota` match Algorithms 1 and 2 (same verification
  as hash-30; ZuD-1536's in-place 3-bit χ is equivalent to the parallel form).

Discrepancies:

- **(a) Real deviation — the two halves are not `h ∘ g`.** Spec §1.3 states
  "ZC-m is decomposed into two 6-round halves `g` and `h` such that
  `ZC-m = h ∘ g`, where `g` uses round constants `c_{-11}, …, c_{-6}` and `h`
  uses `c_{-5}, …, c_0`", and Algorithm 3 line 9 annotates
  `F(X) = h(g(X) ⊕ (0^r ‖ X_c))`. The implementation's `permute_half()` is
  `ZuD{1280,1536}_plain_Permute_6rounds()`, which is hard-coded to the
  constants `rc6, rc5, rc4, rc3, rc2, rc1` — i.e. the **second** half `h` — and
  it is called **twice**. The implemented absorption is therefore
  `F(X) = h(h(X) ⊕ (0^r ‖ X_c))`, not `h(g(X) ⊕ …)`.
  Notably, the inline display formula on spec p. 13 literally reads
  `F(X) = h( h(X) ⊕ (0^r ‖ X_c) )` — so the spec is **internally inconsistent**:
  its prose sentence, its Algorithm 3 annotation and its §2.1 rationale
  (`F(x) = h(g(x) ⊕ 0^r‖⌊x⌋_c)`) all say `h ∘ g`, while one display equation and
  the reference code say `h ∘ h`. The implementation follows the typo.
  Consequences: (i) the composition used in absorption is *not* a decomposition
  of ZC-m, so the "reuse the same permutation" rationale of §2.1 does not hold
  as written; (ii) the same 6-round constant sequence is applied twice per
  absorbed block, giving the absorption mapping a self-similar structure that
  the spec's analysis does not cover; (iii) an implementation written from
  Algorithm 3 will not reproduce the submitted KATs.
- **(a) Real deviation — round-constant schedule (recorded as hash-32-4).** As in hash-30/31: spec
  Table 1.1 gives `c_{-11..0} = 58, 38, 3C0, D0, 60, 120, 14, 2C, F0, 1A0, 380,
  12`, the implementation uses the Xoodoo order `58, 38, 3C0, D0, 120, 14, 60,
  2C, 380, F0, 1A0, 12`. Six of twelve positions differ. This compounds with the
  previous item: under the spec's table, `h` would be `14, 2C, F0, 1A0, 380, 12`,
  whereas `Permute_6rounds` applies `60, 2C, 380, F0, 1A0, 12`.
- **(b) Spec presentation.** Table 1.2's "Sec. level" column equals `n`; that is
  the preimage level, while collision resistance per §3.1.1 is `n/2` bits. The
  `a ≥ …` values quoted in the §1.3 examples (e.g. `a ≥ 448` for
  ZC-1280-EDMc[576,512]) are lower bounds on the feed-forward width; the shipped
  instances all use `a = c`.
- (cosmetic) `DIGEST_BIT_LENGTH` is unused by the `.c`; digest length and rate
  come from the caller's `digest_len_bits`. The six shipped libraries of a given
  width are the same function.

### Length extension — the key check

**ZC-EDMC is not length-extendable; the "plain Davies–Meyer Merkle–Damgård chain"
premise does not apply.** It is a sponge:

- the trailing `c = n + 64` capacity bits are never written by the message
  (`AddBytes(state, block, 0, rateBytes)`) and never extracted
  (`ExtractBytes(state, out, 0, take)` with `take ≤ rateBytes`);
- the digest is `n` bits of an `m`-bit state, so `c = n + 64` capacity bits plus
  `r − (n mod r)` rate bits are never revealed;
- absorption is non-invertible: the middle feed-forward of `X_c` makes `F` a
  `c`-bit-compressing one-way map rather than a permutation.

The spec claims length-extension resistance explicitly (§3.5.1) and `c/2`
indifferentiability (§3.1.1). Both are consistent with the implemented sponge —
**not a finding.** No finalization step or counter exists, and none is needed.
(The `h ∘ h` deviation above does not affect this: it changes which 12-round
function is used inside absorption, not the rate/capacity separation.)

### What DM / DMC / EDMC change relative to each other

| | absorption mapping `F(X)`, `X = X_r‖X_c` | squeeze rate r′ | rounds per absorbed block |
|---|---|---|---|
| ZC-DM (hash-30) | `ZC-m(X) ⊕ X` (full-width feed-forward, after 12 rounds) | r | 12 |
| ZC-DMC (hash-31) | `ZC-m(X) ⊕ (0^r ‖ X_c)` (capacity-only, after 12 rounds) | 64 | 12 |
| **ZC-EDMC (hash-32)** | `h(g(X) ⊕ (0^r ‖ X_c))` (capacity-only, **after 6 rounds**, then 6 more) | r | 12 (6+6) |

Padding, initialisation, `c = n + 64` and the squeezing phase (full ZC-m) are
identical in all three. EDMC's point is that the feed-forward is *encrypted* by
the second half of the permutation, which the spec argues raises the preimage
bound to `O(2^n)` while keeping exactly one permutation's worth of work per
block; DMC instead buys a narrower feed-forward at the price of a 64-bit
squeezing rate; DM is the plainest of the three.
