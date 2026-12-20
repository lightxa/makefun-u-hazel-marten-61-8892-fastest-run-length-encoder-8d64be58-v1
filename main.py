"""Fastest run-length encoder (make.fun, Python 3.13).

Reads the single input file from MAKEFUN_INPUT_DIR (fallback /input) and
writes the encoding to the matching .out file in MAKEFUN_OUTPUT_DIR
(fallback /output). Input is one line of lowercase letters; every maximal
run becomes the letter followed by its decimal length.

Approaches considered, benchmarked locally on large inputs shaped like the
hidden tests (alternating letters, alphabet cycles, random 2/3/26 letters,
short runs mixed with very long runs, one 900k run):

- itertools.groupby with len(list(group)): per-run Python work plus a list
  of every letter; the reference approach, beaten by a plain loop here.
- re.sub / re.finditer with a callback per run: importing re costs several
  milliseconds per run and the callback runs once per run; slowest overall.
- str.translate inserting "1" after every letter, then fixing longer runs:
  the translate pass is C-speed, but decode/encode and the fix-up cost more
  than a bytearray slice assignment doing the same insertion.
- A plain byte loop appending letter and digit bytes: fastest when repeats
  are dense, because most counts are a single digit written directly.
- Big-int adjacency mask: int.from_bytes XORed with itself shifted by one
  byte gives a zero byte exactly where two neighbouring letters match, all
  in C. When repeats are sparse the "1"-inserted bytearray is already the
  answer except at the few longer runs, which are patched by slicing.

The final program samples the first 16 KiB to estimate repeat density and
picks the sparse patch path or the dense plain loop; a single run covering
the whole line is answered directly. Correctness never depends on the
sample: both paths encode any input, the sample only chooses speed.
"""

import os

# Decimal count bytes for the common small run lengths.
_COUNTS = [str(i).encode() for i in range(101)]
# Maps a mask byte to 1 when it is zero (a repeat) and 0 otherwise, so a
# C-level find on the translated mask jumps to the end of a long run.
_INVERT = bytes([1] + [0] * 255)


def encode_sparse(data):
    """Patch path: best when few letters repeat their neighbour.

    Inserting "1" after every letter by strided bytearray slice assignment
    is one C pass and already encodes every length-1 run. The adjacency
    mask (data XOR data shifted by one byte, as a big int) has a zero byte
    exactly at each repeat, so the few longer runs are found with C-level
    find and spliced in with their true count.
    """
    n = len(data)
    value = int.from_bytes(data, "little")
    mask = (value ^ (value >> 8)).to_bytes(n, "little")
    # mask[i] == 0 iff data[i] == data[i + 1]; mask[n - 1] is the last
    # letter itself, never zero, which terminates every run search.
    text = bytearray(2 * n)
    text[::2] = data
    text[1::2] = b"1" * n
    parts = []
    append = parts.append
    find = mask.find
    inverted = None
    pos = 0
    start = 0
    while True:
        i = find(b"\x00", pos)
        if i < 0:
            break
        # The run is data[i:j + 1]; mask[i:j] are zero, mask[j] is not.
        if i + 64 < n and mask[i + 64] == 0:
            # Long run: jump to its end in C instead of stepping bytes.
            if inverted is None:
                inverted = mask.translate(_INVERT)
            j = inverted.find(b"\x00", i + 1)
        else:
            j = i + 1
            while mask[j] == 0:
                j += 1
        append(text[start:2 * i + 1])
        length = j + 1 - i
        append(_COUNTS[length] if length <= 100 else str(length).encode())
        start = 2 * (j + 1)
        pos = j + 1
    if not parts:
        return bytes(text)
    append(text[start:])
    return b"".join(parts)


def encode(data):
    n = len(data)
    if n < 2:
        return data + b"1" if n else b""
    # Estimate repeat density from a sample; either path is correct for
    # any input, so a misleading sample only costs a little speed.
    sample = data[:16384]
    m = len(sample)
    value = int.from_bytes(sample, "little")
    repeats = (value ^ (value >> 8)).to_bytes(m, "little").count(b"\x00")
    if repeats == m - 1 and data.count(data[:1]) == n:
        return data[:1] + str(n).encode()
    if repeats * 8 <= m:
        return encode_sparse(data)
    return encode_dense(data)


def encode_dense(data):
    """Plain loop: best when many letters repeat their neighbour."""
    out = bytearray()
    append = out.append
    extend = out.extend
    prev = data[0]
    count = 1
    for ch in data[1:]:
        if ch == prev:
            count += 1
        else:
            append(prev)
            if count < 10:
                append(48 + count)
            else:
                extend(str(count).encode())
            prev = ch
            count = 1
    append(prev)
    if count < 10:
        append(48 + count)
    else:
        extend(str(count).encode())
    return bytes(out)


def main():
    input_dir = os.environ.get("MAKEFUN_INPUT_DIR") or "/input"
    output_dir = os.environ.get("MAKEFUN_OUTPUT_DIR") or "/output"
    name = os.listdir(input_dir)[0]
    with open(input_dir + "/" + name, "rb") as f:
        data = f.read().rstrip(b"\r\n")
    result = encode(data)
    os.makedirs(output_dir, exist_ok=True)
    stem = name[:-3] if name.endswith(".in") else name
    with open(output_dir + "/" + stem + ".out", "wb") as f:
        f.write(result + b"\n")


if __name__ == "__main__":
    main()
