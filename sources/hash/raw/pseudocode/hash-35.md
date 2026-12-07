<!-- Wish · https://github.com/ngcc-dev/ngcc-harness/blob/main/hash-35/pseudocode.md -->
## Implementation vs specification

Checked: `src/Wish512/wish.c` (257 lines, **byte-identical** to
`src/Wish1024/wish.c`), `CryptHash_AlgorithmInstance.c` (27 lines, also
identical) and both headers. Note the instance *directories* are named
`Wish512_reference` / `Wish1024_reference` while `ALGORITHM_INSTANCE` is
`"Wish512"` / `"Wish1024"` — the labels in OBSERVED and RESULTS.md follow the
instance strings. Both instances KAT-PASS (`results/summary.tsv`).

Agreements:

- `S_Box[]` is the standard AES S-box (`63 7c 77 7b f2 6b …`); `MC_Matrix` is the
  standard AES MixColumns matrix; `ShiftRows()` implements row `r` ← shift left
  by `r` in AES column-major order; `AESR()` = `MixColumns∘ShiftRows∘SubBytes`
  with no AddRoundKey, as §3.3 specifies.
- `mix_1024[128]` and `mix_2048[256]` reproduce Eqs. 2 and 3 entry for entry in
  row-major order, and are applied as `temp[i] = state[mix[i]]` — exactly the
  spec's `σ(S)[i] = S[σ(i)]` convention (§2).
- `rcon[24]` reproduces Table 3 exactly (checked rows 0, 1, 12 and 23 byte for
  byte); `rcon[0] = 24 3f 6a 88 …` is frac(π). I also verified the LFSR rule:
  `0x24 = 0b00100100 → 0b01001001 = 0x49 = rcon[1][0]`, matching Eq. 4.
- Step structure `AddTweak → AESR → Rcon[2j] → AESR → Rcon[2j+1] → Mix`, with
  the tweak re-added at **every** step and the constants going to **lane 0**
  only — Algorithm 1 lines 3–10.
- `num_steps = (n == 1024) ? 9 : 12` = Table 2's `t`.
- Padding: `num_blocks = msg_len_bits / block_len_bits + 1` = `b = ⌊|M|/r⌋ + 1`
  (Eq. in §3.4); the `1` bit is placed MSB-first (`0x80 >> msg_tail_bits`, or
  `0x80` on a byte boundary) and the rest is zero — `pd10*`. A message that is a
  multiple of `r` correctly gets a whole extra block.
- `theta[15] = 0x01` XORed into the **last** lane = `θ = 0^{c-1}1` (§3.4), and
  only when `blk == num_blocks - 1` — Algorithm 2 lines 7–8.
- Feed-forward: `feedfwd` is snapshotted from the capacity **after** the message
  and `θ` have been XORed in (`F_i = right_c(X_i)`), and XORed back into the
  capacity after the permutation — Algorithm 2 lines 9–11.
- Digest = the capacity half of the final state (`memcpy(digest,
  &state[num_lanes/2], …)`) = `left_h(C_b)` with `h = c` — Eq. 5.

Discrepancies:

- **(a) Real deviation — the tweak is encoded little-endian (recorded as hash-35-5).**
  Spec §3.3.2: "`τ = enc64(i) ‖ 0^64`, where enc64 denotes the **big-endian**
  64-bit encoding of the block index", reinforced by §2 ("all multi-byte strings
  are processed in big-endian order"). The implementation does
  `for (b = 0; b < 8; ++b) tweak[b] = (byte)(blk >> (b * 8));`
  which places the **least** significant byte of the counter at `tweak[0]`, i.e.
  **little-endian**. The two agree only for block index 0, so every message
  longer than one rate block (64 bytes for Wish-512, 128 for Wish-1024) is
  affected. The shipped KATs — which include 8 388 608-bit (1 MiB, ≈16 384-block)
  messages — were generated with the little-endian code and pass, so an
  independent implementation written from the spec would **fail** the submitted
  test vectors. Security impact is nil (the counter is still an injective,
  distinct-per-position tweak, so the §5.2 second-preimage argument survives),
  but the specification does not define the implemented function.
- **(b) Robustness — no digest-length validation, out-of-bounds read possible.**
  `CryptHash()` forwards its `digest_len_bits` argument unchecked as
  `Wish_hash(digest_len_bits, 2*digest_len_bits, …)`; it never compares it with
  the instance's `DIGEST_BIT_LENGTH`. Inside `Wish_hash`, `num_steps` and `mix`
  are selected by `state_len_bits == 1024 ? … : …`, so **any** state width other
  than 1024 falls through to `mix_2048` and 12 steps. Calling the library with,
  say, `digest_len_bits = 256` gives a 512-bit (64-byte) state indexed by
  `mix_2048[]` entries up to 255 — a heap over-read of up to 192 bytes, and a
  meaningless digest. The NGCC harness only ever passes `DIGEST_BIT_LENGTH`, so
  the KATs are unaffected, but the exported `CryptHash` ABI is not safe against
  its own documented argument. Compare hash-34, which rejects any other length.
- (b, consequence) Because `CryptHash` ignores `DIGEST_BIT_LENGTH` and `wish.c`
  is identical in both directories, `libWish512.so` and `libWish1024.so` are the
  **same function**; the instance is chosen entirely by the caller's argument.
- (cosmetic) Algorithm 2 line 3 writes the separation constant as "`θ = 1c`",
  while §3.4 defines `θ = 0^{c-1}1`. The implementation follows §3.4. Also, the
  `wish.h` comment documents a `num_steps` parameter that the prototype does not
  have.
- (cosmetic) `malloc()` return values are never checked, and a fresh `temp`
  buffer is `malloc`/`free`d inside the innermost step loop. Correct but
  wasteful; no security impact.

### Domain separation between digest lengths

Wish-512 and Wish-1024 do **not** share a permutation: `n` (1024 vs 2048), `t`
(9 vs 12) and `Mix` (Eq. 2 vs Eq. 3) all differ, as do the rate, the capacity
and the digest length. Both start from an all-zero state and share the same
`Rcon` array (the 512 instance uses its first 18 entries, the 1024 instance all
24), but since the state widths differ there is no truncation relation between
the two outputs and no instance-specific IV is needed. Within one instance the
digest length is fixed at `h = c`, so there is no variable-output-length issue
of the kind that would require a suffix. The per-block tweak `τ_i` additionally
separates absorption positions, and `θ` separates the final block — the latter
is what the spec relies on for length-extension resistance (§5.2), correctly:
the digest is the capacity of a state whose rate half (`r = h` bits) is never
revealed, and the same block would be processed with `0^c` instead of `θ` if
more blocks followed.

Not verified: the active-S-box / differential-trail counts of §5.3, and whether
`Mix_1024`/`Mix_2048` have the branch-number properties claimed in §4.2.
