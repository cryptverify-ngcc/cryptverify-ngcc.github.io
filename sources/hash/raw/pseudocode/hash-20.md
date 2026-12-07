<!-- Mozi · https://github.com/ngcc-dev/ngcc-harness/blob/main/hash-20/pseudocode.md -->
## Implementation vs specification

Checked: all ten `src/MOZI-*/CryptHash_AlgorithmInstance.c` (each self-contained;
the permutation source is duplicated verbatim in every one).

Verified agreements:

- **Permutation:** the four S-box lines in `permutation()` are literally spec
  Algorithm 3 lines 4-7, and I checked the resulting 4-bit map against spec
  Table 2 (`SB = [0,8,6,13,5,15,7,12,4,14,2,3,9,1,11,10]`) on several inputs —
  it matches with `A[0]` as the most significant bit. (Unlike hash-19 MoFang,
  Mozi's algebraic S-box definition and its lookup table agree.)
- **MixColumn:** `bitSliceMDS()` performs exactly the 12 steps of spec
  Algorithm 4 in the same order, and `MUL()` is the spec's `MUL` LFSR. (b) MUL
  maps (x0..x3) to (x3, x0⊕x3, x1, x2), the transpose of the Sect. 2.4.2 α
  matrix (x1, x2, x3, x0⊕x1); with α no KAT is reproduced. Both have branch
  number 5.
- **ShiftRow:** `rhoY[4][4]` matches spec Table 3 entry for entry
  (`{0,14,20,22} {0,13,68,91} {0,27,42,106} {0,32,48,80}`), selected by
  `i mod 4`, and the 128-bit code path implements a rotate **right** by
  `rho` over the (high:low) = (`[1]`:`[0]`) word pair, as spec Eq. (4) requires,
  including the `= 64` and `> 64` cases.
- **AddConstant:** `D[3][3][0] ^= RCON[r]` XORs the one-byte constant into the
  least significant byte of lane `D[3,3]` — exactly Sect. 2.4.4 — and
  `RCON[0..23]` matches the spec's pi-digit table.
- **Rounds:** 20 for the sponge instances, 24 for the F-sponge instances,
  matching both Sect. 2.1 (`a = 20, b = 24`) and Table 1. **No reduction.**
  (Note: the sibling Megascon spec has a stale `a=20/b=24` in Sect. 2.1 that
  contradicts its Table 1; Mozi is internally consistent here.)
- **Rates:** 160 / 128 / 152 / 120 bytes = 1280 / 1024 / 1216 / 960 bits and
  160 / 128 for the XOFs — all match Table 1, as do the implied capacities.
- **Padding:** `0x80` after the last message bit then zeros, with
  `((L + r) / r) * r` rounding so a padding block is always added even for
  `L ≡ 0 (mod r)` — `M ‖ 1 ‖ 0*` of Algorithms 1 and 2.
- **State indexing:** the byte→lane mapping `state[(4x+y)*16 + k]` matches the
  spec's `i = (4x+y)·128 + z` lane order.
- **F-Sponge:** the `forward` snapshot of `state[rate..255]` XORed back after
  the permutation is `(0^r ‖ LSB_c(I)) ⊕ p_b(I)`, and `output[i] =
  state[256-hash+i]` is `LSB_h(I)` — both as in Algorithm 2.
- **Squeeze:** `ceil(ℓ/r)` rate blocks with a permutation between them produces
  the same `MSB_ℓ` as Algorithm 1's `1 + floor(ℓ/r)` blocks; the final partial
  byte is masked.

### Discrepancy 1 — **(a) real weakness: no domain separation at all between instances or output lengths**

Algorithm 1 uses an all-zero IV, `10*` padding, and never absorbs `h`, `r` or an
instance identifier. Two consequences, both verified by compiling the
unmodified reference sources in a scratch directory:

1. **The fixed-length hash is a prefix of the XOF at the same rate**, for every
   message:
   `Mozi-384(M) = MSB_384(Mozi-384-XOF(M, ℓ))` and
   `Mozi-512(M) = MSB_512(Mozi-512-XOF(M, ℓ))` — both **YES** in the test.
   XOF outputs of different lengths are likewise prefixes of one another
   (`XOF(256)` is a prefix of `XOF(2048)` — **YES**). The spec claims separate
   security levels for `Mozi-384` and `Mozi-384-XOF`, but they are the same
   function.
2. **Mozi-384 is a truncation of Mozi-512 for every single-block message.**
   Because the IV is zero and the padding is `10*` with no rate encoding,
   absorbing a message that fits in one block gives the *same* 2048-bit state
   whichever rate is used (the extra rate bytes are XORed with zeros).
   Measured:

   | `|M|` | `Mozi-384(M) == MSB_384(Mozi-512(M))` |
   |---|---|
   | 24 bits | **YES** |
   | 1000 bits | **YES** |
   | 3000 bits | no (512 needs 2 blocks, 384 does not) |

   Example for the 24-bit test message:
   `Mozi-384 = A037EBE9…FB111B1E` and
   `Mozi-512 = A037EBE9…FB111B1E 57CD8917EDD0BA17EB1FCE266810D3CC`.

   So for every message of at most 1023 bits — the normal case for signatures,
   KDFs and commitments — `Mozi-384`, `Mozi-512`, `Mozi-384-XOF` and
   `Mozi-512-XOF` emit **one and the same output stream**, differing only in the
   truncation point. A collision or preimage on one instance transfers
   immediately to the others, and Table 5's per-instance claims cannot hold
   independently. This is a *specification* flaw (Algorithm 1 as written),
   faithfully implemented; the fix is an instance-dependent IV or a
   domain-separation suffix (as SHA-3/SHAKE use). **Identical defect to hash-18
   Megascon.**

   The F-sponge pair is **not** affected: `Mozi-768` and `Mozi-1024` place their
   domain bit at different offsets and read different LSB windows; I verified
   `Mozi-768(M) != LSB_768(Mozi-1024(M))`.

### Discrepancy 2 — **(a) the F-sponge domain-separation bit is at the wrong end of the capacity relative to Algorithm 2**

Spec Algorithm 2 line 7 (and Sect. 4.6 item 2) both say the last block XORs
`0^(c-1) ‖ 1` into the inner part, i.e. the **last** bit of the capacity
(state bit 2047). The implementation does `state[rate] ^= 0x80`, i.e. the
**first** bit of the capacity (state bit `r`):

```
if (i == blocks - 1) { state[rate] ^= 0x80; }   // domain separation
```

The code's placement is the safer one: with `T = LSB_h(I)` and the capacity
feed-forward `(0^r ‖ LSB_c(I)) ⊕ p_b(I)`, the spec's bit 2047 sits *inside* the
output window and is XORed straight into the last output bit, whereas bit `r`
(1216 for Mozi-768, 960 for Mozi-1024) lies in the `c - h` bits of capacity that
are never output. The implementation matches the formulation used in the
sibling Megascon spec (`M_i ‖ 1 ‖ 0^(2048-r-1)`). Either way, Algorithm 2 and
the reference code disagree and the specification needs fixing.

### Other observations

- **Memory leak in every instance.** `hash_sponge`/`hash_Fsponge` `malloc()`
  the padded message and never `free()` it (0 `free` calls in all ten files),
  and the `malloc` result is not NULL-checked. Every call leaks
  `ceil((L+1)/r)*r/8` bytes.
- `hash_sponge` for the fixed-length instances validates `rate`/`hash` and
  `printf`s to stdout on failure — inappropriate for a library routine.
- `CryptHash()` derives the byte length as `digest_len_bits / 8` without
  checking that `digest_len_bits` is a multiple of 8 or equal to the instance's
  own `DIGEST_BIT_LENGTH` (the fixed-length instances catch a wrong value only
  indirectly via the `hash != 48/64/96/128` test).
- Spec Eq. (4) writes ShiftRow as `RotR(C, rho)` and also as
  `C[x,y,z-rho mod 128]`; the two readings are opposite conventions. The code
  implements a right rotation of the little-endian 128-bit lane. With no test
  vectors in the specification this could not be settled independently; the
  KATs are self-consistent (all 10 instances PASS).
- Not verified: the differential/linear active-S-box bounds of Sect. 4, the
  sponge indifferentiability argument, or any cryptanalysis of the permutation.
