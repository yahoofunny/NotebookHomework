"""Allocate user-facing result folders separately from internal job records."""
from contextlib import ExitStack
from itertools import count
import json
from pathlib import Path, PureWindowsPath
import re
import shutil

ROOT = Path(__file__).resolve().parents[1]
MAX_NAME_LENGTH = 80
INVALID_CHARACTERS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
DEVICE = re.compile(r'(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[1-9¹²³]|LPT[1-9¹²³])', re.I)


def result_root():
    config = ROOT/'runtime.json'
    settings = json.loads(config.read_text(encoding='utf-8-sig')) if config.is_file() else {}
    path = Path(settings.get('results_dir') or ROOT.parent/'手写作业结果').resolve()
    if path.is_relative_to(ROOT.resolve()):
        raise ValueError('结果目录需要位于工程目录之外')
    return path


def folder_name(value, *, filename='', logic=False):
    if not isinstance(value, str):
        raise ValueError('结果文件夹名称必须是文字')
    name = value.strip()
    if not name:
        if filename:
            name = INVALID_CHARACTERS.sub(' ', PureWindowsPath(filename).stem)
            name = name.lstrip('. ').strip()[:MAX_NAME_LENGTH].rstrip('. ')
            if DEVICE.fullmatch(name.split('.')[0].rstrip()):
                name = ('作业 '+name)[:MAX_NAME_LENGTH].rstrip('. ')
        if not name:
            name = '数字逻辑 3.1(2)' if logic else '手写作业'
    if (len(name) > MAX_NAME_LENGTH or INVALID_CHARACTERS.search(name)
            or name.endswith('.') or DEVICE.fullmatch(name.split('.')[0].rstrip())):
        raise ValueError('请用 80 字以内的普通文件夹名称，避免路径符号、结尾点号和 Windows 保留名')
    return name


def reserve_folder(name, root=None):
    if root is None:
        root = result_root()
        root.mkdir(parents=True, exist_ok=True)
    name = folder_name(name)
    count = 1
    while True:
        suffix = '' if count == 1 else f' ({count})'
        stem = name[:MAX_NAME_LENGTH-len(suffix)].rstrip('. ')
        candidate = root/(stem+suffix)
        try:
            candidate.mkdir()
            return candidate
        except FileExistsError:
            count += 1


def job_result_folder(job, request):
    """Resolve the recorded destination, including older local job formats."""
    if request.get('output_directory'):
        return existing_directory(request['output_directory'])
    name = request.get('output_folder')
    if not name:
        return job
    if name != folder_name(name):
        raise ValueError('保存的文件夹名称无效')
    root = result_root()
    path = (root/name).resolve()
    if path.parent != root:
        raise ValueError('结果文件夹路径超出结果目录')
    return path




def existing_directory(value):
    if not isinstance(value, str):
        raise ValueError('保存位置必须是完整文件夹路径')
    path = Path(value.strip().strip('"'))
    if not path.is_absolute():
        raise ValueError('请选择一个文件夹，或填写完整路径，例如 D:\\手写作业结果')
    path = path.resolve()
    if not path.is_dir():
        raise ValueError('保存位置不存在，请先选择或新建文件夹')
    if path.is_relative_to(ROOT.resolve()):
        raise ValueError('请选择工程目录之外的文件夹')
    return path


def choose_destination(directory, name, *, filename='', logic=False):
    if not isinstance(directory, str) or not isinstance(name, str):
        raise ValueError('保存位置和名称必须是文字')
    selected = existing_directory(directory) if directory.strip() else None
    if selected is not None and not name.strip():
        return selected
    return reserve_folder(folder_name(name, filename=filename, logic=logic), selected)


def publish_image(source, destination, name=None):
    """Copy a complete image, reserving its filename exclusively in an existing folder."""
    filename = Path(name or source.name)
    count = 1
    while True:
        suffix = '' if count == 1 else f' ({count})'
        target = destination/(filename.stem+suffix+filename.suffix)
        try:
            output = target.open('xb')
        except FileExistsError:
            count += 1
            continue
        try:
            with output, source.open('rb') as input_file:
                shutil.copyfileobj(input_file, output)
        except Exception:
            target.unlink()
            raise
        return target


def png_export_stem(value):
    """Validate a user-provided filename stem, accepting an optional PNG extension."""
    name = value.strip()
    if name.lower().endswith('.png'):
        name = name[:-4].rstrip()
    if (not name or len(name) > MAX_NAME_LENGTH or INVALID_CHARACTERS.search(name)
            or name.endswith('.') or DEVICE.fullmatch(name.split('.')[0].rstrip())):
        raise ValueError('导出名称需要 1–80 个字符，且不能含路径符号、结尾点号或 Windows 保留名称。')
    return name


def publish_named_pages(sources, destination, name):
    """Save a whole export under one unique stem and leave existing files intact."""
    sources = tuple(sources)
    if not sources:
        return []
    stem = png_export_stem(name)
    for serial in count(1):
        suffix = '' if serial == 1 else f'_第{serial}次'
        batch = stem[:MAX_NAME_LENGTH-len(suffix)].rstrip('. ')+suffix
        namespace = re.compile(rf'{re.escape(batch)}(?:_\d{{2,}})?\.png', re.IGNORECASE)
        lock = destination/f'.{batch}.notebook-export'
        try:
            handle = lock.open('xb')
        except FileExistsError:
            continue
        try:
            with handle:
                if any(namespace.fullmatch(path.name) for path in destination.iterdir()):
                    continue
                names = [f'{batch}.png'] if len(sources) == 1 else [
                    f'{batch}_{index:02d}.png' for index in range(1, len(sources)+1)]
                created = []
                try:
                    with ExitStack() as outputs:
                        streams = []
                        for filename in names:
                            path = destination/filename
                            streams.append(outputs.enter_context(path.open('xb')))
                            created.append(path)
                        for source, stream in zip(sources, streams, strict=True):
                            with source.open('rb') as original:
                                shutil.copyfileobj(original, stream)
                except FileExistsError:
                    for path in created:
                        path.unlink()
                    continue
                except BaseException:
                    for path in created:
                        path.unlink()
                    raise
                return created
        finally:
            lock.unlink()
