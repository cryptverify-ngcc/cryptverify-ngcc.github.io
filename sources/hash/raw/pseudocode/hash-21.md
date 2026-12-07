<!-- Neulaser · https://github.com/ngcc-dev/ngcc-harness/blob/main/hash-21/pseudocode.md -->
## Implementation vs specification

Checked: `src/Neulaser-{512,768,1024}/CryptHash_AlgorithmInstance.c` (the three
files are **byte-identical**; only the `DIGEST_BIT_LENGTH` in the `.h` differs)
against spec §§2–4. `drng.c` is the unmodified official DRNG and plays no part
in the hash. All 3 instances PASS KAT (RESULTS.md).

Agreements verified line by line:

- Parameters `nl_params_from_digest()`: (n,k,v,µ) = (512,960,576,3),
  (768,1216,832,4), (1024,1472,1088,5) — matches Table 1 exactly.
- `NL_P 4294967291`, `NL_BLANK_ROUNDS 32`, `NL_LENGTH_FIELD_BITS 64` match §3/§3.3.
- Padding `nl_padding_zero_bits()` / `nl_build_padded_block()` implements
  `M || 1 || 0^z || len64` with MSB-first length exactly as §2.1; trailing
  partial-byte message bits are masked, so unused bits cannot leak in.
- `nl_make_iv()` *computes* IV* from the §4.2 nothing-up-my-sleeve rule instead
  of tabulating the 34 constants. I verified the derivation reproduces the
  spec's table: j=0 gives rotl32(0x9e3779b9,0) XOR rotl32(0x6a09e667^0x400,0)
  = 0xF43E9BDE = IV*_0 of §2.3. The hard-wired `1024U` in that expression is
  **spec-mandated** (η* = η ⊕ 1024 for all three variants), not an instance
  parameter that was forgotten. Word count = v/32 = 18/26/34 ✓.
- `nl_F()`: `u = (a<<16)|(b>>16)`, `v = (b<<16)|(a>>16)` is exactly
  `rotl64(A||B,16)` ✓; L1/L2 rotation constants (2,10,18,24) and (8,14,22,30) ✓.
- `nl_linear_core()`: coefficients 8193, 16777217, 4194304, 9, 524288 at taps
  0,4,9,13,15 ✓ (§3.1.1), accumulated in 64 bits then reduced mod p ✓.
- `nl_offsets()` tables tab3/tab4/tab5 reproduce the §3.2 offset table ✓.
- Tap-injection offsets: `(mu==3 ? 1 : 1)`, `2`, `(mu==3 ? 1 : 3)` = (e1,e2,e3)
  = (1,2,1) for µ=3 and (1,2,3) for µ=4,5 ✓ (written oddly, but correct).
- `kappa` and the output-extraction taps (13, 8, 4, 2 with offsets +1,+2,+3) ✓.
- Block constant: `nl_xor_block_constant()` XORs the 64-bit index into the last
  8 bytes of V, i.e. `C_i = 0^{v-64} || i`, ✓ §2.2; `C_0 = 0` so `V_0 = IV_n` ✓.
- Mode loop in `CryptHash()`: `v` bytes squeezed for non-final blocks,
  `v+n` for the final one with the digest taken from offset `v` ✓ §2.3.

Discrepancies / notes:

- **(b) spec gap → (a) minor implementation deviation: non-canonical F_p state
  words.** §3 declares every stage `s_j` to be an element of F_p, but §3.3 only
  says the state is "initialized from (V,K)" without giving the map.
  `nl_init_state()` loads V||K verbatim as 16µ big-endian words with **no
  reduction mod p**, so the 5 values {p,…,2^32−1} enter the register as
  non-canonical/out-of-field elements. `nl_redp32()`/`nl_redp64()` keep all
  *subsequent* words in [0,p), so this affects the initial state only. No
  practical consequence was established (probability ≈ 5·16µ/2^32 per call for
  random input, and the map V||K → S is still injective), but the spec should
  pin the encoding. This matches the `noncanonical field inputs` lead already
  recorded in `security_findings.md`.
- **(c) equivalent optimisation:** the round-index arithmetic uses
  `rmu = round mod µ` before the module lookup, which is identical to the
  spec's `[i + r + a]_µ`.
- **Coverage:** the abstract's "extensible output length" claim is not
  exercisable through the submitted API — `CryptHash()` returns −2 for any
  `digest_len_bits != DIGEST_BIT_LENGTH`, so there is no XOF mode to check. No
  reduced-round cryptanalysis of the coupled NLSR was attempted here; the
  primitive's resistance to guess-and-determine / correlation attacks on 32
  blank rounds is open (see `security_findings.md`).
