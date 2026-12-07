<!-- Litchi · https://github.com/ngcc-dev/ngcc-harness/blob/main/hash-15/pseudocode.md -->
## Implementation vs specification

Checked: `src/Litchi-512/litchi_512.c` and the 768/1024/XOF files. Diff shows
the four differ only in the final wrapper call:
`litchi(h, 512, in, inlen, 576, 0)` / `(768, …, 832, 0)` / `(1024, …, 1088, 0)` /
`litchi(out, outlen, in, inlen, 1024, 1)`. `CryptHash_AlgorithmInstance.c` is a
3-line wrapper; `drng.c`/`KAT_CryptHash.c` are the KAT harness.

Verified agreements:

- **Rounds:** `#define NROUNDS 16` = spec N = 16 (`litchi_512.c`). Full count.
- **Permutation:** χ, θ (all 25 rotation constants), π and the 16 round
  constants match Sect. 2.3 / Table 2-1 / Table 2-2 exactly. I diffed the
  permutation source against Laurus's `F1600_StatePermute` — byte-identical up
  to whitespace, consistent with the two specs carrying the same Sect. 2.3.
- **Rate/capacity:** `r = 1600 - c` and the per-instance `c` values
  576 / 832 / 1088 / 1024 match Sect. 2.4 and Sect. 2.5 exactly. No mismatch.
- **Initial state / domain separation:** `S[24] = (fid << 63) + c`
  = `S_0 = [2^63·fid + c]_1600` (word 24 is the least-significant lane).
- **Absorb:** rate words `A[j] = M[j] ^ S[j]`, capacity words `A[j] = S[j]`,
  permute, then `S[j] = A[j]` on the rate and `S[j] ^= A[j]` on the capacity —
  literally `P(S ⊕ (M‖0^c)) ⊕ (0^r ‖ LSB_c(S))` of step (3).
- **Block count:** the absorb loop runs `floor(|M|/r)` times, which equals
  `l-1` for `l = ceil((|M|+1)/r)` for every `|M|` (including `|M| = 0` and
  `|M|` a multiple of `r`), so exactly `M_0..M_{l-2}` are absorbed and
  `M_{l-1}` is the padded tail used in the squeeze — as the spec requires.
- **Padding:** plain `10*` to a multiple of `r`, with the bit-level tail mask
  `in[pos/8] & (0xFF << (8-pos%8)) | 1 << (7-pos%8)` and `0x80` when the tail is
  byte-aligned. Matches Sect. 2.2 "Padding". No length encoding, as specified.
- **Squeeze:** `S[24] ^= i+1` before building `ST` (so the counter is part of
  both `P(ST)` and the `LSB_c(ST)` feed-forward, as in step (4)), permute,
  `A[j] ^= S[j]` on the capacity words, output `A[r/64 .. 24]` = `LSB_c`,
  restore `S[24]`. Counter starts at 1 (`i+1` with loop `i` from 0), matching
  the spec's `1 <= i <= ceil(|h|/c)`.
- **Output truncation:** `MSB_|h|` with a bit-level mask on the last partial
  byte.

Discrepancies: **none found.** Round count, padding rule, rate/capacity split,
domain-separation constant and the counter-mode squeeze all match the spec
exactly; nothing that the spec says should vary is hard-wired (unlike Laurus's
`g1`, where the 1088 constant is fixed — Litchi's squeeze correctly uses
`c/64` words per instance).

Notes (not deviations):

- `CryptHash()` in Litchi-512/768/1024 ignores its `digest_len_bits` argument
  and always writes `DIGEST_BIT_LENGTH/8` bytes; `litchi_xof` is called with
  the compile-time `DIGEST_BIT_LENGTH` (1024), not the caller's value, so the
  shared library pins the XOF to 1024 bits. Same API shortcut as hash-14.
- `ROL/ROR` would be UB on a 0-bit rotation; no `theta` constant is 0.
- Litchi's claimed quantum collision resistance (Table 4-11) is `c/4`, *lower*
  than the generic `2^{|h|/3}`; the spec acknowledges this is a proof artefact.
  Not independently checked.
- Not verified: the mode security proofs of Sect. 4.1.1 and the permutation
  cryptanalysis of Sect. 4.1.2. Because Litchi and Laurus share the same
  permutation, any structural result on `P` (e.g. the zero-sum distinguisher
  the Laurus spec reports for full 16 rounds) applies to both candidates.
