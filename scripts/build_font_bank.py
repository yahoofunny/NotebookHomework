"""Create independent, subtly different TrueType fonts from a local handwriting font."""

import argparse
from concurrent.futures import ProcessPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import random

import numpy as np
from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._g_l_y_f import GlyphCoordinates


def vary_outline(coordinates, strength, rng):
    """Use one smooth field per glyph so nearby edges and stroke joints stay together."""
    points = np.array(coordinates, dtype=float)
    if not len(points):
        return points
    minimum = points.min(axis=0)
    span = points.max(axis=0)-minimum
    if min(span) < 1:
        return points
    x, y = ((points-minimum)/span).T
    # A narrow digit such as 1 still needs a small bend along its full height.
    amplitude = min(max(span)*strength, .2*np.sqrt(span[0]*span[1]))
    phases = [rng.uniform(-np.pi, np.pi) for _ in range(4)]
    along_x = min(amplitude, .08*span[0])
    along_y = min(amplitude, .08*span[1])
    dx = amplitude*.58*np.sin(np.pi*y+phases[0])
    dx += along_x*.42*np.sin(2*np.pi*x+phases[1])*np.sin(np.pi*y)
    dy = along_x*.58*np.sin(np.pi*x+phases[2])
    dy += along_y*.42*np.sin(2*np.pi*y+phases[3])*np.sin(np.pi*x)
    return np.rint(points+np.column_stack((dx, dy))).astype(int)


def _build_variant(job):
    source, target, variant, strength = job
    with TTFont(source, recalcTimestamp=False) as font:
        if 'glyf' not in font:
            raise ValueError('当前构建器需要 TrueType glyf 轮廓字体。')
        glyf = font['glyf']
        changed = 0
        for name in font.getGlyphOrder():
            glyph = glyf[name]
            if glyph.isComposite() or glyph.numberOfContours <= 0:
                continue
            moved = vary_outline(glyph.coordinates, strength,
                                 random.Random(f'notebook-bank/{variant}/{name}'))
            glyph.coordinates = GlyphCoordinates(moved.tolist())
            glyph.recalcBounds(glyf)
            advance, _ = font['hmtx'].metrics[name]
            font['hmtx'].metrics[name] = advance, glyph.xMin
            changed += 1
        family = f'Notebook Personal Variant {variant}'
        font['name'].names = [entry for entry in font['name'].names
                              if entry.nameID not in (1, 2, 3, 4, 6, 16, 17)]
        for name_id, value in {1: family, 2: 'Regular', 3: family+';1.0', 4: family,
                               6: f'NotebookPersonalVariant{variant}', 16: family, 17: 'Regular'}.items():
            font['name'].setName(value, name_id, 3, 1, 0x409)
        if 'DSIG' in font:
            del font['DSIG']
        pending = target.with_suffix(target.suffix+'.tmp')
        font.save(pending)
        pending.replace(target)
    return variant, target, changed


def build_bank(source, output, *, count=3, strength=.028, workers=1):
    source, output = source.resolve(), output.resolve()
    if not 1 <= count <= 5 or not 0 < strength <= .04:
        raise ValueError('字库数量需要 1 到 5，笔形变化幅度需要大于 0 且不超过 0.04。')
    if type(workers) is not int or not 1 <= workers <= 5:
        raise ValueError('并行进程数需要 1 到 5。')
    if output == source.parent:
        raise ValueError('请使用独立目录保存微差字库。')
    output.mkdir(parents=True, exist_ok=True)
    manifest = {'version': 1, 'algorithm': 'smooth-local-v2', 'source': source.name,
                'source_size': source.stat().st_size,
                'source_mtime_ns': source.stat().st_mtime_ns,
                'source_sha256': hashlib.sha256(source.read_bytes()).hexdigest(),
                'strength': strength, 'fonts': [], 'glyphs_changed': []}
    jobs = [(source, output/f'{source.stem}-Variant{variant}.ttf', variant, strength)
            for variant in range(1, count+1)]
    if workers == 1 or count == 1:
        results = list(map(_build_variant, jobs))
    else:
        with ProcessPoolExecutor(max_workers=min(workers, count)) as pool:
            results = list(pool.map(_build_variant, jobs))
    with TTFont(source, lazy=True) as base:
        original_cmap = base.getBestCmap()
    for variant, target, changed in results:
        with TTFont(target, lazy=True) as check:
            if original_cmap != check.getBestCmap():
                raise ValueError('微差字库的字符映射与原字库不一致。')
        try:
            font_location = os.path.relpath(target, source.parent)
        except ValueError:
            font_location = str(target)
        manifest['fonts'].append(font_location)
        manifest['glyphs_changed'].append(changed)
        print(f'Variant {variant}: {changed} glyphs, {target}', flush=True)
    path = source.with_suffix('.variants.json')
    pending = path.with_suffix(path.suffix+'.tmp')
    pending.write_text(json.dumps(manifest, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    pending.replace(path)
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--font', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--count', type=int, default=3)
    parser.add_argument('--strength', type=float, default=.028)
    parser.add_argument('--workers', type=int, default=3, help='并行生成进程数，默认 3')
    args = parser.parse_args()
    print(build_bank(args.font, args.output, count=args.count, strength=args.strength,
                     workers=args.workers), flush=True)


if __name__ == '__main__':
    main()
