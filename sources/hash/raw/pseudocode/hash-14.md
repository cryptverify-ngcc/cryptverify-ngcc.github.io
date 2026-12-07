<!-- Laurus · https://github.com/ngcc-dev/ngcc-harness/blob/main/hash-14/pseudocode.md -->
## Implementation vs specification

Checked: `src/Laurus-512/laurus_512.c` (and the 768/1024/XOF files, which
differ from it only in the top-level wrapper line — verified by diff: the only
change is `laurus(h, D, in, inlen, c, fid)` with `(512,512,0) / (768,768,0) /
(1024,1024,0) / (outlen,512,1)`). `CryptHash_AlgorithmInstance.c` is a 3-line
wrapper; `drng.c`/`KAT_CryptHash.c` are the KAT harness (driver excluded by
`hash-14/Makefile`).

Verified agreements:

- **Rounds:** `#define NROUNDS 16` (`laurus_512.c:6`) = spec N = 16. Full
  round count, no reduction.
- **Round constants:** all 16 values in `RC[]` (`laurus_512.c:29-47`) match
  spec Table 2-1 entry for entry.
- **χ:** the five plane equations in `F1600_StatePermute` are literally spec
  Sect. 2.3 χ(1)–(5).
- **θ:** `P = XOR X_j`, `Q = XOR ROL(X_j,t_j)`, `B = X_j ^ ROR(P,t_j) ^ Q`
  = spec `Theta[t0..t4]`; the 25 rotation amounts in `theta[5][5]` match the
  five parameter vectors of Sect. 2.3 exactly.
- **π:** `A[5i+j] = B[((i+2j)%5)*5 + ((3i+3j)%5)]` = spec π.
- **ι:** `B[0] ^= RC[round]` = `A[0][0] ^= RC_r`.
- **g0 / g1:** `G0()` builds `MSB_1536(x)` and `LSB_r(x)‖MSB_c(x)` with the
  *variable* `r = 1536-c`, as in the spec; `G1()` builds `LSB_1536(x)` and
  `LSB_1088(x)`.
- **Rate:** `r = 1536 - c` (`laurus_512.c:159`), i.e. 1024/768/512 for
  c = 512/768/1024. Matches the spec; no rate/capacity mismatch.
- **Padding:** the `d` test `(res == 0 && r == rp && inlen != 0) || res == rp`
  is exactly `(|M| != 0) and ((|M|-512) mod r == 0)`, and the `10*` padding with
  the bit-level tail mask (`tmp[pos/8] = in[...] & (0xFF << (8-pos%8)) | 1 <<
  (7-pos%8)`) implements `M‖1‖0^*`. The `res >= 512` case correctly absorbs one
  extra full `r`-block and then sets `M_l = 0^512`; the `res < 512` case makes
  the padded tail the 512-bit `M_l`. I traced |M| = 0, |M| = 512, |M| = 1024 and
  |M| = l·r + 600 by hand against `Pad[c]`; all agree.
- **Domain separation:** `S[23] = (fid << 63) + c` = `S_0 = [2^63·fid + c]_1536`.
- **Squeeze:** `A[0] = ((2+d) << 62) + i` = `1 ‖ d ‖ [i]_62`; the output XOR
  `A[j+8] ^= LSB[j]` for `j < 17` is `LSB_1088(P(..)) XOR LSB_1088(g1(..))`.

Discrepancies / notes:

- **(b) Spec internal inconsistency, faithfully implemented.** Sect. 2.2's
  *generic* mode text says the squeeze output block `h_i` has length `t+b-c`,
  which would be 1088 / 832 / 576 bits for c = 512 / 768 / 1024. The *concrete*
  algorithm steps (5)–(6) and `g1` instead write the literal constant **1088**
  for every instance, because the same sentence "we fix t = 64, b = 1536,
  r = 512, c = 512" reuses the symbols `r` and `c` for the fixed final-block
  parameters. `G1()` and the squeeze loop hard-wire 1088 (17 words, offset 15)
  and so follow the concrete steps. This is a **spec notation collision**, not
  an implementation deviation — but for Laurus-768/1024 the implementation
  exposes 1088 bits of squeeze material per permutation call where the generic
  mode picture would expose only 832/576. Worth a spec clarification; the
  claimed bounds in Table 4-11 are derived from Sect. 4.1.1, which I did not
  re-derive.
- **(a) Minor API deviation.** `CryptHash()` in Laurus-512/768/1024 ignores its
  `digest_len_bits` argument entirely (`CryptHash_AlgorithmInstance.c`) and
  always writes `DIGEST_BIT_LENGTH/8` bytes; it returns 0 even for a wrong
  requested length. Laurus-XOF likewise passes the compile-time
  `DIGEST_BIT_LENGTH` (2048), not the caller's value, so the shared-library XOF
  is pinned to 2048 bits. No memory-safety issue for the harness, which always
  passes the declared length, but a caller requesting fewer bits would get a
  buffer overrun.
- No round-count reduction, no altered padding rule, no rate/capacity mismatch,
  and no constant that the spec says should vary is hard-wired in the
  permutation or in `g0`.
- `ROL/ROR` are undefined for a 0 rotation; none of the 25 `theta` constants is
  0, so this is not reachable. (Style note only.)
- Not verified: the security bounds of Sect. 4.1.1, the differential/linear
  bounds of Sect. 4.1.2, and the zero-sum distinguisher of Table 4-10 (the spec
  itself admits a 2^1505 zero-sum distinguisher on the full 16-round `P`).
