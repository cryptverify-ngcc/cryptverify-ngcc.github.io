<!-- QuantaSylva · https://github.com/ngcc-dev/ngcc-harness/blob/main/hash-24/pseudocode.md -->
## Implementation vs specification

Checked: `src/QSH-{512,768,1024}/CryptHash_AlgorithmInstance.c` — the three
files are **byte-identical** (md5 `f2171d23…`); only the `.h` (`ALGORITHM_INSTANCE`,
`DIGEST_BIT_LENGTH`) differs. `drng.c` is the unmodified official DRNG.
Non-standard tree layout: `QSH/Implementations/03_Implementations/1_Reference_Implementation`
with vectors in `QSH/Test_Vectors/04_TestVectors`; `3_Additional_Implementation`
is not built. All 3 instances PASS KAT.

Verified:

- **Round counts.** `select_params()` sets `rounds = 9` for w = 32 and `18` for
  w = 64, and `E3()` runs `rounds` full `R3` rounds **plus** a final
  `G_along(s, 0, P)` column-only layer. This exactly implements Algorithm 2
  (`n_r = d·(3w/32)` = 9 / 18, then `R*_{d,w}`). Spec **Table 3's "Rounds 10 /
  19" counts that final column-only pass as a round** — I checked this
  explicitly because a bare `rounds = 9` against a table saying 10 looks like a
  round-count shortfall. It is not: 9 + 1 = 10 and 18 + 1 = 19. The spec would
  be clearer if Table 3 said `n_r + 1`.
- **Cube indexing.** `idx(x0,x1,x2) = 16*x0 + 4*x2 + x1` reproduces §3.3's
  `i = x0·4^{d-1} + Σ_{j≥1} x_j·4^{j-1}` for d = 3 (= 16x0 + x1 + 4x2) ✓.
- **Round function.** `R3()` is exactly the three passes of Algorithm 1 for
  d = 3: G along axis 0; P16 / G-axis-0 / P16⁻¹ on the (x0,x1) planes; P16 /
  G-axis-1 / P16⁻¹ on the (x1,x2) planes ✓.
- **P16.** `src = (c + r) % 4` gives `a'_{r,c} = a_{r,(c+r) mod 4}` ✓ §3.2, with
  the inverse `(c + 4 - r) % 4` ✓.
- **G constants.** `s1=1, s2=w/2-1, s3=0, s4=w/4; t1=w/2, t2=w/2-4, t3=w/4,
  t4=w/4-1` ✓ §3.1, giving (1,15,0,8)/(16,12,8,7) for w=32 and
  (1,31,0,16)/(32,28,16,15) for w=64, matching Figure 1. `rotl()` special-cases
  `r == 0`, so the σ3 = 0 rotation is not UB.
- **Compression.** `F3()` matches Algorithm 3 line for line, including both
  modular-addition injections and `S[0] ^= flag` ✓.
- **Flags.** `1, 2, 4, 8` = `2^0..2^3` ✓ Table 2, and the flag logic in the
  chunk loop and `tree()` matches Algorithms 4 and 5 ✓.
- **Padding.** `tot_bits = L + 2m - (L % m)` is exactly §5.1's
  `l + 1 + (2m − 129 − (l mod m)) + 128` ✓. `padded_byte()` places the `1` bit
  MSB-first after the (masked) partial byte and writes the length as a 128-bit
  little-endian field in the last 16 bytes; the high 64 bits are hard-coded to
  zero, which is correct for any `msg_len_bits` representable in
  `unsigned long long` ✓. The `1` bit can never collide with the length field
  because the padding is always ≥ m + 1 ≥ 1025 bits.
- **IVs.** `iv0 = 17 / 1 / 7` for 512 / 768 / 1024 ✓ §5.3, and
  `H^(0) = F(H^(-1), 0^m, flag = 0)` ✓.
- **Tree shape.** `largest_pow2_lt(n)` returns the largest power of two
  **strictly** less than n (n=2→1, 3→2, 4→2, 5→4, 8→4), so the left subtree is
  always a complete binary tree with a power-of-two chunk count and is never
  smaller than the right one ✓ — both §5.4 rules hold.
- **Truncations and output encoding.** Chunk and parent CVs take the first
  `V/2 = 16` words = m/2 bits ✓; the digest serialises the root CV
  little-endian and stops at `n/8` bytes, so QSH-768's 768-bit truncation of a
  1024-bit CV is implemented ✓ §5.4.

Discrepancies and notes:

- **(b) Spec self-contradiction in Remark 1 (§4).** The prose says "the flag is
  mixed into the **last word** of the state by `S_0^{(i-1)} = S_0^{(i-1)} ⊕
  flag`" — "last word" contradicts the formula's `S_0`, and Algorithm 3 line 5
  also says `S_0`. The implementation uses `S[0]` (`CryptHash_AlgorithmInstance.c:155`),
  following the formula and Algorithm 3. Only the English is wrong, but an
  implementer taking the prose literally would XOR the flag into `S_63` and get
  a different function.
- **(b) Spec Table 3 round count vs §3.4's `n_r`** — see above; the two differ
  by the final column-only layer and the spec never says so.
- **(b) §7.2.1 typo:** "it remains **distinguishable** from a random oracle when
  instantiated with an ideal compression function" — evidently "indistinguishable".
  The sentence as printed asserts the opposite of the intended claim.
- **(c) Deliberate inefficiency, not a deviation:** `tree()` recomputes
  `initial_state(H0, P)` — a full `E_{3,w}` evaluation — at every parent node,
  although §5.3 says `H^(0)` "is computed once and reused". Output is identical;
  it just costs one extra permutation per internal node.
- **(a) Minor robustness:** `malloc((size_t)Pi * half * sizeof(uint64_t))` is
  unchecked for multiplication overflow (only for absurdly long messages), and
  `tree()` recurses to depth ⌈log2 Π⌉ so stack depth is fine.
- **No round-count shortfall, no padding deviation, no missing domain
  separation, and no hard-wired constant that the spec says should vary** was
  found: the per-variant IV constants 17/1/7, the per-variant word width and
  round count, and all four flags are all present and correct.

Coverage: no independent differential/linear/rotational analysis of ChaCha
Bahru was attempted; §7.3's trail bounds and the §7.2 JH-style bounds were read
but not re-derived. The claim that the tree mode is indifferentiable was checked
only structurally (flag separation + length-determined shape), not against the
formal sound-tree-hashing conditions of the cited references.
