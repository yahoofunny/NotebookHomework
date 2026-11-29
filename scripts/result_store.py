"""Allocate user-facing result folders separately from internal job records."""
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
