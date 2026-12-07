<!-- C Hash · https://github.com/ngcc-dev/ngcc-harness/blob/main/hash-03/pseudocode.md -->
## Implementation vs specification

Checked: `hash-03/src/CHash_512/CryptHash_AlgorithmInstance.c` and
`hash-03/src/CHash_1024/CryptHash_AlgorithmInstance.c` (598/597 lines). The two
files are **byte-identical apart from three Chinese comment lines and one blank
line** — both contain the full 512+1024 logic and select on `digest_len_bits`;
only the headers differ (`ALGORITHM_INSTANCE`, `DIGEST_BIT_LENGTH`). Nothing
else in the tree implements the algorithm.

Verified agreements (not merely spot-checked):

- **4-bit S-box** `SBOX[16]` matches Table 3 exactly.
- **All 28 round constants** `RC_U32[]` match Table 4 exactly, and the K-layer
  injects them into the first 8 nibbles of row 0, high nibble first
  (`nib = (rc >> (28-4k)) & 0xF`), matching §1.3.2.
- **`M6x6`** is implemented as nine in-place `row_xor_row` operations
  (`CryptHash_AlgorithmInstance.c:131-133`). I expanded them symbolically and
  they reproduce Eq. (4) exactly, all six output equations.
- **`COL_CONST = {0xC,0x9,0x0,0x8,0xB,0x2}`** = 0xC908B2, applied after `M6x6`
  and before the second S-box, matching the SPS order in §1.3.2.
- **`M64`**: I built the 64x64 GF(2) matrix of the implementation's 4-round
  Lai-Massey loop (`:148-164`, amounts 15/7/23/16 plus a 1-position right
  rotation of `R`) by feeding the 64 unit vectors, and compared it entry-by-
  entry with the 64x64 matrix printed in Appendix D. **All 4096 entries match**
  (the transpose does not, so the orientation is also right). The matrix has
  full rank 64 over GF(2), row/column weights in {21,29}, and a short random
  search found an input/output nibble-weight pair summing to 18, consistent
  with the spec's claimed differential branch number of 18.
- **Round count is 28**, not fewer (`C_Engine1536_Perm28_plain:183`), and the
  round order is `S-Layer -> M-Layer -> K-Layer` as in Alg. 3.
- **Mode parameters** (`make_variant:234-254`) match Table 5 exactly:
  512 -> `h=736`, CTR-Perm, lanes `0x01/0x02/0x03`; 1024 -> `h=1472`, CTR-Func,
  lanes `0x81/0x82/0x83`.
- **`b/w/n` constants** `1536/64/1472/736` match §1.4.
- **Initialization** (`:535-546`) computes `P(IV||0^736)` then XORs `IV` into
  the *right* half, matching Alg. 1 line 1.
- **VIL loop** (`:551-566`) matches Alg. 1 lines 4-6, with counter `i` starting
  at 1 and the init call using `i = 0`.
- **Padding** (`pad_message:482-511`) is `M||1||0*` to a multiple of 736 bits,
  with the trailing partial byte masked and the 1 bit at position
  `0x80 >> (|M| mod 8)`, matching §1.2.2 and the App. A worked example.
- **Counter serialisation** (`make_CTR_bytes:259-265`) is big-endian with
  LaneID in the most significant byte, matching §1.2.4 / App. A.
- **IV** (`build_IV:224-228`) writes `hashlen` big-endian into the last two of
  92 bytes, matching the App. A example (0x02 at offset 90, 0x00 at 91).
- **LDRH routing** (`C_HASH:530`) triggers on `|M| < 1472` as §1.2.5 mandates,
  with counters `[LaneID||1]` and `[LaneID||2]` and CTR-Perm (never CTR-Func),
  matching Alg. 2 and the App. A note.
- **LDXOF** (`C_HASH_LDXOF:422-475`) matches App. B Alg. 4 including the
  counter layout `[LaneID]8||[OutputByteLen]24||[0x00]8||[i]24` from Table 1.

Discrepancies / observations:

- **(c) presentational, not a deviation — `M64` is realised as a network, not a
  matrix.** The spec's Alg. 3 line 13 says "the matrix `M64` is a 64 x 64
  binary matrix" and App. D prints it; the implementation instead runs the
  4-round Lai-Massey network that generates it. I verified the two are the same
  linear map, so this is a deliberate equivalent optimisation. Note that App. D
  says the matrix is "provided below in hexadecimal row format, with each
  16-bit hex value representing four consecutive GF(2^4) elements", but what is
  actually printed is a 0/1 matrix — a **spec text/figure inconsistency**, not
  an implementation one.
- **(b) dead/misleading constant.** `CH_LANE_INJECT` (0x01) and `CH_LANE_GEN`
  (0x03) are defined at `:200-201` but never used; `CH_LANE_GEN` is set to
  `0x03`, which is the LDRH lane, not the FIL lane `0x02`. The live code path
  (`make_variant`) uses the correct `0x02`/`0x82`, so the KATs are unaffected,
  but anyone reusing the macro would silently collide the FIL and LDRH lanes
  and destroy the domain separation the whole security argument rests on.
  Worth flagging to the submitters.
- **(b) robustness.** `pad_message()` `calloc`s the entire padded message
  (`l * 92` bytes) and never checks for `NULL`; the caller dereferences it
  immediately. A long message therefore turns an allocation failure into a
  crash, and the whole message must be buffered even though the mode is
  streamable. Not a spec deviation.
- **(b) unenforced spec bound.** §1.1 limits messages to `|M| < n * 2^(w-8) =
  1472 * 2^56` bits so the 56-bit VIL round index cannot wrap; the code does
  not check this. Unreachable in practice (~2^66 bits).
- **(b) exported symbol.** `C_HASH_LDXOF` is non-static and is therefore
  exported from the built shared library, but it is not declared in
  `CryptHash_AlgorithmInstance.h`. Harmless; noted only because it is not part
  of the ICCS API.
- **Not verified:** I did not independently check the claimed branch number of
  18 exhaustively (only an upper bound of 18 via random search, plus the
  trivial bounds 22 from the minimum row/column weights of `M64` and its
  inverse), did not check the indifferentiability proofs in App. C, and ran no
  differential/algebraic analysis of C-Engine. The KAT check for both instances
  passes in the build (`hash-03/security_findings.md`), which only shows the C
  code is self-consistent with the shipped vectors.
- **No deviation found** in round count, padding rule, rate/capacity split,
  lane identifiers, IV, or digest truncation. On the dimensions this review was
  asked to probe, hash-03 is the most faithful of the four hash candidates
  examined.
