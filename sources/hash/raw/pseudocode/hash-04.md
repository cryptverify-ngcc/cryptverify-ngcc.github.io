<!-- CHAMP · https://github.com/ngcc-dev/ngcc-harness/blob/main/hash-04/pseudocode.md -->
## Implementation vs specification

Checked: `hash-04/src/CHAMP-512/CryptHash_AlgorithmInstance.c` (324 lines) and
`hash-04/src/CHAMP-1024/CryptHash_AlgorithmInstance.c` (353 lines). These two
files are the entire hash (plus the ICCS `drng.c`, which is not used by
`CryptHash`). No other source implements any part of the algorithm.

Agreements:

- `p` constants match the spec exactly. CHAMP-512 `P = {0xFFFFFFFFFFFFC3A7,
  0xFFFF...FFFF}` = `2^128 - 15449`; CHAMP-1024 `P[0] = 0xFFFFFFFFFFFF72EF`
  = `2^256 - 36113`. I independently verified with a Miller-Rabin check that
  both are prime, both are safe primes (`(p-1)/2` prime), and both are the
  *largest* safe prime of their bit length, as §5.1 claims. Both are `= 7 mod 8`.
- Generators match the **first** suggested pair (§5.1/§6): `GEN_A` column-major
  `(p-2, 4, 1, p-3)` = `[[-2,1],[4,-3]]`, `GEN_B` `(p-5, p-6, 2, 2)` =
  `[[-5,2],[-6,2]]`. The alternative pair is not present, consistent with §6.
- Bit order is MSB-first within a byte, and multiplication is on the **right**
  (`mat2x2_mul(tmp, state, M)` computes `state * M`), i.e. left-to-right over
  the input as §5 step 1 requires. The 256-entry byte table is built the same
  way (`b = 7 down to 0`), so it is the deliberate optimisation described in §8.
- Entry order in the digest is `h11, h21, h12, h22` (`state[0], state[1],
  state[2], state[3]` in the column-major layout), matching §5 step 3.
- Zero entries are emitted as all-zero, not inverted (`u128_is_zero` /
  `u256_is_zero` guard), matching §5 step 2.
- Partial trailing bits are absorbed bit-by-bit, MSB-first, exactly `nbits mod
  8` of them; bits below the message length in the last byte are ignored.

Discrepancies:

- **(a) real deviation — digest byte order.** The spec's §5 step 2/3 and the
  Julia listing in §6 serialise each field entry **big-endian**
  (`digest[32*(k-1)+j+1] = (vals[k] >> (8*(31-j))) & 0xff`). Both C instances
  serialise each entry **little-endian**, limb 0 first and least-significant
  byte first inside each limb: CHAMP-512
  `CryptHash_AlgorithmInstance.c:309-321`, CHAMP-1024 `:335-348`. So the C
  digest is the byte-reversal of each 128/256-bit field entry relative to the
  spec's reference code. The KATs were generated from the C code, so the KATs
  are self-consistent, but any independent implementation written from the
  specification will not interoperate. Security-neutral (a public fixed byte
  permutation), interoperability-breaking. Already recorded in
  `hash-04/security_findings.md` as `digest byte-order conformance`.
- **(a) real deviation / API defect — `digest_len_bits` is ignored.**
  `CryptHash()` does `(void)digest_len_bits;` (CHAMP-512 line 270, CHAMP-1024
  line 299) and unconditionally writes 64 resp. 128 bytes. A caller asking for
  a shorter digest gets a buffer overrun rather than a truncated digest, and a
  caller asking for a longer one gets a silent short write. The ICCS API
  documents `digest_len_bits` as an input; the spec defines no variable-length
  mode, so this is a spec-gap the code resolves by ignoring the argument.
- **(b) spec gap — no padding / no length binding.** The specification
  deliberately defines no padding rule, so `H_M` is a homomorphism and
  `H(X||Y)` is computable from `H(X)` and `H(Y)` (§4, stated as a feature).
  The implementation faithfully reproduces this. Practical consequence: CHAMP
  is trivially length-extendable and is unusable as a secret-prefix MAC or as
  a random-oracle substitute. This is spec-intended, not an implementation bug,
  but it is the sharpest deviation from what "cryptographic hash function"
  normally implies, and the spec's §7.1 security statements do not mention it.
- **(c) note, not a deviation — algebraic structure of the image.** At a fixed
  input length `n`, `det H_M(X) = 2^n` is constant, so all digests of
  length-`n` messages lie in a single determinant coset of `SL(2,F_p)`, of size
  `p(p^2-1) ~ p^3`. The invertible encoding cannot enlarge it. The effective
  image entropy is therefore ~`3|p|` bits (384 for CHAMP-512, 768 for
  CHAMP-1024), not the nominal 512/1024, so same-length birthday collision
  search is at most `2^192` / `2^384` — still above the nominal 128/256-bit
  levels, but the spec never states a numeric level to compare against.
  Independently noted in `hash-04/security_findings.md`.
- **Not verified:** I did not check the primality/girth-related claims beyond
  the safe-prime arithmetic above, did not run any collision search, and did
  not verify the KAT files byte-for-byte against the spec (the build's KAT
  check passes, but that only shows the C code is self-consistent).
- **Thread-safety (minor, not a spec issue):** `byte_table` /
  `byte_table_ready` are non-atomic file-scope globals lazily initialised
  inside `CryptHash`; concurrent first calls race.
