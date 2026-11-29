"""Convert the printable parts of Markdown/MDX to notebook source text."""

import re


FORMATS = ('.txt', '.md', '.markdown', '.mdx')
FRONT_MATTER = re.compile(r'\A---[ \t]*\n(?=[\w-]+:[ \t]).*?^---[ \t]*(?:\n|\Z)', re.M | re.S)
PROTECTED = re.compile(r'\$\$[\s\S]+?\$\$|\$[^$\n]+\$|\\\([\s\S]+?\\\)|\\\[[\s\S]+?\\\]|(?<!`)`[^`\n]+`(?!`)')
HEADING = re.compile(r'^ {0,3}#{1,6}[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*$', re.M)
TABLE_RULE = re.compile(r'^[ \t]*\|?[ \t]*:?-{3,}:?[ \t]*(?:\|[ \t]*:?-{3,}:?[ \t]*)+\|?[ \t]*$', re.M)
EMPHASIS = re.compile(r'(?<!\w)(\*{1,3}|_{1,3})(?=\S)([^\n]+?)(?<=\S)\1(?!\w)')
MATH_STYLE = re.compile(r'\\displaystyle\b\s*')
MATH_ALIASES = {r'\le': r'\leq', r'\ge': r'\geq', r'\iff': r'\Longleftrightarrow',
                r'\lvert': '|', r'\rvert': '|'}
MATH_ALIAS = re.compile(r'\\(?:le|ge|iff|lvert|rvert)(?![A-Za-z])')
SVG = re.compile(r'<svg(?=[\s>])[\s\S]*?</svg\s*>', re.I)
STATIC_TAGS = re.compile(r'</?(?:div|span|p|strong|em|details|summary|table|thead|tbody|tr|th|td)\b[^>]*>', re.I)


def to_notebook_source(text):
    text = FRONT_MATTER.sub('', text, count=1)
    protected = []

    def keep(match):
        part = match[0]
        if part.startswith('`'):
            protected.append(part[1:-1])
        else:
            protected.append(MATH_ALIAS.sub(lambda command: MATH_ALIASES[command[0]], MATH_STYLE.sub('', part)))
        return f'\x00{len(protected)-1}\x00'

    prose = format_prose(PROTECTED.sub(keep, text))
    return re.sub(r'\x00([0-9]+)\x00', lambda match: protected[int(match[1])], prose)


def format_prose(text):
    text = SVG.sub('\n（原稿含 SVG 图示）\n', text)
    text = re.sub(r'</t[dh]\s*>[ \t]*(?=<t[dh]\b)', ' ｜ ', text, flags=re.I)
    text = re.sub(r'<br\s*/?>|</(?:div|p|tr|summary)\s*>', '\n', text, flags=re.I)
    text = STATIC_TAGS.sub('', text)
    text = re.sub(r'^ {0,3}(?:`{3,}|~{3,})[^\n]*$', '', text, flags=re.M)
    text = TABLE_RULE.sub('', text)
    text = HEADING.sub(r'# \1', text)
    text = re.sub(r'^ {0,3}>[ \t]?', '', text, flags=re.M)
    return EMPHASIS.sub(r'\2', text)
