"""Load local handwriting variants and keep render-time font buffers compact."""

import atexit
from dataclasses import dataclass
from functools import lru_cache
import gc
import hashlib
import json
from pathlib import Path
import shutil
import sys
from tempfile import mkdtemp

from fontTools import subset
from fontTools.ttLib import TTFont


def font_bank(font):
    font = Path(font).resolve()
    manifest = font.with_suffix('.variants.json')
    if not manifest.is_file():
        return (font,)
    data = json.loads(manifest.read_text(encoding='utf-8'))
    if (data.get('source_size') != font.stat().st_size
            or data.get('source_mtime_ns') != font.stat().st_mtime_ns):
        raise ValueError('原字体已更新，请重新生成微差字库后再开启字库混用。')
    names = data.get('fonts')
    if not isinstance(names, list) or not 1 <= len(names) <= 5:
        raise ValueError('微差字库清单需要包含 1 到 5 个字体文件。')
    paths = tuple((font.parent/name).resolve() for name in names)
    if any(not path.is_file() for path in paths):
        raise ValueError('微差字库文件缺失，请重新生成字库或关闭字库混用。')
    return (font, *paths)


_session_directory = None


def _cleanup_session_fonts():
    """Release FreeType users before deleting this process's temporary font files."""
    global _session_directory
    directory = _session_directory
    if directory is None:
        return
    # MathText's cached parse results contain FT2Font instances with Windows file handles.
    mathtext = sys.modules.get('matplotlib.mathtext')
    if mathtext is not None:
        mathtext.MathTextParser._parse_cached.cache_clear()
    manager = sys.modules.get('matplotlib.font_manager')
    if manager is not None:
        manager._get_font.cache_clear()
        manager.fontManager.ttflist[:] = [entry for entry in manager.fontManager.ttflist
                                         if not Path(entry.fname).is_relative_to(directory)]
        manager.fontManager._findfont_cached.cache_clear()
    layout = sys.modules.get('notebook_layout')
    if layout is not None:
        layout.face_at.cache_clear()
        layout.font_data.cache_clear()
        layout.glyph_tile.cache_clear()
    subset_font.cache_clear()
    gc.collect()
    # This absolute directory was created by mkdtemp for this process alone.
    if directory.resolve() != directory or not directory.name.startswith('notebook-font-session-'):
        return
    try:
        shutil.rmtree(directory)
    except OSError:
        # An external FreeType consumer may still own a handle until Python shuts down.
        return
    _session_directory = None


def _session_fonts():
    global _session_directory
    if _session_directory is None:
        _session_directory = Path(mkdtemp(prefix='notebook-font-session-')).resolve()
        atexit.register(_cleanup_session_fonts)
    return _session_directory


@dataclass(frozen=True)
class FontSubset:
    path: Path


@lru_cache(maxsize=8)
def subset_font(path, stamp, characters):
    """Keep rare Chinese characters on disk instead of copying every full font per size."""
    key = (str(path.resolve()), stamp, tuple(sorted(characters)))
    digest = hashlib.sha256(repr(key).encode('utf-8')).hexdigest()[:24]
    target = _session_fonts()/digest/path.name
    if target.is_file():
        return FontSubset(target)
    target.parent.mkdir(parents=True, exist_ok=True)
    with TTFont(path, recalcTimestamp=False) as face:
        cmap = face.getBestCmap()
        # TeX commands can request math symbols not written literally in the source.
        needed = {code for code in cmap if code < 0x3400 or code > 0x9fff and code < 0x20000}
        needed.update(characters)
        options = subset.Options()
        options.layout_features = []
        options.drop_tables += ['FFTM']
        worker = subset.Subsetter(options=options)
        worker.populate(unicodes=needed)
        worker.subset(face)
        # MathText resolves its custom fonts by family name. Reusing the source
        # family would select an older document's subset from FontManager.
        family = f'NotebookSubset {digest}'
        face['name'].names = [entry for entry in face['name'].names
                              if entry.nameID not in (1, 2, 3, 4, 6, 16, 17)]
        for name_id, value in {1: family, 2: 'Regular', 3: family+';1.0', 4: family,
                               6: f'NotebookSubset{digest}', 16: family, 17: 'Regular'}.items():
            face['name'].setName(value, name_id, 3, 1, 0x409)
        face.save(target)
    return FontSubset(target)


def prepare_fonts(paths, text, records):
    characters = {ord(char) for char in text}
    characters.update(ord(option) for row in records.values() for option in row.get('alternates', []))
    characters = frozenset(characters)
    return [subset_font(path, (path.stat().st_size, path.stat().st_mtime_ns), characters) for path in paths]
