<!-- Pavelor · https://github.com/ngcc-dev/ngcc-harness/blob/main/hash-22/pseudocode.md -->
## Implementation vs specification

Checked: `src/Pavelor-{512,768,1024}/CryptHash_AlgorithmInstance.c` — the three
files are **byte-identical** (md5 `7326775e…`); only `DIGEST_BIT_LENGTH` in the
`.h` differs. `drng.c` is the unmodified official DRNG, unused by the hash. All
3 instances PASS KAT (RESULTS.md).

Verified item by item:

- **Round count is 24**, `for (int round = 0; round < 24; round++)` in `paff()`
  (line 110) — matches §1.3 exactly. No reduced-round shortcut.
- **All 20 round-function lines** of `paff()` (lines 112–132) were checked
  against Algorithm 6 one at a time, and against the `p1`/`p2` tables of §2.5.2:
  every (source, XOR-source) pair agrees, including the constant slot
  `next[7] = RC[round] XOR s[8]`.
- **Round constants**: `RC[0]` and `RC[23]` (and spot checks at 6, 10, 15)
  reproduce spec Table 3 byte for byte. 22 of the 24 equal consecutive 128-bit
  pieces of frac(π); RC7 and RC22 are the π pieces `0x0801f2e2…4e69` and
  `0x0f6d6ff3…2004` shifted by one hex digit (b). The code follows Table 3.
- **AES round**: `aes_round_no_key()` is SubBytes (standard AES S-box table,
  verified against the FIPS-197 values), ShiftRows in the column-major byte
  layout, then MixColumns via the standard `a ^ x ^ xtime(a_i ^ a_{i+1})`
  identity. `aesenc()` XORs the second operand afterwards = `AESENC(X,Y)` ✓.
- **Rate/capacity**: `init_state()` sets r = 1536/1024/512 for h = 512/768/1024
  and c = 2560 − r, matching Table 1; c = 2h holds for all three.
- **IV**: `put_u128_low16()` writes ⟨x⟩₁₂₈ big-endian into subblocks 0..3 as
  r, c, b=2560, h, rest zero — reproduces spec Table 2 (e.g. Pavelor-512 gives
  0x600, 0x400, 0xA00, 0x200 ✓).
- **Padding**: `absorb_padded()` implements `M‖1‖0^k‖1` incrementally. I checked
  all three boundary cases against Algorithm 2: `rem = 0` (incl. the empty
  message) → final block `1‖0^{r-2}‖1`; `rem = r-2` → `M‖1‖1`; `rem = r-1` →
  the block is closed with the first 1 and an **extra** all-but-last-bit-zero
  block `0^{r-1}‖1` is absorbed. All agree with the spec. The file also ships a
  straight-line `absorb_padded_reference()` and a `PavelorBackToBackSelfTest()`
  that cross-checks the two over 27 (length, h) cases — dead code in the built
  library, but useful evidence the authors checked this themselves.
- **Squeeze**: `squeeze_digest()` permutes *between* output blocks and not
  before the first or after the last, matching Algorithm 5 (the `if (written <
  out_bytes) paff(state);` guard). Only Pavelor-1024 takes the second iteration.

Discrepancies and notes:

- **(b) Apparent spec inconsistency, resolved — worth stating because it reads
  like a defect.** §1.3 / Algorithm 6 put the round-constant injection at
  *output* subblock `j = 7`, while §2.5.2 gives `ΓR` with its single zero at
  *index 11*. These are consistent only once one notices that `ΓR` is indexed by
  the **input** subblock and `p1(7) = 11`; i.e. the masked intermediate word
  `T_11 = RC_i` is routed to output 7 by `p1`. The spec never says which
  indexing `ΓR` uses. The implementation follows §1.3 (`next[7] = RC ^ s[8]`),
  which is the correct reading. No deviation, but the spec should state it.
- **(a) Minor API deviation: the instance's declared digest length is not
  enforced.** `CryptHash()` (line 290) checks only `digest_len_bits % 8 == 0`
  and that `init_state()` recognises the length; it never compares against
  `DIGEST_BIT_LENGTH`. Because the three `.c` files are identical, calling the
  *Pavelor-512* shared library with `digest_len_bits = 1024` silently returns a
  full Pavelor-1024 digest. This does not affect KAT conformance (the driver
  passes `DIGEST_BIT_LENGTH`) and is not a cryptographic weakness — the IV
  domain-separates the three — but it is a deviation from the one-instance-
  per-library convention that the other candidates in this batch enforce.
- **No round-count, padding, capacity/rate or domain-separation deviation was
  found.** The 24 rounds, the `10*1` padding, the (r, c) pairs of Table 1 and the
  ⟨r,c,b,h⟩ IV are all implemented as specified.
- **Coverage:** no independent differential/rebound analysis of Paff was
  performed here; the spec's own Table 7 bounds (≤7 rounds) and the §3.3.3
  rebound discussion were read but not re-derived. Because the round function is
  literally 19 AES rounds per round, rebound/super-S-box techniques apply
  directly and the 24-round claim depends on the (unverified here) claim that
  cross-subblock diffusion needs `Dsub = 6` rounds.
