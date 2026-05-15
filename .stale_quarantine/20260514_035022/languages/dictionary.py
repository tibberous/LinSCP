import re
WORD_RE = re.compile(r"[A-Za-z0-9_']+")
class Dictionary:
    @classmethod
    def default(cls):
        return cls()
    def tokenize(self, value):
        return [token.lower() for token in WORD_RE.findall(str(value or '')) if token]
class WordNet:
    @classmethod
    def default(cls):
        return cls()
    def expandTokens(self, tokens, limitPerToken=3):
        return []
    def enrichSearchText(self, value):
        return str(value or '')
