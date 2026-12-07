<!-- QILIN · https://github.com/ngcc-dev/ngcc-harness/blob/main/hash-23/pseudocode.md -->
## Implementation vs specification

Checked: `src/QILIN-{512,768,1024}/CryptHash_AlgorithmInstance.c` (512 and 768
are byte-identical; 1024 differs only in the type of two locals — `int` vs
`unsigned long long` for `remaining_bits`/`remaining_bytes`, no behavioural
difference since `remaining_bits < rate_bits ≤ 2112`). All 3 instances PASS KAT.

Verified:

- **Rate/capacity**: `rate_bits = 3136 - 2*digest_len_bits` gives 2112 / 1600 /
  1088, matching spec Table 4.1 exactly, with c = 2h ✓.
- **Round counts**: `R = 12`, `14` for 768, `16` for 1024 — matches §1.3 ✓.
  No reduced-round shortcut.
- **Round constants**: the 16-entry `rc[]` table reproduces spec Table 1.3
  verbatim, and rounds consume `rc[0..R-1]` ✓.
- **Linear layer**: `n1[28]`, `n2[28]`, `m[28]` reproduce spec Table 1.2
  entry for entry (all 84 values checked) ✓, applied per column ✓.
- **ρQ**: `y[i][j] = y_L[i][(7-i+j)%7]` = `y_{i,j-i}` ✓.
- **ρL**: output component k of row i is written to `x[(i+k)%7][k]`, i.e.
  `x_{i,j} → x_{i+j,j}`, the inverse-indexed form of `x_{i,j} ← x_{i-j,j}` ✓.
- **Constant addition**: `x[0][0] ^= rc[r]` ✓ §1.3.4.
- **Padding**: `10*1`, with the first 1 placed MSB-first at bit
  `remaining_bits`, the extra all-zero block inserted exactly when
  `remaining_bits + 1 == rate_bits`, and the trailing 1 set as the last bit of
  the rate (`last_block[rate_bytes-1] |= 0x01`) ✓ Algorithm 1.
- **State/byte order**: word index j ↔ `x[j%7][j/7]`, i.e. column-major, which
  matches the spec's `S = x_{0,0}‖x_{1,0}‖…‖x_{6,6}` ✓.
- **IV**: `uint64_t x[7][7] = {0}` = all-zero state = `0^{c/2} ‖ IV` with
  `IV = 0^{c/2}` ✓ §1.2.
- **Squeeze**: `digest_len_bits/64` words read straight from the rate, no extra
  permutation — correct because `⌈l/r⌉ = 1` for all three instances ✓.

Discrepancies:

1. **(a)/(b) The specification's Algorithm 4 does not match the specification's
   own Figure 1.3, and the implementation follows the figure.** Algorithm 4
   writes `t5 = (a6 ∧ a0) ⊕ a5` and `b5 = (t4 ∧ t2) ⊕ t6`, with **no
   complement anywhere in the S-box**. Figure 1.3 draws the wrap-around gate of
   each half with an extra constant-`1` input (the standard notation for a
   complemented input), and the reference code implements exactly that:
   `t[i][5] = ((~y[i][6]) & y[i][0]) ^ y[i][5];` and
   `x[(i+5)%7][5] = ((~t[i][4]) & t[i][2]) ^ t[i][6];`
   (`CryptHash_AlgorithmInstance.c:53` and `:60`).
   Corroborating evidence that the figure/code are right and Algorithm 4 is the
   typo: §2 ("Features") and §3.2.2 both discuss *lane-complementing transforms
   to reduce the number of NOT operations in the S-box*, which presupposes NOTs
   that Algorithm 4 does not contain; and the mixed AND/OR pattern of Algorithm
   4 is precisely the lane-complemented form of χ₇ ∘ χ₇, whose odd 7-cycle
   forces exactly one `¬x ∧ y` gate per half. **An implementer working from
   Algorithm 4 alone would build a different hash function that fails the KATs.**
   This is the highest-value finding for this candidate.
2. **(a) Undefined behaviour: 64-bit rotate by zero.**
   `CryptHash_AlgorithmInstance.h:30` defines
   `#define ROL64(a, offset) ((((uint64_t)a) << (offset)) | (((uint64_t)a) >> (64-(offset))))`
   and `m[]` contains **twelve zero offsets** (indices 0–5 and 20–25). Every one
   of those evaluates `a >> 64`, which is undefined in C. It happens to yield
   `a` on x86-64 (the shift count is taken mod 64) so the KATs pass, but a
   compiler that constant-folds the shift is free to produce 0, which would
   silently change the hash. The spec explicitly *chose* zero offsets
   ("for x86_64 architectures, we have optimized the number of rotate
   operations by setting several offsets to zero", §2), so this is not a rare
   path — it is 12 of 28 shifted XORs in every round.
3. **(a) No validation of `digest_len_bits`.** `CryptHash()` never compares the
   argument against `DIGEST_BIT_LENGTH` and never range-checks it. Any value is
   accepted: `rate_bits = 3136 - 2*digest_len_bits` goes to 0 at 1568 (the
   absorb loop then never terminates / divides state indices by zero-length
   blocks) and negative beyond that; non-multiples of 64 silently truncate
   `rate_words` and desynchronise `rate_bytes` from `rate_words*8`. Robustness
   defect only — the KAT driver always passes `DIGEST_BIT_LENGTH`.
4. **(a) Endianness.** The state words are loaded and stored with
   `memcpy(&val, ptr, 8)`, i.e. host byte order. The reference implementation is
   therefore little-endian-only, and the spec does not define the byte encoding
   of `x_{i,j}`, so the KAT files are only reproducible on LE hosts.
5. **(a) Header/portability defects** (already captured in `hash-23/Makefile`):
   `CryptHash_AlgorithmInstance.h:28-29` contains
   `typedef unsigned long long uint64_t; typedef unsigned char uint8_t;`
   which collides with `<stdint.h>` on LP64 (where `uint64_t` is `unsigned
   long`) as soon as both headers are visible in one translation unit; and the
   shipped `KAT_CryptHash.c` includes the Windows-only `<direct.h>` and
   `<io.h>`. Neither affects the algorithm; the uniform build works around both.
6. **No digest-length domain separation.** All three variants start from the
   all-zero state with the same `10*1` pad and no suffix bits. This follows the
   spec (IV = 0^{c/2}), and the variants are still structurally distinct because
   r, c and Nr all differ, so no cross-variant relation follows — but it is
   worth recording that Qilin, unlike SHA-3, has no domain-separation bits at
   all, which constrains any future extension of the family to AEAD/MAC/PRNG
   modes (which §2 advertises) sharing the same permutation.

Coverage: no independent differential/linear or algebraic analysis of Qilin-f
was attempted; §3.3.3/§4.3 bounds were read but not re-derived.
