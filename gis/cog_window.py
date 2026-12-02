"""Decode the COG tiles that download_data.py fetched (raw/cog_<name>/).

    array, transform = read_window(Path("raw/cog_dem_E072"))

`transform` is (lon of the left edge, pixel width, lat of the top edge, pixel height),
the same as the source tile, shifted to the first downloaded tile.
"""

from __future__ import annotations

import json
from pathlib import Path
import zlib

import numpy as np

DTYPES = {(1, 8): "u1", (1, 16): "u2", (1, 32): "u4", (2, 8): "i1", (2, 16): "i2", (2, 32): "i4",
          (3, 32): "f4", (3, 64): "f8"}


def _decompress(data: bytes, compression: int) -> bytes:
    if compression == 1:
        return data
    if compression in (8, 32946):                      # Deflate
        return zlib.decompress(data)
    if compression == 5:                               # LZW
        import imagecodecs
        return imagecodecs.lzw_decode(data)
    if compression == 50000:                           # ZSTD
        import imagecodecs
        return imagecodecs.zstd_decode(data)
    raise ValueError(f"TIFF compression {compression} is not supported")


def _unpredict(raw: bytes, predictor: int, dtype: np.dtype, th: int, tw: int) -> np.ndarray:
    if predictor == 1:
        return np.frombuffer(raw, dtype=dtype).reshape(th, tw)
    if predictor == 2:                                 # horizontal differencing
        a = np.frombuffer(raw, dtype=dtype).reshape(th, tw)
        return np.cumsum(a, axis=1, dtype=dtype)
    if predictor == 3:                                 # floating point: bytes split by significance, then differenced
        nbytes = dtype.itemsize
        b = np.frombuffer(raw, dtype=np.uint8).reshape(th, tw * nbytes)
        b = np.cumsum(b, axis=1, dtype=np.uint8)
        b = b.reshape(th, nbytes, tw).transpose(0, 2, 1)          # [row, pixel, byte] most significant first
        if dtype.byteorder in ("<", "=") and np.little_endian or dtype.byteorder == "<":
            b = b[:, :, ::-1]
        return np.ascontiguousarray(b).view(dtype.newbyteorder("<") if np.little_endian else dtype).reshape(th, tw)
    raise ValueError(f"TIFF predictor {predictor} is not supported")


def read_window(folder: Path) -> tuple[np.ndarray, tuple[float, float, float, float]]:
    meta = json.loads((Path(folder) / "meta.json").read_text(encoding="utf-8"))
    bo = meta["byteorder"]
    dtype = np.dtype(bo + DTYPES[(meta.get("sample_format", 1), meta["bits"])])
    th, tw = meta["tile_h"], meta["tile_w"]
    tiles = [tuple(t) for t in meta["tiles"]]
    ty0, tx0 = min(t[0] for t in tiles), min(t[1] for t in tiles)
    ty1, tx1 = max(t[0] for t in tiles), max(t[1] for t in tiles)
    out = np.zeros(((ty1 - ty0 + 1) * th, (tx1 - tx0 + 1) * tw), dtype=dtype.newbyteorder("="))
    for ty, tx in tiles:
        raw = _decompress((Path(folder) / f"tile_{ty}_{tx}.bin").read_bytes(), meta["compression"])
        tile = _unpredict(raw, meta.get("predictor", 1), dtype, th, tw)
        out[(ty - ty0) * th:(ty - ty0 + 1) * th, (tx - tx0) * tw:(tx - tx0 + 1) * tw] = tile
    sx, sy = meta["pixel_scale"][0], meta["pixel_scale"][1]
    lon0, lat0 = meta["tiepoint"][3], meta["tiepoint"][4]
    # crop away the part beyond the source raster's edge (edge tiles are padded)
    rows = min(out.shape[0], meta["height"] - ty0 * th)
    cols = min(out.shape[1], meta["width"] - tx0 * tw)
    out = out[:rows, :cols]
    return out, (lon0 + tx0 * tw * sx, sx, lat0 - ty0 * th * sy, sy)
