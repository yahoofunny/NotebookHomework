"""Find word boundaries for handwritten Chinese text without changing the source."""

import ctypes
from functools import lru_cache
import re
import sys


HAN_RUN = re.compile(r'[\u3400-\u9fff\U00020000-\U000323af]+')
# Keep study terms together when the system dictionary treats their parts as separate words.
STUDY_TERMS = '''
分布列 分布律 分布函数 联合分布列 联合分布 联合密度 边缘分布 边缘密度 条件分布 条件概率
随机变量 数学期望 原点矩 方差 标准差 协方差 相关系数 切比雪夫 正态分布 概率论
真值表 复合命题 主析取范式 主合取范式 命题逻辑 计算题 充分条件 必要条件 充要条件
线性方程组 行列式 增广矩阵 特征值 特征向量 逻辑电路 卡诺图
'''.split()
TERM = re.compile('|'.join(sorted(STUDY_TERMS, key=len, reverse=True)))


@lru_cache(maxsize=1)
def windows_breaker():
    if sys.platform != 'win32':
        return None
    try:
        icu = ctypes.WinDLL('icu.dll')
        api = icu.ubrk_open, icu.ubrk_next, icu.ubrk_close
    except (OSError, AttributeError):
        return None
    open_words, next_break, close_words = api
    open_words.argtypes = (ctypes.c_int, ctypes.c_char_p, ctypes.c_void_p, ctypes.c_int,
                           ctypes.POINTER(ctypes.c_int))
    open_words.restype = ctypes.c_void_p
    next_break.argtypes = close_words.argtypes = (ctypes.c_void_p,)
    next_break.restype = ctypes.c_int
    close_words.restype = None
    return api


def system_words(text):
    api = windows_breaker()
    if not api or len(text) < 2:
        if text:
            yield text
        return
    open_words, next_break, close_words = api
    units = text.encode('utf-16-le')
    storage = ctypes.create_string_buffer(units)
    status = ctypes.c_int()
    iterator = open_words(1, b'zh_CN', storage, len(units)//2, ctypes.byref(status))
    try:
        if not iterator or status.value > 0:
            yield text
            return
        start = 0
        while (end := next_break(iterator)) != -1:
            yield units[2*start:2*end].decode('utf-16-le')
            start = end
    finally:
        if iterator:
            close_words(iterator)


@lru_cache(maxsize=2048)
def han_word_starts(text):
    """Return indices where a new word begins inside a continuous run of Han text."""
    starts = set()
    for run in HAN_RUN.finditer(text):
        fragment = run[0]
        cursor = 0
        for term in TERM.finditer(fragment):
            for word in system_words(fragment[cursor:term.start()]):
                starts.add(run.start()+cursor)
                cursor += len(word)
            starts.add(run.start()+term.start())
            cursor = term.end()
        for word in system_words(fragment[cursor:]):
            starts.add(run.start()+cursor)
            cursor += len(word)
        starts.discard(run.start())
    return frozenset(starts)
