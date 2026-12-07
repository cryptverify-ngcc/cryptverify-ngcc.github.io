<!-- MasterCube · https://github.com/ngcc-dev/ngcc-harness/blob/main/hash-17/pseudocode.md -->
## Implementation vs specification

Checked: `src/MasterCube-{512,768,1024}/MasterCube-*.c` (they differ *only* in
`digest_bits` and `block_bits`), `mastercube.h` (padding + dispatch), and
`CryptHash_AlgorithmInstance.c`.

Verified agreements (all checked against the spec text, layer by layer):

- **Rounds:** `N_ROUNDS = 18` = Algorithm 3; `zip_prf` runs
  `_core(state, 9)` and `_core_inverse(copy, 9)` = Algorithm 4's 9 + 9.
- **MAndRX:** `MAndRXs(l, r, a, b, g)` computes
  `r = (ror16(x,a) & ror16(x,b)) ^ ror16(x,g) ^ y` and the six calls use
  `(0,1,8) (14,5,0) (9,12,8) (14,5,0) (0,1,8) (8,9,0)` — identical to
  Sect. 2.1.1, including the rotate-**right** direction.
- **CrossMixs / MixColumns / MixRows / ShiftRows / SwapRows:** I expanded each
  and matched it to the spec's matrices; `M_CrossMixs`, `M1`, `M2` and
  `M_MixRows` all reproduce exactly, and ShiftRows rotates `A0xy` left and
  `A1xy` right by the row index.
- **Rate/capacity:** `block_bits` = 960 / 704 / 448 and the implied capacities
  576 / 832 / 1088 match Table 1 exactly.
- **Round constants:** the 16 bytes in `AddConstant` are frac(pi)
  (`243F6A8885A308D3 13198A2E03707344`) and `c_16[j] ^ rn` implements
  `RC[i] = base_j ^ i`; only row 0 of `A0xy` is touched, per Sect. 2.1.4. (The
  byte array is read through a `uint16_t*` cast, so the eight cells land in the
  reverse of the spec's written order; since the spec's own test vectors
  reproduce, this is the spec's cell-indexing convention rather than an error.)
- **End-to-end:** I compiled the three reference files standalone in a scratch
  directory (nothing in the submission tree was built or run) and reproduced
  **all six Appendix A test vectors byte for byte** (512/768/1024 x 16-bit and
  256-bit messages). So the implementation matches the designers' intent.

### Discrepancy 1 — **(a) real defect: broken `pad10*1` gives trivial collisions**

`pad10star1()` in `mastercube.h` writes the opening `1` bit at offset
`|M| mod r` and then unconditionally ORs `0x01` into the **last byte of the same
block**. When `|M| mod r == r-1` there is only one free bit, so the two padding
`1` bits land on the *same* bit position and no second block is produced. The
spec's Definition 1 (Keccak multi-rate padding) requires `1 ‖ 0* ‖ 1`, i.e. at
least two padding bits, which for `|M| mod r == r-1` forces an **extra block**.

Consequence: a message of bit length `L` with `L mod r == r-1` whose last bit is
`1` hashes **identically** to the same message with that last bit removed
(`L-1`, with `L-1 mod r == r-2`). Verified experimentally on all three
instances (scratch build, reference sources unmodified):

| instance | r | colliding lengths | result |
|---|---|---|---|
| MasterCube-512 | 960 | 959 vs 958 | identical 512-bit digest |
| MasterCube-768 | 704 | 703 vs 702 | identical 768-bit digest |
| MasterCube-1024 | 448 | 447 vs 446 | identical 1024-bit digest |

For MasterCube-512 both lengths give
`A5A7639CC666A9DE…9DF3FF85`. This is a genuine collision for the bit-oriented
function the spec defines (messages are bit strings, and the two inputs are
distinct bit strings), found with **zero** work. It also applies at every
block boundary, i.e. for any `L ≡ r-1 (mod r)`. This directly contradicts the
claimed 256/384/512-bit collision resistance of Table 2 for that (sparse but
easily hit) input class. Fixing it requires the spec's own rule: when fewer
than 2 bits remain, emit one more full padding block.

### Discrepancy 2 — **(b) spec text error: Algorithm 4's inverse-branch constants**

Spec Algorithm 4 line 7 reads `A' <- Cube-p-ir(A', RC[i])` for `i = 0..8`
ascending. The reference implementation (`_core_inverse`) iterates `i = 8..0`
**descending** and uses `AddConstant(state, i + 9)`, i.e. `RC[17] … RC[9]` — the
constants of the *second* half of the 18-round `Cube-p`, which is what the ZIP
construction `Cube-p_{0..8}(A) XOR Cube-p_{9..17}^{-1}(A)` actually needs. The
code even carries the comment `// for 18 rounds mcube`.

I built both variants and hashed the spec's own test input:

| variant | MasterCube-512("5D9B", 16 bits) |
|---|---|
| reference code (RC[17..9], descending) | `C6ADAAFA…336B3FF7` — **matches Appendix A** |
| spec Algorithm 4 as literally written (RC[0..8], ascending) | `A0EE2439…22F59A5E` |
| descending order but `RC[0..8]` | `7AFEA540…B304EDD6` |

So Algorithm 4 as printed does not generate the specification's own test
vectors. The implementation is right and the pseudocode is wrong; the spec needs
to state the inverse branch's constant schedule explicitly. Note also that the
hard-wired `+ 9` is only correct for `N_ROUNDS = 18` — changing the round count
would silently break the constant schedule.

### Other observations (not spec deviations)

- **Portability / build fragility.** The whole reference file is inside
  `#if (!defined __AVX512F__ …) && !defined(__AVX2__) && !defined(__SSE4_2__)`;
  compiled with `-msse4.2`, `-mavx2` or `-march=native`, `MasterCube*_plain`
  degenerates to `return 1` while `mastercube.h` redirects the public name to
  `MasterCube512_sse` / `_avx2` / `_avx512_256`, which do not exist in the
  Reference_Implementation directory — the build breaks. The NGCC build uses
  plain flags, so the KATs pass.
- **Endianness and alignment.** Message blocks are absorbed through
  `((uint16_t *)(message + …))[k]` (unaligned, and little-endian-dependent) and
  the round constant through `(uint16_t *)c`. The algorithm as implemented
  therefore only produces the specified digests on a little-endian machine, and
  the unaligned 16-bit loads are formally undefined behaviour in C.
- `_sponge_squeeze_helper` copies `n_m128_per_iter` 16-byte units into
  `buffer[i][96]`; for the 768 instance that is 96 bytes (exactly the buffer
  size) of which only 88 (the true rate) are used. No overflow, but the extra
  16 bytes read beyond the rate are capacity bits — they are discarded, so no
  leak, but the code is one constant away from leaking capacity.
- Not verified: any rotational-XOR, differential-linear or algebraic analysis of
  `MAndRX`/`Cube-p`, and the transformation-based sponge bound `2^(c-1)` of
  Sect. 3.1 that Table 2's preimage claims rest on.
