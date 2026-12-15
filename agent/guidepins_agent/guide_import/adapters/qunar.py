"""读取去哪儿旅行者游记页中的标题与正文段落。"""

import re
from html.parser import HTMLParser

from ..models import AnalysisError, normalize_guide_text
from .public_html import check_https_url, fetch_public_html


HOST = "travelnews.qunar.com"
ARTICLE_PATH = re.compile(r"/ugc/[a-z0-9][a-z0-9-]*/?")
VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())
BLOCKS = frozenset("p br li h2 h3 h4 blockquote section".split())
OMIT = {"script", "style", "noscript", "template", "aside", "figure"}


class ArticleParser(HTMLParser):
    def __init__(self):
        super().__init__()
        self.title: list[str] = []
        self.body: list[str] = []
        self._stack: list[str] = []
        self._part: list[str] | None = None
        self._found_article = False

    def handle_starttag(self, tag, attrs):
        if not self._stack:
            classes = dict(attrs).get("class") or ""
            if not self._found_article and tag == "article" and "article" in classes.split():
                self._stack.append(tag)
                self._found_article = True
            return
        # 只读 article 的标题与正文章节，排除同容器中的评论、推荐和推广。
        if len(self._stack) == 1:
            self._part = {"h1": self.title, "section": self.body}.get(tag)
        if self._part is not None and tag in BLOCKS and not OMIT.intersection(self._stack):
            self._part.append("\n")
        if tag not in VOID:
            self._stack.append(tag)

    def handle_endtag(self, tag):
        for index in range(len(self._stack) - 1, -1, -1):
            if self._stack[index] == tag:
                if self._part is not None and tag in BLOCKS and not OMIT.intersection(self._stack):
                    self._part.append("\n")
                del self._stack[index:]
                if len(self._stack) <= 1:
                    self._part = None
                return

    def handle_data(self, data):
        if self._part is not None and not OMIT.intersection(self._stack):
            self._part.append(data)


def extract_article(html: str) -> str:
    parser = ArticleParser()
    parser.feed(html)
    title = " ".join("".join(parser.title).split())
    lines = [" ".join(line.split()) for line in "".join(parser.body).splitlines()]
    body = "\n".join(line for line in lines if line)
    if not title or not body:
        raise AnalysisError("GUIDE_TEXT_UNAVAILABLE", "去哪儿游记页面没有可读取的正文")
    return normalize_guide_text(f"{title}\n{body}")


class QunarReader:
    hosts = {HOST}

    def validate_url(self, url: str) -> None:
        parsed = check_https_url(url)
        if parsed.hostname != HOST or not ARTICLE_PATH.fullmatch(parsed.path):
            raise AnalysisError("UNSUPPORTED_GUIDE_URL", "请提供去哪儿旅行者游记的文章链接", 422)

    async def read(self, url: str) -> str:
        _, html = await fetch_public_html(url, self.validate_url)
        return extract_article(html)
