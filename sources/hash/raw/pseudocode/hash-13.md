<!-- JuziHash · https://github.com/ngcc-dev/ngcc-harness/blob/main/hash-13/pseudocode.md -->
## Implementation vs specification

Checked: `Juzi/Implementations/Implementation/Reference_Implementation/JuziHash-512/CryptHash_AlgorithmInstance.c` and
`Juzi/Implementations/Implementation/Reference_Implementation/JuziHash-1024/CryptHash_AlgorithmInstance.c` (the two files differ only in
the 5 lines listed below). `drng.c` is the KAT RNG only; `KAT_CryptHash.c` is
the shipped KAT driver and is excluded by `hash-13/Makefile`.

Agreements verified line by line:

- **Rounds:** `juzi_ref_permute` runs `group = 0..5` x `k = 0..3` = **24 rounds**,
  round constant added once per group of 4 — exactly spec Algorithm 1.
- **Round constants:** the 8 pi words match Sect. 3.4 verbatim
  (`CryptHash_AlgorithmInstance.c:202-207`), the update
  `rotl(3)^rotl(7)^rotl(12)` matches, and `juzi_ref_add_rc` xors them into
  `s[0..63]` = S0‖S1 only, i.e. `RC = r(i)‖0^1536` (Appendix A.5).
- **S-box:** `juzi_sbox8` is the 3-round Feistel of Sect. 3.1 with the exact S4
  table of Table 1.
- **MDS:** `juzi_ref_mds_group` implements the AES MixColumns rows
  (02 03 01 01 / 01 02 03 01 / 01 01 02 03 / 03 01 01 02) over
  z^8+z^4+z^3+z+1, applied to (S0..S3) and (S4..S7) per byte column — Appendix A.3.
- **BytePerm:** `juzi_ref_byteperm` uses `round % 3` with shifts
  `w%4`, `4*(w%4)`, `16*w` — matches Appendix A.4 exactly. (Note Sect. 3.3's
  prose says the MDS diffusion dimension cycles with period 4, whereas the
  normative eight-word description in Appendix A puts a period-3 cycle in the
  byte-permutation layer with a fixed MDS grouping. These are the two views of
  the same 4-D array; the implementation follows Appendix A. Classified as a
  **spec presentation ambiguity**, not a deviation.)
- **Injection / modes:** `juzi_update_sp` xors the block into S0,S1,S4,S5
  (`In(M)`, Appendix A.6); `juzi_update_dm` additionally xors the *saved old*
  capacity into the new capacity — `f_DM` of Sect. 3.5.2.
- **Padding:** `juzi_make_data_block` zero-fills the tail, and
  `juzi_make_length_block` always appends a separate 1024-bit block with
  `enc64_BE(ℓ)` in the last 8 bytes — `M‖0^z‖0^960‖enc64(ℓ)`, Sect. 4.1. The
  length block is appended unconditionally, including for ℓ = 0 and for ℓ a
  multiple of 1024.
- **Initialisation / domain separation:** `state[0] = 0x02` (512) vs `0x04`
  (1024), then one absorb of an all-zero block with the variant's own update
  function — Sect. 4.2.
- **Output:** 512 → first 64 bytes (S0‖S1); 1024 → S2‖S3‖S6‖S7 copied
  explicitly — Sect. 4.4.
- **Strong end-to-end check:** I compiled the two reference permutation files
  standalone (in a scratch copy, nothing in the submission tree was touched or
  built) and printed the computed `H(0)`. Both reproduce **Appendix B.1 and
  B.2 byte for byte**, which validates the S-box, MDS, byte-permutation, round
  constants, round count and both update functions against the specification.

Discrepancies: **none found.** No round-count reduction, no padding change, no
rate/capacity mismatch, no hard-wired constant that the spec says should vary.

Remarks (not deviations):

- Domain separation between the two instances rests entirely on the 16-bit
  `H(-1)` prefix (0x0200 / 0x0400); the spec states this explicitly (Sect. 4.1
  "No separate finalization domain constant is used"). Since the two variants
  also use different update functions and different output projections, a
  cross-variant prefix relation is not possible.
- The bit-oriented API masks the unused low bits of the final partial byte
  (`juzi_make_data_block`), so two byte buffers that differ only in bits beyond
  `msg_len_bits` hash identically. This is the intended bit-string semantics.
- The AVX2/bitsliced constant-time claims of Sect. 5.9 / Appendix C are not
  exercised by this reference code, which uses a 16-entry `JUZI_S4[]` array
  lookup (`CryptHash_AlgorithmInstance.c:86`). The lookup is on a 16-byte table
  and the index is message-derived; the spec's cache-timing claim is explicitly
  scoped to the optimized implementations, so this is a documented scope
  limitation rather than a deviation.
- Not verified: the MILP active-S-box claim (>=200 active S-boxes over 8
  rounds) and all security claims in Sect. 5 — no cryptanalysis was attempted.
