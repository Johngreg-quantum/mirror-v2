#!/usr/bin/env python3
"""Builds the Spanish copies of the bilingual pages.

English is the default language of johngreg.com. Each page below is written in
English, and its Spanish lives beside it in the same file:

  <h2 data-es="Lo que diseño">What I design</h2>   Spanish inner HTML
  <img alt="Logo" data-es-alt="Logo de ...">       Spanish value of an attribute
                                                   (data-es-alt, data-es-content,
                                                   data-es-aria-label, data-es-src ...)

After editing an English page, run from the repo root:

  python3 tools/lang.py

It writes /es/ + the page path (for example /es/conquer/index.html) with the
Spanish text, absolute asset paths, links to the Spanish pages, the Spanish
canonical URL and the language switch pointing at ES. It also rewrites
/sitemap.xml with both languages of every page. Never edit files under /es/ by
hand: they are overwritten on every run.
"""
import html
import os
import re
import sys
from html.parser import HTMLParser

SITE = 'https://www.johngreg.com'
# English page (file) -> its public path. Each one gets a Spanish copy at /es + path.
PAGES = {
    'index.html': '/',
    'conquer/index.html': '/conquer/',
    'conquer/taking-risk/index.html': '/conquer/taking-risk/',
    'conquer/klover/index.html': '/conquer/klover/',
}
LOCALIZED = set(PAGES.values())
VOID = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta',
        'param', 'source', 'track', 'wbr'}
URL_ATTRS = {'src', 'href', 'poster', 'action', 'data-src', 'data-src-v', 'data-src-en',
             'data-poster', 'data-poster-en', 'data-full'}
ATTR_RE = r'(\s{name}\s*=\s*)("[^"]*"|\'[^\']*\'|[^\s>]+)'


def attr_escape(v):
    return v.replace('&', '&amp;').replace('"', '&quot;')


def fragment(v):
    """An attribute value decoded back into HTML source (bare & re-escaped)."""
    return re.sub(r'&(?![A-Za-z][A-Za-z0-9]*;|#\d+;|#[xX][0-9A-Fa-f]+;)', '&amp;', v)


def set_attr(tag, name, value):
    pat = re.compile(ATTR_RE.format(name=re.escape(name)), re.I)
    new = '"%s"' % attr_escape(value)
    if pat.search(tag):
        return pat.sub(lambda m: m.group(1) + new, tag, count=1)
    end = len(tag) - (2 if tag.endswith('/>') else 1)
    return tag[:end].rstrip() + ' %s=%s' % (name, new) + tag[end:]


def del_attr(tag, name):
    return re.sub(ATTR_RE.format(name=re.escape(name)), '', tag, count=1, flags=re.I)


class Scan(HTMLParser):
    """Finds start tags and the inner range of elements that carry a given attribute."""

    def __init__(self, src, inner_attr):
        super().__init__(convert_charrefs=True)
        self.src, self.inner_attr = src, inner_attr
        self.lines = [0]
        for m in re.finditer('\n', src):
            self.lines.append(m.end())
        self.tags, self.inners, self.styles, self.stack = [], [], [], []

    def off(self):
        ln, col = self.getpos()
        return self.lines[ln - 1] + col

    def handle_starttag(self, tag, attrs):
        start = self.off()
        raw = self.get_starttag_text()
        a = dict(attrs)
        self.tags.append((start, start + len(raw), tag, a))
        if tag not in VOID:
            self.stack.append((tag, start + len(raw), a))

    def handle_startendtag(self, tag, attrs):
        start = self.off()
        raw = self.get_starttag_text()
        self.tags.append((start, start + len(raw), tag, dict(attrs)))

    def handle_endtag(self, tag):
        end = self.off()
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i][0] == tag:
                t, inner_start, a = self.stack[i]
                del self.stack[i:]
                if self.inner_attr in a:
                    self.inners.append((inner_start, end, a[self.inner_attr]))
                if t == 'style':
                    self.styles.append((inner_start, end))
                return


def splice(src, edits):
    edits.sort(key=lambda e: e[0], reverse=True)
    last = len(src) + 1
    for s, e, text in edits:
        if e > last:
            raise SystemExit('overlapping edits at %d' % s)
        src = src[:s] + text + src[e:]
        last = s
    return src


def absolute(url, base):
    """Relative URL -> root-relative, resolved against the page's folder."""
    if not url or re.match(r'^([a-z][a-z0-9+.-]*:|/|#|\?|\{)', url, re.I):
        return url
    parts = (base + url).split('/')
    out = []
    for p in parts:
        if p == '..':
            if len(out) > 1:
                out.pop()
        elif p != '.':
            out.append(p)
    return '/'.join(out)


def localize(url):
    """Links to a page that has a Spanish copy point at the copy."""
    m = re.match(r'^(/[^?#]*)(.*)$', url or '')
    if not m:
        return url
    path, rest = m.groups()
    if path in LOCALIZED:
        return '/es' + path + rest
    if path == '/index.html':
        return '/es/' + rest
    return url


def css_urls(css, base):
    return re.sub(r'url\((["\']?)([^)"\']+)\1\)',
                  lambda m: 'url(%s%s%s)' % (m.group(1), absolute(m.group(2).strip(), base), m.group(1)), css)


def tag_edit(raw, tag, a, base, es_url):
    """The Spanish version of one start tag."""
    new = raw
    for k, v in a.items():
        if k == 'data-es':
            new = del_attr(new, k)
        elif k.startswith('data-es-'):
            new = set_attr(del_attr(new, k), k[8:], v)
    a2 = dict(a)
    for k, v in a.items():
        if k.startswith('data-es-'):
            a2[k[8:]] = v
    for k in URL_ATTRS:
        v = a2.get(k)
        if v is None:
            continue
        nv = absolute(v, base)
        if k == 'href' and tag == 'a' and 'hreflang' not in a2:
            nv = localize(nv)
        if nv != v:
            new = set_attr(new, k, nv)
    if 'style' in a2 and 'url(' in a2['style']:
        new = set_attr(new, 'style', css_urls(a2['style'], base))
    if tag == 'html':
        new = set_attr(new, 'lang', 'es')
    if tag == 'link' and a2.get('rel') == 'canonical':
        new = set_attr(new, 'href', es_url)
    if tag == 'meta' and a2.get('property') == 'og:url':
        new = set_attr(new, 'content', es_url)
    if 'data-lang' in a2:
        new = del_attr(new, 'aria-current')
        if a2['data-lang'] == 'es':
            new = set_attr(new, 'aria-current', 'page')
    return new


def translate(src, base, es_url, inner_attr='data-es'):
    p = Scan(src, inner_attr)
    p.feed(src)
    p.close()
    edits = []
    covered = [(s, e) for s, e, _ in p.inners]
    for s, e, value in p.inners:
        # the Spanish inner HTML gets the same treatment (its links and paths)
        edits.append((s, e, translate(fragment(value), base, es_url, '\0none')[0]))
    for s, e in p.styles:
        if not any(cs <= s and e <= ce for cs, ce in covered):
            edits.append((s, e, css_urls(src[s:e], base)))
    for s, e, tag, a in p.tags:
        if any(cs <= s < ce for cs, ce in covered):
            continue  # inside an element whose inner HTML is replaced
        new = tag_edit(src[s:e], tag, a, base, es_url)
        if new != src[s:e]:
            edits.append((s, e, new))
    return splice(src, edits), len(p.inners)


def build(file, path):
    src = open(file, encoding='utf-8').read()
    src = re.sub(r'<!-- English page\..*?-->\n', '', src, count=1)
    out, blocks = translate(src, path, SITE + '/es' + path)
    note = ('<!-- Spanish copy of %s, built by tools/lang.py from /%s. '
            'Do not edit: change the English page and run the script. -->\n') % (path, file)
    out = re.sub(r'^(<!doctype html>\s*)', lambda m: m.group(1) + note, out, count=1, flags=re.I)
    dest = os.path.join('es', file)
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    with open(dest, 'w', encoding='utf-8') as f:
        f.write(out)
    left = re.findall(r'data-es(?:-[a-z-]+)?=', out)
    print('%-34s -> %-36s %d Spanish blocks%s' % (file, dest, blocks,
          ('  (WARNING: %d data-es left)' % len(left)) if left else ''))


def sitemap():
    alts = lambda p: ''.join(
        '\n    <xhtml:link rel="alternate" hreflang="%s" href="%s%s"/>' % (h, SITE, u)
        for h, u in (('en', p), ('es', '/es' + p), ('x-default', p)))
    urls = ''.join('\n  <url>\n    <loc>%s%s</loc>%s\n  </url>' % (SITE, u, alts(p))
                   for p in PAGES.values() for u in (p, '/es' + p))
    with open('sitemap.xml', 'w', encoding='utf-8') as f:
        f.write('<?xml version="1.0" encoding="UTF-8"?>\n'
                '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
                'xmlns:xhtml="http://www.w3.org/1999/xhtml">%s\n</urlset>\n' % urls)
    print('sitemap.xml: %d addresses' % (2 * len(PAGES)))


if __name__ == '__main__':
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    os.chdir(root)
    for f, path in PAGES.items():
        build(f, path)
    sitemap()
